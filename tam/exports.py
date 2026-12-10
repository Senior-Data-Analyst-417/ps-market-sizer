"""Exports: Excel workbook with live formulas, one-page PDF, and an AI agent knowledge file."""
from __future__ import annotations

import io
from datetime import date

from . import engine
from .ai import fmt_money

TEAL, AQUA, MINT, NAVY, PINK, CREAM = "25635C", "01C6B2", "D0F7F0", "05304D", "F11576", "F9F5AA"
TYPE_FILL = {"sourced": "D0F7F0", "derived": "DCE7F0", "proxy": "F9F5AA", "assumption": "FCE4EF",
             "missing": "F11576", "override": "E6E0F8"}


# --------------------------------------------------------------------------- Excel
def to_excel(pack: dict, overrides: dict | None, mc: dict) -> bytes:
    """Workbook whose TAM recalculates in Excel when any blue input changes."""
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    p = engine.apply_overrides_to_pack(pack, overrides or {})
    defs = engine.flatten_inputs(p)
    base = engine.run(p)
    wb = Workbook()
    F = "Arial"
    h_font = Font(name=F, bold=True, color="FFFFFF")
    h_fill = PatternFill("solid", fgColor=TEAL)
    blue = Font(name=F, color="0000FF")
    black = Font(name=F)
    green = Font(name=F, color="008000")
    bold = Font(name=F, bold=True)
    thin = Border(bottom=Side(style="thin", color="BBBBBB"))
    money = '"$"#,##0;("$"#,##0);"-"'

    def header(ws, row, cols):
        for i, c in enumerate(cols, 1):
            cell = ws.cell(row, i, c)
            cell.font, cell.fill = h_font, h_fill
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    def fmt_for(unit):
        return "0.0%" if unit == "share" else money if "USD" in str(unit) else "#,##0.00" if unit == "FTE" else "#,##0"

    # ---- Inputs
    wi = wb.active
    wi.title = "Inputs"
    wi["A1"] = f"Inputs: {p['service']}, {p['geography']}, base year {p['base_year']}"
    wi["A1"].font = Font(name=F, bold=True, size=13, color=TEAL)
    wi["A2"] = "Edit the blue cells in columns C-E. Every other sheet recalculates. Type column: sourced / derived / proxy / assumption / missing / override."
    wi["A2"].font = Font(name=F, italic=True, color="555555")
    header(wi, 4, ["Path", "Input", "Base", "Low", "High", "Unit", "Type", "Source", "Note"])
    row_of: dict[str, int] = {}
    r = 5
    for path, d in defs.items():
        row_of[path] = r
        wi.cell(r, 1, path).font = Font(name=F, color="888888")
        wi.cell(r, 2, engine.label_for(p, path)).font = black
        for col, key in ((3, "value"), (4, "low"), (5, "high")):
            c = wi.cell(r, col, d.get(key))
            c.font = blue
            c.number_format = fmt_for(d.get("unit"))
            if d.get("type") in ("assumption", "missing"):
                c.fill = PatternFill("solid", fgColor="FFFF00")
        wi.cell(r, 6, d.get("unit")).font = black
        t = wi.cell(r, 7, d.get("type"))
        t.font = Font(name=F, bold=True, color="FFFFFF" if d.get("type") == "missing" else "000000")
        t.fill = PatternFill("solid", fgColor=TYPE_FILL.get(d.get("type"), "FFFFFF"))
        wi.cell(r, 8, d.get("source_id")).font = black
        wi.cell(r, 9, d.get("note")).font = Font(name=F, size=9, color="555555")
        for col in range(1, 10):
            wi.cell(r, col).border = thin
        r += 1
    for col, w in zip("ABCDEFGHI", (28, 46, 14, 14, 14, 14, 12, 10, 80)):
        wi.column_dimensions[col].width = w
    wi.freeze_panes = "C5"

    def ref(path, col="C"):
        return f"Inputs!${col}${row_of[path]}"

    # ---- Bottom-up
    wbu = wb.create_sheet("Bottom-up")
    wbu["A1"] = p.get("method_text", "Method A: bottom-up.  TAM = firms x need share x FTE per firm x price per FTE")
    wbu["A1"].font = Font(name=F, bold=True, size=13, color=TEAL)
    if "shared.unit_price" in defs:
        unit = p.get("unit_name", "unit")
        wbu["A2"], wbu["C2"] = f"Price per {unit} (base)", f"={ref('shared.unit_price')}"
        wbu["A3"], wbu["C3"] = f"Price per {unit} (low)", f"={ref('shared.unit_price', 'D')}"
        wbu["A4"], wbu["C4"] = f"Price per {unit} (high)", f"={ref('shared.unit_price', 'E')}"
    else:
        wbu["A2"] = "Price per FTE (base)"
        wbu["C2"] = f"={ref('shared.onshore_wage')}*{ref('shared.offshore_price_ratio')}"
        wbu["A3"], wbu["C3"] = "Price per FTE (low)", f"={ref('shared.onshore_wage', 'D')}*{ref('shared.offshore_price_ratio', 'D')}"
        wbu["A4"], wbu["C4"] = "Price per FTE (high)", f"={ref('shared.onshore_wage', 'E')}*{ref('shared.offshore_price_ratio', 'E')}"
    for c in ("C2", "C3", "C4"):
        wbu[c].number_format = money
        wbu[c].font = green
    u_, b_ = p.get("unit_name", "FTE"), p.get("buyer_name", "firms").capitalize()
    header(wbu, 6, ["Segment", b_, "Share that buys", f"{u_} per buyer", f"Buying {b_.lower()}", f"Total {u_}", "TAM base", "TAM low (all low)", "TAM high (all high)"])
    first = 7
    for i, seg in enumerate(p["segments"]):
        rr = first + i
        sid = seg["id"]
        wbu.cell(rr, 1, seg["name"]).font = black
        wbu.cell(rr, 2, f"={ref(f'seg.{sid}.count')}").font = green
        wbu.cell(rr, 3, f"={ref(f'seg.{sid}.need_share')}").font = green
        wbu.cell(rr, 4, f"={ref(f'seg.{sid}.fte_per_firm')}").font = green
        wbu.cell(rr, 5, f"=B{rr}*C{rr}")
        wbu.cell(rr, 6, f"=E{rr}*D{rr}")
        wbu.cell(rr, 7, f"=F{rr}*$C$2")
        lo = "*".join(ref(f"seg.{sid}.{k}", "D") for k in ("count", "need_share", "fte_per_firm"))
        hi = "*".join(ref(f"seg.{sid}.{k}", "E") for k in ("count", "need_share", "fte_per_firm"))
        wbu.cell(rr, 8, f"={lo}*$C$3")
        wbu.cell(rr, 9, f"={hi}*$C$4")
        for col, nf in zip(range(2, 10), ("#,##0", "0.0%", "#,##0.00", "#,##0", "#,##0.0", money, money, money)):
            wbu.cell(rr, col).number_format = nf
    last = first + len(p["segments"]) - 1
    tot = last + 1
    wbu.cell(tot, 1, "Total TAM").font = bold
    for col in "EFGHI":
        c = wbu[f"{col}{tot}"]
        c.value = f"=SUM({col}{first}:{col}{last})"
        c.font = bold
        c.number_format = money if col in "GHI" else "#,##0.0"
    for col, w in zip("ABCDEFGHI", (44, 12, 12, 12, 16, 12, 18, 18, 18)):
        wbu.column_dimensions[col].width = w
    wbu.cell(tot + 2, 1, "Low and high multiply every input at its low or high end at once, so they are extreme bounds. "
                         "The P10-P90 range on the Summary sheet is the realistic range.").font = Font(name=F, italic=True, size=9)

    # ---- Top-down
    has_td = "td.analyst_jobs" in row_of
    wtd = wb.create_sheet("Top-down")
    wtd["A1"] = "Method B: top-down labour pool (cross-check)"
    wtd["A1"].font = Font(name=F, bold=True, size=13, color=TEAL)
    rows = [] if not has_td else [("Analyst jobs", f"={ref('td.analyst_jobs')}", "#,##0"),
            ("x share in target industries", f"={ref('td.target_industry_share')}", "0.0%"),
            ("x share of work outsourceable", f"={ref('td.outsourceable_share')}", "0.0%"),
            ("Outsourceable FTEs", "=B3*B4*B5", "#,##0"),
            ("x price per FTE", "='Bottom-up'!C2", money),
            ("Top-down TAM", "=B6*B7", money)]
    for i, (lab, f, nf) in enumerate(rows, 3):
        wtd.cell(i, 1, lab).font = bold if i in (6, 8) else black
        c = wtd.cell(i, 2, f)
        c.number_format = nf
        c.font = green if "!" in f else (bold if i in (6, 8) else black)
    if not has_td:
        wtd["A3"], wtd["B8"] = "No top-down cross-check for this market.", 0
    wtd["A10"] = "If analyst jobs is blank (missing), the top-down TAM shows as zero: the cross-check is not available for this market."
    wtd["A10"].font = Font(name=F, italic=True, size=9)
    wtd.column_dimensions["A"].width = 36
    wtd.column_dimensions["B"].width = 20

    # ---- Summary (first tab)
    ws = wb.create_sheet("Summary", 0)
    ws["A1"] = "PS Market Sizer: TAM summary"
    ws["A1"].font = Font(name=F, bold=True, size=16, color=TEAL)
    ws["A2"] = f"{p['service']} | {p['geography']} | base year {p['base_year']} | {p['units']} | exported {date.today().isoformat()}"
    ws["A2"].font = Font(name=F, color="555555")
    items = [
        ("TAM, bottom-up (base)", f"='Bottom-up'!G{tot}", money, "Formula"),
        ("TAM, top-down cross-check", "='Top-down'!B8", money, "Formula"),
        ("Gap, top-down vs bottom-up", '=IF(OR(B5=0,B6=0),"n/a",(B6-B5)/B5)', "0.0%", "Formula"),
        ("SAM (serviceable)", f"=B5*{ref('ss.serviceable_share')}", money, "Formula"),
        ("SOM (obtainable, 3 years)", f"=B8*{ref('ss.obtainable_share')}", money, "Formula"),
        ("Extreme low (all inputs low)", f"='Bottom-up'!H{tot}", money, "Formula"),
        ("Extreme high (all inputs high)", f"='Bottom-up'!I{tot}", money, "Formula"),
        ("Realistic low, P10", round(mc["p10"]), money, f"Value from the app: Monte Carlo, {mc['n']} draws, seed {mc['seed']}"),
        ("Realistic median, P50", round(mc["p50"]), money, "Value from the app"),
        ("Realistic high, P90", round(mc["p90"]), money, "Value from the app"),
    ]
    header(ws, 4, ["Measure", "Value (USD/yr)", "How"])
    for i, (lab, val, nf, how) in enumerate(items, 5):
        ws.cell(i, 1, lab).font = bold if i == 5 else black
        c = ws.cell(i, 2, val)
        c.number_format = nf
        c.font = Font(name=F, bold=(i == 5), color="0000FF" if not str(val).startswith("=") else "000000")
        ws.cell(i, 3, how).font = Font(name=F, size=9, color="555555")
    ws.cell(16, 1, "Method").font = bold
    ws.cell(17, 1, "TAM = sum over segments of (firms x share with an outsourceable need x FTE of work per firm) x price per FTE; "
                   "price per FTE = onshore analyst wage x outsourced price ratio.").font = black
    ws.cell(18, 1, "Arithmetic is done by formulas in this workbook and by the Python engine in the app; AI is not used for any number.").font = black
    ws.cell(20, 1, "Caveats").font = bold
    for i, issue in enumerate(p.get("known_issues", []), 21):
        ws.cell(i, 1, f"- {issue}").font = Font(name=F, size=9)
    ws["B5"].comment = Comment(f"Engine check: {base['bottom_up']['tam']:,.0f}", "PS Market Sizer")
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 60

    # ---- Sources
    wsrc = wb.create_sheet("Sources")
    header(wsrc, 1, ["ID", "Title", "Publisher", "Published", "Accessed", "Fact used", "Link"])
    for i, s in enumerate(p["sources"], 2):
        for col, k in enumerate(("id", "title", "publisher", "published", "accessed", "fact"), 1):
            wsrc.cell(i, col, s.get(k)).font = Font(name=F, size=10)
        c = wsrc.cell(i, 7, s["url"])
        c.hyperlink = s["url"]
        c.font = Font(name=F, size=10, color="0563C1", underline="single")
    for col, w in zip("ABCDEFG", (6, 48, 30, 12, 12, 60, 60)):
        wsrc.column_dimensions[col].width = w
    for sheet in wb.worksheets:
        for row in sheet.iter_rows():
            for c in row:
                if c.font and c.font.name != F:
                    c.font = Font(name=F, bold=c.font.bold, italic=c.font.italic, color=c.font.color, size=c.font.size)
    _ = get_column_letter
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------- charts for the PDF
def short(name: str, n: int = 30) -> str:
    name = name.split(" (")[0]
    return name if len(name) <= n else name[: n - 1] + "…"


