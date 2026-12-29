# Survey format

All the skills read one file, `survey.json`. Convert notes, photos, spreadsheets or a PDF into this shape once, then reuse it.

Rules:

- Leave out anything that was not observed. Never fill a gap with a guess; add it to `gaps`.
- Lengths are metres. `x` runs along the building length and `y` along its width, from one corner of the site. `z` is the height above that floor. Assets and devices use these site coordinates too, not positions relative to their zone. A zone's `x`, `y` is its lowest corner. An asset's `x`, `y` is its centre and its `z` is its base.
- Only ids, tags and the links between items are required. Sizes and coordinates are optional: when one is missing, a drawing may place the item inside its zone and must mark the position as approximate.
- Give each physical item its own entry. For several buildings, use separate floor ids and set `building` on each floor. Use one site origin when a site plan shows where the buildings stand.
- Tags are unique within their list. Everything refers to other items by tag or id.

| Section | Fields |
|---|---|
| `project` | `name`, `number` (your project number, used in document numbers), `client`, `site`, `site_type` (hospital, manufacturing, real_estate, other), `site_subtype` (free text, such as Dairy or Hotel), `survey_date`, `surveyor`, `scope`, `summary`, `network` (list: lan, wifi, cellular), `access_limits` (list of text), `example` (true for made-up data), `control_scope`, `objectives`, `exclusions` (list of text), `sources` (list of the files and visits used), `revision`, `document_title`, `savings_method` |
| `design` | `spare_percent` (default 20), `cable_wastage_percent` (default 10), `module_channels` (default AI 8, AO 4, DI 16, DO 8), `gateway_count`, `control_rules` (list of `assets` [tags], `action`, `rule` such as a setpoint or schedule, `override` (who may take over), `on_link_loss`; only what the client agreed), `assumptions` (list of text) |
| `floors[]` | `id`, `name`, `elevation_m`, `height_m`, `building`, `mezzanine_of` (id of the floor that it stands in) |
| `zones[]` | `id`, `floor`, `name`, `x`, `y`, `length_m`, `width_m`, `polygon` (only for rooms that are not rectangles), `photos` |
| `assets[]` | `tag`, `name`, `system`, `type`, `zone`, `x`, `y`, `z`, `size_m` [length, width, height], `fed_by` (tag of the asset that supplies it), `make`, `model`, `serial`, `photo_values`, `rating`, `pipe_dn_mm`, `medium`, `breaker_a`, `phases`, `airflow_m3h`, `condition` (good, fair, poor, unknown), `monitor` (true or false), `group`, `pipe_material`, `rating_conditions`, `integration`, `wanted_points`, `photos`, `notes`. Use `type: "pipe"` for a pipe that is itself measured |
| `panels[]` | Control or gateway panels: `tag`, `name`, `zone`, `x`, `y`, `z`, `status`, `spec`, `protocol`, `network_zone`, `connects_to` (tag of the panel or network node that it reports to), `spare_space`, `power_available`, `notes` |
| `devices[]` | Sensors, meters, actuators, interfaces: `tag`, `description`, `spec`, `system`, `asset`, `zone`, `x`, `y`, `z`, `status`, `panel`, `protocol`, `cable`, `purpose`, `priority` (high, medium, low), `make`, `model`, `serial`, `photo_values`, `group`, `action`, `replaces`, `scope`, `reads`, `source`, `formula`, `covered_by`, `existing_condition`, `photos`, `notes` |
| `points[]` | Signals: `tag`, `device`, `description`, `signal`, `unit`, `range`, `reading` (value seen during the survey), `assumed` (true when the point was added from standard practice, not from the survey) |
| `findings[]` | `system`, `location`, `observation`, `evidence`, `priority` (high, medium, low), `urgent` (true or false), `recommendation`, `photos` |
| `gaps[]` | `item`, `why_it_matters`, `action`, `owner` |
| `boundaries[]` | What one energy or water balance covers: `id`, `name`, `includes` (asset tags), `meters` (device tags), `excludes` (list of text), `status` |
| `network_nodes[]` | Network equipment and platforms that the site has or the design names: `tag`, `name`, `kind`, `status`, `scope`, `links` (tags that it sends data to, towards the dashboards), `protocol` (on those links), `zone`, `spec`, `notes`. Leave out what nobody has named: the architecture drawing shows it as "To confirm" |
| `decisions[]` | A choice of solution or equipment, open or made: `id`, `question`, `status` (open, decided), `chosen` (name of an option), `reason`, `decided_by`, `date`, `based_on`, `results_in`, `criteria`, `options`. See below |
| `risks[]` | Risks that a person named: `id`, `risk`, `cause`, `effect`, `likelihood`, `impact` (high, medium, low), `response`, `owner`, `status` (open, closed, accepted) |
| `consumption[]` | Bills and meter readings: `id`, `name`, `medium` (electricity, water, gas, diesel, steam, heat, other), `unit`, `from`, `to` (first and last day, both included, as 2026-04-01), `quantity`, `cost`, `meter` (device tag), `boundary` (id), `side` (`in` or `out` of that boundary), `source` |

