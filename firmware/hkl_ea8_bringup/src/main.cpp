/**
 * @file main.cpp
 * @brief Bench bring-up probe (MVP) for the main controller, Hankerila HKL-EA8
 *        (ADR-0014). Not the controller runtime.
 *
 * Boot order:
 *  1. I2C master start, then relay expander 0x24 written to 0xFF (all relays off;
 *     active-low port, reference README safety finding 1). Nothing comes earlier.
 *  2. Relay port read back, reset reason and strap latch recorded.
 *  3. Console (UART0 via the CH340, 115200 8N1) and one read-only report.
 *  4. Task watchdog (5 s, panic) subscribed for the loop task.
 *
 * The probe never energizes a relay, drives a GPIO or writes the DAC. RS485 is
 * driven only by the beacon (rs485.cpp) and while ``rs485 tx``/``rs485 echo`` runs;
 * Ethernet starts only on ``eth``.
 */
#include <Arduino.h>

#include <ctype.h>
#include <stdarg.h>
#include <string.h>

#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "i2c_bus.h"
#include "probe_out.h"
#include "probes.h"
#include "soc/gpio_reg.h"
#include "soc/soc.h"

namespace {

constexpr size_t kLineMax = 64;
constexpr uint32_t kWdtTimeoutMs = 5000;

/** Items firmware cannot see; the owner observes or measures them. */
constexpr const char *kNotCovered =
    "relay_no_com_open_at_power_on,relay_release_on_power_loss,relay_state_during_reset,"
    "terminal_labels,i2c_idle_voltage,input_thresholds_and_isolation,"
    "rs485_termination_bias_polarity,supply_range";

bool s_wdt_subscribed = false;
esp_err_t s_wdt_config = ESP_OK;
int s_report_no = 0;
char s_line[kLineMax];
size_t s_line_len = 0;

void prompt() { Serial.print("hkl-ea8> "); }

void run_report() {
    s_report_no++;
    probe("report.begin", "%d", s_report_no);
    probe("report.format", "%d", kProbeFormatVersion);
    probe("report.board", "hankerila_hkl_ea8");
    probe_boot();
    probe_build();
    probe_chip();
    probe_heap();
    probe("wdt.config_result", "%d", static_cast<int>(s_wdt_config));
    probe("wdt.loop_subscribed", "%d", s_wdt_subscribed ? 1 : 0);
    probe_i2c_scan();
    probe_relay_port();
    probe_inputs();
    probe_ads1115();
    probe_mcp4725();
    probe_rs485();
    probe("report.not_covered", "%s", kNotCovered);
    probe("report.end", "%d", s_report_no);
}

void cmd_help() {
    say("commands:");
    say("  help            this text");
    say("  report          rerun all read-only probes (boot.* is the stored boot record)");
    say("  inputs watch    print X1-X8 changes (PCF8574 0x26); any key exits");
    say("  relay off       write 0xFF to the relay expander (all off) and read it back");
    say("  eth | eth off   start the LAN8720, wait up to 15 s for link and DHCP; stop");
    say("  rs485 tx <b> <f>    send 0x55 for 3 s at baud b, f = 8N1 or 8E1; count self-heard");
    say("  rs485 echo <b> <f>  echo every received chunk after 5 ms idle; any key exits");
    say("  rs485 beacon on [ms] | off   beacon frame every ms (default 1000) at 19200 8E1");
    say("this probe never energizes a relay");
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
    if (strcmp(line, "help") == 0) {
        cmd_help();
    } else if (strcmp(line, "report") == 0) {
        run_report();
    } else if (strcmp(line, "inputs watch") == 0) {
        cmd_inputs_watch();
    } else if (strcmp(line, "relay off") == 0) {
        cmd_relay_off();
    } else if (strcmp(line, "eth") == 0) {
        cmd_eth();
    } else if (strcmp(line, "eth off") == 0) {
        cmd_eth_off();
    } else if (strncmp(line, "rs485 ", 6) == 0) {
        cmd_rs485(line + 6);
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

void start_watchdog() {
    esp_task_wdt_config_t cfg = {};
    cfg.timeout_ms = kWdtTimeoutMs;
    cfg.idle_core_mask = 1U << 0;  // CPU0 idle task only, as the core's sdkconfig
    cfg.trigger_panic = true;
    s_wdt_config = esp_task_wdt_reconfigure(&cfg);
    if (s_wdt_config == ESP_ERR_INVALID_STATE) {
        s_wdt_config = esp_task_wdt_init(&cfg);
    }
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
    if (s_wdt_subscribed) {
        esp_task_wdt_reset();
    }
    rs485_service();  // every wait and loop passes here, so the beacon keeps its cadence
}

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
    g_boot.bus_ok = i2c::begin();
    g_boot.relay_off_rc = i2c::relay_all_off();  // first bus action: all relays off
    g_boot.relay_off_us = esp_timer_get_time();
    g_boot.readback_ok = i2c::read_bytes(i2c::kRelayAddr, &g_boot.readback, 1) == 1;
    g_boot.reset_reason = static_cast<int>(esp_reset_reason());
    g_boot.strap_raw = REG_READ(GPIO_STRAP_REG);
    Serial.setTxBufferSize(4096);
    Serial.begin(115200);
    Serial.print("\r\n");  // end the ROM boot log line
    say("ro-hkl-ea8-bringup: bench probe (MVP), not the controller runtime");
    probe("boot.banner", "ro-hkl-ea8-bringup");
    rs485_idle_begin();  // release the bus: an unconfigured GPIO13 makes the transceiver drive
    rs485_beacon_begin();
    start_watchdog();
    run_report();
    cmd_help();
    prompt();
}

void loop() {
    feed();
    poll_console();
    delay(1);
}
