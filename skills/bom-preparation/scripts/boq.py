"""Bill of quantities: the BOM as a tender form, with one rate for supply and one for installation."""
from openpyxl.styles import Border, Side

import house_style
import survey_common as sc
from xlsx_common import INPUT, Font, Formula, PatternFill, Workbook, page, put, save, table

HEADS = ["Item", "Description of work", "Unit", "Quantity", "Supply rate", "Supply amount", "Installation rate", "Installation amount", "Total amount", "Requirement", "Make and model offered"]
WIDTHS = [8, 58, 8, 11, 13, 15, 13, 15, 16, 24, 26]
LUMP = "Installation and wiring"  # priced line by line here, so the lump sum would count it twice
SECTION = PatternFill("solid", fgColor="E3EBEF")


def bill(ws, row, groups, price, cur, provisional):
    """Write sections with their items and subtotals. Returns (next row, rows of the subtotals)."""
    thin = Side(style="thin", color="B7C3CA")
    heads = [h + (f" ({cur})" if cur and ("rate" in h.lower() or "amount" in h.lower()) else "") for h in HEADS]
    row, sums = table(ws, row, heads, [], WIDTHS), []
    for n, (title, lines) in enumerate(groups, 1):
        for c in range(1, len(HEADS) + 1):
            put(ws, row, c, {1: chr(64 + n) if n < 27 else str(n), 2: title}.get(c), bold=True, fill=SECTION)
        first = row = row + 1
        for i, ln in enumerate(lines, 1):
            measured = sc.is_num(ln["qty"])
            values = [f"{chr(64 + n) if n < 27 else n}.{i:02}", ln["description"] + (f"\n{ln['spec']}" if ln["spec"] else ""), ln["unit"], ln["qty"] if measured else "Rate only", price(ln), None, None, None, None,
                      provisional(ln), None]
            for c, v in enumerate(values, 1):
                put(ws, row, c, v)
                ws.cell(row, c).border = Border(bottom=thin)
            if measured:
                put(ws, row, 6, Formula(f'=IF(E{row}="","",D{row}*E{row})'))
                put(ws, row, 8, Formula(f'=IF(G{row}="","",D{row}*G{row})'))
                put(ws, row, 9, Formula(f'=IF(AND(F{row}="",H{row}=""),"",SUM(F{row},H{row}))'))
            for c in (5, 7, 11):
                ws.cell(row, c).fill = INPUT
            for c in range(5, 10):
                ws.cell(row, c).number_format = "#,##0.00"
            row += 1
        put(ws, row, 2, f"Total of {title.lower()}", bold=True)
        for c in "FHI":
            k = "ABCDEFGHI".index(c) + 1
            put(ws, row, k, Formula(f"=SUM({c}{first}:{c}{row - 1})"), bold=True, fmt="#,##0.00")
        sums.append(row)
        row += 2
    return row, sums


def write(path, data, lines, options, categories, confirm, price, currency, profile):
    wb, p = Workbook(), data["project"]
    ws = wb.active
    ws.title = "BOQ"
    put(ws, 1, 1, f"Bill of quantities: {p.get('name', 'Untitled')}", bold=True, wrap=False)
    put(ws, 2, 1, ("Made-up example data. " if p.get("example") else "") + "Fill the yellow cells. Amounts and totals follow.", wrap=False)
    need = lambda ln: "Confirm before the order" if ln["status"] == confirm else "Accessory, allowance" if ln.get("origin") == "allowance" else "Mandatory"
    kept = [ln for ln in lines if ln["description"] != LUMP]
    groups = [(c, [ln for ln in kept if ln["category"] == c]) for c in categories]
    row, sums = bill(ws, 4, [g for g in groups if g[1]], price, currency, need)
    add = lambda c: "+".join(f"{c}{r}" for r in sums) or "0"
    open_rates = f"SUMPRODUCT((D5:D{row}<>\"\")*(C5:C{row}<>\"\")*((E5:E{row}=\"\")+(G5:G{row}=\"\")))"
    put(ws, row, 2, "Total before tax", bold=True)
    for c, k in (("F", 6), ("H", 8), ("I", 9)):
        put(ws, row, k, Formula(f"={add(c)}"), bold=True, fmt="#,##0.00")
    put(ws, row + 1, 2, "Tax (%)")
    put(ws, row + 1, 5, None, fill=INPUT)
    put(ws, row + 1, 9, Formula(f'=IF(E{row + 1}="","",I{row}*E{row + 1}/100)'), fmt="#,##0.00")
    put(ws, row + 2, 2, "Total with tax", bold=True)
    put(ws, row + 2, 9, Formula(f'=IF(E{row + 1}="","Tax rate missing",I{row}+I{row + 1})'), bold=True, fmt="#,##0.00")
    put(ws, row + 3, 2, Formula(f'=IF({open_rates}>0,"Not complete: "&{open_rates}&" rate cell(s) are empty. Write 0 where a rate does not apply.","Every item has both rates.")'))
    ws.freeze_panes, ws.print_title_rows = "C5", "4:4"
    page(ws)

    for scope in ("optional", "conditional"):
        extra = [ln for s, ln in options if s == scope]
        if extra:
            ws = wb.create_sheet(f"{scope.capitalize()} items")
            put(ws, 1, 1, "Priced apart. Not part of the total of the BOQ." + (" Needed only if the condition in the survey is confirmed." if scope == "conditional" else ""), bold=True, wrap=False)
            by = [(c, [ln for ln in extra if ln["category"] == c]) for c in categories]
            row, sums = bill(ws, 4, [g for g in by if g[1]], price, currency, lambda ln: scope.capitalize())
            put(ws, row, 2, f"Total of {scope} items", bold=True)
            put(ws, row, 9, Formula("=" + "+".join(f"I{r}" for r in sums)), bold=True, fmt="#,##0.00")
            ws.freeze_panes = "C5"
            page(ws)

    ws = wb.create_sheet("Notes")
    notes = ["Quantities come from the site survey. 'Mandatory' items were counted from the survey. 'Accessory, allowance' items follow a counting rule. 'Confirm before the order' means that a size, a length or a decision is missing.",
             "'Rate only' means that nobody has measured the quantity yet. Give a rate for one unit.",
             "The installation rate covers fixing, wiring, connecting and testing of that item. There is no separate lump sum for installation.",
             "Cable quantities hold the wastage allowance. Conduit and tray are an upper limit, because cables share routes.",
             "Accessories follow common practice. Say so in the offer if the main item already holds them.",
             "Offered models must meet the Technical Data sheet of the BOM. State every deviation.",
             "Not included: taxes unless a rate is filled in, duties, freight, contingency, builder's work, scaffolding, permits and repair of existing faults."]
    notes += [f"Site access: {t}" for t in p.get("access_limits") or []]
    table(ws, 1, ["No.", "Note"], [[i, t] for i, t in enumerate(notes, 1)], [6, 120])
    page(ws)
    house_style.excel(wb, profile["_look"])
    save(wb, path)
