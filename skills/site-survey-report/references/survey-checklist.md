# Survey checklist

Use the "Every site" part and the systems in scope from this file. Add the questions for the site type from [industries.md](industries.md) or [buildings.md](buildings.md). Marks such as [S1] point to [sources.md](sources.md).

## Before you go

- Written permission for the visit, photos and any restricted areas
- Site contact, escort, induction, protective equipment and permits
- A short meeting with the people who run the plant, to agree which systems matter most [S4]
- The site's IT or controls contact, and their limits on new devices and networks [S3]
- 12 months of electricity, water and fuel bills, with meter numbers, rates and peak demand [S1]
- Floor plans, single-line diagram, plumbing and HVAC drawings, equipment list
- Name of the building management system (BMS) or SCADA, if there is one
- What the client wants the twin to answer, such as energy cost, water loss, comfort or faults

## Safety rules for the visit

- Look at electrical panels from the front, closed. Only a qualified person works on equipment that is not de-energised [S8]
- Do not enter tanks, pits, ducts or other confined spaces. Entry needs the site's authorised people and permit [S9]
- Do not switch, adjust or reset any equipment
- Do not connect to or scan a control network. Ask its owner for the device list [S10]
- Stop and tell the site contact about anything that looks dangerous

## Every site

- Floors, rooms, room use, sizes and ceiling heights [S1]
- Number of people and working hours for each main area [S1]
- For each asset: tag, nameplate photo, make, model, capacity, year installed, location, condition [S1]
- For each asset: running state, local display, spare contacts, communication port and protocol
- For each existing meter: type, location, working or not, what it measures, how its data is read today [S2]
- Before you call a meter "not communicating": make, model, label text, and a photo of the back, connectors and terminals. A round plug, or terminals marked A/B, D+/D- or 4-20 mA, means that its communication must be checked
- Each display: working, dead or showing a fault
- Building management system, if there is one: make, protocol, point list with units, and which equipment it already reads
- Position of each asset and each proposed sensor on the floor plan
- Proposed panel or gateway position, wall space, power supply and network point
- Cable route from each device to the panel, with measured length and obstacles
- Mobile and Wi-Fi signal at the gateway position
- Heat, water, dust and vibration at each sensor position [S3]
- Access limits: working hours, shutdown windows, height work
- A wide photo and a close photo of each asset, with the file name noted. No people, screens, passwords, or device keys on labels
- Sources marked confidential or "do not copy": note the facts you need, and do not reproduce the document

## Electrical

- Incoming supply, transformer, main and sub panels, generator, UPS, solar
- Breaker rating and outgoing feeder names, read from the front of the closed panel
- Existing meters: model, port, CT ratio, displayed readings
- Space for a meter and CTs, and whether fitting them needs a shutdown (confirm with a qualified electrician)

## Water

- Source, tanks, pumps, treatment, hot water, drainage and reuse
- Tank size, level indication and overflow signs
- Pipe outside diameter, material, wall thickness or schedule, lining and flow direction
- Straight pipe at the meter position. A common rule is 10 pipe diameters before and 5 after, but the meter's manual comes first [S6]
- Whether the pipe is always full at that point [S6]
- Isolation valves on both sides of the meter position [S3]
- Meter fitting that the site accepts: clamp-on, insertion or full bore
- Each reuse line: whether it carries treated or drinking water, and any place where the two could connect
- One tank for fire reserve and daily use: how the reserve is protected, and whether a level alarm exists
- Tank lids and the date when the next cleaning is due
- Existing meters: size, pulse or data output, reading
- Water conductivity on RO and other purified water lines. Electromagnetic meters need a minimum conductivity, so compare it with the meter's manual before choosing one
- Leaks, corrosion, noise, and pressure gauge readings

## HVAC

- Chillers, cooling towers, boilers, AHUs, fan coils, exhaust fans, split and VRF units
- Airflow, cooling capacity and motor rating from the nameplate
- Valves, dampers, drives and thermostats: make, signal and current position
- Filters: type, condition, last change date
- Controller make, protocol and free channels

## Air quality

- Rooms in scope, their use and usual occupancy
- What to measure, such as CO2, PM2.5, PM10, TVOC, temperature, humidity or pressure difference
- Sensor height near the breathing zone, about 0.9 to 1.8 m above the floor [S5]
- Sensor away from doors, windows and air ducts, and not behind furniture or in a corner [S5]
- Nearby sources such as kitchens, parking, chemicals and building work, and air cleaners that lower readings [S5]
- Spot readings, with the instrument, time and calibration date

