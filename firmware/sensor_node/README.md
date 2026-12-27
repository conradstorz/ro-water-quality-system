# Sensor ESP32 firmware
Sensor-node firmware. So far: node identity, the Modbus RTU server and the 1-Wire probe service. The service runs only in the PC build, on a fake bus; the ESP32-S3 build has no 1-Wire bus driver yet (issue #19) and serves an empty snapshot. There are no other sensor drivers, and no calibration store or watchdog yet; they must follow the subsystem specification. Runtime: ADR-0007. Do not put actuator logic here.

- `lib/sensor_node/`: the node logic, with no Arduino or ESP-IDF includes.
- `src/host/`: PC program with fake hardware (env `native`).
- `src/esp32/`: UART, clock and ID-jumper adapters (env `esp32s3`).

## Build and flash
From this directory:

```
pio run -e native                              # PC build, needs g++ on PATH
pio run -e esp32s3                             # board build
pio run -e esp32s3 -t erase --upload-port COMx   # esptool erase-flash (whole chip)
pio run -e esp32s3 -t upload --upload-port COMx
```

- Run the `esp32s3` commands from PowerShell or cmd: the platform's tool installer refuses Git Bash (MSys).
- This project keeps its PlatformIO platforms and packages in `~/.platformio-pioarduino` (`core_dir`), downloaded on the first build of each env. Do not point it back at `~/.platformio`: in a trial on a copy of that directory, installing this platform there made `firmware/bringup` fail to build (`No module named 'intelhex'`).
- Flashing project firmware starts with the erase step (ADR-0012). It removes whatever is on the board, such as the bring-up probe. Meet the safety preconditions below first.
- The firmware prints nothing and does not use UART0 or PSRAM from project code. It drives only GPIO17 (UART1 TX) and, if enabled, GPIO21. The ROM, bootloader and core may still print to the console at boot.
- The ID inputs rely on the external pull-ups. Without them GPIO4-7 float and the unit ID is unpredictable, so "silent with no link" holds only with the pull-ups fitted.
- No driver-enable is a bench-only default. The ADR-0012 carrier has a THVD1450 with DE and /RE on GPIO21, so a default build never transmits there. For it, or any transceiver with a direction pin, uncomment `build_flags = -DRO_RS485_DE_PIN=21` in `platformio.ini`. GPIO21 then needs the 10 kohm pull-down from `pinout.yaml`.
- The UART is set to hand over bytes after 1 byte or 1 idle character. The server times its 2006 us (3.5 characters of 11 bits at 19200) frame gap at read, so this timing is unproven until the bench run: bytes might be handed over in pairs (unverified).

## Safety preconditions (bench)
Before erasing or flashing. These replace the bring-up probe's list for this firmware, which needs parts on the headers.
- Bare board, out of any carrier, powered and flashed over USB (the "COM" port).
- No 24 V trunk, no 5Vin, no pump, valves or mains connected.
- Only the bench wiring below on the headers.
- Erasing destroys the image on the board. The factory image is backed up (ADR-0012 bench note).
- No eFuse is written.

## 1-Wire probe service
`lib/sensor_node/src/ro_onewire.*`, behind the `OneWireBus` interface in `ro_hal.hpp`. Each acquisition searches the bus, starts a conversion on each probe and checks that it began, waits 750 ms without blocking, reads each DS18B20 and commits one snapshot. `step()` makes at most one bus call, so that Modbus frames are not split.

- **Rescan interval: 2 s, a bench value.** `ONEWIRE_INTERVAL_US`; every acquisition rescans. The production value is TBD (ADR-0009).
- A value is valid only if the ROM and scratchpad CRCs are good, the configuration byte has its fixed bits, and the temperature is within -55 to +125 degC. The last two catch a line stuck low, whose all-zero data passes the CRC as 0.00 degC.
- A device with a bad ROM CRC gets no slot; `onewire_bus_status` shows crc_errors. It also does when a device answers the reset but the search then fails.
- With more than 8 devices, `onewire_scan_generation` follows only the 8 listed. With more than 32, the 8 listed may not be the lowest.
- An empty bus is a completed acquisition: it commits no devices and sets no_presence. The node is then operational. It also raises fault bit 10, even on a node that never had a probe.
- Only family 0x28 is read. Every other family, DS2438 included, shows its ROM ID and unsupported_family.
- **Missing:** a probe that disappears keeps its slot, marked missing, until it returns or the node restarts. Present devices take its slot if all 8 are needed.
- **Stale:** the node could not renew the value: the search failed (after 10 failed searches in a row, a probe not found is missing instead), the bus is shorted, or the probe did not start its conversion. A stale slot has no value and is not valid.
- **Short:** after a reset finds the line low, the node issues no more resets (issue #15). It senses the line at each acquisition and resumes when it is high.
- **Age** counts from the last completed attempt, failed ones included. A failed attempt leaves no value, so no old value looks fresh.
- **Fault bit 10** is raised by any bus status bit, and by any DS18B20 without a valid value or any missing device. It never changes `validity_mask`.
- **85.00 degC is never valid.** It is the DS18B20's power-on value, so it also appears after a supply dip during a conversion. A true reading of exactly 85.00 degC is lost.
- The start of a conversion is checked by reading the busy signal, which needs externally powered probes (the bench wiring). Unverified on hardware.

## Known limitations
- If the UART does not open, the server is not started: the node is silent and reports nothing.
- With driver-enable, a transmit-complete wait that times out (200 ms) is not reported; driver-enable is dropped anyway, which could cut a reply short.
- An echo that arrives split, merged with the next request, or after another frame is not recognised (see `ro_modbus_rtu.hpp`).

## First slice: one DS18B20 over RS485 (agreed 2026-11-25)
Production firmware increment on temporary bench wiring: bare ESP32-S3 board on USB power, no 24 V trunk, pump or valves. Master: PC with a USB-RS485 adapter.

**In scope**
- Full 100-199 input block as one atomic snapshot, and holding 200-202. The node reports protocol 1.3.
- C++ register codec generated from `protocol/register_map.yaml`; logic in a framework-independent library tested with the `native` env.
- One DS18B20 in a 1-Wire slot, behind a driver interface. Every other channel is not installed.
- `module_status` operational, `critical_age_ms` and `sensor_error_code` as in spec section 5.
- Task watchdog, `boot_counter` and watchdog-reset reporting.

**Deferred:** controller status block (220-227), 1-Wire name table (240-322), calibration store, DS2482 driver, LCD and buttons.

**Done when**
- `ro-tools read --serial` shows the live probe temperature.
- Unplugging the probe clears its slot's valid bit and no stale value is shown as good.
- Illegal function codes and addresses and bad CRCs are rejected.
- A one-hour polling run has no CRC errors or timeouts (needs a polling loop in `ro-tools`).
- Host tests run the Python client against the host-built C++ codec.

## Bench wiring (temporary, not the carrier pin map)
- DS18B20, three-wire power (not parasitic): VDD to 3V3, GND to GND, DQ to GPIO38, 4.7 kohm from DQ to 3V3. Keep the lead short; there is no ESD or short protection.
- Node ID 1: 10 kohm pull-ups to 3V3 on GPIO4-7, and GPIO4 linked to GND. With no link the node stays silent.
- RS485 module: a 3.3 V MAX3485 TTL interface board (ordered 2026-11-25, not yet received), powered from 3V3. UART1 TX GPIO17 to the module's receive input. Its transmit output goes to RX GPIO18 through a 1 kohm series resistor, with a 10 kohm pull-up from GPIO18 to 3V3 (`pinout.yaml`, ADR-0012 section 3). If it has a direction input, GPIO21 to it (see Build and flash).
- Rejected: the "TTL RS485 XY-485" board (owner read MAX485 and 74HC04D on it, 2026-11-25). MAX485 is a 5 V part, and a 74HC input at 5 V needs 3.5 V for a guaranteed high, so do not connect it to the ESP32.

**TBD (check before wiring):** the new board's chip marking; whether it has a direction pin or switches automatically (if automatic, GPIO21 is unused); what its TXD/RXD labels mean; whether it has its own 120 ohm termination or bias; A/B polarity against the USB adapter; whether it echoes the node's own transmission to RXD. The firmware discards one received frame that is exactly the reply it just sent; check on the bench that any echo arrives that way. Tested on the PC only.

**Unverified on hardware:** the whole `esp32s3` build, including the boot-time quad-PSRAM probe by the Arduino core (ADR-0007), UART timing against the frame gap, driver-enable timing, and echo handling on a real transceiver.
