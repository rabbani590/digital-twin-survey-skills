# Digital twin survey skills

Claude skills that turn a building or plant survey into the documents a digital twin project needs. They cover electrical, water, HVAC and air quality systems in factories, hospitals, offices, hotels and other sites.

![3D page built from the example survey](examples/digital-twin-3d.png)

## The skills

| Skill | What you get |
|---|---|
| [site-survey-report](skills/site-survey-report) | A printable checklist before the visit for 35 industries and building types, and a Word report with photos, a metering schedule and a flow diagram after it |
| [io-summary](skills/io-summary) | An Excel IO list with totals by panel, spare capacity and module counts, with standard points for 89 equipment types |
| [bom-preparation](skills/bom-preparation) | An Excel bill of materials that shows where each quantity came from, a price request list and a copy for the client. Options, replaced meters and items on hold are kept apart. Your company's makes, controllers and settings can be saved |
| [digital-twin-3d](skills/digital-twin-3d) | One offline HTML page with a 3D view of rooms, equipment and sensors, for one or several buildings, with optional readings |
| [solution-document](skills/solution-document) | A Word proposal for the client with an ROI story: cost, savings and payback in a low, base and high case |

All of them read the same `survey.json`, so the outputs agree with each other. You don't need to write that file: give Claude your notes, photos or spreadsheets and it creates the file. The format is described in [shared/survey-format.md](shared/survey-format.md).

## Install

Each skill folder works alone. Copy the ones you want.

For Claude Code:

```bash
git clone https://github.com/rabbani590/digital-twin-survey-skills.git
cd digital-twin-survey-skills
mkdir -p ~/.claude/skills
cp -r skills/* ~/.claude/skills/
pip install -r requirements.txt
```

To use them in one project only, copy them to `.claude/skills/` in that project. In the Claude apps, zip a single skill folder and add it as a custom skill in the settings.

The scripts need Python 3.9 or later. The Excel skills use `openpyxl` and the two Word skills use `python-docx`, with `pillow` for photos. LibreOffice is optional: it lets file previews show the results of Excel formulas.

## Use

Ask in your own words, for example:

- "Give me a survey checklist for a dairy plant. We want to monitor energy and water."
- "Here are my survey notes and photos. Write the site survey report."
- "Make the IO summary and BOM from this survey."
- "Build the 3D page for this site."
- "Write the solution document with ROI. Here are our energy bills and the quotation."

You can also run the scripts yourself on the made-up clinic in [examples](examples):

```bash
python3 skills/site-survey-report/scripts/survey_report.py examples/survey.json report.docx
python3 skills/io-summary/scripts/io_summary.py examples/survey.json io-summary.xlsx
python3 skills/bom-preparation/scripts/bom.py examples/survey.json bom.xlsx --rfq rfq.xlsx
python3 skills/digital-twin-3d/scripts/build_3d_page.py examples/survey.json -o twin.html
python3 skills/solution-document/scripts/solution_document.py examples/survey.json solution.docx --roi examples/roi-inputs.json
```

## Limits

- The results are for the survey stage. A qualified engineer should check them before anyone orders, wires or switches anything.
- Many checklist items, standard points and accessory rules cite a public source, listed in each skill's `references` folder. The rest are general practice and are not cited. Most sources are from the United States. Local rules come first.
- All examples and tests here use made-up surveys, including three written as rough notes in [tests/trials](tests/trials). The skills were also improved after a private check against real survey reports, which are not in this repository. No engineer has reviewed the results yet.
- Missing data is listed as a gap. Prices stay blank until you supply them, and no ROI is shown without real cost figures.
- ROI results are estimates, not a guarantee. The figures in the example are made up.
- The 3D page shows the survey. It has no live data and is not a CAD or BIM model.
- Remove client and personal details from a survey before you share any output.

## Contributing

Corrections from people who do this work are welcome, above all for the checklists in `skills/site-survey-report/references` and the point templates in `skills/io-summary/references`. Use made-up data in examples.

Files in `shared/` are copied into every skill. After you change one, run:

```bash
python3 tests/sync_shared.py
python3 -m unittest discover -s tests
```

Each skill also has its own tests. Run the second command from inside its folder.

## License

[MIT](LICENSE). The 3D page includes [Three.js](https://threejs.org), also under the MIT license. Its notice is in [three-LICENSE.txt](skills/digital-twin-3d/assets/three-LICENSE.txt).
