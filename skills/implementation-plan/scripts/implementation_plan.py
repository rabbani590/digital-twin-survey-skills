#!/usr/bin/env python3
"""Build a Word implementation plan from survey.json: tasks, order, durations, responsibilities and risks.

Usage: python3 implementation_plan.py survey.json --start plan-inputs.json
       python3 implementation_plan.py survey.json plan.docx --inputs plan-inputs.json [--pdf] [--profile company-profile.json]

--start writes the tasks that this survey needs, with empty durations. Run it again after the survey changes: it keeps what
people filled in. Durations are working days and never come from this script. Without them the plan shows the order and the
work content, and no dates. A task whose duration is marked "assumed" is shown as an assumption.
"""
import argparse
import datetime
import json
import math
import pathlib
import re
import sys

import engineering as en
import house_style
import pdf_out
import survey_common as sc
import word_common as wc

BASES = {"client": "Client", "contractor": "Contractor", "supplier": "Supplier", "own_team": "Own team", "assumed": "Assumption"}
PHASES = ("Prepare", "Design", "Procure", "Install", "Software", "Commission", "Hand over")
OPEN = "To be given"
MOST_AREAS = 12
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def count(n, word):
    return f"{n:g} {word}" + ("" if n == 1 else "s")


def scope(data):
    """The base scope, without equipment that the client does not want connected, replaced devices and calculated values."""
    data = sc.without_options(data)
    refused = {a["tag"] for a in data["assets"] if a.get("monitor") is False}
    old = sc.replaced(data)
    devices = [d for d in data["devices"] if d.get("asset") not in refused and d["tag"] not in old and not sc.not_a_device(d)]
    tags = {d["tag"] for d in devices}
    return {**data, "devices": devices, "points": [p for p in data["points"] if p["device"] in tags]}


def areas(data):
    """[(key, name, devices, panels)]: one for each building, or for each floor when there is only one building."""
    zones, floors = sc.index(data["zones"], "id"), sc.index(data["floors"], "id")
    floor = lambda x: floors.get(zones.get(x.get("zone"), {}).get("floor"), {})
    buildings = {f.get("building") for f in data["floors"] if f.get("building")}
    out = {}
    for kind, rows in (("devices", data["devices"]), ("panels", data["panels"])):
        for x in rows:
            if x.get("status") == "existing" and (kind == "panels" or not x.get("cable") or x["cable"].get("existing")):
                continue
            f = floor(x)
            name = (f.get("building") if len(buildings) > 1 else f.get("name") or f.get("id")) or "Place not recorded"
            out.setdefault(name, {"devices": [], "panels": []})[kind].append(x)
    names = [f.get("building") if len(buildings) > 1 else f.get("name") or f.get("id") for f in data["floors"]]
    order = [n for n in dict.fromkeys(names) if n in out] + [n for n in out if n not in names]
    if len(order) > MOST_AREAS:
        kept, rest = order[:MOST_AREAS - 1], order[MOST_AREAS - 1:]
        out["Other areas"] = {k: [x for n in rest for x in out[n][k]] for k in ("devices", "panels")}
        order = kept + ["Other areas"]
    keys, rows = set(), []
    for n in order:
        key = base = re.sub(r"[^a-z0-9]+", "-", str(n).lower()).strip("-") or "area"
        i = 2
        while key in keys:
            key, i = f"{base}-{i}", i + 1
        keys.add(key)
        rows.append((key, str(n), out[n]["devices"], out[n]["panels"]))
    return rows


def phases(data, base):
    """{device or panel tag: phase}, or {} when the survey gives no 'phase'. A device without one follows its priority. A panel comes with its first device."""
    given = lambda d: d["phase"] if isinstance(d.get("phase"), int) and not isinstance(d["phase"], bool) and d["phase"] > 0 else None
    if not any(given(d) for d in base["devices"]):
        return {}
    out = {d["tag"]: given(d) or {"medium": 2, "low": 3}.get(d.get("priority"), 1) for d in base["devices"]}
    for p in data["panels"]:
        out[p["tag"]] = min((out[d["tag"]] for d in base["devices"] if d.get("panel") == p["tag"]), default=1)
    return out


