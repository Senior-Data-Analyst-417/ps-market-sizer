"""PS Market Sizer: Streamlit app.  Run:  streamlit run app.py"""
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
                   initial_sidebar_state="expanded")
st.markdown(T.CSS, unsafe_allow_html=True)
money = ai.fmt_money


# =========================================================================== state
@st.cache_data
def _packs() -> dict:
    return load_all()


ss = st.session_state
ss.setdefault("custom_packs", {})        # packs drafted in this session
ss.setdefault("overrides", {})           # {pack_id: {path: value}}
ss.setdefault("chat", {})                # {pack_id: [messages]}
ss.setdefault("ai_out", {})              # {pack_id: {"explain":(text,prov), "challenge":...}}
ss.setdefault("pending", None)           # actions to apply before widgets render
ss.setdefault("parsed", None)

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


# apply pending AI actions / resets BEFORE any widget is drawn
if ss.pending:
    pid, kind, payload = ss.pending
    defs = engine.flatten_inputs(PACKS[pid])
    ov = ss.overrides.setdefault(pid, {})
    if kind == "reset":
        for k in [k for k in ss if str(k).startswith(f"w|{pid}|")]:
            del ss[k]
        ss.overrides[pid] = {}
    elif kind == "set":
        for a in payload:
            ov[a["path"]] = a["value"]
            ss[wkey(pid, a["path"])] = to_widget(defs[a["path"]], a["value"])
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

# =========================================================================== sidebar: market setup
with st.sidebar:
    st.markdown("### 1 · Ask your question")
    q = st.text_area("Market question", label_visibility="collapsed", height=90,
                     placeholder="e.g. What is the annual TAM for outsourced financial modelling for US private equity firms in 2025?")
    if st.button("✦ Interpret with AI", width="stretch", type="primary"):
        if not q.strip():
            st.warning("Type a question first.")
        else:
            with st.spinner("Reading your question..."):
                ss.parsed = ai.parse_question(q, catalogue(PACKS))
            ss.pack_id = ss.parsed["pack_id"]
            ss[f"segs|{ss.pack_id}"] = ss.parsed["segments"]
    if ss.parsed:
        p_ = ss.parsed
        st.markdown(f"<div class='card small'><b>Understood as:</b> {PACKS[p_['pack_id']]['service']} · "
                    f"{p_['geography']} · {len(p_['segments'])} segment(s)<br/>{p_.get('reasoning', '')}"
                    f"<br/><i>via {p_['provider']}</i></div>", unsafe_allow_html=True)
        if not p_.get("service_match", True):
            st.warning("This question looks like a different service. Use **AI Analyst → Draft a new market** to build a pack for it.")

    st.markdown("### 2 · Check the setup")
    ids = list(PACKS)
    ss.pack_id = st.selectbox("Service · geography", ids, index=ids.index(ss.pack_id),
                              format_func=lambda i: f"{PACKS[i]['geography']} · {PACKS[i]['service'][:38]}")
    pack_full = PACKS[ss.pack_id]
    seg_names = [s["name"] for s in pack_full["segments"]]
    sk = f"segs|{ss.pack_id}"
    if sk not in ss or not set(ss[sk]) <= set(seg_names):
        ss[sk] = seg_names
    chosen = st.multiselect("Target customer segments", seg_names, key=sk)
    c1, c2 = st.columns(2)
    c1.metric("Base year", pack_full["base_year"])
    c2.metric("Currency", pack_full["currency"])
    st.caption(f"Units: {pack_full['units']}")
    st.caption(f"Pack: {pack_full.get('pack_status', '')}")
    if st.button("↺ Reset all assumptions", width="stretch"):
        ss.pending = (ss.pack_id, "reset", None)
        st.rerun()
    with st.expander("How this tool works"):
        st.markdown("1. **AI reads** your question and picks the market pack and segments.\n"
                    "2. **The engine calculates** the TAM in plain Python. AI never does the maths.\n"
                    "3. **You test it**: change any assumption and the TAM updates instantly.\n"
                    "4. **Every input is labelled**: sourced, derived, proxy, assumption, missing or your input.\n"
                    "5. **Export** the Excel model (live formulas) or a one-page PDF.")

