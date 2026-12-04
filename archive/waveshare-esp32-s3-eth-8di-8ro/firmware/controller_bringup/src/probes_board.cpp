/**
 * @file probes_board.cpp
 * @brief I2C scan, relay expander state, PCF85063 RTC, digital inputs.
 *
 * All bus and pin access goes through pin_policy. PCF85063 register layout is
 * from the NXP PCF85063A datasheet (control 0x00-0x03, time 0x04-0x0A; seconds
 * bit 7 = OS, oscillator stopped); the board wiring is vendor data, unverified.
 */
#include <Arduino.h>

#include <inttypes.h>
#include <stdlib.h>
#include <time.h>

#include "pin_policy.h"
#include "probe_out.h"
#include "probes.h"

namespace {

constexpr uint8_t kRtcRegCount = 11;  // 0x00-0x0A
constexpr uint8_t kRtcRegSeconds = 0x04;
constexpr uint32_t kDebounceMs = 20;

uint8_t from_bcd(uint8_t v) { return static_cast<uint8_t>((v >> 4) * 10 + (v & 0x0F)); }
uint8_t to_bcd(int v) { return static_cast<uint8_t>(((v / 10) << 4) | (v % 10)); }

/** Read and print one RTC sample. @return seconds-of-day, or -1 on error. */
long rtc_sample(const char *key) {
    uint8_t r[kRtcRegCount] = {};
    if (!pp::i2c_read(pp::kRtcAddress, 0x00, r, sizeof(r))) {
        probe(key, "no_ack");
        return -1;
    }
    // Assumes 24 h mode (control_1 bit 1 = 0, printed) and years 2000-2099.
    const int sec = from_bcd(r[4] & 0x7F);
    const int min = from_bcd(r[5] & 0x7F);
    const int hour = from_bcd(r[6] & 0x3F);
    probe(key, "20%02d-%02d-%02d %02d:%02d:%02d,os:%d,raw:%02x%02x%02x%02x%02x%02x%02x",
          from_bcd(r[10]), from_bcd(r[9] & 0x1F), from_bcd(r[7] & 0x3F), hour, min, sec,
          (r[4] >> 7) & 1, r[4], r[5], r[6], r[7], r[8], r[9], r[10]);
    return static_cast<long>(hour) * 3600L + min * 60L + sec;
}

}  // namespace

void probe_i2c_scan() {
    uint8_t found[16] = {};
    const int n = pp::i2c_scan(found, static_cast<int>(sizeof(found)));
    char list[16 * 5 + 1] = "";
    size_t pos = 0;
    for (int i = 0; i < n && pos + 6 < sizeof(list); i++) {
        pos += static_cast<size_t>(
            snprintf(list + pos, sizeof(list) - pos, "%s0x%02x", i ? "," : "", found[i]));
    }
    probe("i2c.scan", "%s", n > 0 ? list : "none");
    probe("i2c.scan_count", "%d", n);
}

void probe_tca9554() {
    const pp::ExpanderInit &in = pp::expander_init_result();
    probe("tca9554.init_ran", "%d", in.ran ? 1 : 0);
    probe("tca9554.init_write_output", "value:0x00,ack:%d", in.output_ack ? 1 : 0);
    probe("tca9554.init_readback_output", "0x%02x,match:%d", in.output_readback,
          in.output_match ? 1 : 0);
    if (in.config_attempted) {
        probe("tca9554.init_write_config", "value:0x00,ack:%d", in.config_ack ? 1 : 0);
        probe("tca9554.init_readback_config", "0x%02x,match:%d", in.config_readback,
              in.config_match ? 1 : 0);
    } else {
        probe("tca9554.init_write_config", "not_attempted");
    }
    probe("tca9554.ok", "%d", pp::expander_ok() ? 1 : 0);
    probe("tca9554.shutdown_handler", "%d", in.shutdown_handler ? 1 : 0);
    probe("tca9554.auto_off_timer", "%d", in.auto_off_timer ? 1 : 0);
    probe("tca9554.auto_off_fired", "%" PRIu32, pp::relay_deadline_fired());
    for (uint8_t r = 0; r < pp::kExpanderRegs; r++) {
        char key[32];
        snprintf(key, sizeof(key), "tca9554.now_reg%u", r);
        uint8_t v = 0;
        if (pp::expander_read(r, v)) {
            probe(key, "0x%02x", v);
        } else {
            probe(key, "no_ack");
        }
    }
}

