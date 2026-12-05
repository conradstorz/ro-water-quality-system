/**
 * @file main.cpp
 * @brief Input monitor for the main controller, Hankerila HKL-EA8 (ADR-0014):
 *        watches inputs X1-X8 and broadcasts every change on RS485. Bench tool,
 *        not the controller runtime.
 *
 * Boot order:
 *  1. I2C master start, then relay expander 0x24 written to 0xFF (all relays off;
 *     active-low port, reference README safety finding 1). Nothing comes earlier.
 *  2. Console (UART0 via the CH340, 115200 8N1).
 *  3. UART1 (RS485, GPIO13 TX / GPIO14 RX) opened at 19200 8E1 and never closed:
 *     a released GPIO13 makes the auto-direction transceiver drive the bus
 *     (reference README "RS485").
 *  4. First input read taken as the starting state; a boot frame is sent.
 *  5. Task watchdog (5 s, panic) for the loop task.
 *
 * Then, forever: read PCF8574 0x26 every 5 ms; an input change is accepted once
 * the new level has held for 20 ms (debounce.h) and sent at once as a change frame
 * (input_frame.h); a heartbeat frame carries the full state every second. A failed
 * read keeps the last accepted state, sets flag bit 0 and sends a flags frame; the
 * hardwired interlocks remain the protection (safety finding 3).
 *
 * It never energizes a relay, drives a GPIO, writes the DAC or the input expander.
 */
#include <Arduino.h>

#include <inttypes.h>

#include "debounce.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "i2c_bus.h"
#include "input_frame.h"

namespace {

constexpr int kRs485Rx = 14;
constexpr int kRs485Tx = 13;
constexpr uint32_t kRs485Baud = 19200;
constexpr size_t kRs485TxBufferBytes = 1024;  // a burst of changes never blocks
constexpr uint32_t kPollMs = 5;
constexpr uint32_t kDebounceMs = 20;
constexpr uint32_t kHeartbeatMs = 1000;
constexpr uint32_t kWdtTimeoutMs = 5000;

InputDebouncer s_debounce(kDebounceMs);
uint32_t s_seq = 0;
uint32_t s_change_count = 0;
uint16_t s_read_errors = 0;
uint8_t s_flags = 0;
uint8_t s_reset_reason = 0;
uint32_t s_last_poll_ms = 0;
uint32_t s_last_heartbeat_ms = 0;

/** Read X1-X8. @return true on success; @p active bit n = X(n+1) active. */
bool read_inputs(uint8_t *active) {
    uint8_t raw = 0xFF;
    if (!i2c::read_byte(i2c::kInputAddr, &raw)) {
        return false;
    }
    *active = static_cast<uint8_t>(~raw);  // an active input reads LOW
    return true;
}

void print_inputs(uint8_t active) {
    for (int i = 0; i < 8; i++) {
        Serial.printf(" X%d=%d", i + 1, (active >> i) & 1);
    }
}

/** Send one frame on RS485 and echo it to the console. */
void send(frame::Reason reason, uint8_t changed, uint32_t uptime_ms) {
    frame::Fields f{};
    f.reason = reason;
    f.seq = s_seq++;
    f.uptime_ms = uptime_ms;
    f.active = s_debounce.state();
    f.changed = changed;
    f.flags = s_flags;
    f.reset_reason = s_reset_reason;
    f.change_count = s_change_count;
    f.period_ms = static_cast<uint16_t>(kHeartbeatMs);
    f.read_errors = s_read_errors;
    uint8_t out[frame::kBytes];
    frame::encode(f, out);
    Serial1.write(out, sizeof(out));
    if (reason == frame::kHeartbeat) {
        return;  // keep the console readable: changes, faults and boot only
    }
    static const char *const kNames[] = {"heartbeat", "change", "boot", "flags"};
    Serial.printf("FRAME seq=%" PRIu32 " t=%" PRIu32 " %s changed=0x%02x flags=0x%02x",
                  f.seq, f.uptime_ms, kNames[reason], changed, s_flags);
    print_inputs(f.active);
    Serial.print("\r\n");
}

void poll(uint32_t now) {
    uint8_t active = 0;
    const bool ok = read_inputs(&active);
    const uint8_t flags = ok ? (s_flags & ~frame::kFlagReadFailed)
                             : (s_flags | frame::kFlagReadFailed);
    if (!ok && s_read_errors < UINT16_MAX) {
        s_read_errors++;
    }
    if (flags != s_flags) {
        s_flags = flags;
        send(frame::kFlags, 0, now);
    }
    if (!ok) {
        return;  // keep the last accepted state
    }
    const uint8_t changed = s_debounce.update(active, now);
    if (changed != 0) {
        s_change_count += static_cast<uint32_t>(__builtin_popcount(changed));
        send(frame::kChange, changed, now);
    }
}

void start_watchdog() {
    esp_task_wdt_config_t cfg = {};
    cfg.timeout_ms = kWdtTimeoutMs;
    cfg.idle_core_mask = 1U << 0;
    cfg.trigger_panic = true;
    if (esp_task_wdt_reconfigure(&cfg) == ESP_ERR_INVALID_STATE) {
        esp_task_wdt_init(&cfg);
    }
    esp_task_wdt_add(nullptr);
}

}  // namespace

void setup() {
    const bool bus_ok = i2c::begin();
    const uint8_t relay_rc = i2c::relay_all_off();  // first bus action: all relays off
    s_reset_reason = static_cast<uint8_t>(esp_reset_reason());
    if (!bus_ok || relay_rc != 0) {
        s_flags |= frame::kFlagRelayOffNack;
    }
    Serial.begin(115200);
    Serial.print("\r\nro-hkl-ea8-input-monitor: X1-X8 changes on RS485 19200 8E1"
                 " (bench tool, not the controller runtime)\r\n");
    Serial.printf("relay all-off write rc=%u, reset reason %u\r\n", relay_rc, s_reset_reason);
    Serial1.setTxBufferSize(kRs485TxBufferBytes);  // only takes effect before begin()
    Serial1.begin(kRs485Baud, SERIAL_8E1, kRs485Rx, kRs485Tx);
    const uint32_t now = millis();
    uint8_t active = 0;
    if (!read_inputs(&active)) {
        s_flags |= frame::kFlagReadFailed;
        s_read_errors++;
        active = 0;
    }
    s_debounce.reset(active, now);
    send(frame::kBoot, 0, now);
    s_last_poll_ms = now;
    s_last_heartbeat_ms = now;
    start_watchdog();
}

void loop() {
    esp_task_wdt_reset();
    const uint32_t now = millis();
    if (now - s_last_poll_ms >= kPollMs) {
        s_last_poll_ms = now;
        poll(now);
    }
    if (now - s_last_heartbeat_ms >= kHeartbeatMs) {
        s_last_heartbeat_ms += kHeartbeatMs;
        if (now - s_last_heartbeat_ms >= kHeartbeatMs) {
            s_last_heartbeat_ms = now;  // fell behind (bus timeouts): restart cadence
        }
        send(frame::kHeartbeat, 0, now);
    }
    while (Serial.available() > 0) {
        if (Serial.read() == '\r') {  // Enter on the console prints the current state
            Serial.printf("STATE t=%" PRIu32 " flags=0x%02x changes=%" PRIu32
                          " read_errors=%u",
                          now, s_flags, s_change_count, s_read_errors);
            print_inputs(s_debounce.state());
            Serial.print("\r\n");
        }
    }
    delay(1);
}
