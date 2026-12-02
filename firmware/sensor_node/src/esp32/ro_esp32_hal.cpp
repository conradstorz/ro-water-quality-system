#include "ro_esp32_hal.hpp"

#include <Arduino.h>
#include <driver/uart.h>

namespace ro::esp32 {

namespace {

// Serial1 is UART1; the transmit-complete wait below names the port directly.
constexpr uart_port_t RS485_UART = UART_NUM_1;

// When the UART driver hands received bytes to read(): on this many bytes in
// the hardware FIFO, or after this many character times of line silence. Both
// must stay well under the 3.5-character frame gap, because RtuServer times the
// gap from when bytes are read, not when they arrive. With 1 and 1 a byte
// reaches read() within about two character times (1.15 ms < 2.0 ms). Larger
// values (the core uses 120 bytes above 57600 baud) would split frames.
constexpr std::uint8_t RX_FIFO_FULL_BYTES = 1;
constexpr std::uint8_t RX_TIMEOUT_CHARS = 1;

// Longest reply is 255 bytes = 146 ms on the wire. On expiry the driver is
// disabled anyway, so the bus is never held.
constexpr std::uint32_t TX_DONE_TIMEOUT_MS = 200;

// unsigned long is what micros() returns; the clock must wrap at 2^32.
static_assert(sizeof(unsigned long) == sizeof(std::uint32_t), "micros() must be 32-bit");

}  // namespace

bool Rs485Transport::begin() {
    if constexpr (DE_PIN >= 0) {
        // The output latch is 0 at reset, so the pin goes straight to low
        // (driver off), as the external pull-down already holds it.
        pinMode(DE_PIN, OUTPUT);
        digitalWrite(DE_PIN, LOW);
    }
    Serial1.begin(reg::SERIAL_BAUD, SERIAL_8E1, RS485_RX_PIN, RS485_TX_PIN);
    // Both setters need the driver that begin() installs.
    return static_cast<bool>(Serial1) && Serial1.setRxFIFOFull(RX_FIFO_FULL_BYTES) &&
           Serial1.setRxTimeout(RX_TIMEOUT_CHARS);
}

std::size_t Rs485Transport::read(std::uint8_t* buffer, std::size_t capacity) {
    // Take only what is already buffered. Not readBytes(): it waits.
    const int waiting = Serial1.available();
    if (waiting <= 0) {
        return 0;
    }
    const std::size_t available = static_cast<std::size_t>(waiting);
    return Serial1.read(buffer, available < capacity ? available : capacity);
}

void Rs485Transport::write(const std::uint8_t* data, std::size_t size) {
    if constexpr (DE_PIN >= 0) {
        digitalWrite(DE_PIN, HIGH);
        Serial1.write(data, size);
        // Waits for the transmit-done interrupt: FIFO and shift register empty.
        uart_wait_tx_done(RS485_UART, pdMS_TO_TICKS(TX_DONE_TIMEOUT_MS));
        digitalWrite(DE_PIN, LOW);
    } else {
        Serial1.write(data, size);
    }
}

std::uint32_t MicrosClock::now_us() { return micros(); }

void JumperNodeIdInputs::begin() {
    for (const int pin : NODE_ID_PINS) {
        pinMode(pin, INPUT);  // external 10 kohm pull-ups
    }
}

std::uint8_t JumperNodeIdInputs::linked_mask() {
    std::uint8_t mask = 0;
    std::uint8_t bit = 1;
    for (const int pin : NODE_ID_PINS) {
        if (digitalRead(pin) == LOW) {  // active low: linked to ground
            mask |= bit;
        }
        bit = static_cast<std::uint8_t>(bit << 1);
    }
    return mask;
}

}  // namespace ro::esp32
