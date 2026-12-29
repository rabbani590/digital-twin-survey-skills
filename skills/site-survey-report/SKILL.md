---
name: site-survey-report
description: Plan a site survey for a digital twin and turn the notes, photos or spreadsheets into a structured survey file and a Word report. Use for surveys of any factory, plant, hospital, office, hotel, mall, data centre or other building that cover electrical, water, HVAC or air quality systems.
---

# Site survey report

This skill has two uses: giving the surveyor a checklist before the visit, and producing the report after it. The survey file it creates is also the input for the `io-summary`, `bom-preparation` and `digital-twin-3d` skills.

## Before the visit

1. Find the site type. If the user has not said what the site is, ask.
2. Read [references/survey-checklist.md](references/survey-checklist.md) for the questions that apply to every site and to each system.
3. Read the file for the site type:
   - Factory, plant, warehouse, farm or utility: [references/industries.md](references/industries.md)
   - Any other building, including hospitals: [references/buildings.md](references/buildings.md)
4. For a mixed site, combine the matching rows. For a type that is not listed, use "Any other site" at the end of either file.
5. Give the user one checklist they can tick off, with only the parts that apply. Put access limits and safety rules first.

Record the broad type in `site_type` and the exact type in `site_subtype`.

## After the visit

1. **Read everything supplied.** Look at each photo and file. Read nameplates from photos only when they are legible.
2. **Create `survey.json`.** Follow [references/survey-format.md](references/survey-format.md). You can start from [assets/survey-template.json](assets/survey-template.json).
3. **Check it.** From the folder that holds `survey.json`, run:

   ```bash
   python3 <skill folder>/scripts/survey_report.py survey.json --check
   ```

   Fix every error. A warning marks missing data: ask the user, or leave it open.
4. **Ask once for what is missing.** Put the questions in one short list, most important first. Continue without answers if the user has none.
5. **Build the report.**

   ```bash
   python3 <skill folder>/scripts/survey_report.py survey.json site-survey-report.docx
   ```

   This needs `python-docx`. Open the result and check it before you hand it over.
6. **Hand over** the report and `survey.json`. Tell the user the high priority findings and the open gaps.

## Rules for the content

- Keep what was seen apart from what is assumed. Observations need evidence, such as a photo name, a reading or "seen from the closed panel door".
- Never invent a tag, rating, reading, size, model or date. Leave the field out and add a line to `gaps`.
- If the site has no tags, create simple ones such as `P-01`, and say in `design.assumptions` that they are temporary.
- When two sources disagree, record both in a finding. Do not choose one silently.
- Use priority `high` for a safety risk, a likely service failure or something that blocks the project. Use `medium` for work needed for the twin, and `low` for improvements.
- Write `project.summary` for a manager in two to four sentences: what is on site, its condition, and what the twin needs.
- Do not state that a site complies with a law, code or standard. A survey can only record what needs a qualified check.
- Leave patient details, staff names, passwords and network addresses out of the file, even when a photo shows them.

## Safety

The checklist covers visual work only. Do not tell a surveyor to open an energised panel, switch equipment, enter a confined space or go onto an unprotected roof. Those tasks need the site's authorised people and permits.
