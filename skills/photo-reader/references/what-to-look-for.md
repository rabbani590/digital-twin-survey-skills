# What to look for in a site photo

Use this to name what a photo shows and to know which values matter. Write the type in `photos.csv` exactly as in the first column, because the IO summary uses these names. The full list of types is in `assets/equipment-types.json`. The clues are general practice, not a standard. When two types fit, use `type=low` and say why in `unclear`.

## Electrical

| Type | What it looks like | Read |
|---|---|---|
| `main_lt_panel` | Floor-standing row of cubicles with a large incomer, busbar chamber and phase lamps | Incomer frame and trip setting, bus rating, each feeder label, meters on the door |
| `distribution_board` | Small wall box with a row of MCBs | Incomer rating, number of ways, circuit labels |
| `energy_meter` | Square display on a panel door or DIN rail, shows V, A, kW, kWh | Make, model, CT ratio, accuracy class, RS485 terminals (often D+ and D-, or A and B), pulse output |
| `transformer` | Finned oil tank or dry coils behind mesh | kVA, HV and LV volts and amps, vector group, impedance |
| `diesel_generator` | Engine and alternator on a frame, or a canopy with an exhaust | kVA and whether it is prime or standby, volts, controller make and its port |
| `ups` / `battery_bank` | Cabinet with a mimic display / racks of blocks | kVA, input and output volts / Ah, volts per block, number of blocks |
| `solar_inverter` | Wall box with DC plugs below, near PV cables | kW, MPPT inputs, port or data stick |
| `capacitor_bank` | Panel with a power factor relay and contactors | kVAr, number of steps, relay model |
| `vfd` | Finned box with a keypad that shows Hz | kW, input and output amps, bus port or option card |

## Water

| Type | What it looks like | Read |
|---|---|---|
| `water_pump` | Motor joined to a volute or a vertical multistage stack | Pump plate (flow, head) and motor plate (kW, V, A, rpm) apart |
| `fire_pump` / `jockey_pump` | Red pumps and pipes. The jockey is the small one | Duty, driver, controller. Only monitored, never commanded |
| `water_meter` | Round register with a flow arrow on the body, usually flanged or threaded | DN, Q3 or Qn, m³ reading, pulse value such as 1 pulse = 10 L, socket for a pulse probe |
| `btu_meter` | Calculator with a flow part and two temperature probes | DN, flow range, kWh or ton-hours, M-Bus, BACnet or Modbus card |
| `water_tank` | Tank, sump cover or overhead tank | Volume, material, level gauge, float switch |
| `water_treatment` | Pressure vessels, membrane tubes, dosing pumps, control box | Capacity in m³/h or LPH, gauges, conductivity or TDS display |

## HVAC and air

| Type | What it looks like | Read |
|---|---|---|
| `chiller` | Long shell-and-tube barrels with compressors, or an outdoor block with fans on top | Cooling capacity and electrical input apart, refrigerant, volts, controller port |
| `cooling_tower` | Open box or round tower with louvres and a top fan | Heat rejection or flow, fan kW |
| `ahu` | Insulated box sections with duct ends and access doors | Airflow, static pressure, fan kW, filter gauges |
| `fcu` / `split_ac` | Ceiling or cassette unit on chilled water / indoor unit with refrigerant pipes | Capacity, valve and thermostat |
| `vrf_outdoor` | Tall outdoor cabinets in a row with top fans | Capacity in HP or kW, central controller port |
| `exhaust_fan` | Axial fan in a wall or a roof cowl | Airflow, kW |
| `iaq_sensor`, `temp_humidity_sensor`, `co_sensor`, `co2_sensor` | Small wall housing with slots | Measured gases, supply, output, last calibration date |

## Plant, gas and process

| Type | What it looks like | Read |
|---|---|---|
| `air_compressor` / `air_dryer` | Cabinet with a control display and oil separator / smaller cabinet after it on the same line | kW, bar, flow, running hours, controller port |
| `steam_boiler` | Horizontal shell with a burner, gauge glass and safety valves | Steam t/h, bar, fuel. Read from outside only |
| `medical_gas_system` | Cylinder rows with chains, manifold box with bank pressures, coloured pipes | Gas name on the sign, bank and line pressures. Only monitored |
| `vacuum_pump` / `medical_vacuum_plant` | Pump on a plinth with an oil mist filter / several with one receiver | kW, vacuum level |
| `pressure_sensor` / `pressure_switch` | Small cylinder with a cable plug / box with a scale and screws | Range and 4-20 mA / set point and difference |
| `level_sensor`, `temperature_sensor` | Head on a tank top / probe head in a pocket | Range, output |

## Easily confused

- **Gauge or sensor.** A dial with no cable is a gauge. It gives no signal, so it is not a device to connect.
- **Pressure switch or transmitter.** A switch gives on and off (DI). A transmitter gives a range (AI). The label says which.
- **Water meter or BTU meter.** Two temperature probes make it a BTU meter.
- **Energy meter or ammeter.** A display that shows one value only is not an energy meter.
- **Motor plate or machine plate.** The plate on the motor is not the duty of the pump, fan or compressor.
- **One panel, several meters.** Give each meter its own row.
- **A row of equal machines.** One row for each machine. Count only what is visible, and write the count of signs apart.
- **A sign above a machine.** It gives the tag if it clearly belongs to that machine. Between two machines it is `tag=low`.
- **Pipe colour.** Colour codes differ between sites. Use the sign or the label, not the colour alone.
- **Black display on a photo.** LED digits flicker, so a photo may show part of them. Take a second photo before you write `dead`.

## Ports and outputs

Write what is visible in `output`, such as "RS485 terminals, no cable" or "pulse output wired to unknown". Do not name a protocol unless the label says it: RS485 terminals do not prove Modbus. If the terminals are hidden, leave `output` empty and ask for a photo of the back.
