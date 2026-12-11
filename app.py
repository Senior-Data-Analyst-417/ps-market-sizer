"""PS Market Sizer: Streamlit app.  Run:  streamlit run app.py

Pages (left navigation panel):
    Size a market:  Start here · The answer · Test assumptions · Evidence & sources
    AI:             AI analyst · Live AI research
    Tools:          Quick calculator · Downloads
    Help:           Help & settings

State lives in plain session keys (pack_id, seg_sel, overrides...). Widgets are re-filled from
those keys on every run and write back through callbacks, so pages never get out of sync.
"""
from __future__ import annotations

import json
import re
from copy import deepcopy

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from tam import ai, cache, engine, exports, research
from tam import theme as T
from tam.packs import catalogue, load_all, validate

st.set_page_config(page_title="PS Market Sizer", page_icon="assets/ps_mark.png", layout="wide",
                   initial_sidebar_state="expanded")
st.markdown(T.CSS, unsafe_allow_html=True)
money = ai.fmt_money
EXAMPLES = [
    "What is the annual TAM for outsourced financial modelling for US private equity firms in 2025?",
    "Annual TAM of tea biscuits in India",
    "How big is the market for outsourced valuations for UK asset managers?",
]


# =========================================================================== state
@st.cache_data
def _packs() -> dict:
    return load_all()


ss = st.session_state
for k_, v_ in (("custom_packs", {}), ("overrides", {}), ("chat", {}), ("ai_out", {}), ("parsed", None),
               ("seg_sel", {}), ("agent_result", None), ("ai_test", None),
               ("qc", {"acc": 5000.0, "acv": 50000.0, "addr": 40.0, "serv": 60.0, "obt": 5.0})):
    ss.setdefault(k_, v_)
PACKS = {**_packs(), **ss.custom_packs}
ss.setdefault("pack_id", "fin-modelling-usa")
if ss.pack_id not in PACKS:
    ss.pack_id = "fin-modelling-usa"


def set_market(pid: str, segments: list[str] | None = None):
    ss.pack_id = pid
    names = [s["name"] for s in PACKS[pid]["segments"]]
    ss.seg_sel[pid] = [s for s in (segments or names) if s in names] or names


def to_widget(d: dict, v):
    if v is None:
        return 0.0
    return round(v * 100, 2) if d.get("unit") == "share" else float(v)


def from_widget(d: dict, v):
    return v / 100 if d.get("unit") == "share" else float(v)


# =========================================================================== the model (computed once per run)
@st.cache_data(show_spinner=False)
def _mc(pack_json: str, ov_json: str):
    return engine.monte_carlo(json.loads(pack_json), json.loads(ov_json))


@st.cache_data(show_spinner=False, max_entries=20)
def _export(kind: str, pack_json: str, ov_json: str):
    p_, o_ = json.loads(pack_json), json.loads(ov_json)
    m_ = _mc(pack_json, ov_json)
    if kind == "xlsx":
        return exports.to_excel(p_, o_, m_)
    if kind == "pdf":
        return exports.to_pdf(p_, o_, m_, str(T.ASSETS / "ps_logo_on_teal.png"))
    return exports.to_agent_markdown(p_, o_, m_)


def build_model() -> dict:
    pid = ss.pack_id
    full = PACKS[pid]
    names = [s["name"] for s in full["segments"]]
    chosen = [n for n in ss.seg_sel.get(pid, names) if n in names] or names
    pack = deepcopy(full)
    pack["segments"] = [s for s in full["segments"] if s["name"] in chosen]
    valid = set(engine.flatten_inputs(pack))
    overrides = {k: v for k, v in ss.overrides.get(pid, {}).items() if k in valid}
    subset = len(pack["segments"]) < len(full["segments"])
    res = engine.run(pack, overrides)
    if subset and res["top_down"]["available"]:
        res["top_down"] = {"available": False, "tam": None, "ftes": None, "missing": ["all customer types selected"]}
        res["method_gap"] = None
    PJ, OJ = json.dumps(pack, sort_keys=True), json.dumps(overrides, sort_keys=True)
    flg = engine.flags(pack, overrides)
    return {"pid": pid, "full": full, "pack": pack, "overrides": overrides, "subset": subset, "res": res,
            "PJ": PJ, "OJ": OJ, "mc": _mc(PJ, OJ), "torn": engine.tornado(pack, overrides), "flg": flg,
            "conf": engine.confidence(pack, overrides), "cur": pack["currency"],
            "n_missing": sum(1 for f in flg if f["level"] == "missing"),
            "fname": f"TAM_{pack['geography'].replace(' ', '_')}_{pack['base_year']}",
            "unit": pack.get("unit_name", "FTE"), "buyer": pack.get("buyer_name", "firms")}


M = build_model()
status = ai.status()


# =========================================================================== shared pieces
def header(title: str, intro: str = ""):
    st.markdown(f"<div class='ps-band'><div><div class='title'>{title}</div><div class='sub'>{intro}</div></div></div>",
                unsafe_allow_html=True)


CHART_CFG = {"displayModeBar": False, "responsive": True}


def plot_layout(fig, h=340):
    fig.update_layout(height=h, margin=dict(l=8, r=16, t=24, b=8), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=T.NAVY, size=11), showlegend=False, hovermode="closest",
                      hoverlabel=dict(bgcolor="white", bordercolor=T.TEAL, font=dict(color=T.NAVY, size=12)),
                      transition=dict(duration=400, easing="cubic-in-out"))
    fig.update_xaxes(gridcolor="#E8F0EE", zeroline=False, linecolor="#D5E3E0")
    fig.update_yaxes(gridcolor="#E8F0EE", zeroline=False, linecolor="#D5E3E0")
    return fig


def chart(fig, h=340):
    st.plotly_chart(plot_layout(fig, h), width="stretch", config=CHART_CFG)


def market_line():
    p = M["pack"]
    who = "all customer types" if not M["subset"] else f"{len(p['segments'])} of {len(M['full']['segments'])} customer types"
    st.markdown(f"<div class='crumb'>Market: <b>{p['service']}</b> · <b>{p['geography']}</b> · {p['base_year']} · {who}</div>",
                unsafe_allow_html=True)


def answer_strip():
    """Compact live answer shown at the top of working pages."""
    bu, mc, cur = M["res"]["bottom_up"], M["mc"], M["cur"]
    st.markdown(f"<div class='strip'><span class='lab'>TAM</span> <b>{money(bu['tam'], cur)}</b>/yr "
                f"<span class='sep'>|</span> likely {money(mc['p10'], cur)}–{money(mc['p90'], cur)} "
                f"<span class='sep'>|</span> SAM {money(M['res']['sam_som']['sam'], cur)} "
                f"<span class='sep'>|</span> SOM {money(M['res']['sam_som']['som'], cur)} "
                f"<span class='sep'>|</span> confidence {M['conf']['grade']}"
                + (f" <span class='sep'>|</span> <span style='color:{T.PINK}'><b>{M['n_missing']} missing</b></span>" if M["n_missing"] else "")
                + "</div>", unsafe_allow_html=True)


