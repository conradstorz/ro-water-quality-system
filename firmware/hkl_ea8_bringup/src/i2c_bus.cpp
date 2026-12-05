/**
 * @file i2c_bus.cpp
 * @brief The probe's only I2C writes: relay all-off and the ADS1115 pointer select.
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

size_t read_bytes(uint8_t addr, uint8_t *buf, size_t n) {
    const size_t got = Wire.requestFrom(addr, n);
    size_t i = 0;
    while (i < got && Wire.available() > 0) {
        buf[i++] = static_cast<uint8_t>(Wire.read());
    }
    return i;
}

bool ads_read_reg(uint8_t reg, uint16_t *out) {
    if (reg > 3) {
        return false;  // only the four ADS1115 registers; nothing else is ever written
    }
    Wire.beginTransmission(kAdsAddr);
    Wire.write(reg);
    if (Wire.endTransmission() != 0) {
        return false;
    }
    uint8_t b[2] = {0, 0};
    if (read_bytes(kAdsAddr, b, 2) != 2) {
        return false;
    }
    *out = static_cast<uint16_t>((b[0] << 8) | b[1]);
    return true;
}

}  // namespace i2c
