# How the figures are made

## The log

| Sheet | One row is |
|---|---|
| Planned | One document, task or work group of one project, with quantity, planned hours, basis and whether it is finished |
| Recorded | Hours of the whole team for one work item, best one row for a month |
| Baseline | Hours of one finished earlier job, with its quantity and source |

`Type` is new work, rework (done again after it was finished) or waiting (no access, no answer). Rework also takes the revision, such as R02, and a reason: client change, own correction, site condition or other.

## Quantities

Counted from the survey: equipment items (`assets`), devices without calculated ones, new devices and panels, and signals (`points`). Options are included, because someone designed them too. Site work uses the points of the Man-hours sheet. Documents without a natural unit count as one document. When the survey changes, run `hours_log.py` again: it renews the quantity and names it.

The plan's task "Finish the IO summary, BOM, specification and drawings" is left out, because the documents have their own lines. Tasks of the client, supplier and panel builder are left out too. When the BOM has a Man-hours sheet, its work groups take the place of the plan's installation and commissioning tasks. So no hour is planned twice.

## Formulas

| Figure | Formula |
|---|---|
| Work | New work + rework + rows without a type. Waiting is apart, because planned hours normally leave it out |
| Over or under plan | Work − planned, only for finished lines with both |
| Rework share | Rework ÷ work. Open when any row has no type |
| Hours per unit | Work of finished lines ÷ their quantity. All projects together: sum ÷ sum, not the average of averages |
| Change against the baseline | Hours per unit now ÷ hours per unit in the baseline − 1, for the same work item and the same unit |

A baseline row counts only when its basis is "Recorded", it has a source, hours, unit and quantity, and its project is not among the recorded hours. With fewer than three projects on either side, the result says so. That limit is a caution, not a statistical test.

## What the figures cannot show

- Why hours changed. Sites, scope, experience and the depth of checking differ.
- Quality. Read the hours together with the rework and the findings of the final check.
- Work that nobody recorded.
- Who did the work. That is on purpose.

## Reading timesheets

`1:30` and `1.5` are one and a half hours. `1,500` is refused, because it can mean two things. A date such as 03/04/2026 is refused too: write 2026-04-03. Rows that cannot be read are named and not counted.
