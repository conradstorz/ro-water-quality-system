/**
 * @file pin_policy.h
 * @brief The only module that configures or drives a GPIO, attaches a pin to a
 *        peripheral, or talks to the I2C bus (relay expander and RTC).
 *
 * A host test greps ``firmware/controller_bringup/src`` and fails if any other
 * file calls the Arduino pin, LEDC, RGB or Wire functions. Everything else asks
 * this module.
 *
 * Pin policy (vendor pin map, unverified; README.md "Pin policy"):
 *
 * | Pins                  | Policy                                              |
 * |-----------------------|-----------------------------------------------------|
 * | 0                     | read-only (BOOT button), reset-default pull-up      |
 * | 3                     | never configured (strap)                            |
 * | 4-11                  | inputs with pull-up (DI1-DI8)                       |
 * | 17, 18                | UART1 only (RS485 TX, RX)                           |
 * | 12-16, 39             | W5500 via the ETH library, only after ``eth``       |
 * | 38                    | WS2812, only on ``rgb``                             |
 * | 40                    | input (RTC INT)                                     |
 * | 41, 42                | I2C (SCL, SDA)                                      |
 * | 45, 47, 48            | SD_MMC 1-bit, only after ``sd``                     |
 * | 46                    | buzzer via LEDC, only on ``buzz`` (strap)           |
 * | 19, 20, 22-37, 43, 44 | never configured                                    |
 *
 * Relay rules: off by default; relay channels 1-8 only after ``arm`` + ``arm YES``;
 * every write is a whole output byte with at most one bit set, followed by a
 * read-back; never read-modify-write; relays never follow the inputs.
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace pp {

/** Number of relay channels (TCA9554 bits 0-7 = CH1-CH8, vendor, unverified). */
constexpr int kRelayChannels = 8;
/** Number of digital inputs DI1-DI8. */
constexpr int kDiCount = 8;
/** DI1-DI8 GPIOs (vendor, unverified). */
constexpr int kDiGpio[kDiCount] = {4, 5, 6, 7, 8, 9, 10, 11};
/** BOOT button GPIO. */
constexpr int kBootGpio = 0;
/** PCF85063 interrupt GPIO (vendor, unverified). */
constexpr int kRtcIntGpio = 40;
/** PCF85063 I2C address (datasheet). */
constexpr uint8_t kRtcAddress = 0x51;
/** Number of TCA9554 registers (0 input, 1 output, 2 polarity, 3 config). */
constexpr int kExpanderRegs = 4;

/** State captured at the very start of setup(), before any expander write. */
struct BootSnapshot {
    bool i2c_ok = false;                  ///< Wire.begin succeeded
    bool reg_ok[kExpanderRegs] = {};      ///< register read ACKed
    uint8_t reg[kExpanderRegs] = {};      ///< TCA9554 regs 0-3 as found
    int reset_reason = 0;                 ///< esp_reset_reason()
    uint32_t strap_raw = 0;               ///< GPIO_STRAP_REG
    int64_t captured_us = 0;              ///< esp_timer time of the capture
};

/**
 * @brief Start I2C and capture the boot snapshot. First call in setup().
 *
 * Reads TCA9554 registers 0-3 (each read sends only the register pointer byte;
 * no register is written), the reset reason and the strap latch.
 */
void capture_boot_snapshot();

/** @return the snapshot captured by capture_boot_snapshot() (never re-read). */
const BootSnapshot &boot_snapshot();

/** @return GPIO_STRAP_REG as read now (the latch is fixed at reset). */
uint32_t strap_latch();

/** @brief Print the pin policy as ``policy.*`` lines. */
void print_policy();

/** Result of each step of expander_init(), kept for every ``report``. */
struct ExpanderInit {
    bool ran = false;               ///< init attempted (I2C started)
    bool output_ack = false;        ///< write output 0x00 ACKed
    uint8_t output_readback = 0;    ///< output register read back
    bool output_match = false;      ///< read back == 0x00
    bool config_attempted = false;  ///< config write attempted (output step passed)
    bool config_ack = false;        ///< write config 0x00 ACKed
    uint8_t config_readback = 0;    ///< config register read back
    bool config_match = false;      ///< read back == 0x00
    bool shutdown_handler = false;  ///< relay-off shutdown handler registered
    bool auto_off_timer = false;    ///< relay auto-off esp_timer created
};

