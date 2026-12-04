/**
 * @file probes_modbus.cpp
 * @brief Read-only Modbus RTU master test on UART1 (``modbus read``, ``modbus poll``).
 *
 * Only FC03 (read holding registers) and FC04 (read input registers) are ever
 * built or sent; the argument parser refuses every other function code. No
 * arming: nothing here writes a register or drives an output.
 *
 * The UART is fixed at the protocol setting from ``ro_registers.hpp``
 * (SERIAL_BAUD, 8E1), the setting of the PC end (``ro-tools sim --serial``).
 * UART1 is opened only through ``pp::rs485_begin`` (pin policy).
 *
 * Frames are not ended on a 3.5-character gap: a USB-RS485 adapter on the PC end
 * delivers a long reply in USB-sized chunks with multi-millisecond gaps. A reply
 * ends on its expected length, on a complete exception frame, or on the
 * response timeout; gaps are measured and reported instead.
 */
#include <Arduino.h>

#include <inttypes.h>
#include <stdlib.h>
#include <string.h>

#include "pin_policy.h"
#include "probe_out.h"
#include "probes.h"
#include "ro_registers.hpp"

namespace {

namespace reg = ro::reg;

// The UART format is hard-coded as SERIAL_8E1; a register-map change must break the build.
constexpr uint32_t kUartConfig = SERIAL_8E1;
static_assert(reg::SERIAL_PARITY == 'E' && reg::SERIAL_DATA_BITS == 8 &&
                  reg::SERIAL_STOP_BITS == 1,
              "kUartConfig is SERIAL_8E1; update it (and fmt) with the register map");
constexpr const char *kUartFmt = "8E1";
constexpr uint32_t kBitsPerChar = 11;  // start + 8 data + parity + stop

constexpr uint8_t kFcReadHolding = 0x03;
constexpr uint8_t kFcReadInput = 0x04;
constexpr uint8_t kExceptionBit = 0x80;
constexpr uint16_t kMaxCount = 125;  // Modbus limit for FC03/FC04
constexpr uint32_t kMinUnit = 1;
constexpr uint32_t kMaxUnit = 247;
constexpr uint32_t kMaxPolls = 100000;
constexpr uint32_t kMinPeriodMs = 50;
constexpr uint32_t kMaxPeriodMs = 60000;
constexpr uint32_t kResponseTimeoutUs = 500000;
/** Longest wait for an idle bus before sending; a chattering bus cannot hang the probe. */
constexpr uint32_t kIdleWaitCapUs = 500000;
constexpr uint32_t kProgressEvery = 10;

constexpr size_t kRequestBytes = 8;
constexpr size_t kExceptionBytes = 5;
constexpr size_t kMinReplyBytes = 5;  // unit, fc, byte count/code, CRC
constexpr size_t kMaxReplyBytes = 5 + 2 * kMaxCount;
constexpr size_t kRxBufBytes = 320;  // reply + self-echo prefix + slack
static_assert(kRxBufBytes >= kRequestBytes + kMaxReplyBytes, "receive buffer too small");

static_assert(reg::INPUT_COUNT >= 1 && reg::INPUT_COUNT <= kMaxCount,
              "poll reads INPUT_COUNT registers in one FC04 request");
static_assert(reg::ADDR_PROTOCOL_MAJOR >= reg::INPUT_START &&
                  reg::ADDR_PROTOCOL_MAJOR < reg::INPUT_START + reg::INPUT_COUNT,
              "poll checks PROTOCOL_MAJOR inside the input block");
constexpr size_t kProtocolMajorIndex = reg::ADDR_PROTOCOL_MAJOR - reg::INPUT_START;
static_assert(reg::POLL_PERIOD_MS >= kMinPeriodMs, "default poll period below the minimum");

constexpr const char *kUsage =
    "usage:modbus read <unit> <3|4> <addr> <count> | modbus poll <n> [period_ms]";

volatile uint32_t s_uart_errors = 0;

/** One request: unit, function code, start address, register count. */
struct Request {
    uint8_t unit = 0;
    uint8_t fc = 0;
    uint16_t addr = 0;
    uint16_t count = 0;
};

enum class Outcome { kOk, kTimeout, kShort, kCrcError, kException, kBadReply };

const char *outcome_name(Outcome o) {
    switch (o) {
    case Outcome::kOk: return "ok";
    case Outcome::kTimeout: return "timeout";
    case Outcome::kShort: return "short";
    case Outcome::kCrcError: return "crc_error";
    case Outcome::kException: return "exception";
    case Outcome::kBadReply: return "bad_reply";
    }
    return "unknown";
}

/** Raw evidence of one transaction. */
struct Result {
    Outcome outcome = Outcome::kTimeout;
    bool replied = false;  ///< at least one byte that is not the stripped self-echo
    bool self_echo = false;
    uint8_t exception_code = 0;
    uint32_t turnaround_us = 0;  ///< end of transmit to first reply byte
    uint32_t rtt_us = 0;         ///< start of request to last reply byte
    uint32_t max_gap_us = 0;
    uint32_t gap_over_3t5 = 0;
    uint32_t stray_bytes = 0;
    uint32_t trailing_bytes = 0;
    uint16_t regs[kMaxCount] = {};
};

/** Modbus CRC16: poly 0xA001 (reflected 0x8005), init 0xFFFF; sent low byte first. */
uint16_t crc16(const uint8_t *p, size_t n) {
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < n; i++) {
        crc = static_cast<uint16_t>(crc ^ p[i]);
        for (int b = 0; b < 8; b++) {
            crc = (crc & 1U) != 0 ? static_cast<uint16_t>((crc >> 1) ^ 0xA001U)
                                  : static_cast<uint16_t>(crc >> 1);
        }
    }
    return crc;
}

