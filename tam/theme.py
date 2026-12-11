"""Preferred Square look: colours from the PS Power BI theme, CSS and small HTML helpers."""
import base64
from pathlib import Path

TEAL = "#25635C"     # primary (PS theme dataColors[0])
AQUA = "#01C6B2"     # accent
MINT = "#D0F7F0"     # light fill
NAVY = "#05304D"     # text
PINK = "#F11576"     # alerts, missing data
CREAM = "#F9F5AA"    # proxy highlight
SERIES = ["#25635C", "#01C6B2", "#05304D", "#3599B8", "#4AC5BB", "#F4D25A", "#FB8281", "#B687AC"]

BADGE = {  # evidence type -> (text, background, label)
    "sourced": (TEAL, MINT, "Sourced"),
    "derived": (NAVY, "#DCE7F0", "Derived"),
    "proxy": ("#6B5900", CREAM, "Proxy"),
    "assumption": ("#8A0F47", "#FCE4EF", "Assumption"),
    "missing": ("#FFFFFF", PINK, "Missing"),
    "override": ("#4B2C8F", "#E6E0F8", "Your input"),
}

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def img_b64(name: str) -> str:
    return base64.b64encode((ASSETS / name).read_bytes()).decode()


def badge(t: str) -> str:
    fg, bg, lab = BADGE.get(t, BADGE["assumption"])
    return (f"<span style='background:{bg};color:{fg};padding:2px 8px;border-radius:999px;"
            f"font-size:0.72rem;font-weight:600;white-space:nowrap'>{lab}</span>")


