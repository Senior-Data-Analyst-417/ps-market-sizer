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
from copy import deepcopy

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from tam import ai, engine, exports, research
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
               ("seg_sel", {}), ("research", None), ("research_req", None), ("ai_test", None),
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
    st.markdown(f"<div class='crumb'>Market: <b>{p['service']}</b> · <b>{p['geography']}</b> · {p['base_year']} · {who} "
                "</div>", unsafe_allow_html=True)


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


def next_step(page, label):
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    st.page_link(page, label=label, icon="➡️")


# =========================================================================== PAGE: Start here
def page_start():
    header("Market Sizer", "Size any market in three steps: ask, read the answer, test it")
    st.markdown("""<div class='steps'>
<div class='s'><span class='num'>1</span><b>Ask</b><br/><span class='small'>Type your question, or pick a ready-made market below.</span></div>
<div class='s'><span class='num'>2</span><b>Read the answer</b><br/><span class='small'>One number, its range, and where every input comes from.</span></div>
<div class='s'><span class='num'>3</span><b>Test and download</b><br/><span class='small'>Move the sliders, challenge it with AI, export Excel or PDF.</span></div>
</div>""", unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("#### ✦ Ask in plain English")
        with st.form("ask_form", border=False):
            q = st.text_input("Your question", placeholder=EXAMPLES[0], label_visibility="collapsed")
            go_ = st.form_submit_button("Find my market", type="primary")
        if go_:
            if not q.strip():
                st.warning("Type a question first.")
            else:
                with st.spinner("AI is reading your question..."):
                    ss.parsed = ai.parse_question(q, catalogue(PACKS))
                if ss.parsed.get("pack_id"):
                    set_market(ss.parsed["pack_id"], ss.parsed["segments"])
                st.rerun()
        p_ = ss.parsed
        if p_:
            if p_.get("pack_id"):
                st.success(f"**Found it:** {PACKS[p_['pack_id']]['service']} in {p_['geography']}, "
                           f"{len(p_['segments'])} customer type(s). {p_.get('reasoning', '')}")
                st.page_link(PAGES["answer"], label="See the answer", icon="➡️")
            else:
                svc = p_.get("service_text") or "this market"
                geo = p_.get("geography_text") or ""
                st.info(f"**No ready-made data for '{svc}'{' in ' + geo if geo else ''}.** "
                        "Live AI research can build it now from World Bank and Wikipedia data, checking every number it uses. "
                        f"{p_.get('reasoning', '')}")
                if st.button("🌐 Research this market live (about 30–60 seconds)", type="primary"):
                    ss.research_req = {"service": svc, "geography": geo, "customers": p_.get("customer_text", ""), "auto": True}
                    st.switch_page(PAGES["research"])

    with st.container(border=True):
        st.markdown("#### …or pick a ready-made market")
        ids = list(PACKS)
        ss["w_market"] = ss.pack_id

        def _on_market():
            set_market(ss.w_market)

        st.selectbox("Market", ids, key="w_market", on_change=_on_market,
                     format_func=lambda i: f"{PACKS[i]['geography']} · {PACKS[i]['service']}")
        names = [s["name"] for s in PACKS[ss.pack_id]["segments"]]
        ss["w_segs"] = ss.seg_sel.get(ss.pack_id, names)

        def _on_segs():
            ss.seg_sel[ss.pack_id] = ss.w_segs or names

        st.multiselect("Customer types to include", names, key="w_segs", on_change=_on_segs,
                       help="Remove the customer types you don't serve. Removing all of them shows the whole market.")
        st.page_link(PAGES["answer"], label="See the answer", icon="➡️")


# =========================================================================== PAGE: The answer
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

    st.markdown("### How it adds up")
    left, right = st.columns([1.2, 1], gap="large")
    segs = [r for r in bu["segments"] if not r.missing]
    total = bu["tam"] or 1
    pr = bu["price_per_fte"] or 0
    ptxt = money(pr, cur) if pr >= 1000 else f"${pr:,.2f}"
    with left:
        st.markdown("**Each customer type adds to the total**")
        if segs:
            segs_sorted = sorted(segs, key=lambda r: r.tam, reverse=True)
            names = [r.name.split(" (")[0] for r in segs_sorted] + ["Total TAM"]
            vals = [r.tam for r in segs_sorted] + [0]
            hover = [f"<b>{r.name}</b><br>{r.firms:,.0f} {M['buyer']} × {r.need_share:.0%} buy × {r.fte_per_firm:g} {M['unit']}"
                     f"<br>× {ptxt} each = <b>{money(r.tam, cur)}</b><br>{r.tam / total:.0%} of the TAM" for r in segs_sorted]
            hover.append(f"<b>Total TAM {money(bu['tam'], cur)}</b><br>per year, base case")
            fig = go.Figure(go.Waterfall(
                orientation="h", y=names, x=vals, measure=["relative"] * len(segs_sorted) + ["total"],
                text=[money(v, cur) for v in vals[:-1]] + [money(bu["tam"], cur)], textposition="outside",
                hovertext=hover, hoverinfo="text", connector=dict(line=dict(color="#C9DAD7", width=1, dash="dot")),
                increasing=dict(marker=dict(color=T.AQUA)), totals=dict(marker=dict(color=T.TEAL))))
            fig.update_yaxes(autorange="reversed")
            fig.update_xaxes(tickprefix="$", tickformat="~s", range=[0, bu["tam"] * 1.25])
            chart(fig, 90 + 46 * len(names))
        missing_segs = [r.name for r in bu["segments"] if r.missing]
        if missing_segs:
            st.markdown(f"<div class='flag missing'>Not included yet (missing data): {', '.join(missing_segs)}</div>",
                        unsafe_allow_html=True)
    with right:
        st.markdown("**How sure are we?**")
        import numpy as np
        draws = np.array(mc["draws"])
        counts, edges = np.histogram(draws, bins=24)
        counts = np.convolve(counts, [0.25, 0.5, 0.25], mode="same")  # light smoothing for a readable curve
        mids = (edges[:-1] + edges[1:]) / 2
        share = counts / counts.sum()
        below = np.cumsum(counts) / counts.sum()
        inband = (mids >= mc["p10"]) & (mids <= mc["p90"])
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=mids, y=share, mode="lines", line=dict(color="#A4C9C3", width=1.5, shape="spline"),
                                 fill="tozeroy", fillcolor="rgba(164,201,195,0.25)", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=mids[inband], y=share[inband], mode="lines", line=dict(color=T.AQUA, width=2.5, shape="spline"),
                                 fill="tozeroy", fillcolor="rgba(1,198,178,0.35)",
                                 customdata=np.stack([below[inband] * 100], axis=-1),
                                 hovertemplate="TAM %{x:$,.3s}<br>%{customdata[0]:.0f}% of simulations are lower<extra></extra>"))
        ymax = share.max() * 1.25
        fig.add_vline(x=bu["tam"], line_color=T.TEAL, line_width=2)
        fig.add_annotation(x=bu["tam"], y=ymax, text=f"<b>Base {money(bu['tam'], cur)}</b>", showarrow=False, yanchor="bottom",
                           xanchor="right", xshift=-6, font=dict(color=T.TEAL, size=11), bgcolor="rgba(255,255,255,0.85)")
        if td["available"]:
            fig.add_vline(x=td["tam"], line_color=T.NAVY, line_width=1.5, line_dash="dash")
            fig.add_annotation(x=td["tam"], y=ymax * 1.08, text=f"Cross-check {money(td['tam'], cur)}", showarrow=False,
                               yanchor="bottom", xanchor="left", xshift=6, font=dict(color=T.NAVY, size=10), bgcolor="rgba(255,255,255,0.85)")
        fig.update_yaxes(visible=False, range=[0, ymax * 1.3])
        fig.update_xaxes(tickprefix="$", tickformat="~s", title=dict(text="TAM per year", font=dict(size=10)))
        chart(fig, 280)
        st.markdown(f"<div class='small'>Shaded aqua: the <b>likely range {money(mc['p10'], cur)}–{money(mc['p90'], cur)}</b>, where 80% "
                    "of 3,000 simulations land. Hover the curve for detail.</div>", unsafe_allow_html=True)
        st.markdown("**From TAM to what you can win**")
        fig = go.Figure(go.Funnel(
            y=["TAM", "SAM", "SOM"], x=[bu["tam"], sm["sam"], sm["som"]],
            marker=dict(color=[T.TEAL, T.AQUA, T.NAVY]), connector=dict(fillcolor="#E3F3F0", line=dict(color="#C9DAD7", width=1)),
            texttemplate="%{y}  %{customdata}", customdata=[money(bu["tam"], cur), money(sm["sam"], cur), money(sm["som"], cur)],
            hovertext=["Everyone who could buy", f"{sm['serviceable_share']:.0%} you can serve today",
                       f"{sm['obtainable_share']:.0%} of SAM, winnable in 3 years"], hoverinfo="text"))
        chart(fig, 190)

    st.markdown("**The formula, line by line**")
    u, b = M["unit"], M["buyer"]
    price = bu["price_per_fte"]
    price_txt = "missing" if price is None else (money(price, cur) if price >= 1000 else f"${price:,.2f}")
    st.dataframe(pd.DataFrame([{
        "Customer type": r.name, b.capitalize(): "missing" if r.firms is None else f"{r.firms:,.0f}",
        "× Share that buys": "–" if r.need_share is None else f"{r.need_share:.0%}",
        f"× {u} per buyer per year": "–" if r.fte_per_firm is None else f"{r.fte_per_firm:g}",
        f"× Price per {u.rstrip('s') if u.endswith('s') and len(u) > 3 else u}": price_txt, "= TAM": "missing data" if r.missing else money(r.tam, cur),
        "Share of TAM": 0.0 if r.missing else r.tam / (bu["tam"] or 1)} for r in bu["segments"]]),
        hide_index=True, width="stretch",
        column_config={"Share of TAM": st.column_config.ProgressColumn("Share of TAM", format="percent", min_value=0, max_value=1)})
    if "shared.onshore_wage" in res["values"]:
        st.caption(f"Price per FTE = onshore analyst cost {money(res['values']['shared.onshore_wage'], cur)} × outsourced price ratio "
                   f"{res['values']['shared.offshore_price_ratio']:.0%}. FTE = one full-time analyst's worth of work for a year.")
    with st.expander(f"Data gaps and caveats ({len(M['flg'])})", expanded=bool(M["n_missing"])):
        for f in M["flg"] or [{"level": "caveat", "text": "No missing data or caveats."}]:
            st.markdown(f"<div class='flag {f['level']}'><b>{f['level'].title()}</b> · {f['text']}</div>", unsafe_allow_html=True)
    next_step(PAGES["test"], "Next: test the assumptions")


