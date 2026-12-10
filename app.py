"""PS Market Sizer: Streamlit app.  Run:  streamlit run app.py

Layout (top to bottom, no sidebar):
    header -> mode switch -> "Your market" setup card -> the answer in one sentence
    -> five numbered tabs: Answer, Test assumptions, Evidence, AI analyst, Downloads
"""
from __future__ import annotations

import json
from copy import deepcopy

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from tam import ai, engine, exports
from tam import theme as T
from tam.packs import catalogue, load_all, validate

st.set_page_config(page_title="PS Market Sizer", page_icon="assets/ps_mark.png", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(T.CSS, unsafe_allow_html=True)
money = ai.fmt_money
EXAMPLES = [
    "What is the annual TAM for outsourced financial modelling for US private equity firms in 2025?",
    "How big is the market for outsourced valuations for UK asset managers?",
    "TAM for financial modelling support to Saudi capital market institutions",
]


# =========================================================================== state
@st.cache_data
def _packs() -> dict:
    return load_all()


ss = st.session_state
ss.setdefault("custom_packs", {})        # packs drafted in this session
ss.setdefault("overrides", {})           # {pack_id: {path: value}}
ss.setdefault("chat", {})                # {pack_id: [messages]}
ss.setdefault("ai_out", {})              # {pack_id: {"explain": (text, provider, fingerprint), ...}}
ss.setdefault("pending", None)           # actions to apply before widgets render
ss.setdefault("parsed", None)
ss.setdefault("mode", "Full market model")

PACKS = {**_packs(), **ss.custom_packs}
ss.setdefault("pack_id", "fin-modelling-usa")
if ss.pack_id not in PACKS:
    ss.pack_id = "fin-modelling-usa"


def wkey(pid, path):
    return f"w|{pid}|{path}"


def to_widget(d: dict, v):
    """Engine value -> widget value (shares shown as whole percents)."""
    if v is None:
        return 0.0
    return round(v * 100, 1) if d.get("unit") == "share" else float(v)


def from_widget(d: dict, v):
    return v / 100 if d.get("unit") == "share" else float(v)


# apply pending AI actions / resets / question results BEFORE any widget is drawn
if ss.pending:
    pid_, kind, payload = ss.pending
    if kind == "reset":
        for k_ in [k_ for k_ in ss if str(k_).startswith(f"w|{pid_}|")]:
            del ss[k_]
        ss.overrides[pid_] = {}
    elif kind == "set":
        defs_ = engine.flatten_inputs(PACKS[pid_])
        ov_ = ss.overrides.setdefault(pid_, {})
        for a in payload:
            ov_[a["path"]] = a["value"]
            ss[wkey(pid_, a["path"])] = to_widget(defs_[a["path"]], a["value"])
    elif kind == "market":
        ss.pack_id = pid_
        ss["market_select"] = pid_
        ss[f"segs|{pid_}"] = payload
    ss.pending = None

# =========================================================================== header
status = ai.status()
dot = T.AQUA if status["online"] else "#F4D25A"
st.markdown(f"""
<div class="ps-band"><div class="left">
  <img src="data:image/png;base64,{T.img_b64('ps_logo_on_teal.png')}" height="46"/>
  <div class="divider"></div>
  <div><div class="title">Market Sizer</div><div class="sub">TAM estimates you can trace, test and defend</div></div>
</div>
<div class="ps-chip"><span class="dot" style="background:{dot}"></span>AI: {status['provider']}</div></div>
""", unsafe_allow_html=True)

mode = st.segmented_control("What do you need?", ["Full market model", "Quick estimate"], key="mode",
                            label_visibility="collapsed") or "Full market model"


def plot_layout(fig, h=340):
    fig.update_layout(height=h, margin=dict(l=10, r=20, t=30, b=10), plot_bgcolor="white", paper_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=T.NAVY, size=12), showlegend=False)
    fig.update_xaxes(gridcolor="#EEF3F2", zeroline=False)
    fig.update_yaxes(gridcolor="#EEF3F2")
    return fig


