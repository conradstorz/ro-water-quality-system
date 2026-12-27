// Hardware interfaces of the sensor node. The node logic reaches hardware only
// through these; the PC build and the ESP32 build each supply implementations.
#pragma once

#include <cstddef>
#include <cstdint>

namespace ro::node {

// The serial link to the bus. Transmit direction control, if the transceiver
// needs it, belongs inside the implementation.
class ByteTransport {
public:
    // Return up to `capacity` received bytes without waiting long; 0 if none.
    virtual std::size_t read(std::uint8_t* buffer, std::size_t capacity) = 0;
    virtual void write(const std::uint8_t* data, std::size_t size) = 0;

protected:
    ~ByteTransport() = default;
};

// Free-running microsecond clock; wraps at 2^32.
class Clock {
public:
    virtual std::uint32_t now_us() = 0;

protected:
    ~Clock() = default;
};

// The hardwired node-ID jumpers.
class NodeIdInputs {
public:
    // Bit n is set when jumper NODE_ID_n links its input to ground
    // (hardware/sensor-node/pinout.yaml). The inputs are active low; the
    // implementation does the inversion.
    virtual std::uint8_t linked_mask() = 0;

protected:
    ~NodeIdInputs() = default;
};

// A 1-Wire bus master: a GPIO, or a DS2482 whose commands these calls match.
// Bytes go low bit first. A call may block for its own time on the bus, but at
// most about 1 ms: a stall as long as the Modbus frame gap (2 ms) loses requests.
class OneWireBus {
public:
    struct Triplet {
        bool id_bit;      // wired AND of the devices' next ROM bit
        bool complement;  // wired AND of its complement
        bool taken;       // the bit written: devices that differ drop out
    };

    enum class Reset : std::uint8_t {
        PRESENCE,     // a device answered with a presence pulse
        NO_PRESENCE,  // the line stayed high
        SHORTED,      // the line stayed low
    };

    virtual Reset reset() = 0;
    // Sense the line without driving it (DS2482: status bit LL).
    virtual bool line_high() = 0;
    virtual void write_byte(std::uint8_t value) = 0;
    virtual std::uint8_t read_byte() = 0;
    // One step of a ROM search: read a bit and its complement, then write the
    // bit read, or `direction` if devices with both values answered.
    virtual Triplet triplet(bool direction) = 0;

protected:
    ~OneWireBus() = default;
};

}  // namespace ro::node
