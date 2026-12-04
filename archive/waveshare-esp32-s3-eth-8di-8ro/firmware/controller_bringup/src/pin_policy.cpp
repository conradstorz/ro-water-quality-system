/**
 * @file pin_policy.cpp
 * @brief Pin policy, relay expander, I2C, and every pin-to-peripheral binding.
 *
 * Board facts are from the vendor wiki and demo headers, all unverified
 * (hardware/main-controller/reference/README.md). No vendor code is used
 * (ADR-0007).
 */
#include "pin_policy.h"

#include <Arduino.h>
#include <ETH.h>
#include <SD_MMC.h>
#include <Wire.h>

#include "driver/gpio.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "probe_out.h"
#include "soc/gpio_reg.h"
#include "soc/soc.h"

namespace pp {
namespace {

// I2C bus (vendor demo I2C_Driver.h, unverified).
constexpr int kI2cSda = 42;
constexpr int kI2cScl = 41;
// TCA9554PWR relay expander.
constexpr uint8_t kExpanderAddress = 0x20;
constexpr uint8_t kRegOutput = 0x01;
constexpr uint8_t kRegConfig = 0x03;
// RS485 on UART1.
constexpr int kRs485Tx = 17;
constexpr int kRs485Rx = 18;
constexpr size_t kRs485RxBufferBytes = 1024;  // a 100-register reply is 205 bytes
// W5500.
constexpr int kEthPhyAddr = 1;
constexpr int kEthCs = 16;
constexpr int kEthIrq = 12;
constexpr int kEthRst = 39;  // demo only, not in the wiki table
constexpr int kEthSck = 15;
constexpr int kEthMiso = 14;
constexpr int kEthMosi = 13;
// TF card, SD_MMC 1-bit.
constexpr int kSdClk = 48;
constexpr int kSdCmd = 47;
constexpr int kSdD0 = 45;
// WS2812 and buzzer.
constexpr int kRgbGpio = 38;
constexpr int kBuzzerGpio = 46;
constexpr uint8_t kBuzzerResolutionBits = 8;

BootSnapshot s_boot;
ExpanderInit s_init;
SemaphoreHandle_t s_i2c_lock = nullptr;
bool s_expander_ok = false;
bool s_armed = false;
esp_timer_handle_t s_deadline = nullptr;
volatile uint32_t s_deadline_fired = 0;

/** Scoped lock around one I2C transaction or write + read-back pair. */
class I2cLock {
public:
    I2cLock() {
        if (s_i2c_lock != nullptr) {
            xSemaphoreTake(s_i2c_lock, portMAX_DELAY);
        }
    }
    ~I2cLock() {
        if (s_i2c_lock != nullptr) {
            xSemaphoreGive(s_i2c_lock);
        }
    }
    I2cLock(const I2cLock &) = delete;
    I2cLock &operator=(const I2cLock &) = delete;
};

/** Read registers; caller holds the lock. */
bool read_regs_locked(uint8_t address, uint8_t reg, uint8_t *buf, size_t n) {
    Wire.beginTransmission(address);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) {
        return false;
    }
    const size_t got =
        Wire.requestFrom(static_cast<uint16_t>(address), n, true);
    if (got != n) {
        return false;
    }
    for (size_t i = 0; i < n; i++) {
        buf[i] = static_cast<uint8_t>(Wire.read());
    }
    return true;
}

/** Write registers; caller holds the lock. */
bool write_regs_locked(uint8_t address, uint8_t reg, const uint8_t *buf, size_t n) {
    Wire.beginTransmission(address);
    Wire.write(reg);
    for (size_t i = 0; i < n; i++) {
        Wire.write(buf[i]);
    }
    return Wire.endTransmission(true) == 0;
}

/** Whole-byte expander write followed by a read-back; caller holds the lock. */
bool expander_write_verify_locked(uint8_t reg, uint8_t value, uint8_t &readback, bool &acked) {
    acked = write_regs_locked(kExpanderAddress, reg, &value, 1);
    readback = 0;
    if (!acked) {
        return false;
    }
    if (!read_regs_locked(kExpanderAddress, reg, &readback, 1)) {
        acked = false;
        return false;
    }
    return readback == value;
}

void deadline_cb(void *) {
    uint8_t rb = 0;
    relay_set(0, &rb);
    s_deadline_fired = s_deadline_fired + 1;
}

void shutdown_relays_off() {
    uint8_t rb = 0;
    relay_set(0, &rb);
}

}  // namespace

