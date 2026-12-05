// Host build of the input monitor's pure logic, driven by
// host_tools/tests/test_hkl_ea8_input_monitor.py:
//
//   logic_cli frame <reason> <seq> <uptime> <active> <changed> <flags> <reset>
//                   <count> <period> <errors>     -> frame bytes as hex
//   logic_cli debounce <ms>                        -> reads "<t> <raw>" lines from
//       stdin (first line = reset sample), prints "<t> <state> <changed>" for every
//       sample that changed the accepted state
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../src/debounce.h"
#include "../src/input_frame.h"

static unsigned long arg(char **argv, int i) { return strtoul(argv[i], nullptr, 0); }

int main(int argc, char **argv) {
    if (argc == 12 && strcmp(argv[1], "frame") == 0) {
        frame::Fields f{};
        f.reason = static_cast<uint8_t>(arg(argv, 2));
        f.seq = static_cast<uint32_t>(arg(argv, 3));
        f.uptime_ms = static_cast<uint32_t>(arg(argv, 4));
        f.active = static_cast<uint8_t>(arg(argv, 5));
        f.changed = static_cast<uint8_t>(arg(argv, 6));
        f.flags = static_cast<uint8_t>(arg(argv, 7));
        f.reset_reason = static_cast<uint8_t>(arg(argv, 8));
        f.change_count = static_cast<uint32_t>(arg(argv, 9));
        f.period_ms = static_cast<uint16_t>(arg(argv, 10));
        f.read_errors = static_cast<uint16_t>(arg(argv, 11));
        uint8_t out[frame::kBytes];
        frame::encode(f, out);
        for (uint8_t b : out) {
            printf("%02x", b);
        }
        printf("\n");
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "debounce") == 0) {
        InputDebouncer d(static_cast<uint32_t>(arg(argv, 2)));
        unsigned long t = 0;
        unsigned raw = 0;
        bool first = true;
        while (scanf("%lu %u", &t, &raw) == 2) {
            if (first) {
                d.reset(static_cast<uint8_t>(raw), static_cast<uint32_t>(t));
                first = false;
                continue;
            }
            const uint8_t changed = d.update(static_cast<uint8_t>(raw), static_cast<uint32_t>(t));
            if (changed != 0) {
                printf("%lu %u %u\n", t, static_cast<unsigned>(d.state()),
                       static_cast<unsigned>(changed));
            }
        }
        return 0;
    }
    fprintf(stderr, "usage: see the comment at the top of logic_cli.cpp\n");
    return 2;
}