/** @return true if the last two bytes of @p frame are its CRC (low byte first). */
bool crc_ok(const uint8_t *frame, size_t n) {
    if (n < 3) {
        return false;
    }
    const uint16_t crc = crc16(frame, n - 2);
    return frame[n - 2] == static_cast<uint8_t>(crc & 0xFF) &&
           frame[n - 1] == static_cast<uint8_t>(crc >> 8);
}

/** 3.5 character times in µs: 11 bits per character up to 19200 baud, 1750 µs above. */
uint32_t t3_5_us(uint32_t baud) {
    if (baud > 19200U) {
        return 1750U;
    }
    return static_cast<uint32_t>(35ULL * kBitsPerChar * 1000000ULL / (10ULL * baud));
}

/**
 * Parse an unsigned decimal field: digits only, then a space or the end.
 * @param s Field start; advanced past the field and one separating space.
 * @return true if a number in [lo, hi] was read.
 */
bool parse_field(const char *&s, uint32_t lo, uint32_t hi, uint32_t &out) {
    if (*s < '0' || *s > '9') {
        return false;
    }
    char *end = nullptr;
    const unsigned long v = strtoul(s, &end, 10);
    if (*end != ' ' && *end != '\0') {
        return false;
    }
    if (v < lo || v > hi) {
        return false;
    }
    out = static_cast<uint32_t>(v);
    s = *end == ' ' ? end + 1 : end;
    return true;
}

/** Parse "<unit> <3|4> <addr> <count>". Any other function code is refused here. */
bool parse_read_args(const char *s, Request &out) {
    uint32_t unit = 0;
    uint32_t fc = 0;
    uint32_t addr = 0;
    uint32_t count = 0;
    if (!parse_field(s, kMinUnit, kMaxUnit, unit) || !parse_field(s, kFcReadHolding, kFcReadInput, fc) ||
        !parse_field(s, 0, 0xFFFF, addr) || !parse_field(s, 1, kMaxCount, count) || *s != '\0') {
        return false;
    }
    if (addr + count > 0x10000U) {
        return false;
    }
    out.unit = static_cast<uint8_t>(unit);
    out.fc = static_cast<uint8_t>(fc);
    out.addr = static_cast<uint16_t>(addr);
    out.count = static_cast<uint16_t>(count);
    return true;
}