FLOW = [("agent", "Ask", "🤖"), ("answer", "Answer", "📊"), ("test", "Adjust", "🎚️"),
        ("evidence", "Evidence", "🔍"), ("analyst", "Analyst", "💬")]
FLOW_HELP = {"agent": "Ask the agent about a new market",
             "answer": "See the TAM, its likely range and how it adds up, in charts",
             "test": "Change prices, shares and customer types; the TAM updates instantly",
             "evidence": "See every source link, date, label and the full arithmetic",
             "analyst": "Ask the AI analyst to explain or challenge the estimate"}


def flow_nav(cur: str, title: str = "Continue"):
    """The guided path through the agent pages: ‹ Back · 1 Ask · 2 Answer · ... · Next ›"""
    keys = [k for k, _, _ in FLOW]
    i = keys.index(cur)
    nxt = FLOW[i + 1][1] if i + 1 < len(FLOW) else None
    st.markdown(f"<div class='flow-title'>{title}</div>", unsafe_allow_html=True)
    box = st.container(key=f"flow_{cur}")
    cols = box.columns([1.15] + [1.25] * len(FLOW) + [1.6], gap="small", vertical_alignment="center")
    target = None
    if cols[0].button("Back", icon=":material/arrow_back:", key=f"fl_{cur}_b", disabled=i == 0, width="stretch",
                      help=f"Go back to {FLOW[i - 1][1]}" if i else None):
        target = keys[i - 1]
    for j, (k, lab, ic) in enumerate(FLOW):
        if cols[j + 1].button(f"{ic} {lab}", key=f"fl_{cur}_{k}", width="stretch", help=FLOW_HELP[k] + (" (you are here)" if j == i else ""),
                              type="primary" if j == i else "secondary", disabled=j == i):
            target = k
    if cols[-1].button(f"Next: {nxt}" if nxt else "Done", icon=":material/arrow_forward:" if nxt else ":material/check:",
                       key=f"fl_{cur}_n", disabled=nxt is None, type="primary", width="stretch",
                       help=FLOW_HELP[keys[i + 1]] if nxt else None):
        target = keys[i + 1]
    if target:
        st.switch_page(PAGES[target])


def next_step(page, label):  # kept for compatibility
    st.page_link(page, label=label, icon="➡️")


# =========================================================================== pager (◀ 1 2 3 ▶)
def pager(key: str, titles: list[str], where: str = "top") -> int:
    n = len(titles)
    i = min(ss.get(key, 0), n - 1)

    def go(k):
        ss[key] = max(0, min(n - 1, k))

    if where == "top":
        st.markdown(f"<div class='pager-title'>{i + 1} of {n} · <b>{titles[i]}</b></div>", unsafe_allow_html=True)
    box = st.container(key=f"pager_{key}_{where}")
    cols = box.columns([1.3] + [0.75] * n + [1.3, max(1.0, 9 - n)], gap="small")
    cols[0].button("◀ Prev", key=f"{key}_{where}_prev", on_click=go, args=(i - 1,), disabled=i == 0, width="stretch")
    for j in range(n):
        cols[j + 1].button(str(j + 1), key=f"{key}_{where}_{j}", on_click=go, args=(j,), width="stretch",
                           type="primary" if j == i else "secondary", help=titles[j])
    cols[n + 1].button("Next ▶", key=f"{key}_{where}_next", on_click=go, args=(i + 1,), disabled=i == n - 1, width="stretch")
    return i


# =========================================================================== PAGE: Market agent
SUGGESTIONS = [
    "Annual TAM of tea biscuits in India",
    "Market size for online yoga subscriptions in the United Kingdom",
    "Total addressable market for electric scooters in Germany",
]


def run_agent(q: str, clarified: bool = False):
    """Question -> ready-made market, or a fresh library entry, or live research.

    Broad questions ('passenger vehicles') get a follow-up question with narrower choices first."""
    with st.status("The agent is working on your question...", expanded=True) as box:
        box.write("Reading your question")
        parsed = ai.parse_question(q, catalogue(_packs()))
        ss.parsed = parsed
        if parsed.get("pack_id"):
            set_market(parsed["pack_id"], parsed["segments"])
            box.update(label="Found it in the ready-made data", state="complete", expanded=False)
            ss.agent_result = {"kind": "ready", "pid": parsed["pack_id"]}
            return
        svc = re.sub(r"^(what (is|would be) (the )?)?(annual |total )?(tam|market size|total addressable market|market)( of| for)?\s+",
                     "", (parsed.get("service_text") or "").strip(), flags=re.I).strip()
        geo = (parsed.get("geography_text") or "").strip()
        if not svc or not geo:
            box.update(label="I need a little more detail", state="error", expanded=False)
            ss.agent_result = {"kind": "need", "svc": svc, "geo": geo}
            return
        opts = [str(o).strip() for o in (parsed.get("options") or []) if str(o).strip()][:4]
        if parsed.get("needs_clarification") and opts and not clarified:
            box.update(label="One quick question before I research", state="complete", expanded=False)
            ss.agent_result = {"kind": "clarify", "svc": svc, "geo": geo, "cust": parsed.get("customer_text", ""),
                               "question": parsed.get("clarify_question") or f"Which part of the {svc} market do you mean?",
                               "options": opts}
            return
        box.write(f"Looking for **{svc}** in **{geo}** in the market library")
        hit = cache.find(svc, geo)
        if hit and cache.is_fresh(hit):
            ss.custom_packs[hit["pack"]["id"]] = hit["pack"]
            PACKS[hit["pack"]["id"]] = hit["pack"]
            set_market(hit["pack"]["id"])
            box.update(label="Found it in the market library (researched recently)", state="complete", expanded=False)
            ss.agent_result = {"kind": "library", "pid": hit["pack"]["id"], "saved_at": hit["saved_at"]}
            return
        box.write("Not in the library" + (" (the saved version is out of date)" if hit else "") + ": researching live")
        result = research.research_market(svc, geo, parsed.get("customer_text", ""), progress=lambda m: box.write(m))
        if not result["pack"] or validate(result["pack"]):
            box.update(label="Research could not finish", state="error", expanded=False)
            ss.agent_result = {"kind": "failed", "log": result["log"]}
            return
        p = result["pack"]
        tam = engine.run(p)["bottom_up"]["tam"]
        if tam > 0:  # only keep complete results in the shared library
            cache.save(svc, geo, p, tam)
        ss.custom_packs[p["id"]] = p
        PACKS[p["id"]] = p
        set_market(p["id"])
        box.update(label="Research finished", state="complete", expanded=False)
        ss.agent_result = {"kind": "research", "pid": p["id"]}