def tasks(data):
    """The tasks that this survey needs, in order: id, phase, name, what it covers, who, after."""
    base, assets, out = scope(data), sc.index(data["assets"]), []
    devices, points = base["devices"], base["points"]
    new = [d for d in devices if d.get("status") == "new"]
    undecided = [d for d in devices if d.get("status", "unknown") == "unknown"]
    panels = [p for p in data["panels"] if p.get("status") == "new"]
    hospital = data["project"].get("site_type") == "hospital"

    def add(id_, phase, name, content, who, after=()):
        known = {t["id"] for t in out}
        out.append({"id": id_, "phase": phase, "name": name, "content": content, "who": who, "after": [x for x in after if x in known]})
    urgent = [f for f in data["findings"] if f.get("priority") == "high" and f.get("urgent") is not False]
    if urgent:
        add("urgent", "Prepare", "Deal with the urgent findings", f"{count(len(urgent), 'urgent finding')}. Does not wait for this project", "Client")
    gaps = sc.group_gaps(data["gaps"])
    if gaps or undecided:
        add("open-points", "Prepare", "Close the open points of the survey", ", ".join(x for x in (count(len(gaps), "gap") if gaps else "", count(len(undecided), "device") + " without a decision" if undecided else "") if x), "Client and engineer")
    add("access", "Prepare", "Agree access, permits and shutdown times", count(len(data["project"].get("access_limits") or []), "site limit") + " recorded", "Client")
    add("baseline", "Prepare", "Agree the baseline for the savings", "Bills and readings before the change", "Client and engineer")
    lost = [d["tag"] for d in en.connected(base) if d.get("status") == "new" and not en.is_wireless(d) and not (d.get("cable") or {}).get("existing") and (d.get("cable") or {}).get("length_m") is None]
    if lost:
        add("measure", "Design", "Measure the missing cable routes", f"{count(len(lost), 'route')}: {sc.short_tags(lost)}", "Engineer", ["access"])
    radio = [d["tag"] for d in devices if en.is_wireless(d)]
    if radio:
        add("radio-test", "Design", "Test the radio coverage", f"{count(len(radio), 'wireless device')}: {sc.short_tags(radio)}", "Engineer", ["access"])
    add("design", "Design", "Finish the IO summary, BOM, specification and drawings", f"{count(len(devices), 'device')}, {count(len(points), 'signal')}", "Engineer", ["open-points", "measure", "radio-test"])
    add("approval", "Design", "Approve the design", "Written approval by the client", "Client", ["design"])
    ordered = ["approval"]
    if new:
        add("order-devices", "Procure", "Quote, order and deliver the field devices", count(len(new), "new device"), "Supplier", ["approval"])
        ordered.append("order-devices")
    if panels:
        add("order-panels", "Procure", "Build and deliver the panels and gateways", f"{count(len(panels), 'panel')}: {sc.short_tags(p['tag'] for p in panels)}", "Panel builder", ["approval"])
        add("panel-test", "Procure", "Test the panels before delivery", count(len(panels), "panel"), "Panel builder and engineer", ["order-panels"])
        ordered.append("panel-test")
    step, fitted = phases(data, base), []
    for k in sorted({step[d["tag"]] for d in devices}) if step else [None]:
        now = lambda x: k is None or step[x["tag"]] == k
        part, where, wait = [d for d in new if now(d)], f", phase {k}" if k else "", [*ordered, "access", *fitted]
        end, mine = f"-phase-{k}" if k else "", []

        def fit(id_, name, content, who):
            add(id_ + end, "Install", name + where, content, who, wait)
            mine.append(id_ + end)
        special = [d["tag"] for d in part if sc.is_medical_gas(d, assets.get(d.get("asset")), hospital) or sc.is_refrigerant_line(d, assets.get(d.get("asset")))]
        power = [d["tag"] for d in part if d["tag"] not in special and sc.is_electrical(d) and re.search(r"meter|analy|\bct\b", sc.own_text(d), re.I)]
        pipe = [d["tag"] for d in part if d["tag"] not in special and re.search(r"flow|water meter|btu|heat meter|steam meter|gas meter|thermowell|pressure trans", sc.own_text(d), re.I) and not sc.is_electrical(d)
                and not re.search(r"clamp[- ]?on|air ?flow|duct|differential", sc.own_text(d), re.I)]
        apart = {*power, *pipe, *special}  # each device is fitted in one task only
        for key, name, ds, ps in areas({**base, "devices": [d for d in devices if now(d)], "panels": [p for p in data["panels"] if now(p)]}):
            fresh, runs = [d for d in ds if d.get("status") == "new" and d["tag"] not in apart], [d["cable"] for d in ds if d.get("cable") and not d["cable"].get("existing")]
            ps, metres, open_ = [p for p in ps if p.get("status") == "new"], sum(c.get("length_m") or 0 for c in runs), sum(c.get("length_m") is None for c in runs)
            said = [count(len(fresh), "new device")] * bool(fresh) + [count(len(ps), "panel")] * bool(ps)
            said += [f"{count(len(runs), 'cable run')}, {metres:g} m measured" + (f", {open_} not measured" if open_ else "")] * bool(runs)
            first = [d["tag"] for d in fresh if d.get("priority") == "high"]
            if first and len(first) < len(fresh):
                said.append(f"high priority first: {sc.short_tags(first)}")
            if said:
                fit(f"install-{key}", f"Install in {name}", ", ".join(said), "Installer")
        if power:
            fit("shutdown-power", "Connect the electricity meters during a planned shutdown", f"{count(len(power), 'meter')}: {sc.short_tags(power)}. The electrician confirms which need a shutdown", "Qualified electrician")
        if pipe:
            fit("shutdown-pipes", "Fit the devices in pipes during a planned isolation", f"{count(len(pipe), 'device')}: {sc.short_tags(pipe)}. The plant operator confirms which need an isolation", "Pipe fitter and plant operator")
        if special:
            fit("specialist", "Fit the devices on medical gas or refrigerant lines", f"{count(len(special), 'device')}: {sc.short_tags(special)}. Approved specialist only", "Approved specialist")
        fitted += mine
    if points:
        add("platform", "Software", "Set up the platform, points, alerts and 3D page", count(len(points), "signal"), "Software team", ["approval"])
        add("point-test", "Commission", "Test every signal against a reading on site", count(len(points), "signal"), "Engineer and client", [*fitted, "platform"])
        commands = [p for p in points if p["signal"] in ("AO", "DO")]
        if commands:
            add("command-test", "Commission", "Test the commands with the operator present", f"{count(len(commands), 'command')}. Each needs the client's approval first", "Engineer and operator", ["point-test"])
    add("training", "Hand over", "Train the users", "Operators, maintenance and managers", "Engineer", ["point-test", "command-test", *([] if points else fitted)])
    add("handover", "Hand over", "Hand over documents, settings backup and access", "As-built drawings, point list, manuals", "Engineer", ["training"])
    add("review", "Hand over", "Compare the first results with the baseline", "Needs readings after the handover. The period is to be agreed", "Client and engineer", ["handover", "baseline"])
    return out


