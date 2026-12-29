---
name: testing-handover
description: Make the documents for installing, testing and handing over a BMS, IoT or digital twin system from a site survey - installation schedule with floor layouts, FAT and SAT procedures and checklists, testing and commissioning report, technical deviations, handover report, operation and maintenance manual, and as-built documents. Use when someone asks for a FAT, SAT, commissioning checklist, test sheet, punch list, sensor layout, O&M manual, as-built or handover document, or has filled test sheets and wants the report.
---

# Testing and handover

Two steps with a site visit between them. First the survey gives the schedule, the procedures and one Excel workbook to fill in. Then the filled workbook, the **test record**, gives the reports.

**Never fill in a result.** Do not write Pass, a reading, a serial number, a name, a date or an "installed" for the user, not even as an example in their file, and not when they say "assume it all passed". Enter only what they give you for that very test or item. What nobody recorded stays empty and is reported as not recorded.

## Before the site work

1. **Get `survey.json`.** Use the file with signals: in a package from `full-package` it is `internal/survey-used.json`. Otherwise run the `io-summary` skill first. The fields are in [references/survey-format.md](references/survey-format.md).
2. **Make the workbook and the documents.**

   ```bash
   python3 <skill folder>/scripts/test_record.py survey.json test-record.xlsx
   python3 <skill folder>/scripts/site_documents.py survey.json site-documents
   ```

3. **Read every `CHECK` line.** Undecided items, missing panels and signals from standard practice must be settled before the tests. Correct `survey.json` and make both again.
4. **Say what must be agreed before the tests:** the accepted difference of each measured signal, and each limit marked "To be agreed before the test". Never choose these limits yourself. If the user has a standard or a contract, use its value and name it.

## After the site work

1. **Put the results in the workbook.** The team fills the yellow cells. If they send notes or photos instead, copy each value to its own test number, and list what you could not place. Readings from the `protocol-test` skill are evidence for "Measured or seen", never a result.
2. **Make the reports.**

   ```bash
   python3 <skill folder>/scripts/site_documents.py survey.json site-documents --record test-record.xlsx
   ```

3. **Read the `CHECK` lines and the state.** Ask the team about each one. Do not correct their entries yourself.
4. **Report** in this order: the state, failed tests, incomplete entries, tests without a result, differences from the plan, and what blocks the handover.

When the survey changes, carry the results over. The old file stays as it was:

```bash
python3 <skill folder>/scripts/test_record.py survey-R02.json test-record-R02.xlsx --update test-record.xlsx
```

Tests keep their result while the signal, range, panel or protocol that they depend on stays the same. The others must be done again, and their old result is kept beside them.

## What it makes

| File | Holds | Needs the record |
|---|---|---|
| `test-record.xlsx` | FAT, installation, signal, communication and function tests, as-built sheet, instruments, deviations, punch list, handover list | |
| `installation-schedule` | Order of work, what each item needs first, cable, height, floor layouts with numbered marks | No |
| `test-procedures` | FAT and SAT procedures, safety, instruments, what to agree first | No |
| `om-manual` | Operation, routine checks, faults, equipment. A draft until the record is there | Better with it |
| `commissioning-report` | Results by stage, failures, incomplete entries, deviations, punch list | Yes |
| `as-built` | What was recorded as installed, changes from the plan, layouts | Yes |
| `handover-report` | What is given, what is still open, signatures | Yes |
| `as-built-survey.json` | The survey with the recorded values, for the 3D page and the architecture drawings | Yes |

`--only commissioning-report as-built` makes only those. `--pdf` also saves each document as PDF, which needs LibreOffice. A `company-profile.json` beside the survey gives the company's look.

## When a test counts as passed

| Entry | Counts as |
|---|---|
| Pass, with name and date | Pass |
| Measured signal: also both values and the accepted difference, and the difference is within it | Pass |
| Other signals, and tests with a limit to agree: also something in Measured or seen | Pass |
| Pass, but one of these is missing or does not agree | Incomplete, with the reason |
| N/A with a reason | N/A |
| Fail | Fail, always |
| Empty | No result |

An as-built line counts only with Installed "Yes", a name and a date.

## Rules

- Never call the system accepted, commissioned or compliant. The report gives the state of the record, and people sign.
- Life-safety equipment is only read. Its commands are never tested, and nobody triggers it for a test.
- Commands to other equipment need the client's permission and somebody beside the equipment.
- Electrical, gas, refrigerant and pressure work is for qualified people.
- The routine checks in the manual are general practice, from [references/om-checks.json](references/om-checks.json). The maker's manual and local law come first.
- Phases and project dates belong in the implementation plan, not here.
- Run the `final-check` skill before anything goes to the client. Keep logins out of every file.

Needs Python 3.9 or later, `python-docx`, `openpyxl` and `pillow`.
