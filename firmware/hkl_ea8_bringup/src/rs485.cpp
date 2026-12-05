/**
 * @file rs485.cpp
 * @brief RS485 on UART1: the beacon, and the on-command tests ``rs485 tx`` and
 *        ``rs485 echo``.
 *
 * The board's MS2548 transceiver switches direction by itself (no DE/RE pin from
 * the ESP32; reference README "RS485"), so the probe only writes and reads UART1.
 * This is the only file that uses Serial1. The bus is driven only by the beacon
 * and while ``rs485 tx`` or ``rs485 echo`` runs (the beacon pauses meanwhile).
 *
 * The beacon is one 24-byte frame every period (default 1 s) at 19200 8E1, for
 * ``ro-tools rs485-monitor`` (layout in host_tools/src/ro_tools/rs485_monitor.py).
 * Its first byte, 0xF8, is a reserved Modbus address (248-255), so no Modbus
 * device on the bus takes a beacon for a request to it.
 *
 * The echo contract is the archived Waveshare probe's, so ``ro-tools rs485-echo``
 * works unchanged: every received chunk is sent back once the line has been idle
 * for 5 ms; bytes heard during our own transmit, or within three character times
 * plus 1 ms after it, are counted as self-heard and not echoed.
 */
#include <Arduino.h>

#include <inttypes.h>
#include <stdlib.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "probe_out.h"
#include "probes.h"

namespace {

/* MS2548 U22: DI from GPIO13, RO through buffer U23 to GPIO14 (S, D). */
constexpr int kRs485Rx = 14;
constexpr int kRs485Tx = 13;
constexpr size_t kRxBufferBytes = 1024;
constexpr size_t kEchoBufBytes = 256;
constexpr uint32_t kEchoIdleUs = 5000;
constexpr uint32_t kTxPatternMs = 3000;

constexpr uint32_t kBeaconBaud = 19200;
constexpr SerialConfig kBeaconConfig = SERIAL_8E1;
constexpr uint8_t kBeaconMagic0 = 0xF8;  // reserved Modbus address
constexpr uint8_t kBeaconMagic1 = 0xB5;
constexpr uint8_t kBeaconVersion = 1;
constexpr uint8_t kBeaconPattern[4] = {0x00, 0xFF, 0x55, 0xAA};
constexpr size_t kBeaconBytes = 24;
constexpr uint32_t kBeaconDefaultMs = 1000;
constexpr uint32_t kBeaconMinMs = 100;
constexpr uint32_t kBeaconMaxMs = 60000;

volatile uint32_t s_uart_errors = 0;
bool s_uart_open = false;
uint32_t s_open_baud = 0;
SerialConfig s_open_config = SERIAL_8N1;

bool s_test_running = false;  ///< rs485 tx/echo owns UART1; the beacon waits
bool s_beacon_on = false;
uint32_t s_beacon_period_ms = kBeaconDefaultMs;
uint32_t s_beacon_seq = 0;
uint32_t s_beacon_due_ms = 0;

struct Rs485Args {
    uint32_t baud = 0;
    SerialConfig config = SERIAL_8N1;
    const char *fmt = "";
    unsigned bits_per_char = 10;
};

/** Parse "<baud> <8N1|8E1>". @return true if valid. */
bool parse_args(const char *s, Rs485Args &out) {
    char *end = nullptr;
    const unsigned long baud = strtoul(s, &end, 10);
    if (end == s || *end != ' ' || baud < 1200 || baud > 115200) {
        return false;
    }
    const char *fmt = end + 1;
    if (strcmp(fmt, "8N1") == 0) {
        out.config = SERIAL_8N1;
        out.fmt = "8N1";
        out.bits_per_char = 10;
    } else if (strcmp(fmt, "8E1") == 0) {
        out.config = SERIAL_8E1;
        out.fmt = "8E1";
        out.bits_per_char = 11;
    } else {
        return false;
    }
    out.baud = static_cast<uint32_t>(baud);
    return true;
}

/** Guard window after our own transmit: three character times plus 1 ms. */
uint32_t guard_us(const Rs485Args &a) {
    return 3U * a.bits_per_char * 1000000U / a.baud + 1000U;
}

/** Start UART1 (or restart it with new settings). Its TX idles high = bus released. */
void start_uart(uint32_t baud, SerialConfig config) {
    if (s_uart_open && baud == s_open_baud && config == s_open_config) {
        return;
    }
    if (s_uart_open) {
        Serial1.end();
    }
    Serial1.setRxBufferSize(kRxBufferBytes);  // only takes effect before begin()
    Serial1.begin(baud, config, kRs485Rx, kRs485Tx);
    Serial1.setRxFIFOFull(1);  // bytes reach available() at once, for the idle timer
    Serial1.onReceiveError([](hardwareSerial_error_t) { s_uart_errors = s_uart_errors + 1; });
    s_uart_open = true;
    s_open_baud = baud;
    s_open_config = config;
}

void open_uart(const Rs485Args &a) {
    start_uart(a.baud, a.config);
    while (Serial1.available() > 0) {
        Serial1.read();  // drop whatever the idle UART collected from the bus
    }
    s_uart_errors = 0;
    probe("rs485.uart", "rx:%d,tx:%d,%" PRIu32 ",%s", kRs485Rx, kRs485Tx, a.baud, a.fmt);
}

/**
 * End of a test: UART1 stays open. Serial1.end() releases GPIO13, and the
 * auto-direction transceiver then sends a 0x00 onto the bus (bench, 2026-12-04).
 */
void close_uart() {}

/** Read and drop everything heard within the guard window. @return bytes dropped. */
uint32_t drain_self_heard(const Rs485Args &a, uint32_t *count_55) {
    uint32_t n = 0;
    const uint32_t t0 = micros();
    while (micros() - t0 < guard_us(a)) {
        while (Serial1.available() > 0) {
            if (Serial1.read() == 0x55 && count_55 != nullptr) {
                (*count_55)++;
            }
            n++;
        }
    }
    return n;
}

/** CRC-16/Modbus (reflected poly 0xA001, init 0xFFFF). */
uint16_t crc16_modbus(const uint8_t *p, size_t n) {
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < n; i++) {
        crc ^= p[i];
        for (int b = 0; b < 8; b++) {
            crc = (crc & 1U) ? static_cast<uint16_t>((crc >> 1) ^ 0xA001U) : crc >> 1;
        }
    }
    return crc;
}