# =========================================================================== PAGE: Test assumptions
def page_test():
    header("Test assumptions", "Move a slider and the answer updates instantly")
    market_line()
    answer_strip()
    pack, pid = M["pack"], M["pid"]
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
        kw = dict(key=key, on_change=_on_change, args=(path, key), help=d.get("note"))
        if unit == "share":
            hi = 100.0 if path.startswith(("seg.", "ss.serv", "shared")) else 50.0
            st.slider(label, 0.0, hi, step=0.5 if hi == 50 else 1.0, format="%.1f%%" if hi == 50 else "%.0f%%", **kw)
        elif unit == "FTE":
            st.slider(label, 0.0, 10.0, step=0.25, format="%.2f FTE", **kw)
        else:
            small = not path.endswith(".count") and (base_vals.get(path) or 0) < 100
            st.number_input(label, min_value=0.0, step=0.01 if small else (10.0 if unit in ("firms", "funds") else 1000.0),
                            format="%.2f" if small else "%.0f", **kw)

    levers = [t["path"] for t in M["torn"][:4]]
    missing = [p_ for p_, v_ in base_vals.items() if v_ is None and p_ in defs]
    if missing:
        st.markdown("##### 1 · Fill in missing data")
        cols = st.columns(2, gap="large")
        for i, p_ in enumerate(missing):
            with cols[i % 2], st.container(border=True):
                control(p_)
    st.markdown(f"##### {'2' if missing else '1'} · The 4 biggest levers")
    st.caption("Chosen automatically: these inputs change the TAM the most.")
    cols = st.columns(2, gap="large")
    for i, p_ in enumerate(levers):
        with cols[i % 2], st.container(border=True):
            control(p_)
    st.markdown(f"##### {'3' if missing else '2'} · From TAM to what you can win")
    cols = st.columns(2, gap="large")
    for i, p_ in enumerate(["ss.serviceable_share", "ss.obtainable_share"]):
        with cols[i], st.container(border=True):
            control(p_)
    shown = set(levers) | set(missing) | {"ss.serviceable_share", "ss.obtainable_share"}
    rest = [p_ for p_ in defs if p_ not in shown]
    with st.expander(f"All other inputs ({len(rest)})"):
        cols = st.columns(2, gap="large")
        for i, p_ in enumerate(rest):
            with cols[i % 2]:
                control(p_)
    c1, c2 = st.columns([1, 3])
    if c1.button("↺ Reset my changes", disabled=not M["overrides"], width="stretch"):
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
    next_step(PAGES["evidence"], "Next: check the evidence")


