/**
 * @file probes_io.cpp
 * @brief On-command probes: WS2812, buzzer, TF card, RS485 echo and transmit.
 *
 * Pins are attached by pin_policy; this file only uses the resulting
 * peripherals (Serial1, SD_MMC).
 */
#include <Arduino.h>
#include <FS.h>
#include <SD_MMC.h>

#include <inttypes.h>
#include <stdlib.h>
#include <string.h>

#include "pin_policy.h"
#include "probe_out.h"
#include "probes.h"

namespace {

constexpr uint8_t kRgbLevel = 25;  // about 10 % of 255
constexpr uint32_t kRgbStepMs = 500;
constexpr uint32_t kBuzzHz = 1000;
constexpr uint32_t kBuzzMs = 200;
constexpr uint32_t kEchoIdleUs = 5000;
constexpr uint32_t kTxPatternMs = 3000;
constexpr size_t kEchoBufBytes = 256;

volatile uint32_t s_uart_errors = 0;

struct Rs485Args {
    uint32_t baud = 0;
    uint32_t config = 0;
    const char *fmt = "";
    unsigned bits_per_char = 10;
};

/** Parse "<baud> <8N1|8E1>". @return true if valid. */
bool parse_rs485_args(const char *s, Rs485Args &out) {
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

void open_uart(const Rs485Args &a) {
    s_uart_errors = 0;
    pp::rs485_begin(a.baud, a.config);
    Serial1.setRxFIFOFull(1);  // bytes reach available() at once, for the idle timer
    Serial1.onReceiveError([](hardwareSerial_error_t) { s_uart_errors = s_uart_errors + 1; });
}

/** Read and drop everything heard within the guard window after a transmit. */
uint32_t drain_self_heard(const Rs485Args &a) {
    uint32_t n = 0;
    const uint32_t t0 = micros();
    while (micros() - t0 < guard_us(a)) {
        while (Serial1.available() > 0) {
            Serial1.read();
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
            self_heard += drain_self_heard(a);
        }
        feed();
        delay(1);  // let lower-priority tasks on this core run
    }
    pp::rs485_end();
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
    const uint32_t t1 = micros();
    while (micros() - t1 < guard_us(a)) {
        while (Serial1.available() > 0) {
            if (Serial1.read() == 0x55) {
                heard_55++;
            }
            heard++;
        }
    }
    pp::rs485_end();
    probe("rs485.tx_bytes", "%" PRIu32, tx);
    probe("rs485.self_heard_bytes", "%" PRIu32, heard);
    probe("rs485.self_heard_0x55", "%" PRIu32, heard_55);
    probe("rs485.uart_errors", "%" PRIu32, s_uart_errors);
}

const char *card_type_name(sdcard_type_t t) {
    switch (t) {
    case CARD_NONE: return "none";
    case CARD_MMC: return "mmc";
    case CARD_SD: return "sdsc";
    case CARD_SDHC: return "sdhc";
    default: return "unknown";
    }
}

void sd_write_test() {
    static const char kPath[] = "/probe.txt";
    static const char kText[] = "ro-controller-bringup sd write test\n";
    File f = SD_MMC.open(kPath, FILE_WRITE);
    if (!f) {
        probe("sd.write", "open_failed");
        return;
    }
    const size_t wrote = f.print(kText);
    f.close();
    probe("sd.write", "bytes:%u", static_cast<unsigned>(wrote));
    char back[sizeof(kText)] = {};
    f = SD_MMC.open(kPath, FILE_READ);
    if (!f) {
        probe("sd.readback", "open_failed");
    } else {
        const size_t got = f.readBytes(back, sizeof(back) - 1);
        f.close();
        probe("sd.readback", "bytes:%u,match:%d", static_cast<unsigned>(got),
              strcmp(back, kText) == 0 ? 1 : 0);
    }
    probe("sd.delete", "%d", SD_MMC.remove(kPath) ? 1 : 0);
}

}  // namespace

void cmd_rgb() {
    struct Step {
        const char *name;
        uint8_t r, g, b;
    };
    static const Step kSteps[] = {{"red", kRgbLevel, 0, 0},
                                  {"green", 0, kRgbLevel, 0},
                                  {"blue", 0, 0, kRgbLevel},
                                  {"white", kRgbLevel, kRgbLevel, kRgbLevel},
                                  {"off", 0, 0, 0}};
    for (const Step &s : kSteps) {
        probe("rgb.step", "%s", s.name);
        pp::rgb_write(s.r, s.g, s.b);
        wait_ms(kRgbStepMs);
    }
    probe("rgb.done", "1");
}

void cmd_buzz() {
    const bool ok = pp::buzzer_tone(kBuzzHz, kBuzzMs);
    probe("buzz.result", "attached:%d,hz:%" PRIu32 ",ms:%" PRIu32, ok ? 1 : 0, kBuzzHz, kBuzzMs);
}

void cmd_sd(bool write_test) {
    if (!pp::sd_mount()) {
        probe("sd.mount", "failed");
        pp::sd_unmount();
        return;
    }
    probe("sd.mount", "ok,mode:1bit");
    probe("sd.card_type", "%s", card_type_name(SD_MMC.cardType()));
    probe("sd.card_size", "%" PRIu64, SD_MMC.cardSize());
    probe("sd.total_bytes", "%" PRIu64, SD_MMC.totalBytes());
    probe("sd.used_bytes", "%" PRIu64, SD_MMC.usedBytes());
    File root = SD_MMC.open("/");
    if (root && root.isDirectory()) {
        unsigned count = 0;
        for (File e = root.openNextFile(); e; e = root.openNextFile()) {
            count++;
            e.close();
            feed();
        }
        probe("sd.root_entries", "%u", count);
    } else {
        probe("sd.root_entries", "open_failed");
    }
    if (root) {
        root.close();
    }
    if (write_test) {
        sd_write_test();
    }
    pp::sd_unmount();
    probe("sd.unmount", "1");
}

void cmd_rs485(const char *arg) {
    Rs485Args a;
    if (strncmp(arg, "echo ", 5) == 0 && parse_rs485_args(arg + 5, a)) {
        rs485_echo(a);
    } else if (strncmp(arg, "tx ", 3) == 0 && parse_rs485_args(arg + 3, a)) {
        rs485_tx(a);
    } else {
        probe("rs485.refused", "usage:rs485 echo|tx <baud> <8N1|8E1>");
    }
}
