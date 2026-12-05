/**
 * @file i2c_bus.cpp
 * @brief The input monitor's only I2C write: relay all-off.
 */
#include "i2c_bus.h"

#include <Arduino.h>
#include <Wire.h>

namespace i2c {

bool begin() {
    const bool ok = Wire.begin(kSdaGpio, kSclGpio, kClockHz);
    Wire.setTimeOut(50);
    return ok;
}

uint8_t relay_all_off() {
    Wire.beginTransmission(kRelayAddr);
    Wire.write(kRelayAllOff);
    return Wire.endTransmission();
}

bool read_byte(uint8_t addr, uint8_t *out) {
    if (Wire.requestFrom(addr, static_cast<size_t>(1)) != 1 || Wire.available() < 1) {
        return false;
    }
    *out = static_cast<uint8_t>(Wire.read());
    return true;
}

}  // namespace i2c