def short_label(label: str) -> str:
    if ": " in label:
        a, b = label.split(": ", 1)
        return f"{short(a, 24)}: {b}"
    return short(label, 40)

def _segment_chart(result, cur) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    segs = sorted(result["bottom_up"]["segments"], key=lambda r: r.tam)
    fig, ax = plt.subplots(figsize=(4.2, 2.4), dpi=200)
    names = [short(s.name) for s in segs]
    ax.barh(names, [s.tam / 1e6 for s in segs], color="#" + TEAL, height=0.6)
    for i, s in enumerate(segs):
        ax.text(s.tam / 1e6, i, f"  {fmt_money(s.tam, cur)}" if not s.missing else "  missing data",
                va="center", fontsize=7, color="#" + (PINK if s.missing else NAVY))
    ax.set_xlabel("TAM (USD millions per year)", fontsize=7)
    ax.tick_params(labelsize=7)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.set_xlim(0, max([s.tam for s in segs] + [1]) / 1e6 * 1.35)
    fig.tight_layout()
    b = io.BytesIO()
    fig.savefig(b, format="png")
    plt.close(fig)
    return b.getvalue()


def _tornado_chart(torn, cur, n=6) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = list(reversed(torn[:n]))
    base = rows[0]["base"] if rows else 0
    fig, ax = plt.subplots(figsize=(4.2, 2.4), dpi=200)
    for i, t in enumerate(rows):
        ax.barh(i, (t["tam_low"] - base) / 1e6, left=base / 1e6, color="#" + PINK, height=0.6)
        ax.barh(i, (t["tam_high"] - base) / 1e6, left=base / 1e6, color="#" + AQUA, height=0.6)
    ax.axvline(base / 1e6, color="#" + NAVY, lw=0.8)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([short_label(t["label"]) for t in rows], fontsize=6.5)
    ax.set_xlabel("TAM, USD M (pink = input low, aqua = high)", fontsize=6.5)
    ax.tick_params(axis="x", labelsize=7)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    b = io.BytesIO()
    fig.savefig(b, format="png")
    plt.close(fig)
    return b.getvalue()


