# BOM rules

These are common industry starting points, not a design standard. The project specification, local code and maker's instructions come first.

1. How quantities are counted
2. What each system usually needs
3. Site type checks
4. Extras file
5. Price file
6. Published guidance behind the rules
7. Company settings file

## 1. How quantities are counted

| Item | Rule | Status |
|---|---|---|
| Field devices | Devices with status `new`, grouped by the same description and specification | Survey; Confirm first without a specification, for an inline water meter without a pipe size, or if the IO summary skill suggested the device |
| Panels | One per `new` panel | Confirm first until the panel has a `spec` |
| I/O modules | For each panel and signal: points × (1 + spare), divided by channels per module, rounded up. Default spare is 20%. Checks warns when fewer than two channels of a type stay free | Survey; Confirm first if the panel is existing or missing, or points are assumed |
| Cable | Sum of measured routes for each cable type, plus wastage (default 10%) | Survey; Confirm first if a run of that type is unmeasured |
| Air quality sensors with no pollutant named, also when only temperature or humidity is | Same quantity | Confirm first, until the pollutants are chosen |
| Medical gas meters and sensors | Same quantity | Always Confirm first. An approved medical gas specialist selects and fits them |
| Any device named in a survey gap or finding, by its tag or inside a range such as FM-01 to FM-28, that questions its size, type or rating | Same quantity | Confirm first, with the question in the note |
| Devices on an asset marked `"monitor": false` | Never bought or counted. Listed in Not Counted | None |
| CTs | One per phase for meters described as CT operated | Confirm first, because the ratio needs an electrician |
| Inline water meters | Two isolation valves, one strainer and fittings set. No strainer on sewage, wastewater, reactor, collection tank, reject or drain lines, because it blocks. A full-bore meter type suits these lines | Allowance; Confirm first without a pipe size |
| Terminal blocks | Two per hardwired channel with spare | Allowance |
| Conduit or tray | Sum of the measured routes. This is an upper limit because cables share routes | Confirm first |
| Cable glands | Two per new cable run | Allowance |
| 24 V power cable for bus sensors | The bus route of new air quality and HVAC bus devices, plus 10%, unless the cable type already carries power | Confirm first |
| Fire stopping | One lot when a cable changes floor | Confirm first |
| Panel supply cable, meter enclosure and wiring | One set each | Confirm first |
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
- Double metering: check whether one load would be metered twice, once at the outgoing feeder and once at the panel it supplies. Keep both only if the client wants to see the difference.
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
- **Airport:** badges, escorts and night work in the man-hours. Written approval for every radio device. Boarding bridges, baggage, airfield lighting and fuel are read only, through the operator's interface, so ask who supplies the gateway and its licence. No loose packaging or cable ends near aircraft areas, and housings and fixings that cannot come loose outside. One operator, one price section, when each pays its own part.
- **Commercial real estate:** a tenant meter used for billing may need an approved type, higher accuracy and a seal, so its line waits on Confirm first. Keep landlord, tenant and common-area items in separate groups. A tenant shutdown needs notice. Allow for vacant units, rising mains and one data point on each floor.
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

An `.xlsx` or `.csv` with the columns `description`, `spec`, `unit_price`. Matching ignores case and extra spaces, but both texts must otherwise be the same as in the BOM. The easiest way is to send `rfq.xlsx` to the supplier and pass back the filled file. Notes above the header row are ignored. Rows without a price stay blank in the BOM. A price that matches no line is listed in Checks.

Keep one currency in a file. Prices are before tax.

## 6. Published guidance behind the rules

Checked in December 2026. These sources support the kind of item and, where stated, the quantity. They are examples from particular countries, owners and makers, so the project specification and local code still decide.