# active pack = chosen segments only
pid = ss.pack_id
pack = deepcopy(pack_full)
pack["segments"] = [s for s in pack_full["segments"] if s["name"] in chosen] or pack_full["segments"][:1]
valid_paths = set(engine.flatten_inputs(pack))
overrides = {k: v for k, v in ss.overrides.get(pid, {}).items() if k in valid_paths}


@st.cache_data(show_spinner=False, max_entries=20)
def _export(kind: str, pack_json: str, ov_json: str, mc_key: str):
    p_, o_ = json.loads(pack_json), json.loads(ov_json)
    m_ = _mc(pack_json, ov_json)
    if kind == "xlsx":
        return exports.to_excel(p_, o_, m_)
    if kind == "pdf":
        return exports.to_pdf(p_, o_, m_, str(T.ASSETS / "ps_logo_on_teal.png"))
    return exports.to_agent_markdown(p_, o_, m_)


@st.cache_data(show_spinner=False)
def _mc(pack_json: str, ov_json: str):
    return engine.monte_carlo(json.loads(pack_json), json.loads(ov_json))


res = engine.run(pack, overrides)
if len(pack["segments"]) < len(pack_full["segments"]) and res["top_down"]["available"]:
    # the labour-pool method sizes the whole market, so it cannot check a subset of segments
    res["top_down"] = {"available": False, "tam": None, "ftes": None, "missing": ["all segments selected (top-down sizes the whole market)"]}
    res["method_gap"] = None
PJ, OJ = json.dumps(pack, sort_keys=True), json.dumps(overrides, sort_keys=True)
mc = _mc(PJ, OJ)
torn = engine.tornado(pack, overrides)
flg = engine.flags(pack, overrides)
conf = engine.confidence(pack, overrides)
cur = pack["currency"]
bu, td, sm = res["bottom_up"], res["top_down"], res["sam_som"]

# =========================================================================== KPI row
st.markdown(f"#### {pack['service']} · {pack['geography']} · {pack['base_year']}")
k = st.columns([1.25, 1.2, 1, 1, 0.9])
gap_txt = f"{res['method_gap']:+.0%} vs bottom-up" if res["method_gap"] is not None else ("select all segments to compare" if len(pack["segments"]) < len(pack_full["segments"]) else "not available: data missing")
cards = [
    ("main", "Total addressable market", money(bu["tam"], cur), "per year · base case · bottom-up"),
    ("", "Realistic range (P10–P90)", f"{money(mc['p10'], cur)}–{money(mc['p90'], cur)}", f"{mc['n']:,} simulations of the assumptions"),
    ("", "Top-down check", money(td["tam"], cur) if td["available"] else "n/a", gap_txt),
    ("", "SAM · SOM", f"{money(sm['sam'], cur)}·{money(sm['som'], cur)}", "serviceable · 3-yr obtainable"),
    ("", "Data confidence", conf["grade"], f"{conf['evidence_share']:.0%} of inputs sourced or derived"),
]
for col, (cls, lab, val, sub) in zip(k, cards):
    col.markdown(f"<div class='kpi {cls}'><div class='lab'>{lab}</div><div class='val'>{val}</div><div class='sub'>{sub}</div></div>",
                 unsafe_allow_html=True)
n_missing = sum(1 for f in flg if f["level"] == "missing")
if n_missing:
    st.markdown(f"<div class='flag missing' style='margin-top:10px'><b>{n_missing} missing input(s).</b> Those segments are left out of the TAM, "
                "so treat it as a floor. Fill them in under <b>Assumptions</b>.</div>", unsafe_allow_html=True)

