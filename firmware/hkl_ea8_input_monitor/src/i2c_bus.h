/**
 * @file i2c_bus.h
 * @brief The input monitor's only access to the HKL-EA8 I2C bus (GPIO4 SDA,
 *        GPIO5 SCL).
 *
 * The only bus write is the relay expander port byte 0xFF (all relays off: the
 * port is active-low, reference README safety finding 1). The input expander is
 * only read: a PCF8574 pin reads its input while its latch is HIGH, which it is
 * from power-on, and nothing here ever writes it.
 * host_tools/tests/test_hkl_ea8_input_monitor.py enforces this.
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

/** @brief Start the bus master. @return true if the driver started. */
bool begin();

/**
 * @brief Write 0xFF to the relay expander: every relay de-energized.
 * @return Wire.endTransmission() code: 0 = acknowledged.
 */
uint8_t relay_all_off();

/**
 * @brief Plain read of one byte from @p addr (no register select).
 * @return true if the device answered.
 */
bool read_byte(uint8_t addr, uint8_t *out);

}  // namespace i2c
