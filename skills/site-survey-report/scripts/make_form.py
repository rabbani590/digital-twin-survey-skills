#!/usr/bin/env python3
"""Make the phone survey form: one web page that works without a network.

Usage: python3 make_form.py form.html | --web FOLDER [--site "Hotel or resort"] [--name "Site name"] [--survey survey.json]
--web writes a small website that phones can open and keep for use without a signal.
With --survey, the floors and rooms are filled in, for a second visit.
"""
import argparse
import hashlib
import json
import pathlib
import re
import sys

import survey_common as sc
from survey_checklist import EXTRAS, REFS, SYSTEMS, match, sections, site_types, words

TEMPLATE = pathlib.Path(__file__).resolve().parent.parent / "assets" / "phone-form.template.html"


def setup(site="", name="", survey=None, offline=False):
    base, types = sections(REFS / "survey-checklist.md"), site_types()
    industry = (REFS / "industries.md").read_text(encoding="utf-8")
    plain = lambda items: [re.sub(r"\s*\[S\d+\]", "", i) for i in items]
    keep = ["Every site", *SYSTEMS.values(), *dict.fromkeys(t for _, t in EXTRAS)]
    project, floors, rooms = {}, [], []
    if site:
        project["site_subtype"] = site
    if name:
        project["name"] = name
    if survey:
        floors = [{k: f[k] for k in ("id", "name", "building", "height_m") if f.get(k)} for f in survey["floors"]]
        rooms = [{k: z[k] for k in ("id", "floor", "name", "length_m", "width_m") if z.get(k)} for z in survey["zones"]]
        project.setdefault("name", survey["project"].get("site") or survey["project"].get("name") or "")
        found = match(str(survey["project"].get("site_subtype") or ""), types)
        if len(found) == 1:
            project.setdefault("site_subtype", found[0])
    return {"types": {t: {"group": "Industry" if f"| {t} |" in industry else "Buildings", "look": v[0], "watch": v[2]} for t, v in types.items()},
            "checks": {k: plain(base[k]) for k in keep}, "extras": {t: list(dict.fromkeys(title for keys, title in EXTRAS if words(t) & keys)) for t in types},
            "project": project, "floors": floors, "rooms": rooms, "offline": offline}


def page(data):
    return TEMPLATE.read_text(encoding="utf-8").replace("__SETUP__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))


SW = """const NAME = "survey-form-__V__", FILES = ["./", "index.html"];
self.addEventListener("install", e => e.waitUntil(caches.open(NAME).then(c => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(all => Promise.all(all.filter(k => k.startsWith("survey-form-") && k !== NAME).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => { if (e.request.method === "GET") e.respondWith(caches.match(e.request, {ignoreSearch: true}).then(r => r || fetch(e.request))); });
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("output", nargs="?")
    ap.add_argument("--web", metavar="FOLDER", help="write index.html and sw.js for a web host")
    ap.add_argument("--site", default="", help="site type, as shown by survey_checklist.py --list")
    ap.add_argument("--name", default="")
    ap.add_argument("--survey")
    a = ap.parse_args()
    if bool(a.output) == bool(a.web):
        ap.error("give a file name, or --web and a folder")
    if a.web and (a.survey or a.name):
        ap.error("a web page is open to everyone who has its address, so --web takes no site name and no survey")
    if a.site:
        found = match(a.site, site_types())
        if len(found) != 1:
            sys.exit(f"'{a.site}' fits {'several types: ' + '; '.join(found) if found else 'no type'}. See survey_checklist.py --list")
        a.site = found[0]
    if a.web:
        folder, html = pathlib.Path(a.web), page(setup(a.site, offline=True))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(html, encoding="utf-8")
        (folder / "sw.js").write_text(SW.replace("__V__", hashlib.sha256(html.encode()).hexdigest()[:12]), encoding="utf-8")
        print(f"Wrote {folder / 'index.html'} and sw.js")
        return
    pathlib.Path(a.output).write_text(page(setup(a.site, a.name, sc.load(a.survey) if a.survey else None)), encoding="utf-8")
    print(f"Wrote {a.output}")


if __name__ == "__main__":
    main()
