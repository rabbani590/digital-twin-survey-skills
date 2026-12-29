---
name: bom-preparation
description: Prepare a bill of materials (BOM, BOQ, material list or parts list) in Excel from a site survey for a digital twin, BMS, energy, water, HVAC or air quality monitoring project in a hospital, factory or commercial building. Counts sensors, meters, panels, I/O modules, cable and usual accessories, shows where each quantity came from, and writes a price request list for suppliers. Use whenever someone wants to know what to buy, order or quote after a site visit, or wants supplier prices added to such a list, even if they only say "material list" or "what do we need for this site". Not for manufacturing or product assembly BOMs.
---

# BOM preparation

Turn a site survey into a bill of materials that a buyer can send out and an engineer can check. The value is in the traceability: a wrong quantity costs money or stops an installation, so every line says how it was counted and whether it is safe to order.

## Inputs

- `survey.json` in the shared format. Read `references/survey-format.md` before writing or editing one. If the user has notes, a spreadsheet, photos or a PDF instead, convert them to this format first.
- Optional: an IO summary workbook. Use it when there is one, because it can hold points that the survey does not. If the IO summary skill also wrote a new survey file with suggested points and devices, use that file as the survey so the devices are bought too.
- Optional: supplier prices.

If nothing describes the site, ask for the survey. Do not invent a site.

## Steps

1. **Prepare the survey.** Record only what the source says. Mark each device and panel `new`, `existing` or `unknown`: only `new` ones are bought, so a wrong status is the most expensive mistake here. Do not turn "maybe" or "to be decided" into `new`. Put missing sizes, lengths and decisions in `gaps`.
2. **Run the script.**
   ```bash
   python3 scripts/bom.py survey.json bom.xlsx --rfq rfq.csv [--io io-summary.xlsx]
   ```
   It needs Python 3 and `openpyxl`. If it prints `ERROR`, fix the survey and run it again. A `WARNING` does not stop it and is listed in the workbook.
3. **Review the lines like an engineer.** Read `references/bom-rules.md` for how lines are counted and what each system usually needs. Look for what the rules could not know: a meter that already includes its CTs, valves already fitted, existing tray with free space, wet or hazardous areas, or hygiene rules for critical rooms.
4. **Correct through the inputs, not the workbook.** Fix survey facts in `survey.json`. Add or replace accessory lines with `--extras extras.json`. This way the next revision keeps the corrections.
5. **Add prices only if the user gives them.** Pass their file with `--prices` and the currency with `--currency`. Never estimate a price or fill one from memory, since a guessed price looks the same as a quoted one once it is in the sheet. If the user asks for a budget figure without quotes, say that prices are needed and offer the RFQ file.
6. **Report briefly** (below).

## What the workbook holds

| Sheet | Content |
|---|---|
| Summary | Lines and amounts by category, count of lines without a price, line status |
| BOM | Item, category, description, specification, make / model, quantity, unit, price, amount, status, quantity basis, note |
| Not Counted | Existing items, unconfirmed items, unmeasured cable, and what is outside the BOM |
| Checks | Survey gaps, site access limits, protocols the controller must support, power still to confirm, assumptions |

Every line has one status:

- **Survey**: counted from the survey or IO summary.
- **Allowance**: a usual accessory added by a rule. Reasonable to quote, worth a look before ordering.
- **Confirm first**: a size, length or decision is missing. Do not order yet.

Leave make / model empty unless the user or survey names one. Specify by function (range, accuracy, output, protocol) so that suppliers can compete.

## Reply to the user

Give the file and, in a few lines:

- how many lines there are, and how many need confirming first
- the items that must be settled before ordering, most costly or slowest first, with who can settle them
- anything left out, such as devices whose status is unknown
- the total only if every line has a price; otherwise say how many lines have none

State that electrical connections, CT sizing and work on pressurised pipes need a qualified person to confirm them. The survey alone cannot.

## Files

- `scripts/bom.py`: builds the workbook and the RFQ list. `--help` lists the options.
- `assets/allowances.json`: the accessory rules. Edit it to match local practice.
- `references/bom-rules.md`: counting rules, checklists for each system, and the extras and price file formats.
- `references/survey-format.md`: the survey file format.
