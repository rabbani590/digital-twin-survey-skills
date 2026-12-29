# Choosing IO points

Use this for equipment that has no standard template, or to check a point list. The templates are in `point-templates.json`, and [point-sources.md](point-sources.md) shows which published source supports each one and which points rest on common practice only.

## Signal types

Directions are seen from the controller.

| Signal | Meaning | Typical examples |
|---|---|---|
| AI | A measured value on a wire | 4-20 mA or 0-10 V transmitter, Pt1000 or NTC temperature sensor |
| AO | A variable command | 0-10 V valve, damper or drive speed |
| DI | An on/off state, or pulses | Volt-free run, trip, float switch or filter switch contact; meter pulse output |
| DO | An on/off command | Start relay, solenoid valve |
| COMM | A value read over a network | Modbus RTU or TCP, BACnet MS/TP or IP, M-Bus, LoRaWAN |

A pulse output counts as one DI. Check that the input is fast enough for the pulse rate. A temperature sensor wired as Pt1000 or NTC needs an input that accepts resistance, so write the type in the device `spec`.

## Counting

- One value is one point. A room sensor reading temperature, humidity and CO2 over Modbus is one device and three COMM points.
- COMM points use no IO channel. They use a place on the bus, a controller port, and often a licensed point.
- Existing sensors still need a channel if the new controller will read them. Only the purchase changes.
- Count each value once, at the best source. Prefer the machine's own port when it has one.
- Add spare for each signal type in each panel, then round up to whole modules. Spare in one panel does not help another.
- Do not fold DI into spare AI, or the reverse, unless the controller has universal inputs. If it does, say so and size those together.

## Network limits

| Network | What the workbook uses | Source |
|---|---|---|
| Any RS-485 trunk | 31 devices with spare included, because 32 devices with the controller are always allowed without a repeater. Many designers use fewer, for speed and easier fault finding | [Modbus over serial line V1.02](https://millenia.cars.aps.anl.gov/software/epics/Modbus_over_serial_line_V1_02.pdf) |
| Modbus RTU, Modbus ASCII | Addresses 1 to 247. 1000 m at 9600 baud. The mode, speed and parity must be the same for every device on a trunk, so RTU and ASCII never share one | The same document |
| BACnet MS/TP | Controllers use addresses 0 to 127. About 1200 m. One speed on the whole trunk | [Chipkin](https://docs.chipkin.com/kb/bacnet-mstp), a protocol software maker, not the standard itself |
| Modbus TCP, BACnet/IP, OPC UA, MQTT | One network port and address for each device. Agree them with the site's IT team. Copper Ethernet up to 100 m | [Cisco](https://www.cisco.com/c/en/us/support/docs/routers/10000-series-routers/46792-ethbase.html), for 100BASE-TX |
| LoRaWAN | Check the signal on site, mainly in basements and plant rooms. In India, low power equipment at 865 to 868 MHz needs no licence but does need type approval | [Rules of 2021, Gazette of India](https://dotws.cdot.in/sites/default/files/The%20use%20of%20low%20power%20equipment%20in%20the%20frequency%20band%20865-867%20MHz%20for%20short%20range%20devices%20%28Exemption%20from%20License%29%20Rules%2C%202021.pdf) |
| EnOcean | Plan 10 to 12 m for each gateway. Fire walls, lift shafts and staircases block it, so plan each fire section apart. Ask for the frequency allowed in the country | [EnOcean AN001](https://www.enocean.com/wp-content/uploads/application-notes/AN001_RANGE_PLANNING_2026-1.pdf) |

Do not mix Modbus and BACnet MS/TP on one trunk. The workbook gives each its own.

How the Gateway Sizing sheet works:

- **Points with spare** = network points x (1 + spare), rounded up.
- **RS-485 ports** = devices x (1 + spare) / 31, rounded up, for each protocol. Meters behind a converter use the converter's port, not one on the panel.
- **Fullest trunk:** the survey does not say which device is on which trunk, so devices are shared as evenly as possible by points. A less even split on site is slower. The trunk length check does the same with the cable lengths.
- **Time to read a Modbus trunk** = points on the fullest trunk x (characters x bits / baud + answer time). RTU: 24 characters of 11 bits, which is an 8-character request, a 9-character reply for a two-register value, and two pauses of 3.5. ASCII: 36 characters of 10 bits. This is the slowest case, because most meters give many values in one reply.
- **Data for 30 days** = points x bytes per value x readings. The size of a value is an assumption. Connection overhead is not included.
- **Cloud message units**: AWS IoT Core counts blocks of [5 KB](https://aws.amazon.com/iot-core/pricing/additional-details), Azure IoT Hub blocks of [4 KB](https://learn.microsoft.com/azure/iot-hub/iot-hub-devguide-quotas-throttling) in its paid tiers. The sheet assumes one message for each panel at each reading. Check the current price page before quoting a cost.

## Starting set for unlisted equipment

| Equipment | Start with |
|---|---|
| Anything with a motor | Run status, trip, auto/manual status |
| Anything that heats or cools | Supply and return temperature |
| Anything that moves a fluid | Pressure or flow at the outlet |
| Anything that stores | Level, plus high and low alarm |
| Anything with its own controller | Run and common alarm over its port, then its main values |
| A room that matters | Temperature and humidity, then CO2 or pressure as the use requires |

## Read-only equipment

Lifts, fire pumps, boilers, gas and CO detection, medical gas and vacuum, sterilisers, fume hoods, isolation room pressure, furnaces and fuel tanks are marked `read_only` in the templates. They never get AO or DO points, even with `--include-control`. Keep it that way when adding points by hand: read status and alarms from the maker's volt-free contacts or port, and leave control with the certified system.

## By building type

- **Hospital:** pressure in isolation and procedure rooms, medical gas pressure and alarms (monitoring only), generator and UPS status, medicine storage temperature.
- **Factory:** energy by production line, compressed air pressure, process water, exhaust and stack values, clean room pressure.
- **Cold storage and food:** room temperatures, door status, refrigeration pressures, compressed air, effluent quality.
- **Data centre:** rack power and inlet temperature, precision cooling, UPS and batteries, water leak detection.
- **Laboratory and clean room:** room pressure, particle count, fume hood airflow, gas detection.
- **Hotel and leisure:** hot water temperature, pool water quality, lift status, energy by area.
- **Real estate:** tenant energy and water meters, tank levels, pumps, car park CO, common-area air quality.

These are prompts for the survey, not legal requirements. Local codes and the client's specification come first.
