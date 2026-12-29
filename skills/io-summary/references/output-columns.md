# Output columns

Other tools can rely on these sheet and column names. Find columns by header name, not position. A module count can be taken from the workbook or worked out again from the survey file: both give the same result.

## Sheet "IO List" and the CSV file

Header in row 1, one row per point.

| Column | Content |
|---|---|
| Point tag | Unique id of the signal |
| Point | What it measures, shows or commands |
| Device | Tag of the physical sensor, meter or interface. Count unique values to count devices |
| Device description | Name of that device |
| System | electrical, water, hvac, air_quality, other or `not recorded` |
| Asset | Tag of the equipment it belongs to, or `none` |
| Zone | Zone id |
| Panel | Tag of the panel it connects to, or `UNASSIGNED` |
| Signal | AI, AO, DI, DO or COMM |
| Unit | Unit of the value |
| Range | Measuring range as text, for example `0-10` |
| Protocol | Network protocol, for COMM points |
| Device status | `new`: to be supplied. `existing`: on site. `unknown`: to be confirmed |
| Assumed | `yes` when added from standard practice, `no` when surveyed |

## Sheet "Modules"

Spare percentage in B1. Header in row 4, one row per panel and signal type: Panel, Signal, Points used, With spare, Channels per module, Modules needed, Free channels, Note.

## Sheet "Network"

Header in row 1, one row per panel and protocol: Panel, Protocol, Devices, Points, RS-485 trunks (blank for other networks), Device tags.

## Sheet "Checks"

Type and Detail. Types are Open (missing or unclear survey data), Out of scope (assets marked `monitor: false`), Survey gap, Assumed points and Assumption. Similar checks are grouped into one line.