/**
 * @brief Expander init sequence: write output 0x00, read back, write config
 *        0x00, read back. Results are kept in expander_init_result().
 *
 * If any step fails, relay channels stay refused (``relay off`` still tries).
 * Also registers a shutdown handler that writes all relays off before any
 * esp_restart().
 *
 * @return true if every step ACKed and read back as written.
 */
bool expander_init();

/** @return the step results of the last expander_init(). */
const ExpanderInit &expander_init_result();

/** @return true if expander_init() succeeded and no later read-back mismatched. */
bool expander_ok();

/**
 * @brief Read one TCA9554 register (read-only).
 * @param reg Register 0-3.
 * @param value Output.
 * @return true on ACK.
 */
bool expander_read(uint8_t reg, uint8_t &value);

/** @brief Arm relay commands (owner confirmed the preconditions). */
void arm();
/** @brief Disarm and write all relays off. */
void disarm();
/** @return true if armed. */
bool is_armed();

/** Result of a relay write. */
enum class RelayStatus : uint8_t {
    kOk = 0,
    kNotArmed,
    kBadChannel,
    kExpanderFault,
    kI2cError,
    kReadbackMismatch,
};

/** @return short name of @p s for probe output. */
const char *relay_status_name(RelayStatus s);

/**
 * @brief Write the output register: 0 = all off, 1-8 = exactly that bit set.
 *
 * Channel 0 is always allowed. Channels 1-8 need arm() and a good expander.
 * The byte is built here, so no caller can set two bits. The output register
 * is read back after the write; a mismatch marks the expander faulty and
 * writes all off.
 *
 * @param channel 0-8.
 * @param readback Output: output register as read back (0 if not read); may be null.
 * @return status.
 */
RelayStatus relay_set(int channel, uint8_t *readback);

/**
 * @brief Arm a one-shot timer that writes all relays off after @p ms, even if
 *        the loop is blocked.
 */
void relay_deadline_start(uint32_t ms);
/** @brief Cancel the auto-off timer (``relay hold`` and ``wdt test``). */
void relay_deadline_cancel();
/** @return how often the auto-off timer has fired since boot. */
uint32_t relay_deadline_fired();

/**
 * @brief Scan I2C addresses 0x08-0x77 (address-only transactions).
 * @param found Output array.
 * @param max Capacity of @p found.
 * @return number of addresses that ACKed.
 */
int i2c_scan(uint8_t *found, int max);

/**
 * @brief Read @p n registers starting at @p reg from an I2C device.
 * @return true on ACK and full length.
 */
bool i2c_read(uint8_t address, uint8_t reg, uint8_t *buf, size_t n);

/**
 * @brief Write RTC registers. Armed only; the RTC address is the only one
 *        this function writes.
 * @return true on ACK.
 */
bool rtc_write(uint8_t reg, const uint8_t *buf, size_t n);

/** @brief Configure DI1-DI8 as inputs with pull-up and the RTC INT pin as input. */
void inputs_begin();
/** @return level of DI @p index (0-7), or -1 for a bad index. */
int di_level(int index);
/** @return level of GPIO0 (BOOT). */
int boot_level();
/** @return level of the RTC INT pin. */
int rtc_int_level();

/** @brief Set the WS2812 colour (``rgb`` command only). */
void rgb_write(uint8_t r, uint8_t g, uint8_t b);

/**
 * @brief Sound the buzzer (``buzz`` command only), then detach LEDC.
 * @return true if LEDC attached.
 */
bool buzzer_tone(uint32_t hz, uint32_t ms);

/**
 * @brief Open UART1 on the RS485 pins with a 1024-byte RX buffer.
 *
 * The buffer holds a whole 125-register Modbus reply (255 bytes) plus its
 * self-echo; harmless to the echo and transmit tests.
 * @param baud Baud rate.
 * @param config Arduino SerialConfig (SERIAL_8N1, SERIAL_8E1).
 */
void rs485_begin(uint32_t baud, uint32_t config);
/** @brief Close UART1. */
void rs485_end();

/** @brief Mount SD_MMC 1-bit at /sdcard. @return true on success. */
bool sd_mount();
/** @brief Unmount SD_MMC. */
void sd_unmount();

/** @brief Start the W5500 through the ETH library. @return ETH.begin() result. */
bool eth_begin();
/** @brief Stop the W5500. */
void eth_end();

}  // namespace pp