## Other utilities

- Compressed air: percent load and pressure of each compressor, dryer, receiver, signs of leaks, flow meter position [S4]
- Steam and hot water: boiler rating, pressure, fuel, make-up water use, blowdown control, existing meters [S4]
- Refrigeration: suction and head pressure from the gauges, log book, cold rooms, set temperatures, defrost, door condition [S4]
- Fuel and gas: supply point, meter, tank level display, detector panel. Look only, and follow the site's ignition rules.
- Vacuum, process gases and dust extraction: source, display, alarm contacts
- Lifts, fire and life safety systems: note the status outputs only. Any connection needs the responsible contractor and must not affect how the system works.

## Hospital and clinic extras

- Isolation and protective rooms: pressure direction, display and who checks it. CDC guidance uses at least 2.5 Pa positive for protective rooms [S7]
- Ventilation in patient areas must keep running. Plan any work with the hospital's facility team [S7]
- Ask for the hospital's infection control risk assessment before anyone opens a ceiling or drills [S7]
- Position of each proposed sensor agreed with infection control
- Water treatment: raw, reject and product lines of the RO plant, and the dialysis water loop. The dialysis team must approve any work on that loop
- Solar hot water: tank, circulation pump, backup heater and temperatures
- Sewage treatment: inlet, outlet and reuse lines, blowers and pumps, and where the treated water goes
- Imaging: the supply panels and cooling of MRI, CT, X-ray and the cath lab. Stay out of the MRI room and controlled areas unless staff take you in
- Sterile supply department (CSSD): sterilisers, steam or electric supply, water treatment
- UPS: load, runtime, battery age and alarms, and which areas each one feeds
- Fire pump house: pumps, jockey pump, tank level and panel status. Look only
- Meters already fitted on panels, with a photo of each display

## Medical gas extras

Look only. A medical gas specialist does all work on these systems.

- Sources: cylinder manifolds with cylinders per bank, emergency bank, liquid oxygen tank, oxygen generator, medical air compressors, dryers, receivers, vacuum pumps, regulating station
- A grid of each gas against each floor, so that an empty cell is a question and not a silent "none"
- For each cell of the grid: pipe size at the shaft branch, size after any reduction, valve box, straight length and access
- Alarm panels: gases shown, units, contacts or port, lit or dead display, calibration due date. Tell the hospital at once about a dead panel
- Gas rooms: ventilation, oxygen level monitor, oil or grease near oxygen, cylinders beside compressors or vacuum pumps. Record it for the specialist, and do not judge compliance
- Cables, ceilings or stored goods in front of shut-off valves

## Refrigeration and process plant extras

- Each refrigeration plant on its own: compressors, receivers, condensers, suction temperature levels, defrost method, chilled water or glycol, controller make and port
- Refrigeration capacity together with its suction and condensing temperature. Without them the number cannot be compared
- Ammonia: leak detectors, ventilation, emergency stop outside the door, eye wash and shower, doors that open to occupied rooms. Look only from permitted areas
- Efficiency calculation wanted: whether one line carries all the liquid refrigerant, and which pressures, temperatures and power readings exist
- Cold and blast rooms: product, target temperature, door condition, and signal strength with the doors closed
- Temperature, wash-down and hygiene limits for each device, and for its battery
- Steam: boilers, fuel, feed water, condensate return, pressure reducing stations
- Compressed air, cleaning in place, pasteurisers, silos and tanks: number, size and controls
- Water: every source, softener, RO feed, product and reject, effluent, reuse
- Production per day for each product, to work out energy and water per tonne
- Drawings against nameplates: capacity, motors, pumps, pipe sizes and counts, with each difference noted
- Systems seen on site that are not part of the project

## Hotel extras

- Kitchen water, gas and power lines for each wing or outlet
- Hot water: heaters, mixing tank, circulation and temperatures
- Pool: fill line, filters, backwash and heating
- Laundry: water, steam or gas, and power
- RO plant: feed, product and reject lines
- AHUs for guest areas and for function rooms, with their running hours
- Occupied rooms and quiet hours that limit the work
- Trials of other vendors that are already running

## Office extras

- Pipe shafts for each wing and zone, with separate drinking and flushing risers
- Whether toilets are flushed with treated or drinking water
- Cooling tower make-up and blowdown lines
- Water delivered by tanker: where it enters and how it is counted
- Small buildings and yards that are easy to forget: visitor building, security, generator yard, parking
- Tenant meters, and who owns the readings