`protocol` may name several, separated by commas. Use these spellings: Modbus RTU, Modbus ASCII, Modbus TCP, BACnet MS/TP, BACnet/IP, OPC UA, MQTT, LoRaWAN, EnOcean, M-Bus. Leave it out when nobody has seen it.

Values with a fixed list:

- `system`: `electrical`, `water`, `hvac`, `air_quality`, `other`
- `status`: `new` (to be supplied), `existing` (already on site), `unknown`
- `signal`: `AI`, `AO`, `DI`, `DO` for hardwired signals, seen from the controller. `COMM` for values read over a network such as Modbus or BACnet. `COMM` points use no I/O channel.
- `kind` of a network node: `switch`, `router`, `firewall`, `network`, `gateway`, `edge`, `server`, `cloud`, `application`

`purpose` says in a few words why the device is wanted, such as "Find night water leaks". `priority` is the client's order of importance. Both appear in the metering schedule of the report. For a meter on an outgoing feeder, write the rating of that feeder in the device `spec`, such as "200 A circuit". The `breaker_a` of a panel is its main breaker.

## Fields for larger or less simple sites

Use these only when the source says so. Every one is optional.

| Field | Use |
|---|---|
| `control_scope` | What the system may do: `monitor` (only reads, the default), `advise` (suggests), `operator_approved` (a person confirms each command), `automatic` |
| `objectives` | What the client wants, as text or as a list of `{"objective", "measure", "action"}` |
| `savings_method` | How savings will be proven: `baseline`, `adjustment`, `meters`, `review`, `owner` |
| `group` | A name for assets or devices that belong together, such as "Chiller plant". The report gives each group its own chapter |
| `rating_conditions` | The conditions of a nameplate rating. Keep a live reading out of `rating` |
| `integration` | A port, drive or building system through which existing equipment can be read |
| `wanted_points` | A list of values that the client asked for by name, such as `["pH", "TDS"]` |
| `action` | What happens to a device: `install`, `replace`, `integrate`, `verify`, or `integrate_or_replace` when nobody has decided |
| `replaces` | On a new device: the tag of the existing device that it takes the place of. Record both |
| `existing_condition` | What was seen at the place of the new meter, such as "Dial meter, display dead" |
| `scope` | `base` (default), `optional` (priced apart) or `conditional` (only if something is confirmed) |
| `reads` | On a converter, wireless bridge or pulse counter: the tags of the meters it reads. Give each of these meters its own entry |
| `source`, `formula` | `calculated` when a value comes from other readings, with the rule in `formula`. It is never bought or wired |
| `covered_by` | The tag of another meter that already gives this value, so it is counted once |
| `network_zone` | Panels with the same zone share one network connection |
| `gateway_count` | The number of gateways, when the client or a radio survey has settled it |
| `address` | On a device: its bus address or IP address, as seen on site. Leave it out when nobody read it. Never record a password |
| `power_w` | On a device: its power use in watts, from the nameplate or the datasheet. Watts of a mains device or an electrical meter stay out of the 24 V panel supply, unless its `spec` says 24 V |
| `register` | On a `COMM` point: its register, object or topic, from the maker's list |
| `data_type`, `scale`, `byte_order` | On a `COMM` point: from the maker's list, such as `FLOAT32`, `0.1` and `high word first` |
| `alarm` | On a point: `{"low": 1.5, "high": 6, "delay_s": 60, "priority": "high"}`. Only limits that the client or a datasheet gave |
| `phase` | On a device: the project phase as a whole number, 1 for the first |
| `id` | On a finding or gap: a fixed number such as `F-03`, so that it stays the same in the next revision |
| `leads_to` | On a finding: tags of the items, or ids of the decisions, that answer it |
| `evidence_items` | On a finding, or on an option of a decision: what proves it, piece by piece. See below |
| `history_days`, `buffer_hours` | In `design`: how long history is kept, and how long a gateway must store readings when the link is down, when the client has agreed it |
| `poll_seconds` | In `design`: seconds between two readings sent to the platform, when the client has agreed it |
| `engineering` | On an asset: numbers for calculations. See the list below |
| `value_sources` | Which file and place a value came from. See below |
| `water_demand_m3_day`, `operating_days`, `target_power_factor`, `floor_area_m2` | In `design`: figures for the calculations, only from the client, a bill or a standard that someone named |
| `protocol` on a panel | Every protocol that the panel can read, with commas between them. Only what its label or manual says |