void capture_boot_snapshot() {
    s_boot.reset_reason = static_cast<int>(esp_reset_reason());
    s_boot.strap_raw = REG_READ(GPIO_STRAP_REG);
    s_boot.captured_us = esp_timer_get_time();
    s_i2c_lock = xSemaphoreCreateMutex();
    s_boot.i2c_ok = Wire.begin(kI2cSda, kI2cScl);
    if (!s_boot.i2c_ok) {
        return;
    }
    I2cLock lock;
    for (int r = 0; r < kExpanderRegs; r++) {
        uint8_t v = 0;
        s_boot.reg_ok[r] =
            read_regs_locked(kExpanderAddress, static_cast<uint8_t>(r), &v, 1);
        s_boot.reg[r] = v;
    }
}

const BootSnapshot &boot_snapshot() { return s_boot; }

uint32_t strap_latch() { return REG_READ(GPIO_STRAP_REG); }

void print_policy() {
    probe("policy.read_only", "0");
    probe("policy.never_configured", "3,19,20,22-37,43,44");
    probe("policy.di_input_pullup", "4-11");
    probe("policy.uart1_rs485", "tx:%d,rx:%d", kRs485Tx, kRs485Rx);
    probe("policy.eth_w5500_on_command", "int:%d,mosi:%d,miso:%d,sclk:%d,cs:%d,rst:%d", kEthIrq,
          kEthMosi, kEthMiso, kEthSck, kEthCs, kEthRst);
    probe("policy.rgb_on_command", "%d", kRgbGpio);
    probe("policy.rtc_int_input", "%d", kRtcIntGpio);
    probe("policy.i2c", "sda:%d,scl:%d", kI2cSda, kI2cScl);
    probe("policy.sd_mmc_on_command", "clk:%d,cmd:%d,d0:%d", kSdClk, kSdCmd, kSdD0);
    probe("policy.buzzer_on_command", "%d", kBuzzerGpio);
    probe("policy.expander_address", "0x%02x", kExpanderAddress);
}

bool expander_init() {
    if (!s_init.shutdown_handler) {
        s_init.shutdown_handler =
            esp_register_shutdown_handler(shutdown_relays_off) == ESP_OK;
    }
    if (s_deadline == nullptr) {
        esp_timer_create_args_t args = {};
        args.callback = deadline_cb;
        args.name = "relay_off";
        if (esp_timer_create(&args, &s_deadline) != ESP_OK) {
            s_deadline = nullptr;
        }
    }
    s_init.auto_off_timer = s_deadline != nullptr;
    s_expander_ok = false;
    if (!s_boot.i2c_ok) {
        return false;
    }
    s_init.ran = true;
    I2cLock lock;
    // Output register to all-off before the pins become outputs (ADR-0007,
    // reference finding 3). "0x00 = all off" is the vendor demo's assumption.
    s_init.output_match = expander_write_verify_locked(kRegOutput, 0x00, s_init.output_readback,
                                                       s_init.output_ack);
    if (!s_init.output_match) {
        return false;
    }
    s_init.config_attempted = true;
    s_init.config_match = expander_write_verify_locked(kRegConfig, 0x00, s_init.config_readback,
                                                       s_init.config_ack);
    s_expander_ok = s_init.config_match;
    return s_expander_ok;
}

const ExpanderInit &expander_init_result() { return s_init; }

bool expander_ok() { return s_expander_ok; }

bool expander_read(uint8_t reg, uint8_t &value) {
    if (!s_boot.i2c_ok || reg >= kExpanderRegs) {
        return false;
    }
    I2cLock lock;
    return read_regs_locked(kExpanderAddress, reg, &value, 1);
}

void arm() { s_armed = true; }

void disarm() {
    s_armed = false;
    relay_deadline_cancel();
    uint8_t rb = 0;
    relay_set(0, &rb);
}

bool is_armed() { return s_armed; }

const char *relay_status_name(RelayStatus s) {
    switch (s) {
    case RelayStatus::kOk: return "ok";
    case RelayStatus::kNotArmed: return "not_armed";
    case RelayStatus::kBadChannel: return "bad_channel";
    case RelayStatus::kExpanderFault: return "expander_fault";
    case RelayStatus::kI2cError: return "i2c_error";
    case RelayStatus::kReadbackMismatch: return "readback_mismatch";
    }
    return "unknown";
}

