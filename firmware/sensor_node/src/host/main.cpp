// The sensor node as a PC program: the real node logic with fake hardware, its
// "UART" being a TCP socket carrying Modbus RTU frames. Test tool only.
//
// Usage: program [--id-jumpers MASK] [--no-commit] [--set FIELD=VALUE]... [--stall-ms N]
//                [--onewire] [--probe ROM:SCRATCHPAD]... [--bus-fault NAME]
//                [--time-scale N]
//   --id-jumpers  fake jumper links, bit n = NODE_ID_n (default 0: none)
//   --no-commit   test only: serve without the boot-time snapshot commit
//   --set         test only: value of a field in the snapshot handed to commit()
//   --stall-ms    test only: be busy this long after receiving, so the next poll is late
//   --onewire     acquire from a fake 1-Wire bus instead of the boot-time commit
//   --probe       attach a fake probe; ROM (8 bytes) and the scratchpad it holds
//                 after a conversion (9 bytes) are hex in wire order
//   --bus-fault   see FakeOneWireBus::set_fault()
//   --time-scale  run 1-Wire time N times faster; Modbus timing stays real
// Prints "PORT n" once it is listening on 127.0.0.1. Then takes commands on
// stdin and answers "OK" or "ERROR" to each:
//   probe ROM:SCRATCHPAD  attach a probe, or change what it converts next
//   remove ROM            unplug a probe
//   bus-fault NAME        see FakeOneWireBus::set_fault()
//   probe-fault ROM NAME  see FakeOneWireBus::set_probe_fault()
//   advance MS            jump the 1-Wire clock ahead

#ifdef _WIN32
#include <winsock2.h>
#else
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "fake_onewire.hpp"
#include "ro_modbus_rtu.hpp"
#include "ro_node.hpp"
#include "ro_onewire.hpp"

namespace {

#ifdef _WIN32
using Socket = SOCKET;
using Length = int;
void close_socket(Socket s) { closesocket(s); }
#else
using Socket = int;
using Length = socklen_t;
constexpr Socket INVALID_SOCKET = -1;
void close_socket(Socket s) { close(s); }
#endif

// Loopback has no line timing, so the frame gap is generous compared with the
// 3.5 characters of a real bus, to ride out host scheduling jitter.
constexpr std::uint32_t HOST_FRAME_GAP_US = 20000;

// Wait up to 1 ms for something to read or accept.
bool wait_readable(Socket socket) {
    fd_set readable;
    FD_ZERO(&readable);
    FD_SET(socket, &readable);
    timeval timeout{0, 1000};
    return select(static_cast<int>(socket) + 1, &readable, nullptr, nullptr, &timeout) > 0;
}

class SocketTransport final : public ro::node::ByteTransport {
public:
    explicit SocketTransport(Socket socket) : socket_(socket) {}

    bool open() const { return open_; }

    // Whether read() has returned bytes since the last call.
    bool take_received() {
        const bool received = received_;
        received_ = false;
        return received;
    }

    std::size_t read(std::uint8_t* buffer, std::size_t capacity) override {
        if (!wait_readable(socket_)) {
            return 0;
        }
        const auto received = recv(socket_, reinterpret_cast<char*>(buffer),
                                   static_cast<int>(capacity), 0);
        if (received <= 0) {
            open_ = false;
            return 0;
        }
        received_ = true;
        return static_cast<std::size_t>(received);
    }

    void write(const std::uint8_t* data, std::size_t size) override {
        if (send(socket_, reinterpret_cast<const char*>(data), static_cast<int>(size), 0) < 0) {
            open_ = false;
        }
    }

private:
    Socket socket_;
    bool open_ = true;
    bool received_ = false;
};

class HostClock final : public ro::node::Clock {
public:
    std::uint32_t now_us() override { return static_cast<std::uint32_t>(real_us()); }

    static std::uint64_t real_us() {
        const auto since = std::chrono::steady_clock::now().time_since_epoch();
        return static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::microseconds>(since).count());
    }
};

// 1-Wire time: runs `scale` times faster than real time and moves only in tick().
class OneWireClock final : public ro::node::Clock {
public:
    explicit OneWireClock(unsigned long scale) : scale_(scale), real_us_(HostClock::real_us()) {}

    std::uint32_t now_us() override { return now_us_; }

