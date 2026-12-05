/**
 * @file i2c_bus.h
 * @brief The probe's only access to the HKL-EA8 I2C bus (GPIO4 SDA, GPIO5 SCL).
 *
 * Every bus write in the probe is in i2c_bus.cpp, and only two writes exist:
 *  - the relay expander port byte 0xFF (all relays off: the port is active-low,
 *    reference README safety finding 1);
 *  - an ADS1115 pointer-register select (registers 0-3), which changes no setting.
 *
 * Everything else is a plain read. host_tools/tests/test_hkl_ea8_bringup_policy.py
 * enforces this.
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace i2c {

constexpr int kSdaGpio = 4;
constexpr int kSclGpio = 5;
constexpr uint32_t kClockHz = 100000;

/** PCF8574 U14, relays 1-8 (P0-P7). Active-low: LOW energizes a relay. */
constexpr uint8_t kRelayAddr = 0x24;
/** Relay port byte with every relay de-energized. The only value ever written. */
constexpr uint8_t kRelayAllOff = 0xFF;
/** PCF8574 U41, inputs X1-X8 (P0-P7); an active input reads LOW (vendor demo). */
constexpr uint8_t kInputAddr = 0x26;
/** ADS1115 U46. */
constexpr uint8_t kAdsAddr = 0x48;
/** MCP4725 U43 (DAC1 via a gain-2 op-amp). */
constexpr uint8_t kDacAddr = 0x60;

/**
 * @brief Start the bus master.
 * @return true if the driver started.
 */
bool begin();

/**
 * @brief Write 0xFF to the relay expander: every relay de-energized.
 * @return Wire.endTransmission() code: 0 = acknowledged.
 */
uint8_t relay_all_off();

/**
 * @brief Plain read of @p n bytes from @p addr (no register select).
 * @return Bytes received; 0 if the device did not acknowledge.
 */
size_t read_bytes(uint8_t addr, uint8_t *buf, size_t n);

/**
 * @brief Read one 16-bit ADS1115 register (0 conversion, 1 config, 2 lo_thresh,
 *        3 hi_thresh). Writes only the pointer register.
 * @return true on success.
 */
bool ads_read_reg(uint8_t reg, uint16_t *out);

}  // namespace i2c
