---
name: photo-reader
description: Read a folder of site photos and nameplates and turn them into an equipment list with make, model, rating and meter readings, marking everything that is not clearly readable. Use when someone gives site survey photos, nameplate pictures, panel or meter photos and wants an equipment list, asset register, or wants the photos added to a site survey.
---

# Photo and nameplate reader

Turns photos into rows of an equipment list and into `survey.json`. You read the photos. The scripts prepare them, keep the list, and merge it without overwriting anything.

## Steps

1. **Prepare the photos.**

   ```bash
   python3 <skill folder>/scripts/photo_sheet.py photos/ work/
   ```

   This makes upright copies without position data, numbered contact sheets, and `work/photos.csv` with one row for each photo. `LOOK` lines name photos that are dark, small, blurred or nearly the same as another one.
2. **Look at the contact sheets** to see what belongs together: a wide photo is often followed by its nameplate.
3. **Open every copy that shows a nameplate, meter, panel or fault,** one at a time, at full size. A contact sheet is too small for reading. Fill its row:

   | Column | Write |
   |---|---|
   | `shows` | `nameplate`, `equipment`, `meter`, `panel`, `room`, `finding`, or `skip` for a useless photo |
   | `tag` | The tag on the label or in the survey. Give all photos of one machine the same tag. Leave it empty only for a single photo without a known tag |
   | `name`, `type`, `system`, `zone` | Plain words. `system` is `electrical`, `water`, `hvac`, `air_quality` or `other` |
   | `make`, `model`, `rating` | Exactly as printed, with units |
   | `reading`, `display` | The value shown with its unit, and `working`, `dead` or `fault` |
   | `unclear` | Each part that cannot be read, such as "model: last two digits, 8 or B" |
   | `finding` | A visible fault: leak, rust, open panel, missing cover, blocked valve |
   | `private` | `yes` when the photo shows a person, a screen with personal data, a password or a device key. The facts are used, but the photo is not attached |

   Use a script or the file tools to write the CSV, so that commas and quotes stay correct.
4. **Merge.**

   ```bash
   python3 <skill folder>/scripts/photos_to_survey.py work/photos.csv survey-new.json [--survey survey.json] [--list equipment.xlsx]
   ```

   Only blanks are filled. When a photo and the survey differ, both values go into `gaps`.
5. **Report**: how many items, which values were not readable, which photos to take again, and any fault that is dangerous. Give the list, and offer the survey report as the next step.

## Reading rules

- Write only what you can see. A digit you are not sure of goes in `unclear`, not in `model`. Never complete a model number from memory.
- Characters that are often confused: 0 and O, 1 and I, 5 and S, 8 and B, 2 and Z. When it matters, zoom in: crop that part of the original photo and enlarge it.
- Check a rating against itself. For three phases, kW is about 1.73 x volts x amps x power factor / 1000. A large difference means a digit was misread.
- A nameplate may list several duties or voltages. Write the one that is marked or connected. If nothing shows which, put all of them in `unclear`.
- The rating plate of a motor is not the rating of the pump or fan it drives. Say which one you read.
- A dead display is not proof of a broken meter. The supply may be off.
- Take the time from the photo, not its date as the date of the visit: camera clocks are often wrong.
- An open panel, bare wires, a leak near electricity, or a dead medical gas alarm is a `finding`. Raise its priority to `high` in the survey and tell the user at once.
- iPhone photos in HEIC format need the `pillow-heif` package, or an export as JPG.
