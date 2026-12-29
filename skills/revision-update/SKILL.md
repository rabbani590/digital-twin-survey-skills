---
name: revision-update
description: Update a finished site survey package after something changed, and list what changed between revisions such as R01 and R02. Use when someone changes, adds or removes a meter, sensor, pump, room, size or scope after the survey report, IO summary, BOM, 3D page or solution document was made, asks for the next revision, or asks what is different between two versions.
---

# Revision update

One change goes into the survey file, every document is made again, and a list shows what changed. This keeps the report, IO summary, BOM, 3D page and solution document equal.

## Steps

1. **Find the survey file of the last issue.** In a package from the `full-package` skill it is `internal/survey-used.json`. If only the finished documents exist, rebuild `survey.json` from them first and tell the user.
2. **Copy it with the next number.** Keep the old file as it was, and keep the copy in the folder of the original survey, because photo paths depend on it.

   ```bash
   python3 <skill folder>/scripts/compare_revisions.py survey.json --next survey-R02.json
   ```
3. **Make the changes in the new file.** Change only what was asked. Then think about what follows from it, and settle each point or put it in `gaps`:
   - An item removed: its devices, signals, cables and supply links, and findings that name it.
   - A meter changed: its size, cable, signals, and the old meter that it replaces.
   - A pipe or breaker size changed: every meter on that line or feeder.
   - A new item: room, status, panel, signals, purpose and priority.
   - Counts written in `project.summary` and `project.scope`.
   Keep tags as they are. Never give the tag of a removed item to a new one.
4. **Make all documents again** with the `full-package` skill, in a new folder such as `package-R02`. Use the same prices, ROI file and options as last time.
5. **List the changes.**

   ```bash
   python3 <skill folder>/scripts/compare_revisions.py package-R01 package-R02 changes-R01-R02.docx --client
   ```

   `--client` leaves out notes, makes and models. Two survey files work too, but only package folders show the quantities to buy.
6. **Read the list.** Each line must be something the user asked for, or follow from it. Any other line is a mistake: correct the new file and repeat from step 4.
7. **Hand over** the new documents and the list. Say in one or two lines what changed in the scope, the quantities and the price, and that older copies are no longer valid.

## Rules

- Never correct one document by hand. The next revision would lose the correction.
- If some of the BOM was already ordered, say which changed lines may be affected. Do not decide about the order.
- If prices are in the old BOM, new or changed lines need a new quote. Do not carry a price over to another size.
- When the user edited a Word or Excel file after the last issue, ask which edits to keep, and put them in the survey file.