# =========================================================================== quick estimate mode
if mode == "Quick estimate":
    st.markdown("<div class='step'>A first answer in 30 seconds for <b>any</b> market: accounts × yearly contract value. "
                "Use the full market model for anything you will present.</div>", unsafe_allow_html=True)
    for k_, v_ in (("qc_acc", 5000.0), ("qc_acv", 50000.0), ("qc_addr", 40.0), ("qc_serv", 60.0), ("qc_obt", 5.0)):
        ss.setdefault(k_, v_)
    qc1, qc2 = st.columns([1, 1.2], gap="large")
    with qc1, st.container(border=True):
        acc = st.number_input("1. How many target accounts are there?", min_value=0.0, step=100.0, key="qc_acc", format="%.0f")
        acv = st.number_input("2. What would one account pay per year (USD)?", min_value=0.0, step=1000.0, key="qc_acv", format="%.0f")
        addr = st.slider("3. What share of them need the service?", 0.0, 100.0, step=1.0, format="%.0f%%", key="qc_addr")
        serv = st.slider("4. What share can you serve today? (SAM)", 0.0, 100.0, step=5.0, format="%.0f%%", key="qc_serv")
        obt = st.slider("5. What share can you win in 3 years? (SOM)", 0.0, 50.0, step=1.0, format="%.0f%%", key="qc_obt")
    q_tam = acc * addr / 100 * acv
    q_sam, q_som = q_tam * serv / 100, q_tam * serv / 100 * obt / 100
    with qc2:
        cc = st.columns(3)
        for col, (lab, val) in zip(cc, (("TAM", q_tam), ("SAM", q_sam), ("SOM", q_som))):
            col.markdown(f"<div class='kpi {'main' if lab == 'TAM' else ''}'><div class='lab'>{lab}</div>"
                         f"<div class='val'>{money(val)}</div></div>", unsafe_allow_html=True)
        fig = go.Figure(go.Funnel(y=["TAM", "SAM", "SOM"], x=[q_tam, q_sam, q_som], marker_color=[T.TEAL, T.AQUA, T.NAVY],
                                  texttemplate="%{y}: %{customdata}", customdata=[money(q_tam), money(q_sam), money(q_som)]))
        st.plotly_chart(plot_layout(fig, 260), width="stretch")
        st.caption(f"TAM = {acc:,.0f} accounts × {addr:.0f}% × {money(acv)} = {money(q_tam)}. "
                   "These are your own inputs: call them assumptions if you share the result.")
    st.stop()

# =========================================================================== STEP 1: your market
with st.container(border=True):
    st.markdown("<div class='steptitle'><span class='num'>1</span>Your market</div>", unsafe_allow_html=True)
    c_q, c_m, c_s = st.columns([2.3, 1.3, 1.7], gap="medium")
    with c_q:
        with st.form("ask", border=False):
            q = st.text_input("Ask in plain English (AI picks the market for you)",
                              placeholder=EXAMPLES[0])
            go_ = st.form_submit_button("✦ Find my market", type="primary")
        if go_:
            if not q.strip():
                st.warning("Type a question first, or pick the market on the right.")
            else:
                with st.spinner("Reading your question..."):
                    parsed = ai.parse_question(q, catalogue(PACKS))
                ss.parsed = parsed
                ss.pending = (parsed["pack_id"], "market", parsed["segments"])
                st.rerun()
    ids = list(PACKS)
    if ss.get("market_select") not in ids:
        ss["market_select"] = ss.pack_id
    with c_m:
        ss.pack_id = st.selectbox("…or pick the market", ids, key="market_select",
                                  format_func=lambda i: f"{PACKS[i]['geography']} · {PACKS[i]['service'].split(' services')[0]}")
    pack_full = PACKS[ss.pack_id]
    seg_names = [s["name"] for s in pack_full["segments"]]
    sk = f"segs|{ss.pack_id}"
    if sk not in ss or not set(ss[sk]) <= set(seg_names):
        ss[sk] = seg_names
    with c_s:
        chosen = st.multiselect("Customer types to include", seg_names, key=sk,
                                help="Leave all selected for the whole market. Remove any you don't serve.")
    if ss.parsed:
        p_ = ss.parsed
        note = "" if p_.get("service_match", True) else \
            " ⚠ This may be a different service: use <b>AI analyst → Draft a new market</b> to build one."
        st.markdown(f"<div class='small'>✦ <b>AI understood:</b> {p_['geography']}, {len(p_['segments'])} customer type(s). "
                    f"{p_.get('reasoning', '')} <i>({p_['provider']})</i>{note}</div>", unsafe_allow_html=True)

