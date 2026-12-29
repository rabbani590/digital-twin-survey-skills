# With and without the skill, December 2026

Six independent runs on three sets of made-up rough notes: each set once with the skill and once without. The same author wrote the notes, the checks and the skill, and graded the results. One run each, so small differences mean little.

| Case | Checks | Without the skill | With the first version | With the fixed version |
|---|---|---|---|---|
| hospital-notes | 8 | 7 | 8 | 8 |
| tower-notes | 8 | 8 | 8 | 8 |
| factory-notes | 4 | 4 | 4 | not repeated |

**Reading it honestly:** Claude without the skill already counts devices well, leaves undecided items out of the total, and invents no prices. The single failed check was a missing quantity basis on each line. The checks do not show a large gain in accuracy.

What the skill adds is consistency: the same columns and line status every time, a basis on every line, company settings that apply to the next job, and a price request that can be read back into the BOM.

**What the runs without the skill did better, and what changed:** they listed power cable for bus sensors, meter enclosure and wiring, the panel supply cable, a SIM card and fire stopping. The first version missed most of these. They are now in the rules. One run without the skill also listed a meter box, junction boxes and CT wire by length, which the rules cover only as a set or leave to the engineer.

**Mistake seen with the skill:** the first hospital run asked about a "total 12" that is not in the notes. It did not change the quantities, and the repeat run did not do it.

The fixed version was also run on the three surveys in the pack's `tests/trials/` folder. Cable totals and new device counts were checked against each `notes.txt`.
