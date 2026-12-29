# ROI method and saving rates

## Calculation

- Full-year saving = cost today x saving percent, added over all savings lines.
- Net saving = full-year saving - running cost.
- Year 1 counts only `first_year_percent` of the saving (default 50, an assumption). Running cost is charged in full.
- ROI = net gain over the period / project cost.
- Payback = the point where the running total turns positive. It is shown as "not within N years" when that does not happen.
- Net present value is shown only when `discount_percent` is given.
- Tax, inflation and finance costs are left out.

## Input file

Amounts are plain currency units, not lakh or thousands. To print them in a larger unit, add `"display_unit": {"name": "lakh", "divide_by": 100000}`.

`basis` says where a figure came from: `client` (bill or record), `quote`, `published` (needs `percent_source`), `assumed`, or `example` (only allowed when the survey has `"example": true`).

`savings` takes any yearly cost, such as water, fuel, steam or lost stock. Each line needs its own `baseline` and low, base and high `percent`. `not_counted` is an optional list of benefits to mention without a value.

## Published saving rates

These are medians or typical ranges, mostly from the United States. They are not a promise for one site. Open the source before quoting it, because pages change.

| Saving | Rate | Source |
|---|---|---|
| Energy, monitoring software only | 4% after two years | [US DOE](https://www.energy.gov/cmei/buildings/articles/smart-energy-analytics-campaign-reveals-continued-energy-and-cost-savings) |
| Energy, all users who reported savings | 7% a year | [Berkeley Lab](https://eta-publications.lbl.gov/publications/building-analytics-and-monitoring) |
| Energy, with fault detection | 9% after two years | [US DOE](https://www.energy.gov/cmei/buildings/articles/smart-energy-analytics-campaign-reveals-continued-energy-and-cost-savings) |
| Maintenance, predictive compared with preventive | 8% to 12% | [PNNL](https://www.pnnl.gov/projects/om-best-practices/maintenance-approaches) |

The energy rates are for commercial buildings. For a factory, apply them only to building services such as HVAC, lighting and pumps, not to process energy, unless the client has better evidence.

There is no rate here for water, downtime or stock loss. Use the client's own records, for example leaks found or hours lost last year, and mark the line `client` or `assumed`.

## Do not

- Count the same saving twice, such as a full HVAC saving on top of a whole-site energy saving.
- Count repairs of existing faults as a benefit of the twin.
- Raise a percent to reach a better payback. Reduce the scope instead: often an energy meter and the largest loads first.