def page_agent():
    header("Market agent", "Ask about any market. The agent checks saved data first, then researches live sources.")
    ss.setdefault("agent_q", "")

    def use(sug):
        ss.agent_q = sug

    st.markdown("<div class='hint'>Try one of these, or write your own:</div>", unsafe_allow_html=True)
    with st.container(key="sugs"):
        cols = st.columns(3, gap="medium")
        for c, sug in zip(cols, SUGGESTIONS):
            c.button(f"💡 {sug}", key=f"sug_{sug}", on_click=use, args=(sug,), width="stretch")
    with st.form("agent_form", border=True):
        q = st.text_area("Your question", key="agent_q", height=90, label_visibility="collapsed",
                         placeholder="Type a market question, e.g. 'What is the annual TAM of premium coffee pods in Japan?'")
        go_ = st.form_submit_button("Ask the agent  ➜", type="primary")
    st.markdown("<div class='hint'>Name the <b>product or service</b> and the <b>country</b>. Add the customers if you know them "
                "(e.g. 'for households', 'for hospitals').</div>", unsafe_allow_html=True)
    if go_:
        if not q.strip():
            st.warning("Type a question first, or click one of the suggestions.")
        else:
            run_agent(q.strip())
            st.rerun()
    follow = ss.pop("agent_go", None)
    if follow:
        run_agent(follow, clarified=True)
        st.rerun()

    r = ss.get("agent_result")
    if not r:
        return
    if r["kind"] == "clarify":
        def pick(text):
            ss.agent_q = text
            ss.agent_go = text

        cust = f" for {r['cust']}" if r.get("cust") else ""
        with st.container(border=True, key="clarify"):
            st.markdown(f"<div class='ask'>🤖 {r['question']}</div>", unsafe_allow_html=True)
            choices = r["options"] + [f"The whole {r['svc']} market (all types)"]
            cols = st.columns(len(choices), gap="small")
            for c, o in zip(cols, choices):
                text = (f"Annual TAM of {r['svc']} (all types combined){cust} in {r['geo']}" if o.startswith("The whole")
                        else f"Annual TAM of {o}{cust} in {r['geo']}")
                c.button(o, key=f"opt_{o}", on_click=pick, args=(text,), width="stretch",
                         type="primary" if o.startswith("The whole") else "secondary")
        return
    if r["kind"] == "need":
        missing = " and ".join(x for x, v in (("the product or service", r["svc"]), ("the country", r["geo"])) if not v)
        st.warning(f"Please add {missing} to your question, for example: *'Annual TAM of {r['svc'] or 'premium coffee pods'} "
                   f"in {r['geo'] or 'Japan'}'*.")
        return
    if r["kind"] == "failed":
        st.error("The agent could not finish the research this time. Please try again in a minute.")
        with st.expander("What happened"):
            st.code("\n".join(r["log"]), language=None)
        return
    if r.get("pid") != M["pid"]:
        return
    p, bu, mc, cur = M["pack"], M["res"]["bottom_up"], M["mc"], M["cur"]
    where = {"ready": "From the ready-made data", "library": "From the market library",
             "research": "Researched live just now"}[r["kind"]]
    n_src = sum(1 for path in engine.flatten_inputs(p) if engine.effective_type(p, path, M["overrides"]) in ("sourced", "derived"))
    st.markdown(f"""<div class='hero'>
<div class='tag'>{where}</div>
<div class='big'>{money(bu['tam'], cur)} <span>per year</span></div>
<div class='sentence'>Total addressable market for <b>{p['service'].lower()}</b> in <b>{p['geography']}</b> ({p['base_year']}).
Most likely between <b>{money(mc['p10'], cur)}</b> and <b>{money(mc['p90'], cur)}</b>. {n_src} input(s) come from public sources;
the rest are labelled assumptions you can change.</div></div>""", unsafe_allow_html=True)
    if bu["tam"] <= 0:
        st.warning("Some inputs could not be found, so the TAM can't be calculated yet. Open **Adjust the assumptions** "
                   "and fill in the pink 'Missing' boxes, or ask again with a more specific product.")
    flow_nav("agent", "Explore this result")


# =========================================================================== PAGE: Market library
def page_library():
    header("Market library", "Ready-made markets and the last 10 markets the agent researched")
    st.markdown("#### Recently researched")
    st.markdown(f"<div class='hint'>Shared by everyone using the tool. A saved market is reused for {cache.ttl_hours():.0f} hours, "
                "then the agent researches it again so new reports are picked up.</div>", unsafe_allow_html=True)
    entries = cache.recent()
    if not entries:
        st.info("Nothing researched yet. Ask the **Market agent** about any market and it will appear here.")

    def open_entry(e):
        ss.custom_packs[e["pack"]["id"]] = e["pack"]
        PACKS[e["pack"]["id"]] = e["pack"]
        set_market(e["pack"]["id"])

    for row in range(0, len(entries), 2):
        cols = st.columns(2, gap="medium")
        for col, e in zip(cols, entries[row:row + 2]):
            with col, st.container(border=True):
                hrs = cache.age_hours(e)
                fresh = cache.is_fresh(e)
                age = f"{hrs * 60:.0f} min ago" if hrs < 1 else f"{hrs:.0f} h ago" if hrs < 48 else f"{hrs / 24:.0f} days ago"
                st.markdown(f"<div class='lib-title'>{e['service'].capitalize()} · {e['geography'].title()}</div>"
                            f"<div class='lib-tam'>{money(e['tam'])}<span> per year</span></div>"
                            f"<div class='small'>Researched {age} · "
                            f"{'<span style=\"color:#25635C\"><b>up to date</b></span>' if fresh else '<span style=\"color:#F11576\"><b>out of date</b></span>'}"
                            "</div>", unsafe_allow_html=True)
                b1, b2 = st.columns(2)
                if b1.button("Open", key=f"open_{e['key']}", width="stretch", type="primary"):
                    open_entry(e)
                    st.switch_page(PAGES["answer"])
                if b2.button("Research again", key=f"redo_{e['key']}", width="stretch"):
                    ss.agent_q = f"Annual TAM of {e['service']} in {e['geography']}"
                    cache.remove(e["key"])
                    st.switch_page(PAGES["agent"])
    st.markdown("#### Ready-made markets")
    st.markdown("<div class='hint'>Hand-built with checked public sources. Choose a market and the customer types to include.</div>",
                unsafe_allow_html=True)
    ready = _packs()
    cols = st.columns(2, gap="medium")
    for i, (pid, pk) in enumerate(ready.items()):
        with cols[i % 2], st.container(border=True):
            t = engine.run(pk)["bottom_up"]["tam"]
            st.markdown(f"<div class='lib-title'>{pk['service']} · {pk['geography']}</div>"
                        f"<div class='lib-tam'>{money(t)}<span> per year (all customer types)</span></div>",
                        unsafe_allow_html=True)
            names = [s["name"] for s in pk["segments"]]
            sel = st.multiselect("Customer types", names, default=ss.seg_sel.get(pid, names), key=f"lib_segs_{pid}",
                                 label_visibility="collapsed")
            if st.button("Open", key=f"open_ready_{pid}", width="stretch", type="primary"):
                set_market(pid, sel or names)
                st.switch_page(PAGES["answer"])