tabs = st.tabs(["📊 Overview", "🎚️ Assumptions", "📈 Sensitivity", "🔍 Sources & audit", "🤖 AI Analyst", "🧮 Quick calculator", "⬇️ Export"])


def plot_layout(fig, h=340):
    fig.update_layout(height=h, margin=dict(l=10, r=20, t=30, b=10), plot_bgcolor="white", paper_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=T.NAVY, size=12), showlegend=False)
    fig.update_xaxes(gridcolor="#EEF3F2", zeroline=False)
    fig.update_yaxes(gridcolor="#EEF3F2")
    return fig


# =========================================================================== Overview
with tabs[0]:
    left, right = st.columns([1.15, 1])
    with left:
        st.markdown("**TAM by customer segment**")
        segs = sorted(bu["segments"], key=lambda r: r.tam)
        fig = go.Figure(go.Bar(
            x=[r.tam for r in segs], y=[r.name for r in segs], orientation="h",
            marker_color=[T.PINK if r.missing else T.TEAL for r in segs],
            text=["missing data" if r.missing else money(r.tam, cur) for r in segs], textposition="outside",
            hovertemplate="%{y}<br>%{text}<extra></extra>"))
        fig.update_xaxes(tickprefix="$", tickformat="~s", range=[0, max([r.tam for r in segs] + [1]) * 1.3])
        st.plotly_chart(plot_layout(fig, 60 + 48 * len(segs)), width="stretch")
    with right:
        st.markdown("**How sure are we? Range of estimates**")
        sc_ = engine.scenarios(pack, overrides)
        rows_ = [("Extreme range", sc_["low"], sc_["high"], "#A4B8C4"), ("Realistic P10–P90", mc["p10"], mc["p90"], T.AQUA)]
        fig = go.Figure()
        for i, (lab, lo_, hi_, colr) in enumerate(rows_):
            fig.add_trace(go.Scatter(x=[lo_, hi_], y=[lab, lab], mode="lines+markers+text", line=dict(color=colr, width=10 if i else 4),
                                     marker=dict(size=10, color=colr), text=[money(lo_, cur), money(hi_, cur)],
                                     textposition=["middle left", "middle right"], hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=[bu["tam"]], y=["Base case"], mode="markers+text", marker=dict(size=14, color=T.TEAL, symbol="diamond"),
                                 text=[money(bu["tam"], cur)], textposition="middle right", hoverinfo="skip"))
        if td["available"]:
            fig.add_trace(go.Scatter(x=[td["tam"]], y=["Top-down check"], mode="markers+text",
                                     marker=dict(size=12, color=T.NAVY, symbol="circle"), text=[money(td["tam"], cur)],
                                     textposition="middle right", hoverinfo="skip"))
        fig.add_vline(x=bu["tam"], line_dash="dot", line_color=T.TEAL, line_width=1)
        cats = ["Top-down check", "Base case", "Realistic P10–P90", "Extreme range"] if td["available"] else ["Base case", "Realistic P10–P90", "Extreme range"]
        fig.update_yaxes(categoryorder="array", categoryarray=cats)
        fig.update_xaxes(type="log", tickprefix="$", tickformat="~s", title="USD per year (log scale)",
                         range=[__import__("math").log10(sc_["low"] * 0.45 or 1), __import__("math").log10(sc_["high"] * 2.2 or 10)])
        st.plotly_chart(plot_layout(fig, 270), width="stretch")
        st.caption("Realistic range: 80% of simulated outcomes fall inside it. Extreme range: every input at its low or high end at once.")

    st.markdown("**The formula**")
    st.latex(r"\text{TAM}=\sum_{\text{segments}}\text{Firms}\times\text{Need share}\times\text{FTE per firm}\times"
             r"\underbrace{\text{Onshore wage}\times\text{Price ratio}}_{\text{price per FTE}=" + money(bu["price_per_fte"], cur).replace("$", r"\$") + "}")
    st.caption("Cross-check (top-down): analyst jobs × share in target industries × share outsourceable × price per FTE. "
               "SAM = TAM × serviceable share; SOM = SAM × obtainable share.")
    st.markdown("**Data gaps and caveats**")
    if not flg:
        st.success("No missing data or caveats.")
    for f in flg:
        st.markdown(f"<div class='flag {f['level']}'><b>{f['level'].title()}</b> · {f['text']}</div>", unsafe_allow_html=True)

