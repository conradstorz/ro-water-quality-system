// Minimal Modbus RTU server: functions 03 and 04 only (ADR-0007).
#pragma once

#include <cstddef>
#include <cstdint>

#include "ro_hal.hpp"
#include "ro_node.hpp"

namespace ro::node {

class RtuServer {
public:
    // A frame ends after `frame_gap_us` without a byte.
    RtuServer(const Node& node, ByteTransport& transport, Clock& clock,
              std::uint32_t frame_gap_us);

    // Take in received bytes and answer a completed frame. Never blocks beyond
    // what the transport's read and write do.
    //
    // Echo: a transceiver that switches direction itself may hand our own reply
    // back. The next received frame is discarded if it is exactly the reply
    // last sent; after that one frame the reply is forgotten, matched or not.
    //
    // No legitimate request can equal a reply:
    //  - a register reply (function 03 or 04, count 1-125) is 5 + 2 * count
    //    bytes, 7 to 255 and always odd; a 03 or 04 request is exactly 8;
    //  - an exception reply (5 bytes) has bit 0x80 set in the function code,
    //    which no request has;
    //  - a request with another function code differs in that byte.
    // Recheck this if a write function is added: an FC06 reply repeats its
    // request.
    //
    // Echoes that do not arrive as one frame of their own:
    //  - late, but before any other frame: still discarded (no time limit);
    //  - late, after another frame: handled like any frame. An echoed register
    //    reply then draws an ILLEGAL_DATA_VALUE exception;
    //  - split by a frame gap: the pieces fail the CRC and are ignored;
    //  - merged with the next request (no gap between them): the CRC fails, the
    //    request is lost and the master has to retry.
    void poll();

private:
    static constexpr std::size_t MAX_FRAME = 256;  // RTU ADU limit

    void handle_frame();
    void reply_registers(std::uint8_t function, std::uint16_t address, std::uint16_t count);
    void reply_exception(std::uint8_t function, std::uint8_t code);
    // Append the CRC to the first `size` bytes of reply_ and send it.
    void send(std::size_t size);

    const Node& node_;
    ByteTransport& transport_;
    Clock& clock_;
    std::uint32_t frame_gap_us_;
    std::uint8_t frame_[MAX_FRAME] = {};
    std::uint8_t reply_[MAX_FRAME] = {};  // keeps the last reply sent
    std::size_t echo_size_ = 0;           // its length while an echo may come, else 0
    std::size_t size_ = 0;
    bool overflow_ = false;
    std::uint32_t last_byte_us_ = 0;
};

}  // namespace ro::node