    // Call before each service step. If this program was held up, 1-Wire time
    // slows down instead of jumping past a whole conversion (750 ms).
    void tick() {
        const std::uint64_t real_us = HostClock::real_us();
        const std::uint64_t passed_us = (real_us - real_us_) * scale_;
        real_us_ = real_us;
        now_us_ += static_cast<std::uint32_t>(passed_us < MAX_TICK_US ? passed_us : MAX_TICK_US);
    }

    // Jump ahead, as if this much time had passed.
    void advance_ms(unsigned long ms) { now_us_ += static_cast<std::uint32_t>(ms * 1000); }

private:
    static constexpr std::uint64_t MAX_TICK_US = 500000;

    unsigned long scale_;
    std::uint64_t real_us_;
    std::uint32_t now_us_ = 0;
};

// Lines typed on stdin, handed to the main loop.
class CommandReader {
public:
    CommandReader() {
        std::thread([this] {
            std::string line;
            while (std::getline(std::cin, line)) {
                const std::lock_guard<std::mutex> lock(mutex_);
                lines_.push_back(line);
            }
        }).detach();
    }

    std::vector<std::string> take() {
        const std::lock_guard<std::mutex> lock(mutex_);
        std::vector<std::string> taken;
        taken.swap(lines_);
        return taken;
    }

private:
    std::mutex mutex_;
    std::vector<std::string> lines_;
};

class FakeNodeIdInputs final : public ro::node::NodeIdInputs {
public:
    explicit FakeNodeIdInputs(std::uint8_t mask) : mask_(mask) {}
    std::uint8_t linked_mask() override { return mask_; }

private:
    std::uint8_t mask_;
};

// Only the fields the tests drive: one of each signed and 32-bit kind, and the
// node-owned fields, to show that commit() replaces them.
bool set_field(ro::reg::Snapshot& snapshot, const char* assignment) {
    const char* equals = std::strchr(assignment, '=');
    if (equals == nullptr) {
        return false;
    }
    const std::size_t length = static_cast<std::size_t>(equals - assignment);
    const long long value = std::strtoll(equals + 1, nullptr, 0);
    const auto is = [&](const char* name) {
        return std::strlen(name) == length && std::strncmp(assignment, name, length) == 0;
    };
    if (is("permeate_temp_c_x100")) {
        snapshot.permeate_temp_c_x100 = static_cast<std::int16_t>(value);
    } else if (is("load_left_raw")) {
        snapshot.load_left_raw = static_cast<std::int32_t>(value);
    } else if (is("permeate_total_pulses")) {
        snapshot.permeate_total_pulses = static_cast<std::uint32_t>(value);
    } else if (is("protocol_major")) {
        snapshot.protocol_major = static_cast<std::uint16_t>(value);
    } else if (is("protocol_minor")) {
        snapshot.protocol_minor = static_cast<std::uint16_t>(value);
    } else if (is("snapshot_sequence")) {
        snapshot.snapshot_sequence = static_cast<std::uint16_t>(value);
    } else if (is("validity_mask")) {
        snapshot.validity_mask = static_cast<std::uint16_t>(value);
    } else if (is("critical_age_ms")) {
        snapshot.critical_age_ms = static_cast<std::uint16_t>(value);
    } else if (is("sensor_error_code")) {
        snapshot.sensor_error_code = static_cast<std::uint16_t>(value);
    } else if (is("node_type")) {
        snapshot.node_type = static_cast<std::uint16_t>(value);
    } else if (is("installed_mask")) {
        snapshot.installed_mask = static_cast<std::uint16_t>(value);
    } else {
        return false;
    }
    return true;
}

}  // namespace

