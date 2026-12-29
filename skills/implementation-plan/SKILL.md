---
name: implementation-plan
description: Write a Word (and PDF) project implementation plan from a building or plant site survey - tasks, order, work content, responsibilities, schedule with critical path and bar chart, client duties and risks. Use when someone asks for an implementation plan, project plan, work plan, project schedule, Gantt chart, timeline or rollout plan for a BMS, digital twin, metering or monitoring installation, even if no durations are known yet.
---

# Implementation plan

Finds the tasks that this survey needs and puts them in order. The survey cannot say how long work takes, so durations come only from people. Until they are known, the plan shows the order and the work content without dates.

## Steps

1. **Get `survey.json`.** Use the existing file, or convert the notes with [references/survey-format.md](references/survey-format.md). If the IO summary skill wrote a file with points, use that one.
2. **Write the inputs file.**

   ```bash
   python3 <skill folder>/scripts/implementation_plan.py survey.json --start plan-inputs.json
   ```

3. **Ask once, in one list,** for the working days of each task, the start date, the working week and the holidays. The delivery times of field devices and panels usually matter most. Fill the file:

   | Field | Use |
   |---|---|
   | `days` | Whole working days, `0` for a milestone, `null` when nobody knows |
   | `basis` | `client`, `contractor`, `supplier`, `own_team`, or `assumed` |
   | `source` | Who said it, such as "Quotation of 12 May". Required for `assumed`: the reason |
   | `after` | Ids of the tasks that must be finished first |
   | `own` | `true` on a task that you added yourself |
   | `start_date`, `working_days`, `holidays` | `"2027-01-04"`, `["Mon", "Tue"]`, list of dates |

4. **Build.**

   ```bash
   python3 <skill folder>/scripts/implementation_plan.py survey.json plan.docx --inputs plan-inputs.json --pdf
   ```

   When every task has a duration, the plan shows first and last day, slack and a bar chart. When one is missing, it shows no end date and lists what to ask.
5. **After a change in the survey,** run `--start` on the same file again. It keeps the durations and names tasks whose work changed.
6. **Report** the end date or the missing durations, the tasks without slack, and every assumed duration.

## Rules

- Never invent a duration. Use `assumed` only for a figure that the user agreed to use, and say so in the report.
- The plan does not check whether there are enough people for tasks at the same time. Say this when several areas are installed together.
- Urgent findings come first and do not wait for the project.
- Work on medical gas and refrigerant lines, electrical shutdowns and pipe isolations are tasks of their own, with their own specialist.
- When devices have a `phase` (whole number from 1), each phase gets its own installation tasks and starts after the phase before it. A device without one follows its `priority`: high 1, medium 2, low 3. Commands are tested after all readings.
- Optional and conditional items are not in the plan.
- A person responsible for the project must check the plan before a date is promised.

Needs Python 3.9 or later and `python-docx`. `--pdf` needs LibreOffice. Without it the Word file is still made, and a warning says how to get the PDF.
