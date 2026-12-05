/**
 * @file input_frame.h
 * @brief The RS485 input frame. Plain C++ (no Arduino), so host_test/logic_cli.cpp
 *        builds it on the PC and the host tests compare it byte for byte with
 *        ro_tools.rs485_monitor.
 *
 * 26 bytes, integers little-endian:
 *
 *     0   0xF8   reserved Modbus address (248-255): no Modbus device takes a frame
 *                for a request to it
 *     1   0xB6   input frame marker (the bring-up probe's beacon is 0xB5)
 *     2   version
 *     3   reason: 0 heartbeat, 1 input change, 2 boot, 3 fault flags changed
 *     4   sequence number, u32, 0 at boot, +1 per frame of any reason
 *     8   uptime in ms, u32 (when the change was accepted, for a change)
 *     12  active inputs, bit n = X(n+1) active
 *     13  changed inputs (reason 1), else 0
 *     14  flags: bit 0 the last input read failed, bit 1 the boot relay all-off
 *         write was not acknowledged
 *     15  reset reason of this boot (esp_reset_reason_t)
 *     16  accepted input changes since boot, u32 (one per input per change)
 *     20  heartbeat period in ms, u16
 *     22  failed input reads since boot, u16 (saturates)
 *     24  CRC-16/Modbus over bytes 0-23, low byte first
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace frame {

constexpr uint8_t kMagic0 = 0xF8;
constexpr uint8_t kMagic1 = 0xB6;
constexpr uint8_t kVersion = 1;
constexpr size_t kBytes = 26;

enum Reason : uint8_t { kHeartbeat = 0, kChange = 1, kBoot = 2, kFlags = 3 };

constexpr uint8_t kFlagReadFailed = 0x01;
constexpr uint8_t kFlagRelayOffNack = 0x02;

struct Fields {
    uint8_t reason;
    uint32_t seq;
    uint32_t uptime_ms;
    uint8_t active;
    uint8_t changed;
    uint8_t flags;
    uint8_t reset_reason;
    uint32_t change_count;
    uint16_t period_ms;
    uint16_t read_errors;
};

/** CRC-16/Modbus (reflected poly 0xA001, init 0xFFFF). */
inline uint16_t crc16_modbus(const uint8_t *p, size_t n) {
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < n; i++) {
        crc ^= p[i];
        for (int b = 0; b < 8; b++) {
            crc = (crc & 1U) ? static_cast<uint16_t>((crc >> 1) ^ 0xA001U)
                             : static_cast<uint16_t>(crc >> 1);
        }
    }
    return crc;
}

inline void put_le(uint8_t *p, uint32_t v, size_t n) {
    for (size_t i = 0; i < n; i++) {
        p[i] = static_cast<uint8_t>(v >> (8 * i));
    }
}

/** Build one frame into @p out (kBytes long). */
inline void encode(const Fields &f, uint8_t *out) {
    out[0] = kMagic0;
    out[1] = kMagic1;
    out[2] = kVersion;
    out[3] = f.reason;
    put_le(&out[4], f.seq, 4);
    put_le(&out[8], f.uptime_ms, 4);
    out[12] = f.active;
    out[13] = f.changed;
    out[14] = f.flags;
    out[15] = f.reset_reason;
    put_le(&out[16], f.change_count, 4);
    put_le(&out[20], f.period_ms, 2);
    put_le(&out[22], f.read_errors, 2);
    put_le(&out[24], crc16_modbus(out, 24), 2);
}

}  // namespace frame
