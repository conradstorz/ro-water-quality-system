/**
 * @file probe_out.h
 * @brief Probe output and the task-watchdog feed shared by every module.
 *
 * Every fact is one line: ``PROBE <section>.<key>=<value>``, the grammar of the
 * sensor-node probe (firmware/bringup), so ``bringup_capture.parse_probe_line``
 * reads it unchanged. Output goes to ``Serial`` only (native USB CDC). stdout
 * (printf) is the core's UART0 console on GPIO43/44, which this board does not
 * bring out, so it is never used.
 */
#pragma once

#include <stdint.h>

/** Probe format version printed at report start; bump when keys change meaning. */
constexpr int kProbeFormatVersion = 1;

/**
 * @brief Print one probe line and feed the task watchdog.
 * @param key "<section>.<key>".
 * @param fmt printf format of the value.
 */
void probe(const char *key, const char *fmt, ...) __attribute__((format(printf, 2, 3)));

/**
 * @brief Print a free-text line (never starts with "PROBE ") and feed the watchdog.
 * @param fmt printf format.
 */
void say(const char *fmt, ...) __attribute__((format(printf, 1, 2)));

/**
 * @brief Feed the task watchdog, unless ``wdt test`` has stopped feeding.
 *
 * Every blocking loop calls this. A no-op before the loop task is subscribed.
 */
void feed();

/** @return true once the loop task is subscribed to the task watchdog. */
bool wdt_subscribed();

/** @return result of the task-watchdog reconfigure call (esp_err_t), or -1 if not run yet. */
int wdt_config_result();

/** @brief Wait @p ms milliseconds while feeding the watchdog. */
void wait_ms(uint32_t ms);

/**
 * @return true if a non-line-ending byte is waiting on the console (consumes
 *         bytes). CR and LF are skipped so the tail of the CRLF that ended the
 *         command line does not count as a stop request.
 */
bool key_pressed();
