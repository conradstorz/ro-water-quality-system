#include "ro_onewire.hpp"

#include <cstddef>

namespace ro::node {

namespace {

// DS18B20 commands (datasheet, Table 4 and ROM commands).
constexpr std::uint8_t SEARCH_ROM = 0xF0;
constexpr std::uint8_t MATCH_ROM = 0x55;
constexpr std::uint8_t SKIP_ROM = 0xCC;
constexpr std::uint8_t CONVERT_T = 0x44;
constexpr std::uint8_t READ_SCRATCHPAD = 0xBE;

// Slot and bus status bits (protocol/REGISTER_MAP_REFERENCE.md). Not in the
// register map, so not generated. Issue #15 adds stale, missing and bus short.
constexpr std::uint16_t SLOT_PRESENT = 0x0001;
constexpr std::uint16_t SLOT_VALID = 0x0002;
constexpr std::uint16_t SLOT_CRC_ERROR = 0x0008;
constexpr std::uint16_t SLOT_UNSUPPORTED_FAMILY = 0x0010;
constexpr std::uint16_t BUS_NO_PRESENCE = 0x0002;
constexpr std::uint16_t BUS_CRC_ERRORS = 0x0004;
constexpr std::uint16_t BUS_OVERFLOW = 0x0008;

constexpr std::uint8_t FAMILY_DS18B20 = 0x28;

// Measuring range, -55 to +125 degC, in 1/16 degC (datasheet).
constexpr std::int16_t MIN_RAW = -55 * 16;
constexpr std::int16_t MAX_RAW = 125 * 16;

// Maxim CRC-8, polynomial X^8 + X^5 + X^4 + 1, low bit first. Run over data and
// its CRC byte it gives 0. It also gives 0 for all-zero data, so a line stuck
// low passes: callers need a second check.
std::uint8_t crc8(const std::uint8_t* data, std::size_t size) {
    std::uint8_t crc = 0;
    for (std::size_t i = 0; i < size; ++i) {
        crc ^= data[i];
        for (int bit = 0; bit < 8; ++bit) {
            crc = static_cast<std::uint8_t>((crc & 1u) ? (crc >> 1) ^ 0x8C : crc >> 1);
        }
    }
    return crc;
}

bool is_ds18b20(std::uint64_t rom) { return (rom & 0xFF) == FAMILY_DS18B20; }

bool rom_ok(std::uint64_t rom) {
    std::uint8_t bytes[8];
    for (int i = 0; i < 8; ++i) {
        bytes[i] = static_cast<std::uint8_t>(rom >> (8 * i));
    }
    return rom != 0 && crc8(bytes, sizeof(bytes)) == 0;
}

// Bits 0-4 of the configuration byte always read 1 and bit 7 always reads 0.
bool configuration_ok(std::uint8_t configuration) { return (configuration & 0x9F) == 0x1F; }

// 1/16 degC to degC x100, rounded to nearest, halves away from zero.
std::int16_t centi_degc(std::int16_t raw) {
    const std::int32_t quarters = std::int32_t{raw} * 25;  // degC x100, times 4
    return static_cast<std::int16_t>((quarters + (quarters < 0 ? -2 : 2)) / 4);
}

// The snapshot has named fields, not arrays; this gives them a slot index.
struct SlotFields {
    std::uint16_t reg::Snapshot::*rom[4];  // high word first
    std::int16_t reg::Snapshot::*primary;
    std::int16_t reg::Snapshot::*secondary;
    std::uint16_t reg::Snapshot::*status;
};

#define RO_SLOT(n)                                                                    \
    {{&reg::Snapshot::onewire_s##n##_rom0, &reg::Snapshot::onewire_s##n##_rom1,       \
      &reg::Snapshot::onewire_s##n##_rom2, &reg::Snapshot::onewire_s##n##_rom3},      \
     &reg::Snapshot::onewire_s##n##_primary, &reg::Snapshot::onewire_s##n##_secondary, \
     &reg::Snapshot::onewire_s##n##_status}
constexpr SlotFields SLOTS[] = {RO_SLOT(0), RO_SLOT(1), RO_SLOT(2), RO_SLOT(3),
                                RO_SLOT(4), RO_SLOT(5), RO_SLOT(6), RO_SLOT(7)};
#undef RO_SLOT

}  // namespace

bool OneWireService::step() {
    update_age();
    switch (state_) {
        case State::IDLE: {
            const std::uint32_t now = clock_.now_us();
            if (started_ && now - started_us_ < ONEWIRE_INTERVAL_US) {
                return false;
            }
            started_ = true;
            started_us_ = now;
            scan_ = Scan{};
            branch_ = -1;
            search_passes_ = 0;
            state_ = State::SEARCH_RESET;
            return false;
        }
        case State::SEARCH_RESET:
            if (!bus_.reset()) {
                return finish_without_presence();
            }
            state_ = State::SEARCH_COMMAND;
            return false;
        case State::SEARCH_COMMAND:
            bus_.write_byte(SEARCH_ROM);
            search_bit_ = 0;
            next_branch_ = -1;
            state_ = State::SEARCH_BITS;
            return false;
        case State::SEARCH_BITS:
            search_bit();
            return false;
        case State::CONVERT_RESET:
            if (!bus_.reset()) {
                return finish_without_presence();
            }
            state_ = State::CONVERT_SKIP_ROM;
            return false;
        case State::CONVERT_SKIP_ROM:
            bus_.write_byte(SKIP_ROM);
            state_ = State::CONVERT_COMMAND;
            return false;
        case State::CONVERT_COMMAND:
            bus_.write_byte(CONVERT_T);
            converting_us_ = clock_.now_us();
            state_ = State::CONVERTING;
            return false;
        case State::CONVERTING:
            if (clock_.now_us() - converting_us_ >= DS18B20_CONVERSION_US) {
                index_ = 0;
                return !select_probe() && finish();
            }
            return false;
        case State::READ_RESET:
            if (!bus_.reset()) {
                return finish_without_presence();
            }
            state_ = State::READ_MATCH_ROM;
            return false;
        case State::READ_MATCH_ROM:
            bus_.write_byte(MATCH_ROM);
            byte_ = 0;
            state_ = State::READ_ROM_BYTES;
            return false;
        case State::READ_ROM_BYTES:
            bus_.write_byte(static_cast<std::uint8_t>(scan_.devices[index_].rom >> (8 * byte_)));
            if (++byte_ == ROM_BYTES) {
                state_ = State::READ_COMMAND;
            }
            return false;
        case State::READ_COMMAND:
            bus_.write_byte(READ_SCRATCHPAD);
            byte_ = 0;
            state_ = State::READ_SCRATCHPAD;
            return false;
        case State::READ_SCRATCHPAD:
            scratchpad_[byte_] = bus_.read_byte();
            if (++byte_ < SCRATCHPAD_BYTES) {
                return false;
            }
            take_scratchpad();
            ++index_;
            return !select_probe() && finish();
    }
    return false;
}

void OneWireService::update_age() {
    const std::uint32_t elapsed_ms = (clock_.now_us() - age_mark_us_) / 1000;
    age_mark_us_ += elapsed_ms * 1000;  // keep the fraction for the next call
    const std::uint32_t age = age_ms_ + elapsed_ms;
    age_ms_ = age < 65535 ? static_cast<std::uint16_t>(age) : 65535;
}

bool OneWireService::finish() {
    bool same = scan_.count == published_.count;
    for (std::size_t i = 0; same && i < scan_.count; ++i) {
        same = scan_.devices[i].rom == published_.devices[i].rom;
    }
    if (!same) {
        ++generation_;  // modulo 65536
    }
    published_ = scan_;
    age_ms_ = 0;
    age_mark_us_ = clock_.now_us();
    state_ = State::IDLE;
    return true;
}

bool OneWireService::finish_without_presence() {
    scan_ = Scan{};
    scan_.bus_status = BUS_NO_PRESENCE;
    return finish();
}

// One bit of the standard ROM search. Each pass repeats the last pass's choices
// up to branch_, takes 1 there, and 0 at every later conflict.
void OneWireService::search_bit() {
    const std::uint64_t mask = std::uint64_t{1} << search_bit_;
    const bool direction =
        search_bit_ == branch_ || (search_bit_ < branch_ && (search_rom_ & mask) != 0);
    const OneWireBus::Triplet read = bus_.triplet(direction);
    if (read.id_bit && read.complement) {
        // A device answered the reset or an earlier bit, but none answers now.
        scan_.bus_status |= BUS_CRC_ERRORS;
        state_ = State::CONVERT_RESET;
        return;
    }
    if (!read.id_bit && !read.complement && !read.taken) {
        next_branch_ = search_bit_;
    }
    search_rom_ = read.taken ? (search_rom_ | mask) : (search_rom_ & ~mask);
    if (++search_bit_ == 64) {
        end_search_pass();
    }
}

void OneWireService::end_search_pass() {
    if (!rom_ok(search_rom_)) {
        scan_.bus_status |= BUS_CRC_ERRORS;
    } else {
        add_device(search_rom_);
    }
    branch_ = next_branch_;
    if (++search_passes_ == MAX_SEARCH_PASSES) {
        branch_ = -1;
    }
    state_ = branch_ >= 0 ? State::SEARCH_RESET : State::CONVERT_RESET;
}

void OneWireService::add_device(std::uint64_t rom) {
    std::size_t at = 0;
    while (at < scan_.count && scan_.devices[at].rom < rom) {
        ++at;
    }
    if (at < scan_.count && scan_.devices[at].rom == rom) {
        return;  // found twice, which only a disturbed search does
    }
    if (scan_.count == SLOT_COUNT) {
        scan_.bus_status |= BUS_OVERFLOW;
        if (at == SLOT_COUNT) {
            return;
        }
    } else {
        ++scan_.count;
    }
    for (std::size_t i = scan_.count - 1; i > at; --i) {
        scan_.devices[i] = scan_.devices[i - 1];
    }
    // Only the DS18B20 is read. Any other device gets its ROM ID and no value.
    const std::uint16_t family = is_ds18b20(rom) ? 0 : SLOT_UNSUPPORTED_FAMILY;
    scan_.devices[at] = Device{rom, 0, static_cast<std::uint16_t>(SLOT_PRESENT | family)};
}

bool OneWireService::select_probe() {
    while (index_ < scan_.count && !is_ds18b20(scan_.devices[index_].rom)) {
        ++index_;
    }
    if (index_ == scan_.count) {
        return false;
    }
    state_ = State::READ_RESET;
    return true;
}

void OneWireService::take_scratchpad() {
    Device& device = scan_.devices[index_];
    if (crc8(scratchpad_, SCRATCHPAD_BYTES) != 0) {
        device.status |= SLOT_CRC_ERROR;
        scan_.bus_status |= BUS_CRC_ERRORS;
        return;
    }
    const auto raw = static_cast<std::int16_t>(scratchpad_[0] | (scratchpad_[1] << 8));
    if (!configuration_ok(scratchpad_[4]) || raw < MIN_RAW || raw > MAX_RAW) {
        return;  // present, but no value to believe
    }
    device.primary = centi_degc(raw);
    device.status |= SLOT_VALID;
}

void OneWireService::fill(reg::Snapshot& snapshot) const {
    snapshot.onewire_device_count = static_cast<std::uint16_t>(published_.count);
    snapshot.onewire_bus_status = published_.bus_status;
    snapshot.onewire_scan_generation = generation_;
    snapshot.onewire_age_ms = age_ms_;
    for (std::size_t i = 0; i < SLOT_COUNT; ++i) {
        const Device& device = published_.devices[i];
        const SlotFields& slot = SLOTS[i];
        for (int word = 0; word < 4; ++word) {
            snapshot.*slot.rom[word] = static_cast<std::uint16_t>(device.rom >> (48 - 16 * word));
        }
        snapshot.*slot.primary = device.primary;
        snapshot.*slot.secondary = 0;
        snapshot.*slot.status = device.status;
    }
}

}  // namespace ro::node
