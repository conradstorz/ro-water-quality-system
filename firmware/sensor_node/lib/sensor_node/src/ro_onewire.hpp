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

    // Write the last completed acquisition into the 1-Wire fields, and fault bit
    // 10 (onewire_bus_fault). Every other fault bit is left alone.
    void fill(reg::Snapshot& snapshot) const;

    // Time since the last completed acquisition, as of the last step();
    // saturates at 65535, which is also its value before the first one.
    std::uint16_t age_ms() const { return age_ms_; }

private:
    static constexpr std::size_t SLOT_COUNT = 8;  // register map, 144-199
    // Ends a search that line noise would keep going.
    static constexpr int MAX_SEARCH_PASSES = 32;
    // A device that this many failed searches in a row did not find is missing.
    static constexpr std::uint8_t MAX_UNSEEN = 10;
    static constexpr std::size_t ROM_BYTES = 8;
    static constexpr std::size_t SCRATCHPAD_BYTES = 9;

    enum class State : std::uint8_t {
        IDLE,
        SEARCH_RESET,
        SEARCH_COMMAND,
        SEARCH_BITS,
        // For each probe in turn, first to convert and then to read:
        PROBE_RESET,
        PROBE_MATCH_ROM,
        PROBE_ROM_BYTES,
        PROBE_COMMAND,
        CONVERT_CHECK,
        READ_SCRATCHPAD,
        // Once, between the two rounds:
        CONVERTING,
    };

    struct Device {
        std::uint64_t rom = 0;  // family code in the low byte, CRC in the high
        std::int16_t primary = 0;
        std::uint16_t status = 0;
        std::uint8_t unseen = 0;  // failed searches in a row that did not find it
    };

    struct Scan {
        Device devices[SLOT_COUNT];
        std::size_t count = 0;  // slots in use, missing devices included
        std::uint16_t bus_status = 0;
        bool complete = true;  // false if devices may have been overlooked
    };

    bool finish();
    bool finish_without_devices(std::uint16_t bus_status);
    // Reset the bus and go on to `next`. True if the acquisition ends here
    // because no device answered or the line is shorted.
    bool reset_then(State next);
    // Give the published devices that scan_ lacks a slot, as far as there are
    // free slots: marked missing, or stale if the scan was not complete
    // (after a failed search only MAX_UNSEEN times in a row).
    void keep_known_devices();
    static bool same_present_devices(const Scan& a, const Scan& b);
    void update_age();
    // These two return true if the acquisition ends here.
    bool search_bit();
    bool end_search_pass();
    // Keep the lowest ROM IDs, in ascending order.
    void add_device(std::uint64_t rom);
    // Make room at `at`, where the device belongs by ROM. The last one drops
    // out if all slots are taken.
    void insert_device(std::size_t at, const Device& device);
    // Where a ROM is, or belongs, in scan_.
    std::size_t position_of(std::uint64_t rom) const;
    enum class Round : std::uint8_t { CONVERT, READ };

    // Start a round over all probes. False if there is none.
    bool begin_round(Round round);
    // Address the next DS18B20, from index_ on; false if none is left. A probe
    // that did not start its conversion is not read.
    bool select_probe();
    void take_scratchpad();

    OneWireBus& bus_;
    Clock& clock_;
    State state_ = State::IDLE;
    bool started_ = false;
    bool shorted_ = false;  // no reset until the line is high again
    std::uint32_t started_us_ = 0;
    std::uint32_t converting_us_ = 0;
    Scan scan_;       // being acquired
    Scan published_;  // last completed
    std::uint16_t generation_ = 0;  // changes with the set of present devices
    std::uint16_t age_ms_ = 65535;
    std::uint32_t age_mark_us_ = 0;  // clock when age_ms_ was last advanced

    std::uint64_t search_rom_ = 0;
    int search_passes_ = 0;
    int search_bit_ = 0;
    int branch_ = -1;       // bit where this pass takes the 1 branch
    int next_branch_ = -1;  // the same for the next pass; -1 when done

    Round round_ = Round::CONVERT;
    std::size_t index_ = 0;  // device being addressed
    std::size_t byte_ = 0;
    std::uint8_t scratchpad_[SCRATCHPAD_BYTES] = {};
};

}  // namespace ro::node
