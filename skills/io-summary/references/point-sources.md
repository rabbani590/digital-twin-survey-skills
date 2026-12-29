# Where the standard points come from

The points in `point-templates.json` were compared with the published sources below on 29 December 2026. Matching a point to a source was a judgement made while reading, not a certification. A source shows that a point is commonly specified or available for that equipment. It does not make the point mandatory for a given site, and local codes come first.

- 47 of 96 equipment types: a source was found for every monitoring point.
- 26 types: a source was found for some points. The rest follow common practice.
- 23 types: no source was read. All points follow common practice.

Measuring ranges, assumed protocols and command points (DO, AO) were not checked against sources. Confirm them from the nameplate, manual or project specification. NFPA 20 and NFPA 110 were read through the summaries linked here, not in the original standards.

| Equipment type | Sources | Points from common practice only |
|---|---|---|
| energy meter | DBO, FEMP | - |
| main lt panel | DBO, FEMP | - |
| distribution board | DBO | - |
| transformer | UW | Over-temperature trip |
| diesel generator | NFPA110, DBO | - |
| ats | DBO, UCAL | Fault status |
| ups | RFC1628 | - |
| solar inverter | SUNSPEC | - |
| capacitor bank | DBO | Steps in service, Common alarm |
| water tank | SEA | Low level switch |
| water pump | SEA, ALB, DBO | - |
| water meter | DBO, FEMP | - |
| water treatment | EPAWQ, DBO | Plant run status, Plant common alarm, Outlet flow |
| hot water system | DBO | - |
| fire pump | NFPA20 | Fault status, Auto mode status, Header pressure |
| steam boiler | DBO, UCAL | Fuel flow |
| chiller | ALB, DBO | - |
| chilled water pump | ALB, DBO | - |
| cooling tower | ALB, DBO | Basin level |
| ahu | ALB, DBO | - |
| fcu | DBO | - |
| vrf outdoor | none | Run status, Common alarm, Outdoor temperature, Compressor load |
| split ac | ALB | - |
| exhaust fan | ALB, DBO | - |
| vfd | ACHR, UBC | - |
| btu meter | DBO | - |
| air compressor | DBO, DOECA | - |
| iaq sensor | DBO | - |
| temp humidity sensor | DBO | - |
| co sensor | CEC | High CO alarm |
| co2 sensor | DBO | - |
| room pressure monitor | CURRY | Pressure alarm |
| stack monitor | EPAFF | SO2, NOx, CO |
| outdoor air station | DBO | - |
| medical gas system | HCAI | - |
| air dryer | DBO, DOECA | - |
| vacuum pump | UCAL | Common alarm, Vacuum pressure, Run hours |
| medical vacuum plant | HCAI, UCAL | Common alarm |
| dust collector | EPAFF, DBO | - |
| process machine | PACKML | - |
| motor | SEA, DBO | - |
| furnace oven | DOEPH | Run status, Common alarm, Temperature setpoint |
| refrigeration rack | HUSS, DBO | - |
| cold room | WHO, DBO | - |
| silo | DBO | Low level switch, High level switch |
| fuel tank | EPAATG | - |
| gas flow meter | DBO, FEMP | - |
| medical gas flow meter | - | Totalised gas volume; Gas flow rate; Totalised gas volume pulse |
| steam flow meter | DBO, FEMP | - |
| compressed air flow meter | DBO, DOECA | - |
| effluent quality | EPAWQ | - |
| gas leak detector | DBO | - |
| crac unit | NVCRAC | Temperature setpoint |
| battery bank | DBO | - |
| rack pdu | none | Active power, Active energy, Current, Rack inlet temperature |
| lift | LIFT | - |
| lighting control panel | DBO | Common alarm, Auto/manual selector status |
| ev charger | OCPP | - |
| pool plant | MAHC | Circulation pump run status, Circulation pump trip, Water temperature, Circulation flow |
| water leak detector | DBO | - |
| fume hood | PENN | Fan run status |
| steriliser | CDCST | Cycle running status, Cycle complete status, Fault status |
| particle counter | GMP | Device status, Particle count alarm |
| greenhouse climate | NSW | Run status, Common alarm, Soil moisture |
| jockey pump | none | Run status, Fault status, Header pressure |
| hot water boiler | ALB, DBO | - |
| sewage pump | SEA, ALB, DBO | - |
| level sensor | SEA, DBO | - |
| temperature sensor | DBO | - |
| pressure sensor | SEA | - |
| run status sensor | UCAL | - |
| refrigerator | WHO, DBO | - |
| boarding bridge | MAA | In service status, Docked at aircraft status, Common alarm |
| preconditioned air unit | MAA | Run status, Common alarm, Discharge air temperature |
| ground power unit | MAA | Run status, Common alarm, Output voltage, Output current |
| baggage system | MAABHS | Active energy |
| airfield lighting regulator | FAAALC | - |
| kitchen exhaust cleaner | none | Run status, Common alarm, Filter differential pressure, Filter dirty switch |
| heat exchanger | none | Primary supply temperature, Primary return temperature, Secondary supply temperature, Secondary return temperature, Primary differential pressure |