# =========================================================================== Assumptions
with tabs[1]:
    st.markdown("Change any input: the TAM at the top updates at once. Inputs you change are marked "
                + T.badge("override") + ". Pink " + T.badge("missing") + " inputs need a value.", unsafe_allow_html=True)
    defs_active = engine.flatten_inputs(pack)
    base_vals = engine.resolve(pack, None)
    ov_store = ss.overrides.setdefault(pid, {})

    def control(path: str, kind: str = "slider", lo=0.0, hi=100.0, step=1.0, fmt=None):
        d = defs_active[path]
        key = wkey(pid, path)
        cur_v = overrides.get(path, base_vals.get(path))
        if key not in ss:
            ss[key] = to_widget(d, cur_v)
        t = engine.effective_type(pack, path, overrides)
        src = f" &nbsp;{d['source_id']}" if d.get("source_id") else ""
        label = d["label"]
        cA, cB = st.columns([3, 1.1])
        with cA:
            if kind == "slider":
                st.slider(label, min_value=float(lo), max_value=float(hi), step=float(step), key=key,
                          format=fmt or ("%.0f%%" if d.get("unit") == "share" else "%.2f"), help=d.get("note"))
            else:
                st.number_input(label, min_value=0.0, step=float(step), key=key, format=fmt or "%.0f", help=d.get("note"))
        with cB:
            rng = ""
            if d.get("low") is not None and d.get("high") is not None and d["low"] != d["high"]:
                f_ = (lambda x: f"{x:.0%}") if d.get("unit") == "share" else (lambda x: f"{x:,.0f}" if x >= 100 else f"{x:g}")
                rng = f"<br/><span class='small'>range {f_(d['low'])}–{f_(d['high'])}</span>"
            st.markdown(f"<div style='padding-top:30px'>{T.badge(t)}<span class='small'>{src}</span>{rng}</div>",
                        unsafe_allow_html=True)
        v = from_widget(d, ss[key])
        base = base_vals.get(path)
        if base is None and v == 0:
            ov_store.pop(path, None)
        elif base is None or abs(v - base) > 1e-9:
            ov_store[path] = v
        else:
            ov_store.pop(path, None)

    a1, a2 = st.columns(2, gap="large")
    with a1:
        st.markdown("##### Price per analyst-equivalent (all segments)")
        control("shared.offshore_price_ratio", lo=10, hi=100, step=1)
        control("shared.onshore_wage", kind="number", step=1000)
        st.markdown("##### Market capture (SAM / SOM)")
        control("ss.serviceable_share", lo=0, hi=100, step=5)
        control("ss.obtainable_share", lo=0, hi=50, step=1)
        st.markdown("##### Top-down cross-check")
        control("td.analyst_jobs", kind="number", step=1000)
        control("td.outsourceable_share", lo=0, hi=30, step=0.5, fmt="%.1f%%")
    with a2:
        st.markdown("##### Customer segments")
        for seg in pack["segments"]:
            sid = seg["id"]
            r = next(x for x in bu["segments"] if x.id == sid)
            title = f"{seg['name']} — {'⚠ missing data' if r.missing else money(r.tam, cur)}"
            with st.expander(title, expanded=bool(r.missing)):
                control(f"seg.{sid}.count", kind="number", step=10)
                control(f"seg.{sid}.need_share", lo=0, hi=100, step=5)
                control(f"seg.{sid}.fte_per_firm", lo=0, hi=10, step=0.25, fmt="%.2f FTE")
    ss.overrides[pid] = ov_store
    if {k_: v_ for k_, v_ in ov_store.items() if k_ in valid_paths} != overrides:
        st.rerun()  # recalculate KPIs with the new inputs
    if ov_store:
        st.markdown("##### Your changes")
        st.dataframe(pd.DataFrame([{"Input": engine.label_for(pack, p_), "Pack value": base_vals.get(p_), "Your value": v_}
                                   for p_, v_ in ov_store.items() if p_ in valid_paths]), hide_index=True, width="stretch")