void probe_rtc() {
    uint8_t c[4] = {};
    if (!pp::i2c_read(pp::kRtcAddress, 0x00, c, sizeof(c))) {
        probe("rtc.present", "0");
        probe("rtc.int_level", "%d", pp::rtc_int_level());
        return;
    }
    probe("rtc.present", "1");
    probe("rtc.control_1", "0x%02x", c[0]);
    probe("rtc.control_2", "0x%02x", c[1]);
    probe("rtc.offset", "0x%02x", c[2]);
    probe("rtc.ram_byte", "0x%02x", c[3]);
    const long t1 = rtc_sample("rtc.time_1");
    wait_ms(1500);
    const long t2 = rtc_sample("rtc.time_2");
    if (t1 >= 0 && t2 >= 0) {
        long d = t2 - t1;
        if (d < 0) {
            d += 86400L;
        }
        probe("rtc.delta_s", "%ld", d);
    }
    uint8_t s = 0;
    if (pp::i2c_read(pp::kRtcAddress, kRtcRegSeconds, &s, 1)) {
        probe("rtc.os_flag", "%d", (s >> 7) & 1);
    }
    probe("rtc.int_level", "%d", pp::rtc_int_level());
}

void cmd_rtc_set(const char *arg) {
    if (!pp::is_armed()) {
        probe("rtc.set_refused", "not_armed");
        return;
    }
    char *end = nullptr;
    const long long unix_s = strtoll(arg, &end, 10);
    if (end == arg || *end != '\0' || unix_s < 0) {
        probe("rtc.set_refused", "bad_argument");
        return;
    }
    const time_t t = static_cast<time_t>(unix_s);
    struct tm tm_utc = {};
    gmtime_r(&t, &tm_utc);
    const int year = tm_utc.tm_year + 1900;
    if (year < 2000 || year > 2099) {
        probe("rtc.set_refused", "year_out_of_range:%d", year);
        return;
    }
    // Seconds with OS = 0 (clears the oscillator-stop flag), 24 h hours.
    const uint8_t regs[7] = {to_bcd(tm_utc.tm_sec), to_bcd(tm_utc.tm_min), to_bcd(tm_utc.tm_hour),
                             to_bcd(tm_utc.tm_mday), static_cast<uint8_t>(tm_utc.tm_wday),
                             to_bcd(tm_utc.tm_mon + 1), to_bcd(year - 2000)};
    const bool ok = pp::rtc_write(kRtcRegSeconds, regs, sizeof(regs));
    probe("rtc.set", "unix:%lld,ack:%d", unix_s, ok ? 1 : 0);
    rtc_sample("rtc.set_readback");
}

void probe_di() {
    for (int i = 0; i < pp::kDiCount; i++) {
        char key[24];
        snprintf(key, sizeof(key), "di.di%d", i + 1);
        probe(key, "gpio:%d,level:%d", pp::kDiGpio[i], pp::di_level(i));
    }
    probe("di.pull", "up");
    probe("di.boot_gpio0", "%d", pp::boot_level());
}

void cmd_di_watch() {
    say("di watch: inputs only, relays never follow them; any key exits");
    probe("di.watch", "begin");
    constexpr int kInputs = pp::kDiCount + 1;  // DI1-DI8, then GPIO0
    int stable[kInputs];
    int last_raw[kInputs];
    uint32_t changed_at[kInputs];
    for (int i = 0; i < kInputs; i++) {
        stable[i] = i < pp::kDiCount ? pp::di_level(i) : pp::boot_level();
        last_raw[i] = stable[i];
        changed_at[i] = millis();
    }
    while (!key_pressed()) {
        const uint32_t now = millis();
        for (int i = 0; i < kInputs; i++) {
            const int raw = i < pp::kDiCount ? pp::di_level(i) : pp::boot_level();
            if (raw != last_raw[i]) {
                last_raw[i] = raw;
                changed_at[i] = now;
            } else if (raw != stable[i] && now - changed_at[i] >= kDebounceMs) {
                stable[i] = raw;
                if (i < pp::kDiCount) {
                    probe("di.event", "di:%d,gpio:%d,level:%d,ms:%" PRIu32, i + 1,
                          pp::kDiGpio[i], raw, now);
                } else {
                    probe("boot_button.event", "gpio:%d,level:%d,ms:%" PRIu32, pp::kBootGpio,
                          raw, now);
                }
            }
        }
        feed();
        delay(1);
    }
    probe("di.watch", "end");
}
