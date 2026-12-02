// ESP32-S3 implementations of the sensor-node hardware interfaces (ro_hal.hpp).
// Pins: hardware/sensor-node/pinout.yaml. The only GPIOs ever driven by these
// adapters are the UART1 TX pin and, if enabled at build time, the RS485
// driver-enable pin.
#pragma once

#include <cstddef>
#include <cstdint>

#include "ro_hal.hpp"
#include "ro_registers.hpp"

// RS485 driver-enable GPIO, or -1 for none (the default). Build with
// -DRO_RS485_DE_PIN=21 for a transceiver that needs direction control. TBD: the
// transceiver module is not in hand and may switch direction itself.
#ifndef RO_RS485_DE_PIN
#define RO_RS485_DE_PIN -1
#endif

namespace ro::esp32 {

constexpr int RS485_TX_PIN = 17;      // RS485_TX
constexpr int RS485_RX_PIN = 18;      // RS485_RX
constexpr int RS485_DE_RE_PIN = 21;   // RS485_DE_RE, 10 kohm pull-down
constexpr int NODE_ID_PINS[] = {4, 5, 6, 7};  // NODE_ID_0..3

constexpr int DE_PIN = RO_RS485_DE_PIN;
static_assert(DE_PIN == -1 || DE_PIN == RS485_DE_RE_PIN,
              "the only driver-enable pin in pinout.yaml is GPIO21");

// A Modbus RTU frame ends after 3.5 character times of silence. One 8E1
// character is start + 8 data + parity + 1 stop = 11 bits, so at 19200 baud
//   3.5 * 11 / 19200 s = 2005.2 us, rounded up to 2006 us.
static_assert(reg::SERIAL_PARITY == 'E' && reg::SERIAL_DATA_BITS == 8 &&
                  reg::SERIAL_STOP_BITS == 1,
              "the UART is opened as SERIAL_8E1");
constexpr std::uint32_t BITS_PER_CHAR =
    1 + reg::SERIAL_DATA_BITS + 1 /* parity */ + reg::SERIAL_STOP_BITS;
// 3.5 characters is 7 half characters; integer division rounded up.
constexpr std::uint32_t FRAME_GAP_US =
    (7u * BITS_PER_CHAR * 1000000u + 2u * reg::SERIAL_BAUD - 1u) / (2u * reg::SERIAL_BAUD);
static_assert(FRAME_GAP_US == 2006, "update the arithmetic above");

// The RS485 transceiver on UART1.
class Rs485Transport final : public node::ByteTransport {
public:
    // Open the UART. On false the link is unusable and must not be served.
    bool begin();

    std::size_t read(std::uint8_t* buffer, std::size_t capacity) override;

    // Without a driver-enable pin this returns once the bytes are in the UART
    // FIFO (it blocks only while the FIFO is full). With one it returns after
    // the last stop bit has left, up to about 150 ms for the longest reply.
    void write(const std::uint8_t* data, std::size_t size) override;
};

class MicrosClock final : public node::Clock {
public:
    std::uint32_t now_us() override;
};

class JumperNodeIdInputs final : public node::NodeIdInputs {
public:
    // Configure the jumper pins as inputs. Call before linked_mask().
    void begin();
    std::uint8_t linked_mask() override;
};

}  // namespace ro::esp32
