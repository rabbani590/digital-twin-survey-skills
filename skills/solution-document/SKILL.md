---
name: solution-document
description: Write a client-ready solution document or proposal with an ROI story (cost, savings, payback, low, base and high case) from a site survey for a digital twin, BMS or energy, water, HVAC and air quality monitoring project. Use whenever someone asks for a solution document, technical proposal, business case, ROI, payback or savings story after a survey of any factory, plant or building, even if they have no cost figures yet.
---

# Solution document with ROI

Turns a survey into a Word document that a client can approve: the need, the solution with a diagram, the return with charts, the plan and the open items. A client may spend money on this, so every ROI figure shows where it came from.

## Steps

1. **Get `survey.json`.** Use the existing file, or convert notes and photos with [references/survey-format.md](references/survey-format.md). If the IO summary skill wrote a file with suggested points, use that one. Set `project.site_type`, and `project.site_subtype` for the exact type, such as "Dairy" or "Hotel". The wording follows it, using [references/site-profiles.json](references/site-profiles.json). Unknown types get general wording.
2. **Start the ROI inputs.** This writes a file with sourced saving rates for the site type and empty costs:

   ```bash
   python3 <skill folder>/scripts/start_roi.py survey.json roi-inputs.json --currency INR
   ```

   Then ask once, in one short list, for:
   - yearly energy, water and maintenance cost, ideally from 12 months of bills
   - the project cost or quotation, and the yearly running cost
   - the currency
3. **Fill the file** using [references/roi-method.md](references/roi-method.md). Leave an unknown amount as `null`. Use `assumed` only for a figure the user agreed to use as an assumption.
4. **Build the document.**

   ```bash
   python3 <skill folder>/scripts/solution_document.py survey.json solution.docx --roi roi-inputs.json
   ```

   Leave out `--roi` when there are no figures at all. If the bills and running cost are known but the project cost is not, keep it: the document then shows the highest project cost the savings can repay. Add `--bom bom.xlsx` to take equipment and services cost from a fully priced BOM workbook. In that case keep only costs that are not in the BOM under `capital`, or they are counted twice.
   Add `--pdf` to save a PDF beside it. This needs LibreOffice.
   The script also writes `<output>-internal.md` with open points for your own team. Never send that file to the client. A `company-profile.json` beside the survey adds the company name, logo, document number and colour.
5. **Read the result as the client would.** Check that the site type wording fits, the story matches the findings, and the savings are believable for this site. Edit the Word file for tone, but change figures only in the inputs and build again.
6. **Report** the base case, the low case, the figure that changes the return most and every assumed figure. If the project does not pay back, say so plainly and suggest a smaller first phase.

What makes the document stronger, all in `survey.json`: two to four `project.objectives`, the `control_scope`, `design.control_rules` when the system may control equipment (what it does, how it decides, who can override it, and what happens when the link fails). Write only what the client said; the rest becomes a decision for the client. Fire, smoke, lift and medical gas equipment is monitored only, `project.exclusions`, options marked `"scope": "optional"`, and `project.savings_method` when no return can be shown yet.

## Rules

- Never invent a cost, bill or saving. If inputs are missing, the document lists them instead of showing a return. That is a useful result, not a failure.
- Published saving rates are a starting point, and some site types have none. Say so when the rate is marked `assumed`. Prefer the client's own evidence.
- High priority findings go in "Act now, with or without this project" and never in the ROI story. A gas smell or a failed room pressure is not a sales argument. If a high priority finding only holds up the design, such as an unclear panel rating, add `"urgent": false` to it.
- Nothing is proposed for an asset with `monitor: false`. The script also lists equipment that has no decision yet: ask about it before the client sees the document.
- The yearly costs must cover the same area as the survey. Do not use the bill for a whole campus when one block was surveyed. If the script warns about coverage, settle it or lower the saving percent.
- Do not present savings as guaranteed.
- Never say that the design or site complies with a law or standard. For a site in India, name only what is "to be checked against", from [references/indian-standards.json](references/indian-standards.json) (`documents` has `solution`), and follow its `wording`.
- Leave patient details, staff names, passwords and network addresses out of the document.

Needs Python 3.9 or later and `python-docx`. `--bom` also needs `openpyxl`.
