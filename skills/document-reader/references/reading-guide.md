# Reading guide

## Every document

- Note the title, number, revision and date. An old revision explains many conflicts.
- Look at totals. If the rows do not add up to the stated total, add a `gap`.
- One item can have two names, such as "Booster 1" in a report and "P-03" on a drawing. Match them only when something else agrees: place, rating or serial number. Otherwise ask.
- A range ("3 to 4 pumps"), "approx." or "as required" is not a number. Put it in `notes` and add a `gap`.

## Signs that get lost

- A raised character may drop to the line or go missing. "80 M / HOUR 3" is 80 m³/hour, and "650C" in a process note is often 65 °C. Look at the page, use what the picture shows with method `drawing`, and name the doubt in `unclear`.
- `Ø`, `±`, `°` and `μ` are often replaced by other characters.
- 4", 4' and 4 are different. A comma can be a decimal sign or a separator: 1,250 and 1,25.

## Single line diagram

- For each feeder: name, breaker rating, cable size, load, and whether a meter is drawn.
- Which board feeds which: `fed_by`.
- Transformer and generator ratings, bus couplers, and the normal position of each switch.
- Add up the feeders of each section and compare them with the section total, if it is given.

## P&ID and flow diagram

- Follow each line from source to end, and write each tank, pump, valve and instrument in that order. An arrow shows the direction; a crossing without a dot is no connection.
- Instrument letters: first letter is the value (F flow, P pressure, T temperature, L level, A analysis), the next ones what it does (I shows, T sends, C controls, S switches, A alarms). FT-101 sends a flow, and FI-101 only shows it.
- A circle alone is an instrument in the field. A line through it means it is on a panel.
- Line numbers often hold the pipe size and the medium.

## Floor plan

- Room name, floor, written length and width, and level.
- Compare the written dimensions with the drawn shape. A room drawn twice as long as wide but marked 5 x 5 has a wrong number.
- Copied dimension text is common. In a DXF, the dimension table shows where the typed number differs from the drawn length.

## DXF

- Look at the picture and at the layer list first. Offices name layers in their own way.
- `cad-block-count` counts symbols in the whole drawing. The legend holds each symbol once more, and hidden or old layers may hold copies. Compare the count with the picture before you use it.
- `cad-rooms` lists closed outlines with text inside. It misses rooms drawn with loose lines, and it can list a machine or a title box. Take over only real rooms, with `--only`.
- A drawing without a unit: compare one known dimension, such as a door of about 0.9 m, and run again with `--units mm`.
- Coordinates may start far from zero. Subtract the same corner from all of them before the 3D page.
- Parts in other files (external references) are named in a `NOTE`. Ask for them.

## Handwritten notes

- Read the whole page first, then line by line. Read each number a second time without looking at the first answer.
- Often confused: 1 and 7, 4 and 9, 0 and 6, 5 and S, 3 and 8, a decimal point and a stain.
- Crossed-out text is not valid. Text in the margin may belong to another line: follow the arrow.
- Expand short forms only when the meaning is sure: OHT overhead tank, UGT underground tank, STP sewage treatment plant, DG diesel generator, nos number, w/o without. Name the original in `quote`.
- Check numbers against each other. Kilowatts, volts and amps on one line must fit.

## Bills

- Period from and to, quantity, unit, cost, and the meter number. One row in `consumption` for each bill.
- Electricity: also maximum demand, contract demand and power factor. Put these in the notes of the main board.
- An estimated reading is not a reading. Say so in the name of the row.
