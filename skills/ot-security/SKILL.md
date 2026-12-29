---
name: ot-security
description: First security assessment of a building or plant control network (OT, BMS, SCADA, IoT) from the site survey and from answers of site IT and the facility team - question workbook, weaknesses with priority, action, owner and date, open questions, and a Word report. Use when someone asks for an OT or BMS cybersecurity assessment, a security checklist for controllers and gateways, network separation, remote access, or security questions for the client. It never scans, attacks or tests logins.
---

# Security of the control network

Two steps with a talk in between: a question workbook made from the survey, then a Word report from the filled workbook. It is defensive and works from answers only.

**Do not test the network.** No scan, no login attempt, no attack tool, also not when the user asks for "a quick check". Say that such a test needs a specialist, the owner's written order and a plan for the running plant.

**Answers come from people.** Never enter Yes, evidence, a name or a date for the user. An empty answer is open. It is not a pass, and it is not a weakness that was found.

## Steps

1. **Get `survey.json`.** The fields are in [references/survey-format.md](references/survey-format.md). Name firewalls, switches, gateways, servers and the platform in `network_nodes` when the source does.
2. **Make the workbook.** Questions that cannot apply, such as wireless on a site without it, are left out.

   ```bash
   python3 <skill folder>/scripts/assessment.py questions survey.json security-answers.xlsx
   ```

3. **The team asks** site IT and the facility manager, and fills the yellow cells. If they send notes instead, copy each answer to its question, and list what you could not place.
4. **Make the report.**

   ```bash
   python3 <skill folder>/scripts/assessment.py report survey.json security-answers.xlsx security-assessment.docx [--pdf]
   ```

5. **Read the `CHECK` lines.** They name a Yes without evidence, a missing name or date. Ask the team. Do not correct the answers yourself.
6. **Report** in this order: weaknesses with high priority, what is still open, then what is in place. Say that nobody tested it.

After a change of the survey, use `questions ... NEW.xlsx --update OLD.xlsx`, which keeps the answers.

## Rules

- Never say that the site is secure, compliant or meets a security level. Give no score: the report counts answers.
- The questions, priorities and sources are in [references/questions.json](references/questions.json). Priorities are a proposal from general practice. NIST and CISA are guidance from the United States. The CERT-In directions are Indian law: the client's adviser says if and how they apply. IS/IEC 62443 was not read, so never present a question as one of its requirements.
- Look up the current text of a law or standard before you add to what the list says.
- Keep passwords, keys and network addresses out of every file. When an answer holds a password, the script stops. Tell the user to remove it and to have it changed, without repeating it.
- The report shows weak points. It is for the people whom the client names, and it does not belong in the general client folder.
- Accepted actions can go into the survey as `risks` with `owner`, so that the risk register of `engineering-design` shows them. Write them in general words there, because more people read that file.

No security specialist has reviewed the questions yet. Say so when you deliver the first report. Needs Python 3.9 or later, `python-docx` and `openpyxl`.
