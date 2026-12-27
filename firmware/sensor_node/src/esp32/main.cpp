// The sensor node on the ESP32-S3: the shared node logic with real UART, clock
// and ID jumpers. No sensors yet, and no actuator, relay, LED or PSRAM use.
// UART0 (Serial) is not used.

#include <Arduino.h>

#include "ro_esp32_hal.hpp"
#include "ro_modbus_rtu.hpp"
#include "ro_node.hpp"

namespace {

ro::esp32::Rs485Transport transport;
ro::esp32::MicrosClock rtu_clock;
ro::esp32::JumperNodeIdInputs id_inputs;
ro::node::RtuServer* server = nullptr;  // stays null if the UART did not open

}  // namespace

void setup() {
    const bool link_ready = transport.begin();  // first: it parks driver-enable low
    id_inputs.begin();
    static ro::node::Node node(id_inputs);  // reads the jumpers once

    // The boot-time commit of an empty snapshot: this build has no 1-Wire bus
    // driver yet. Issue #19 adds one and replaces this with the commits of
    // node::OneWireService. Do not repeat it on a timer: sequence advances only
    // on new acquisitions.
    node.commit(ro::reg::Snapshot{});

    if (link_ready) {
        static ro::node::RtuServer rtu(node, transport, rtu_clock, ro::esp32::FRAME_GAP_US);
        server = &rtu;
    }
}

// Must not block or delay: RtuServer times the frame gap from when it reads the
// bytes, so a stall mid-frame longer than FRAME_GAP_US splits the frame and the
// master gets no reply. Call OneWireService::step() at most once per
// pass (issue #19): it makes one bus call of up to about 1 ms. Anything slower
// has to run in another task, with a lock around Node as ro_node.hpp says.
void loop() {
    if (server != nullptr) {
        server->poll();
    }
}