def start(data, path):
    """Write the inputs file, or renew it and keep what people filled in."""
    path, old = pathlib.Path(path), {}
    if path.exists():
        old = read(path)
    mine, fresh = {t["id"]: t for t in old.get("tasks", [])}, tasks(data)
    rows = []
    for t in fresh:
        have = mine.pop(t["id"], {})
        row = {**t, "days": None, "basis": None, "source": "", **{k: have[k] for k in ("days", "basis", "source", "who", "after", "name") if k in have}}
        if have and have.get("content") != t["content"] and have.get("days") is not None:
            print(f"CHECK {t['id']}: the work changed from '{have.get('content')}' to '{t['content']}'. Check its duration")
        rows.append(row)
    own = [t for t in mine.values() if t.get("own")]
    gone = [t["id"] for t in mine.values() if not t.get("own")]
    rows += own
    ids = {t["id"] for t in rows}
    for t in rows:
        t["after"] = [x for x in t["after"] if x in ids]
    if gone:
        print(f"CHECK no longer in the survey, so taken out: {', '.join(gone)}")
    out = {"_help": "days: working days, or null when nobody has given them. basis: " + ", ".join(BASES) + ". source: who said it, or why it is assumed. Add your own task with \"own\": true. "
                    "start_date: YYYY-MM-DD. working_days: such as [\"Mon\", \"Tue\"]. holidays: list of dates.",
           "start_date": old.get("start_date"), "working_days": old.get("working_days"), "holidays": old.get("holidays") or [], "tasks": rows}
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    empty = [t["id"] for t in rows if t["days"] is None]
    print(f"Wrote {path}: {len(rows)} tasks, {len(empty)} without a duration")