# =========================================================================== PAGE: Evidence
def page_evidence():
    header("Evidence & sources", "Proof behind every number: links, dates, labels and the arithmetic")
    market_line()
    pack, res, cur = M["pack"], M["res"], M["cur"]
    st.markdown("#### Sources")
    st.dataframe(pd.DataFrame([{"ID": s["id"], "Publisher": s["publisher"], "Fact used": s["fact"], "Published": s["published"],
                                "Checked": s["accessed"], "Link": s["url"]} for s in pack["sources"]]),
                 hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn("Link", display_text="open ↗"),
                                "Fact used": st.column_config.TextColumn(width="large")})
    st.markdown("#### Every input and how sure we are")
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
    cA, cB = st.columns([1.2, 1], gap="large")
    with cA:
        st.markdown("#### The arithmetic")
        st.caption("Check any line with a calculator.")
        st.code("\n".join(engine.trace(pack, res)), language=None)
    with cB:
        st.markdown("#### Two methods compared")
        td = res["top_down"]
        if td["available"]:
            g = res["method_gap"]
            verdict = "agree closely" if abs(g) < 0.15 else "broadly agree" if abs(g) < 0.35 else "disagree: check before presenting"
            st.markdown(f"<div class='card'>Main estimate {money(res['bottom_up']['tam'], cur)} vs cross-check {money(td['tam'], cur)}: "
                        f"they <b>{verdict}</b> ({g:+.0%}).<br/><br/><b>Main (bottom-up):</b> count customer firms and multiply by the work "
                        f"each could outsource.<br/><b>Cross-check (top-down):</b> start from {res['values']['td.analyst_jobs']:,.0f} analyst "
                        f"jobs and take the share that could move to a provider.<br/><br/><span class='small'>Both use the same price per FTE, "
                        f"so they check volume, not price.</span></div>", unsafe_allow_html=True)
        else:
            st.info("No second method for this selection: " + ", ".join(td["missing"]) + ".")
    with st.expander("Simulation details (3,000 runs)"):
        mc = M["mc"]
        fig = go.Figure(go.Histogram(x=mc["draws"], nbinsx=45, marker_color=T.AQUA, opacity=0.85))
        for lab, x, colr in (("P10", mc["p10"], T.NAVY), ("P50", mc["p50"], T.TEAL), ("P90", mc["p90"], T.NAVY)):
            fig.add_vline(x=x, line_dash="dash", line_color=colr, annotation_text=f"{lab} {money(x, cur)}", annotation_position="top")
        fig.update_xaxes(tickprefix="$", tickformat="~s")
        chart(fig, 280)


