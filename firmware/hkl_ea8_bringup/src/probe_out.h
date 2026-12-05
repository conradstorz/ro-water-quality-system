/**
 * @file probe_out.h
 * @brief Probe output and the task-watchdog feed shared by every module.
 *
 * Every fact is one line: ``PROBE <section>.<key>=<value>``, the grammar of the
 * sensor-node probe (firmware/bringup), so ``bringup_capture.parse_probe_line``
 * reads it unchanged. Output goes to ``Serial`` (UART0, the CH340).
 */
#pragma once

#include <stdint.h>

/** Probe format version printed at report start; bump when keys change meaning. */
constexpr int kProbeFormatVersion = 1;

/** Print one probe line and feed the task watchdog. @p key is "<section>.<key>". */
void probe(const char *key, const char *fmt, ...) __attribute__((format(printf, 2, 3)));

/** Print a free-text line (never starts with "PROBE ") and feed the watchdog. */
void say(const char *fmt, ...) __attribute__((format(printf, 1, 2)));

/** Feed the task watchdog; a no-op before the loop task is subscribed. */
void feed();

/** @brief Wait @p ms milliseconds while feeding the watchdog. */
void wait_ms(uint32_t ms);

/** @return true if a non-line-ending byte is waiting on the console (consumes bytes). */
bool key_pressed();
