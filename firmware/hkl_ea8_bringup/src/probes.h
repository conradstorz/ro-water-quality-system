/**
 * @file probes.h
 * @brief Probe sections and console commands of the HKL-EA8 bring-up probe.
 */
#pragma once

#include <stdint.h>

/** What setup() recorded around the boot-time relay all-off write. */
struct BootRecord {
    int reset_reason;
    uint32_t strap_raw;
    bool bus_ok;
    uint8_t relay_off_rc;  ///< Wire.endTransmission() code of the all-off write
    int64_t relay_off_us;  ///< esp_timer time of that write
    bool readback_ok;
    uint8_t readback;  ///< relay port pin levels read right after the write
};

/** Filled once by setup(). */
extern BootRecord g_boot;

/* Read-only report sections */
void probe_boot();
void probe_build();
void probe_chip();
void probe_heap();
void probe_i2c_scan();
void probe_relay_port();
void probe_inputs();
void probe_ads1115();
void probe_mcp4725();

/* Console commands */
void cmd_relay_off();
void cmd_inputs_watch();
void cmd_eth();
void cmd_eth_off();

/* rs485.cpp: RS485 on UART1 (the only RS485 transmit): beacon and tests */
void cmd_rs485(const char *arg);
/** Open UART1 idle at boot so GPIO13 (TX) holds the transceiver in receive. */
void rs485_idle_begin();
/** Start the beacon (one frame per second at 19200 8E1). */
void rs485_beacon_begin();
/** Send the beacon when due; called from feed(). Paused while an rs485 test runs. */
void rs485_service();
/** Report section: beacon state. */
void probe_rs485();