# active pack = chosen segments only (none chosen = all, with a notice)
pid = ss.pack_id
pack = deepcopy(pack_full)
if not chosen:
    st.info("No customer types selected, so the whole market is shown. Pick customer types above to narrow it.")
    chosen = seg_names
pack["segments"] = [s for s in pack_full["segments"] if s["name"] in chosen]
valid_paths = set(engine.flatten_inputs(pack))
overrides = {k: v for k, v in ss.overrides.get(pid, {}).items() if k in valid_paths}
subset = len(pack["segments"]) < len(pack_full["segments"])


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


res = engine.run(pack, overrides)
if subset and res["top_down"]["available"]:
    # the labour-pool method sizes the whole market, so it cannot check a subset of customer types
    res["top_down"] = {"available": False, "tam": None, "ftes": None, "missing": ["all customer types selected"]}
    res["method_gap"] = None
PJ, OJ = json.dumps(pack, sort_keys=True), json.dumps(overrides, sort_keys=True)
mc = _mc(PJ, OJ)
torn = engine.tornado(pack, overrides)
flg = engine.flags(pack, overrides)
conf = engine.confidence(pack, overrides)
cur = pack["currency"]
bu, td, sm = res["bottom_up"], res["top_down"], res["sam_som"]
n_missing = sum(1 for f in flg if f["level"] == "missing")
fname = f"TAM_{pack['geography'].replace(' ', '_')}_{pack['base_year']}"

