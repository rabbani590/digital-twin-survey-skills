# Digital twin survey skills

Claude skills that turn a building or plant survey into the documents a digital twin project needs. They cover electrical, water, HVAC and air quality systems in factories, hospitals, offices, hotels and other sites.

![3D page built from the example survey](examples/digital-twin-3d.png)

![System architecture drawn from the example survey](examples/system-architecture.png)

## The skills

| Skill | What you get |
|---|---|
| [full-package](skills/full-package) | The survey, design and proposal documents in one request, sorted into a folder for the client and one for your team. Test and handover documents, the protocol test, the security assessment and the hours log are made separately |
| [company-setup](skills/company-setup) | Your logo, document numbers, colour, font, preferred makes and controller sizes, saved once and used by every skill |
| [site-survey-report](skills/site-survey-report) | A printable checklist before the visit for 39 industries and building types, with full question sets for hospitals, hotels, dairies, airports and commercial real estate, a phone form to fill in room by room, a "what did we miss?" list while you are on site, and a Word report with photos, a metering schedule and a flow diagram after it |
| [photo-reader](skills/photo-reader) | An equipment list from your site photos and nameplates, with a confidence level for each value, a check sheet for doubtful ones, and repeated photos pointed out |
| [document-reader](skills/document-reader) | Survey data from PDF, Excel, Word, DXF drawings, scans and handwritten notes, with the source of each value, a check sheet for doubtful ones, and a list of documents that disagree |
| [io-summary](skills/io-summary) | An Excel IO list with totals by panel, spare capacity and module counts, with standard points for 96 equipment types, gateway sizing and a communication map |
| [bom-preparation](skills/bom-preparation) | An Excel bill of materials that shows where each quantity came from, a price request list, a BOQ with separate supply and installation rates, and a copy for the client. It also sizes controllers and 24 V supplies and lists the cables. Options, replaced meters and items on hold are kept apart. Your company's makes, controllers and settings can be saved |
| [digital-twin-3d](skills/digital-twin-3d) | One offline HTML page with a 3D view of rooms, equipment and sensors, for one or several buildings, with status colours and the history of readings loaded from a file. No live data |
| [system-architecture](skills/system-architecture) | Drawings of the system, the network and the field devices, with existing, proposed, optional and unconfirmed items marked |
| [technical-specification](skills/technical-specification) | A Word specification of what each device, controller, network and cable must do, with missing values marked |
| [implementation-plan](skills/implementation-plan) | Tasks, order and responsibilities, with dates and a bar chart once you give the durations |
| [engineering-calculations](skills/engineering-calculations) | An Excel workbook with live formulas for tanks, pipes, pumps, transformer load, power factor, chillers, bills and energy or water balances. A missing input leaves the result open |
| [calculation-check](skills/calculation-check) | A second calculation of the figures in the calculations, IO summary, BOM and ROI by separate code, with every difference listed and a sheet for your engineer to sign |
| [evidence-score](skills/evidence-score) | A score for how well each finding, option and saving is supported, with what would raise it. It scores the proof, not which option is best |
| [engineering-design](skills/engineering-design) | Drafts for your engineer: detailed engineering design (DED), functional design specification (FDS), integration specification with a mapping sheet for each protocol, a risk, gap and traceability register, and a comparison of options |
| [testing-handover](skills/testing-handover) | Installation schedule with sensor layouts, FAT and SAT procedures and one Excel test record. From the filled record: commissioning report, as-built documents, handover report and O&M manual |
| [protocol-test](skills/protocol-test) | A test kit for your laptop that reads the listed meters and controllers on site, never writes to them, and compares them with the point map |
| [ot-security](skills/ot-security) | Questions for site IT about the control network, and a Word report of weaknesses, actions and open points. No scan |
| [solution-document](skills/solution-document) | A Word proposal for the client with an ROI story: cost, savings and payback in a low, base and high case |
| [engineering-hours](skills/engineering-hours) | An Excel log of planned and recorded hours for each document and task, a timesheet import, and a report on plan against actual, rework, waiting and hours per signal or device. Time saved is shown only against hours that you recorded before. It does not track people |
| [revision-update](skills/revision-update) | All documents made again after a change, with a list of what changed from one revision to the next |
| [final-check](skills/final-check) | A list of what to fix before sending: numbers that differ between files, wrong names, error cells, hidden sheets, leftover text |

