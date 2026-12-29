# BOM rules

These are common industry starting points, not a design standard. The project specification, local code and maker's instructions come first.

1. How quantities are counted
2. What each system usually needs
3. Site type checks
4. Extras file
5. Price file

## 1. How quantities are counted

| Item | Rule | Status |
|---|---|---|
| Field devices | Devices with status `new`, grouped by the same description and specification | Survey; Confirm first without a specification, for an inline water meter without a pipe size, or if the IO summary skill suggested the device |
| Panels | One per `new` panel | Confirm first until the panel has a `spec` |
| I/O modules | For each panel and signal: points × (1 + spare), divided by channels per module, rounded up. Default spare is 20% | Survey; Confirm first if the panel is existing or missing, or points are assumed |
| Cable | Sum of measured routes for each cable type, plus wastage (default 10%) | Survey; Confirm first if a run of that type is unmeasured |
| CTs | One per phase for meters described as CT operated | Confirm first, because the ratio needs an electrician |
| Inline water meters | Two isolation valves, one strainer and fittings set | Allowance; Confirm first without a pipe size |
| Terminal blocks | Two per hardwired channel with spare | Allowance |
| Conduit or tray | Sum of the measured routes. This is an upper limit because cables share routes | Confirm first |
| Cable glands | Two per new cable run | Allowance |
| Labels | One per device and panel, two per cable run | Allowance |
| RS-485 resistors | Two per segment, up to 32 devices on a segment | Allowance |
| LoRaWAN gateway, M-Bus converter | One, until coverage or bus load is checked | Confirm first |
| Software, installation, programming | One lot each, sized by points and devices | Software is Confirm first |

Accessories that depend on something nobody has checked, such as the valve an actuator must fit, are also Confirm first.

Points read over a network (`COMM`) use no I/O module. An existing device can still need new cable, so its cable is counted unless marked `existing`.

Spare devices are not added. If the client wants some held in store, commonly 5 to 10% of small sensors, add them with the extras file.

Installation and programming can cost more than the parts. Never leave them out without saying so.

## 2. What each system usually needs

Use these lists to spot missing lines. Add what applies, with a reason.

**Electricity**
- Meter: phases, voltage, accuracy class, CT type, protocol.
- CTs: ratio at or just above the breaker or load rating, class, window size for the cable or busbar. Split core avoids disconnecting cables but still needs safe access.
- Voltage taps with fuses, CT shorting terminals, meter enclosure if the board has no space.
- Shutdown window. Never open a CT secondary circuit under load.

**Water**
- Meter: pipe size (DN), flow range, connection, pulse or bus output, drinking water approval where needed.
- Inline meters need a shutdown, valves and straight pipe. Clamp-on ultrasonic meters avoid cutting but cost more and need a suitable pipe.
- Pressure transmitter: range about 1.5 times working pressure, isolation valve, tapping.
- Level: ultrasonic, radar or hydrostatic to suit the tank, with a mounting bracket.
- Leak detection cable or probes in plant rooms, if in scope.

**HVAC**
- Air side: supply, return and outside temperature, humidity where controlled, filter differential pressure, fan status, duct pressure for variable flow.
- Water side: supply and return temperature with thermowells, flow or energy meter, differential pressure.
- Valve and damper actuators: size, torque or closing force, stroke, signal, spring return where fail-safe action is needed.
- Gateways for chillers, VRF and drives. Check that the maker's interface card is fitted and which protocol it speaks.

**Air quality**
- CO2, PM2.5, temperature and humidity are the usual set. Add VOC, CO or NO2 by use of the space, such as CO in car parks.
- Position at breathing height, away from doors, windows and supply air.
- Sensors drift. Allow for calibration or replacement parts over the contract life.

**Panels and network**
- Controller protocols and point capacity, 24 V DC supply, breaker, surge protection, terminals, enclosure rating.
- Power for bus sensors: a separate pair, a shared power and data cable, or a local supply.
- Network port, address and firewall approval from site IT. Cellular needs a coverage check and a data plan.
- UPS if readings must continue through a power cut.

## 3. Site type checks

- **Hospital:** infection control and dust limits, no shutdown for critical areas, cleanable housings, pressure monitoring for isolation and operating rooms, medical gas only by approved specialists.
- **Factory:** hazardous areas need certified equipment, IP65 or better in wet or dusty areas, vibration, heat, electrical noise near drives, food or drug hygiene rules.
- **Real estate:** tenant sub-metering and billing-grade accuracy, common versus tenant areas, appearance in finished spaces, long vertical cable runs and fire stopping at floors.

## 4. Extras file

A JSON list passed with `--extras`. Required: `category`, `description`, `qty`, `unit`, `basis`. Optional: `spec`, `status` (default Confirm first), `note`, `replaces`.

Use `replaces` with the description of an allowance line to swap it out. With `"qty": 0` the line is only removed. Lines from the survey cannot be replaced here; correct the survey.

```json
[
  {"replaces": "Conduit or cable tray with fixings", "category": "Cable and containment",
   "description": "PVC conduit with fixings", "spec": "25 mm", "qty": 140, "unit": "m",
   "status": "Survey", "basis": "Shared routes measured on drawing E-02"},
  {"replaces": "Current transformer", "qty": 0},
  {"category": "Field devices", "description": "Spare indoor air quality sensor", "qty": 1, "unit": "No.",
   "status": "Allowance", "basis": "Client asked for one in store"}
]
```

Categories: Field devices, Meters and field accessories, Panels and control, I/O modules, Cable and containment, Network, Software, Services.

## 5. Price file

A CSV with the columns `description`, `spec`, `unit_price`. Matching ignores case and extra spaces, but both texts must otherwise be the same as in the BOM. The easiest way is to send `rfq.csv` to the supplier and pass back the filled file. Rows without a price stay blank in the BOM. A price that matches no line is listed in Checks.

Keep one currency in a file. Prices are before tax.