# =========================================================================== STEP 2: the answer in one sentence
who = "all customer types" if not subset else ", ".join(s["name"].split(" (")[0].lower() for s in pack["segments"])
hero_l, hero_r = st.columns([3, 1], gap="medium")
with hero_l:
    st.markdown(f"""<div class='hero'>
<div class='steptitle'><span class='num'>2</span>The answer</div>
<div class='big'>{money(bu['tam'], cur)} <span>per year</span></div>
<div class='sentence'>Estimated total addressable market for <b>{pack['service'].lower()}</b> in <b>{pack['geography']}</b>
({pack['base_year']}, {who}). Most likely between <b>{money(mc['p10'], cur)}</b> and <b>{money(mc['p90'], cur)}</b>.</div>
</div>""", unsafe_allow_html=True)
with hero_r:
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    st.download_button("⬇ One-page PDF", _export("pdf", PJ, OJ), f"{fname}.pdf", "application/pdf", width="stretch", type="primary")
    st.download_button("⬇ Excel model", _export("xlsx", PJ, OJ), f"{fname}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
    if st.button("↺ Reset my changes", width="stretch", disabled=not overrides):
        ss.pending = (pid, "reset", None)
        st.rerun()

gap_txt = (f"{res['method_gap']:+.0%} vs the main estimate" if res["method_gap"] is not None
           else "select all customer types to compare" if subset else "not available: data missing")
k = st.columns(4)
cards = [
    ("Cross-check (2nd method)", money(td["tam"], cur) if td["available"] else "n/a", gap_txt),
    ("Serviceable market (SAM)", money(sm["sam"], cur), f"{sm['serviceable_share']:.0%} of TAM PS can serve today"),
    ("Obtainable in 3 years (SOM)", money(sm["som"], cur), f"{sm['obtainable_share']:.0%} of SAM"),
    ("Data confidence", conf["grade"], f"{conf['evidence_share']:.0%} of inputs from public sources"),
]
for col, (lab, val, sub) in zip(k, cards):
    col.markdown(f"<div class='kpi'><div class='lab'>{lab}</div><div class='val'>{val}</div><div class='sub'>{sub}</div></div>",
                 unsafe_allow_html=True)
if n_missing:
    st.markdown(f"<div class='flag missing' style='margin-top:10px'><b>{n_missing} input(s) missing.</b> Those parts are left out, "
                "so treat the TAM as a minimum. Fill them in under <b>② Test assumptions</b>.</div>", unsafe_allow_html=True)

st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
tabs = st.tabs(["① How it adds up", "② Test assumptions", "③ Evidence & sources", "④ AI analyst", "⑤ All downloads"])


def tab_intro(text):
    st.markdown(f"<div class='tabintro'>{text}</div>", unsafe_allow_html=True)


# =========================================================================== ① How it adds up
with tabs[0]:
    tab_intro("Where the number comes from: each customer type, the formula, and what we don't know yet.")
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        st.markdown("**TAM by customer type**")
        segs = sorted(bu["segments"], key=lambda r: r.tam)
        fig = go.Figure(go.Bar(
            x=[r.tam for r in segs], y=[r.name for r in segs], orientation="h",
            marker_color=[T.PINK if r.missing else T.TEAL for r in segs],
            text=["missing data" if r.missing else money(r.tam, cur) for r in segs], textposition="outside",
            hovertemplate="%{y}<br>%{text}<extra></extra>"))
        fig.update_xaxes(tickprefix="$", tickformat="~s", range=[0, max([r.tam for r in segs] + [1]) * 1.3])
        st.plotly_chart(plot_layout(fig, 70 + 48 * len(segs)), width="stretch")
    with right:
        st.markdown("**How sure are we?**")
        sc_ = engine.scenarios(pack, overrides)
        rows_ = [("Extreme range", sc_["low"], sc_["high"], "#A4B8C4"), ("Likely range", mc["p10"], mc["p90"], T.AQUA)]
        fig = go.Figure()
        for i, (lab, lo_, hi_, colr) in enumerate(rows_):
            fig.add_trace(go.Scatter(x=[lo_, hi_], y=[lab, lab], mode="lines+markers+text", line=dict(color=colr, width=10 if i else 4),
                                     marker=dict(size=10, color=colr), text=[money(lo_, cur), money(hi_, cur)],
                                     textposition=["bottom center", "bottom center"], hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=[bu["tam"]], y=["Main estimate"], mode="markers+text", marker=dict(size=14, color=T.TEAL, symbol="diamond"),
                                 text=[money(bu["tam"], cur)], textposition="bottom center", hoverinfo="skip"))
        cats = ["Main estimate", "Likely range", "Extreme range"]
        if td["available"]:
            fig.add_trace(go.Scatter(x=[td["tam"]], y=["Cross-check"], mode="markers+text", marker=dict(size=12, color=T.NAVY),
                                     text=[money(td["tam"], cur)], textposition="bottom center", hoverinfo="skip"))
            cats = ["Cross-check"] + cats
        fig.update_yaxes(categoryorder="array", categoryarray=cats)
        fig.update_xaxes(tickprefix="$", tickformat="~s", range=[0, sc_["high"] * 1.08 if sc_["high"] else 1])
        st.plotly_chart(plot_layout(fig, 260), width="stretch")
        st.caption("Likely range: 80% of 3,000 simulations land here. Extreme range: every assumption at its lowest or highest at once.")

    st.markdown("**The formula, line by line**")
    st.dataframe(pd.DataFrame([{
        "Customer type": r.name, "Firms": "missing" if r.firms is None else f"{r.firms:,.0f}",
        "× Share that needs it": "–" if r.need_share is None else f"{r.need_share:.0%}",
        "× Analyst work per firm (FTE)": "–" if r.fte_per_firm is None else f"{r.fte_per_firm:g}",
        "× Price per FTE": money(bu["price_per_fte"], cur), "= TAM": "missing data" if r.missing else money(r.tam, cur)}
        for r in bu["segments"]]), hide_index=True, width="stretch")
    st.caption(f"Price per FTE = onshore analyst cost {money(res['values']['shared.onshore_wage'], cur)} × "
               f"outsourced price ratio {res['values']['shared.offshore_price_ratio']:.0%}. "
               "FTE = one full-time analyst's worth of work for a year.")
    with st.expander(f"Data gaps and caveats ({len(flg)})", expanded=bool(n_missing)):
        if not flg:
            st.success("No missing data or caveats.")
        for f in flg:
            st.markdown(f"<div class='flag {f['level']}'><b>{f['level'].title()}</b> · {f['text']}</div>", unsafe_allow_html=True)

# =========================================================================== ② Test assumptions
with tabs[1]:
    tab_intro("Move a slider and the answer at the top changes instantly. Start with the four inputs that move the TAM most.")
    defs_active = engine.flatten_inputs(pack)
    base_vals = engine.resolve(pack, None)
    ov_store = ss.overrides.setdefault(pid, {})

    def control(path: str):
        d = defs_active[path]
        key = wkey(pid, path)
        if key not in ss:
            ss[key] = to_widget(d, overrides.get(path, base_vals.get(path)))
        t = engine.effective_type(pack, path, overrides)
        unit = d.get("unit")
        label = engine.label_for(pack, path) if path.startswith("seg.") else d["label"]
        rng = ""
        if d.get("low") is not None and d.get("high") is not None and d["low"] != d["high"]:
            f_ = (lambda x: f"{x:.0%}") if unit == "share" else (lambda x: f"{x:,.0f}" if x >= 100 else f"{x:g}")
            rng = f" · suggested range {f_(d['low'])}–{f_(d['high'])}"
        src = f" · source {d['source_id']}" if d.get("source_id") else ""
        st.markdown(f"<div class='ctl'>{T.badge(t)} <span class='small'>{rng}{src}</span></div>", unsafe_allow_html=True)
        if unit == "share":
            hi = 100.0 if path.startswith(("seg.", "ss.serv", "shared")) else 50.0
            st.slider(label, 0.0, hi, step=0.5 if hi == 50 else 1.0, key=key, format="%.1f%%" if hi == 50 else "%.0f%%",
                      help=d.get("note"))
        elif unit == "FTE":
            st.slider(label, 0.0, 10.0, step=0.25, key=key, format="%.2f FTE", help=d.get("note"))
        else:
            st.number_input(label, min_value=0.0, step=10.0 if unit == "firms" else 1000.0, key=key, format="%.0f", help=d.get("note"))
        v = from_widget(d, ss[key])
        base = base_vals.get(path)
        if (base is None and v == 0) or (base is not None and abs(v - base) <= 1e-9):
            ov_store.pop(path, None)
        else:
            ov_store[path] = v

    levers = [t["path"] for t in torn[:4]]
    missing_paths = [p_ for p_, v_ in base_vals.items() if v_ is None and p_ in valid_paths]
    if missing_paths:
        st.markdown("##### Fill in missing data first")
        cols = st.columns(2, gap="large")
        for i, p_ in enumerate(missing_paths):
            with cols[i % 2], st.container(border=True):
                control(p_)
    st.markdown("##### The 4 biggest levers")
    cols = st.columns(2, gap="large")
    for i, p_ in enumerate(levers):
        with cols[i % 2], st.container(border=True):
            control(p_)
    st.markdown("##### From TAM to what PS can win")
    cols = st.columns(2, gap="large")
    for i, p_ in enumerate(["ss.serviceable_share", "ss.obtainable_share"]):
        with cols[i], st.container(border=True):
            control(p_)
    shown = set(levers) | set(missing_paths) | {"ss.serviceable_share", "ss.obtainable_share"}
    with st.expander("All other inputs"):
        rest = [p_ for p_ in defs_active if p_ not in shown]
        cols = st.columns(2, gap="large")
        for i, p_ in enumerate(rest):
            with cols[i % 2]:
                control(p_)
    ss.overrides[pid] = ov_store
    if {k_: v_ for k_, v_ in ov_store.items() if k_ in valid_paths} != overrides:
        st.rerun()  # recalculate the answer with the new inputs
    if overrides:
        st.markdown("##### Your changes")
        st.dataframe(pd.DataFrame([{"Input": engine.label_for(pack, p_), "Original": base_vals.get(p_), "Yours": v_}
                                   for p_, v_ in overrides.items()]), hide_index=True, width="stretch")
    st.markdown("##### Why these levers? Effect of each input on the TAM")
    top = list(reversed(torn[:8]))
    fig = go.Figure()
    base = bu["tam"]
    fig.add_trace(go.Bar(y=[t["label"] for t in top], x=[t["tam_low"] - base for t in top], base=base, orientation="h",
                         marker_color=T.PINK, hovertemplate="At its low → %{customdata}<extra></extra>",
                         customdata=[money(t["tam_low"], cur) for t in top]))
    fig.add_trace(go.Bar(y=[t["label"] for t in top], x=[t["tam_high"] - base for t in top], base=base, orientation="h",
                         marker_color=T.AQUA, hovertemplate="At its high → %{customdata}<extra></extra>",
                         customdata=[money(t["tam_high"], cur) for t in top]))
    fig.add_vline(x=base, line_color=T.NAVY, line_width=1)
    fig.update_layout(barmode="overlay")
    fig.update_xaxes(tickprefix="$", tickformat="~s")
    st.plotly_chart(plot_layout(fig, 70 + 34 * len(top)), width="stretch")
    st.caption("Pink: TAM if that one input is at its low end. Aqua: at its high end. Everything else stays at the base case.")

# =========================================================================== ③ Evidence & sources
with tabs[2]:
    tab_intro("Proof behind every number: sources with links and dates, how sure we are of each input, and the arithmetic.")
    st.markdown("**Sources**")
    st.dataframe(pd.DataFrame([{"ID": s["id"], "Publisher": s["publisher"], "Fact used": s["fact"],
                                "Published": s["published"], "Checked": s["accessed"], "Link": s["url"]} for s in pack["sources"]]),
                 hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn("Link", display_text="open ↗"),
                                "Fact used": st.column_config.TextColumn(width="large")})
    st.markdown("**Every input and how sure we are**  " + " ".join(T.badge(t) for t in T.BADGE), unsafe_allow_html=True)
    rows = []
    for path, d in engine.flatten_inputs(pack).items():
        v = res["values"].get(path)
        rows.append({"Input": engine.label_for(pack, path),
                     "Value": "missing" if v is None else (f"{v:.0%}" if d.get("unit") == "share" else f"{v:,.0f}" if v >= 100 else f"{v:g}"),
                     "Evidence": T.BADGE[engine.effective_type(pack, path, overrides)][2],
                     "Source": d.get("source_id") or "", "Note": d.get("note", "")})

    def colour(val):
        fg, bg, _ = next((b for b in T.BADGE.values() if b[2] == val), ("#000", "#fff", ""))
        return f"background-color:{bg};color:{fg};font-weight:600"
    st.dataframe(pd.DataFrame(rows).style.map(colour, subset=["Evidence"]), hide_index=True, width="stretch",
                 column_config={"Note": st.column_config.TextColumn(width="large")})
    cA, cB = st.columns([1.2, 1], gap="large")
    with cA:
        st.markdown("**The arithmetic** (check it with any calculator)")
        st.code("\n".join(engine.trace(pack, res)), language=None)
    with cB:
        st.markdown("**Two methods compared**")
        if td["available"]:
            g = res["method_gap"]
            verdict = "agree closely" if abs(g) < 0.15 else "broadly agree" if abs(g) < 0.35 else "disagree: check before presenting"
            st.markdown(f"<div class='card'>Main estimate {money(bu['tam'], cur)} vs cross-check {money(td['tam'], cur)}: "
                        f"they <b>{verdict}</b> ({g:+.0%}).<br/><br/><b>Main (bottom-up):</b> count customer firms and multiply by the work "
                        f"each could outsource.<br/><b>Cross-check (top-down):</b> start from {res['values']['td.analyst_jobs']:,.0f} analyst "
                        f"jobs and take the share that could move to a provider.<br/><br/><span class='small'>Both use the same price per FTE, "
                        f"so they check volume, not price.</span></div>", unsafe_allow_html=True)
        else:
            st.info("The cross-check needs " + ", ".join(td["missing"]) + ".")
    with st.expander("Simulation details (3,000 runs)"):
        fig = go.Figure(go.Histogram(x=mc["draws"], nbinsx=45, marker_color=T.AQUA, opacity=0.85))
        for lab, x, colr in (("P10", mc["p10"], T.NAVY), ("P50", mc["p50"], T.TEAL), ("P90", mc["p90"], T.NAVY)):
            fig.add_vline(x=x, line_dash="dash", line_color=colr, annotation_text=f"{lab} {money(x, cur)}", annotation_position="top")
        fig.update_xaxes(tickprefix="$", tickformat="~s")
        st.plotly_chart(plot_layout(fig, 280), width="stretch")
        st.caption(f"Each uncertain input is drawn between its low and high values. Fixed seed ({mc['seed']}), so results repeat exactly.")

