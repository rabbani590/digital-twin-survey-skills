---
name: calculation-check
description: Work out the figures of finished survey files a second, independent way and list every difference - the engineering calculations workbook, IO summary, BOM and the ROI in a solution document. Use when someone asks to verify, double-check, cross-check or audit calculations, sizing, quantities, module counts, cable lengths, payback or NPV, or asks "are these numbers right". Not for wording, names or numbers that differ between documents (final-check), and not a replacement for an engineer.
---

# Calculation check

Reads the survey itself, calculates each figure by another method or in separate code, and compares it with the figure in the finished file. It reports differences and corrects nothing.

## Steps

1. **Collect the files** that were made from one `survey.json`: the calculations workbook, the IO summary, the full BOM (not the client copy), and the solution document with its `roi-inputs.json`. Any of them alone is enough. After a full package, use `internal/survey-used.json` as the survey.
2. **Run it.** Leave out the options for files that you do not have.

   ```bash
   python3 <skill folder>/scripts/check_calculations.py survey.json calculation-check.xlsx \
     --calculations engineering-calculations.xlsx --io io-summary.xlsx --bom bom-full.xlsx \
     --roi roi-inputs.json --solution solution-document.docx --json calculation-check.json
   ```

3. **Find the cause of each difference.** Read both methods and the survey values, and say which of these it is: an edited cell in the file, a survey that changed after the file was made, an overlap or gap in the bills, a simple formula at its limit (voltage drop), or a fault in one of the calculations. Do not guess. If the cause is not clear, say so.
4. **Correct the source, not the check.** Change the survey or the inputs, make the file again and run the check again. Never change a limit to make a difference disappear.
5. **Report** the number of figures that agree, that differ and that could not be compared, then each difference with both values and its cause. Say that an engineer must still check the readings, the method and the assumptions.

## What the results mean

| Word | Meaning |
|---|---|
| Agrees | Both calculations give the same within the allowed difference |
| Differs | They do not. Settle it before the file is used |
| Open in both | The survey lacks an input, so there is no result to check |
| Not compared | There is no second method, or the file could not be read. The reason stands beside it |

## Rules

- Never call the result verified, certified or approved by an engineer. It is a second calculation by software.
- Agreement does not prove a reading. Both calculations start from the same survey.
- Never fill in the sheet Engineer. A named person does that.
- Do not import or copy code from the skills that made the files into this one. Then both would share a mistake.

What is separate, what is shared, and the published examples are in [references/method.md](references/method.md). Needs Python 3.9 or later and `openpyxl`, and `python-docx` for the ROI.
