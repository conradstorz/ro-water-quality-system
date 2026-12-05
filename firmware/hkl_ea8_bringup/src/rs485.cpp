/**
 * @file rs485.cpp
 * @brief On-command RS485 tests on UART1: ``rs485 tx`` and ``rs485 echo``.
 *
 * The board's MS2548 transceiver switches direction by itself (no DE/RE pin from
 * the ESP32; reference README "RS485"), so the probe only writes and reads UART1.
 * This is the only file that uses Serial1, and the bus is driven only while one of
 * these commands runs.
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

volatile uint32_t s_uart_errors = 0;
bool s_uart_open = false;
uint32_t s_open_baud = 0;
SerialConfig s_open_config = SERIAL_8N1;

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

void rs485_echo(const Rs485Args &a) {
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
    probe("rs485.echo_rx_bytes", "%" PRIu32, rx_total);
    probe("rs485.echo_tx_bytes", "%" PRIu32, tx_total);
    probe("rs485.echo_chunks", "%" PRIu32, chunks);
    probe("rs485.self_heard_bytes", "%" PRIu32, self_heard);
    probe("rs485.uart_errors", "%" PRIu32, s_uart_errors);
}

void rs485_tx(const Rs485Args &a) {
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
    probe("rs485.tx_bytes", "%" PRIu32, tx);
    probe("rs485.self_heard_bytes", "%" PRIu32, heard);
    probe("rs485.self_heard_0x55", "%" PRIu32, heard_55);
    probe("rs485.uart_errors", "%" PRIu32, s_uart_errors);
}

}  // namespace

void rs485_idle_begin() {
    // Project link settings; nothing is transmitted until an rs485 command runs.
    start_uart(19200, SERIAL_8E1);
    probe("rs485.idle_uart", "rx:%d,tx:%d,19200,8E1", kRs485Rx, kRs485Tx);
}

void cmd_rs485(const char *arg) {
    Rs485Args a;
    if (strncmp(arg, "echo ", 5) == 0 && parse_args(arg + 5, a)) {
        rs485_echo(a);
    } else if (strncmp(arg, "tx ", 3) == 0 && parse_args(arg + 3, a)) {
        rs485_tx(a);
    } else {
        probe("rs485.refused", "usage:rs485 echo|tx <baud> <8N1|8E1>");
    }
}
