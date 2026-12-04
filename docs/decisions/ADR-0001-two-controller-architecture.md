# ADR-0001: Main ESP32-S3 + RS485 sensor node
**Accepted as design baseline (2026-11-10).**
**Amended 2026-12-03 (ADR-0014):** the main controller is the Hankerila HKL-EA8, a classic ESP32 (ESP32-WROOM-32E), not an ESP32-S3. Read "ESP32-S3" in this record as "the main controller".
Use industrial ESP32-S3 relay controller for actuation, safety-status inputs, networking, and system state machine. Use a second ESP32 as Modbus RTU sensor server. Motivation: main board may lack exposed GPIO; isolate sensor acquisition complexity; preserve modularity. Main controller owns decisions. Independent hardwired safety remains essential.