# =========================================================================== Sensitivity
with tabs[2]:
    c1, c2 = st.columns([1.2, 1])
    with c1:
        st.markdown("**What moves the TAM most** (one input at its low or high end, the rest at base)")
        top = list(reversed(torn[:10]))
        fig = go.Figure()
        base = bu["tam"]
        fig.add_trace(go.Bar(y=[t["label"] for t in top], x=[t["tam_low"] - base for t in top], base=base, orientation="h",
                             marker_color=T.PINK, name="Low", hovertemplate="Low input → %{customdata}<extra></extra>",
                             customdata=[money(t["tam_low"], cur) for t in top]))
        fig.add_trace(go.Bar(y=[t["label"] for t in top], x=[t["tam_high"] - base for t in top], base=base, orientation="h",
                             marker_color=T.AQUA, name="High", hovertemplate="High input → %{customdata}<extra></extra>",
                             customdata=[money(t["tam_high"], cur) for t in top]))
        fig.add_vline(x=base, line_color=T.NAVY, line_width=1)
        fig.update_layout(barmode="overlay")
        fig.update_xaxes(tickprefix="$", tickformat="~s")
        st.plotly_chart(plot_layout(fig, 70 + 34 * len(top)), width="stretch")
    with c2:
        st.markdown("**Distribution of 3,000 simulated TAMs**")
        fig = go.Figure(go.Histogram(x=mc["draws"], nbinsx=45, marker_color=T.AQUA, opacity=0.85))
        for lab, x, colr in (("P10", mc["p10"], T.NAVY), ("P50", mc["p50"], T.TEAL), ("P90", mc["p90"], T.NAVY)):
            fig.add_vline(x=x, line_dash="dash", line_color=colr, annotation_text=f"{lab} {money(x, cur)}", annotation_position="top")
        fig.update_xaxes(tickprefix="$", tickformat="~s")
        st.plotly_chart(plot_layout(fig, 300), width="stretch")
        st.caption(f"Each uncertain input is drawn from a triangle (low, base, high). Seed {mc['seed']}, so results repeat exactly.")
    st.markdown("**Scenarios**")
    sc = engine.scenarios(pack, overrides)
    st.dataframe(pd.DataFrame([
        {"Scenario": "Extreme low (every input at low)", "TAM": money(sc["low"], cur)},
        {"Scenario": "Realistic low (P10)", "TAM": money(mc["p10"], cur)},
        {"Scenario": "Base case", "TAM": money(sc["base"], cur)},
        {"Scenario": "Realistic high (P90)", "TAM": money(mc["p90"], cur)},
        {"Scenario": "Extreme high (every input at high)", "TAM": money(sc["high"], cur)},
    ]), hide_index=True, width="stretch")
    st.markdown("**Two methods compared**")
    m1, m2 = st.columns([1, 1.3])
    with m1:
        fig = go.Figure(go.Bar(x=["Bottom-up<br>(customers × spend)", "Top-down<br>(labour pool)"],
                               y=[bu["tam"], td["tam"] or 0], marker_color=[T.TEAL, T.NAVY],
                               text=[money(bu["tam"], cur), money(td["tam"], cur) if td["available"] else "missing data"],
                               textposition="outside"))
        fig.update_yaxes(tickprefix="$", tickformat="~s", range=[0, max(bu["tam"], td["tam"] or 0) * 1.25])
        st.plotly_chart(plot_layout(fig, 280), width="stretch")
    with m2:
        if td["available"]:
            g = res["method_gap"]
            verdict = "agree closely" if abs(g) < 0.15 else "broadly agree" if abs(g) < 0.35 else "disagree: reconcile before presenting"
            st.markdown(f"<div class='card'>The two methods <b>{verdict}</b> ({g:+.0%}).<br/><br/>"
                        f"<b>Bottom-up</b> counts customer firms from regulators and multiplies by the work each could outsource.<br/>"
                        f"<b>Top-down</b> starts from {res['values']['td.analyst_jobs']:,.0f} analyst jobs (BLS) and asks what share of that work "
                        f"could move to a provider.<br/><br/><span class='small'>Both use the same price per FTE, so they are not fully "
                        f"independent: they cross-check volume, not price.</span></div>", unsafe_allow_html=True)
        else:
            st.info("Top-down cross-check is not available for this market: " + ", ".join(td["missing"]) + " is missing. "
                    "Enter it in Assumptions to turn the cross-check on.")