void put_le(uint8_t *p, uint32_t v, size_t n) {
    for (size_t i = 0; i < n; i++) {
        p[i] = static_cast<uint8_t>(v >> (8 * i));
    }
}

/** Queue one beacon (24 bytes fit the 128-byte TX FIFO; this never blocks). */
void beacon_send() {
    start_uart(kBeaconBaud, kBeaconConfig);  // back to the beacon settings after a test
    uint8_t f[kBeaconBytes];
    f[0] = kBeaconMagic0;
    f[1] = kBeaconMagic1;
    f[2] = kBeaconVersion;
    f[3] = static_cast<uint8_t>(g_boot.reset_reason);
    put_le(&f[4], s_beacon_seq, 4);
    put_le(&f[8], millis(), 4);
    put_le(&f[12], static_cast<uint32_t>(heap_caps_get_free_size(MALLOC_CAP_8BIT)), 4);
    put_le(&f[16], s_beacon_period_ms, 2);
    memcpy(&f[18], kBeaconPattern, sizeof(kBeaconPattern));
    put_le(&f[22], crc16_modbus(f, 22), 2);
    Serial1.write(f, sizeof(f));
    s_beacon_seq++;
}

void probe_beacon_state() {
    probe("rs485.beacon", "%s,%" PRIu32 ",8E1,period_ms:%" PRIu32 ",sent:%" PRIu32,
          s_beacon_on ? "on" : "off", kBeaconBaud, s_beacon_period_ms, s_beacon_seq);
}

void cmd_beacon(const char *arg) {
    if (strcmp(arg, "off") == 0) {
        s_beacon_on = false;
    } else if (strcmp(arg, "on") == 0) {
        s_beacon_on = true;
    } else if (strncmp(arg, "on ", 3) == 0) {
        char *end = nullptr;
        const unsigned long ms = strtoul(arg + 3, &end, 10);
        if (end == arg + 3 || *end != '\0' || ms < kBeaconMinMs || ms > kBeaconMaxMs) {
            probe("rs485.refused", "usage:rs485 beacon on [100..60000 ms] | off");
            return;
        }
        s_beacon_period_ms = static_cast<uint32_t>(ms);
        s_beacon_on = true;
    } else {
        probe("rs485.refused", "usage:rs485 beacon on [100..60000 ms] | off");
        return;
    }
    s_beacon_due_ms = millis();
    probe_beacon_state();
}

