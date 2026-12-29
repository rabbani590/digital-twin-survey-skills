---
name: digital-twin-3d
description: Build a self-contained HTML page with an interactive 3D view of a surveyed building, its equipment, sensors and meters, from site survey data. Use for a 3D digital twin page, 3D site model or 3D view of a hospital, factory or real estate survey covering water, electrical, HVAC or air quality.
---

# 3D digital twin page

Turns `survey.json` into one HTML file that opens in any modern browser, works offline and can be sent with the site survey report. It needs Python 3 and nothing else.

The page is a visual index of the survey: simple room blocks, equipment boxes and sensor markers. It is not a CAD or BIM model, and it shows no live data. Say this if the user seems to expect either.

## Steps

1. **Get `survey.json`.** Use the file made by the `site-survey-report` skill if there is one. Otherwise build it from the user's notes, drawings or spreadsheets, following [references/survey-format.md](references/survey-format.md).
2. **Add what the 3D view needs**, as far as the source shows it:
   - floors, with elevation and height
   - rooms (`zones`), with corner position and size
   - assets, panels and devices, each with a `zone`, and with `x`, `y`, `z` and `size_m` where known
   - `fed_by`, which draws the supply links

   A dimensioned floor plan is the best source. Pick one corner of the site as 0,0 and measure every floor from it. For assets, `x` and `y` are the centre and `z` is the base.
3. **Build the page.**

   ```bash
   python3 <skill folder>/scripts/build_3d_page.py survey.json -o digital-twin-3d.html
   ```

   Fix each `ERROR` in `survey.json`. The script also prints which items are approximate and which are not drawn.
4. **Check the page.** Open it in a browser if you have one. Look at every floor, compare the room layout with the plan, and click a few items. If you can't open it, tell the user that you haven't seen it.
5. **Hand over** the HTML file. Name the items with approximate positions and the measurements that would fix them.

## Missing data

Never invent a coordinate, size or reading to make the page look complete. Leave the field out. The script then does this:

| Missing | What the page shows |
|---|---|
| Position of an item | Placed inside its room, or beside its equipment, with a dashed outline |
| Size of equipment | A typical size for its type, with a dashed outline |
| Position or size of a room | A 6 x 5 m room, or one beside the known rooms |
| Floor height or elevation | 3.5 m high, stacked on the floor below |
| Any link to a room | Listed on the page but not drawn |

Each case appears under "Survey gaps and assumptions" on the page. That list also flags overlapping rooms and items placed outside their room, which usually mean a typing mistake or mixed units.

## What the reader can do on the page

- Choose a floor, spread the floors apart, and switch systems on or off
- Tell existing devices (balls) from new ones (diamonds) and unconfirmed ones (pyramids)
- Search by tag, name or room, and click an item for its details, signals, findings and connections
- Save the current view, with its labels, as a PNG for the report

Floors start slightly apart so that lower floors are visible. Set the slider to zero for true heights.

## Limits

- Rooms are rectangles. Split an L-shaped room into two zones.
- Supply links show what feeds what, not the real pipe or cable route.
- The outline of each floor is drawn around its rooms. Separate buildings need separate floor entries.

## Before sharing

All survey text is inside the HTML file, including client name, surveyor, notes and gaps. For wider sharing, build the page from a copy of `survey.json` with private details removed.

## Changing the page

Layout and colours are in `assets/viewer.template.html`. System names, colours and default sizes are at the top of `scripts/build_3d_page.py`. `assets/three.bundle.min.js` is Three.js 0.188.0 (MIT, see `assets/three-LICENSE.txt`); [references/rebuild-three.md](references/rebuild-three.md) says how to rebuild it.
