// 1-Wire monitoring probes: finds the devices, reads DS18B20 temperatures and
// fills registers 140-199. Monitoring only (ADR-0009): it touches no process
// register, validity bit or installed bit.
#pragma once

#include <cstddef>
#include <cstdint>

#include "ro_hal.hpp"
#include "ro_registers.hpp"

namespace ro::node {

// Time from the start of one acquisition to the start of the next. Every
// acquisition searches the bus again, so this is also the rescan interval.
// BENCH VALUE, within the 1-5 s of Modbus spec section 5. The production value
// is TBD (ADR-0009).
constexpr std::uint32_t ONEWIRE_INTERVAL_US = 2000000;

// Longest DS18B20 conversion, at 12 bits (datasheet, Table 3).
constexpr std::uint32_t DS18B20_CONVERSION_US = 750000;

class OneWireService {
public:
    OneWireService(OneWireBus& bus, Clock& clock) : bus_(bus), clock_(clock) {}

    // Advance the acquisition by at most one bus call; never waits. Call it at
    // least once an hour, so that the 32-bit clock cannot wrap unseen. True when
    // an acquisition has just completed and fill() has new data to commit.
    bool step();

    // Write the last completed acquisition into the 1-Wire fields.
    void fill(reg::Snapshot& snapshot) const;

    // Time since the last completed acquisition, as of the last step();
    // saturates at 65535, which is also its value before the first one.
    std::uint16_t age_ms() const { return age_ms_; }

private:
    static constexpr std::size_t SLOT_COUNT = 8;  // register map, 144-199
    // Ends a search that line noise would keep going.
    static constexpr int MAX_SEARCH_PASSES = 32;
    static constexpr std::size_t ROM_BYTES = 8;
    static constexpr std::size_t SCRATCHPAD_BYTES = 9;

    enum class State : std::uint8_t {
        IDLE,
        SEARCH_RESET,
        SEARCH_COMMAND,
        SEARCH_BITS,
        CONVERT_RESET,
        CONVERT_SKIP_ROM,
        CONVERT_COMMAND,
        CONVERTING,
        READ_RESET,
        READ_MATCH_ROM,
        READ_ROM_BYTES,
        READ_COMMAND,
        READ_SCRATCHPAD,
    };

    struct Device {
        std::uint64_t rom = 0;  // family code in the low byte, CRC in the high
        std::int16_t primary = 0;
        std::uint16_t status = 0;
    };

    struct Scan {
        Device devices[SLOT_COUNT];
        std::size_t count = 0;
        std::uint16_t bus_status = 0;
    };

    bool finish();
    bool finish_without_presence();
    void update_age();
    void search_bit();
    void end_search_pass();
    // Keep the lowest ROM IDs, in ascending order.
    void add_device(std::uint64_t rom);
    // Go to the next device to read, from index_ on; true if there is none left.
    bool read_next();
    void take_scratchpad();

    OneWireBus& bus_;
    Clock& clock_;
    State state_ = State::IDLE;
    bool started_ = false;
    std::uint32_t started_us_ = 0;
    std::uint32_t converting_us_ = 0;
    Scan scan_;       // being acquired
    Scan published_;  // last completed
    std::uint16_t generation_ = 0;  // changes with the published set of ROMs
    std::uint16_t age_ms_ = 65535;
    std::uint32_t age_mark_us_ = 0;  // clock when age_ms_ was last advanced

    std::uint64_t search_rom_ = 0;
    int search_passes_ = 0;
    int search_bit_ = 0;
    int branch_ = -1;       // bit where this pass takes the 1 branch
    int next_branch_ = -1;  // the same for the next pass; -1 when done

    std::size_t index_ = 0;  // device being read
    std::size_t byte_ = 0;
    std::uint8_t scratchpad_[SCRATCHPAD_BYTES] = {};
};

}  // namespace ro::node
