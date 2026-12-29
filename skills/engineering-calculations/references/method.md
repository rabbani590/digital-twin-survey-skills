# Method

| Result | Formula | Source |
|---|---|---|
| Tank volume | inside length x width x water depth, or π/4 x diameter² x depth for an upright round tank | Geometry |
| Usable volume | area x (depth - lowest usable level) - fire reserve | Geometry |
| Storage time | usable volume / daily use x 24 | |
| Night test loss | area x level drop / hours, with all inlets and outlets closed | The same idea as the meter test in [US EPA, WaterSense at Work 2.3](https://www.epa.gov/system/files/documents/2023-05/ws-commercial-watersense-at-work_Section_2.3_Leak_detection.pdf) |
| Water speed | flow / inside area of the pipe | |
| Friction loss | Hazen-Williams: 10.667 x L x Q^1.852 / (C^1.852 x d^4.871), in m and m³/s | [EPANET manual, table 3.1](https://epanet-manual.readthedocs.io/en/latest/3_network_model.html), converted from feet (4.727) |
| Hydraulic power | density x 9.81 x flow in m³/s x head / 1000 | [BEE, assessment of water pumps, 7.4](https://beeindia.gov.in/sites/default/files/4Ch7.pdf) |
| Efficiency from electricity to water | hydraulic power / electrical input | BEE 7.4: pump efficiency times motor efficiency |
| Three-phase power | √3 x line voltage x current x power factor / 1000 | |
| Capacitor power | kW x (tan φ1 - tan φ2) | [BEE, Electrical system, 1.4](https://www.beeindia.gov.in/sites/default/files/3Ch1.pdf) |
| Cooling | density x specific heat x flow in m³/s x temperature difference | [BEE, assessment of HVAC systems, 9.3 to 9.5](https://beeindia.gov.in/sites/default/files/4Ch9.pdf) |
| COP and kW/TR | cooling / input power, and input power / TR, with 1 TR = 3.517 kW | BEE 9.5 |
| Balance | sum of what goes in, less the sum of what goes out, for the same days | |

An empty source means plain arithmetic.

## Assumptions the script may make

They are marked in the workbook and make the result "Uses an assumption".

- The equipment runs 365 days a year, when `operating_days` is not given.
- A tank can be used down to the floor, when `low_level_m` is not given. This makes the usable volume too large.
- A tank without a mention of fire water holds no fire reserve.
- The inside diameter of a pipe equals its nominal size. The real one depends on the standard and the pressure class.

## Typical C for new pipe

From the EPANET manual, table 3.2. Old pipe is lower, sometimes by a lot. The script never chooses one: the user does, and it goes in `roughness_c`.

Plastic or steel 140 to 150, cast iron 130 to 140, concrete 120 to 140, galvanised iron 120, clay 110.

## Limits

- Everything describes the moment of the reading. One reading is not a yearly average.
- Read flow, head and power at the same time, in steady operation. BEE 9.4 asks for three sets at least five minutes apart for a chiller.
- The saving at a lower head assumes the same flow and the same efficiency. A real pump moves on its curve, so ask for the curve before a decision.
- The saving at rated efficiency or COP is an upper limit, because the rating holds at the rated duty only.
- Friction loss is for water in straight pipe. It leaves out fittings, and it is not for air, steam, refrigerant or slurry.
- Not covered: heat load, duct design, steam, compressed air networks, fault level, harmonics, water hammer, fire protection design and structural checks. Say so, and leave them to a specialist.
- The screens for a second look (3 m/s, 10% between two sources, 1.5 times the other bills) are working values without a published source.