def read(path):
    try:
        out = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        sys.exit(f"Cannot read {path}: {e}")
    if not isinstance(out, dict) or not isinstance(out.get("tasks"), list) or not all(isinstance(t, dict) for t in out["tasks"]):
        sys.exit(f"{path}: must be an object with a list of tasks. Make it with --start")
    return out


def date_of(text):
    try:
        return datetime.date.fromisoformat(str(text))
    except ValueError:
        return None


def check(inputs):
    """Everything that makes the plan wrong, as text."""
    bad, rows = [], inputs["tasks"]
    ids = [t.get("id") for t in rows]
    for i, t in enumerate(rows, 1):
        who = t.get("id") or f"task {i}"
        bad += [f"{who}: {k} is missing" for k in ("id", "name", "phase") if not t.get(k)]
        if t.get("phase") and t["phase"] not in PHASES:
            bad.append(f"{who}: phase must be one of {', '.join(PHASES)}")
        days = t.get("days")
        if days is not None:
            if not sc.is_num(days) or days < 0 or days != int(days):
                bad.append(f"{who}: days must be a whole number of working days, or null")
            if t.get("basis") not in BASES:
                bad.append(f"{who}: a duration needs a basis: {', '.join(BASES)}")
            elif t["basis"] == "assumed" and not str(t.get("source") or "").strip():
                bad.append(f"{who}: an assumed duration needs its reason in source")
        after = t.get("after", [])
        if not isinstance(after, list):
            bad.append(f"{who}: after must be a list of task ids")
            continue
        bad += [f"{who}: comes after '{x}', which is not a task" for x in after if x not in ids]
    bad += [f"{x}: this id is used twice" for x in {x for x in ids if x and ids.count(x) > 1}]
    if inputs.get("start_date") and not date_of(inputs["start_date"]):
        bad.append("start_date must be a real date, written YYYY-MM-DD")
    week = inputs.get("working_days")
    if week is not None and (not isinstance(week, list) or not week or any(d not in DAYS for d in week)):
        bad.append(f"working_days must be a list of {', '.join(DAYS)}")
    bad += [f"holiday '{d}' must be a real date, written YYYY-MM-DD" for d in inputs.get("holidays") or [] if not date_of(d)]
    if inputs.get("start_date") and not week:
        bad.append("start_date needs working_days, because the working week differs by country and site")
    if not bad and len(ordered(rows)) < len(rows):
        done = {t["id"] for t in ordered(rows)}
        bad.append(f"these tasks wait for each other in a circle: {', '.join(t['id'] for t in rows if t['id'] not in done)}")
    return bad


def ordered(rows):
    """Tasks so that each one comes after those it waits for. Tasks in a circle are left out."""
    out, done, left = [], set(), list(rows)
    while left:
        ready = [t for t in left if set(t.get("after", [])) <= done]
        if not ready:
            break
        out += ready
        done |= {t["id"] for t in ready}
        left = [t for t in left if t["id"] not in done]
    return out


