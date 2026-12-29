---
name: technical-specification
description: Write a Word (and PDF) technical specification for sensors, meters, controllers, gateways, network, power and cables from a building or plant site survey and its BOM, with every missing value marked. Use when someone asks for a technical specification, equipment specification, tender specification, instrument datasheet requirements or "what exactly must we buy" for a BMS, digital twin, metering or monitoring project.
---

# Technical specification

Says what each item must do, with the source of every value. Quantities and required values are read from the BOM workbook, so the two documents agree. An unknown value stays "To confirm", because a guessed accuracy or range can lead to the wrong order.

## Steps

1. **Get `survey.json`.** Use the existing file, or convert the notes with [references/survey-format.md](references/survey-format.md). If the IO summary skill wrote a file with points, use that one.
2. **Make the full BOM** with the `bom-preparation` skill, from the same file. If it is already there, use it. The client copy does not work.
3. **Fill known values.** An engineer can type datasheet values into the yellow cells of the sheets Technical Data and Power. The specification then shows them as filled in after the survey.
4. **Build.**

   ```bash
   python3 <skill folder>/scripts/specification.py survey.json specification.docx --bom bom-full.xlsx --pdf
   ```

   Without `--bom`, the script makes a BOM itself, if the `bom-preparation` skill is installed beside this one.
5. **Read it.** A `WARNING` about devices means that the BOM is older than the survey: make the BOM again.
6. **Report** how many values are still to confirm, and which of them stop an order first: pipe sizes, CT ratios, ranges, protocols.

## What it holds

Meaning of each state, general requirements, one table for each kind of field device, controllers and I/O modules, communication, power, cables and accessories, existing equipment that stays, options, standards, tests, open points.

## Rules

- Existing, proposed, replacement and optional items stay apart. So do counted quantities and allowances.
- Never fill a "To confirm" from memory or from a typical product. Ask, or use a datasheet and name it.
- Never write that something complies with a standard. The document lists what to check against, and the supplier proves it. It takes the standards for a site in India from [references/indian-standards.json](references/indian-standards.json). For another country, ask which ones apply.
- No makes are named. Write "or equivalent" if the client adds one.
- An engineer must check the document before it goes into a tender or an order.

Needs Python 3.9 or later, `python-docx` and `openpyxl`. `--pdf` needs LibreOffice. Without it the Word file is still made, and a warning says how to get the PDF.
