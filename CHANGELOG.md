# Changelog

## 1.6.1 (2026-12-29)

### Corrected
- **Document numbers:** the security report (SEC) and the connection list of the protocol test (PTC) have their own codes. With company document numbers they had the same number as the risk register and the test record. If you already gave out one of them with a number, that number changes when you make it again.
- **Skill guides:** the commands of eight skills name the skill folder, so that they also work from your own folder. The list of document codes in the company setup is complete.
- **README:** corrected notes on installing single skills, extra packages and tests.

### New
- **Sample files:** `examples/engineering` shows the output of the nine skills added since 1.4.0, for the made-up clinic.

## 1.6.0 (2026-12-29)

### New
- **Protocol test:** a kit for the team's laptop that reads Modbus, BACnet/IP, MQTT and OPC UA devices from a list, and compares registers, data types, word order and scale with the point map. It has no write function, and it contacts nothing without a recorded permission. Tested against simulators, no real device read yet.
- **Evidence score:** shows how well each finding, option and saving is supported by measurements, bills, photos or documents, and what is missing. Without the needed evidence there is no score. It never changes scores given by people. New optional survey field: `evidence_items`. The full package makes it in `internal`.
- **OT security:** questions about the control network, fitted to the survey, and a Word report with weaknesses, priorities, owners and open points. No scan, no score and no compliance claim.

## 1.5.0 (2026-12-29)

### Corrected
- **BOM:** cable, tray, glands and labels are no longer counted for an old meter that a new one replaces. A BOM with replaced meters can come out smaller, so make it again.

### New
- **Calculation check:** works out the figures of the calculations, IO summary, BOM and ROI a second way, in separate code, and lists every difference. The full package runs it and puts the result in `internal`.
- **Engineering hours:** a log of planned and recorded hours for each document, task and project, a timesheet import, and a report with rework, waiting and hours per unit. No default hours, no names of people, and time saved only against a recorded baseline.

## 1.4.0 (2026-12-29)

### Corrected
- **PDF files made with 1.3.0 can lack table rows.** LibreOffice can drop the rest of a long table at a page end. The Word files were complete. Make those PDFs again, or compare them with the Word files. The correction covers the tables of every document. A PDF that lacks 3% or more of the words is refused, and without `pdftotext` a warning says that the text was not compared.

### New
- **Document reader:** reads PDF, Excel, CSV, Word, DXF, scans and handwritten notes. Each value keeps its source. Values that disagree become gaps.
- **Engineering calculations:** tanks, pipes, pumps, transformer load, power factor, chillers, bills and balances, as live formulas with the source of each input.
- **Engineering design:** drafts of the DED, the FDS, an integration specification with a mapping sheet for each protocol, a risk, gap and traceability register, and a comparison of options. Scores and weights come only from people.
- **Testing and handover:** installation schedule with sensor layouts, FAT and SAT procedures, and one Excel test record. The filled record gives the commissioning report, as-built documents, handover report and O&M manual. Empty results stay empty, and a pass needs a name and a date. Life-safety equipment gets no commands.
- **Full package:** puts the design drafts in `internal/design`. It adds the calculations when the survey has figures for them. The files for the client are the same as before.

### Survey format
- New optional fields, among them `engineering`, `value_sources`, `consumption`, `decisions`, `risks`, `leads_to`, `data_type`, `scale` and `byte_order`. Old survey files work as before.

## 1.3.0 (2026-12-29)

### New
- **Technical specification:** what each device, controller, network, supply and cable must do, with quantities read from the BOM. Missing values are marked "To confirm".
- **Implementation plan:** tasks, order and responsibilities from the survey. Durations come only from people. With all durations it shows dates, slack and a bar chart.
- **PDF:** `--pdf` saves the Word documents as PDF. This needs LibreOffice.
- **Indian standards:** a list of 51 standards, codes and rules to check against, each with edition, link and check date. Three are marked not verified. No document claims compliance.
- **Final check:** flags claims of compliance and replaced editions of the listed Indian standards.
- **Full package:** makes the specification and the plan as documents 7 and 8.

### Corrected
- The Point Map of the BOM now finds devices inside ranges such as "AHU-1-SAT to AHU-4-SAT". Before, it could say "device not decided" for some of them.

## 1.2.1 (2026-12-29)

Corrections to the calculations of 1.1.0 and 1.2.0. If you made a BOM or IO summary with one of those versions, make it again.

- **24 V supply:** the watts of a mains device or an electrical meter no longer count, unless its text says 24 V. The supply could come out too large.
- **Controllers:** when the company settings lack a network figure that matters, the controller is marked "Confirm first" and the missing figure is named. A controller with complete figures is chosen first. Meters behind a converter count as one device.
- **RS-485 trunks:** read time and cable length use the fullest trunk.
- **Network equipment:** listed equipment that is neither new nor existing no longer removes the allowance.
- **Models:** a model gives its load only when its pipe size and protocol fit the device. An unclear or misspelt protocol is reported.
- **BOQ:** every empty rate cell is counted. Write 0 where a rate does not apply.
- **Addresses:** the same IP address on two protocols is reported.
- **Files:** a failed calculation leaves the old set of files untouched.

## 1.2.0 (2026-12-29)

### New
- **3D page:** colour the model by project status, condition, findings, monitoring or loaded readings. A slider and charts show the history in a loaded file, and old values are marked as old. There is still no live data.
- **3D page checks:** measured equipment that overlaps or is taller than its floor, and rooms that are too full.
- **Architecture drawings:** the network load of each panel, and the gateways and converters that are still needed.

### Changed results
- Items without a surveyed position stand in other places on the 3D page: cabinets and room sensors at a wall, like equipment in a row. Surveyed positions do not change.
- The BOM no longer adds an M-Bus converter for meters that a listed converter already reads.
- The BOM no longer counts a replaced meter as a reason for a LoRaWAN gateway or an M-Bus converter.

## 1.1.0 (2026-12-29)

### New
- **System architecture:** a new skill that draws the system, the network and the field devices. The solution document and the full package include the drawings.
- **Engineering calculations:** gateway sizing, communication map, controller sizing, 24 V supply and voltage drop, cable schedule, and checks of bus addresses and lengths.
- **BOQ:** separate rates for supply and installation. Optional and conditional items are on their own sheets. The BOM can suggest models from your own list, and each needs a source.
- **Photo reader:** a confidence level for each value, a check sheet for a person, repeated photos, serial numbers and room photos.

### Changed results
- The BOM now counts RS-485 trunks with spare, as the IO summary does. A bus with 26 to 32 devices and 20% spare gets two trunks instead of one.
- The client copy of the BOM also has Technical Data and Cable Schedule sheets.
- The IO summary has three more columns on the Network sheet, after the old ones. Meters behind a converter have their own row.
- The price request has a "Value asked" column before "Offered".
- When two photos of one item show different values with equal confidence, neither is used. Both are listed as a gap.
- The 3D page always says that it is not live, and it blocks network connections. It shows survey data and readings loaded from a file only.
- A boarding bridge is no longer taken for a protocol converter.

### Survey format
All additions are optional, and older survey files still work: `network_nodes`, `connects_to` on panels, `address` and `power_w` on devices, `register` on points, `design.poll_seconds`, `serial` and `photo_values` on assets and devices, and `photos` on zones.

## 1.0.0 (2026-12-29)

First ten skills: full package, company setup, survey report with checklists and phone form, photo reader, IO summary, BOM, 3D page, solution document with ROI, revision update and final check.
