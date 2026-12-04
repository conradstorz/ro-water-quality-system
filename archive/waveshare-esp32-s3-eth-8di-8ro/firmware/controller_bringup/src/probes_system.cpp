/**
 * @file probes_system.cpp
 * @brief Read-only probes: boot snapshot, build, reset, chip, MAC, flash, PSRAM,
 *        heap, temperature, strap latch, VDD_SPI eFuses, task watchdog config.
 */
#include <Arduino.h>
#include <esp_arduino_version.h>

#include <inttypes.h>

#include "esp_chip_info.h"
#include "esp_efuse.h"
#include "esp_efuse_table.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_idf_version.h"
#include "esp_mac.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "pin_policy.h"
#include "probe_out.h"
#include "probes.h"
#include "sdkconfig.h"

namespace {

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
    case ESP_RST_USB: return "usb";
    case ESP_RST_JTAG: return "jtag";
    case ESP_RST_EFUSE: return "efuse";
    case ESP_RST_PWR_GLITCH: return "pwr_glitch";
    case ESP_RST_CPU_LOCKUP: return "cpu_lockup";
    default: return "other";
    }
}

/** S3 TRM Register 6.15 GPIO_STRAP_REG: bits 5..2 = GPIO3, GPIO45, GPIO0, GPIO46. */
void print_strap(const char *prefix, uint32_t raw) {
    char key[40];
    snprintf(key, sizeof(key), "%s_raw", prefix);
    probe(key, "0x%04" PRIx32, raw & 0xFFFFU);
    snprintf(key, sizeof(key), "%s_gpio3", prefix);
    probe(key, "%d", static_cast<int>((raw >> 5) & 1U));
    snprintf(key, sizeof(key), "%s_gpio45", prefix);
    probe(key, "%d", static_cast<int>((raw >> 4) & 1U));
    snprintf(key, sizeof(key), "%s_gpio0", prefix);
    probe(key, "%d", static_cast<int>((raw >> 3) & 1U));
    snprintf(key, sizeof(key), "%s_gpio46", prefix);
    probe(key, "%d", static_cast<int>((raw >> 2) & 1U));
}

void efuse_field(const char *key, const esp_efuse_desc_t *field[]) {
    const int bits = esp_efuse_get_field_size(field);
    if (bits <= 0 || bits > 32) {
        probe(key, "bits:%d,not_read", bits);
        return;
    }
    uint32_t v = 0;
    const esp_err_t err = esp_efuse_read_field_blob(field, &v, static_cast<size_t>(bits));
    if (err != ESP_OK) {
        probe(key, "error:%s", esp_err_to_name(err));
        return;
    }
    probe(key, "%" PRIu32 ",bits:%d", v, bits);
}

}  // namespace

void probe_boot_snapshot() {
    const pp::BootSnapshot &b = pp::boot_snapshot();
    probe("boot.reset_reason", "%d:%s", b.reset_reason, reset_reason_name(b.reset_reason));
    probe("boot.captured_us", "%" PRId64, b.captured_us);
    probe("boot.i2c_ok", "%d", b.i2c_ok ? 1 : 0);
    static const char *const kNames[pp::kExpanderRegs] = {"input", "output", "polarity",
                                                          "config"};
    for (int r = 0; r < pp::kExpanderRegs; r++) {
        char key[40];
        snprintf(key, sizeof(key), "boot.tca9554_reg%d_%s", r, kNames[r]);
        if (b.reg_ok[r]) {
            probe(key, "0x%02x", b.reg[r]);
        } else {
            probe(key, "no_ack");
        }
    }
    print_strap("boot.strap", b.strap_raw);
}

void probe_build() {
    probe("build.arduino_version", "%s", ESP_ARDUINO_VERSION_STR);
    probe("build.idf_version", "%s", esp_get_idf_version());
    probe("build.compile", "%s %s", __DATE__, __TIME__);
    probe("build.env", "controller_bringup");
    probe("build.sdk_flash_mode", "%s", CONFIG_ESPTOOLPY_FLASHMODE);
    probe("build.sdk_flash_size", "%s", CONFIG_ESPTOOLPY_FLASHSIZE);
#ifdef CONFIG_SPIRAM_MODE_OCT
    probe("build.psram_mode", "oct");
#else
    probe("build.psram_mode", "not_oct");
#endif
    probe("build.usb_mode", "%d", ARDUINO_USB_MODE);
    probe("build.usb_cdc_on_boot", "%d", ARDUINO_USB_CDC_ON_BOOT);
    probe("uptime.ms", "%" PRIu32, static_cast<uint32_t>(millis()));
}

void probe_reset() {
    const int r = static_cast<int>(esp_reset_reason());
    probe("reset.reason", "%d:%s", r, reset_reason_name(r));
}

