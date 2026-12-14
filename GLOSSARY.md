# RO Water Quality System

Monitoring and control of a reverse-osmosis water system: remote units measure, and one main controller decides.

## Language

**Sensor node**:
A complete remote measuring unit: one **carrier board** with its enclosure and connected sensors. It measures and reports, and never commands an actuator.
_Avoid_: Remote sensor, sensor board, slave

**Carrier board**:
The circuit board inside a **sensor node** that holds the processor board and every sensor input circuit. All nodes use the same design.
_Avoid_: Remote sensor board, sensor input board, motherboard