/** Parse "<n> [period_ms]"; a period below the minimum is refused, not clamped. */
bool parse_poll_args(const char *s, uint32_t &n, uint32_t &period_ms) {
    period_ms = reg::POLL_PERIOD_MS;
    if (!parse_field(s, 1, kMaxPolls, n)) {
        return false;
    }
    if (*s != '\0' && !parse_field(s, kMinPeriodMs, kMaxPeriodMs, period_ms)) {
        return false;
    }
    return *s == '\0';
}

/** Build the 8-byte FC03/FC04 request. Only these two function codes are built. */
bool build_request(const Request &r, uint8_t (&out)[kRequestBytes]) {
    if (r.fc != kFcReadHolding && r.fc != kFcReadInput) {
        return false;
    }
    out[0] = r.unit;
    out[1] = r.fc;
    out[2] = static_cast<uint8_t>(r.addr >> 8);
    out[3] = static_cast<uint8_t>(r.addr & 0xFF);
    out[4] = static_cast<uint8_t>(r.count >> 8);
    out[5] = static_cast<uint8_t>(r.count & 0xFF);
    const uint16_t crc = crc16(out, 6);
    out[6] = static_cast<uint8_t>(crc & 0xFF);
    out[7] = static_cast<uint8_t>(crc >> 8);
    return true;
}

void open_uart() {
    s_uart_errors = 0;
    pp::rs485_begin(reg::SERIAL_BAUD, kUartConfig);
    Serial1.setRxFIFOFull(1);  // bytes reach available() at once; the timing figures depend on it
    Serial1.onReceiveError([](hardwareSerial_error_t) { s_uart_errors = s_uart_errors + 1; });
}

/** Drop waiting bytes, then wait for 3.5 character times of idle (capped). @return bytes dropped. */
uint32_t drain_until_idle(uint32_t t35) {
    uint32_t n = 0;
    const uint32_t t0 = micros();
    uint32_t last = t0;
    while (micros() - last < t35 && micros() - t0 < kIdleWaitCapUs) {
        while (Serial1.available() > 0) {
            Serial1.read();
            n++;
            last = micros();
        }
        feed();
    }
    return n;
}

/** Received bytes with the time each was read, and the self-echo decision. */
struct RxFrame {
    uint8_t buf[kRxBufBytes] = {};
    uint32_t at_us[kRxBufBytes] = {};
    size_t n = 0;

    /** @return offset of the reply: 8 after an exact self-echo of @p req, else 0. */
    size_t echo_len(const uint8_t (&req)[kRequestBytes]) const {
        return n >= kRequestBytes && memcmp(buf, req, kRequestBytes) == 0 ? kRequestBytes : 0;
    }
    /** @return true while the bytes so far could still be the start of a self-echo. */
    bool echo_undecided(const uint8_t (&req)[kRequestBytes]) const {
        return n < kRequestBytes && memcmp(buf, req, n) == 0;
    }
};

/** @return true once the reply after the echo is complete (expected length or exception). */
bool reply_complete(const RxFrame &rx, const uint8_t (&req)[kRequestBytes], size_t expected) {
    if (rx.n == 0 || rx.echo_undecided(req)) {
        return false;
    }
    const size_t off = rx.echo_len(req);
    const size_t len = rx.n - off;
    if (len >= expected) {
        return true;
    }
    return len >= kExceptionBytes && rx.buf[off + 1] == (req[1] | kExceptionBit);
}

