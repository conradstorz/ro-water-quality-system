/**
 * @file probes.h
 * @brief Probe sections and console commands of the controller bring-up probe.
 *
 * Read-only probes are rerun by ``report``. Commands with an effect on the board
 * are listed in README.md "Console commands".
 */
#pragma once

#include <stdint.h>

/* probes_system.cpp: read-only chip, memory and boot evidence */
void probe_boot_snapshot();
void probe_build();
void probe_reset();
void probe_chip_and_mac();
void probe_flash();
void probe_psram();
void probe_heap();
void probe_temperature();
void probe_strap();
void probe_efuse();
void probe_wdt_config();

/* probes_board.cpp: I2C devices, DI inputs, RTC */
void probe_i2c_scan();
void probe_tca9554();
void probe_rtc();
void probe_di();
void cmd_di_watch();
void cmd_rtc_set(const char *arg);

/* probes_relay.cpp: armed relay commands */
void cmd_relay(const char *arg);
void cmd_wdt_test(const char *arg);
/** @return true while ``wdt test`` has stopped feeding the watchdog. */
bool wdt_starving();

/* probes_io.cpp: RGB, buzzer, SD, RS485 */
void cmd_rgb();
void cmd_buzz();
void cmd_sd(bool write_test);
void cmd_rs485(const char *arg);

/* probes_modbus.cpp: read-only Modbus RTU master test (FC03/FC04 only) on UART1 */
void cmd_modbus(const char *arg);

/* probes_radio.cpp: Ethernet, Wi-Fi, BLE (each only on command) */
void cmd_eth();
void cmd_eth_off();
void cmd_wifi();
void cmd_ble();