# =========================================================================== PAGE: AI analyst
def page_analyst():
    header("AI analyst", "Explains and challenges the current estimate. The engine does all the maths.")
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


# =========================================================================== PAGE: Live AI research
def page_research():
    header("Live AI research", "Size a market that has no ready-made data, using live public sources")
    has_web = bool(ai._setting("TAVILY_API_KEY"))
    st.markdown(f"""<div class='tabintro'>
<b>How it works.</b> The AI plans the sizing, then fetches live data from the <b>World Bank</b> (official country statistics)
and <b>{'the web (Tavily search)' if has_web else 'Wikipedia'}</b>. A number counts as <b>Sourced</b> only if the AI quotes the sentence
and the app finds that sentence, with that number, in the page it fetched. Everything else is labelled an <b>Assumption</b>.
The engine does the maths.</div>""", unsafe_allow_html=True)
    req = ss.research_req or {}
    with st.form("research_form", border=True):
        c1, c2, c3 = st.columns([1.5, 1, 1])
        svc = c1.text_input("Product or service", value=req.get("service", ""), placeholder="e.g. tea biscuits")
        geo = c2.text_input("Country", value=req.get("geography", ""), placeholder="e.g. India")
        cust = c3.text_input("Customers (optional)", value=req.get("customers", ""), placeholder="e.g. households")
        run = st.form_submit_button("🌐 Research now", type="primary")
    if req.get("auto"):
        ss.research_req = {**req, "auto": False}
        if svc and geo:
            run = True
        else:
            st.warning("Add the country, then click Research now.")
    if run:
        if not (svc.strip() and geo.strip()):
            st.warning("Enter a product or service and a country.")
        elif not status["online"]:
            st.error("Live research needs an AI key. See **Help & settings** to test the AI connection.")
        else:
            with st.status(f"Researching {svc} in {geo}...", expanded=True) as box:
                result = research.research_market(svc.strip(), geo.strip(), cust.strip(), progress=lambda m: box.write(m))
                box.update(label="Research finished" if result["pack"] else "Research stopped",
                           state="complete" if result["pack"] else "error", expanded=False)
            ss.research = result
            if result["pack"] and not validate(result["pack"]):
                ss.custom_packs[result["pack"]["id"]] = result["pack"]
                PACKS[result["pack"]["id"]] = result["pack"]
                set_market(result["pack"]["id"])
                st.rerun()
    r = ss.research
    if r:
        if r["pack"]:
            p = r["pack"]
            res = engine.run(p)
            n_src = sum(1 for d in engine.flatten_inputs(p).values() if d["type"] in ("sourced", "derived"))
            st.markdown(f"""<div class='hero'><div class='big'>{money(res['bottom_up']['tam'])} <span>per year</span></div>
<div class='sentence'>First estimate for <b>{p['service'].lower()}</b> in <b>{p['geography']}</b>, built from live research.
{n_src} input(s) are sourced; the rest are labelled assumptions for you to check.</div></div>""", unsafe_allow_html=True)
            c1, c2, c3 = st.columns(3)
            c1.page_link(PAGES["answer"], label="Open the full answer", icon="📊")
            c2.page_link(PAGES["test"], label="Check and adjust assumptions", icon="🎚️")
            c3.page_link(PAGES["evidence"], label="See every source", icon="🔍")
        st.markdown("#### What the AI did")
        st.code("\n".join(r["log"]), language=None)
        if r["evidence"]:
            st.markdown("#### What it read")
            st.dataframe(pd.DataFrame([{"ID": e["id"], "Source": e["kind"], "Title": e["title"], "Link": e["url"],
                                        "Excerpt": e["text"][:220]} for e in r["evidence"]]),
                         hide_index=True, width="stretch", column_config={"Link": st.column_config.LinkColumn(display_text="open ↗"),
                                                                          "Excerpt": st.column_config.TextColumn(width="large")})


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


