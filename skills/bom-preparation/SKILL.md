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
- Optional: `company-profile.json`, the user's own preferred makes, accessories, wastage, drum length and column layout.

If nothing describes the site, ask for the survey. Do not invent a site.

## Steps

1. **Prepare the survey.** Record only what the source says. Mark each device and panel `new`, `existing` or `unknown`: only `new` ones are bought, so a wrong status is the most expensive mistake here. Do not turn "maybe" or "to be decided" into `new`. Mark an asset `"monitor": false` when the client does not want it or it must not be touched. Give each device a short `description` ("Energy meter") and put range, output and rating in `spec`: suppliers read them as separate columns, and an empty `spec` holds the line back. For a new meter in place of an old one, record both and set `replaces` on the new one. Mark an option with `"scope": "optional"`, so it is priced apart from the base offer. List the meters behind a converter or wireless bridge in its `reads`. Put missing sizes, lengths and decisions in `gaps`, naming the tag, because the script then marks that line Confirm first.
2. **Run the script.**
   ```bash
   python3 <skill folder>/scripts/bom.py survey.json bom.xlsx --rfq rfq.xlsx [--io io-summary.xlsx] [--client bom-client.xlsx] [--boq boq.xlsx] [--models models.json]
   ```
   Send a client only the `--client` copy: it has no prices, makes, counting basis or internal notes.

   Add `--boq` when the user wants a BOQ, a tender form, or separate rates for supply and installation.

   A `company-profile.json` beside the survey is used without asking; `--profile FILE` names another one. The script needs Python 3 and `openpyxl`. If it prints `ERROR`, fix the survey and run it again. A `WARNING` or `NOTE` does not stop it and is listed in the workbook. If it says devices have no listed signals, add their `points` (the IO summary skill can suggest them) and run again, or the controller modules will be missing.
3. **Review the lines like an engineer.** Read `references/bom-rules.md` for how lines are counted and what each system usually needs. Look for what the rules could not know: a meter that already includes its CTs, valves already fitted, existing tray with free space, wet or hazardous areas, or hygiene rules for critical rooms. Check too that existing equipment you rely on (a gateway card, a port, a contact) was seen, not only reported.
4. **Correct through the inputs, not the workbook.** Fix survey facts in `survey.json`. Add or replace accessory lines with `--extras extras.json`. This way the next revision keeps the corrections.
5. **Keep company habits.** When the user states a preference that will hold for later jobs ("we always use 25 mm PVC", "our sheet has an HSN column"), put it in `company-profile.json` instead of fixing this one BOM, and give them the file to reuse. Section 7 of the rules lists the settings. Do not fill in makes the user has not named.
6. **Add prices only if the user gives them.** Pass their file with `--prices` and the currency with `--currency`. Never estimate a price or fill one from memory, since a guessed price looks the same as a quoted one once it is in the sheet. If the user asks for a budget figure without quotes, say that prices are needed and offer the RFQ file.
7. **Recommend makes and models only from a source.** Use the company's own list, or open the maker's datasheet and record its link. Section 8 of the rules gives the file for `--models`. Never write a model from memory: a wrong one looks as sure as a right one.
8. **Report briefly** (below).

## What the workbook holds

| Sheet | Content |
|---|---|
| Summary | Lines and amounts by category, count of lines without a price, line status |
| BOM | Item, category, description, specification, make / model, quantity, unit, price, amount, status, quantity basis, note |
| Options | Items the client has not decided on, apart from the base total |
| Controllers | Signals against the channels of each controller, with spare |
| Controller Sizing | The formula behind each size, network devices, ports and protocols, and why a listed controller does not fit |
| Technical Data | What each device must do: values, range, accuracy, output, size, supply, enclosure. "To confirm" where the survey is silent |
| Makes and Models | Candidates with their source, compared with the recorded size and protocol. Only when a list is given |
| Power | Load and 24 V supply of each panel, and voltage drop. Loads stay empty until read from a datasheet |
| Cable Schedule | One row per cable run: from, to, type, route, signals |
| Point Map | Which panel or gateway carries each device |
| Existing Equipment | Devices that stay, and what to confirm before connecting each one |
| Holds | Every line that cannot be ordered, why, and what settles it |
| Man-hours | Hours by activity. Hours stay empty without the company's own norms, and rates always start empty |
| Not Counted | Existing items, unconfirmed items, unmeasured cable, and what is outside the BOM |
| Checks | Survey gaps, site access limits, protocols the controller must support, power still to confirm, assumptions |

A sheet appears only when it has content.

Every line has one status:

- **Survey**: counted from the survey or IO summary.
- **Allowance**: a usual accessory added by a rule. Reasonable to quote, worth a look before ordering.
- **Confirm first**: a size, length or decision is missing. Do not order yet.

Leave make / model empty unless the user, the survey or the company settings name one. Specify by function (range, accuracy, output, protocol) so that suppliers can compete. For a site in India, `references/indian-standards.json` (`documents` has `bom`) shows which standard to name in `spec`, as "quote with evidence of conformity to ...". Follow its `wording` and never say that an item complies.

## Reply to the user

Give the file and, in a few lines:

- how many lines there are, and how many need confirming first
- the items that must be settled before ordering, most costly or slowest first, with who can settle them
- anything left out, such as devices whose status is unknown
- the total only if every line has a price; otherwise say how many lines have none

State that electrical connections, CT sizing and work on pressurised pipes need a qualified person to confirm them. The survey alone cannot.

## Files

- `scripts/engineering.py`: network, protocol, power and cable results as JSON, for a drawing or another tool.
- `scripts/bom.py`: builds the workbook and the RFQ list. `--help` lists the options.
- `assets/allowances.json`: the standard accessory rules.
- `assets/company-profile.example.json`: a sample of every company setting, with made-up makes.
- `references/bom-rules.md`: counting rules, checklists for each system, file formats, and the published guidance behind the rules.
- `references/survey-format.md`: the survey file format.