CSS = f"""
<style>
.stApp {{ background: linear-gradient(135deg, #F2FBF8 0%, #FFFFFF 45%, #FDFCEE 100%); }}
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 3.4rem; max-width: 1500px; }}
h1, h2, h3, h4 {{ color: {NAVY}; letter-spacing: -0.01em; }}
.ps-band {{ background: {TEAL}; border-radius: 16px; padding: 14px 22px; display: flex; align-items: center;
           justify-content: space-between; margin-bottom: 14px; box-shadow: 0 6px 20px rgba(37,99,92,0.18); }}
.ps-band .left {{ display: flex; align-items: center; gap: 18px; }}
.ps-band .divider {{ width: 1px; height: 38px; background: rgba(255,255,255,0.35); }}
.ps-band .title {{ color: #fff; font-size: 1.45rem; font-weight: 700; line-height: 1.1; }}
.ps-band .sub {{ color: {MINT}; font-size: 0.85rem; }}
.ps-chip {{ background: rgba(255,255,255,0.14); color: #fff; border: 1px solid rgba(255,255,255,0.35);
           padding: 6px 12px; border-radius: 999px; font-size: 0.8rem; white-space: nowrap; }}
.ps-chip .dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; }}
.kpi {{ background: #fff; border: 1px solid #E1ECEA; border-radius: 14px; padding: 14px 16px; height: 100%;
       box-shadow: 0 2px 8px rgba(5,48,77,0.04); }}
.kpi.main {{ background: {MINT}; border-color: {AQUA}; }}
.kpi .lab {{ color: #4A6272; font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.04em; font-weight: 600; }}
.kpi .val {{ color: {TEAL}; font-size: 1.35rem; white-space: nowrap; font-weight: 700; line-height: 1.25; margin-top: 2px; }}
.kpi .sub {{ color: #5F6B6D; font-size: 0.8rem; }}
.card {{ background: #fff; border: 1px solid #E1ECEA; border-radius: 14px; padding: 14px 18px; margin-bottom: 10px; }}
.flag {{ border-left: 4px solid; padding: 6px 10px; margin: 4px 0; border-radius: 6px; font-size: 0.86rem; background: #fff; }}
.flag.missing {{ border-color: {PINK}; }} .flag.check {{ border-color: {PINK}; background: #FFF4F8; }} .flag.stale {{ border-color: #F4D25A; }}
.flag.proxy {{ border-color: #B59525; }} .flag.caveat {{ border-color: #A4B8C4; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 4px; }}
.stTabs [data-baseweb="tab"] {{ background: #fff; border: 1px solid #E1ECEA; border-radius: 10px 10px 0 0; padding: 8px 14px; }}
.stTabs [aria-selected="true"] {{ background: {MINT}; color: {TEAL}; font-weight: 600; }}
div.stButton > button, div.stDownloadButton > button {{ border-radius: 10px; font-weight: 600; }}
section[data-testid="stSidebar"] {{ background: #F7FBFA; border-right: 1px solid #E1ECEA; }}
.steptitle {{ font-weight: 700; color: {NAVY}; font-size: 1.05rem; margin-bottom: 4px; display: flex; align-items: center; gap: 8px; }}
.steptitle .num {{ background: {TEAL}; color: #fff; width: 24px; height: 24px; border-radius: 50%; display: inline-flex;
                  align-items: center; justify-content: center; font-size: 0.8rem; }}
.hero {{ background: {MINT}; border: 1px solid {AQUA}; border-radius: 16px; padding: 16px 22px; }}
.hero .big {{ color: {TEAL}; font-size: 2.6rem; font-weight: 800; line-height: 1.1; margin-top: 6px; }}
.hero .big span {{ font-size: 1.05rem; font-weight: 600; color: #4A6272; }}
.hero .sentence {{ color: {NAVY}; font-size: 0.98rem; margin-top: 6px; }}
.tabintro {{ background: #fff; border-left: 4px solid {AQUA}; border-radius: 8px; padding: 8px 14px; margin: 6px 0 14px; color: {NAVY}; }}
.step {{ background: #fff; border-left: 4px solid {AQUA}; border-radius: 8px; padding: 8px 14px; margin: 4px 0 14px; }}
.ctl {{ margin-bottom: -6px; }}
.crumb {{ color: #4A6272; font-size: 0.88rem; margin: -4px 0 10px; }}
.strip {{ background: {MINT}; border: 1px solid {AQUA}; border-radius: 12px; padding: 10px 16px; margin-bottom: 14px; color: {NAVY}; }}
.strip b {{ color: {TEAL}; font-size: 1.15rem; }}
.strip .lab {{ font-size: 0.75rem; font-weight: 700; letter-spacing: 0.05em; color: #4A6272; }}
.strip .sep {{ color: #A4B8C4; margin: 0 8px; }}
.steps {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 14px; }}
.steps .s {{ background: #fff; border: 1px solid #E1ECEA; border-radius: 14px; padding: 12px 16px; color: {NAVY}; }}
.steps .num {{ background: {TEAL}; color: #fff; width: 22px; height: 22px; border-radius: 50%; display: inline-flex;
              align-items: center; justify-content: center; font-size: 0.75rem; margin-right: 8px; }}
.side-card {{ background: #fff; border: 1px solid {AQUA}; border-radius: 12px; padding: 10px 12px; margin-top: 8px; }}
.side-card .lab {{ font-size: 0.7rem; font-weight: 700; letter-spacing: 0.05em; color: #4A6272; text-transform: uppercase; }}
.side-card .mk {{ font-size: 0.82rem; color: {NAVY}; margin: 2px 0 4px; }}
.side-card .tam {{ font-size: 1.4rem; font-weight: 800; color: {TEAL}; }}
.side-card .tam span {{ font-size: 0.8rem; font-weight: 500; color: #4A6272; }}
[data-testid="stSidebarNav"] a span {{ font-size: 0.95rem; }}
/* ---------- motion: entrance, hover, scroll reveal (CSS only, no scripts) ---------- */
@keyframes psFadeUp {{ from {{ opacity: 0; transform: translateY(14px); }} to {{ opacity: 1; transform: none; }} }}
@keyframes psPop {{ 0% {{ opacity: 0; transform: scale(.92); }} 60% {{ opacity: 1; transform: scale(1.03); }} 100% {{ transform: scale(1); }} }}
@keyframes psShine {{ from {{ background-position: 200% 0; }} to {{ background-position: -200% 0; }} }}
.ps-band, .steps .s, .strip, .side-card, .crumb {{ animation: psFadeUp .45s ease-out both; }}
.steps .s:nth-child(2) {{ animation-delay: .08s; }} .steps .s:nth-child(3) {{ animation-delay: .16s; }}
.hero {{ animation: psFadeUp .5s ease-out both; }}
.hero .big {{ display: inline-block; animation: psPop .7s cubic-bezier(.2,.8,.2,1) .15s both;
  background: linear-gradient(90deg, {TEAL} 0%, {TEAL} 40%, {AQUA} 50%, {TEAL} 60%, {TEAL} 100%);
  background-size: 200% 100%; -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }}
.hero .big {{ animation: psPop .7s cubic-bezier(.2,.8,.2,1) .15s both, psShine 2.2s ease-in-out .9s 1 both; }}
.hero .big span {{ -webkit-text-fill-color: #4A6272; }}
.kpi {{ animation: psFadeUp .5s ease-out both; transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease; }}
.kpi:hover, .steps .s:hover {{ transform: translateY(-3px); box-shadow: 0 10px 24px rgba(5,48,77,.10); border-color: {AQUA}; }}
.steps .s {{ transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease; }}
div.stButton > button, div.stDownloadButton > button, [data-testid="stPageLink"] a {{ transition: transform .15s ease, box-shadow .15s ease; }}
div.stButton > button:hover, div.stDownloadButton > button:hover {{ transform: translateY(-1px); box-shadow: 0 6px 16px rgba(37,99,92,.22); }}
[data-testid="stPageLink"] a:hover {{ transform: translateX(4px); }}
@supports (animation-timeline: view()) {{
  @keyframes psReveal {{ from {{ opacity: 0; transform: translateY(28px) scale(.985); }} to {{ opacity: 1; transform: none; }} }}
  [data-testid="stMain"] [data-testid="stPlotlyChart"], [data-testid="stMain"] [data-testid="stDataFrame"], [data-testid="stMain"] [data-testid="stExpander"] {{
    animation: psReveal linear both; animation-timeline: view(); animation-range: entry 0% cover 22%; }}
}}
@media (prefers-reduced-motion: reduce) {{ *, *::before, *::after {{ animation: none !important; transition: none !important; }} }}
.hint {{ color: #4A6272; font-size: 0.92rem; margin: 4px 0 8px; }}
.hero .tag {{ display: table; background: #fff; color: {TEAL}; border: 1px solid {AQUA}; border-radius: 999px;
             padding: 2px 10px; font-size: 0.75rem; font-weight: 700; margin-bottom: 4px; }}
.st-key-sugs button {{ background: #fff; border: 1px solid #D5E3E0; border-radius: 14px; min-height: 64px; text-align: left;
                      justify-content: flex-start; white-space: normal; color: {NAVY}; font-weight: 500; }}
.st-key-sugs button:hover {{ border-color: {AQUA}; background: {MINT}; color: {TEAL}; }}
[class*="st-key-pager_"] button {{ min-height: 34px; padding: 2px 6px; }}
[class*="st-key-pager_"] {{ margin: 4px 0 8px; }}
.flow-title {{ margin: 18px 0 6px; color: #4A6272; font-size: .78rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; }}
[class*="st-key-flow_"] {{ background: #fff; border: 1px solid #D5E3E0; border-radius: 16px; padding: 8px 10px;
   box-shadow: 0 4px 14px rgba(5,48,77,.06); animation: psFadeUp .4s ease-out both; }}
[class*="st-key-flow_"] button {{ min-height: 38px; border-radius: 999px; font-weight: 600; white-space: nowrap;
   transition: transform .15s ease, box-shadow .15s ease, background .15s ease; }}
[class*="st-key-flow_"] button[kind="secondary"] {{ background: {MINT}33; border: 1px solid #D5E3E0; color: {NAVY}; }}
[class*="st-key-flow_"] button[kind="secondary"]:hover:not(:disabled) {{ background: {MINT}; border-color: {AQUA}; color: {TEAL};
   transform: translateY(-1px); box-shadow: 0 4px 10px rgba(1,198,178,.18); }}
[class*="st-key-flow_"] button[kind="primary"] {{ background: {TEAL}; border-color: {TEAL}; color: #fff; }}
[class*="st-key-flow_"] button[kind="primary"]:hover:not(:disabled) {{ background: {NAVY}; transform: translateY(-1px); }}
[class*="st-key-flow_"] button[kind="primary"]:disabled {{ background: {TEAL}; color: #fff; opacity: 1; box-shadow: 0 0 0 3px {AQUA}55; }}
[class*="st-key-flow_"] button p {{ font-size: .85rem; }}
.pager-title {{ padding: 2px 0 6px; color: {NAVY}; font-size: 0.95rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.ask {{ font-size: 1.1rem; color: {NAVY}; font-weight: 600; margin: 2px 0 10px; }}
.st-key-clarify {{ border-color: {AQUA} !important; background: #fff; animation: psFadeUp .4s ease-out both; }}
.chart-note {{ color: #4A6272; font-size: 0.9rem; margin-bottom: 6px; }}
.lib-title {{ font-weight: 700; color: {NAVY}; font-size: 1rem; }}
.lib-tam {{ color: {TEAL}; font-size: 1.5rem; font-weight: 800; margin: 2px 0; }}
.lib-tam span {{ font-size: 0.8rem; font-weight: 500; color: #4A6272; }}
[data-testid="stForm"] textarea {{ font-size: 1.05rem; }}
.small {{ font-size: 0.8rem; color: #5F6B6D; }}
.formula {{ background: #fff; border: 1px dashed {AQUA}; border-radius: 12px; padding: 6px 12px; }}
</style>
"""