RelayStatus relay_set(int channel, uint8_t *readback) {
    if (readback != nullptr) {
        *readback = 0;
    }
    if (channel < 0 || channel > kRelayChannels) {
        return RelayStatus::kBadChannel;
    }
    if (channel != 0) {
        if (!s_armed) {
            return RelayStatus::kNotArmed;
        }
        if (!s_expander_ok) {
            return RelayStatus::kExpanderFault;
        }
    }
    if (!s_boot.i2c_ok) {
        return RelayStatus::kI2cError;
    }
    // Whole byte, at most one bit; never read-modify-write.
    const uint8_t value = channel == 0 ? 0x00 : static_cast<uint8_t>(1U << (channel - 1));
    I2cLock lock;
    uint8_t rb = 0;
    bool acked = false;
    const bool ok = expander_write_verify_locked(kRegOutput, value, rb, acked);
    if (readback != nullptr) {
        *readback = rb;
    }
    if (ok) {
        return RelayStatus::kOk;
    }
    // Any failed write, including all-off: refuse further channels until reboot.
    s_expander_ok = false;
    if (value != 0x00) {
        // Try to leave everything off.
        uint8_t off_rb = 0;
        bool off_acked = false;
        expander_write_verify_locked(kRegOutput, 0x00, off_rb, off_acked);
    }
    return acked ? RelayStatus::kReadbackMismatch : RelayStatus::kI2cError;
}

void relay_deadline_start(uint32_t ms) {
    if (s_deadline == nullptr) {
        return;
    }
    esp_timer_stop(s_deadline);  // not running is fine
    esp_timer_start_once(s_deadline, static_cast<uint64_t>(ms) * 1000ULL);
}

void relay_deadline_cancel() {
    if (s_deadline != nullptr) {
        esp_timer_stop(s_deadline);
    }
}

uint32_t relay_deadline_fired() { return s_deadline_fired; }

int i2c_scan(uint8_t *found, int max) {
    if (!s_boot.i2c_ok) {
        return 0;
    }
    int n = 0;
    for (uint8_t a = 0x08; a <= 0x77; a++) {
        uint8_t err = 0;
        {
            I2cLock lock;
            Wire.beginTransmission(a);
            err = Wire.endTransmission(true);
        }
        if (err == 0 && n < max) {
            found[n++] = a;
        }
        feed();
    }
    return n;
}

bool i2c_read(uint8_t address, uint8_t reg, uint8_t *buf, size_t n) {
    if (!s_boot.i2c_ok) {
        return false;
    }
    I2cLock lock;
    return read_regs_locked(address, reg, buf, n);
}

bool rtc_write(uint8_t reg, const uint8_t *buf, size_t n) {
    if (!s_armed || !s_boot.i2c_ok) {
        return false;
    }
    I2cLock lock;
    return write_regs_locked(kRtcAddress, reg, buf, n);
}

void inputs_begin() {
    for (int g : kDiGpio) {
        pinMode(g, INPUT_PULLUP);
    }
    pinMode(kRtcIntGpio, INPUT);
}

int di_level(int index) {
    if (index < 0 || index >= kDiCount) {
        return -1;
    }
    return digitalRead(kDiGpio[index]);
}

int boot_level() {
    // Not configured: read with the pad's reset-default input enable and pull-up.
    return gpio_get_level(static_cast<gpio_num_t>(kBootGpio));
}

int rtc_int_level() { return digitalRead(kRtcIntGpio); }

void rgb_write(uint8_t r, uint8_t g, uint8_t b) { rgbLedWrite(kRgbGpio, r, g, b); }

bool buzzer_tone(uint32_t hz, uint32_t ms) {
    if (!ledcAttach(kBuzzerGpio, hz, kBuzzerResolutionBits)) {
        return false;
    }
    ledcWriteTone(kBuzzerGpio, hz);
    wait_ms(ms);
    ledcWriteTone(kBuzzerGpio, 0);
    ledcDetach(kBuzzerGpio);
    return true;
}

void rs485_begin(uint32_t baud, uint32_t config) {
    Serial1.setRxBufferSize(kRs485RxBufferBytes);  // only takes effect before begin()
    Serial1.begin(baud, config, kRs485Rx, kRs485Tx);
}

void rs485_end() { Serial1.end(); }

bool sd_mount() {
    if (!SD_MMC.setPins(kSdClk, kSdCmd, kSdD0)) {
        return false;
    }
    return SD_MMC.begin("/sdcard", true, false);
}

void sd_unmount() { SD_MMC.end(); }

bool eth_begin() {
    return ETH.begin(ETH_PHY_W5500, kEthPhyAddr, kEthCs, kEthIrq, kEthRst, SPI2_HOST, kEthSck,
                     kEthMiso, kEthMosi);
}

void eth_end() { ETH.end(); }

}  // namespace pp