# =========================================================================== PAGE: The answer (paged)
def page_answer():
    header("The answer", "One number, how sure we are, and how it adds up")
    market_line()
    p, res, mc, cur = M["pack"], M["res"], M["mc"], M["cur"]
    bu, td, sm = res["bottom_up"], res["top_down"], res["sam_som"]
    who = "all customer types" if not M["subset"] else ", ".join(s["name"].split(" (")[0].lower() for s in p["segments"])
    hl, hr = st.columns([3, 1], gap="medium")
    with hl:
        st.markdown(f"""<div class='hero'>
<div class='big'>{money(bu['tam'], cur)} <span>per year</span></div>
<div class='sentence'>Estimated total addressable market for <b>{p['service'].lower()}</b> in <b>{p['geography']}</b>
({p['base_year']}, {who}). Most likely between <b>{money(mc['p10'], cur)}</b> and <b>{money(mc['p90'], cur)}</b>.</div>
</div>""", unsafe_allow_html=True)
    with hr:
        st.download_button("⬇ One-page PDF", _export("pdf", M["PJ"], M["OJ"]), f"{M['fname']}.pdf", "application/pdf",
                           width="stretch", type="primary")
        st.download_button("⬇ Excel model", _export("xlsx", M["PJ"], M["OJ"]), f"{M['fname']}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
    gap_txt = (f"{res['method_gap']:+.0%} vs the main estimate" if res["method_gap"] is not None
               else "select all customer types to compare" if M["subset"] else "no second method for this market")
    cards = [("Cross-check (2nd method)", money(td["tam"], cur) if td["available"] else "n/a", gap_txt),
             ("Serviceable market (SAM)", money(sm["sam"], cur), f"{sm['serviceable_share']:.0%} of TAM you can serve today"),
             ("Obtainable in 3 years (SOM)", money(sm["som"], cur), f"{sm['obtainable_share']:.0%} of SAM"),
             ("Data confidence", M["conf"]["grade"], f"{M['conf']['evidence_share']:.0%} of inputs from public sources")]
    for col, (lab, val, sub) in zip(st.columns(4), cards):
        col.markdown(f"<div class='kpi'><div class='lab'>{lab}</div><div class='val'>{val}</div><div class='sub'>{sub}</div></div>",
                     unsafe_allow_html=True)
    if M["n_missing"]:
        st.markdown(f"<div class='flag missing' style='margin-top:10px'><b>{M['n_missing']} input(s) missing.</b> Those parts are left out, "
                    "so treat the TAM as a minimum. Fill them in on <b>Test assumptions</b>.</div>", unsafe_allow_html=True)
    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
    titles = ["How each customer type adds up", "How sure we are", "From TAM to what you can win", "The formula, line by line",
              f"Data gaps and caveats ({len(M['flg'])})"]
    i = pager("pg_answer", titles)
    segs = [r for r in bu["segments"] if not r.missing]
    total = bu["tam"] or 1
    pr = bu["price_per_fte"] or 0
    ptxt = money(pr, cur) if pr >= 1000 else f"${pr:,.2f}"
    with st.container(border=True):
        if i == 0:
            st.markdown("<div class='chart-note'>Each bar is one customer type; together they make the total. Hover a bar for its working.</div>",
                        unsafe_allow_html=True)
            if segs:
                ss_ = sorted(segs, key=lambda r: r.tam, reverse=True)
                names = [r.name.split(" (")[0] for r in ss_] + ["Total TAM"]
                vals = [r.tam for r in ss_] + [0]
                hover = [f"<b>{r.name}</b><br>{r.firms:,.0f} {M['buyer']} × {r.need_share:.0%} buy × {r.fte_per_firm:g} {M['unit']}"
                         f"<br>× {ptxt} each = <b>{money(r.tam, cur)}</b><br>{r.tam / total:.0%} of the TAM" for r in ss_]
                hover.append(f"<b>Total TAM {money(bu['tam'], cur)}</b><br>per year, base case")
                fig = go.Figure(go.Waterfall(
                    orientation="h", y=names, x=vals, measure=["relative"] * len(ss_) + ["total"],
                    text=[money(v, cur) for v in vals[:-1]] + [money(bu["tam"], cur)], textposition="outside",
                    hovertext=hover, hoverinfo="text", connector=dict(line=dict(color="#C9DAD7", width=1, dash="dot")),
                    increasing=dict(marker=dict(color=T.AQUA)), totals=dict(marker=dict(color=T.TEAL))))
                fig.update_yaxes(autorange="reversed")
                fig.update_xaxes(tickprefix="$", tickformat="~s", range=[0, bu["tam"] * 1.22])
                chart(fig, 110 + 54 * len(names))
            missing_segs = [r.name for r in bu["segments"] if r.missing]
            if missing_segs:
                st.markdown(f"<div class='flag missing'>Not included yet (missing data): {', '.join(missing_segs)}</div>",
                            unsafe_allow_html=True)
        elif i == 1:
            import numpy as np
            st.markdown(f"<div class='chart-note'>3,000 simulations of the assumptions. The aqua area is the <b>likely range "
                        f"{money(mc['p10'], cur)}–{money(mc['p90'], cur)}</b>, where 80% of them land. Hover the curve for detail.</div>",
                        unsafe_allow_html=True)
            draws = np.array(mc["draws"])
            counts, edges = np.histogram(draws, bins=24)
            counts = np.convolve(counts, [0.25, 0.5, 0.25], mode="same")
            mids = (edges[:-1] + edges[1:]) / 2
            share = counts / counts.sum()
            below = np.cumsum(counts) / counts.sum()
            inband = (mids >= mc["p10"]) & (mids <= mc["p90"])
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=mids, y=share, mode="lines", line=dict(color="#A4C9C3", width=1.5, shape="spline"),
                                     fill="tozeroy", fillcolor="rgba(164,201,195,0.25)", hoverinfo="skip"))
            fig.add_trace(go.Scatter(x=mids[inband], y=share[inband], mode="lines", line=dict(color=T.AQUA, width=2.5, shape="spline"),
                                     fill="tozeroy", fillcolor="rgba(1,198,178,0.35)", customdata=np.stack([below[inband] * 100], axis=-1),
                                     hovertemplate="TAM %{x:$,.3s}<br>%{customdata[0]:.0f}% of simulations are lower<extra></extra>"))
            ymax = share.max() * 1.25
            fig.add_vline(x=bu["tam"], line_color=T.TEAL, line_width=2)
            fig.add_annotation(x=bu["tam"], y=ymax, text=f"<b>Base {money(bu['tam'], cur)}</b>", showarrow=False, yanchor="bottom",
                               xanchor="right", xshift=-6, font=dict(color=T.TEAL, size=12), bgcolor="rgba(255,255,255,0.85)")
            if td["available"]:
                fig.add_vline(x=td["tam"], line_color=T.NAVY, line_width=1.5, line_dash="dash")
                fig.add_annotation(x=td["tam"], y=ymax * 1.08, text=f"Cross-check {money(td['tam'], cur)}", showarrow=False,
                                   yanchor="bottom", xanchor="left", xshift=6, font=dict(color=T.NAVY, size=11), bgcolor="rgba(255,255,255,0.85)")
            fig.update_yaxes(visible=False, range=[0, ymax * 1.3])
            fig.update_xaxes(tickprefix="$", tickformat="~s", title=dict(text="TAM per year", font=dict(size=11)))
            chart(fig, 380)
        elif i == 2:
            st.markdown("<div class='chart-note'>TAM is everyone who could buy. SAM is the part you can serve today. "
                        "SOM is what you could realistically win in 3 years. Change the shares on Test assumptions.</div>",
                        unsafe_allow_html=True)
            fig = go.Figure(go.Funnel(
                y=["TAM", "SAM", "SOM"], x=[bu["tam"], sm["sam"], sm["som"]],
                marker=dict(color=[T.TEAL, T.AQUA, T.NAVY]), connector=dict(fillcolor="#E3F3F0", line=dict(color="#C9DAD7", width=1)),
                texttemplate="%{y}  %{customdata}", customdata=[money(bu["tam"], cur), money(sm["sam"], cur), money(sm["som"], cur)],
                hovertext=["Everyone who could buy", f"{sm['serviceable_share']:.0%} you can serve today",
                           f"{sm['obtainable_share']:.0%} of SAM, winnable in 3 years"], hoverinfo="text"))
            chart(fig, 320)
        elif i == 3:
            st.markdown("<div class='chart-note'>Every customer type, multiplied out. The bar shows its share of the TAM.</div>",
                        unsafe_allow_html=True)
            u, b = M["unit"], M["buyer"]
            u1 = u.rstrip("s") if u.endswith("s") and len(u) > 3 else u
            st.dataframe(pd.DataFrame([{
                "Customer type": r.name, b.capitalize(): "missing" if r.firms is None else f"{r.firms:,.0f}",
                "× Share that buys": "–" if r.need_share is None else f"{r.need_share:.0%}",
                f"× {u} per buyer per year": "–" if r.fte_per_firm is None else f"{r.fte_per_firm:g}",
                f"× Price per {u1}": ptxt if pr else "missing", "= TAM": "missing data" if r.missing else money(r.tam, cur),
                "Share of TAM": 0.0 if r.missing else r.tam / total} for r in bu["segments"]]),
                hide_index=True, width="stretch",
                column_config={"Share of TAM": st.column_config.ProgressColumn("Share of TAM", format="percent", min_value=0, max_value=1)})
            if "shared.onshore_wage" in res["values"]:
                st.caption(f"Price per FTE = onshore analyst cost {money(res['values']['shared.onshore_wage'], cur)} × outsourced price "
                           f"ratio {res['values']['shared.offshore_price_ratio']:.0%}. FTE = one full-time analyst's work for a year.")
        else:
            st.markdown("<div class='chart-note'>What we don't know yet, and what to keep in mind before presenting the number.</div>",
                        unsafe_allow_html=True)
            for f in M["flg"] or [{"level": "caveat", "text": "No missing data or caveats."}]:
                st.markdown(f"<div class='flag {f['level']}'><b>{f['level'].title()}</b> · {f['text']}</div>", unsafe_allow_html=True)
    pager("pg_answer", titles, where="bottom")
    flow_nav("answer")


