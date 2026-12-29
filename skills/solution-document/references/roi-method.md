# ROI method and saving rates

## Calculation

- Full-year saving = cost today x saving percent, added over all savings lines.
- Net saving = full-year saving - running cost.
- Year 1 counts only `first_year_percent` of the saving (default 50, an assumption). Running cost is charged in full.
- ROI = net gain over the period / project cost.
- Payback = the point where the running total turns positive. It is shown as "not within N years" when that does not happen.
- Net present value is shown only when `discount_percent` is given.
- "What changes the return most" moves each figure by 20%, one at a time, and ranks the effect on the net gain. The break-even column shows how far one figure can move before the base case stops paying back within the period.
- When only the project cost is missing, the document shows the highest cost that can be repaid within 2, 3 and 5 years.
- Tax, inflation and finance costs are left out.

## Input file

Amounts are plain currency units, not lakh or thousands. To print them in a larger unit, add `"display_unit": {"name": "lakh", "divide_by": 100000}`.

`basis` says where a figure came from: `client` (bill or record), `quote`, `published` (needs `percent_source`), `assumed`, or `example` (only allowed when the survey has `"example": true`).

`savings` takes any yearly cost, such as water, fuel, steam or lost stock. Each line needs its own `baseline` and low, base and high `percent`. `not_counted` is an optional list of benefits to mention without a value.

## Saving rates

`scripts/start_roi.py` fills these in from [saving-rates.json](saving-rates.json), which holds the source and link for each. They come from United States studies and are not a promise for one site. Open the source before quoting it, because pages change.

**Energy, by site type** (low / base / high)

| Site type | Rate | Evidence |
|---|---|---|
| Hospital, clinic, care home | 2.5 / 5 / 10% | Median 5% in 88 inpatient hospital projects |
| Laboratory, pharmaceutical | 3.5 / 7 / 12% | Median 14% in 28 laboratories, capped at 7% |
| Office, commercial, mixed use | 3 / 6 / 12% | Median 6% in 105 offices |
| School, university | 3.5 / 7 / 12% | Median 9% in 142 projects, capped at 7% |
| Hotel, restaurant | 1.5 / 3 / 6% | Median 3% in 24 lodging projects |
| Retail, data centre, warehouse, public building | 3 / 6 / 12% | Median 6.4% for all building types, because each has fewer than 5 projects in the study |
| Factories of all kinds | 2 / 4 / 10% | Nine factories with an energy management programme |
| Water and wastewater | 4 / 8 / 15% | EPA range of 15% to 30%, reduced because it includes equipment changes |
| Power, transport, residential, farm, other | 3 / 6 / 12% | No study found. Marked `assumed` |

For buildings, the study covers existing-building commissioning: finding and correcting faults, which is also how a twin saves energy. The base is the study median, capped at 7%, the median that users of monitoring software reported. The low case is half the base and the high case is double, up to 12%. That rule is a judgement, close to the study's middle half of 3.4% to 12.4%.

**Compressed air.** Leaks can waste 20% to 30% of output, and 5% to 10% is a typical target. If compressor electricity is known, add it as its own savings line at 5 / 10 / 20% and take the same amount out of the `Energy` baseline. The figure needs a leak survey to confirm it.

**Other figures used**

| Saving | Rate | Source |
|---|---|---|
| Energy, monitoring software only | 4% after two years | [US DOE](https://www.energy.gov/cmei/buildings/articles/smart-energy-analytics-campaign-reveals-continued-energy-and-cost-savings) |
| Energy, all users who reported savings | 7% a year | [Berkeley Lab](https://eta-publications.lbl.gov/publications/building-analytics-and-monitoring) |
| Energy, with fault detection | 9% after two years | [US DOE](https://www.energy.gov/cmei/buildings/articles/smart-energy-analytics-campaign-reveals-continued-energy-and-cost-savings) |
| Maintenance, predictive compared with preventive | 8% to 12% | [PNNL](https://www.pnnl.gov/projects/om-best-practices/maintenance-approaches) |

The factory rate covers the whole site but assumes an active energy management programme with staff time. Without one, use the low case.

There is no rate here for water, downtime or stock loss. Use the client's own records, for example leaks found or hours lost last year, and mark the line `client` or `assumed`.

## Do not

- Count the same saving twice, such as a full HVAC saving on top of a whole-site energy saving.
- Count repairs of existing faults as a benefit of the twin.
- Raise a percent to reach a better payback. Reduce the scope instead: often an energy meter and the largest loads first.
