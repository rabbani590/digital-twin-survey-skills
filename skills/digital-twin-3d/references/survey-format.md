# Survey format

All four skills read one file, `survey.json`. Convert notes, photos, spreadsheets or a PDF into this shape once, then reuse it.

Rules:

- Leave out anything that was not observed. Never fill a gap with a guess; add it to `gaps`.
- Lengths are metres. `x` runs along the building length and `y` along its width, from one corner of the site. `z` is the height above that floor. Assets and devices use these site coordinates too, not positions relative to their zone. A zone's `x`, `y` is its lowest corner. An asset's `x`, `y` is its centre and its `z` is its base.
- Only ids, tags and the links between items are required. Sizes and coordinates are optional: when one is missing, a drawing may place the item inside its zone and must mark the position as approximate.
- Give each physical item its own entry. For several buildings, use one site origin and separate floor ids.
- Tags are unique within their list. Everything refers to other items by tag or id.

| Section | Fields |
|---|---|
| `project` | `name`, `client`, `site`, `site_type` (hospital, manufacturing, real_estate, other), `site_subtype` (free text, such as Dairy or Hotel), `survey_date`, `surveyor`, `scope`, `summary`, `network` (list: lan, wifi, cellular), `access_limits` (list of text), `example` (true for made-up data) |
| `design` | `spare_percent` (default 20), `cable_wastage_percent` (default 10), `module_channels` (default AI 8, AO 4, DI 16, DO 8), `assumptions` (list of text) |
| `floors[]` | `id`, `name`, `elevation_m`, `height_m` |
| `zones[]` | `id`, `floor`, `name`, `x`, `y`, `length_m`, `width_m`, `polygon` (only for rooms that are not rectangles) |
| `assets[]` | `tag`, `name`, `system`, `type`, `zone`, `x`, `y`, `z`, `size_m` [length, width, height], `fed_by` (tag of the asset that supplies it), `make`, `model`, `rating`, `pipe_dn_mm`, `medium`, `breaker_a`, `phases`, `airflow_m3h`, `condition` (good, fair, poor, unknown), `monitor` (true or false), `photos`, `notes` |
| `panels[]` | Control or gateway panels: `tag`, `name`, `zone`, `x`, `y`, `z`, `status`, `spare_space`, `power_available`, `notes` |
| `devices[]` | Sensors, meters, actuators, interfaces: `tag`, `description`, `spec`, `system`, `asset`, `zone`, `x`, `y`, `z`, `status`, `panel`, `protocol`, `cable`, `purpose`, `priority` (high, medium, low), `notes` |
| `points[]` | Signals: `tag`, `device`, `description`, `signal`, `unit`, `range`, `reading` (value seen during the survey), `assumed` (true when the point was added from standard practice, not from the survey) |
| `findings[]` | `system`, `location`, `observation`, `evidence`, `priority` (high, medium, low), `urgent` (true or false), `recommendation`, `photos` |
| `gaps[]` | `item`, `why_it_matters`, `action`, `owner` |

Values with a fixed list:

- `system`: `electrical`, `water`, `hvac`, `air_quality`, `other`
- `status`: `new` (to be supplied), `existing` (already on site), `unknown`
- `signal`: `AI`, `AO`, `DI`, `DO` for hardwired signals, seen from the controller. `COMM` for values read over a network such as Modbus or BACnet. `COMM` points use no I/O channel.

`purpose` says in a few words why the device is wanted, such as "Find night water leaks". `priority` is the client's order of importance. Both appear in the metering schedule of the report. For a meter on an outgoing feeder, write the rating of that feeder in the device `spec`, such as "200 A circuit". The `breaker_a` of a panel is its main breaker.

`cable` is `{"type": "2-core shielded 1.0 mm²", "length_m": 35, "existing": false}`. Use the measured route length, not the straight line. For a daisy-chained bus, give each device only the length from the previous device.

`polygon` is a list of at least three `[x, y]` corners in site coordinates, in order around the room. When present, it is used instead of `x`, `y`, `length_m` and `width_m`.

A `high` finding counts as urgent, to act on now, with or without the project. Set `urgent` to `false` when it only blocks the design, such as a disputed breaker rating.

`monitor` is the client's decision about an asset. `true` means it should be connected to the twin. `false` means it is only recorded, because the client doesn't need it or it must not be connected. Leave it out when nobody has decided. No skill may add sensors, signals or cost for an asset marked `false`.

`photos` is a list of `{"file": "photos/IMG_0012.jpg", "caption": "Seal leak at P-01"}`. The path is relative to `survey.json`.

One physical device can carry several points. An energy meter is one entry in `devices` with a `points` entry for each value you read.

## Smallest useful example

```json
{
  "project": {"name": "Pump room", "site_type": "real_estate"},
  "floors": [{"id": "B1", "name": "Basement", "elevation_m": -4, "height_m": 4}],
  "zones": [{"id": "PR", "floor": "B1", "name": "Pump room", "x": 0, "y": 0, "length_m": 8, "width_m": 6}],
  "assets": [{"tag": "P-01", "name": "Booster pump", "system": "water", "type": "pump", "zone": "PR", "x": 2, "y": 2, "size_m": [1, 0.6, 1]}],
  "panels": [{"tag": "DDC-01", "name": "Controller panel", "zone": "PR", "x": 7, "y": 0.3, "z": 1.2, "status": "new"}],
  "devices": [{"tag": "PT-01", "description": "Pressure transmitter", "spec": "0-10 bar, 4-20 mA", "system": "water", "asset": "P-01", "zone": "PR", "x": 2.5, "y": 2, "z": 1, "status": "new", "panel": "DDC-01", "cable": {"type": "2-core shielded 1.0 mm²", "length_m": 12}}],
  "points": [{"tag": "PT-01.P", "device": "PT-01", "description": "Discharge pressure", "signal": "AI", "unit": "bar", "range": "0-10"}]
}
```