int main(int argc, char** argv) {
    std::uint8_t jumpers = 0;
    bool commit = true;
    unsigned long stall_ms = 0;
    ro::reg::Snapshot acquired;
    bool onewire = false;
    unsigned long time_scale = 1;
    std::vector<std::string> probes;
    std::string bus_fault;
    for (int i = 1; i < argc; ++i) {
        if (std::strcmp(argv[i], "--no-commit") == 0) {
            commit = false;
        } else if (std::strcmp(argv[i], "--id-jumpers") == 0 && i + 1 < argc) {
            jumpers = static_cast<std::uint8_t>(std::strtoul(argv[++i], nullptr, 0));
        } else if (std::strcmp(argv[i], "--stall-ms") == 0 && i + 1 < argc) {
            stall_ms = std::strtoul(argv[++i], nullptr, 0);
        } else if (std::strcmp(argv[i], "--onewire") == 0) {
            onewire = true;
        } else if (std::strcmp(argv[i], "--probe") == 0 && i + 1 < argc) {
            probes.push_back(argv[++i]);
        } else if (std::strcmp(argv[i], "--bus-fault") == 0 && i + 1 < argc) {
            bus_fault = argv[++i];
        } else if (std::strcmp(argv[i], "--time-scale") == 0 && i + 1 < argc) {
            time_scale = std::strtoul(argv[++i], nullptr, 0);
        } else if (std::strcmp(argv[i], "--set") == 0 && i + 1 < argc &&
                   set_field(acquired, argv[i + 1])) {
            ++i;
        } else {
            std::fprintf(stderr, "bad argument: %s\n", argv[i]);
            return 2;
        }
    }

#ifdef _WIN32
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
        std::fprintf(stderr, "WSAStartup failed\n");
        return 1;
    }
#endif

    FakeNodeIdInputs id_inputs(jumpers);
    HostClock clock;
    ro::node::Node node(id_inputs);
    if (commit && !onewire) {
        node.commit(acquired);  // once: a node with no sensor has nothing newer
    }

    OneWireClock onewire_clock(time_scale);
    FakeOneWireBus bus(onewire_clock);
    ro::node::OneWireService service(bus, onewire_clock);
    for (const std::string& probe : probes) {
        if (!bus.set_probe(probe)) {
            std::fprintf(stderr, "bad probe: %s\n", probe.c_str());
            return 2;
        }
    }
    if (!bus_fault.empty() && !bus.set_fault(bus_fault)) {
        std::fprintf(stderr, "bad bus fault: %s\n", bus_fault.c_str());
        return 2;
    }
    CommandReader commands;
    // Everything the node does besides Modbus. The fake bus takes no time, so
    // many steps fit between two polls.
    const auto run_tasks = [&] {
        for (const std::string& line : commands.take()) {
            const std::size_t space = line.find(' ');
            const std::string name = line.substr(0, space);
            const std::string rest = space == std::string::npos ? "" : line.substr(space + 1);
            if (name == "advance") {
                onewire_clock.advance_ms(std::strtoul(rest.c_str(), nullptr, 10));
            }
            const bool ok = name == "advance" || (name == "probe" && bus.set_probe(rest)) ||
                            (name == "remove" && bus.remove_probe(rest)) ||
                            (name == "bus-fault" && bus.set_fault(rest)) ||
                            (name == "probe-fault" && bus.set_probe_fault(rest));
            std::printf(ok ? "OK\n" : "ERROR\n");
            std::fflush(stdout);
        }
        if (onewire) {
            for (int i = 0; i < 100; ++i) {
                onewire_clock.tick();
                if (service.step()) {
                    service.fill(acquired);
                    node.commit(acquired);
                }
            }
            node.set_onewire_age(service.age_ms());
        }
    };

    const Socket listener = socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = 0;  // any free port
    Length length = sizeof(address);
    if (listener == INVALID_SOCKET ||
        bind(listener, reinterpret_cast<sockaddr*>(&address), sizeof(address)) != 0 ||
        listen(listener, 1) != 0 ||
        getsockname(listener, reinterpret_cast<sockaddr*>(&address), &length) != 0) {
        std::fprintf(stderr, "cannot listen on 127.0.0.1\n");
        return 1;
    }
    std::printf("PORT %u\n", static_cast<unsigned>(ntohs(address.sin_port)));
    std::fflush(stdout);

    // One master at a time, as on the bus. Runs until killed.
    for (;;) {
        while (!wait_readable(listener)) {
            run_tasks();
        }
        const Socket connection = accept(listener, nullptr, nullptr);
        if (connection == INVALID_SOCKET) {
            close_socket(listener);
            return 1;
        }
        SocketTransport transport(connection);
        ro::node::RtuServer server(node, transport, clock, HOST_FRAME_GAP_US);
        while (transport.open()) {
            server.poll();
            run_tasks();
            if (transport.take_received() && stall_ms > 0) {
                std::this_thread::sleep_for(std::chrono::milliseconds(stall_ms));
            }
        }
        close_socket(connection);
    }
}
