---
name: full-package
description: Make the complete set of digital twin site survey documents in one go - survey report, IO summary, BOM and BOQ with supplier price request, 3D page, system architecture drawings, technical specification, implementation plan, engineering design drafts and solution document with ROI, also as PDF - from survey notes, photos, spreadsheets or a survey file. Use when someone asks for the full package, all documents, everything from a survey, or names several of these outputs in one request for a building, hospital, hotel, plant or campus.
---

# Full package

Runs the other survey skills in order, so that all documents come from one survey file and agree with each other. It needs these skills beside it: `site-survey-report`, `io-summary`, `bom-preparation`, `digital-twin-3d`, `system-architecture`, `technical-specification`, `implementation-plan`, `engineering-calculations`, `calculation-check`, `evidence-score`, `engineering-design` and `solution-document`. A missing one is skipped and named.

## Steps

1. **Make `survey.json` first.** Follow the "After the visit" steps in the `site-survey-report` skill, up to a clean `--check`. For PDF, Excel, CAD files, scans and handwritten notes, use the `document-reader` skill. All other documents copy its mistakes, so spend the time here.
2. **Ask once, in one list,** and only for what changes the result:
   - which assets the client wants connected, when that is not clear
   - whether the system may only read, or may also control
   - revision and project number, if the company uses them
   - for the ROI: 12 months of energy and water bills, maintenance cost, quotation and running cost
   - missing sizes and ratings that hold many BOM lines

   Continue without the answers if the user has none. The documents then show the gaps.
3. **Run everything.**

   ```bash
   python3 <skill folder>/scripts/make_all.py survey.json package [--roi roi-inputs.json] [--prices prices.xlsx] [--currency INR] [--plan plan-inputs.json] [--pdf]
   ```

   - Signals from standard practice are added for connected equipment and marked as assumed. `--all-equipment` does this for equipment with no decision too. `--include-control` adds start, stop and valve commands: use it only when the client agreed to control.
   - Without `--roi`, the script writes an empty ROI inputs file into the `internal` folder. Fill it with the user's figures and run again.
   - Without `--plan`, the implementation plan shows the tasks in order and no dates, and an empty `plan-inputs.json` is in the `internal` folder. Fill in durations that people gave, and run again with `--plan`.
   - `--pdf` also saves each Word document as PDF. Without LibreOffice it prints a warning, and the Word files are still made.
   - A `company-profile.json` beside the survey gives every document the company's look.
4. **Read every `CHECK` and `WARNING` line,** correct `survey.json`, and run again. Never correct one document by hand while the others keep the old value.
5. **Open `internal/calculation-check.xlsx`** and find the cause of each figure that differs. It is a second calculation by software, not a check by an engineer.
6. **Run the `final-check` skill** on the `client` folder, with `--client` and `--survey internal/survey-used.json`. Fix each STOP line.
7. **Open the documents** and look at them as the client would.
8. **Hand over** the files and say, in a few lines:
   - the urgent findings
   - what must be settled before ordering
   - what was assumed
   - that only the `client` folder may be sent out

## What it makes

| Folder | Files |
|---|---|
| `client` | Site survey report, IO summary, BOM without prices and makes, 3D page, solution document, system architecture drawings, technical specification, implementation plan |
| `internal` | Full BOM, BOQ with blank rates, supplier price request, open points for your team, ROI inputs, plan inputs, the calculation workbook when the survey has figures for it, a second calculation of the figures in `calculation-check.xlsx`, how well each recommendation is supported in `evidence-scores.xlsx`, the engineering design drafts in `design` (DED, FDS, integration specification, risk and gap register, options), the survey file that was used, and `package.json` with the counts |

The price request goes to suppliers, and the BOQ goes to whoever quotes for supply and installation. Both are in `internal` because rates are not for the client.

The design documents are drafts. After a qualified engineer has reviewed them, the DED, FDS and integration specification can go to the client. The risk register and the options stay with the team.

Test and handover documents are not part of the package, because they belong to the site work. When the user asks for a FAT, SAT, installation schedule, O&M manual or as-built documents, run the `testing-handover` skill with `internal/survey-used.json`. The same goes for `protocol-test` and `ot-security`. A security report never goes into the `client` folder.

## Rules

- The 3D page and IO summary hold survey text. Check them for names and notes that the client should not see.
- An engineer must check the IO summary and BOM before anyone orders.
- If a step fails, fix the cause it names and run the whole package again, so that no old file stays in the set.
