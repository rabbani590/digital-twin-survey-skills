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

- RS-485 (Modbus RTU, BACnet MS/TP): the workbook allows 31 standard devices for each trunk, including spare. Many designers use fewer, for speed and easier fault finding.
- Do not mix Modbus RTU and BACnet MS/TP on one trunk.
- Modbus TCP, BACnet/IP: one network port and address for each device. Agree them with the site's IT team.
- LoRaWAN and other wireless: check the signal on site, mainly in basements and plant rooms.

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
