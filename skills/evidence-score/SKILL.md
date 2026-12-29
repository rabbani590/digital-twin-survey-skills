---
name: evidence-score
description: Score from 0 to 100 how well each recommendation of a site survey is supported by evidence - survey findings, options of a decision, and possible savings - with every point traced to a measurement, bill, photo, document or assumption, and a list of what would raise it. Use when someone asks how sure we are, what backs a recommendation, which recommendations are weak, or for confidence, evidence or proof behind findings, options or savings. It does not judge which option is best (engineering-design compares options with scores from people).
---

# Evidence score

Shows how well each recommendation is supported. A recommendation without the needed evidence gets no score.

## Steps

1. **Record the evidence** in `survey.json` with `evidence_items` on findings and options. See [references/survey-format.md](references/survey-format.md). Use only what somebody measured, saw, read or said. When a report gives only a sentence, leave it in `evidence`: it counts as free text. Set `checked` to `true` only when a person confirmed it.
2. **Run it.** The two options add the possible savings. Make their files first with `engineering-calculations` (`--json`) and `calculation-check` (`--json`).

   ```bash
   python3 <skill folder>/scripts/evidence_score.py survey.json evidence-scores.xlsx \
     --calculations calculations.json --check calculation-check.json --json evidence-scores.json
   ```

3. **Look at the blocked and weak ones.** The column "What would raise it" names the next measurement, photo or confirmation. Ask the user for those that matter most, such as urgent findings and costly options.
4. **Report** the score together with its reason, never the number alone. Say what is blocked and why. Say that an engineer decides.

## Rules

- The score is about proof, not about quality. Never rank options by it, and never write it into `scores` or `suggested_scores`. Those hold judgements: `scores` only from people.
- Never add, upgrade or mark evidence as checked to raise a score.
- Do not call the score a probability, an accuracy or a certificate.
- The workbook is for the own team. It names source files and weak points.

| Points | Evidence |
|---|---|
| 4 | Measured on site, bill or meter record |
| 3 | Nameplate, document, photo |
| 2 | Seen, stated by a person, published figure from elsewhere |
| 1 | Assumption, free text without a kind, or a figure without a recorded origin |
| 0 | Missing |

A person's check adds one point, up to 4, except for assumptions and published figures. The sheet Rules holds the weights and limits. They are working values without a published source.

New devices, monitoring proposals and risks have no score yet. The traceability sheet of `engineering-design` shows the reason for each new device. Needs Python 3.9 or later and `openpyxl`.
