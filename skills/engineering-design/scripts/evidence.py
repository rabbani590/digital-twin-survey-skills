"""How well a recommendation is supported. Standard library only.

The master copy is shared/evidence.py. The score says how good the proof is, never how good the idea is, and it never picks an option.
Points, weights and limits are working values of this pack without a published source.
"""
KINDS = {"measured": (4, "Measured on site"), "bill": (4, "Bill or meter record"), "nameplate": (3, "Nameplate"), "document": (3, "Document or drawing"), "photo": (3, "Photo"),
         "seen": (2, "Seen on site"), "stated": (2, "Stated by a person"), "published": (2, "Published figure, not from this site"), "assumed": (1, "Assumption")}
FREE_TEXT = (1, "Free text, kind of evidence not recorded")
STRONG, FAIR, WEAK_LIMIT = 75, 50, 49  # percent


def grade(item):
    """(points 0 to 4, why) for one entry of 'evidence_items'. A person's check adds one point, but never turns an assumption or a study into a site fact."""
    points, why = KINDS[item["kind"]]
    if item.get("checked") and item["kind"] not in ("assumed", "published") and points < 4:
        points, why = points + 1, f"{why}, checked by a person"
    text = ", ".join(str(item[k]) for k in ("what", "source", "date") if item.get(k))
    return points, f"{why}: {text}" if text else why


def row(what, points, found, weight, needed=False, raise_by=""):
    return {"what": what, "points": points, "found": found, "weight": weight, "needed": needed, "raise_by": raise_by if points < 4 else ""}


def main_proof(what, holder):
    """The strongest piece of evidence, and the next one from another source."""
    graded = sorted(((*grade(i), i) for i in holder.get("evidence_items") or []), key=lambda g: -g[0])
    if not any(i.get("kind") == "photo" for _, _, i in graded):
        graded += [(*grade(i), i) for p in (holder.get("photos") or [])[:1] for i in [{"kind": "photo", "source": p["file"]}]]
        graded.sort(key=lambda g: -g[0])
    if not graded and str(holder.get("evidence") or "").strip():
        graded = [(*FREE_TEXT, {"source": None})]
        graded[0] = (1, f"{FREE_TEXT[1]}: {holder['evidence']}", {"kind": "", "source": None})
    if not graded:
        return [row(what, 0, "None recorded", 3, True, "Record what shows it in 'evidence_items', with kind and source"), row("A second, separate source", 0, "None", 1)]
    first = graded[0]
    other = next((g for g in graded[1:] if (g[2].get("kind"), g[2].get("source")) != (first[2].get("kind"), first[2].get("source")) and g[2].get("kind") != "assumed"), None)
    return [row(what, first[0], first[1], 3, True, "Measure it, or let a person confirm it" if first[0] > 1 else "Record the kind and the source in 'evidence_items', or measure it"),
            row("A second, separate source", other[0] if other else 0, other[1] if other else "None", 1, False, "Add a source of another kind, such as a photo beside a reading")]


def option(o, criteria):
    """The evidence rows of one option of a decision."""
    names, values = [c["name"] for c in criteria], o.get("values") or {}
    have = [n for n in names if values.get(n) not in (None, "")]
    lacking = [n for n in names if n not in have]
    rows = main_proof("What shows that it suits this site", o)
    rows.append(row("A fact for each criterion", 4 * len(have) // len(names) if names else 0, f"{len(have)} of {len(names)} criteria" if names else "No criteria", 2, False, f"Fill 'values' for {', '.join(lacking)}" if lacking else "Name the criteria"))
    rows.append(row("Cost with its source", 3 if o.get("cost") is not None and o.get("cost_source") else 0, str(o.get("cost_source") or "No cost"), 1, False, "Get a quotation" if o.get("cost") is None else "Let a person confirm the quotation"))
    return rows


def score(rows):
    """(percent or None, band, reason). None when needed evidence is missing. An assumption in needed evidence keeps the score below Fair."""
    lost = [r["what"] for r in rows if r["needed"] and r["points"] == 0]
    if lost or not rows:
        return None, "Blocked", f"Missing: {'; '.join(lost)}" if lost else "No evidence rows"
    value = 100 * sum(r["points"] * r["weight"] for r in rows) / (4 * sum(r["weight"] for r in rows))
    thin = [r["what"] for r in rows if r["needed"] and r["points"] == 1]
    why = ""
    if thin and value > WEAK_LIMIT:
        value, why = WEAK_LIMIT, f"Held at {WEAK_LIMIT} because of: {'; '.join(thin)}"
    return round(value), "Strong" if value >= STRONG else "Fair" if value >= FAIR else "Weak", why
