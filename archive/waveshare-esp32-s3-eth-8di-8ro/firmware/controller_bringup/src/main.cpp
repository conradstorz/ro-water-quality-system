/**
 * @file main.cpp
 * @brief Bench bring-up probe for the main-controller board, Waveshare
 *        ESP32-S3-ETH-8DI-8RO. Not the controller runtime (issue #22).
 *
 * Boot order:
 *  1. Boot snapshot (relay expander regs 0-3, reset reason, strap latch), before
 *     any expander write.
 *  2. Expander init: output register 0x00 (all relays off, vendor assumption),
 *     then all pins as outputs, each step read back.
 *  3. Native USB console, DI inputs, one read-only report.
 *  4. Task watchdog (5 s, panic) subscribed for the loop task; fed by the loop.
 *
 * Then a line console on Serial (native USB CDC). Relays need ``arm`` then
 * ``arm YES``; radios, RGB, buzzer, TF card and RS485 run only on command.
 */
#include <Arduino.h>

#include <ctype.h>
#include <stdarg.h>
#include <string.h>

#include "esp_task_wdt.h"
#include "pin_policy.h"
#include "probe_out.h"
#include "probes.h"

namespace {

constexpr size_t kLineMax = 64;
constexpr uint32_t kWdtTimeoutMs = 5000;
constexpr uint32_t kHostWaitMs = 3000;
constexpr uint32_t kBootDebounceMs = 20;

/** Items firmware cannot see; the owner observes or measures them. */
constexpr const char *kNotCovered =
    "relay_leds_clicks_no_nc_continuity,relay_state_at_power_on,relay_state_during_reset,"
    "relay_state_in_download_mode,relay_state_while_flashing,di_wetting_voltage,"
    "power_topology_usb_only,usb_plus_dc_supply,rs485_termination_jumper,"
    "rs485_ab_polarity_and_bias,"
    "rtc_battery_retention,"
    "pin_header_mapping";

bool s_wdt_subscribed = false;
bool s_wdt_configured = false;
esp_err_t s_wdt_config = ESP_OK;
int s_report_no = 0;
bool s_arm_prompted = false;
char s_line[kLineMax];
size_t s_line_len = 0;
int s_boot_stable = 1;
int s_boot_raw = 1;
uint32_t s_boot_changed_ms = 0;

void prompt() { Serial.print("controller> "); }

void run_report() {
    s_report_no++;
    probe("report.begin", "%d", s_report_no);
    probe("report.format", "%d", kProbeFormatVersion);
    probe("report.board", "waveshare_esp32_s3_eth_8di_8ro");
    probe_boot_snapshot();
    probe_build();
    probe_reset();
    probe_chip_and_mac();
    probe_flash();
    probe_psram();
    probe_heap();
    probe_temperature();
    probe_strap();
    probe_efuse();
    probe_wdt_config();
    pp::print_policy();
    probe_i2c_scan();
    probe_tca9554();
    probe_rtc();
    probe_di();
    probe("report.armed", "%d", pp::is_armed() ? 1 : 0);
    probe("report.not_covered", "%s", kNotCovered);
    probe("report.end", "%d", s_report_no);
}

void cmd_help() {
    say("commands:");
    say("  help                 this text");
    say("  report               rerun all read-only probes (boot.* is the stored snapshot)");
    say("  di watch             print debounced DI1-DI8 and BOOT changes; any key exits");
    say("  rgb                  WS2812 red, green, blue, white, off at about 10 %%");
    say("  buzz                 buzzer 200 ms at 1 kHz");
    say("  sd | sd write        mount TF card 1-bit and list; write/read/delete /probe.txt");
    say("  eth | eth off        start W5500, wait for DHCP up to 15 s (no sockets); stop");
    say("  wifi                 passive Wi-Fi scan: count, RSSI, channel only");
    say("  ble                  passive BLE scan 5 s: count and RSSI histogram only");
    say("  rs485 echo <b> <f>   echo mode on UART1, f = 8N1 or 8E1; any key exits");
    say("  rs485 tx <b> <f>     send 0x55 for 3 s, count self-heard bytes");
    say("  modbus read <unit> <3|4> <addr> <count>");
    say("                       one Modbus RTU read (FC03/FC04 only), 19200 8E1 on UART1");
    say("  modbus poll <n> [ms] n FC04 reads of the protocol input block; any key stops");
    say("  arm, then arm YES    unlock relay, wdt test and rtc set commands");
    say("  relay <1-8>          (armed) that relay on 1 s, then off");
    say("  relay sweep          (armed) CH1..CH8, 1 s on, 1 s off; any key stops");
    say("  relay hold <1-8>     (armed) that relay on until 'relay off' or reset");
    say("  relay off            all relays off (always allowed)");
    say("  wdt test <1-8>       (armed) set that relay, stop feeding the task watchdog");
    say("  rtc set <unix>       (armed) write RTC time (UTC)");
    say("  disarm               disarm and all relays off");
}

void handle(char *line) {
    while (*line == ' ') {
        line++;
    }
    size_t len = strlen(line);
    while (len > 0 && line[len - 1] == ' ') {
        line[--len] = '\0';
    }
    if (len == 0) {
        return;
    }
    const bool was_prompted = s_arm_prompted;
    s_arm_prompted = false;
    if (strcmp(line, "help") == 0) {
        cmd_help();
    } else if (strcmp(line, "report") == 0) {
        run_report();
    } else if (strcmp(line, "di watch") == 0) {
        cmd_di_watch();
    } else if (strcmp(line, "rgb") == 0) {
        cmd_rgb();
    } else if (strcmp(line, "buzz") == 0) {
        cmd_buzz();
    } else if (strcmp(line, "sd") == 0) {
        cmd_sd(false);
    } else if (strcmp(line, "sd write") == 0) {
        cmd_sd(true);
    } else if (strcmp(line, "eth") == 0) {
        cmd_eth();
    } else if (strcmp(line, "eth off") == 0) {
        cmd_eth_off();
    } else if (strcmp(line, "wifi") == 0) {
        cmd_wifi();
    } else if (strcmp(line, "ble") == 0) {
        cmd_ble();
    } else if (strncmp(line, "rs485 ", 6) == 0) {
        cmd_rs485(line + 6);
    } else if (strcmp(line, "modbus") == 0) {
        cmd_modbus("");
    } else if (strncmp(line, "modbus ", 7) == 0) {
        cmd_modbus(line + 7);
    } else if (strcmp(line, "arm") == 0) {
        s_arm_prompted = true;
        say("WARNING: nothing may be connected to the relay terminals, the board must be on "
            "USB-C power only, and the vendor firmware must be replaced. Type: arm YES");
        probe("arm.state", "prompted");
    } else if (strcmp(line, "arm YES") == 0) {
        if (!was_prompted) {
            probe("arm.refused", "type_arm_first");
            return;
        }
        pp::arm();
        probe("arm.state", "armed");
    } else if (strcmp(line, "disarm") == 0) {
        pp::disarm();
        probe("arm.state", "disarmed");
    } else if (strncmp(line, "relay ", 6) == 0) {
        cmd_relay(line + 6);
    } else if (strncmp(line, "wdt test ", 9) == 0) {
        cmd_wdt_test(line + 9);
    } else if (strncmp(line, "rtc set ", 8) == 0) {
        cmd_rtc_set(line + 8);
    } else {
        probe("console.unknown", "%s", line);
    }
}

void poll_console() {
    while (Serial.available() > 0) {
        const int c = Serial.read();
        if (c == '\r' || c == '\n') {
            if (s_line_len == 0) {
                continue;
            }
            Serial.print("\r\n");
            s_line[s_line_len] = '\0';
            s_line_len = 0;
            handle(s_line);
            prompt();
        } else if ((c == 0x08 || c == 0x7F) && s_line_len > 0) {
            s_line_len--;
            Serial.print("\b \b");
        } else if (c >= 0 && isprint(c) && s_line_len + 1 < sizeof(s_line)) {
            s_line[s_line_len++] = static_cast<char>(c);
            Serial.write(static_cast<uint8_t>(c));
        }
    }
}

void poll_boot_button() {
    const uint32_t now = millis();
    const int raw = pp::boot_level();
    if (raw != s_boot_raw) {
        s_boot_raw = raw;
        s_boot_changed_ms = now;
    } else if (raw != s_boot_stable && now - s_boot_changed_ms >= kBootDebounceMs) {
        s_boot_stable = raw;
        probe("boot_button.event", "gpio:%d,level:%d,ms:%lu", pp::kBootGpio, raw,
              static_cast<unsigned long>(now));
    }
}

void start_watchdog() {
    esp_task_wdt_config_t cfg = {};
    cfg.timeout_ms = kWdtTimeoutMs;
    cfg.idle_core_mask = 1U << 0;  // as the core's sdkconfig: CPU0 idle task only
    cfg.trigger_panic = true;
    s_wdt_config = esp_task_wdt_reconfigure(&cfg);
    if (s_wdt_config == ESP_ERR_INVALID_STATE) {
        s_wdt_config = esp_task_wdt_init(&cfg);
    }
    s_wdt_configured = true;
    s_wdt_subscribed = esp_task_wdt_add(nullptr) == ESP_OK;
}

}  // namespace