/** Classify the reply bytes @p f[0..len) of request @p r (echo already stripped). */
Outcome classify(const Request &r, const uint8_t *f, size_t len, size_t expected, Result &res) {
    if (len == 0) {
        return Outcome::kTimeout;
    }
    if (len >= kExceptionBytes && f[1] == (r.fc | kExceptionBit)) {
        if (!crc_ok(f, kExceptionBytes)) {
            return Outcome::kCrcError;
        }
        if (f[0] != r.unit) {
            return Outcome::kBadReply;
        }
        res.exception_code = f[2];
        return Outcome::kException;
    }
    if (len < expected) {
        // A complete, CRC-valid frame of another length is a wrong reply, not a cut one.
        if (len >= kMinReplyBytes && static_cast<size_t>(f[2]) + 5U == len && crc_ok(f, len)) {
            return Outcome::kBadReply;
        }
        return Outcome::kShort;
    }
    if (!crc_ok(f, expected)) {
        return Outcome::kCrcError;
    }
    if (f[0] != r.unit || f[1] != r.fc || static_cast<unsigned>(f[2]) != 2U * r.count) {
        return Outcome::kBadReply;
    }
    for (size_t i = 0; i < r.count; i++) {
        res.regs[i] = static_cast<uint16_t>((f[3 + 2 * i] << 8) | f[4 + 2 * i]);
    }
    return Outcome::kOk;
}

/**
 * @brief One request/response transaction on the open UART.
 * @param r Request (FC03/FC04 only).
 * @param rx Scratch receive buffer (large; kept off the loop task's stack).
 * @param res Filled with the outcome and raw timing evidence.
 */
void transact(const Request &r, RxFrame &rx, Result &res) {
    res = Result();
    uint8_t req[kRequestBytes] = {};
    if (!build_request(r, req)) {
        return;  // unreachable: the parser admits FC03/FC04 only
    }
    const uint32_t t35 = t3_5_us(reg::SERIAL_BAUD);
    const size_t expected = 5U + 2U * r.count;

    // 1. Stray bytes, then 3.5 character times of idle.
    res.stray_bytes = drain_until_idle(t35);

    // 2. Send.
    const uint32_t t_start = micros();
    Serial1.write(req, sizeof(req));
    Serial1.flush();  // until the last stop bit has left (RX is kept)
    const uint32_t t_tx_end = micros();

    // 3. Receive until complete or timeout; never end on a gap.
    rx.n = 0;
    while (!reply_complete(rx, req, expected) && micros() - t_tx_end < kResponseTimeoutUs) {
        if (Serial1.available() > 0 && rx.n < kRxBufBytes) {
            rx.buf[rx.n] = static_cast<uint8_t>(Serial1.read());
            rx.at_us[rx.n] = micros();
            rx.n++;
        } else {
            feed();
        }
    }

    // After the frame: 3.5 character times; anything more is trailing.
    const uint32_t t_after = micros();
    while (micros() - t_after < t35) {
        while (Serial1.available() > 0) {
            Serial1.read();
            res.trailing_bytes++;
        }
        feed();
    }

    // 4. Self-echo.
    const size_t off = rx.echo_undecided(req) ? 0 : rx.echo_len(req);
    res.self_echo = off == kRequestBytes;
    const size_t len = rx.n - off;

    // 5. Timing over the reply bytes only.
    if (len > 0) {
        res.replied = true;
        const uint32_t first = rx.at_us[off];
        res.turnaround_us = first - t_tx_end;
        res.rtt_us = rx.at_us[rx.n - 1] - t_start;
        for (size_t i = off + 1; i < rx.n; i++) {
            const uint32_t gap = rx.at_us[i] - rx.at_us[i - 1];
            if (gap > res.max_gap_us) {
                res.max_gap_us = gap;
            }
            if (gap > t35) {
                res.gap_over_3t5++;
            }
        }
    }

    // 6. Outcome.
    res.outcome = classify(r, rx.buf + off, len, expected, res);
}

/** Round µs to ms. */
uint32_t us_to_ms(uint32_t us) { return (us + 500U) / 1000U; }

void print_mode(const Request &r) {
    probe("modbus.mode", "unit:%u,fc:%u,addr:%u,count:%u,baud:%" PRIu32 ",fmt:%s",
          static_cast<unsigned>(r.unit), static_cast<unsigned>(r.fc), static_cast<unsigned>(r.addr),
          static_cast<unsigned>(r.count), reg::SERIAL_BAUD, kUartFmt);
}

/**
 * Print ``PROBE modbus.regs=addr:<a>,values:0x....,...`` directly: 125 values
 * do not fit probe()'s value buffer. Same prefix and line ending as probe().
 */