# =========================================================================== ④ AI analyst
with tabs[3]:
    out = ss.ai_out.setdefault(pid, {})
    tab_intro(f"The AI explains and questions the estimate. It never does the maths: the engine does. "
              f"<span class='small'>Provider: {' → '.join(status['chain'])}</span>")
    b1, b2, b3 = st.columns(3)
    if b1.button("💬 Explain this TAM simply", width="stretch"):
        with st.spinner("Writing an explanation..."):
            out["explain"] = (*ai.explain(pack, res, flg, mc, overrides), PJ + OJ)
    if b2.button("🧐 Challenge it like an investor", width="stretch", type="primary"):
        with st.spinner("Playing the sceptical investor..."):
            out["challenge"] = (*ai.challenge(pack, res, flg, torn, mc, overrides), PJ + OJ)
    with b3.popover("✦ Size a new market", width="stretch"):
        st.markdown("AI drafts the customer types and where to find data. Every count starts as **missing** until you add a sourced value.")
        nsvc = st.text_input("Service", placeholder="e.g. Outsourced payroll services")
        ngeo = st.text_input("Geography", placeholder="e.g. United Kingdom")
        if st.button("Draft it"):
            if not (nsvc.strip() and ngeo.strip()):
                st.warning("Enter both a service and a geography.")
            else:
                with st.spinner("Drafting..."):
                    newp, prov = ai.draft_pack(nsvc.strip(), ngeo.strip())
                problems = validate(newp)
                if problems:
                    st.error("Draft failed checks: " + "; ".join(problems))
                else:
                    ss.custom_packs[newp["id"]] = newp
                    ss.pending = (newp["id"], "market", [s["name"] for s in newp["segments"]])
                    ss.parsed = None
                    st.toast(f"Drafted with {prov}. Fill in the missing counts in ② Test assumptions.")
                    st.rerun()
    for key_, title in (("explain", "Explanation"), ("challenge", "Investor challenge")):
        if key_ in out:
            text, prov, fp = out[key_]
            with st.container(border=True):
                st.markdown(f"**{title}**")
                if fp != PJ + OJ:
                    st.warning("Inputs have changed since this was written. Click the button again to refresh it.")
                st.markdown(text)
                st.caption(f"Written by {prov}. All numbers come from the engine; check them against the answer above.")

    st.markdown("##### Ask a question or test a what-if")
    st.caption("Try: *What if private equity firms need 3 FTE each?* · *Which inputs are weakest?* · *Where does the corporate count come from?*")
    hist = ss.chat.setdefault(pid, [])
    box = st.container(height=360, border=True)
    with box:
        if not hist:
            st.markdown("<span class='small'>No questions yet.</span>", unsafe_allow_html=True)
        for m in hist:
            with st.chat_message(m["role"], avatar="assets/ps_mark.png" if m["role"] == "assistant" else None):
                st.markdown(m["content"])
                if m.get("meta"):
                    st.caption(m["meta"])
    prompt = st.chat_input("Ask about this market, or test a what-if")
    if prompt:
        hist.append({"role": "user", "content": prompt})
        editable = engine.flatten_inputs(pack)
        with st.spinner("Thinking..."):
            r_ = ai.chat([{"role": m["role"], "content": m["content"]} for m in hist], pack, res, flg, mc, overrides, editable)
        meta = r_["provider"]
        if r_["actions"]:
            before = bu["tam"]
            trial = {**overrides, **{a["path"]: a["value"] for a in r_["actions"]}}
            after = engine.run(pack, trial)["bottom_up"]["tam"]
            changes = "; ".join(f"{engine.label_for(pack, a['path'])} → {a['value']:.0%}" if editable[a['path']].get('unit') == 'share'
                                else f"{engine.label_for(pack, a['path'])} → {a['value']:,.4g}" for a in r_["actions"])
            r_["reply"] += (f"\n\n**Changed:** {changes}.\n\n**Engine result:** TAM {money(before, cur)} → **{money(after, cur)}** "
                            f"({(after - before) / before:+.0%}).")
            ss.pending = (pid, "set", r_["actions"])
            meta += " · change applied; use ↺ Reset my changes to undo"
        hist.append({"role": "assistant", "content": r_["reply"], "meta": meta})
        st.rerun()