void probe_chip_and_mac() {
    esp_chip_info_t ci;
    esp_chip_info(&ci);
    probe("chip.model", "%s", ESP.getChipModel());
    probe("chip.revision", "v%d.%d", ci.revision / 100, ci.revision % 100);
    probe("chip.cores", "%d", ci.cores);
    probe("chip.features", "0x%08" PRIx32, ci.features);
    probe("chip.feature_wifi_bgn", "%d", (ci.features & CHIP_FEATURE_WIFI_BGN) ? 1 : 0);
    probe("chip.feature_ble", "%d", (ci.features & CHIP_FEATURE_BLE) ? 1 : 0);
    probe("chip.feature_emb_flash", "%d", (ci.features & CHIP_FEATURE_EMB_FLASH) ? 1 : 0);
    probe("chip.feature_emb_psram", "%d", (ci.features & CHIP_FEATURE_EMB_PSRAM) ? 1 : 0);
    probe("chip.cpu_mhz", "%" PRIu32, getCpuFrequencyMhz());

    uint8_t m[6] = {};
    const esp_err_t err = esp_efuse_mac_get_default(m);
    if (err == ESP_OK) {
        probe("mac.base", "%02x:%02x:%02x:%02x:%02x:%02x", m[0], m[1], m[2], m[3], m[4], m[5]);
    } else {
        probe("mac.base", "error:%s", esp_err_to_name(err));
    }
}

void probe_flash() {
    uint32_t id = 0;
    esp_err_t err = esp_flash_read_id(esp_flash_default_chip, &id);
    if (err == ESP_OK) {
        probe("flash.jedec_id", "0x%06" PRIx32, id);
        probe("flash.manufacturer_id", "0x%02" PRIx32, (id >> 16) & 0xFFU);
        probe("flash.device_id", "0x%04" PRIx32, id & 0xFFFFU);
    } else {
        probe("flash.jedec_id", "error:%s", esp_err_to_name(err));
    }
    uint32_t phys = 0;
    err = esp_flash_get_physical_size(esp_flash_default_chip, &phys);
    if (err == ESP_OK) {
        probe("flash.physical_size", "%" PRIu32, phys);
    } else {
        probe("flash.physical_size", "error:%s", esp_err_to_name(err));
    }
    probe("flash.configured_size", "%" PRIu32, ESP.getFlashChipSize());
    probe("flash.mode", "%d", static_cast<int>(ESP.getFlashChipMode()));
    probe("flash.speed_hz", "%" PRIu32, ESP.getFlashChipSpeed());
    probe("flash.sketch_size", "%" PRIu32, ESP.getSketchSize());
}

void probe_psram() {
    const bool found = psramFound();
    probe("psram.found", "%d", found ? 1 : 0);
    if (!found) {
        probe("psram.test", "not_run:not_found");
        return;
    }
    probe("psram.size", "%" PRIu32, ESP.getPsramSize());
    probe("psram.free", "%" PRIu32, ESP.getFreePsram());
    // Short pattern test on a 256 KB heap block (non-destructive to other data).
    constexpr size_t kBytes = 256U * 1024U;
    constexpr size_t kWords = kBytes / sizeof(uint32_t);
    auto *buf = static_cast<volatile uint32_t *>(heap_caps_malloc(kBytes, MALLOC_CAP_SPIRAM));
    if (buf == nullptr) {
        probe("psram.test", "not_run:alloc_failed");
        return;
    }
    static const uint32_t kPatterns[] = {0x55555555U, 0xAAAAAAAAU, 0x00000000U, 0xFFFFFFFFU};
    uint32_t errors = 0;
    for (uint32_t pat : kPatterns) {
        for (size_t i = 0; i < kWords; i++) {
            buf[i] = pat ^ static_cast<uint32_t>(i);
        }
        feed();
        for (size_t i = 0; i < kWords; i++) {
            if (buf[i] != (pat ^ static_cast<uint32_t>(i))) {
                errors++;
            }
        }
        feed();
    }
    heap_caps_free(const_cast<uint32_t *>(buf));
    probe("psram.test", "bytes:%u,patterns:%u,errors:%" PRIu32, static_cast<unsigned>(kBytes),
          static_cast<unsigned>(sizeof(kPatterns) / sizeof(kPatterns[0])), errors);
}

void probe_heap() {
    probe("heap.internal", "total:%" PRIu32 ",free:%" PRIu32 ",min_free:%" PRIu32
          ",largest:%" PRIu32,
          ESP.getHeapSize(), ESP.getFreeHeap(), ESP.getMinFreeHeap(), ESP.getMaxAllocHeap());
    probe("heap.psram", "total:%" PRIu32 ",free:%" PRIu32, ESP.getPsramSize(),
          ESP.getFreePsram());
}

void probe_temperature() { probe("temp.internal_c", "%.1f", static_cast<double>(temperatureRead())); }

void probe_strap() { print_strap("strap", pp::strap_latch()); }

void probe_efuse() {
    efuse_field("efuse.VDD_SPI_FORCE", ESP_EFUSE_VDD_SPI_FORCE);
    efuse_field("efuse.VDD_SPI_TIEH", ESP_EFUSE_VDD_SPI_TIEH);
    efuse_field("efuse.VDD_SPI_XPD", ESP_EFUSE_VDD_SPI_XPD);
}

void probe_wdt_config() {
    probe("wdt.sdk_timeout_s", "%d", CONFIG_ESP_TASK_WDT_TIMEOUT_S);
#ifdef CONFIG_ESP_TASK_WDT_PANIC
    probe("wdt.sdk_panic", "1");
#else
    probe("wdt.sdk_panic", "0");
#endif
    const int cfg = wdt_config_result();
    if (cfg == -1) {
        probe("wdt.reconfigure", "not_run");
    } else {
        probe("wdt.reconfigure", "%s", esp_err_to_name(static_cast<esp_err_t>(cfg)));
    }
    probe("wdt.loop_subscribed", "%d", wdt_subscribed() ? 1 : 0);
}
