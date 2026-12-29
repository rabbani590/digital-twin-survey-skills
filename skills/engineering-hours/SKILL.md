---
name: engineering-hours
description: Measure the engineering time of survey, design and installation work - an Excel hours log with planned and recorded hours for each document, task and project, a timesheet import, and a report on planned against actual hours, rework, waiting time, hours per signal or device, and change against a recorded baseline. Use when someone asks how many hours a report, IO summary, BOM or project took, about planned against actual hours, engineering productivity, rework hours, timesheets, workforce analytics, or time saved by the skills.
---

# Engineering hours

Measures the work, not the people. Hours come only from what the team recorded. Nothing is estimated here.

## Steps

1. **Make the log, or add a project to it.** One log can hold many projects.

   ```bash
   python3 <skill folder>/scripts/hours_log.py hours-log.xlsx --package package
   python3 <skill folder>/scripts/hours_log.py hours-log.xlsx --survey survey.json --plan plan-inputs.json --bom bom-full.xlsx
   ```

   The first form reads a folder of the `full-package` skill. The second works without one; `--plan` and `--bom` are optional. Each document and task gets a line with its quantity, such as the number of signals. Hours stay empty. Only the BOM's Man-hours sheet can fill planned hours, when it holds the company's own rates. Running it again keeps what people filled in.
2. **Ask once, in one list,** for the planned hours and where they come from, the recorded hours, and which lines are finished. Give the user the log to fill in, or import their timesheet:

   ```bash
   python3 <skill folder>/scripts/hours_log.py hours-log.xlsx --import timesheet.csv [more files] [--project NAME] [--columns "Hours=Time spent"]
   ```

   The import adds the rows up for each work item and month. It does not copy names of people. Read each `CHECK` line: a work item without a planned line is often the same work under another name.
3. **Make the report.**

   ```bash
   python3 <skill folder>/scripts/hours_report.py hours-log.xlsx [other-log.xlsx] hours-report.xlsx
   ```

4. **Read the open points and settle them,** then make the report again.
5. **Tell the user** the planned and recorded hours of the finished work, the rework and waiting hours, how many lines have no recorded hours, and which open points matter. If there is no recorded baseline, say that no time saved can be stated.

How each figure is calculated is in [references/method.md](references/method.md).

## Rules

- **Never invent hours.** No typical, usual or industry hours, and none from another client's files, also not as an example that the user could take for real. An empty cell means "not recorded", never zero.
- **Do not work out hours from durations.** A plan with 5 working days says nothing about how many people worked.
- **Time saved needs a baseline.** Only finished jobs with recorded hours and a source count, compared per unit. An estimate or a memory is no baseline. When the user has none, offer to record the next jobs. Never say that the skills caused the change.
- **No tracking of people.** Do not add names, initials or employee numbers, and do not rank, compare or rate people from these figures, also when asked. Offer hours by project, document or task. When one person did all the work on a line, that line shows their hours: say so before the report is shared.
- Compare plan and actual for finished work only. Do not say that unfinished work is under plan.
- Fewer hours are not better work by themselves. Name differences in site, scope and checking when you compare projects.
- The log and the report are for the user's own team. Keep them out of the `client` folder and out of public places.
- Hours per point from finished site work can become the company's own `labour_norms` for the BOM. Propose it only when several projects are finished. A person decides, and splits the hours over mechanical, instrument, commissioning and supervision.

Needs Python 3.9 or later and `openpyxl`. With LibreOffice, file previews show the results of the formulas. `survey-format.md` in `references` describes `survey.json`.