| Rule | What the source says | Source |
|---|---|---|
| Spare I/O, 20% default | Two universities ask for at least 10% spare, and at least two spare points of each type. Brown University asks for 25% future capacity. 20% sits between them | [RIT](https://www.rit.edu/facilitiesmanagement/sites/rit.edu.facilitiesmanagement/files/Vendor%20Contractor%20Info/Design%20and%20Construction%20Guidelines/23%2009%2023%20-%20DDC%20Systems%20for%20HVAC%20-%20July%202026.pdf) 3.2 G, [UVM](https://www.uvm.edu/d10-files/documents/2024-10/UVM_Building_Controls_Standards_Ver1_1.pdf) 2.24, [Brown](https://facilities.brown.edu/sites/default/files/standards/23%2009%2000%20-%20Building%20Automation%20Systems%20Design%20%26%20Construction%20Criteria%2011-6-25.pdf) 4.1 |
| Terminals for spare channels too | Provide spare terminal blocks that match the spare controller I/O | RIT 3.1 O |
| One CT per phase | A three-phase meter takes three CTs, one per phase | [Victron VM-3P5A](https://www.victronenergy.com/media/pg/Energy_Meter_VM-3P5A_Manual/en/installation.html) |
| Fused voltage tap | Voltage inputs need a fuse or miniature circuit breaker | [Siemens PAC1600](https://assets.new.siemens.com/siemens/assets/api/uuid:a4a1def3-c56d-42fc-9503-8d2a75ed89b1/PAC-1600-en-ohje.pdf), Victron VM-3P5A |
| CT shorting terminals | A 1 A or 5 A CT secondary must be connected or shorted before the primary is live | [Accuenergy AcuCT 5A](https://www.accuenergy.com/wp-content/uploads/acuct-5a-series-split-core-current-transformer-installation-guide.pdf), Siemens PAC1600 |
| Strainer at a water meter | Fit a strainer on all meters and submeters | [EPA WaterSense at Work](https://19january2017snapshot.epa.gov/www3/watersense/commercial/docs/watersense_at_work/files/assets/basic-html/page41.html) |
| Straight pipe at a water meter | 10 pipe diameters before and 5 after. Makers and meter types differ | [Western Australia guideline](https://www.wa.gov.au/system/files/2022-11/Guidelines-for-water-meter-installation.pdf), [EKM](https://help.ekmmetering.com/support/solutions/articles/6000178772-water-meter-installation-best-pra) |
| Isolation at a meter | Install meters with isolation valves or switches | [FEMP Metering Best Practices](https://www.wbdg.org/FFC/DOE/NLCRIT/mbpg_2015.pdf) 4.4 |
| Valve at a wet pressure sensor | Fit a ball valve in the sensor line so the sensor can be replaced | Brown 6.8 |
| Thermowells | Pipe temperature sensors go in wells | [UCF](https://fp.ucf.edu/wp-content/uploads/resources/Specifications/UCF-BAS-Spec_REV-004-Published.pdf) 230900 |
| Duct pressure kit may be in the box | One maker supplies the bracket, connectors and 2 m of tubing | [Sauter DDL](https://www.sauter-cumulus.de/wp-content/uploads/sites/11/2019/03/PDS_DDL_e.pdf) |
| RS-485 resistors and 32 devices | At most two terminations on a bus. 32 devices are always allowed without a repeater. The document gives a 150 ohm resistor; many makers use 120 ohm | [Modbus over serial line V1.02](https://millenia.cars.aps.anl.gov/software/epics/Modbus_over_serial_line_V1_02.pdf) 3.4 |
| Labels at both cable ends, surge protection | Label each cable at both ends. Controllers need surge protection | UCF 230900 |
| Meter cost beyond the meter | CTs, communications, wire, conduit and power supply add to the meter, and installation can cost more than the meter | FEMP 3.5 |
| Indoor air sensor position | 3 to 6 ft high (about 0.9 to 1.8 m), away from doors, windows, ducts, corners and pollution sources | [EPA](https://19january2025snapshot.epa.gov/air-sensor-toolbox/guide-siting-and-installing-air-sensors), [HSE](https://www.hse.gov.uk/Ventilation/using-co2-monitors.htm) |

**No published source found:** 10% cable wastage, two glands per cable run, conduit equal to the full route length, the 24 V supply sized at load plus 25%, two terminals per channel, one power cable per bus sensor route, and the mounting kits for actuators and level sensors. They are working assumptions. An engineer or installer should set them for each company.

## 7. Company settings file

`company-profile.json` keeps a company's habits so they are set once. Start from `assets/company-profile.example.json` and delete what is not needed; every setting is optional.

| Setting | Effect |
|---|---|
| `company`, `currency` | Shown in the workbook |
| `spare_percent`, `cable_wastage_percent`, `module_channels` | Used when the survey's `design` section leaves them out. A project value wins, and values in an IO summary workbook win over both |
| `controller_frames` | The company's controllers: `name`, channels (`AI`, `AO`, `DI`, `DO`, `universal`) and `expansion` with `max`. Universal channels count as inputs. Add `"universal_outputs": true` only if the maker says they can also be outputs. The BOM then picks one frame per panel instead of separate modules |
| `labels_per_cable` | Default 2, one at each end |
| `labour_norms`, `coordination_percent`, `hours_per_day` | Hours for each device that matches `match`, for the Man-hours sheet. No norms are shipped |
| `document` | Logo, document number, colour, font and footer text for every output |
| `cable_drum_m` | Rounds each cable type up to whole drums or boxes |
| `preferred_makes` | List of `match` (words found in the description or specification) and `make`. The first match is shown as "X or equal", or only "X" with `"or_equal": false` |
| `accessories.skip` | Accessories never listed |
| `accessories.change` | New `description`, `spec`, `note`, `category` or `status` for an accessory, by its standard name |
| `accessories.add_per_device`, `add_per_new_panel` | Extra accessories, in the same form as `assets/allowances.json` |
| `columns` | Order and headings of the BOM sheet. Fields: item, category, description, spec, make, qty, unit, unit_price, amount, status, basis, note, and `blank` for an empty column such as a tax code. Columns that the totals need are added at the end if left out |

The IO summary skill reads the spare and module sizes from the same file, so both workbooks agree. The `document` part gives every output the company's logo, number, colour and font; the `company-setup` skill describes it.

Extras for one project (section 4) are applied after the company settings, so `replaces` uses the changed description.
