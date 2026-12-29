---
name: final-check
description: Check finished Word, Excel, PDF and HTML documents before they go to a client - numbers that differ between files, wrong client or site names, #REF! errors, hidden sheets, cost words, tracked changes, leftover AI or template text, passwords and revision mix-ups. Use when someone asks to check, review, proofread or verify a report, BOM, proposal or document set before sending it, or asks whether files are ready to send.
---

# Final check

Finds the mistakes that embarrass a company after sending. It works on any documents, not only those made by the other survey skills. It changes nothing.

## Steps

1. **Collect the files** that will be sent, in one folder. Ask for two things if they are not clear: who receives them, and which other client or site names must not appear. Old reports used as a template are the usual source of a wrong name.
2. **Run the check.**

   ```bash
   python3 <skill folder>/scripts/final_check.py FOLDER --client --expect "Site name" --not "Previous client" [--survey survey.json] [--report final-check.md]
   ```

   - `--client` is for files that go to a client. Leave it out for internal files.
   - Repeat `--expect` and `--not` for more names.
   - `--survey` compares tags and totals with the survey file.
3. **Read the documents yourself.** The script cannot judge these:
   - The summary says the same as the tables, and every total adds up.
   - Each photo shows what its caption says, with no people, screens, or name of another site.
   - Every diagram agrees with its table: tags, counts, sizes and flow direction.
   - Units and quantities make sense: a pump of 500 kW in a small clinic, or a DN300 pipe to a washbasin.
   - Nothing is promised that the scope does not include, and no law or standard is said to be met without proof. The script flags such claims and replaced Indian editions that are in [references/indian-standards.json](references/indian-standards.json). It cannot see every wording, and the list has a check date.
   - Names of people, phone numbers and prices are there only on purpose.
4. **Report** in this order: what must be fixed before sending, what differs between files with both values, and what is only a remark. Say which files you could not read.
5. **Offer to fix.** When the documents came from `survey.json`, correct that file and make the set again. For other files, ask which value is right before you change anything.

## What the results mean

| Word | Meaning |
|---|---|
| STOP | Do not send: an error cell, another client's name, a password, tracked changes, a hidden sheet or cost word in a client file |
| CHECK | A person must decide, such as two pipe sizes for one tag |
| NOTE | For information |

"No problem found" means only that this check found none. It is not an engineering review. Say so.

It compares pipe size, current, power, capacity and volume where one line describes one tag. Two values in one line are skipped, because they are usually a range. Scanned PDFs have no text, so look at them by eye. PDF reading needs `pdftotext`.

Never repeat a password in your answer. Say only where it is.