# --------------------------------------------------------------------------- PDF one-pager
def to_pdf(pack: dict, overrides: dict | None, mc: dict, logo_path: str | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Paragraph, Table, TableStyle
    from reportlab.pdfgen import canvas

    p = pack
    res = engine.run(p, overrides)
    torn = engine.tornado(p, overrides)
    cur = p["currency"]
    W, H = A4
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"TAM summary - {p['service']} - {p['geography']}")
    teal, navy, aqua, pink = (colors.HexColor("#" + x) for x in (TEAL, NAVY, AQUA, PINK))

    # header band
    c.setFillColor(teal)
    c.rect(0, H - 24 * mm, W, 24 * mm, stroke=0, fill=1)
    if logo_path:
        img = ImageReader(logo_path)
        iw, ih = img.getSize()
        c.drawImage(img, 12 * mm, H - 19 * mm, width=14 * mm * iw / ih, height=14 * mm)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawRightString(W - 12 * mm, H - 11 * mm, "Market sizing summary")
    c.setFont("Helvetica", 8.5)
    c.drawRightString(W - 12 * mm, H - 17 * mm, f"{p['service']} | {p['geography']} | base year {p['base_year']}")

    # KPI tiles
    bu, td, ss = res["bottom_up"], res["top_down"], res["sam_som"]
    tiles = [("TAM (bottom-up)", fmt_money(bu["tam"], cur), "per year, base case"),
             ("Realistic range", f"{fmt_money(mc['p10'], cur)} – {fmt_money(mc['p90'], cur)}", "P10–P90, Monte Carlo"),
             ("Top-down check", fmt_money(td["tam"], cur) if td["available"] else "n/a",
              f"{res['method_gap']:+.0%} vs bottom-up" if res["method_gap"] is not None else "data missing"),
             ("SAM / SOM", f"{fmt_money(ss['sam'], cur)} / {fmt_money(ss['som'], cur)}", "serviceable / 3-yr obtainable")]
    x0, y0, tw, th, gap = 12 * mm, H - 50 * mm, (W - 24 * mm - 3 * 4 * mm) / 4, 21 * mm, 4 * mm
    for i, (lab, val, sub) in enumerate(tiles):
        x = x0 + i * (tw + gap)
        c.setFillColor(colors.HexColor("#" + MINT) if i == 0 else colors.HexColor("#F4F7F7"))
        c.roundRect(x, y0, tw, th, 2 * mm, stroke=0, fill=1)
        c.setFillColor(navy)
        c.setFont("Helvetica", 7.5)
        c.drawString(x + 3 * mm, y0 + th - 6 * mm, lab)
        c.setFont("Helvetica-Bold", 13 if len(val) < 14 else 10)
        c.setFillColor(teal)
        c.drawString(x + 3 * mm, y0 + 8 * mm, val)
        c.setFont("Helvetica", 6.5)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(x + 3 * mm, y0 + 3 * mm, sub)

    # formula line
    st = ParagraphStyle("b", fontName="Helvetica", fontSize=8, leading=10.5, textColor=navy)
    stb = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=teal)
    if "shared.unit_price" in res["values"]:
        u_, b_ = p.get("unit_name", "unit"), p.get("buyer_name", "buyers")
        mtxt = (f"<b>Method.</b> TAM = Σ segments ({b_} × share that buys × {u_} per buyer per year) × price per {u_} "
                f"(<b>{fmt_money(bu['price_per_fte'], cur)}</b>). Inputs found by live AI research are labelled with their source; "
                "all arithmetic is plain Python, reproduced in the Excel export.")
    else:
        mtxt = ("<b>Method.</b> TAM = Σ segments (firms × share with an outsourceable need × FTE of work per firm) × price per FTE, "
                f"where price per FTE = onshore analyst wage × outsourced price ratio = <b>{fmt_money(bu['price_per_fte'], cur)}</b>. "
                "Cross-check: analyst jobs × share in target industries × share outsourceable × price per FTE. "
                "All arithmetic is plain Python (reproduced in the Excel export); AI is used only to read questions, explain and challenge.")
    para = Paragraph(mtxt, st)
    _, ph = para.wrap(W - 24 * mm, 30 * mm)
    para.drawOn(c, 12 * mm, y0 - 4 * mm - ph)

    # charts
    cy = y0 - 8 * mm - ph - 58 * mm
    c.setFont("Helvetica-Bold", 9.5)
    c.setFillColor(teal)
    c.drawString(12 * mm, cy + 58 * mm, "TAM by customer segment")
    c.drawString(W / 2 + 2 * mm, cy + 58 * mm, "What moves the TAM most (sensitivity)")
    c.drawImage(ImageReader(io.BytesIO(_segment_chart(res, cur))), 12 * mm, cy, width=W / 2 - 16 * mm, height=55 * mm)
    if torn:
        c.drawImage(ImageReader(io.BytesIO(_tornado_chart(torn, cur))), W / 2 + 2 * mm, cy, width=W / 2 - 14 * mm, height=55 * mm)

    # inputs table
    small = ParagraphStyle("s", fontName="Helvetica", fontSize=6.6, leading=8)
    rows = [["Input", "Value", "Range", "Evidence", "Source"]]
    defs = engine.flatten_inputs(p)
    for path, d in defs.items():
        if path.startswith("ss."):
            continue
        v = res["values"].get(path)
        unit = d.get("unit")

        def f(x):
            if x is None:
                return "missing"
            return f"{x:.0%}" if unit == "share" else (f"{x:,.0f}" if x >= 100 else f"{x:g}")
        rows.append([Paragraph(engine.label_for(p, path), small), f(v),
                     f"{f(d.get('low'))}–{f(d.get('high'))}" if d.get("low") != d.get("high") else "–",
                     engine.effective_type(p, path, overrides), d.get("source_id") or ""])
    tbl = Table(rows, colWidths=[78 * mm, 22 * mm, 30 * mm, 22 * mm, 22 * mm])
    style = [("FONT", (0, 0), (-1, -1), "Helvetica", 6.6), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7),
             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("BACKGROUND", (0, 0), (-1, 0), teal),
             ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#DDDDDD")),
             ("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    for i, row in enumerate(rows[1:], 1):
        style.append(("BACKGROUND", (3, i), (3, i), colors.HexColor("#" + TYPE_FILL.get(row[3], "FFFFFF"))))
        if row[3] == "missing":
            style.append(("TEXTCOLOR", (3, i), (3, i), colors.white))
    tbl.setStyle(TableStyle(style))
    tw_, th_ = tbl.wrap(W - 24 * mm, 200 * mm)
    ty = cy - 6 * mm - th_
    c.setFont("Helvetica-Bold", 9.5)
    c.setFillColor(teal)
    c.drawString(12 * mm, cy - 4 * mm, "Inputs and evidence")
    tbl.drawOn(c, 12 * mm, ty - 1 * mm)

    # sources
    sy = ty - 6 * mm
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(12 * mm, sy, "Sources")
    src_txt = "<br/>".join(f"<b>[{s['id']}]</b> {s['publisher']}, <i>{s['title']}</i> ({s['published']}), accessed {s['accessed']}: "
                           f"<link href='{s['url']}' color='blue'>{s['url'][:95]}</link>" for s in p["sources"])
    sp = Paragraph(src_txt, ParagraphStyle("src", fontName="Helvetica", fontSize=6.2, leading=7.6, textColor=navy))
    _, sh = sp.wrap(W - 24 * mm, 80 * mm)
    sp.drawOn(c, 12 * mm, sy - 2 * mm - sh)
    # footer
    c.setFont("Helvetica", 6.5)
    c.setFillColor(colors.HexColor("#777777"))
    n_over = len(overrides or {})
    c.drawString(12 * mm, 8 * mm, f"Generated {date.today().isoformat()} by PS Market Sizer. "
                                  f"{n_over} user override(s) applied. Estimates, not audited figures.")
    _ = (aqua, pink, stb)
    c.showPage()
    c.save()
    return buf.getvalue()


# --------------------------------------------------------------------------- agent knowledge file
def to_agent_markdown(pack: dict, overrides: dict | None, mc: dict) -> str:
    """Plain-text knowledge file for a Copilot Studio (or any) agent."""
    res = engine.run(pack, overrides)
    cur = pack["currency"]
    out = [f"# Market sizing knowledge: {pack['service']} in {pack['geography']} ({pack['base_year']})", "",
           f"Definition: {pack.get('service_definition', '')}", "",
           "## Results (computed by the PS Market Sizer engine, not by AI)",
           f"- TAM bottom-up: {fmt_money(res['bottom_up']['tam'], cur)} per year",
           f"- Realistic range P10-P90: {fmt_money(mc['p10'], cur)} to {fmt_money(mc['p90'], cur)}",
           f"- Top-down cross-check: {fmt_money(res['top_down']['tam'], cur) if res['top_down']['available'] else 'not available'}",
           f"- SAM: {fmt_money(res['sam_som']['sam'], cur)}; SOM: {fmt_money(res['sam_som']['som'], cur)}", "",
           "## Calculation trace"] + [f"- {line}" for line in engine.trace(pack, res)] + ["", "## Inputs"]
    for path, d in engine.flatten_inputs(pack).items():
        out.append(f"- {engine.label_for(pack, path)}: {res['values'].get(path)} {d.get('unit')} "
                   f"[{engine.effective_type(pack, path, overrides)}; source {d.get('source_id') or 'none'}] {d.get('note', '')}")
    out += ["", "## Sources"] + [f"- [{s['id']}] {s['publisher']}, {s['title']} ({s['published']}), accessed {s['accessed']}: {s['url']}. Fact: {s['fact']}"
                                 for s in pack["sources"]]
    out += ["", "## Rules for the agent", "- Quote only the numbers above. Never compute a new TAM; send users to the app for what-ifs.",
            "- Say which inputs are assumptions. Never invent sources."]
    return "\n".join(out)