# =========================================================================== PAGE: Evidence (paged)
def page_evidence():
    header("Evidence & sources", "Proof behind every number: links, dates, labels and the arithmetic")
    market_line()
    pack, res, cur = M["pack"], M["res"], M["cur"]
    titles = ["Sources and links", "Every input and how sure we are", "The arithmetic", "Two methods compared", "Simulation"]
    if pack.get("research_log"):
        titles.append("How the agent researched")
    i = pager("pg_evidence", titles)
    with st.container(border=True):
        if i == 0:
            st.markdown("<div class='chart-note'>Every external number, with its link and the date it was checked.</div>", unsafe_allow_html=True)
            st.dataframe(pd.DataFrame([{"ID": s["id"], "Publisher": s["publisher"], "Fact used": s["fact"], "Published": s["published"],
                                        "Checked": s["accessed"], "Link": s["url"]} for s in pack["sources"]]),
                         hide_index=True, width="stretch",
                         column_config={"Link": st.column_config.LinkColumn("Link", display_text="open ↗"),
                                        "Fact used": st.column_config.TextColumn(width="large")})
        elif i == 1:
            st.markdown(" ".join(T.badge(t) for t in T.BADGE), unsafe_allow_html=True)
            rows = []
            for path, d in engine.flatten_inputs(pack).items():
                v = res["values"].get(path)
                rows.append({"Input": engine.label_for(pack, path),
                             "Value": "missing" if v is None else (f"{v:.0%}" if d.get("unit") == "share" else f"{v:,.0f}" if v >= 100 else f"{v:g}"),
                             "Evidence": T.BADGE[engine.effective_type(pack, path, M["overrides"])][2],
                             "Source": d.get("source_id") or "", "Note": d.get("note", "")})

            def colour(val):
                fg, bg, _ = next((b for b in T.BADGE.values() if b[2] == val), ("#000", "#fff", ""))
                return f"background-color:{bg};color:{fg};font-weight:600"
            st.dataframe(pd.DataFrame(rows).style.map(colour, subset=["Evidence"]), hide_index=True, width="stretch",
                         column_config={"Note": st.column_config.TextColumn(width="large")})
        elif i == 2:
            st.markdown("<div class='chart-note'>Check any line with a calculator.</div>", unsafe_allow_html=True)
            st.code("\n".join(engine.trace(pack, res)), language=None)
        elif i == 3:
            td = res["top_down"]
            if td["available"]:
                g = res["method_gap"]
                verdict = "agree closely" if abs(g) < 0.15 else "broadly agree" if abs(g) < 0.35 else "disagree: check before presenting"
                st.markdown(f"Main estimate **{money(res['bottom_up']['tam'], cur)}** vs cross-check **{money(td['tam'], cur)}**: "
                            f"they **{verdict}** ({g:+.0%}).\n\n- **Main (bottom-up):** count customers and multiply by what each could buy.\n"
                            f"- **Cross-check (top-down):** start from {res['values']['td.analyst_jobs']:,.0f} analyst jobs and take the "
                            "share that could move to a provider.\n\nBoth use the same price, so they check volume, not price.")
            else:
                st.info("No second method for this market" + ("" if not M["subset"] else " (select all customer types to compare)") + ".")
        elif i == 4:
            mc = M["mc"]
            fig = go.Figure(go.Histogram(x=mc["draws"], nbinsx=45, marker_color=T.AQUA, opacity=0.85))
            for lab, x, colr in (("P10", mc["p10"], T.NAVY), ("P50", mc["p50"], T.TEAL), ("P90", mc["p90"], T.NAVY)):
                fig.add_vline(x=x, line_dash="dash", line_color=colr, annotation_text=f"{lab} {money(x, cur)}", annotation_position="top")
            fig.update_xaxes(tickprefix="$", tickformat="~s")
            chart(fig, 340)
            st.caption("Each uncertain input is drawn between its low and high values; results repeat exactly each time.")
        else:
            st.markdown("<div class='chart-note'>Every step the agent took, and every page it read.</div>", unsafe_allow_html=True)
            st.code("\n".join(pack["research_log"]), language=None)
            ev = pack.get("research_evidence") or []
            if ev:
                st.dataframe(pd.DataFrame([{"ID": e["id"], "Source": e["kind"], "Title": e["title"], "Link": e["url"],
                                            "Excerpt": e["excerpt"]} for e in ev]), hide_index=True, width="stretch",
                             column_config={"Link": st.column_config.LinkColumn(display_text="open ↗"),
                                            "Excerpt": st.column_config.TextColumn(width="large")})
    pager("pg_evidence", titles, where="bottom")
    flow_nav("evidence")