def schedule(rows):
    """{id: {start, finish, slack}} in working days from the start. None where a duration that it depends on is missing."""
    out, order = {}, ordered(rows)
    for t in order:
        before = [out[x]["finish"] for x in t.get("after", [])]
        s = None if None in before else max(before, default=0)
        out[t["id"]] = {"start": s, "finish": None if s is None or t.get("days") is None else s + int(t["days"]), "slack": None}
    if any(x["finish"] is None for x in out.values()):
        return out, None
    total = max((x["finish"] for x in out.values()), default=0)
    late = dict.fromkeys(out, total)
    for t in reversed(order):
        out[t["id"]]["slack"] = late[t["id"]] - out[t["id"]]["finish"]
        for x in t.get("after", []):
            late[x] = min(late[x], late[t["id"]] - int(t["days"]))
    return out, total


def calendar(inputs, days):
    """The dates of working day 1, 2, 3 and so on, or None without a start date."""
    day = date_of(inputs.get("start_date"))
    if not day:
        return None
    week, off, out = {DAYS.index(d) for d in inputs["working_days"]}, {date_of(d) for d in inputs.get("holidays") or []}, []
    while len(out) < max(1, days):
        if day.weekday() in week and day not in off:
            out.append(day)
        day += datetime.timedelta(1)
    return out


def bars(page, rows, plan, total):
    """The bar chart as a table that anyone can edit. Each column is the same number of working days."""
    step = next(s for s in (1, 2, 5, 10, 20, 40, 60, 120, 240, 10 ** 9) if math.ceil(total / s) <= 24)
    n = max(1, math.ceil(total / step))
    t = page.doc.add_table(rows=len(rows) + 1, cols=n + 1)
    t.autofit = False
    cells, wide = list(t._cells), 11.6 / n
    for j, col in enumerate(t.columns):
        col.width = page.Cm(5.4 if j == 0 else wide)
    from docx.oxml import OxmlElement
    t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    show = lambda i: str(i * step + 1) if i % (1 if n <= 12 else 2) == 0 else ""
    for i, task in enumerate([None, *rows]):
        for j in range(n + 1):
            c = cells[i * (n + 1) + j]
            c.width = page.Cm(5.4 if j == 0 else wide)
            p = c.paragraphs[0]
            p.paragraph_format.space_after = page.Pt(1)
            text = ("Task, and first working day of each column" if task is None else task["name"]) if j == 0 else show(j - 1) if task is None else ""
            run = p.add_run(text)
            run.font.size = page.Pt(8 if j == 0 else 6.5)
            run.bold = task is None
            if task is not None and j:
                s, f = plan[task["id"]]["start"], plan[task["id"]]["finish"]
                if s < j * step and f > (j - 1) * step:
                    page.shade(c, page.look["colour"] if plan[task["id"]]["slack"] == 0 else "9DB8C9")
    page.doc.add_paragraph()
    page.para(f"Each column is {count(step, 'working day')}. Dark bars have no slack: a delay there moves the end. Tasks of zero days have no bar.")


def risks(data, base):
    """[(risk, where it comes from, what to do)] from the survey only."""
    pr, out = data["project"], []
    if pr.get("access_limits"):
        out.append(("Work stops or moves because of the site limits", "; ".join(map(str, pr["access_limits"][:4])), "Agree the times in writing before the installer is booked"))
    gaps = sc.group_gaps(data["gaps"])
    if gaps:
        out.append(("The design changes late", f"{count(len(gaps), 'open point')} in the survey", "Close them before the design is approved"))
    guess = sum(bool(p.get("assumed")) for p in base["points"])
    if guess:
        out.append(("Signals are added or fall away", f"{count(guess, 'signal')} from standard practice, not from the survey", "Check them on site before the order"))
    old = [d for d in base["devices"] if d.get("status") == "existing"]
    if old:
        out.append(("Existing devices cannot be read", f"{count(len(old), 'existing device')}: {sc.short_tags(d['tag'] for d in old)}", "Test one of each kind before the design is approved"))
    if any(en.is_wireless(d) for d in base["devices"]):
        out.append(("Weak radio signal", "Wireless devices in the design", "Test the coverage with doors closed and plant running"))
    checks = [c for r in en.networks(base) for c in r["checks"]]
    if checks:
        out.append(("Network devices do not communicate", ". ".join(checks[:3]) + (f". And {len(checks) - 3} more" if len(checks) > 3 else ""), "Settle these in the design"))
    if any(d.get("status") == "new" for d in base["devices"]):
        out.append(("Late delivery", "No delivery time is in the survey", "Ask each supplier for the delivery time in the quotation"))
    return out


