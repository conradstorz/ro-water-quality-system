/**
 * @file debounce.h
 * @brief Per-input debouncer for eight digital inputs. Plain C++ (no Arduino),
 *        so host_test/logic_cli.cpp builds it on the PC.
 */
#pragma once

#include <stdint.h>

/**
 * Accepts a new level for input n only after the raw level has differed from the
 * accepted one, without interruption, for at least the debounce time. Each input
 * is timed on its own, so a chattering input does not delay the others.
 */
class InputDebouncer {
public:
    explicit InputDebouncer(uint32_t debounce_ms) : debounce_ms_(debounce_ms) {}

    /** Take the first sample as the accepted state (no change is reported). */
    void reset(uint8_t raw, uint32_t now_ms) {
        stable_ = raw;
        last_raw_ = raw;
        for (uint32_t &t : since_) {
            t = now_ms;
        }
    }

    /**
     * @brief Feed one sample.
     * @param raw     Bit n set = input n+1 active.
     * @param now_ms  Sample time (wraps; only differences are used).
     * @return Mask of inputs whose accepted level changed with this sample.
     */
    uint8_t update(uint8_t raw, uint32_t now_ms) {
        const uint8_t moved = static_cast<uint8_t>(raw ^ last_raw_);
        last_raw_ = raw;
        uint8_t changed = 0;
        for (int i = 0; i < 8; i++) {
            const uint8_t bit = static_cast<uint8_t>(1U << i);
            if (moved & bit) {
                since_[i] = now_ms;  // raw level moved: restart this input's timer
            }
            if (((raw ^ stable_) & bit) && now_ms - since_[i] >= debounce_ms_) {
                changed |= bit;
            }
        }
        stable_ ^= changed;
        return changed;
    }

    /** Accepted levels, bit n = input n+1 active. */
    uint8_t state() const { return stable_; }

private:
    uint32_t debounce_ms_;
    uint8_t stable_ = 0;
    uint8_t last_raw_ = 0;
    uint32_t since_[8] = {0, 0, 0, 0, 0, 0, 0, 0};
};