# =========================================================================== PAGE: How to use
def page_guide():
    header("How to use", "A two-minute guide to sizing a market with the tool")
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("#### Size a market in 4 steps")
        st.markdown("1. **Market agent:** type your question, or click a suggestion, then press **Ask the agent**.\n"
                    "2. **The answer:** read the TAM, its likely range and how it adds up. Use ◀ 1 2 3 ▶ to move between views.\n"
                    "3. **Test assumptions:** move the biggest levers; the answer updates instantly.\n"
                    "4. **Evidence & sources:** open every link and see what is sourced and what is assumed. "
                    "Then download the **PDF** or **Excel** model.")
        st.markdown("#### Writing a good question")
        st.markdown("- Always name the **product or service** and the **country**.\n"
                    "- Add the **customers** if you know them: *for households*, *for hospitals*, *for SMEs*.\n"
                    "- Good: *Annual TAM of premium coffee pods for households in Japan*\n"
                    "- Too vague: *How big is coffee?*")
        st.markdown("#### Where the answer comes from")
        st.markdown("- **Ready-made markets:** hand-built with checked public sources.\n"
                    "- **Market library:** markets researched in the last 24 hours, reused instantly.\n"
                    "- **Live research:** the agent reads official statistics (World Bank) and public pages, then builds the market. "
                    "A number counts as sourced only if it is found, word for word, in the page it came from.")
    with c2:
        st.markdown("#### Words used")
        st.markdown("- **TAM:** total yearly spend if every possible customer bought.\n"
                    "- **SAM:** the part you can serve today. **SOM:** the part you can realistically win in 3 years.\n"
                    "- **Likely range:** 80% of 3,000 simulations land inside it.\n"
                    "- **FTE:** one full-time analyst's work for a year (financial-modelling markets).")
        st.markdown("#### Evidence labels")
        meanings = {"sourced": "public statistic with a link and date", "derived": "arithmetic on sourced figures",
                    "proxy": "a stand-in from another market or a total used as an estimate", "assumption": "a judgement; change it",
                    "missing": "no value yet; the TAM leaves it out", "override": "a value you changed"}
        for t in T.BADGE:
            st.markdown(f"{T.badge(t)} {meanings[t]}", unsafe_allow_html=True)
        st.markdown("#### Good to know")
        st.markdown("- The AI never calculates the TAM; plain, checkable arithmetic does.\n"
                    "- Shares and amounts per buyer are usually assumptions: check them before presenting.\n"
                    "- Refreshing the browser starts a new session; your changes reset.\n"
                    "- Don't type client names or confidential data into the tool.")
    if st.query_params.get("admin") == "1":
        st.divider()
        st.markdown("#### Admin: AI connection")
        st.markdown(f"Providers in order: **{' → '.join(status['chain'])}**")
        if st.button("Test the AI connection"):
            ss.ai_test = ai.test_connection()
        for t in ss.ai_test or []:
            (st.success if t["ok"] else st.error)(f"**{t['provider']}** ({t['model']}): {t['detail']}")
        for e in ai.LAST_ERRORS:
            st.code(e, language=None)