def build(data, inputs, look, output):
    pr, rows, base = data["project"], ordered(inputs["tasks"]), scope(data)
    rows.sort(key=lambda t: PHASES.index(t["phase"]))
    plan, total = schedule(rows)
    dates = calendar(inputs, total or 1)
    empty, guess = [t for t in rows if t.get("days") is None], [t for t in rows if t.get("days") is not None and t["basis"] == "assumed"]
    known = [t for t in rows if t.get("days") is not None]
    number = {t["id"]: str(i) for i, t in enumerate(rows, 1)}
    show = lambda d: f"{d.day} {d:%b %Y}"
    page = wc.Page(look)
    wc.intro(page, pr, f"Implementation plan for {pr.get('site') or pr.get('name') or 'the site'}")

    page.heading("Summary")
    page.para(f"The work has {count(len(rows), 'task')}: {count(sum(d.get('status') == 'new' for d in base['devices']), 'new device')}, "
              f"{count(sum(p.get('status') == 'new' for p in data['panels']), 'new panel')} and {count(len(base['points']), 'signal')}.")
    if total is None:
        page.para(f"No end date can be given yet. {len(empty)} of {len(rows)} tasks have no duration. This plan shows the order of the work and what each task holds.", lead="Time.")
    else:
        end = f", from {show(dates[0])} to {show(dates[-1])}" if dates and total else ""
        page.para(f"{count(total, 'working day')}{end}, if every task takes the time in the table below.", lead="Time.")
    if guess:
        page.para(f"{len(guess)} of {len(known)} durations are assumptions and must be confirmed: {', '.join(number[t['id']] for t in guess)}.", lead="Assumptions.")

    page.heading("Tasks and order")
    page.para("A task starts when all tasks in the column 'After' are finished. People, tools and access for work at the same time are not checked.")
    for phase in PHASES:
        mine = [t for t in rows if t["phase"] == phase]
        if mine:
            page.heading(phase, 2)
            page.table(["No.", "Task", "Work content", "Who (proposed)", "After", "Working days"],
                       [[number[t["id"]], t["name"], t.get("content") or "-", t.get("who") or "To be named", ", ".join(sorted((number[x] for x in t.get("after", [])), key=int)) or "-",
                         f"{t['days']:g}" + (" (assumed)" if t["basis"] == "assumed" else "") if t.get("days") is not None else OPEN] for t in mine],
                       [1.1, 4.7, 5.2, 2.6, 1.5, 1.9], mark=OPEN)

    page.heading("Schedule")
    if total:
        body = []
        for t in rows:
            x = plan[t["id"]]
            if t["days"] == 0:
                when = [f"After day {x['start']}" if not dates else show(dates[max(0, x["start"] - 1)]), "No duration"]
            else:
                when = [show(dates[x["start"]]), show(dates[x["finish"] - 1])] if dates else [f"Day {x['start'] + 1}", f"Day {x['finish']}"]
            body.append([number[t["id"]], t["name"], *when, "None" if x["slack"] == 0 else count(x["slack"], "day")])
        page.table(["No.", "Task", "First day", "Last day", "Slack"], body, [1.2, 7.4, 3, 3, 2.4])
        bars(page, [t for t in rows if t["days"]], plan, total)
        if dates:
            off = inputs.get("holidays")
            page.para(f"Working week: {', '.join(inputs['working_days'])}. " + (f"Holidays left out: {', '.join(show(date_of(d)) for d in off)}." if off else "No holidays were given, so none are left out."))
        else:
            page.para("No start date was given, so the days are counted from the start of the project.")
    elif total == 0:
        page.para("Every task has a duration of zero, so there is no schedule to show.")
    else:
        page.para("Shown when every task has a duration. Still needed from the client, contractor or supplier:")
        page.table(["No.", "Task", "Ask"], [[number[t["id"]], t["name"], t.get("who") or "To be named"] for t in empty], [1.2, 10.4, 5.4])

    if known:
        page.heading("Where the durations come from")
        page.table(["No.", "Task", "Working days", "Basis", "Source or reason"], [[number[t["id"]], t["name"], f"{t['days']:g}", BASES[t["basis"]], t.get("source") or "-"] for t in known], [1.2, 5.6, 2, 2.6, 5.6], mark="Assumption")

    page.heading("What the client provides")
    needs = ["Access, permits, escorts and a contact person for each area", "Shutdown and isolation times, agreed in writing", "A person who approves the design, and one who acts on alerts"]
    if pr.get("network") or any(en.kind_of(en.protocol_of(d)) == "ip" for d in base["devices"]) or data["panels"]:
        needs.append("Network connection and rules from the IT team")
    if any(p["signal"] in ("AO", "DO") for p in base["points"]):
        needs.append("Written approval of each command before it is connected")
    page.bullets(needs)
    if pr.get("access_limits"):
        page.para("Site limits recorded in the survey:")
        page.bullets(pr["access_limits"])

    found = risks(data, base)
    if found:
        page.heading("Risks seen in the survey")
        page.table(["Risk", "Seen in the survey", "Action"], [list(x) for x in found], [4.6, 6.4, 6])
    gaps = sc.group_gaps(data["gaps"])
    if gaps:
        page.heading("Open points")
        page.table(["Subject", "What to do", "Owner"], [[g.get("item"), g.get("action") or "To be agreed", g.get("owner") or "To be named"] for g in gaps], [6, 7.6, 3.4])
    page.heading("Assumptions")
    page.bullets(["The order of tasks and the roles are proposals from usual practice. The contractor confirms them.",
                  "Optional and conditional items are not in this plan.", *(data["design"].get("assumptions") or [])])
    page.para("The person responsible for the project must check this plan before anyone is booked or a date is promised.")
    page.save(output)
    return rows, total, empty, guess


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--start", metavar="FILE", help="write or renew the inputs file, then stop")
    ap.add_argument("--inputs", help="inputs file with durations. Without it, the plan shows the order only")
    ap.add_argument("--pdf", action="store_true", help="also save a PDF beside the document. Needs LibreOffice")
    ap.add_argument("--profile", help="company settings; company-profile.json beside the survey is used if it exists")
    a = ap.parse_args()
    if bool(a.start) == bool(a.output):
        ap.error("name the output document, or use --start")
    if a.output and not a.output.lower().endswith(".docx"):
        ap.error("the output must end in .docx")
    data = sc.load(a.survey)
    sc.report_checks(data)
    if a.start:
        return start(data, a.start)
    fresh = tasks(data)
    inputs = read(a.inputs) if a.inputs else {"tasks": fresh}
    bad = check(inputs)
    if bad:
        sys.exit("\n".join(f"ERROR {b}" for b in bad) + f"\n{len(bad)} error(s) in {a.inputs}")
    if a.inputs:  # the file may be older than the survey
        have = {t["id"]: t for t in inputs["tasks"]}
        lost = [t["id"] for t in fresh if t["id"] not in have]
        changed = [t["id"] for t in fresh if t["id"] in have and have[t["id"]].get("content") != t["content"]]
        gone = [t["id"] for t in inputs["tasks"] if not t.get("own") and t["id"] not in {x["id"] for x in fresh}]
        for name, ids in (("tasks of the survey are missing in the inputs", lost), ("the survey now gives another work content", changed), ("the survey no longer needs", gone)):
            if ids:
                print(f"WARNING {name}: {', '.join(ids)}. Run --start on {a.inputs} again, which keeps your durations", file=sys.stderr)
    look = house_style.load(a.survey, a.profile, data["project"], "plan")
    rows, total, empty, guess = build(data, inputs, look, a.output)
    print(f"Wrote {a.output}: {len(rows)} tasks, " + (f"{total} working days" if total is not None else f"no end date, because {len(empty)} task(s) have no duration") + (f", {len(guess)} assumed duration(s)" if guess else ""))
    if a.pdf:
        pdf_out.beside(a.output)


if __name__ == "__main__":
    main()
