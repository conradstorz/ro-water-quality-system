// A 1-Wire bus with fake DS18B20s, simulated at the level of bus commands.
// It replays the bytes it is given and computes no CRC of its own.
#pragma once

#include <array>
#include <cstdint>
#include <cstdlib>
#include <string>
#include <vector>

#include "ro_hal.hpp"

class FakeOneWireBus final : public ro::node::OneWireBus {
public:
    explicit FakeOneWireBus(ro::node::Clock& clock) : clock_(clock) {}

    // Attach the probe "ROM:SCRATCHPAD" (hex, wire order), or change what the
    // attached probe with that ROM holds after its next conversion.
    bool set_probe(const std::string& text) {
        Probe probe;
        if (text.size() != 35 || text[16] != ':' ||
            !parse_hex(text.substr(0, 16), probe.rom.data(), probe.rom.size()) ||
            !parse_hex(text.substr(17), probe.next.data(), probe.next.size())) {
            return false;
        }
        for (Probe& attached : probes_) {
            if (attached.rom == probe.rom) {
                attached.next = probe.next;
                return true;
            }
        }
        probes_.push_back(probe);
        return true;
    }

    // Break the bus: a presence pulse still comes, but afterwards the line reads
    // all ones ("mute") or all zeros ("stuck-low").
    bool set_fault(const std::string& name) {
        fault_ = name == "mute" ? Fault::MUTE : Fault::STUCK_LOW;
        return name == "mute" || name == "stuck-low";
    }

    bool reset() override {
        for (Probe& probe : probes_) {
            probe.selected = true;
        }
        mode_ = Mode::ROM_COMMAND;
        position_ = 0;
        return !probes_.empty() || fault_ != Fault::NONE;
    }

    void write_byte(std::uint8_t value) override {
        switch (mode_) {
            case Mode::ROM_COMMAND:
                position_ = 0;
                mode_ = value == 0xF0   ? Mode::SEARCH
                        : value == 0x55 ? Mode::MATCH
                        : value == 0xCC ? Mode::FUNCTION
                                        : Mode::IDLE;
                break;
            case Mode::MATCH:
                for (Probe& probe : probes_) {
                    probe.selected = probe.selected && probe.rom[position_] == value;
                }
                if (++position_ == 8) {
                    mode_ = Mode::FUNCTION;
                }
                break;
            case Mode::FUNCTION:
                position_ = 0;
                mode_ = value == 0xBE ? Mode::READ : Mode::IDLE;
                for (Probe& probe : probes_) {
                    if (value == 0x44 && probe.selected) {
                        probe.converting = true;
                        probe.started_us = clock_.now_us();
                    }
                }
                break;
            default:
                break;
        }
    }

    std::uint8_t read_byte() override {
        if (fault_ != Fault::NONE) {
            return fault_ == Fault::MUTE ? 0xFF : 0x00;
        }
        std::uint8_t line = 0xFF;  // pulled up when nobody answers
        if (mode_ == Mode::READ && position_ < 9) {
            for (Probe& probe : probes_) {
                if (probe.selected) {
                    line &= scratchpad(probe)[position_];
                }
            }
            ++position_;
        }
        return line;
    }

    Triplet triplet(bool direction) override {
        if (fault_ != Fault::NONE) {
            const bool line = fault_ == Fault::MUTE;
            return {line, line, line || direction};
        }
        bool id_bit = true;
        bool complement = true;
        const auto bit_of = [this](const Probe& probe) {
            return ((probe.rom[position_ / 8] >> (position_ % 8)) & 1) != 0;
        };
        const bool searching = mode_ == Mode::SEARCH && position_ < 64;
        for (const Probe& probe : probes_) {
            if (searching && probe.selected) {
                id_bit = id_bit && bit_of(probe);
                complement = complement && !bit_of(probe);
            }
        }
        const bool taken = id_bit == complement ? (id_bit || direction) : id_bit;
        if (searching) {
            for (Probe& probe : probes_) {
                probe.selected = probe.selected && bit_of(probe) == taken;
            }
            ++position_;
        }
        return {id_bit, complement, taken};
    }

private:
    using Scratchpad = std::array<std::uint8_t, 9>;
    enum class Mode { IDLE, ROM_COMMAND, SEARCH, MATCH, FUNCTION, READ };

    enum class Fault { NONE, MUTE, STUCK_LOW };

    // The longest conversion the datasheet allows, at 12 bits.
    static constexpr std::uint32_t CONVERSION_US = 750000;

    struct Probe {
        std::array<std::uint8_t, 8> rom{};
        // 85 degC with a good CRC, as after power-on.
        Scratchpad held{0x50, 0x05, 0x4B, 0x46, 0x7F, 0xFF, 0x0C, 0x10, 0x1C};
        Scratchpad next{};
        bool selected = false;
        bool converting = false;
        std::uint32_t started_us = 0;
    };

    // Changes only once the conversion is over, so reading early shows.
    const Scratchpad& scratchpad(Probe& probe) {
        if (probe.converting && clock_.now_us() - probe.started_us >= CONVERSION_US) {
            probe.converting = false;
            probe.held = probe.next;
        }
        return probe.held;
    }

    static bool parse_hex(const std::string& text, std::uint8_t* bytes, std::size_t size) {
        if (text.size() != 2 * size ||
            text.find_first_not_of("0123456789abcdefABCDEF") != std::string::npos) {
            return false;
        }
        for (std::size_t i = 0; i < size; ++i) {
            bytes[i] = static_cast<std::uint8_t>(
                std::strtoul(text.substr(2 * i, 2).c_str(), nullptr, 16));
        }
        return true;
    }

    ro::node::Clock& clock_;
    std::vector<Probe> probes_;
    Mode mode_ = Mode::IDLE;
    std::size_t position_ = 0;
    Fault fault_ = Fault::NONE;
};
