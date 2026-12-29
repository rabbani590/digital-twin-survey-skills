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

## Landlord, tenant and common area extras

- The boundary of each party: which spaces and equipment belong to the landlord, to a tenant, or to both. Central cooling, lifts and lobby lighting usually count as landlord services, and lighting, plug loads and own servers as tenant use [S16]
- Areas to walk: lobbies, corridors, toilets, lift rooms, risers, electrical rooms on each floor, plant rooms, roof, parking, loading dock, waste area, external lighting, management office
- A list of tenants with floor or unit, area, opening hours and lease contact. Mark vacant units
- Every meter with its owner: utility, landlord check meter, tenant meter, common-area meter. Note what each one feeds, and draw the order from main to tenant
- Loads on the wrong side: fan coils, outdoor units or signs of a tenant on a landlord board, or common lighting on a tenant board
- Common-area use: does it have its own meters, or is it the main meter less the tenant meters?
- Which readings are used for billing, the required accuracy, who reads them, and any local approval or sealing rule [S17]
- Cooling for tenants after hours: how it is requested, how hours are recorded, and how it is charged [S17]
- Chilled or condenser water that tenants use for their own units: thermal meters, valves and the limit in the lease
- Water per tenant, common toilets, cooling tower make-up, irrigation, and reused water
- Generator and UPS power given to tenants, and how it is measured
- Who may see tenant readings. Record the rule and the person who approves it, and no tenant's private data
- Permission, notice and escort needed for each tenant space. Do not enter with the landlord's key alone
- Fire systems, smoke control and lifts: status only, agreed with their contractors

## Office tower and business park extras

- Rising mains or busbars, with tap-off boxes and spare space on each floor
- Floor plan of one typical floor, and every floor that differs from it
- Air handling on each floor: hours, set points, fresh air, filter state, and who can change them
- Pressure zones for drinking water, flushing and fire water, with tanks, pumps and pressure reducing valves
- Shared chiller plant or district cooling: which towers it serves, flow and temperature at each tower inlet, and who bills for it
- High-voltage network between towers, transformers, generators, and which tower each one feeds
- Tenants that work day and night, and their server rooms and own cooling
- Links between towers for data: fibre, network rooms, and who approves a new device
- Each tower on its own entry: name, number of floors, elevation and tag prefix

## Mall extras

- Opening hours, cleaning and night stocking hours, and the hours of cinemas, supermarkets and food outlets
- Anchor stores and cinemas with their own supply or cooling
- Food court: exhaust, make-up air, air cleaning units, gas, hot water, grease traps
- Supermarket refrigeration: racks, cabinets, cold rooms, heat rejection, and who owns them
- Atrium and entrances: temperature, air leaks, doors, daylight and lighting control
- Escalators, lifts, signs and shop-front lighting, and whose meter feeds them
- Parking: fans, carbon monoxide sensors, lighting zones, EV chargers
- Pop-up shops and events that use common-area power

## Mixed-use extras

- One list of uses: offices, shops, homes, hotel, parking, with area, owner and operator of each
- Shared plant and what each use takes from it: electricity, chilled water, hot water, drinking water, fire water
- The point where each use begins on every pipe and cable, with or without a meter there
- Homes: only shared services, unless the residents agree
- Different hours, so that night use of one part is not read as waste of another
- Shared parking, landscape, lifts and roads: who pays, and by which rule
- One site origin and one tag rule for all buildings

## Airport access and safety extras

- Operator of every area: airport company, airlines, ground handlers, cargo operators, shops, fuel company, air traffic control, police and customs. Name one approver for each
- Passes for each person and vehicle. In security areas, people without their own access right need an approved escort the whole time [S11]
- Which drawings and details are security sensitive, who may hold them, and whether they may be stored in a cloud service [S11]
- No photos of screening, control rooms, access systems or cameras without written permission
- Near aircraft areas: no loose objects, packaging, cable ends or tools left behind [S12]
- Vehicles, ladders, lifts and antennas near the airfield: route, parking, height and driver training, approved by airport operations [S12]
- Radio equipment: written approval for band, power and place before any wireless survey. Equipment and work can disturb navigation aids [S12]
- Night windows, flight schedule limits, and who can stop the work
- Never touch a boarding bridge, baggage system, fuel system or airfield lighting. Look only, with the operator present

## Airport terminal and gate extras

- Areas to walk: check-in, security, departure and arrival halls, lounges, shops, food outlets, gates, corridors, offices, IT rooms, plant rooms, roof
- Passenger numbers by hour or by flight bank, and opening hours of each area
- Air handling and air quality in halls that fill quickly, and doors that stand open to the kerb or the apron
- Escalators, moving walkways, lifts and people movers: hours, sleep mode, and owner
- Shops, food outlets, lounges and airline offices: meter, owner and charge rule. Food outlets use far more energy per area than shops [S15]
- For each gate: boarding bridge, preconditioned air unit and 400 Hz unit, with rating, supply, meter and port. One airport asks for a separate meter for each [S13]
- Use of gate power and air against the time an aircraft is on the stand
- Security scanners and IT rooms: power and cooling only, no data

## Airport baggage extras

- Lines from check-in to screening, sorting, make-up, transfer and arrival belts, with the operator and the maintenance contractor of each
- Motor control panels: number, rating, meter, drives, and energy-saving stop when no bags come
- The baggage control system: what it can pass on, such as run, start-up, fault and link error, through which gateway, and who approves a read-only link [S18]
- Baggage hall: heat, dust, noise, lighting, ventilation, and exhaust from vehicles
- Emergency stops and screening machines belong to the operator. Record their place only if the operator allows it

## Airport airside and airfield extras

- Apron and stand lighting, ground vehicle chargers, stand power and drainage pumps
- Airfield lighting vault: supply, regulators, generator, transfer switch, UPS, cooling, and leak or smoke alarms
- The lighting control system: what it already monitors, such as regulator state, current and lamp faults [S14]. Readings come only through that system and its owner. It is never controlled from the twin
- Substations and pump rooms near the runway: access times and escort
- Navigation aids, radar and the tower: outside the project, unless their owner asks in writing
- Storm drains, oil separators and any collection of de-icing fluid: levels, pumps and outlets

## Airport cargo extras

- Sheds, offices and cold rooms: operator, hours, meters and lease boundary
- Cold rooms for medicine and food: target temperature, alarm chain, backup power, and proof the operator needs
- Material handling, dock doors, forklift charging and battery rooms
- Customs and bonded areas: who may enter, and no photos of goods or labels
- Aircraft hangars and maintenance shops: compressed air, large doors, heating, fire systems, solvents

## Airport utility and boundary extras

- One map of the supply: high-voltage intake, ring, substations, generators, solar plant, and which operator each feeder serves
- Central cooling and heating plant, tunnels or pipe routes, and the inlet of each terminal
- Water: intake, tanks, fire water, cooling towers, irrigation, aircraft water service, sewage treatment and reuse
- Fuel farm and hydrant system: outside the project except for power and status that the fuel company releases
- Energy boundary for each part: terminal, gates, baggage, airside, cargo, other operators. State what is in the airport's own total and what is resold
- Gate power, preconditioned air, baggage, people movers and outside lighting apart from the building itself, so that the figure per m² can be compared [S15]
- The passenger or cargo figure that will stand beside the energy figure, and who supplies it