void rs485_echo(const Rs485Args &a) {
    s_test_running = true;
    open_uart(a);
    say("rs485 echo: every chunk is sent back after 5 ms idle; any console key exits");
    probe("rs485.echo_mode", "%" PRIu32 ",%s", a.baud, a.fmt);
    uint8_t buf[kEchoBufBytes];
    size_t n = 0;
    uint32_t last_rx_us = micros();
    uint32_t rx_total = 0;
    uint32_t tx_total = 0;
    uint32_t self_heard = 0;
    uint32_t chunks = 0;
    while (!key_pressed()) {
        while (Serial1.available() > 0 && n < sizeof(buf)) {
            buf[n++] = static_cast<uint8_t>(Serial1.read());
            rx_total++;
            last_rx_us = micros();
        }
        if (n > 0 && (micros() - last_rx_us >= kEchoIdleUs || n == sizeof(buf))) {
            Serial1.write(buf, n);
            Serial1.flush();  // wait until the last stop bit has left
            tx_total += static_cast<uint32_t>(n);
            chunks++;
            n = 0;
            self_heard += drain_self_heard(a, nullptr);
        }
        feed();
        delay(1);  // let lower-priority tasks on this core run
    }
    close_uart();
    s_test_running = false;
    probe("rs485.echo_rx_bytes", "%" PRIu32, rx_total);
    probe("rs485.echo_tx_bytes", "%" PRIu32, tx_total);
    probe("rs485.echo_chunks", "%" PRIu32, chunks);
    probe("rs485.self_heard_bytes", "%" PRIu32, self_heard);
    probe("rs485.uart_errors", "%" PRIu32, s_uart_errors);
}

void rs485_tx(const Rs485Args &a) {
    s_test_running = true;
    open_uart(a);
    probe("rs485.tx_mode", "%" PRIu32 ",%s,pattern:0x55,ms:%" PRIu32, a.baud, a.fmt,
          kTxPatternMs);
    uint8_t chunk[32];
    memset(chunk, 0x55, sizeof(chunk));
    uint32_t tx = 0;
    uint32_t heard = 0;
    uint32_t heard_55 = 0;
    const uint32_t t0 = millis();
    while (millis() - t0 < kTxPatternMs) {
        tx += static_cast<uint32_t>(Serial1.write(chunk, sizeof(chunk)));
        while (Serial1.available() > 0) {
            if (Serial1.read() == 0x55) {
                heard_55++;
            }
            heard++;
        }
        feed();
    }
    Serial1.flush();
    heard += drain_self_heard(a, &heard_55);
    close_uart();
    s_test_running = false;
    probe("rs485.tx_bytes", "%" PRIu32, tx);
    probe("rs485.self_heard_bytes", "%" PRIu32, heard);
    probe("rs485.self_heard_0x55", "%" PRIu32, heard_55);
    probe("rs485.uart_errors", "%" PRIu32, s_uart_errors);
}

}  // namespace

void rs485_idle_begin() {
    // Project link settings; nothing is transmitted until the beacon or a test starts.
    start_uart(kBeaconBaud, kBeaconConfig);
    probe("rs485.idle_uart", "rx:%d,tx:%d,19200,8E1", kRs485Rx, kRs485Tx);
}

void rs485_beacon_begin() {
    s_beacon_on = true;
    s_beacon_due_ms = millis();
    probe_beacon_state();
}

void rs485_service() {
    if (!s_beacon_on || s_test_running) {
        return;
    }
    const uint32_t now = millis();
    if (static_cast<int32_t>(now - s_beacon_due_ms) < 0) {
        return;
    }
    // Keep the cadence; after a long stall (or a test) restart it from now.
    s_beacon_due_ms += s_beacon_period_ms;
    if (static_cast<int32_t>(now - s_beacon_due_ms) >= 0) {
        s_beacon_due_ms = now + s_beacon_period_ms;
    }
    beacon_send();
}

void probe_rs485() { probe_beacon_state(); }

void cmd_rs485(const char *arg) {
    Rs485Args a;
    if (strncmp(arg, "beacon ", 7) == 0) {
        cmd_beacon(arg + 7);
    } else if (strncmp(arg, "echo ", 5) == 0 && parse_args(arg + 5, a)) {
        rs485_echo(a);
    } else if (strncmp(arg, "tx ", 3) == 0 && parse_args(arg + 3, a)) {
        rs485_tx(a);
    } else {
        probe("rs485.refused", "usage:rs485 echo|tx <baud> <8N1|8E1> | beacon on [ms]|off");
    }
}
