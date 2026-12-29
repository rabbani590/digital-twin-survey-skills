# How the design documents are worked out

## Comparing options

- **Weighted score** = sum of (score x weight) / sum of the weights. Scores run from 1 (poor) to 5 (good), so a higher score is always better. For cost, a low cost gets a high score.
- **No recommendation** while a score is missing, a weight is missing, or a score is only suggested.
- **Too close** when the lead is below 0.2 of 5. Then the most important criterion decides, not the second decimal.
- The document also says if the same option leads when all weights are equal. If not, the result depends on the weights, and the client must know that.
- `cost` stands beside the score. Make cost a criterion only when the client wants it inside the score.
- For equipment, use `needed` on each criterion and `values` on each option, with the figures from the datasheets as `evidence`.

Good criteria differ between the options, and the site can answer them: cable routes, shutdowns, reading interval, upkeep, accuracy for the purpose, data rules, growth, cost over the years. Use three to six.

## Risks

Level = likelihood x impact, with low 1, medium 2 and high 3. High is 6 or more, medium is 3 or more. The workbook calculates it, so a changed rating changes the level.

The script adds a risk only when the survey shows its cause, and it writes that cause beside it. Add risks that people name to `risks` in `survey.json`. The ratings of the added ones are typical starting values, not measurements.

## Existing against proposed

| Result | Meaning |
|---|---|
| Covered by the design | A new device or panel answers the gap |
| No change needed | What is there stays and is read |
| Option only | Only an optional or conditional item would answer it |
| Left out | The client decided against it (`monitor: false`) |
| Open | Nothing is proposed, a wanted value is missing, or new or existing is not known |

## Traceability

A link counts as stated when the finding lists the item in `leads_to`, or when a decision has the finding in `based_on` and the item in `results_in`. Without that, the script looks for the tag of the device or its equipment in the text of the finding and marks the match "To confirm".

## Phases

`phase` on a device wins. Without it, the client's priority decides: high is phase 1, medium 2, low 3, and no priority counts as 1. Panels come with their first device. Commands come after all readings, unless a phase was given. Options come last. The strategy has no dates: the implementation plan holds them.

## Release checks

The design is ready for the engineer's signature when all checks are closed. A check looks only at what the survey file holds. It cannot see a wrong value, so it does not replace the engineer.