# =========================================================================== PAGE: Test assumptions
def page_test():
    header("Test assumptions", "Move a slider and the answer updates instantly")
    market_line()
    answer_strip()
    pack, pid = M["pack"], M["pid"]
    names = [s_["name"] for s_ in M["full"]["segments"]]
    if len(names) > 1:
        ss["w_segs"] = ss.seg_sel.get(pid, names)

        def _on_segs():
            ss.seg_sel[pid] = ss.w_segs or names

        st.multiselect("Customer types to include", names, key="w_segs", on_change=_on_segs,
                       help="Remove the customer types you don't serve. Removing all of them shows the whole market.")
    defs = engine.flatten_inputs(pack)
    base_vals = engine.resolve(pack, None)

    def _on_change(path, key):
        d = defs[path]
        v = from_widget(d, ss[key])
        base = base_vals.get(path)
        ov = ss.overrides.setdefault(pid, {})
        if (base is None and v == 0) or (base is not None and abs(v - base) <= 1e-9):
            ov.pop(path, None)
        else:
            ov[path] = v

    def control(path: str):
        d = defs[path]
        key = f"w|{pid}|{path}"
        ss[key] = to_widget(d, M["overrides"].get(path, base_vals.get(path)))
        unit = d.get("unit")
        label = engine.label_for(pack, path) if path.startswith("seg.") else d["label"]
        rng = ""
        if d.get("low") is not None and d.get("high") is not None and d["low"] != d["high"]:
            f_ = (lambda x: f"{x:.0%}") if unit == "share" else (lambda x: f"{x:,.0f}" if x >= 100 else f"{x:g}")
            rng = f" · suggested {f_(d['low'])}–{f_(d['high'])}"
        src = f" · source {d['source_id']}" if d.get("source_id") else ""
        st.markdown(f"<div class='ctl'>{T.badge(engine.effective_type(pack, path, M['overrides']))} "
                    f"<span class='small'>{rng}{src}</span></div>", unsafe_allow_html=True)
        effect = ("Higher value → bigger TAM." if not path.startswith("ss.") else
                  "Changes SAM/SOM only, not the TAM.")
        kw = dict(key=key, on_change=_on_change, args=(path, key),
                  help=f"{effect} {d.get('note') or ''}".strip())
        if unit == "share":
            top = max(float(ss[key] or 0), (d.get("high") or 0) * 100) * 2.5
            hi = next((h for h in (2.0, 5.0, 10.0, 20.0, 50.0, 100.0) if h >= top), 100.0)
            st.slider(label, 0.0, hi, step=hi / 200, format="%.2f%%" if hi <= 5 else ("%.1f%%" if hi <= 20 else "%.0f%%"), **kw)
        elif unit == "FTE":
            st.slider(label, 0.0, 10.0, step=0.25, format="%.2f FTE", **kw)
        else:
            small = not path.endswith(".count") and (base_vals.get(path) or 0) < 100
            st.number_input(label, min_value=0.0, step=0.01 if small else (10.0 if unit in ("firms", "funds") else 1000.0),
                            format="%.2f" if small else "%.0f", **kw)

    levers = [t["path"] for t in M["torn"][:4]]
    missing = [p_ for p_, v_ in base_vals.items() if v_ is None and p_ in defs]
    if missing:
        st.markdown("##### :material/error: Fill in missing data")
        st.caption("These inputs could not be found. Type a value to complete the TAM.")
    for r0 in range(0, len(missing), 2):
        cols = st.columns(2, gap="medium")
        for c_, p_ in zip(cols, missing[r0:r0 + 2]):
            with c_, st.container(border=True):
                control(p_)
    st.markdown("##### :material/tune: Biggest levers")
    st.caption("The inputs that move the TAM most. Hover the ⓘ on each one to see what it does.")
    for r0 in range(0, len(levers), 2):
        cols = st.columns(2, gap="medium")
        for c_, p_ in zip(cols, levers[r0:r0 + 2]):
            with c_, st.container(border=True):
                control(p_)
    st.markdown("##### :material/target: From TAM to what you can win")
    st.caption("SAM = the part you can serve today. SOM = the part you can realistically win in 3 years.")
    cols = st.columns(2, gap="medium")
    for i, p_ in enumerate(["ss.serviceable_share", "ss.obtainable_share"]):
        with cols[i], st.container(border=True):
            control(p_)
    shown = set(levers) | set(missing) | {"ss.serviceable_share", "ss.obtainable_share"}
    rest = [p_ for p_ in defs if p_ not in shown]
    with st.expander(f"All other inputs ({len(rest)})", icon=":material/list:"):
        for r0 in range(0, len(rest), 2):
            cols = st.columns(2, gap="medium")
            for c_, p_ in zip(cols, rest[r0:r0 + 2]):
                with c_:
                    control(p_)
    c1, c2 = st.columns([1, 3])
    if c1.button("Reset my changes", icon=":material/restart_alt:", help="Put every input back to the agent's original value", disabled=not M["overrides"], width="stretch"):
        ss.overrides[pid] = {}
        st.rerun()
    if M["overrides"]:
        c2.caption(f"You changed {len(M['overrides'])} input(s). They are marked 'Your input'.")
    with st.expander("Why these levers? Effect of each input on the TAM"):
        top = list(reversed(M["torn"][:8]))
        base = M["res"]["bottom_up"]["tam"]
        fig = go.Figure()
        for side, colr in (("tam_low", T.PINK), ("tam_high", T.AQUA)):
            fig.add_trace(go.Bar(y=[t["label"] for t in top], x=[t[side] - base for t in top], base=base, orientation="h",
                                 marker_color=colr, customdata=[money(t[side], M["cur"]) for t in top],
                                 hovertemplate="%{customdata}<extra></extra>"))
        fig.add_vline(x=base, line_color=T.NAVY, line_width=1)
        fig.update_layout(barmode="overlay")
        fig.update_xaxes(tickprefix="$", tickformat="~s")
        chart(fig, 70 + 34 * len(top))
        st.caption("Pink: TAM with that one input at its low end. Aqua: at its high end. Everything else stays at the base case.")
    flow_nav("test")


# =========================================================================== PAGE: AI analyst
def page_analyst():
    header("AI analyst", "Explains and challenges the current estimate. The engine does all the maths.")
    flow_nav("analyst", "Where you are")
    market_line()
    answer_strip()
    pack, res, pid = M["pack"], M["res"], M["pid"]
    out = ss.ai_out.setdefault(pid, {})
    fp = M["PJ"] + M["OJ"]
    b1, b2 = st.columns(2)
    if b1.button("💬 Explain this TAM simply", width="stretch"):
        with st.spinner("Writing an explanation..."):
            out["explain"] = (*ai.explain(pack, res, M["flg"], M["mc"], M["overrides"]), fp)
    if b2.button("🧐 Challenge it like an investor", width="stretch", type="primary"):
        with st.spinner("Playing the sceptical investor..."):
            out["challenge"] = (*ai.challenge(pack, res, M["flg"], M["torn"], M["mc"], M["overrides"]), fp)
    for key_, title in (("explain", "Explanation"), ("challenge", "Investor challenge")):
        if key_ in out:
            text, prov, f_ = out[key_]
            with st.container(border=True):
                st.markdown(f"**{title}**")
                if f_ != fp:
                    st.warning("Inputs have changed since this was written. Click the button again to refresh it.")
                st.markdown(text)
    st.markdown("#### Ask a question or test a what-if")
    st.caption("Try: *What if private equity firms need 3 FTE each?* · *Which inputs are weakest?* · *Where does the biggest count come from?*")
    hist = ss.chat.setdefault(pid, [])
    with st.container(height=380, border=True):
        if not hist:
            st.markdown("<span class='small'>No questions yet.</span>", unsafe_allow_html=True)
        for m in hist:
            with st.chat_message(m["role"], avatar="assets/ps_mark.png" if m["role"] == "assistant" else None):
                st.markdown(m["content"])
                if m.get("meta") and "change applied" in m["meta"]:
                    st.caption("Change applied. Undo it on Test assumptions.")
    prompt = st.chat_input("Ask about this market, or test a what-if")
    if prompt:
        hist.append({"role": "user", "content": prompt})
        editable = engine.flatten_inputs(pack)
        with st.spinner("Thinking..."):
            r_ = ai.chat([{"role": m["role"], "content": m["content"]} for m in hist], pack, res, M["flg"], M["mc"],
                         M["overrides"], editable)
        meta = r_["provider"]
        if r_["actions"]:
            before = res["bottom_up"]["tam"]
            trial = {**M["overrides"], **{a["path"]: a["value"] for a in r_["actions"]}}
            after = engine.run(pack, trial)["bottom_up"]["tam"]
            changes = "; ".join(f"{engine.label_for(pack, a['path'])} → {a['value']:.0%}" if editable[a['path']].get('unit') == 'share'
                                else f"{engine.label_for(pack, a['path'])} → {a['value']:,.4g}" for a in r_["actions"])
            r_["reply"] += (f"\n\n**Changed:** {changes}.\n\n**Engine result:** TAM {money(before, M['cur'])} → "
                            f"**{money(after, M['cur'])}** ({(after - before) / before:+.0%}).")
            ss.overrides.setdefault(pid, {}).update({a["path"]: a["value"] for a in r_["actions"]})
            meta += " · change applied; undo it on Test assumptions"
        hist.append({"role": "assistant", "content": r_["reply"], "meta": meta})
        st.rerun()