# =========================================================================== Sources & audit
with tabs[3]:
    st.markdown("**Source register**: every external number, with its link and date")
    st.dataframe(pd.DataFrame([{"ID": s["id"], "Publisher": s["publisher"], "Title": s["title"], "Fact used": s["fact"],
                                "Published": s["published"], "Accessed": s["accessed"], "Link": s["url"]} for s in pack["sources"]]),
                 hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn("Link", display_text="open ↗"),
                                "Fact used": st.column_config.TextColumn(width="large")})
    st.markdown("**Input register**: what each input is and how sure we are")
    rows = []
    for path, d in engine.flatten_inputs(pack).items():
        v = res["values"].get(path)
        rows.append({"Input": engine.label_for(pack, path),
                     "Value": "missing" if v is None else (f"{v:.0%}" if d.get("unit") == "share" else f"{v:,.0f}" if v >= 100 else f"{v:g}"),
                     "Unit": d.get("unit"), "Evidence": T.BADGE[engine.effective_type(pack, path, overrides)][2],
                     "Source": d.get("source_id") or "", "Note": d.get("note", "")})
    df = pd.DataFrame(rows)

    def colour(val):
        fg, bg, _ = next((b for b in T.BADGE.values() if b[2] == val), ("#000", "#fff", ""))
        return f"background-color:{bg};color:{fg};font-weight:600"
    st.dataframe(df.style.map(colour, subset=["Evidence"]), hide_index=True, width="stretch",
                 column_config={"Note": st.column_config.TextColumn(width="large")})
    cA, cB = st.columns(2)
    with cA:
        st.markdown("**Calculation trace** (copy into any calculator to check)")
        st.code("\n".join(engine.trace(pack, res)), language=None)
    with cB:
        st.markdown("**Evidence mix**")
        cnt = {T.BADGE[k_][2]: v_ for k_, v_ in conf["counts"].items() if v_}
        fig = go.Figure(go.Bar(x=list(cnt.values()), y=list(cnt.keys()), orientation="h",
                               marker_color=[next(b[1] for b in T.BADGE.values() if b[2] == k_) for k_ in cnt],
                               marker_line_color=T.NAVY, marker_line_width=0.5, text=list(cnt.values()), textposition="outside"))
        st.plotly_chart(plot_layout(fig, 220), width="stretch")
        st.caption("AI never supplies a number in this register: counts come from public sources, the rest are labelled.")

