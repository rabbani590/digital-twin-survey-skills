---
name: engineering-calculations
description: Work out and explain engineering figures from a site survey, in an Excel workbook with live formulas - tank volume and storage time, water speed and friction loss, pump power and efficiency, kWh per m³, transformer load, power factor correction, chiller COP and kW/TR, energy and water use from bills, water and energy balance, possible savings, and which monitoring points and sensors are needed. Use for pump, tank, pipe, chiller or consumption calculations, an energy or water audit, leak or loss checks, or the question "what should we measure here". Not for controller, gateway or cable sizing (io-summary and bom-preparation) and not for payback or ROI (solution-document).
---

# Engineering calculations

Turns measured and printed figures in `survey.json` into results that an engineer can check line by line. Each result shows its formula, its inputs and where each input came from. When an input is missing, the result stays open and says what to measure.

## Steps

1. **Put the figures in the survey.** Read [references/survey-format.md](references/survey-format.md), the part about `engineering` and `consumption`. Use the `document-reader` skill for figures in documents and `photo-reader` for nameplates.
   - Measured values and nameplate values have different fields. `flow_m3h` is what a meter showed; `rated_flow_m3h` is the plate. Never copy one into the other.
   - Give one pump its own flow. When one meter serves two running pumps, say so in the notes and leave the flow of each out.
   - `engineering` is about the asset itself. The size on a drawing is usually the outside of a tank: use inside dimensions only.
   - A bill is one row in `consumption`, with the first and last day that it covers.
   - `water_demand_m3_day`, `operating_days` and `target_power_factor` come from the client, a bill or a standard that you can name. Do not choose them yourself. Record the origin in `design.assumptions`.
2. **Run it.**

   ```bash
   python3 <skill folder>/scripts/calculate.py survey.json calculations.xlsx --json calculations.json
   ```

   `OPEN` names a missing input, `CHECK` two figures that do not fit together.
3. **Read the checks first.** A contradiction means that one figure is wrong. Ask, or look at the source again. Correct the survey and run it again, not the workbook.
4. **Review the savings and monitoring points.**
   - A saving appears only when the survey itself holds both figures, such as measured and rated efficiency. Do not add typical percentages.
   - The Monitoring Points sheet is a proposal. Add a device to the survey only when the user or the client agrees, because each one adds cost.
5. **Report** the main results with their units, every assumption behind them, the contradictions, and the few missing measurements that would settle most open results. Say that an engineer must check them.

## What the workbook holds

| Sheet | Content |
|---|---|
| Results | Every result with its status: Calculated, Uses an assumption, Open, or Check the inputs |
| Calculations | Live formulas. Yellow cells can be changed, dark yellow is an assumption. Fill an empty cell and the result appears |
| Missing Inputs | What to measure, on which items, and which results wait for it |
| Savings To Check | Possible savings, what shows them, and what to confirm first |
| Monitoring Points | What each figure needs, what is already there, and what the sensor must cover |
| Consumption | The bills and readings, with use per day |
| Checks | Figures that contradict each other |
| Basis | Methods with their source, constants and assumptions |

`calculations.json` holds the same results for other documents. Take numbers from there instead of working them out again.

## Rules

- Never fill a missing input with a typical value. If the user wants an estimate, put it in the survey as their figure and name it in `design.assumptions`.
- Two savings on one item overlap. Never add them up.
- The cost of a saving uses the average cost per kWh, which includes fixed charges. It is not an ROI. Give the consumption figures to `solution-document` for that.
- Fire pumps and other life-safety equipment get no savings and no monitoring proposal. A tank that also holds fire water needs its reserve before the usable volume is given.
- Do not claim that a result meets a standard. The workbook compares figures with each other, not with a code.
- The efficiency is from electricity to water, so it includes the motor and any drive.

Formulas, sources, typical pipe values and limits are in [references/method.md](references/method.md). The script needs Python 3.9 or later and `openpyxl`. LibreOffice is optional and stores the results, so that previews show them.