# =========================================================================== PAGE: Quick calculator
def page_quick():
    header("Quick calculator", "A first answer for any market in 30 seconds")
    st.markdown("<div class='tabintro'>TAM = accounts × share that need it × yearly contract value. "
                "Use the full market model for anything you will present.</div>", unsafe_allow_html=True)
    qc = ss.qc

    def _sync(k):
        qc[k] = ss[f"qc_{k}"]

    for k in qc:
        ss[f"qc_{k}"] = qc[k]
    c1, c2 = st.columns([1, 1.2], gap="large")
    with c1, st.container(border=True):
        st.number_input("1. How many target accounts are there?", min_value=0.0, step=100.0, format="%.0f",
                        key="qc_acc", on_change=_sync, args=("acc",))
        st.number_input("2. What would one account pay per year (USD)?", min_value=0.0, step=1000.0, format="%.0f",
                        key="qc_acv", on_change=_sync, args=("acv",))
        st.slider("3. What share of them need it?", 0.0, 100.0, step=1.0, format="%.0f%%", key="qc_addr", on_change=_sync, args=("addr",))
        st.slider("4. What share can you serve today? (SAM)", 0.0, 100.0, step=5.0, format="%.0f%%", key="qc_serv",
                  on_change=_sync, args=("serv",))
        st.slider("5. What share can you win in 3 years? (SOM)", 0.0, 50.0, step=1.0, format="%.0f%%", key="qc_obt",
                  on_change=_sync, args=("obt",))
        if st.button("Fill from the current market"):
            bu = M["res"]["bottom_up"]
            addr_firms = sum(r_.addressable_firms for r_ in bu["segments"])
            qc["acc"] = float(round(sum(r_.firms or 0 for r_ in bu["segments"])))
            qc["acv"] = float(round(bu["tam"] / max(addr_firms, 1)))
            qc["addr"] = float(round(100 * addr_firms / max(qc["acc"], 1)))
            st.rerun()
    tam = qc["acc"] * qc["addr"] / 100 * qc["acv"]
    sam, som = tam * qc["serv"] / 100, tam * qc["serv"] / 100 * qc["obt"] / 100
    with c2:
        for col, (lab, val) in zip(st.columns(3), (("TAM", tam), ("SAM", sam), ("SOM", som))):
            col.markdown(f"<div class='kpi {'main' if lab == 'TAM' else ''}'><div class='lab'>{lab}</div><div class='val'>{money(val)}</div></div>",
                         unsafe_allow_html=True)
        fig = go.Figure(go.Funnel(y=["TAM", "SAM", "SOM"], x=[tam, sam, som], marker_color=[T.TEAL, T.AQUA, T.NAVY],
                                  texttemplate="%{y}: %{customdata}", customdata=[money(tam), money(sam), money(som)]))
        chart(fig, 260)
        st.caption(f"TAM = {qc['acc']:,.0f} accounts × {qc['addr']:.0f}% × {money(qc['acv'])} = {money(tam)}. "
                   "These are your own inputs: call them assumptions if you share the result.")


# =========================================================================== PAGE: Downloads
def page_downloads():
    header("Downloads", "Everything uses your current market, customer types and assumptions")
    market_line()
    e1, e2 = st.columns(2, gap="large")
    with e1:
        with st.container(border=True):
            st.markdown("**📗 Excel model** · live formulas")
            st.caption("Inputs, both methods, a summary and sources. Change a blue cell and the TAM recalculates in Excel.")
            st.download_button("⬇ Download Excel", _export("xlsx", M["PJ"], M["OJ"]), f"{M['fname']}.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch", type="primary")
        with st.container(border=True):
            st.markdown("**📄 One-page PDF summary**")
            st.caption("The TAM, its range, the cross-check, charts, every input with its evidence label, and all sources.")
            st.download_button("⬇ Download PDF", _export("pdf", M["PJ"], M["OJ"]), f"{M['fname']}.pdf", "application/pdf", width="stretch")
    with e2:
        with st.container(border=True):
            st.markdown("**💬 Teams agent knowledge file**")
            st.caption("Upload it to a Copilot Studio agent so colleagues can ask about this market in Teams.")
            st.download_button("⬇ Download .md", _export("md", M["PJ"], M["OJ"]), f"{M['fname']}_agent_knowledge.md",
                               "text/markdown", width="stretch")
        with st.container(border=True):
            st.markdown("**🧩 Market pack (JSON)**")
            st.caption("The full market with your changes saved in. Add it to data/packs to make it permanent.")
            st.download_button("⬇ Download JSON", json.dumps(engine.apply_overrides_to_pack(M["pack"], M["overrides"]), indent=2),
                               f"{M['pack']['id']}.json", "application/json", width="stretch")


# =========================================================================== navigation
PAGES = {
    "agent": st.Page(page_agent, title="Market agent", icon="🤖", default=True),
    "answer": st.Page(page_answer, title="The answer", icon="📊"),
    "test": st.Page(page_test, title="Test assumptions", icon="🎚️"),
    "evidence": st.Page(page_evidence, title="Evidence & sources", icon="🔍"),
    "analyst": st.Page(page_analyst, title="Ask the analyst", icon="💬"),
    "library": st.Page(page_library, title="Market library", icon="🗂️"),
    "quick": st.Page(page_quick, title="Quick calculator", icon="🧮"),
    "downloads": st.Page(page_downloads, title="Downloads", icon="⬇️"),
    "guide": st.Page(page_guide, title="How to use", icon="❓"),
}
nav = st.navigation({
    "Agent": [PAGES["agent"], PAGES["answer"], PAGES["test"], PAGES["evidence"], PAGES["analyst"]],
    "Saved data": [PAGES["library"]],
    "Tools": [PAGES["quick"], PAGES["downloads"]],
    "Help": [PAGES["guide"]],
}, position="sidebar")
st.logo(str(T.ASSETS / "ps_logo_on_teal.png"), size="large")
with st.sidebar:
    bu_ = M["res"]["bottom_up"]
    missing_html = f"<div class='small' style='color:{T.PINK}'><b>{M['n_missing']} input(s) missing</b></div>" if M["n_missing"] else ""
    st.markdown(f"""<div class='side-card'><div class='lab'>Current market</div>
<div class='mk'>{M['pack']['geography']} · {M['pack']['service'][:42]}</div>
<div class='tam'>{money(bu_['tam'], M['cur'])}<span> per year</span></div>
<div class='small'>likely {money(M['mc']['p10'], M['cur'])}–{money(M['mc']['p90'], M['cur'])} · confidence {M['conf']['grade']}</div>
{missing_html}</div>""", unsafe_allow_html=True)
nav.run()