`decisions[]` keeps the reason for each choice. `based_on` lists finding ids, gap ids or tags. `results_in` lists the tags that the choice brings. A criterion is `{"name": "Running cost", "weight": 3, "needed": "what the site requires"}`. An option is `{"name", "description", "gains", "limits", "evidence", "scores": {"Running cost": 4}, "values": {"Running cost": "2 batteries in 10 years"}, "cost", "cost_source"}`. Scores run from 1 (poor) to 5 (good). `scores` and `weight` come only from a person. A score that Claude proposes goes into `suggested_scores`, needs `evidence`, and never decides alone. A `cost` needs a `cost_source`, and a decided question needs `decided_by`.

`evidence_items` is a list such as `[{"kind": "measured", "what": "Level fell 40 mm in 6 h", "source": "Night test sheet", "date": "2026-01-16", "checked": true}]`. `kind` is `measured`, `bill`, `document`, `nameplate`, `photo`, `seen`, `stated`, `published` or `assumed`. `source` names the file, record or person, and is needed except for `seen` and `assumed`. For `published` it is a link. `checked` is `true` only when a person confirmed it. The list is for your own team and stays out of client documents. The sentence for the client stays in `evidence`.

`cable` is `{"type": "2-core shielded 1.0 mm²", "length_m": 35, "existing": false}`. Use the measured route length, not the straight line. For a daisy-chained bus, give each device only the length from the previous device.

`polygon` is a list of at least three `[x, y]` corners in site coordinates, in order around the room. When present, it is used instead of `x`, `y`, `length_m` and `width_m`.

A `high` finding counts as urgent, to act on now, with or without the project. Set `urgent` to `false` when it only blocks the design, such as a disputed breaker rating.

`monitor` is the client's decision about an asset. `true` means it should be connected to the twin. `false` means it is only recorded, because the client doesn't need it or it must not be connected. Leave it out when nobody has decided. No skill may add sensors, signals or cost for an asset marked `false`.

`serial` on an asset or device is the serial number as printed. `photo_values` on an asset or device says which of its values were read from a photo, such as `{"model": {"photo": "work/copies/IMG_1.jpg", "confidence": "medium", "checked": false}}`. `confidence` is `high` or `medium`; a value read with less confidence stays out of the survey and is listed in `gaps`. `checked` is `true` only when a person confirmed the value. Both fields are for your own team.

`value_sources` does the same for values read from documents: `{"make": {"file": "list.xlsx", "place": "Pumps row 4", "method": "table", "confidence": "high", "checked": false, "as_written": "..."}}`. `method` is `text`, `table`, `cad`, `drawing` or `handwritten`. A value inside `engineering` is named `engineering.flow_m3h`. It is for your own team too, and stays out of client documents.

`engineering` holds numbers only, each with the unit in its name. Leave out what nobody measured or printed.

| For | Fields |
|---|---|
| Pump, as measured | `flow_m3h`, `head_m` (total head: discharge minus suction), `input_kw` (electrical, from a meter), `hours_per_day`, `needed_hours_per_day`, `required_head_m` |
| Pump, from the plate | `rated_flow_m3h`, `rated_head_m`, `motor_kw`, `pump_efficiency_percent`, `motor_efficiency_percent` |
| Tank | `inside_length_m`, `inside_width_m` or `inside_diameter_m` (upright tank), `water_depth_m` (floor to overflow), `low_level_m` (lowest usable level), `volume_m3` (as stated), `fire_reserve_m3`, `daily_use_m3`, and for a night test with inlet and outlets closed `level_drop_m`, `level_drop_hours` |
| Pipe | `flow_m3h`, `inside_diameter_mm`, `pipe_length_m`, `roughness_c` (Hazen-Williams C) |
| Electrical | `volts` (between lines when three phase), `amps`, `power_factor`, `input_kw`, `rated_kva`, `hours_per_day` |
| Chiller or cooling coil | `flow_m3h` (of the water), `supply_c`, `return_c`, `input_kw`, `rated_cooling_kw`, `rated_cop` |
| Liquid other than water | `density_kg_m3`, `specific_heat_kj_kgk` |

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