# =========================================================================== AI Analyst
with tabs[4]:
    out = ss.ai_out.setdefault(pid, {})
    st.markdown(f"<div class='card small'><b>AI provider chain:</b> {' → '.join(status['chain'])} · model <code>{status['model']}</code>. "
                "If one provider fails, the next is used; offline rules always work. "
                "The AI reads, explains and challenges. <b>The Python engine does every calculation.</b></div>",
                unsafe_allow_html=True)
    b1, b2, b3 = st.columns(3)
    if b1.button("💬 Explain this TAM", width="stretch"):
        with st.spinner("Writing an explanation..."):
            out["explain"] = (*ai.explain(pack, res, flg, mc, overrides), PJ + OJ)
    if b2.button("🧐 Challenge my TAM", width="stretch", type="primary"):
        with st.spinner("Playing the sceptical investor..."):
            out["challenge"] = (*ai.challenge(pack, res, flg, torn, mc, overrides), PJ + OJ)
    with b3.popover("✦ Draft a new market", width="stretch"):
        st.markdown("AI drafts the segments and where to find data. All counts start as **missing** until you add sourced values.")
        nsvc = st.text_input("Service", placeholder="e.g. Outsourced payroll services")
        ngeo = st.text_input("Geography", placeholder="e.g. United Kingdom")
        if st.button("Draft pack"):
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
                    ss.pack_id = newp["id"]
                    ss.parsed = None
                    st.toast(f"Drafted with {prov}. Fill in the missing counts under Assumptions.")
                    st.rerun()
    for key_, title in (("explain", "Explanation"), ("challenge", "Investor challenge")):
        if key_ in out:
            text, prov, fp = out[key_]
            with st.container(border=True):
                st.markdown(f"**{title}**")
                if fp != PJ + OJ:
                    st.warning("Inputs have changed since this was written. Click the button again to refresh it.")
                st.markdown(text)
                st.caption(f"Generated by {prov}. Numbers come from the engine; check them against the KPI cards.")

    st.markdown("##### Ask the analyst")
    st.caption("Try: *What if private equity firms need 3 FTE each?* · *Which inputs are weakest?* · *Where does the corporate count come from?*")
    hist = ss.chat.setdefault(pid, [])
    box = st.container(height=380, border=True)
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
        editable = {p_: d for p_, d in engine.flatten_inputs(pack).items()}
        with st.spinner("Thinking..."):
            r_ = ai.chat([{"role": m["role"], "content": m["content"]} for m in hist], pack, res, flg, mc, overrides, editable)
        meta = r_["provider"]
        if r_["actions"]:
            before = bu["tam"]
            trial = {**overrides, **{a["path"]: a["value"] for a in r_["actions"]}}
            after = engine.run(pack, trial)["bottom_up"]["tam"]
            changes = "; ".join(f"{engine.label_for(pack, a['path'])} → {a['value']:.0%}" if editable[a['path']].get('unit') == 'share'
                                else f"{engine.label_for(pack, a['path'])} → {a['value']:,.4g}" for a in r_["actions"])
            r_["reply"] += f"\n\n**Applied:** {changes}.\n\n**Engine result:** TAM {money(before, cur)} → **{money(after, cur)}** ({(after - before) / before:+.0%})."
            ss.pending = (pid, "set", r_["actions"])
            meta += " · change applied; use Reset in the sidebar to undo"
        hist.append({"role": "assistant", "content": r_["reply"], "meta": meta})
        st.rerun()

