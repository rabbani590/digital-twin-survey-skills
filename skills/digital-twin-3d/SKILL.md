---
name: digital-twin-3d
description: Build a self-contained HTML page with an interactive 3D view of a surveyed building, its equipment, sensors and meters, from site survey data. Use for a 3D digital twin page, 3D site model or 3D view of a hospital, factory or real estate survey covering water, electrical, HVAC or air quality.
---

# 3D digital twin page

Turns `survey.json` into one HTML file that opens in any modern browser, works offline and can be sent with the site survey report. It needs Python 3 and nothing else.

The page is a visual index of the survey: room outlines, recognisable equipment shapes and sensor markers. It is not a CAD or BIM model.

**No live data, for any protocol.** The page shows survey data and readings loaded from a file, and nothing else. Don't add or promise a connection by MQTT, BACnet, Modbus, OPC UA or anything else. A protocol may appear as a survey fact, such as what a meter supports. If someone asks for a live view, say that this page doesn't do it, and that live values belong in the BMS or dashboard.

## Steps

1. **Get `survey.json`.** Use the file made by the `site-survey-report` skill if there is one. Otherwise build it from the user's notes, drawings or spreadsheets, following [references/survey-format.md](references/survey-format.md).
2. **Add what the 3D view needs**, as far as the source shows it:
   - floors, with elevation and height, `building` when there are several, and `mezzanine_of` for a mezzanine
   - rooms (`zones`), with corner position and size, or a `polygon` of corners for a room that is not a rectangle
   - assets, panels and devices, each with a `zone`, and with `x`, `y`, `z` and `size_m` where known
   - `fed_by`, which draws the supply links

   A dimensioned floor plan is the best source. Pick one corner of the site as 0,0 and measure every floor from it. For assets, `x` and `y` are the centre and `z` is the base.
3. **Build the page.**

   ```bash
   python3 <skill folder>/scripts/build_3d_page.py survey.json -o digital-twin-3d.html
   ```

   Fix each `ERROR` in `survey.json`. The script also prints which items are approximate and which are not drawn.
   To show measured values, add `--readings readings.csv`. See "Readings" below.
4. **Check the page.** Open it in a browser if you have one. Look at every floor, compare the room layout with the plan, and click a few items. If you can't open it, tell the user that you haven't seen it.
5. **Hand over** the HTML file. Name the items with approximate positions and the measurements that would fix them.

## Readings

Readings are optional and come from a file, such as a BMS, logger or meter export. The page labels them "Loaded readings, not live". Never describe them as live or real-time.

The CSV needs a header row with `tag` and `value`. `time` and `unit` are optional:

```
tag,value,time,unit
PT-01.P,4.2,2026-01-16T10:00,bar
```

- `tag` is the tag of a signal in `points`, not of the device. The script lists tags it doesn't know. Fix those with the user, and don't guess a match.
- Repeat a tag to give it a history. When every row has a time such as `2026-01-16T10:00`, the page gets a slider that shows the values as they were at any time in the file. With other date styles the values stay in file order and there is no slider.
- A time without a zone is shown as written. Don't mix times with and without a zone in one file.
- A value is marked old when its signal stopped more than five of its usual intervals before the time shown. A signal with one value is old as soon as the file holds a later time.
- A value outside the signal's `range` is marked. It usually means a sensor, wiring or scaling fault. It is not an alarm limit.
- The limit is 50,000 rows. For more, ask for a shorter period or a longer interval.
- If a device marked `new` has readings, it has been installed since the survey. Ask the user before changing its status.

The reader can also load a newer CSV with the button on the page. That file stays on their computer and isn't saved into the page.

## Colour views

"Colour by" changes what the colours mean. Each view has a legend with counts, and clearing a line hides those items. Every colour comes from a survey field or a loaded file:

| View | From |
|---|---|
| Project status | `status`, `scope`, `action` and `replaces` of devices and panels. Surveyed equipment is grey, because the survey has no such status for it |
| Condition | `condition` of equipment |
| Findings | The most serious finding whose `location` names the tag |
| Monitoring | Whether a device names the equipment in `asset`, and `monitor: false`. It says nothing about whether data arrives |
| Loaded readings | The loaded file: inside or outside the sensor range, old, or no value |

Fill in these fields when the source gives them. Don't set a condition or status to make a view look complete.

## Missing data

Never invent a coordinate, size or reading to make the page look complete. Leave the field out. The script then does this:

| Missing | What the page shows |
|---|---|
| Position of an item | Placed inside its room with a dashed outline: cabinets and room sensors at a wall, like equipment in a row, other devices beside their equipment |
| Size of equipment | A typical size for its type, with a dashed outline |
| Known type of equipment | A plain box. Set `type` to a common word such as pump, ahu, chiller, tank or panel to get its shape |
| Position or size of a room | A room with a dashed outline beside the measured rooms, 6 x 5 m if the size is missing too |
| Every room on a floor | The outline of the nearest measured floor, dashed |
| Floor height or elevation | 3.5 m high, stacked on the floor below |
| Place of a building on the site | Beside the other buildings, each starting at ground level |
| Any link to a room | Listed on the page but not drawn |

Each case appears under "Survey gaps and assumptions" on the page. That list also flags overlapping rooms, items placed outside their room, measured equipment that overlaps or is taller than its floor, rooms too full for their equipment, and rooms whose written size differs from the drawn shape, which usually mean a typing mistake or mixed units.

## What the reader can do on the page

- Choose a building or a floor, spread the floors apart, and switch systems on or off
- Tell existing devices (balls) from new ones (diamonds) and unconfirmed ones (pyramids)
- Colour the model by system, project status, condition, findings, monitoring or loaded readings
- Load readings, move through their history, and see a chart of each signal
- Search by tag, name or room, and click an item for its details, signals, findings and connections
- Save the current view, with its labels, legend and "not live" note, as a PNG for the report
- Open the page at one item by adding its tag to the address, such as `digital-twin-3d.html#P-01`

Floors start slightly apart so that lower floors are visible. Set the slider to zero for true heights.

## Limits

- Walls are straight. Follow a curved wall with several short sides.
- Equipment shapes are generic and don't show the real make, or which side the doors are on. Only the overall size comes from the survey.
- Supply links show what feeds what, not the real pipe or cable route.
- The faint pad under each floor only frames its rooms. It is not the building outline. Separate buildings need separate floor entries.

## Before sharing

All survey text is inside the HTML file, including client name, surveyor, notes, gaps, photo names and any readings. For wider sharing, build the page from a copy of `survey.json` with private details removed.

## Changing the page

Layout and colours are in `assets/viewer.template.html`. System names, colours, equipment words and default sizes are at the top of `scripts/build_3d_page.py`. Run `python3 -m unittest discover -s tests` from the skill folder after a change. `assets/three.bundle.min.js` is Three.js 0.188.0 (MIT, see `assets/three-LICENSE.txt`); [references/rebuild-three.md](references/rebuild-three.md) says how to rebuild it.
