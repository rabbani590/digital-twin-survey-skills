---
name: io-summary
description: Prepares an IO summary and IO list (AI, AO, DI, DO and Modbus or BACnet points) from building or plant site survey data, with panel totals, spare capacity and module counts. Use it whenever someone asks for an IO summary, IO list, point list, points schedule, IO count or controller, DDC, PLC or RTU sizing for water, electrical, HVAC or air quality monitoring, or for a digital twin or BMS in any building or plant, such as a hospital, factory, warehouse, data centre, laboratory, hotel or office, even if they only give rough survey notes or an equipment list.
---

# IO summary

Turns a site survey into an Excel workbook that says which signals are needed, where they connect, and how many controller modules they take. Points seen on site and points added from standard practice stay clearly apart, because the count is used to buy hardware.

## Steps

1. **Get the survey into `survey.json`.** If the person already has one, use it. Otherwise choose the route that fits the material:

   - **Rough notes or an equipment list:** write a CSV with one line per kind of equipment, then run

     ```
     python3 <skill folder>/scripts/list_to_survey.py equipment.csv survey.json --project "Site name" --panel DDC-01
     ```

     Columns are `name` (required), `quantity`, `tag`, `type`, `system`, `floor`, `zone`, `rating`, `condition`, `monitor`, `notes` and `source`. Correct spelling and expand short forms in `name` ("chillar 2 nos" becomes Chiller, 2; "CHW pump 2W+1S" becomes Chilled water pump, 3, because standby units are monitored too). Copy the original words into `source`. Leave `quantity` blank, or write "3-4", when the notes are unclear: the item is counted once and listed as a gap. Leave out `--panel` when no panel position is known.
   - **Named sensors, meters or signals:** write the JSON directly using [references/survey-format.md](references/survey-format.md). One entry per physical item.

   Record only what the source says. Leave out passwords, patient names and other private details found in notes.

   Set `monitor` from what the client asked for: true to connect it, false when the client declined it or it must not be connected, and nothing when nobody has decided.

2. **Fill in missing points, if needed.**

   ```
   python3 <skill folder>/scripts/suggest_points.py survey.json survey-with-points.json
   ```

   It adds standard monitoring points for 96 equipment types, marks each `assumed: true`, and writes a new file. What it fills depends on the scope:

   - The survey lists devices, or marks an asset `monitor: true`: only those devices and assets are filled. Other equipment is printed as a suggestion. Pass the suggestions on; do not add them yourself, because each one adds cost.
   - The survey is only a list of equipment: everything is filled, except `monitor: false`.
   - `--all-equipment` fills everything except `monitor: false`. Use it when the person asks for the full site.

   If it prints a QUESTION about panels, ask the person, then run it again with `--panel TAG`. Without an answer, leave it open and say that the module count is not final.

   For an item with no standard points, follow the hint only when the notes support it: correct the `type` and run again. "Boiler" alone could be steam or hot water, so ask. Otherwise choose points with [references/io-rules.md](references/io-rules.md) and mark them `assumed: true`.

   Add `--include-control` only when the person wants the system to start, stop or adjust equipment; a digital twin normally only reads. Lifts, fire pumps, boilers, gas detection, medical equipment and similar safety items stay read only even with this option.

3. **Build the workbook** from the file with points, or from the original if step 2 was not needed:

   ```
   python3 <skill folder>/scripts/io_summary.py survey-with-points.json io-summary.xlsx --csv io-list.csv
   ```

   An error means the totals would be wrong, so fix the survey and run again. A warning is an open question for the site.

4. **Review before handing over.** Read the Checks sheet, then check for these:
   - The same value counted twice, for example a breaker panel and its separate meter both giving kW.
   - A panel that is far from its devices, or `UNASSIGNED`.
   - A packaged machine wired point by point when it has a communication port.
   - A protocol that is not exact. "Modbus" or "BACnet" alone does not say which port and cable are needed.
   - A panel that does not list a protocol its devices use, or a trunk that takes longer to read than the reading interval.
   - A command on a lift, fire pump, gas detector, medical gas or other life-safety system. Leave these as monitoring only.

5. **Report** the totals per panel, how many points are assumed, and the few checks that could change the count most. Give the person the workbook, and `survey-with-points.json` if you made one. The BOM and 3D page skills should read that same file so all outputs agree.

## What the workbook holds

| Sheet | Content |
|---|---|
| Summary | Counts of AI, AO, DI, DO and COMM by panel, system and asset |
| IO List | One row per point |
| Modules | Spare allowance and module counts per panel. Yellow cells can be edited |
| Network | Devices and points per protocol, RS-485 trunks needed, bus length and what to correct |
| Gateway Sizing | What each gateway must carry: points with spare, ports, protocols, data volume, cloud message units, and the time to read each Modbus trunk |
| Comm Map | One row per network value: device address, register to fill in, gateway |
| Checks | Open questions, survey gaps and assumptions |

Column meanings are in [references/output-columns.md](references/output-columns.md). Read it when another tool or skill will use the output.

## Defaults

Reading interval 60 s, 100 bytes per value, 9600 baud and 50 ms answer time are assumptions, shown in yellow cells of the Gateway Sizing sheet. Set `poll_seconds` in `design` when the client has agreed the interval. Never invent a register or an address of an existing device: read it from the maker's list or on site.

Spare is 20%. Modules are AI 8, AO 4, DI 16 and DO 8 channels, sized separately for each panel. Both are set in the survey's `design` section. These are common values, not a rule: use the project specification or the chosen controller's datasheet when there is one.

The scripts need Python 3.9 or later and `openpyxl` (`pip install openpyxl`). LibreOffice is optional; it stores the formula results so that previews show numbers.

The standard points were compared with published sources. [references/point-sources.md](references/point-sources.md) lists them, and says which points rest on common practice only. Use it when someone asks why a point is there. For a site in India, [references/indian-standards.json](references/indian-standards.json) (`documents` has `io`) lists what a qualified person should check. Follow its `wording` and claim no compliance.

This is a survey-stage estimate. A qualified engineer should check it before anything is ordered or wired, and nobody should open a live electrical panel to complete it.
