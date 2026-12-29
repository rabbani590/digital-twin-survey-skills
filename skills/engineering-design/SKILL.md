---
name: engineering-design
description: Write the engineering design documents of a BMS, IoT, energy, water or digital twin project from a site survey - detailed engineering design (DED), functional design specification (FDS), integration specification with protocol and point mapping (BACnet, Modbus, OPC UA, MQTT, LoRaWAN) and edge-to-cloud design, risk register, gap analysis of existing against proposed, traceability from finding to decision to item, and a comparison of solution or equipment options with phases. Use when someone asks for any of these after a survey.
---

# Engineering design

Turns `survey.json` into five documents that agree with the IO summary, the BOM and the drawings, because they read the same data and the same calculations.

| File | For | Holds |
|---|---|---|
| `detailed-engineering-design.docx` | Client, after review | Basis of design, drawings, devices, panels, networks, cables, control, release checks, signatures |
| `functional-design-specification.docx` | Client, after review | Numbered functions, alarms, control rules, behaviour when something fails, how each is tested |
| `integration-specification.xlsx` | Client, after review | Interfaces, devices, one mapping sheet for each protocol in use, platform names, data volume, rules for security and lost links |
| `risk-gap-traceability.xlsx` | Own team | Risks, existing against proposed, why each item is in the design, what happens with each finding, open points |
| `solution-options.docx` | Own team | Options with scores, recommendation, phases without dates |

## Steps

1. **Get `survey.json`** with points. Use the existing file, or convert the notes with [references/survey-format.md](references/survey-format.md) and add points with the io-summary skill.
2. **Find the open choices.**

   ```bash
   python3 <skill folder>/scripts/design_documents.py survey.json --start-decisions decisions.json
   ```

   Read the questions, add those that the client raised, and remove those that do not matter. Ask the user once, in one short list, for the criteria, their weights and the scores. Then copy the list into `decisions` of `survey.json`. The rules are in [references/design-rules.md](references/design-rules.md).
3. **Record the reasons.** For each finding that led to an item, fill `leads_to`. Give findings and gaps an `id` before the first issue, so that the numbers stay the same later.
4. **Fill the mapping** from documents that you have: `register`, `data_type`, `scale` and `byte_order` on points, `address` on devices. Use [references/protocol-notes.md](references/protocol-notes.md). Leave the rest open.
5. **Make the documents.**

   ```bash
   python3 <skill folder>/scripts/design_documents.py survey.json design
   ```

   `--only ded,fds` makes some of them. `--pdf` also saves the Word files as PDF, which needs LibreOffice. `--calculations calculations.json` adds the results of the engineering-calculations skill.
6. **Read them as the engineer would.** Correct `survey.json` and run again. Do not correct numbers in Word or Excel.
7. **Report** the open release checks first, then the high risks, the items without a recorded reason, and the questions without a decision.

## Rules

- The design stays a draft until a qualified engineer signs it. Never remove the draft mark, and never call it approved.
- Never invent a register, object, address, load, alarm limit, control rule or cost. An open cell is a correct answer.
- Weights and scores come from people. Put your own proposal in `suggested_scores`, with evidence. It never makes a recommendation.
- Risk ratings in yellow are proposals for the risk review. Say so when you report them.
- "Same tag. To confirm" in the traceability sheet is only a match by name, not a reason.
- Life-safety equipment is only read. Commands on it are left out, and the script names them.
- The 3D page has no live connection. Never describe it as part of the data path.
- Name standards only as something to check. The detailed design takes them from [references/indian-standards.json](references/indian-standards.json). Never write that the design meets one.
- Write no password, join key or certificate in any file.
- To check the register mapping on real devices, use the `protocol-test` skill. For the security of the control network, use `ot-security`.
- The technical specification, implementation plan, FAT, SAT and handover documents have their own skills. Refer to them, and do not repeat them.

Needs Python 3.9 or later, `python-docx`, `openpyxl` and `pillow`.