void probe(const char *key, const char *fmt, ...) {
    char value[512];
    va_list ap;
    va_start(ap, fmt);
    const int n = vsnprintf(value, sizeof(value), fmt, ap);
    va_end(ap);
    Serial.print("PROBE ");
    Serial.print(key);
    Serial.print('=');
    Serial.print(value);
    if (n >= static_cast<int>(sizeof(value))) {
        Serial.print("...TRUNCATED");  // never lose part of a value silently
    }
    Serial.print("\r\n");
    feed();
}

void say(const char *fmt, ...) {
    char text[512];
    va_list ap;
    va_start(ap, fmt);
    const int n = vsnprintf(text, sizeof(text), fmt, ap);
    va_end(ap);
    Serial.print(text);
    if (n >= static_cast<int>(sizeof(text))) {
        Serial.print("...TRUNCATED");
    }
    Serial.print("\r\n");
    feed();
}

void feed() {
    if (s_wdt_subscribed && !wdt_starving()) {
        esp_task_wdt_reset();
    }
}

bool wdt_subscribed() { return s_wdt_subscribed; }

int wdt_config_result() { return s_wdt_configured ? static_cast<int>(s_wdt_config) : -1; }

void wait_ms(uint32_t ms) {
    const uint32_t t0 = millis();
    while (millis() - t0 < ms) {
        const uint32_t left = ms - (millis() - t0);
        delay(left < 50U ? left : 50U);
        feed();
    }
}

bool key_pressed() {
    while (Serial.available() > 0) {
        const int c = Serial.read();
        if (c != '\r' && c != '\n') {
            return true;
        }
    }
    return false;
}

void setup() {
    pp::capture_boot_snapshot();  // first: nothing has written the expander yet
    pp::expander_init();          // all relays off as early as possible
    Serial.setTxBufferSize(4096);
    Serial.begin(115200);
    pp::inputs_begin();
    s_boot_raw = s_boot_stable = pp::boot_level();
    const uint32_t t0 = millis();
    while (!Serial && millis() - t0 < kHostWaitMs) {
        delay(10);
    }
    say("ro-controller-bringup: bench probe, not the controller runtime");
    probe("boot.banner", "ro-controller-bringup");
    run_report();
    start_watchdog();
    probe("wdt.loop_subscribed", "%d", s_wdt_subscribed ? 1 : 0);
    cmd_help();
    prompt();
}

void loop() {
    feed();
    poll_console();
    poll_boot_button();
    delay(1);
}