void print_regs(const Request &r, const Result &res) {
    char item[8];
    Serial.print("PROBE modbus.regs=addr:");
    Serial.print(static_cast<unsigned>(r.addr));
    Serial.print(",values:");
    for (size_t i = 0; i < r.count; i++) {
        snprintf(item, sizeof(item), i == 0 ? "0x%04x" : ",0x%04x",
                 static_cast<unsigned>(res.regs[i]));
        Serial.print(item);
    }
    Serial.print("\r\n");
    feed();
}

void modbus_read(const Request &r) {
    static RxFrame rx;
    static Result res;
    print_mode(r);
    open_uart();
    transact(r, rx, res);
    pp::rs485_end();
    probe("modbus.outcome", "%s", outcome_name(res.outcome));
    if (res.replied) {
        probe("modbus.turnaround_us", "%" PRIu32, res.turnaround_us);
        probe("modbus.rtt_ms", "%" PRIu32, us_to_ms(res.rtt_us));
    } else {
        probe("modbus.turnaround_us", "none");
        probe("modbus.rtt_ms", "none");
    }
    probe("modbus.self_echo", "%d", res.self_echo ? 1 : 0);
    probe("modbus.max_gap_us", "%" PRIu32, res.max_gap_us);
    probe("modbus.gap_over_3t5", "%" PRIu32, res.gap_over_3t5);
    if (res.outcome == Outcome::kException) {
        probe("modbus.exception_code", "%u", static_cast<unsigned>(res.exception_code));
    }
    if (res.outcome == Outcome::kOk) {
        print_regs(r, res);
    }
}

/** Running min / max / mean of a figure over the replies that arrived. */
struct Stat {
    uint32_t n = 0;
    uint32_t min = 0;
    uint32_t max = 0;
    uint64_t sum = 0;

    void add(uint32_t v) {
        if (n == 0 || v < min) {
            min = v;
        }
        if (v > max) {
            max = v;
        }
        sum += v;
        n++;
    }
    void print(const char *key) const {
        if (n == 0) {
            probe(key, "none");
            return;
        }
        probe(key, "min:%" PRIu32 ",max:%" PRIu32 ",mean:%" PRIu64, min, max, sum / n);
    }
};

/** Poll counters. */
struct PollTotals {
    uint32_t requests = 0;
    uint32_t ok = 0;
    uint32_t timeout = 0;
    uint32_t short_ = 0;
    uint32_t crc_error = 0;
    uint32_t exception = 0;
    uint8_t last_exception = 0;
    uint32_t bad_reply = 0;
    uint32_t protocol_mismatch = 0;
    uint32_t self_echo = 0;
    uint32_t stray_bytes = 0;
    uint32_t trailing_bytes = 0;
    uint32_t max_gap_us = 0;
    uint32_t gap_over_3t5 = 0;
    Stat turnaround_us;
    Stat rtt_ms;

    void add(const Result &res) {
        requests++;
        switch (res.outcome) {
        case Outcome::kOk:
            if (res.regs[kProtocolMajorIndex] == reg::PROTOCOL_MAJOR) {
                ok++;
            } else {
                protocol_mismatch++;  // wrong register block or byte order
            }
            break;
        case Outcome::kTimeout: timeout++; break;
        case Outcome::kShort: short_++; break;
        case Outcome::kCrcError: crc_error++; break;
        case Outcome::kException:
            exception++;
            last_exception = res.exception_code;
            break;
        case Outcome::kBadReply: bad_reply++; break;
        }
        self_echo += res.self_echo ? 1U : 0U;
        stray_bytes += res.stray_bytes;
        trailing_bytes += res.trailing_bytes;
        gap_over_3t5 += res.gap_over_3t5;
        if (res.max_gap_us > max_gap_us) {
            max_gap_us = res.max_gap_us;
        }
        if (res.replied) {
            turnaround_us.add(res.turnaround_us);
            rtt_ms.add(us_to_ms(res.rtt_us));
        }
    }
};

