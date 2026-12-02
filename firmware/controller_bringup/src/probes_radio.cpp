/**
 * @file probes_radio.cpp
 * @brief Ethernet (W5500), passive Wi-Fi scan, passive BLE scan. Each runs only
 *        on its console command.
 *
 * Privacy: neighbours' networks and devices are logged as counts, RSSI and
 * channel only. No SSID, BSSID, BLE address or device name is read into a
 * probe line. Ethernet opens no socket of its own (the ETH library's DHCP
 * client is the only traffic).
 */
#include <Arduino.h>
// The core's BLEScan.h (Arduino-ESP32 3.3.13) has an unused parameter in an
// inline function; relaxed for these two headers only.
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-parameter"
#include <BLEDevice.h>
#include <BLEScan.h>
#pragma GCC diagnostic pop
#include <ETH.h>
#include <WiFi.h>

#include <inttypes.h>

#include "pin_policy.h"
#include "probe_out.h"
#include "probes.h"

namespace {

constexpr uint32_t kEthWaitMs = 15000;
constexpr uint32_t kWifiScanTimeoutMs = 20000;
constexpr uint32_t kBleScanS = 5;
constexpr uint32_t kBleScanTimeoutMs = 9000;
constexpr int kMaxApLines = 32;

bool s_eth_started = false;

/** RSSI histogram buckets (dBm): <-90, -90..-81, -80..-71, -70..-61, >=-60. */
struct RssiHistogram {
    unsigned bucket[5] = {};
    void add(int rssi) {
        if (rssi < -90) {
            bucket[0]++;
        } else if (rssi <= -81) {
            bucket[1]++;
        } else if (rssi <= -71) {
            bucket[2]++;
        } else if (rssi <= -61) {
            bucket[3]++;
        } else {
            bucket[4]++;
        }
    }
    void print(const char *key) const {
        probe(key, "lt-90:%u,-90..-81:%u,-80..-71:%u,-70..-61:%u,ge-60:%u", bucket[0], bucket[1],
              bucket[2], bucket[3], bucket[4]);
    }
};

void ble_scan_done(BLEScanResults) {}

}  // namespace

void cmd_eth() {
    if (s_eth_started) {
        probe("eth.begin", "already_started");
    } else {
        s_eth_started = pp::eth_begin();
        probe("eth.begin", "%s", s_eth_started ? "ok" : "failed");
        if (!s_eth_started) {
            return;
        }
    }
    probe("eth.mac", "%s", ETH.macAddress().c_str());
    const uint32_t t0 = millis();
    while (!ETH.hasIP() && millis() - t0 < kEthWaitMs) {
        wait_ms(100);
    }
    probe("eth.link_up", "%d", ETH.linkUp() ? 1 : 0);
    probe("eth.speed_mbps", "%u", static_cast<unsigned>(ETH.linkSpeed()));
    probe("eth.full_duplex", "%d", ETH.fullDuplex() ? 1 : 0);
    if (ETH.hasIP()) {
        probe("eth.dhcp_ip", "%s,ms:%" PRIu32, ETH.localIP().toString().c_str(), millis() - t0);
    } else {
        probe("eth.dhcp_ip", "none_within_ms:%" PRIu32, kEthWaitMs);
    }
    probe("eth.sockets_opened", "0");
}

void cmd_eth_off() {
    if (!s_eth_started) {
        probe("eth.off", "not_started");
        return;
    }
    pp::eth_end();
    s_eth_started = false;
    probe("eth.off", "1");
}

void cmd_wifi() {
    WiFi.persistent(false);
    WiFi.setAutoReconnect(false);
    if (!WiFi.mode(WIFI_STA)) {
        probe("wifi.scan", "error:mode_sta_failed");
        return;
    }
    // async (polled, so the task watchdog is fed), show hidden, passive.
    int16_t n = WiFi.scanNetworks(true, true, true);
    const uint32_t t0 = millis();
    while (n == WIFI_SCAN_RUNNING && millis() - t0 < kWifiScanTimeoutMs) {
        wait_ms(100);
        n = WiFi.scanComplete();
    }
    if (n < 0) {
        probe("wifi.scan", "error:%d", static_cast<int>(n));
    } else {
        probe("wifi.scan", "passive,ms:%" PRIu32, millis() - t0);
        probe("wifi.ap_count", "%d", static_cast<int>(n));
        RssiHistogram h;
        for (int i = 0; i < n; i++) {
            const int rssi = static_cast<int>(WiFi.RSSI(static_cast<uint8_t>(i)));
            h.add(rssi);
            if (i < kMaxApLines) {
                char key[24];
                snprintf(key, sizeof(key), "wifi.ap_%d", i);
                probe(key, "rssi:%d,channel:%d", rssi,
                      static_cast<int>(WiFi.channel(static_cast<uint8_t>(i))));
            }
        }
        h.print("wifi.rssi_histogram");
    }
    WiFi.scanDelete();
    WiFi.mode(WIFI_OFF);
    probe("wifi.radio_off", "1");
}

void cmd_ble() {
    if (!BLEDevice::init("")) {
        probe("ble.scan", "error:init_failed");
        return;
    }
    BLEScan *scan = BLEDevice::getScan();
    scan->setActiveScan(false);  // passive: no scan requests are sent
    scan->setInterval(100);
    scan->setWindow(99);
    if (!scan->start(kBleScanS, ble_scan_done, false)) {
        probe("ble.scan", "error:start_failed");
        BLEDevice::deinit(false);
        return;
    }
    const uint32_t t0 = millis();
    while (scan->isScanning() && millis() - t0 < kBleScanTimeoutMs) {
        wait_ms(100);
    }
    if (scan->isScanning()) {
        scan->stop();
    }
    BLEScanResults *res = scan->getResults();
    const int count = res != nullptr ? res->getCount() : 0;
    probe("ble.scan", "passive,s:%" PRIu32 ",ms:%" PRIu32, kBleScanS, millis() - t0);
    probe("ble.advertiser_count", "%d", count);
    RssiHistogram h;
    for (int i = 0; i < count; i++) {
        h.add(res->getDevice(static_cast<uint32_t>(i)).getRSSI());
    }
    h.print("ble.rssi_histogram");
    scan->clearResults();
    BLEDevice::deinit(false);  // false: keep memory so 'ble' can run again
    probe("ble.radio_off", "1");
}
