/**
 * @file probes.cpp
 * @brief Read-only probes and console commands of the HKL-EA8 bring-up probe.
 *
 * Values are raw evidence (register bytes, counts, codes), never conclusions.
 * No function here writes the I2C bus except through i2c::relay_all_off().
 */
#include <Arduino.h>
#include <ETH.h>
#include <esp_arduino_version.h>

#include <inttypes.h>

#include "esp_chip_info.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_idf_version.h"
#include "esp_mac.h"
#include "esp_system.h"
#include "i2c_bus.h"
#include "probe_out.h"
#include "probes.h"
#include "sdkconfig.h"

BootRecord g_boot = {};

namespace {

/* LAN8720A wiring (vendor demo and schematic, reference README "ESP32 pin map"). */
constexpr int32_t kPhyAddr = 0;
constexpr int kPhyMdc = 23;
constexpr int kPhyMdio = 18;
constexpr int kPhyPowerPin = -1;  // no PHY power pin
constexpr uint32_t kEthWaitMs = 15000;
constexpr uint32_t kInputPollMs = 20;

bool s_eth_started = false;

const char *reset_reason_name(int r) {
    switch (static_cast<esp_reset_reason_t>(r)) {
    case ESP_RST_UNKNOWN: return "unknown";
    case ESP_RST_POWERON: return "poweron";
    case ESP_RST_EXT: return "ext";
    case ESP_RST_SW: return "sw";
    case ESP_RST_PANIC: return "panic";
    case ESP_RST_INT_WDT: return "int_wdt";
    case ESP_RST_TASK_WDT: return "task_wdt";
    case ESP_RST_WDT: return "wdt";
    case ESP_RST_DEEPSLEEP: return "deepsleep";
    case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_SDIO: return "sdio";
    default: return "other";
    }
}

/** Print a byte as hex plus its bits P7..P0. */
void probe_byte(const char *key, uint8_t v) {
    char bits[9];
    for (int i = 0; i < 8; i++) {
        bits[i] = ((v >> (7 - i)) & 1U) ? '1' : '0';
    }
    bits[8] = '\0';
    probe(key, "0x%02x,p7..p0:%s", v, bits);
}

bool read_one(uint8_t addr, uint8_t *v) { return i2c::read_bytes(addr, v, 1) == 1; }

}  // namespace

void probe_boot() {
    probe("boot.reset_reason", "%d:%s", g_boot.reset_reason, reset_reason_name(g_boot.reset_reason));
    probe("boot.strap_raw", "0x%08" PRIx32, g_boot.strap_raw);
    probe("boot.i2c_begin_ok", "%d", g_boot.bus_ok ? 1 : 0);
    probe("boot.relay_all_off_rc", "%u", static_cast<unsigned>(g_boot.relay_off_rc));
    probe("boot.relay_all_off_us", "%" PRId64, g_boot.relay_off_us);
    if (g_boot.readback_ok) {
        probe_byte("boot.relay_port_readback", g_boot.readback);
    } else {
        probe("boot.relay_port_readback", "no_ack");
    }
}

void probe_build() {
    probe("build.arduino_version", "%s", ESP_ARDUINO_VERSION_STR);
    probe("build.idf_version", "%s", esp_get_idf_version());
    probe("build.compile", "%s %s", __DATE__, __TIME__);
    probe("build.env", "hkl_ea8_bringup");
    probe("build.sdk_flash_mode", "%s", CONFIG_ESPTOOLPY_FLASHMODE);
    probe("build.sdk_flash_size", "%s", CONFIG_ESPTOOLPY_FLASHSIZE);
    probe("uptime.ms", "%" PRIu32, static_cast<uint32_t>(millis()));
}

void probe_chip() {
    esp_chip_info_t info = {};
    esp_chip_info(&info);
    probe("chip.model", "%d", static_cast<int>(info.model));
    probe("chip.revision", "%u", static_cast<unsigned>(info.revision));
    probe("chip.cores", "%u", static_cast<unsigned>(info.cores));
    probe("chip.features", "0x%08" PRIx32, info.features);
    probe("chip.cpu_mhz", "%" PRIu32, getCpuFrequencyMhz());
    uint8_t mac[6] = {};
    if (esp_read_mac(mac, ESP_MAC_WIFI_STA) == ESP_OK) {
        probe("chip.mac_wifi_sta", "%02x:%02x:%02x:%02x:%02x:%02x", mac[0], mac[1], mac[2],
              mac[3], mac[4], mac[5]);
    }
    uint32_t size = 0;
    const esp_err_t err = esp_flash_get_size(nullptr, &size);
    if (err == ESP_OK) {
        probe("flash.size_bytes", "%" PRIu32, size);
    } else {
        probe("flash.size_bytes", "error:%s", esp_err_to_name(err));
    }
}

void probe_heap() {
    probe("heap.free", "%u", static_cast<unsigned>(heap_caps_get_free_size(MALLOC_CAP_8BIT)));
    probe("heap.min_free", "%u",
          static_cast<unsigned>(heap_caps_get_minimum_free_size(MALLOC_CAP_8BIT)));
    probe("heap.psram_total", "%u",
          static_cast<unsigned>(heap_caps_get_total_size(MALLOC_CAP_SPIRAM)));
}