/**
 * Wait until millis() reaches @p t0_ms + @p offset_ms, yielding at least once
 * and feeding the watchdog. @return true if a console key asked to stop.
 */
bool wait_until(uint32_t t0_ms, uint32_t offset_ms) {
    do {
        if (key_pressed()) {
            return true;
        }
        delay(1);  // yield even when the period has already passed
        feed();
    } while (static_cast<int32_t>(millis() - t0_ms - offset_ms) < 0);
    return false;
}

void modbus_poll(uint32_t n, uint32_t period_ms) {
    static RxFrame rx;
    static Result res;
    Request r;
    r.unit = static_cast<uint8_t>(reg::UNIT_ID);
    r.fc = kFcReadInput;
    r.addr = reg::INPUT_START;
    r.count = reg::INPUT_COUNT;
    probe("modbus.mode",
          "unit:%u,fc:%u,addr:%u,count:%u,baud:%" PRIu32 ",fmt:%s,n:%" PRIu32 ",period_ms:%" PRIu32,
          static_cast<unsigned>(r.unit), static_cast<unsigned>(r.fc), static_cast<unsigned>(r.addr),
          static_cast<unsigned>(r.count), reg::SERIAL_BAUD, kUartFmt, n, period_ms);
    say("modbus poll: any console key stops early");
    open_uart();
    PollTotals t;
    bool stopped = false;
    const uint32_t t0 = millis();
    for (uint32_t i = 0; i < n; i++) {
        // Request i starts at t0 + i * period (at once if the previous one overran).
        if (wait_until(t0, i * period_ms)) {
            stopped = true;
            break;
        }
        transact(r, rx, res);
        t.add(res);
        if (t.requests % kProgressEvery == 0) {
            say("modbus poll: %" PRIu32 "/%" PRIu32 " ok:%" PRIu32 " timeout:%" PRIu32
                " other:%" PRIu32,
                t.requests, n, t.ok, t.timeout, t.requests - t.ok - t.timeout);
        }
    }
    pp::rs485_end();
    probe("modbus.requests", "%" PRIu32, t.requests);
    probe("modbus.ok", "%" PRIu32, t.ok);
    probe("modbus.timeout", "%" PRIu32, t.timeout);
    probe("modbus.short", "%" PRIu32, t.short_);
    probe("modbus.crc_error", "%" PRIu32, t.crc_error);
    if (t.exception > 0) {
        probe("modbus.exception", "count:%" PRIu32 ",last_code:%u", t.exception,
              static_cast<unsigned>(t.last_exception));
    } else {
        probe("modbus.exception", "count:0,last_code:none");
    }
    probe("modbus.bad_reply", "%" PRIu32, t.bad_reply);
    probe("modbus.protocol_mismatch", "%" PRIu32, t.protocol_mismatch);
    probe("modbus.self_echo", "%" PRIu32, t.self_echo);
    probe("modbus.stray_bytes", "%" PRIu32, t.stray_bytes);
    probe("modbus.trailing_bytes", "%" PRIu32, t.trailing_bytes);
    probe("modbus.uart_errors", "%" PRIu32, s_uart_errors);
    probe("modbus.max_gap_us", "%" PRIu32, t.max_gap_us);
    probe("modbus.gap_over_3t5", "%" PRIu32, t.gap_over_3t5);
    t.turnaround_us.print("modbus.turnaround_us");
    t.rtt_ms.print("modbus.rtt_ms");
    probe("modbus.stopped_early", "%d", stopped ? 1 : 0);
}

}  // namespace

void cmd_modbus(const char *arg) {
    Request r;
    uint32_t n = 0;
    uint32_t period_ms = 0;
    if (strncmp(arg, "read ", 5) == 0 && parse_read_args(arg + 5, r)) {
        modbus_read(r);
    } else if (strncmp(arg, "poll ", 5) == 0 && parse_poll_args(arg + 5, n, period_ms)) {
        modbus_poll(n, period_ms);
    } else {
        probe("modbus.refused", "%s", kUsage);
    }
}
