---
name: company-setup
description: Save a company's own details once, so that every site survey report, IO summary, BOM, 3D page and solution document uses them - logo, company name, document numbering, colour, font, footer text, preferred makes, spare percentage, controller sizes and accessories. Use when someone wants to set up or change their company details, branding, letterhead, document number format, preferred brands or standard settings for survey documents.
---

# Company setup

Makes one file, `company-profile.json`, that the other survey skills read. Ask once, save the file, and reuse it for every project.

## Steps

1. **Look for an existing file** beside the user's survey, among the files they gave you, or at `~/.claude/company-profile.json`. Change that one and keep every setting that the user didn't mention.
2. **Ask once, in one short list**, for what the user wants to set. Everything is optional:
   - company name, logo file (PNG or JPG), main colour, font
   - how they number documents, with an example
   - footer text, such as "Confidential", and a contact line
   - preferred makes, usual spare percentage, cable wastage, drum length, controller or module sizes
   If they gave you one of their own documents, read these from it and ask them to confirm.
3. **Write the file.** Start from [assets/company-profile.template.json](assets/company-profile.template.json) and delete what is not used. Put the logo beside it.
4. **Check it and make a sample page.**

   ```bash
   python3 <skill folder>/scripts/check_profile.py company-profile.json --sample sample.docx
   ```

   Fix each `ERROR`. Open the sample, look at it, and show it to the user.
5. **Hand over the file and the logo together,** and say where to keep them:
   - In Claude Code: copy both to `~/.claude/` and they apply to every project. A file beside a survey is used instead of that one.
   - In the Claude apps: add both to the project's files, or attach them with each survey. Nothing is remembered between chats otherwise.

## Settings

The `document` part controls the look:

| Setting | Meaning |
|---|---|
| `company` | Name in the header |
| `logo` | File name of a PNG or JPG, relative to the settings file. Under 500 KB for the 3D page |
| `number` | Fixed text with parts that change: `{project}`, `{type}`, `{site}`, `{client}`, `{revision}`, `{date}`, `{year}`. Example: `ABC-{project}-{type}-{revision}` |
| `type_codes` | Your code for each `{type}`: `report` (SSR), `checklist` (CHK), `io` (IO), `bom` (BOM), `3d` (3D), `solution` (SOL), `changes` (CHG), `architecture` (ARC), `specification` (SPC), `plan` (IMP), `ded` (DED), `fds` (FDS), `integration` (INT), `risk` (RSK), `options` (OPT), `installation` (INS), `tests` (TPR), `record` (TST), `commissioning` (TCR), `handover` (HOR), `manual` (OMM), `asbuilt` (ABD), `hours` (HRS), `security` (SEC), `protocol` (PTC) |
| `colour` | Heading colour, such as `#1F5A3D`. Choose a dark one, because Excel headings carry white text |
| `font` | A font that the reader's computer has, such as Arial or Calibri |
| `confidentiality`, `contact` | Footer text |

`{project}` and `{revision}` come from `project.number` and `project.revision` in `survey.json`. When a part is missing, the number is left out with a warning, so a half number never goes to a client.

The rest of the file controls quantities and makes, and is described in section 7 of the BOM skill's `bom-rules.md`. `spare_percent` and `module_channels` also apply to the IO summary. A value in the survey always wins over the company's.

Excel files carry the header and footer as text when printed, without the logo.

## Rules

- Never invent a make, rate, number format or contact. Leave out what the user has not given.
- The file can hold the company's own rates and hours. Treat it as private, and do not put it in a public place.
- Use only a logo that belongs to the user's company or that they may use.