## Sources

| Id | Source |
|---|---|
| MAA | [Maryland Aviation Administration design standards, 15.5 Pre-Conditioned Air and 400 Hertz Systems](https://public.airportal.maa.maryland.gov/PEGS/Volume_2_-_Architectural_and_Engineering/Chapter_15_Passenger_Boarding_Bridges/15_5_Pre-Conditioned_Air_and_400_Hertz_Systems.htm) |
| MAABHS | [Maryland Aviation Administration design standards, 16.4 Electrical Controls for baggage systems](https://public.airportal.maa.maryland.gov/pegs/Volume_2_-_Architectural_and_Engineering/Chapter_16_Baggage_Handling_Systems/16_4_Electrical_Controls.htm) |
| FAAALC | [FAA AC 150/5345-56B, Airfield Lighting Control and Monitoring Systems](https://www.faa.gov/documentLibrary/media/Advisory_Circular/150_5345_56b.pdf) |
| DBO | [Google Digital Buildings Ontology, typical fields of real building equipment (Apache 2.0, version of 2026-12-17)](https://github.com/google/digitalbuildings) |
| ALB | [Government of Alberta, Guideline Specification for Energy Management Control Systems (2002), point schedules in section 15941](https://www.alberta.ca/system/files/custom_downloaded_images/tr-emcsguideline-2002.pdf) |
| SEA | [Seattle Public Utilities, Design Standards appendix 10F, Typical SCADA signals by facility type](https://seattle.gov/documents/Departments/SPU/construction-resources/standards-guidelines/DSG/2024/10FTypicalSCADAsignalsbyfacilitytype.pdf) |
| NFPA20 | [NFPA 20 section 10.4.7 (2013), as described by J.F. Ahern Co.](https://www.jfahern.com/blog/2018/02/05/electric-fire-pump-assemblies-controllers-alarms-and-signals-remote-controller) |
| NFPA110 | [NFPA 110 safety indications, as listed by Winco](https://www.wincogen.com/wp-content/uploads/PD/Spec_Sheets/Accessories/SP-251_NFPA-110.pdf) |
| HCAI | [California HCAI, Medical gas storage, piping, alarms and systems (2025)](https://hcai.ca.gov/document/2025-medical-gas-storage-piping-alarms-systems/) |
| RFC1628 | [IETF RFC 1628, UPS Management Information Base](https://datatracker.ietf.org/doc/html/rfc1628) |
| SUNSPEC | [SunSpec Modbus inverter model 101](https://docs.rs/crate/sunspec/0.8.0/source/models/json/model_101.json) |
| FEMP | [US DOE FEMP, Metering Best Practices, release 3.0 (2015)](https://www.wbdg.org/FFC/DOE/NLCRIT/mbpg_2015.pdf) |
| UW | [University of Washington, dry-type medium voltage transformer specification, section 2.03](https://facilities.uw.edu/files/media/uwf-ds-electrical-standard-specs-dry-type-medium-voltage-transformers.pdf) |
| UCAL | [University of Calgary, Building Automation System design standard 5.23 (2025)](https://www.ucalgary.ca/live-uc-ucalgary-site/sites/default/files/teams/223/Design%20Standards/5.23%20Building%20Automation%20System%20Version%201.0%20December%202025.pdf) |
| UBC | [University of British Columbia, BMS technical guideline 25 05 00 (2025)](https://technicalguidelines.ubc.ca/guidelines/250500-2025_BMS_UBCV.pdf) |
| ACHR | [ACHR News, VFD serial communications: which points should I use and why](https://www.achrnews.com/articles/157683-vfd-serial-communications-which-points-should-i-use-and-why) |
| EPAWQ | [US EPA, Online water quality monitoring in distribution systems (2018)](https://19january2021snapshot.epa.gov/sites/static/files/2018-05/documents/owqm-ds_guidance_042018.pdf) |
| EPAFF | [US EPA, Monitoring by control technique: fabric filters](https://epa.gov/air-emissions-monitoring-knowledge-base/monitoring-control-technique-fabric-filters) |
| EPAATG | [US EPA, Automatic tank gauging systems for release detection (2000)](https://www.mdeq.ms.gov/wp-content/uploads/2017/06/EPAatg.pdf) |
| DOECA | [US DOE, Improving Compressed Air System Performance sourcebook](https://www.energy.gov/sites/default/files/2014/05/f16/compressed_air_sourcebook.pdf) |
| DOEPH | [US DOE, Improving Process Heating System Performance sourcebook, third edition](https://www.energy.gov/sites/prod/files/2016/04/f30/Improving%20Process%20Heating%20System%20Performance%20A%20Sourcebook%20for%20Industry%20Third%20Edition_0.pdf) |
| CEC | [California Energy Code, enclosed parking garages, section 10.2](https://energycodeace.com/content/102-enclosed-parking-garages) |
| CURRY | [Curry International Tuberculosis Center, airborne infection isolation rooms (2023)](https://www.currytbcenter.ucsf.edu/sites/default/files/2023-12/IC_2023_AIIR_December_2023.pdf) |
| PACKML | [OPC 30050, PackML status and admin objects, section 6.3](https://reference.opcfoundation.org/specs/OPC-30050/6.3) |
| HUSS | [Hussmann, D Rack installation and operation manual](https://www.hussmann.com/ns/Technical-Documents/0427598_D_Rack_IO_EN.pdf) |
| WHO | [WHO, Temperature and humidity monitoring systems for fixed storage areas, supplement 6 (2015)](https://log.logcluster.org/sites/default/files/2024-08/WHO%20-%20Supplement%2006%20-%20Temperature%20and%20Humidity%20Monitoring%20Systems%20for%20Fixed%20Storage%20Areas%20-%20May%202015.pdf) |
| NVCRAC | [NVIDIA DSX Exchange, CRAC points in the BMS event schema](https://docs.nvidia.com/dsx-exchange/schema/bms-event-bus/operations/crac/crac-metadata) |
| LIFT | [Chipkin, BACnet Lift object reference](https://docs.chipkin.com/protocols/bacnet/objects/lift/) |
| OCPP | [Bender, OCPP 1.6 implementation details for charge controllers](https://www.bender.de/docs/charge-controller/OCPP/ocpp-implementation-details/) |
| MAHC | [US CDC, Model Aquatic Health Code extract on preventing pool chemical injuries](https://cdc.gov/model-aquatic-health-code/media/pdfs/Mini-MAHC-CODE-Preventing-Pool-Chemical-Injuries-508.pdf) |
| PENN | [University of Pennsylvania EHRS, fume hood and laboratory exhaust specifications](https://ehrs.upenn.edu/health-safety/lab-safety/lab-design-equipment/fume-hood-and-laboratory-exhaust-specifications) |
| CDCST | [US CDC, Steam sterilization guideline](https://cdc.gov/infection-control/hcp/disinfection-sterilization/steam-sterilization.html) |
| GMP | [ECA Academy, EU GMP Annex 1 (2022) and the 5 µm particles](https://gmp-compliance.org/gmp-news/the-eu-gmp-annex-1-2022-and-the-5-um-particles-in-grade-a-b) |
| NSW | [NSW Department of Primary Industries, computer control and sensors in greenhouses](https://www.dpi.nsw.gov.au/agriculture/horticulture/greenhouse/structures-and-technology/computer-control) |
| mass flow meter | none | Mass flow rate, Totalised mass, Density, Medium temperature, Meter fault, Mass flow rate, Totalised mass pulse |
| vibration sensor | none | Vibration velocity RMS |
| pressure switch | none | Pressure switch state |
| ph sensor | none | pH |
| tds sensor | none | Total dissolved solids |
| conductivity sensor | none | Conductivity |
| evaporative condenser | none | Fan run status, Spray pump run status, Motor trip, Sump level, Sump water temperature |
| refrigerant receiver | none | Liquid level, Vessel pressure, High level alarm |
| oxygen generator | none | Run status, Common alarm, Outlet pressure, Oxygen purity |
| liquid oxygen tank | none | Tank level, Line pressure, Low level alarm |
| gas receiver | none | Vessel pressure |
| pressurisation fan | none | Run status, Trip status, Auto/manual selector status |
| switchgear | none | Breaker ON status, Breaker trip status |
| uv steriliser | none | Run status, Lamp failure alarm |
| uv lamp ahu | none | Run status, Lamp failure alarm |
| pasteuriser | none | Run status, Common alarm, Holding tube outlet temperature, Product flow, Divert valve state, Run status, Common alarm |
| cip plant | none | Run status, Step in progress, Return temperature, Return conductivity, Run status, Common alarm |