void probe_i2c_scan() {
    // Read-based scan: a one-byte read is harmless on every device expected here.
    char found[200] = "";
    size_t len = 0;
    int count = 0;
    for (uint8_t a = 0x08; a <= 0x77; a++) {
        uint8_t v = 0;
        if (read_one(a, &v)) {
            count++;
            len += static_cast<size_t>(
                snprintf(found + len, sizeof(found) - len, "%s0x%02x", count > 1 ? "," : "", a));
            if (len >= sizeof(found)) {
                break;
            }
        }
        feed();
    }
    probe("i2c.scan_count", "%d", count);
    probe("i2c.scan_found", "%s", count > 0 ? found : "none");
}

void probe_relay_port() {
    uint8_t v = 0;
    if (read_one(i2c::kRelayAddr, &v)) {
        probe_byte("relay.port_levels", v);  // 0xff = all pins high = all relays off
    } else {
        probe("relay.port_levels", "no_ack");
    }
}

void probe_inputs() {
    uint8_t v = 0;
    if (read_one(i2c::kInputAddr, &v)) {
        probe_byte("inputs.port_levels", v);  // bit low = input active (vendor demo)
    } else {
        probe("inputs.port_levels", "no_ack");
    }
}

void probe_ads1115() {
    static const char *const kNames[4] = {"conversion", "config", "lo_thresh", "hi_thresh"};
    for (uint8_t r = 0; r < 4; r++) {
        char key[40];
        snprintf(key, sizeof(key), "ads1115.reg%u_%s", static_cast<unsigned>(r), kNames[r]);
        uint16_t v = 0;
        if (i2c::ads_read_reg(r, &v)) {
            probe(key, "0x%04x", v);
        } else {
            probe(key, "no_ack");
        }
    }
}

void probe_mcp4725() {
    // MCP4725 read: status, DAC register (2 bytes), EEPROM (2 bytes). No write.
    uint8_t b[5] = {};
    const size_t got = i2c::read_bytes(i2c::kDacAddr, b, sizeof(b));
    if (got != sizeof(b)) {
        probe("mcp4725.read", "got:%u", static_cast<unsigned>(got));
        return;
    }
    probe("mcp4725.raw", "%02x %02x %02x %02x %02x", b[0], b[1], b[2], b[3], b[4]);
    probe("mcp4725.status_rdy", "%u", static_cast<unsigned>((b[0] >> 7) & 1U));
    probe("mcp4725.status_por", "%u", static_cast<unsigned>((b[0] >> 6) & 1U));
    probe("mcp4725.dac_pd", "%u", static_cast<unsigned>((b[0] >> 1) & 3U));
    probe("mcp4725.dac_code", "%u", static_cast<unsigned>((b[1] << 4) | (b[2] >> 4)));
    probe("mcp4725.eeprom_pd", "%u", static_cast<unsigned>((b[3] >> 5) & 3U));
    probe("mcp4725.eeprom_code", "%u", static_cast<unsigned>(((b[3] & 0x0FU) << 8) | b[4]));
}

void cmd_relay_off() {
    probe("relay.all_off_rc", "%u", static_cast<unsigned>(i2c::relay_all_off()));
    probe_relay_port();
}

void cmd_inputs_watch() {
    say("inputs watch: X1-X8 = P0-P7 of 0x26, a low bit = active; any key exits");
    uint8_t last = 0;
    bool have = read_one(i2c::kInputAddr, &last);
    if (have) {
        probe_byte("inputs.watch_start", last);
    } else {
        probe("inputs.watch_start", "no_ack");
    }
    while (!key_pressed()) {
        uint8_t v = 0;
        const bool ok = read_one(i2c::kInputAddr, &v);
        if (ok && (!have || v != last)) {
            char key[48];
            snprintf(key, sizeof(key), "inputs.change_ms_%lu", static_cast<unsigned long>(millis()));
            probe_byte(key, v);
            last = v;
            have = true;
        } else if (!ok && have) {
            probe("inputs.watch_error", "no_ack");
            have = false;
        }
        wait_ms(kInputPollMs);
    }
    probe("inputs.watch_end", "%lu", static_cast<unsigned long>(millis()));
}

void cmd_eth() {
    if (!s_eth_started) {
        s_eth_started = ETH.begin(ETH_PHY_LAN8720, kPhyAddr, kPhyMdc, kPhyMdio, kPhyPowerPin,
                                  ETH_CLOCK_GPIO17_OUT);
        probe("eth.begin_ok", "%d", s_eth_started ? 1 : 0);
        if (!s_eth_started) {
            return;
        }
    }
    probe("eth.mac", "%s", ETH.macAddress().c_str());
    const uint32_t t0 = millis();
    while (!ETH.linkUp() && millis() - t0 < kEthWaitMs) {
        wait_ms(100);
    }
    probe("eth.link_up", "%d", ETH.linkUp() ? 1 : 0);
    if (!ETH.linkUp()) {
        return;
    }
    probe("eth.link_ms", "%lu", static_cast<unsigned long>(millis() - t0));
    probe("eth.speed_mbps", "%u", static_cast<unsigned>(ETH.linkSpeed()));
    probe("eth.full_duplex", "%d", ETH.fullDuplex() ? 1 : 0);
    while (!ETH.hasIP() && millis() - t0 < kEthWaitMs) {
        wait_ms(100);
    }
    probe("eth.has_ip", "%d", ETH.hasIP() ? 1 : 0);
    if (ETH.hasIP()) {
        probe("eth.ip", "%s", ETH.localIP().toString().c_str());
    }
}

void cmd_eth_off() {
    if (s_eth_started) {
        ETH.end();
        s_eth_started = false;
    }
    probe("eth.stopped", "1");
}
