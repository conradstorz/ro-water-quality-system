#include "ro_onewire.hpp"

#include <cstddef>

namespace ro::node {

namespace {

// DS18B20 commands (datasheet, Table 4 and ROM commands).
constexpr std::uint8_t SEARCH_ROM = 0xF0;
constexpr std::uint8_t MATCH_ROM = 0x55;
constexpr std::uint8_t CONVERT_T = 0x44;
constexpr std::uint8_t READ_SCRATCHPAD = 0xBE;

// Slot and bus status bits (protocol/REGISTER_MAP_REFERENCE.md). Not in the
// register map, so not generated.
constexpr std::uint16_t SLOT_PRESENT = 0x0001;
constexpr std::uint16_t SLOT_VALID = 0x0002;
constexpr std::uint16_t SLOT_STALE = 0x0004;
constexpr std::uint16_t SLOT_CRC_ERROR = 0x0008;
constexpr std::uint16_t SLOT_UNSUPPORTED_FAMILY = 0x0010;
constexpr std::uint16_t SLOT_MISSING = 0x0020;
constexpr std::uint16_t BUS_SHORT = 0x0001;
constexpr std::uint16_t BUS_NO_PRESENCE = 0x0002;
constexpr std::uint16_t BUS_CRC_ERRORS = 0x0004;
constexpr std::uint16_t BUS_OVERFLOW = 0x0008;

constexpr std::uint8_t FAMILY_DS18B20 = 0x28;

// Measuring range, -55 to +125 degC, in 1/16 degC (datasheet).
constexpr std::int16_t MIN_RAW = -55 * 16;
constexpr std::int16_t MAX_RAW = 125 * 16;

// The temperature a DS18B20 holds after power-on, 85 degC (datasheet, Table 2),
// so also after a supply dip during the conversion. A true 85.00 degC cannot be
// told from it, and is given up.
constexpr std::int16_t POWER_ON_RAW = 85 * 16;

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

// Only the DS18B20 is read. Any other device gets its ROM ID and no value.
std::uint16_t family_status(std::uint64_t rom) {
    return is_ds18b20(rom) ? 0 : SLOT_UNSUPPORTED_FAMILY;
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
            // After a short, issue no resets until it is gone (issue #15).
            if (shorted_ && !bus_.line_high()) {
                return finish_without_devices(BUS_SHORT);
            }
            shorted_ = false;
            branch_ = -1;
            search_passes_ = 0;
            state_ = State::SEARCH_RESET;
            return false;
        }
        case State::SEARCH_RESET:
            return reset_then(State::SEARCH_COMMAND);
        case State::SEARCH_COMMAND:
            bus_.write_byte(SEARCH_ROM);
            search_bit_ = 0;
            next_branch_ = -1;
            state_ = State::SEARCH_BITS;
            return false;
        case State::SEARCH_BITS:
            return search_bit();
        case State::PROBE_RESET:
            return reset_then(State::PROBE_MATCH_ROM);
        case State::PROBE_MATCH_ROM:
            bus_.write_byte(MATCH_ROM);
            byte_ = 0;
            state_ = State::PROBE_ROM_BYTES;
            return false;
        case State::PROBE_ROM_BYTES:
            bus_.write_byte(static_cast<std::uint8_t>(scan_.devices[index_].rom >> (8 * byte_)));
            if (++byte_ == ROM_BYTES) {
                state_ = State::PROBE_COMMAND;
            }
            return false;
        case State::PROBE_COMMAND:
            bus_.write_byte(round_ == Round::READ ? READ_SCRATCHPAD : CONVERT_T);
            byte_ = 0;
            state_ = round_ == Round::READ ? State::READ_SCRATCHPAD : State::CONVERT_CHECK;
            return false;
        case State::CONVERT_CHECK:
            // A converting DS18B20 answers read slots with 0. One that missed the
            // command would later return its previous temperature with a good CRC.
            if (bus_.read_byte() != 0) {
                scan_.devices[index_].status |= SLOT_STALE;
            }
            ++index_;
            if (!select_probe()) {
                converting_us_ = clock_.now_us();
                state_ = State::CONVERTING;
            }
            return false;
        case State::CONVERTING:
            if (clock_.now_us() - converting_us_ >= DS18B20_CONVERSION_US) {
                return !begin_round(Round::READ) && finish();
            }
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
    keep_known_devices();
    if (!same_present_devices(scan_, published_)) {
        ++generation_;  // modulo 65536
    }
    published_ = scan_;
    age_ms_ = 0;
    age_mark_us_ = clock_.now_us();
    state_ = State::IDLE;
    return true;
}

bool OneWireService::finish_without_devices(std::uint16_t bus_status) {
    scan_ = Scan{};
    scan_.bus_status = bus_status;
    // An unanswered reset means the devices are gone; a short tells nothing.
    scan_.complete = bus_status != BUS_SHORT;
    return finish();
}

bool OneWireService::reset_then(State next) {
    switch (bus_.reset()) {
        case OneWireBus::Reset::PRESENCE:
            state_ = next;
            return false;
        case OneWireBus::Reset::NO_PRESENCE:
            return finish_without_devices(BUS_NO_PRESENCE);
        case OneWireBus::Reset::SHORTED:
            break;
    }
    shorted_ = true;
    return finish_without_devices(BUS_SHORT);
}

void OneWireService::keep_known_devices() {
    for (std::size_t i = 0; i < published_.count && scan_.count < SLOT_COUNT; ++i) {
        const Device& known = published_.devices[i];
        const std::uint64_t rom = known.rom;
        const std::size_t at = position_of(rom);
        if (at == scan_.count || scan_.devices[at].rom != rom) {
            // A short says nothing about the devices, so it does not count.
            const bool short_now = (scan_.bus_status & BUS_SHORT) != 0;
            const auto unseen = static_cast<std::uint8_t>(known.unseen + (short_now ? 0 : 1));
            const bool may_be_there =
                !scan_.complete && (known.status & SLOT_PRESENT) && unseen < MAX_UNSEEN;
            const int presence = may_be_there ? SLOT_PRESENT | SLOT_STALE : SLOT_MISSING;
            const auto status = static_cast<std::uint16_t>(presence | family_status(rom));
            insert_device(at, Device{rom, 0, status, may_be_there ? unseen : std::uint8_t{0}});
        }
    }
}

bool OneWireService::same_present_devices(const Scan& a, const Scan& b) {
    std::size_t i = 0;
    std::size_t j = 0;
    for (;;) {
        while (i < a.count && !(a.devices[i].status & SLOT_PRESENT)) {
            ++i;
        }
        while (j < b.count && !(b.devices[j].status & SLOT_PRESENT)) {
            ++j;
        }
        if (i == a.count || j == b.count) {
            return i == a.count && j == b.count;
        }
        if (a.devices[i++].rom != b.devices[j++].rom) {
            return false;
        }
    }
}

// One bit of the standard ROM search. Each pass repeats the last pass's choices
// up to branch_, takes 1 there, and 0 at every later conflict.
bool OneWireService::search_bit() {
    const std::uint64_t mask = std::uint64_t{1} << search_bit_;
    const bool direction =
        search_bit_ == branch_ || (search_bit_ < branch_ && (search_rom_ & mask) != 0);
    const OneWireBus::Triplet read = bus_.triplet(direction);
    if (read.id_bit && read.complement) {
        // A device answered the reset or an earlier bit, but none answers now.
        scan_.bus_status |= BUS_CRC_ERRORS;
        scan_.complete = false;
        return !begin_round(Round::CONVERT) && finish();
    }
    if (!read.id_bit && !read.complement && !read.taken) {
        next_branch_ = search_bit_;
    }
    search_rom_ = read.taken ? (search_rom_ | mask) : (search_rom_ & ~mask);
    return ++search_bit_ == 64 && end_search_pass();
}

bool OneWireService::end_search_pass() {
    if (!rom_ok(search_rom_)) {
        scan_.bus_status |= BUS_CRC_ERRORS;
        scan_.complete = false;
    } else {
        add_device(search_rom_);
    }
    branch_ = next_branch_;
    if (branch_ >= 0) {
        if (++search_passes_ < MAX_SEARCH_PASSES) {
            state_ = State::SEARCH_RESET;
            return false;
        }
        scan_.complete = false;  // gave up with branches left
    }
    return !begin_round(Round::CONVERT) && finish();
}

void OneWireService::add_device(std::uint64_t rom) {
    const std::size_t at = position_of(rom);
    if (at < scan_.count && scan_.devices[at].rom == rom) {
        return;  // found twice, which only a disturbed search does
    }
    if (scan_.count == SLOT_COUNT) {
        scan_.bus_status |= BUS_OVERFLOW;
        if (at == SLOT_COUNT) {
            return;
        }
    }
    insert_device(at, Device{rom, 0, static_cast<std::uint16_t>(SLOT_PRESENT | family_status(rom))});
}

std::size_t OneWireService::position_of(std::uint64_t rom) const {
    std::size_t at = 0;
    while (at < scan_.count && scan_.devices[at].rom < rom) {
        ++at;
    }
    return at;
}

void OneWireService::insert_device(std::size_t at, const Device& device) {
    if (scan_.count < SLOT_COUNT) {
        ++scan_.count;
    }
    for (std::size_t i = scan_.count - 1; i > at; --i) {
        scan_.devices[i] = scan_.devices[i - 1];
    }
    scan_.devices[at] = device;
}

bool OneWireService::begin_round(Round round) {
    round_ = round;
    index_ = 0;
    return select_probe();
}

bool OneWireService::select_probe() {
    while (index_ < scan_.count && (!is_ds18b20(scan_.devices[index_].rom) ||
                                    (scan_.devices[index_].status & SLOT_STALE) != 0)) {
        ++index_;
    }
    if (index_ == scan_.count) {
        return false;
    }
    state_ = State::PROBE_RESET;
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
    if (!configuration_ok(scratchpad_[4]) || raw < MIN_RAW || raw > MAX_RAW ||
        raw == POWER_ON_RAW) {
        return;  // present, but no value to believe
    }
    device.primary = centi_degc(raw);
    device.status |= SLOT_VALID;
}

void OneWireService::fill(reg::Snapshot& snapshot) const {
    std::uint16_t present = 0;
    bool fault = published_.bus_status != 0;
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
        if (device.status & SLOT_PRESENT) {
            ++present;
        }
        // A fault, unless the device was read well or its family is never read.
        fault = fault || (i < published_.count && device.status != (SLOT_PRESENT | SLOT_VALID) &&
                          device.status != (SLOT_PRESENT | SLOT_UNSUPPORTED_FAMILY));
    }
    snapshot.onewire_device_count = present;
    snapshot.fault_mask &= static_cast<std::uint16_t>(~reg::fault_bits::ONEWIRE_BUS_FAULT);
    if (fault) {
        snapshot.fault_mask |= reg::fault_bits::ONEWIRE_BUS_FAULT;
    }
}

}  // namespace ro::node
