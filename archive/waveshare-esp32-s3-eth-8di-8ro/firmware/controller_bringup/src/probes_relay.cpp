/**
 * @file probes_relay.cpp
 * @brief Armed relay commands and the task-watchdog relay test.
 *
 * Every write goes through pp::relay_set(), which builds a whole output byte with
 * at most one bit set and reads it back. Relays never follow the DI inputs.
 */
#include <Arduino.h>

#include <stdlib.h>
#include <string.h>

#include "pin_policy.h"
#include "probe_out.h"
#include "probes.h"

namespace {

constexpr uint32_t kPulseOnMs = 1000;
constexpr uint32_t kSweepOffMs = 1000;
/** Auto-off deadline for a pulse: fires only if the loop fails to switch off. */
constexpr uint32_t kPulseDeadlineMs = 1500;

volatile bool s_starving = false;

/** Parse a channel 1-8. @return channel, or 0 if invalid. */
int parse_channel(const char *arg) {
    char *end = nullptr;
    const long ch = strtol(arg, &end, 10);
    if (end == arg || *end != '\0' || ch < 1 || ch > pp::kRelayChannels) {
        return 0;
    }
    return static_cast<int>(ch);
}

/** Write and report. @return true on success. */
bool set_and_report(const char *key, int channel) {
    uint8_t rb = 0;
    const pp::RelayStatus st = pp::relay_set(channel, &rb);
    probe(key, "ch:%d,status:%s,readback:0x%02x", channel, pp::relay_status_name(st), rb);
    return st == pp::RelayStatus::kOk;
}

/** On for kPulseOnMs with the auto-off deadline armed, then off. */
void pulse(int channel) {
    pp::relay_deadline_start(kPulseDeadlineMs);
    if (set_and_report("relay.on", channel)) {
        wait_ms(kPulseOnMs);
    }
    set_and_report("relay.off", 0);
    pp::relay_deadline_cancel();
}

bool refuse_if_unarmed(const char *key) {
    if (!pp::is_armed()) {
        probe(key, "not_armed");
        return true;
    }
    if (!pp::expander_ok()) {
        probe(key, "expander_fault");
        return true;
    }
    return false;
}

void cmd_sweep() {
    if (refuse_if_unarmed("relay.sweep_refused")) {
        return;
    }
    probe("relay.sweep", "begin");
    for (int ch = 1; ch <= pp::kRelayChannels; ch++) {
        if (key_pressed()) {
            probe("relay.sweep_stopped_before", "%d", ch);
            break;
        }
        probe("relay.active", "%d", ch);
        pulse(ch);
        wait_ms(kSweepOffMs);
    }
    set_and_report("relay.off", 0);
    probe("relay.sweep", "end");
}

}  // namespace

bool wdt_starving() { return s_starving; }

void cmd_relay(const char *arg) {
    if (strcmp(arg, "off") == 0) {
        pp::relay_deadline_cancel();
        set_and_report("relay.off", 0);
        return;
    }
    if (strcmp(arg, "sweep") == 0) {
        cmd_sweep();
        return;
    }
    if (strncmp(arg, "hold ", 5) == 0) {
        const int ch = parse_channel(arg + 5);
        if (ch == 0) {
            probe("relay.refused", "bad_channel");
            return;
        }
        if (refuse_if_unarmed("relay.refused")) {
            return;
        }
        pp::relay_deadline_cancel();
        set_and_report("relay.hold", ch);
        say("relay held until 'relay off', 'disarm' or reset");
        return;
    }
    const int ch = parse_channel(arg);
    if (ch == 0) {
        probe("relay.refused", "bad_argument");
        return;
    }
    if (refuse_if_unarmed("relay.refused")) {
        return;
    }
    pulse(ch);
}

void cmd_wdt_test(const char *arg) {
    const int ch = parse_channel(arg);
    if (ch == 0) {
        probe("wdt.test_refused", "bad_channel");
        return;
    }
    if (refuse_if_unarmed("wdt.test_refused")) {
        return;
    }
    if (!wdt_subscribed()) {
        probe("wdt.test_refused", "loop_not_subscribed");
        return;
    }
    pp::relay_deadline_cancel();
    if (!set_and_report("wdt.test_relay", ch)) {
        set_and_report("relay.off", 0);
        return;
    }
    probe("wdt.test", "starving:ch:%d,expect_task_wdt_reset_within_s:%d", ch,
          CONFIG_ESP_TASK_WDT_TIMEOUT_S);
    say("after the reset, reconnect and run 'report': boot.tca9554_reg1_output shows the bit");
    s_starving = true;
    for (;;) {
        delay(100);  // no feed: the task watchdog panics and resets the chip
    }
}