# =========================================================================== PAGE: Help & settings
def page_help():
    header("Help & settings", "How the tool works, what the labels mean, and an AI connection check")
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("#### How it works")
        st.markdown("1. **Start here:** ask a question, or pick a ready-made market.\n"
                    "2. **The answer:** one number, its likely range and how it adds up.\n"
                    "3. **Test assumptions:** move the biggest levers and the answer updates.\n"
                    "4. **Evidence & sources:** every link, date and calculation.\n"
                    "5. **AI analyst / Live AI research:** explain, challenge, what-ifs, or size a brand-new market.\n"
                    "6. **Downloads:** Excel with formulas, PDF one-pager, Teams agent file.")
        st.markdown("#### Words used")
        st.markdown("- **TAM**: total yearly revenue if every possible customer bought.\n"
                    "- **SAM**: the part you can serve today. **SOM**: the part you can realistically win in 3 years.\n"
                    "- **FTE**: one full-time analyst's worth of work for a year.\n"
                    "- **Likely range (P10–P90)**: 80% of 3,000 simulations fall inside it.")
        st.markdown("#### Evidence labels")
        meanings = {"sourced": "public statistic with a link and date", "derived": "arithmetic on sourced figures",
                    "proxy": "a stand-in from another market", "assumption": "a judgement; change it",
                    "missing": "no value yet; the TAM leaves it out", "override": "a value you changed"}
        for t in T.BADGE:
            st.markdown(f"{T.badge(t)} {meanings[t]}", unsafe_allow_html=True)
    with c2:
        st.markdown("#### AI connection")
        st.markdown(f"Providers in order: **{' → '.join(status['chain'])}**")
        if st.button("Test the AI connection", type="primary"):
            with st.spinner("Calling each provider..."):
                ss.ai_test = ai.test_connection()
        if ss.ai_test is not None:
            if not ss.ai_test:
                st.warning("No AI key is set, so the app uses offline rules. Add GROQ_API_KEY in the app's secrets (free at console.groq.com).")
            for t in ss.ai_test:
                (st.success if t["ok"] else st.error)(f"**{t['provider']}** ({t['model']}): {t['detail']}")
        if ai.LAST_ERRORS:
            with st.expander("Last AI errors"):
                for e in ai.LAST_ERRORS:
                    st.code(e, language=None)
        st.markdown("#### Live research")
        st.markdown("World Bank and Wikipedia need no key. " +
                    ("Web search (Tavily) is **on**." if ai._setting("TAVILY_API_KEY") else
                     "For whole-web search, add a free `TAVILY_API_KEY` in the app's secrets."))
        st.markdown("#### Data rules")
        st.markdown("Public data only · every sourced figure has a link and date · no paywalls · assumptions and proxies are "
                    "labelled with ranges · AI never calculates the TAM.")


# =========================================================================== navigation
PAGES = {
    "start": st.Page(page_start, title="Start here", icon="🏠", default=True),
    "answer": st.Page(page_answer, title="The answer", icon="📊"),
    "test": st.Page(page_test, title="Test assumptions", icon="🎚️"),
    "evidence": st.Page(page_evidence, title="Evidence & sources", icon="🔍"),
    "analyst": st.Page(page_analyst, title="AI analyst", icon="🤖"),
    "research": st.Page(page_research, title="Live AI research", icon="🌐"),
    "quick": st.Page(page_quick, title="Quick calculator", icon="🧮"),
    "downloads": st.Page(page_downloads, title="Downloads", icon="⬇️"),
    "help": st.Page(page_help, title="Help & settings", icon="❓"),
}
nav = st.navigation({
    "Size a market": [PAGES["start"], PAGES["answer"], PAGES["test"], PAGES["evidence"]],
    "AI": [PAGES["analyst"], PAGES["research"]],
    "Tools": [PAGES["quick"], PAGES["downloads"]],
    "Help": [PAGES["help"]],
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