The survey skills read the same `survey.json`, so the outputs agree with each other. You don't need to write that file: give Claude your notes, photos or spreadsheets and it creates the file. The format is described in [shared/survey-format.md](shared/survey-format.md).

## Install

One install gives you all the skills.

**Claude apps (web, desktop and phone)**

1. Download [digital-twin-survey-skills.zip](https://github.com/rabbani590/digital-twin-survey-skills/raw/main/install/digital-twin-survey-skills.zip). Don't unzip it.
2. Turn on code execution and file creation under Settings > Capabilities. On Team and Enterprise plans, an owner sets this for the organization.
3. Open Plugins in the sidebar, choose Add, then Upload plugin, and pick the file.

The menus can change, so see [Claude's help page](https://support.claude.com/en/articles/12512180-use-skills-in-claude) if they look different. For a new version, download the file again and replace the old plugin.

**Claude Code**

```bash
claude plugin marketplace add rabbani590/digital-twin-survey-skills
claude plugin install digital-twin-survey-skills@rabbani590-survey-skills
```

**Only some of the skills**

Copy the folders you want from `skills` to `~/.claude/skills/`, or to `.claude/skills/` in one project. Each one works alone, with three exceptions: `full-package` runs the others, `revision-update` uses `full-package`, and `technical-specification` needs a BOM from `bom-preparation`. Install the Python packages with `pip install -r requirements.txt`.

The scripts need Python 3.9 or later. `requirements.txt` holds the packages for Excel, Word, photos, PDF and DXF files. A few uses need one more package:

| For | Install |
|---|---|
| iPhone photos in HEIC format | `pillow-heif` |
| Pictures of DXF drawings | `matplotlib` |
| Protocol test on a serial bus (RS-485) | `pyserial` |
| Protocol test with OPC UA | `asyncua` |

LibreOffice is needed for PDF copies and for old `.doc` and `.xls` files. It also lets file previews show the results of Excel formulas. `pdftotext` is used to check PDF files.

## Use

You don't need special commands. Ask in your own words and attach what you have: notes, photos, drawings, PDF or Excel files. Claude picks the skill from words like these:

| Skill | Words that call it |
|---|---|
| Full package | full package, all documents, everything from this survey |
| Company setup | company details, logo, document numbers, preferred makes |
| Site survey report | site survey, survey checklist, phone form, what did we miss, survey report |
| Photo reader | read these photos, nameplate, equipment list from photos |
| Document reader | read this PDF, drawing, scan or handwritten notes |
| IO summary | IO summary, IO list, IO count, point list, BMS points, controller sizing |
| BOM preparation | BOM, BOQ, material list, parts list, what to buy |
| 3D page | 3D digital twin page, 3D view, 3D site model |
| System architecture | system architecture, network diagram, communication drawing |
| Technical specification | technical specification, requirements for suppliers |
| Implementation plan | implementation plan, project schedule, tasks and responsibilities |
| Engineering calculations | tank size, pump power, pipe velocity, power factor, water or energy balance |
| Calculation check | verify the calculations, double-check the quantities, are these numbers right |
| Evidence score | how sure are we, what backs this recommendation, which recommendations are weak |
| Engineering design | DED, FDS, integration specification, point mapping, risk register, gap analysis, compare options |
| Testing and handover | FAT, SAT, commissioning, sensor layout, installation schedule, punch list, O&M manual, as-built, handover |
| Protocol test | test Modbus or BACnet communication, check the registers, why does this meter show a wrong value |
| Security of the control network | OT or BMS cybersecurity assessment, network separation, remote access, questions for site IT |
| Solution document | solution document, proposal, business case, ROI, payback, savings |
| Engineering hours | hours spent, planned against actual hours, timesheet, rework hours, productivity, time saved |
| Revision update | new revision, update every document, what changed |
| Final check | check before sending, do these documents agree, ready to send |

If Claude doesn't use a skill, name it: "Use the io-summary skill." In Claude Code you can also type `/` and the skill's name, and pick it from the list.

### Best order

Say "do the full package" to get everything at once. To go step by step, work in one chat, in this order. Each step uses the survey data from the steps before it.

1. Survey checklist, before the visit
2. Survey report, after the visit
3. IO summary
4. BOM
5. 3D page
6. System architecture drawings
7. Technical specification and implementation plan
8. Engineering design drafts, for your engineer
9. Solution document with ROI
10. Installation schedule and tests, then the reports from the filled test record

You can also start at any step. If there is no survey file yet, Claude makes one from your notes.

### Company setup, once

- "Set up our company details: here is our logo, our colour is dark green and our documents are confidential."
- "Number our documents like ABC-{project}-{type}-{revision}."
- "Save our preferred makes, 25% spare and our controller sizes for all jobs."
- "Show me a sample page with our settings."

### Before the visit

- "Give me a site survey checklist for a dairy plant. We want to monitor energy and water."
- "Make a checklist for a hospital: electrical, water, HVAC, air quality and medical gas."
- "I am visiting a hotel tomorrow. What should I look at and photograph?"
- "Prepare one checklist for a campus with offices, a restaurant and a parking structure."
- "Give me a checklist for an airport: terminal, gates, baggage, cargo and airfield lighting vault."
- "We survey a commercial tower with 20 tenants. What do we need for tenant and common-area metering?"
- "Make one checklist for a mall with offices above it and shared cooling."
- "Which site types do you have a checklist for?"

### While you are still on site

- "Here are my notes so far. What did we miss before we leave?"
- "Which photos and sizes do we still need, room by room?"
- "Give me a walk list for the second visit."

### Phone form

- "Make a survey form for my phone for a hotel."
- "Here is the file from the phone form. Make the survey report from it."
- "Three of us filled in the form at the same site. Put the files together."

The form works without a signal and keeps the survey on the phone until you save and send the file. On an iPhone it needs a web address, because an HTML file may only open as a preview. This repository has a blank form in [docs](docs), which GitHub Pages can publish. Try it once before the visit.

### Photos and nameplates

- "Read these nameplate photos and make an equipment list in Excel."
- "Here is a folder of site photos. Add what you see to the survey."
- "Which of these photos are too blurred to read, so we can take them again?"
- "Which meters in these photos have a dead display?"
- "Which values are you not sure about? Make a sheet for my engineer to check."
- "Are any of these photos the same machine?"

### Drawings, PDFs and handwritten notes

- "Read this PDF and the Excel list, and add what they say to the survey."
- "Read my handwritten notes. Show me each value that you are not sure about."
- "Take the rooms and tagged symbols from this DXF drawing."
- "Do these documents disagree anywhere?"
- "Where did this value come from?"

### Survey report

- "Here are my survey notes and photos. Write the site survey report."
- "Turn this Excel equipment list into a survey report for a textile factory."
- "Write the report from this PDF, and list everything that is still missing."
- "Check this survey for contradictions, wrong totals and meters counted twice."
- "Add a metering schedule with the purpose and priority of each meter."
- "Show the water flow from the source to each area."
- "This site has three buildings and a chiller plant. Give each plant its own chapter."

### IO summary

- "Make the IO summary from this survey."
- "Here is the equipment list. Which BMS points do we need?"
- "How many AI, AO, DI and DO does each panel have, and how many modules do we need with 20% spare?"
- "We only want to monitor. Leave out all start, stop and valve commands."
- "Include start and stop commands for the pumps."
- "The client wants pH, TDS and turbidity on the RO water. Add those points."
- "Also give me the IO list as CSV."
- "Is one gateway enough for these meters?"
- "Make the Modbus map with an address for each meter."

### BOM

- "Prepare the BOM from this survey and IO summary."
- "What do we need to buy for this site?"
- "Make a price request list that I can send to suppliers."
- "Here are the supplier prices. Put them in the BOM."
- "Make a copy for the client without prices and makes."
- "Keep the optional air quality sensors apart from the base offer."
- "Which items must we not order yet, and why?"
- "We always use these makes, 25 mm conduit and 100 m cable drums. Save that for the next jobs."
- "Fill in the man-hours with our own hours per meter."
- "Make a BOQ with separate rates for supply and installation."
- "Make the cable schedule and check the 24 V supply of each panel."
- "Suggest models from this list. Name the datasheet for each one."

### 3D page

- "Build the 3D digital twin page for this site."
- "Make a 3D view of the plant room from this floor plan with dimensions."
- "Show the main building and the utility block side by side."
- "Put the readings from this CSV on the 3D page."
- "Show which equipment is existing, new or optional in the 3D view."
- "Colour the 3D page by condition and show the urgent findings."

### System architecture

- "Draw the system architecture for this site."
- "Make a network diagram from the meters to the dashboards."
- "Which parts of the architecture are not confirmed yet?"
- "Give me the drawings as PNG and SVG for a presentation."

### Technical specification and implementation plan

- "Write the technical specification from this survey and BOM."
- "Which values are missing before we can order?"
- "Make the implementation plan. Which durations do you need from us?"
- "Here are the delivery times and working days. Show the schedule with a bar chart."

### Engineering calculations

- "How many hours does the water tank last at today's use?"
- "Check the pump power and the pipe velocity from these figures."
- "How loaded is the transformer, and what does a better power factor need?"
- "Make a water balance from these meter readings and bills."
- "Which figures do you still need for the calculations?"
- "Check the numbers in the IO summary and BOM a second way."
- "How well is each recommendation supported, and what proof is missing?"

### Engineering design

- "Write the detailed engineering design (DED) for this site."
- "Make the functional design specification, with alarms and what happens when a link fails."
- "Make the integration specification with the Modbus and BACnet mapping. Here are the register lists."
- "Make a risk register and a gap analysis of existing against proposed."
- "Compare wired and wireless sensors for this site. These are our criteria and scores."
- "Why is each item in the BOM? Trace it back to the survey finding."

### Installation, testing and handover

- "Make the installation schedule and the sensor layout for each floor."
- "Prepare the FAT and SAT procedures and the test sheets."
- "Here is our filled test record. Make the commissioning report."
- "Which tests failed, and which have no result yet?"
- "Make the as-built documents and the handover report from the test record."
- "Write the O&M manual for this system."
- "The survey changed. Carry the test results over to the new revision."

### Protocol test on site

- "Make a test kit to check that these meters answer and match the point map."
- "Here is the result file from the site. Which registers are wrong?"
- "This meter shows a strange value. Is it the word order or the scale?"

### Security of the control network

- "Make the security questions for site IT."
- "Here are the answers. Write the OT security assessment."
- "Which weaknesses should be settled first, and by whom?"

### Solution document and ROI

- "Write the solution document with ROI. Here are our energy bills and the quotation."
- "Write the proposal without ROI. We don't have the costs yet."
- "What is the payback if the project costs 12 lakh and the energy bill is 60 lakh a year?"
- "We have the bills but no quotation. What is the most this project may cost?"
- "Use the priced BOM as the project cost."
- "Explain how the savings will be measured after installation."
- "The system may start the booster pumps when the tank is below 40%. The shift engineer can override it, and the float switch takes over if the link fails. Add that to the control section."
- "Which assumption changes the ROI most?"

### Engineering hours

- "Make an hours log for this project."
- "Here is our timesheet. How many hours did each document take against the plan?"
- "How much of our time was rework, and why?"
- "Do we need fewer hours per signal than in our earlier jobs? Here are the recorded hours."

### Final check before sending

- "Check these documents before I send them to the client."
- "Do the report, the BOM and the proposal agree with each other?"
- "Make sure no other client's name is in these files."
- "Is this package ready to send?"

### Changes and revisions

- "The riser meters are DN80, not DN50. Make revision R02."
- "The client removed the air quality sensors. Update every document and list the changes."
- "What is different between R01 and R02, and which quantities changed?"

### Everything together

- "Do the full package for this site."
- "Do the full package and give me PDF copies too."
- "Here are my notes and photos from an office tower. Make the survey report, IO summary, BOM, 3D page, architecture drawings and solution document."

### Sites

The checklists cover these types. Other sites get general questions.

- **Industry:** food and beverage, dairy and cold storage, pharmaceutical, textile, paper and printing, steel and foundry, cement, chemical and paint, oil and gas storage, mining, automotive and machine shop, electronics, plastics, power plant or substation, water or wastewater plant, warehouse, farm and greenhouse
- **Airports:** terminal and gates, baggage, airside and airfield lighting, cargo, utilities, and the operators that share one site
- **Commercial real estate:** office towers, IT and business parks, malls and stores, mixed-use campuses, with landlord, tenant and common-area metering
- **Other buildings:** hospital, clinic, laboratory, care home, office, data centre, school or university, government building, museum or library, apartments, hotel, restaurant, sports centre or pool, theatre or place of worship, rail or metro station, parking

### Tips for better results

- Name the site type, the systems, and what the client wants to find out.
- Say whether the system may only read, or may also control equipment.
- Give pipe sizes, breaker ratings, cable lengths and floor heights when you have them. What is missing is listed as a gap.
- Photograph nameplates and existing meters up close, from the outside only. Never open a live panel for a photo.
- For ROI, give 12 months of energy and water bills, the maintenance cost and the quotation.
- Correct mistakes in the chat, not in the Excel file, so that every document changes with it.

### Sample files

Everything in [examples](examples) comes from one made-up clinic. The survey report, IO summary, BOM, 3D page and proposal are in the main folder. The engineering samples are in [examples/engineering](examples/engineering), made from [its own copy of the survey](examples/engineering/survey.json) with invented measurements, bills and answers:

| Skill | Sample |
|---|---|
| Document reader | [Two documents that disagree](examples/engineering/document-reader/source), the [register of values](examples/engineering/document-reader/register.xlsx) and the [survey made from them](examples/engineering/document-reader/survey.json) |
| Engineering calculations | [Workbook](examples/engineering/calculations.xlsx) |
| Calculation check | [Second calculation](examples/engineering/calculation-check.xlsx) |
| Evidence score | [Scores](examples/engineering/evidence-scores.xlsx) |
| Engineering design | [Five drafts](examples/engineering/engineering-design) |
| Testing and handover | [Schedule, procedures, a partly filled test record and its report](examples/engineering/testing-handover) |
| Protocol test | [Connection list](examples/engineering/protocol-test-connection-list.xlsx), with nothing filled in and no device read |
| Security of the control network | [Answers](examples/engineering/security-answers.xlsx) and [report](examples/engineering/security-assessment.docx) |
| Engineering hours | [Log](examples/engineering/hours-log.xlsx) and [report](examples/engineering/hours-report.xlsx) |

The test results, hours and answers are invented to show the layout. Don't use them as typical values.

### Run the scripts yourself

These commands use the made-up clinic in [examples](examples):

```bash
python3 skills/site-survey-report/scripts/survey_report.py examples/survey.json report.docx
python3 skills/io-summary/scripts/io_summary.py examples/survey.json io-summary.xlsx
python3 skills/bom-preparation/scripts/bom.py examples/survey.json bom.xlsx --rfq rfq.xlsx --boq boq.xlsx
python3 skills/digital-twin-3d/scripts/build_3d_page.py examples/survey.json -o twin.html
python3 skills/system-architecture/scripts/draw_architecture.py examples/survey.json architecture.html
python3 skills/technical-specification/scripts/specification.py examples/survey.json specification.docx --bom bom.xlsx
python3 skills/implementation-plan/scripts/implementation_plan.py examples/survey.json plan.docx
python3 skills/engineering-design/scripts/design_documents.py examples/survey.json design
python3 skills/testing-handover/scripts/test_record.py examples/survey.json test-record.xlsx
python3 skills/testing-handover/scripts/site_documents.py examples/survey.json site-documents
python3 skills/solution-document/scripts/solution_document.py examples/survey.json solution.docx --roi examples/roi-inputs.json
```

## Limits

- The results are for the survey stage. A qualified engineer should check them before anyone orders, wires or switches anything.
- Many checklist items, standard points and accessory rules cite a public source, listed in each skill's `references` folder. The rest are general practice and are not cited. Most sources are from the United States. For India there is a separate [list of standards](shared/indian-standards.json) to check against. It was made from official pages on 29 December 2026, without reading the standards themselves. Local rules come first.
- All examples and tests here use made-up surveys, including five written as rough notes in [tests/trials](tests/trials). The skills were also improved after a private check against real survey reports, which are not in this repository. No engineer has reviewed the results yet.
- Missing data is listed as a gap. Prices stay blank until you supply them, and no ROI is shown without real cost figures.
- The design documents are drafts until a qualified engineer signs them. Registers, limits and loads that nobody gave stay open.
- Test reports and as-built documents show only what people recorded on site. An empty test never counts as passed. No engineer has reviewed the test methods or the maintenance intervals yet.
- A DWG drawing must be exported as DXF first. How well handwriting is read has not been measured, so check those values.
- No engineer has reviewed the calculations. The calculation check is a second calculation by software. It can't find a wrong reading, and it does not cover accessory allowances, man-hours or the BOQ.
- PDF files are made with LibreOffice and compared with the Word file. The comparison needs `pdftotext`. Without it you get a warning: compare the two yourself.
- Evidence scores use points and limits that this pack chose, without a published source. A high score means good proof, not a right decision.
- The protocol test was tested against simulators. No real device has been read with it yet. Start with one device that is not critical, and only with the owner's permission.
- The security assessment works from people's answers. Nobody tests the network, no security specialist has reviewed the questions, and it is no proof of compliance.
- Engineering hours come only from what your team records. Without a recorded baseline, no time saved is shown.
- Architecture drawings show how data flows. They are not wiring diagrams. Anything that the survey does not confirm is marked "To confirm".
- Gateway, power supply and cable results depend on datasheet values. Until someone enters them, they stay open.
- A confidence level for a photo is a judgement, not a measured probability.
- ROI results are estimates, not a guarantee. The figures in the example are made up.
- The 3D page shows survey data and readings loaded from a file only. It has no live connection, by any protocol, and is not a CAD or BIM model.
- Remove client and personal details from a survey before you share any output.

Changes in each version are in [CHANGELOG.md](CHANGELOG.md).

## Contributing

Corrections from people who do this work are welcome, above all for the checklists in `skills/site-survey-report/references` and the point templates in `skills/io-summary/references`. Use made-up data in examples.

Files in `shared/` are copied into the skills, and all skills are packed into the install file. `make_samples.py` makes the engineering samples again. After a change, run:

```bash
python3 tests/sync_shared.py
python3 skills/site-survey-report/scripts/make_form.py --web docs
python3 tests/build_plugin.py
python3 tests/make_samples.py
python3 -m unittest discover -s tests
```

Each skill also has its own tests. Run the last command from inside the skill's folder.

## License

[MIT](LICENSE). The 3D page includes [Three.js](https://threejs.org), also under the MIT license. Its notice is in [three-LICENSE.txt](skills/digital-twin-3d/assets/three-LICENSE.txt).