# =========================================================================== ⑤ All downloads
with tabs[4]:
    tab_intro("Everything below uses your current market, customer types and assumptions.")
    e1, e2 = st.columns(2, gap="large")
    with e1:
        with st.container(border=True):
            st.markdown("**Excel model** · live formulas")
            st.caption("Inputs, both methods, a summary and sources. Change a blue cell and the TAM recalculates in Excel.")
            st.download_button("⬇ Download Excel", _export("xlsx", PJ, OJ), f"{fname}.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch", key="dl_x2")
        with st.container(border=True):
            st.markdown("**One-page PDF summary**")
            st.caption("The TAM, its range, the cross-check, charts, every input with its evidence label, and all sources.")
            st.download_button("⬇ Download PDF", _export("pdf", PJ, OJ), f"{fname}.pdf", "application/pdf", width="stretch", key="dl_p2")
    with e2:
        with st.container(border=True):
            st.markdown("**Teams agent knowledge file**")
            st.caption("Upload it to a Copilot Studio agent so colleagues can ask about this market in Teams.")
            st.download_button("⬇ Download .md", _export("md", PJ, OJ), f"{fname}_agent_knowledge.md", "text/markdown", width="stretch")
        with st.container(border=True):
            st.markdown("**Market pack (JSON)**")
            st.caption("The full market with your changes saved in. Add it to data/packs to make it permanent.")
            st.download_button("⬇ Download JSON", json.dumps(engine.apply_overrides_to_pack(pack, overrides), indent=2),
                               f"{pack['id']}.json", "application/json", width="stretch")

st.markdown("<div class='small' style='text-align:center;margin-top:24px'>PS Market Sizer · Prism Sprint prototype · "
            "estimates from public data and labelled assumptions, not audited figures</div>", unsafe_allow_html=True)