# =========================================================================== Quick calculator
with tabs[5]:
    st.markdown("A fast, simple TAM for **any** market: accounts × annual contract value. Use it for a first answer in a client call, "
                "then build a full pack for anything you will present.")
    qc1, qc2 = st.columns([1, 1.2], gap="large")
    with qc1:
        if st.button("Prefill from the current market"):
            ss["qc_acc"] = float(round(sum(r.firms or 0 for r in bu["segments"])))
            ss["qc_acv"] = float(round(bu["tam"] / max(sum(r.addressable_firms for r in bu["segments"]), 1)))
            ss["qc_addr"] = float(round(100 * sum(r.addressable_firms for r in bu["segments"]) / max(ss["qc_acc"], 1)))
        for k_, v_ in (("qc_acc", 5000.0), ("qc_acv", 50000.0), ("qc_addr", 40.0)):
            ss.setdefault(k_, v_)
        acc = st.number_input("Number of target accounts", min_value=0.0, step=100.0, key="qc_acc", format="%.0f")
        acv = st.number_input("Average annual contract value (USD)", min_value=0.0, step=1000.0, key="qc_acv", format="%.0f")
        addr = st.slider("Share of accounts that need the service", 0.0, 100.0, step=1.0, format="%.0f%%", key="qc_addr")
        serv = st.slider("Share you can serve today (SAM)", 0.0, 100.0, 60.0, 5.0, format="%.0f%%")
        obt = st.slider("Share you can win in 3 years (SOM)", 0.0, 50.0, 5.0, 1.0, format="%.0f%%")
    q_tam = acc * addr / 100 * acv
    q_sam, q_som = q_tam * serv / 100, q_tam * serv / 100 * obt / 100
    with qc2:
        cc = st.columns(3)
        for col, (lab, val) in zip(cc, (("TAM", q_tam), ("SAM", q_sam), ("SOM", q_som))):
            col.markdown(f"<div class='kpi {'main' if lab == 'TAM' else ''}'><div class='lab'>{lab}</div><div class='val'>{money(val)}</div></div>",
                         unsafe_allow_html=True)
        fig = go.Figure(go.Funnel(y=["TAM", "SAM", "SOM"], x=[q_tam, q_sam, q_som], marker_color=[T.TEAL, T.AQUA, T.NAVY],
                                  texttemplate="%{y}: %{customdata}", customdata=[money(q_tam), money(q_sam), money(q_som)]))
        st.plotly_chart(plot_layout(fig, 260), width="stretch")
        st.caption(f"TAM = {acc:,.0f} accounts × {addr:.0f}% × {money(acv)} = {money(q_tam)}. "
                   "These inputs are yours: label them as assumptions if you share the result.")

# =========================================================================== Export
with tabs[6]:
    st.markdown("Everything reflects your current inputs and segments.")
    e1, e2 = st.columns(2, gap="large")
    fname = f"TAM_{pack['geography'].replace(' ', '_')}_{pack['base_year']}"
    with e1:
        with st.container(border=True):
            st.markdown("**Excel model** · live formulas")
            st.caption("Inputs, bottom-up, top-down, summary and sources sheets. Change a blue cell and the TAM recalculates in Excel.")
            st.download_button("⬇ Download Excel", _export("xlsx", PJ, OJ, ""), f"{fname}.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch", type="primary")
        with st.container(border=True):
            st.markdown("**One-page PDF summary**")
            st.caption("TAM, range, cross-check, charts, every input with its evidence type, and all sources.")
            st.download_button("⬇ Download PDF", _export("pdf", PJ, OJ, ""),
                               f"{fname}.pdf", "application/pdf", width="stretch")
    with e2:
        with st.container(border=True):
            st.markdown("**Agent knowledge file** · for Copilot Studio or Teams")
            st.caption("Upload this to a Copilot Studio agent as knowledge, so colleagues can ask about this market in Teams.")
            st.download_button("⬇ Download .md", _export("md", PJ, OJ, ""), f"{fname}_agent_knowledge.md",
                               "text/markdown", width="stretch")
        with st.container(border=True):
            st.markdown("**Market pack (JSON)** · reuse or share")
            st.caption("The full pack with your changes saved in. Drop it in data/packs to make it a permanent market.")
            st.download_button("⬇ Download JSON", json.dumps(engine.apply_overrides_to_pack(pack, overrides), indent=2),
                               f"{pack['id']}.json", "application/json", width="stretch")

st.markdown("<div class='small' style='text-align:center;margin-top:24px'>PS Market Sizer · Prism Sprint prototype · "
            "estimates from public data and labelled assumptions, not audited figures</div>", unsafe_allow_html=True)
