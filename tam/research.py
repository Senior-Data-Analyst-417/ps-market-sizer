"""Live AI research: size any market from free public sources, in real time.

Tools (all free; no paid key):
    - World Bank Open Data API: population, GDP, household spend, firms... per country (official, dated)
    - Wikipedia API: background facts and figures, with a link to the page
    - Tavily web search: optional, only if TAVILY_API_KEY is set (free tier)

Anti-hallucination rule: a number found by research counts as SOURCED only if the AI quotes the
sentence it came from AND the code finds that quote, with that number, in the retrieved text.
Anything else becomes a labelled ASSUMPTION. The engine still does all the arithmetic.
"""
from __future__ import annotations

import html
import json
import os
import re
from datetime import date

import requests

from . import ai

UA = {"User-Agent": "PS-Market-Sizer/1.1 (https://github.com/Senior-Data-Analyst-417/ps-market-sizer; research prototype)"}
RESTC_API = os.environ.get("RESTC_API", "https://restcountries.com/v3.1")
WB_API = os.environ.get("WB_API", "https://api.worldbank.org/v2")
WIKI_API = os.environ.get("WIKI_API", "https://en.wikipedia.org/w/api.php")
TAVILY_API = os.environ.get("TAVILY_API", "https://api.tavily.com/search")
TODAY = date.today().isoformat()

WB_INDICATORS = {
    "SP.POP.TOTL": "Population, total",
    "SP.POP.1564.TO": "Population ages 15-64",
    "SP.URB.TOTL": "Urban population",
    "SL.TLF.TOTL.IN": "Labour force, total",
    "NY.GDP.MKTP.CD": "GDP (current US$)",
    "NY.GDP.PCAP.CD": "GDP per capita (current US$)",
    "NE.CON.PRVT.CD": "Household final consumption expenditure (current US$)",
    "CM.MKT.LDOM.NO": "Listed domestic companies, total",
    "IC.BUS.NREG": "New businesses registered (number)",
}


# --------------------------------------------------------------------------- tools
class Evidence:
    """Everything retrieved, numbered E1, E2... so the AI can cite it and the code can check it."""

    def __init__(self):
        self.items: list[dict] = []

    def add(self, kind, title, url, text, published="", value=None) -> dict:
        same = next((e for e in self.items if e["url"] == url and e["kind"] == kind), None)
        if same and kind != "World Bank":
            return same
        e = {"id": f"E{len(self.items) + 1}", "kind": kind, "title": title, "url": url,
             "text": text, "published": published, "value": value, "accessed": TODAY}
        self.items.append(e)
        return e

    def get(self, eid):
        return next((e for e in self.items if e["id"] == eid), None)


def _get(url, params=None, timeout=30, tries=2):
    """GET JSON with one patient retry (public APIs can be slow or rate-limited from shared cloud hosts)."""
    import time as _t
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            if r.status_code == 429 and i + 1 < tries:
                _t.sleep(3)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            last = e
            if i + 1 < tries:
                _t.sleep(2)
    raise last


def population_fallback(country: dict, ev: Evidence) -> dict | None:
    """Total population from REST Countries when the World Bank API is unreachable."""
    data = _get(f"{RESTC_API}/alpha/{country['id']}", {"fields": "name,population"}, timeout=20)
    row = data[0] if isinstance(data, list) else data
    if not row.get("population"):
        return None
    url = f"https://restcountries.com/v3.1/alpha/{country['id']}"
    txt = f"Population of {row['name']['common']}: {row['population']:,}"
    return ev.add("REST Countries", f"REST Countries: population of {row['name']['common']}", url, txt,
                  published="latest", value=float(row["population"]))


_COUNTRIES: dict | None = None


def wb_country(name: str) -> dict | None:
    """Match a country name to World Bank ISO codes."""
    global _COUNTRIES
    if _COUNTRIES is None:
        data = _get(f"{WB_API}/country", {"format": "json", "per_page": 400})
        _COUNTRIES = {c["name"].lower(): c for c in data[1] if c.get("region", {}).get("value") != "Aggregates"}
    n = name.lower().strip()
    alias = {"usa": "united states", "us": "united states", "america": "united states", "uk": "united kingdom",
             "britain": "united kingdom", "ksa": "saudi arabia", "uae": "united arab emirates", "korea": "korea, rep."}
    n = alias.get(n, n)
    if n in _COUNTRIES:
        return _COUNTRIES[n]
    return next((c for k, c in _COUNTRIES.items() if n in k or k in n), None)


def wb_indicator(country: dict, code: str, ev: Evidence) -> dict | None:
    data = _get(f"{WB_API}/country/{country['id']}/indicator/{code}", {"format": "json", "mrnev": 1})
    if not isinstance(data, list) or len(data) < 2 or not data[1]:
        return None
    row = data[1][0]
    if row.get("value") is None:
        return None
    url = f"https://data.worldbank.org/indicator/{code}?locations={country['iso2Code']}"
    txt = f"{row['indicator']['value']}, {row['country']['value']}, {row['date']}: {row['value']:,.0f}"
    return ev.add("World Bank", f"World Bank: {row['indicator']['value']} ({row['country']['value']}, {row['date']})",
                  url, txt, published=str(row["date"]), value=float(row["value"]))


def wiki_search(query: str, ev: Evidence, n: int = 1) -> list[dict]:
    data = _get(WIKI_API, {"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": n})
    out = []
    for hit in data.get("query", {}).get("search", [])[:n]:
        title = hit["title"]
        page = _get(WIKI_API, {"action": "query", "prop": "extracts", "explaintext": 1, "exchars": 2500,
                               "titles": title, "format": "json", "redirects": 1})
        text = next(iter(page.get("query", {}).get("pages", {}).values()), {}).get("extract", "")
        if text:
            out.append(ev.add("Wikipedia", f"Wikipedia: {title}",
                              "https://en.wikipedia.org/wiki/" + title.replace(" ", "_"), text))
    return out


def web_search(query: str, ev: Evidence, n: int = 3) -> list[dict]:
    key = ai._setting("TAVILY_API_KEY")
    if not key:
        return []
    r = requests.post(TAVILY_API, json={"api_key": key, "query": query, "max_results": n, "search_depth": "basic"},
                      headers={**UA, "Authorization": f"Bearer {key}"}, timeout=20)
    r.raise_for_status()
    out = []
    for h in r.json().get("results", [])[:n]:
        text = re.sub(r"\s+", " ", html.unescape(h.get("content", "")))
        if text:
            out.append(ev.add("Web", h.get("title", "Web result"), h.get("url", ""), text[:2500]))
    return out


def search(query: str, ev: Evidence, log: list) -> list[dict]:
    """Web search if a key is set, otherwise Wikipedia."""
    try:
        hits = web_search(query, ev)
        if hits:
            log.append(f"Web search '{query}': {len(hits)} results")
            return hits
    except Exception as e:
        log.append("Web search unavailable; using Wikipedia")
    try:
        hits = wiki_search(query, ev)
        log.append(f"Wikipedia '{query}': {len(hits)} pages")
        return hits
    except Exception as e:
        log.append(f"Wikipedia was busy; skipped '{query}'")
        return []


# --------------------------------------------------------------------------- quote check
_NUM = re.compile(r"(\d[\d,]*\.?\d*)\s*(trillion|billion|million|crore|lakh|thousand|bn|mn|m|k)?", re.I)
_SCALE = {"trillion": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "crore": 1e7,
          "lakh": 1e5, "thousand": 1e3, "k": 1e3, None: 1}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def verify_quote(value: float, quote: str, evidence: dict) -> bool:
    """True if the quote is in the evidence text and contains a number equal to value."""
    if not quote or not evidence or _norm(quote) not in _norm(evidence["text"]):
        return False
    for m in _NUM.finditer(quote):
        try:
            n = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        unit = (m.group(2) or "").lower() or None
        for cand in {n * _SCALE.get(unit, 1), n}:
            if cand and abs(cand - value) / max(abs(value), 1e-9) < 0.01:
                return True
    return False


# --------------------------------------------------------------------------- the agent
def research_market(service: str, geography: str, customers: str = "", base_year: int = 2025,
                    progress=None) -> dict:
    """Run the research. Returns {"pack", "log", "evidence", "provider"}. Never raises."""
    log: list[str] = []
    ev = Evidence()

    def step(msg):
        log.append(msg)
        if progress:
            progress(msg)

    # 1. plan
    step(f"Planning how to size '{service}' in {geography}...")
    plan_prompt = (
        f"Plan a bottom-up annual TAM for '{service}' in '{geography}'" + (f" for customers: {customers}" if customers else "") +
        f", base year {base_year}. TAM = sum over segments of (buyers x share that buys in a year x units per purchasing buyer per year) "
        "x price per unit.\n"
        f"Allowed World Bank indicators for counting buyers: {json.dumps(WB_INDICATORS)}\n"
        "RULES: (1) World Bank population indicators count PEOPLE. share_of_indicator is the share of those PEOPLE who are in this "
        "segment (e.g. rural share of the population), never a household conversion: the app converts people to households itself "
        "using people_per_household. "
        "(2) buy_share is the share of those buyers who buy in a typical year: small for durable goods (cars about 0.01 to 0.05), "
        "large for everyday goods. Never 0. "
        "(3) units_per_buyer is how many units each PURCHASING buyer buys per year: at least 1 for durable goods "
        "(a car buyer buys 1 car), more for everyday goods (packs of biscuits: 20 to 100). Never 0. "
        "(4) Prices are in USD and greater than 0. "
        "(5) Segments must not overlap (e.g. urban vs rural, not urban vs all adults).\n"
        "Reply as JSON: {\"service_definition\": one precise sentence, \"unit_name\": the unit bought, plural (e.g. 'cars', 'packs', 'subscriptions'), "
        "\"buyer_name\": who buys (e.g. 'people', 'households', 'firms'), "
        "\"people_per_household\": average people per household in this country (e.g. 4.4 for India, 2.4 for the UK), "
        "\"segments\": [1 to 3 items: {\"id\": short slug, \"name\": segment name, "
        "\"count\": {\"type\": \"worldbank\", \"indicator\": one allowed code, \"share_of_indicator\": decimal share of that indicator that "
        "becomes this segment's buyers} OR {\"type\": \"search\", \"query\": a web search query that would find the number of buyers}. "
        "Prefer a World Bank indicator times a share whenever one fits, because it is official and dated, "
        "\"buy_share\": [low, base, high] decimals above 0, \"units_per_buyer\": [low, base, high] numbers above 0}], "
        "\"price_query\": a web search query to find the typical price per unit in this country, "
        "\"volume_query\": a web search query to find how many units are sold per year in this country (e.g. 'passenger car sales India 2025'), "
        "\"price_guess_usd\": [low, base, high] price per unit in USD, "
        "\"context_queries\": [1 or 2 queries for market reports or sales statistics]}. "
        "Do not state any market size."
    )
    try:
        text, provider = ai.complete([{"role": "system", "content": ai.GUARDRAILS}, {"role": "user", "content": plan_prompt}],
                                     json_mode=True, max_tokens=1100)
        plan = ai._json(text)
        step(f"Plan ready: {len(plan.get('segments', []))} customer group(s), sized in {plan.get('unit_name')}")
    except Exception as e:
        step("The research agent is unavailable right now. Please try again in a minute.")
        return {"pack": None, "log": log, "evidence": ev.items, "provider": "none"}

    # 2. gather
    country = None
    try:
        country = wb_country(geography)
        step(f"Country: {country['name'] if country else 'not found in World Bank data'}")
    except Exception as e:
        step("World Bank did not respond for the country list")
    seg_counts = {}
    for seg in plan.get("segments", [])[:3]:
        c = seg.get("count", {})
        sid = re.sub(r"[^a-z0-9_]", "", str(seg.get("id", "seg")).lower())[:12] or f"s{len(seg_counts)}"
        seg["id"] = sid
        if c.get("type") == "worldbank" and c.get("indicator") in WB_INDICATORS and country:
            try:
                e = wb_indicator(country, c["indicator"], ev)
                if e:
                    share = min(max(float(c.get("share_of_indicator", 1) or 1), 0.0), 1.0)
                    pph = _households_divisor(plan, c["indicator"])
                    seg_counts[sid] = {"value": e["value"] * share / pph, "evidence": e, "share": share, "pph": pph}
                    step(f"Counted '{seg.get('name')}': {e['title']} = {e['value']:,.0f}" + (f" × {share:.0%}" if share != 1 else "")
                         + (f" ÷ {pph:g} people per household" if pph != 1 else ""))
                    continue
            except Exception as ex:
                step(f"World Bank did not respond for {WB_INDICATORS.get(c.get('indicator'), 'this figure').lower()}")
            if c.get("indicator", "").startswith(("SP.POP", "SP.URB", "SL.TLF")):
                try:
                    e = population_fallback(country, ev)
                    if e:
                        share = min(max(float(c.get("share_of_indicator", 1) or 1), 0.0), 1.0)
                        pph = _households_divisor(plan, "SP.POP.TOTL")
                        seg_counts[sid] = {"value": e["value"] * share / pph, "evidence": e, "share": share, "proxy": True, "pph": pph}
                        step(f"Used total population from REST Countries instead: {e['value']:,.0f}" +
                             (f" × {share:.0%}" if share != 1 else ""))
                        continue
                except Exception as ex2:
                    step("Backup population source did not respond")
        q = c.get("query") or f"number of {seg.get('name')} in {geography}"
        seg["_hits"] = [h["id"] for h in search(q, ev, log)]
    ceiling = None
    if country:
        try:
            ceiling = wb_indicator(country, "NE.CON.PRVT.CD", ev)
            if ceiling:
                step(f"Sense check: total household spending in {country['name']} = ${ceiling['value'] / 1e9:,.0f}B (World Bank)")
        except Exception:
            step("World Bank did not respond for total household spending (sense check skipped)")
    price_hits = [h["id"] for h in search(plan.get("price_query") or f"{service} price {geography}", ev, log)]
    search(plan.get("volume_query") or f"{service} sales {geography}", ev, log)
    for q in (plan.get("context_queries") or [])[:2]:
        search(q, ev, log)
    step(f"Collected {len(ev.items)} pieces of evidence")

    # 3. extract numbers that need text sources, with exact quotes
    needs = [{"key": f"count.{s['id']}", "what": f"number of {s.get('name')} ({plan.get('buyer_name', 'buyers')}) in {geography}"}
             for s in plan.get("segments", [])[:3] if s["id"] not in seg_counts]
    needs.append({"key": "price", "what": f"typical price per {plan.get('unit_name', 'unit')} of {service} in {geography}, in USD"})
    needs.append({"key": "annual_units", "what": f"number of {plan.get('unit_name', 'units')} of {service} sold or bought per year in {geography}"})
    texts = [{"id": e["id"], "title": e["title"], "text": e["text"][:1500]} for e in ev.items
             if e["kind"] not in ("World Bank", "REST Countries")][:7]
    found = {}
    if texts:
        ext_prompt = (
            "From the EVIDENCE only, extract each NEEDED number. For each, copy the exact sentence fragment (max 30 words) that "
            "contains the number, character for character. If the evidence does not state it, use null. Never estimate.\n"
            f"NEEDED: {json.dumps(needs)}\nEVIDENCE: {json.dumps(texts)}\n"
            "Reply as JSON: {\"values\": {\"<key>\": {\"value\": number in the unit asked (convert million etc. to a plain number), "
            "\"currency\": currency code if money, \"evidence_id\": \"E#\", \"quote\": exact fragment} or null}}"
        )
        try:
            text, _ = ai.complete([{"role": "system", "content": ai.GUARDRAILS}, {"role": "user", "content": ext_prompt}],
                                  json_mode=True, max_tokens=900, temperature=0)
            found = (ai._json(text).get("values") or {})
        except Exception as e:
            step("Could not read numbers from the pages this time")
    verified = {}
    for k, v in found.items():
        if not isinstance(v, dict) or v.get("value") is None:
            continue
        e = ev.get(v.get("evidence_id"))
        try:
            val = float(v["value"])
        except (TypeError, ValueError):
            continue
        ok = verify_quote(val, v.get("quote", ""), e)
        cur_ok = k != "price" or str(v.get("currency", "USD")).upper() in ("USD", "US$", "$")
        if ok and cur_ok:
            verified[k] = {"value": val, "evidence": e, "quote": v["quote"]}
            step(f"Verified {k} = {val:,.4g} in {e['id']} ({e['title']})")
        else:
            why = "not in USD" if ok else "quote not found in the source text"
            step(f"Rejected AI value for {k} ({why}); it will be an assumption instead")

    # 4. build the pack
    pack = build_pack(service, geography, base_year, plan, seg_counts, verified, ev)
    try:
        calibrate(pack, plan, verified, service, geography, step)
    except Exception as ex:
        step(f"Calibration skipped ({type(ex).__name__})")
    if ceiling:
        pack["spend_ceiling"] = {"value": ceiling["value"], "label": ceiling["title"], "url": ceiling["url"]}
    step("Done: the market is built and the TAM is calculated.")
    pack["research_log"] = log
    pack["research_evidence"] = [{"id": e["id"], "kind": e["kind"], "title": e["title"], "url": e["url"],
                                  "excerpt": e["text"][:300]} for e in ev.items]
    return {"pack": pack, "log": log, "evidence": ev.items, "provider": provider}


def _implied_units(pack: dict) -> float:
    tot = 0.0
    for sg in pack["segments"]:
        c, n, u = sg["count"]["value"], sg["need_share"]["value"], sg["fte_per_firm"]["value"]
        if None not in (c, n, u):
            tot += c * n * u
    return tot


def _scale_shares(pack: dict, f: float, note: str, kind: str, src: str | None):
    for sg in pack["segments"]:
        ns, units = sg["need_share"], sg["fte_per_firm"]
        if ns["value"] is None:
            continue
        new = ns["value"] * f
        if new > 1:  # share cannot pass 100%: move the rest into units per buyer
            if units["value"] is not None:
                units["value"] *= new
                units["low"], units["high"] = units["value"] * 0.7, units["value"] * 1.3
            new = 1.0
        ns.update(value=new, low=max(new * 0.6, 1e-6), high=min(new * 1.4, 1.0), type=kind, source_id=src,
                  note=note)


def calibrate(pack: dict, plan: dict, verified: dict, service: str, geography: str, step) -> None:
    """Make yearly purchases match real sales: a sourced figure if found, else an AI benchmark (labelled)."""
    unit = pack.get("unit_name", "units")
    if any(sg["count"]["value"] is None for sg in pack["segments"]):
        step("Calibration skipped: a customer count is missing, so total purchases can't be compared yet")
        return
    implied = _implied_units(pack)
    if implied <= 0:
        return
    if "annual_units" in verified:
        v = verified["annual_units"]
        target = v["value"]
        src = None
        for s_ in pack["sources"]:
            if s_["url"] == v["evidence"]["url"]:
                src = s_["id"]
                s_["fact"] = v["quote"]
        if src is None:
            src = f"R{len(pack['sources']) + 1}"
            pack["sources"].append({"id": src, "title": v["evidence"]["title"], "publisher": v["evidence"]["kind"],
                                    "url": v["evidence"]["url"], "published": "n/a", "accessed": v["evidence"]["accessed"],
                                    "fact": v["quote"]})
        f = target / implied
        _scale_shares(pack, f, f"Calibrated so yearly purchases match {target:,.0f} {unit} a year (source {src}).", "derived", src)
        step(f"Calibrated to a sourced figure: {target:,.0f} {unit} a year (the first guess implied {implied:,.0f})")
        return
    price = pack["shared"]["unit_price"]
    ask = (f"How many {unit} of '{service}' are bought per year in {geography}, and what is the typical price per unit in USD? "
           "Use your general knowledge of industry sales statistics (for example national sales of the latest full year). "
           "Give your single best estimate even if unsure. "
           "Reply only as JSON: {\"units_per_year\": number, \"price_usd\": number, \"basis\": one short sentence naming the kind of statistic}.")
    sysmsg = ("You are a market research analyst. Give realistic numeric estimates from general knowledge. "
              "Do not include URLs. Answer only with the JSON asked for.")
    d = {}
    for jm in (True, False):
        try:
            text, _ = ai.complete([{"role": "system", "content": sysmsg}, {"role": "user", "content": ask}],
                                  json_mode=jm, max_tokens=600, temperature=0)
            d = ai._json(text)
            if d.get("units_per_year"):
                break
        except Exception:
            continue

    def num(x):
        try:
            return float(str(x).replace(",", "").split()[0])
        except Exception:
            return 0.0
    target, p_est = num(d.get("units_per_year")), num(d.get("price_usd"))
    basis = _URL_RE.sub("", str(d.get("basis", "")))[:160]
    if target <= 0:
        step(f"Sense check on yearly volume not available this time; the model implies {implied:,.0f} {unit} a year. Check it.")
    elif 0.67 <= target / implied <= 1.5:
        step(f"Sense check passed: the model implies {implied:,.0f} {unit} a year, close to an AI benchmark of {target:,.0f}")
    else:
        _scale_shares(pack, target / implied,
                      f"Calibrated to an AI benchmark, not a source: about {target:,.0f} {unit} bought a year. {basis} Check it.",
                      "assumption", None)
        step(f"Calibrated to an AI benchmark of about {target:,.0f} {unit} a year (the first guess implied {implied:,.0f}); labelled as an assumption")
    if price["type"] != "sourced" and p_est > 0 and price["value"] and not (0.67 <= p_est / price["value"] <= 1.5):
        price.update(value=p_est, low=p_est * 0.7, high=p_est * 1.3, type="assumption",
                     note=f"AI benchmark, not from a source: about ${p_est:,.0f}. Check it.")
        step(f"Adjusted the price to an AI benchmark of about ${p_est:,.0f}; labelled as an assumption")


_URL_RE = re.compile(r"https?://\S+")


def _households_divisor(plan: dict, indicator: str) -> float:
    """People per household when buyers are households and the count is a people indicator; else 1."""
    if "household" not in str(plan.get("buyer_name", "")).lower() or not indicator.startswith(("SP.POP", "SP.URB")):
        return 1.0
    try:
        return min(max(float(plan.get("people_per_household") or 4), 1.5), 8.0)
    except (TypeError, ValueError):
        return 4.0


def _rng(x, default):
    """[low, base, high] from the AI, with zeros and negatives repaired (a zero would wipe out the TAM)."""
    try:
        vals = [float(a) for a in (x if isinstance(x, (list, tuple)) else [x])]
        pos = sorted(v for v in vals if v > 0)
        if not pos:
            return default
        if len(pos) == 1:
            return pos[0] * 0.5, pos[0], pos[0] * 1.5
        lo, hi = pos[0], pos[-1]
        mid = pos[len(pos) // 2] if len(pos) == 3 else (lo + hi) / 2
        return lo, mid, hi
    except Exception:
        return default


def build_pack(service, geography, base_year, plan, seg_counts, verified, ev) -> dict:
    used: dict[str, dict] = {}

    def src(e):
        sid = f"R{len(used) + 1}" if e["id"] not in used else used[e["id"]]["id"]
        used.setdefault(e["id"], {"id": sid, "title": e["title"], "publisher": e["kind"], "url": e["url"],
                                  "published": e["published"] or "n/a", "accessed": e["accessed"],
                                  "fact": e["text"][:160] if e["kind"] in ("World Bank", "REST Countries") else ""})
        return used[e["id"]]["id"]

    unit = plan.get("unit_name") or "unit"
    unit_one = unit[:-1] if unit.endswith("s") and len(unit) > 3 else unit
    buyer = plan.get("buyer_name") or "buyers"
    segments = []
    for s in plan.get("segments", [])[:3]:
        sid = s["id"]
        if sid in seg_counts:
            c = seg_counts[sid]
            count = {"label": f"{s.get('name')}: number of {buyer}", "value": c["value"], "low": c["value"], "high": c["value"],
                     "unit": buyer, "type": "proxy" if c.get("proxy") else ("sourced" if c["share"] == 1 and c.get("pph", 1) == 1 else "derived"),
                     "source_id": src(c["evidence"]),
                     "note": f"{c['evidence']['title']}" + (f" × {c['share']:.0%} (AI-chosen share: check it)" if c["share"] != 1 else "")
                     + (f" ÷ {c['pph']:g} people per household" if c.get("pph", 1) != 1 else "")
                     + (" Total population used because the World Bank was unreachable." if c.get("proxy") else "")}
        elif f"count.{sid}" in verified:
            v = verified[f"count.{sid}"]
            sid_src = src(v["evidence"])
            used[v["evidence"]["id"]]["fact"] = v["quote"]
            count = {"label": f"{s.get('name')}: number of {buyer}", "value": v["value"], "low": v["value"] * 0.9,
                     "high": v["value"] * 1.1, "unit": buyer, "type": "sourced", "source_id": sid_src,
                     "note": f"Found by live research, quote verified: “{v['quote']}”"}
        else:
            count = {"label": f"{s.get('name')}: number of {buyer}", "value": None, "low": None, "high": None, "unit": buyer,
                     "type": "missing", "source_id": None, "note": "Missing: live research found no verifiable count. Add one."}
        b_lo, b_v, b_hi = _rng(s.get("buy_share"), (0.02, 0.1, 0.3))
        u_lo, u_v, u_hi = _rng(s.get("units_per_buyer"), (1, 1, 2))
        segments.append({
            "id": sid, "name": str(s.get("name", sid))[:60], "count": count,
            "need_share": {"label": "Share that buys", "value": min(b_v, 1), "low": min(b_lo, 1), "high": min(b_hi, 1),
                           "unit": "share", "type": "assumption", "source_id": None, "note": "AI estimate: check it."},
            "fte_per_firm": {"label": f"{unit} per buyer per year", "value": u_v, "low": u_lo, "high": u_hi,
                             "unit": unit, "type": "assumption", "source_id": None, "note": "AI estimate: check it."}})
    p_lo, p_v, p_hi = _rng(plan.get("price_guess_usd"), (None, None, None))
    if "price" in verified:
        v = verified["price"]
        sid_src = src(v["evidence"])
        used[v["evidence"]["id"]]["fact"] = v["quote"]
        price = {"label": f"Price per {unit_one} (USD)", "value": v["value"], "low": min(p_lo or v["value"], v["value"]), "high": max(p_hi or v["value"], v["value"]),
                 "unit": "USD", "type": "sourced", "source_id": sid_src, "note": f"Found by live research: “{v['quote']}”"}
    elif p_v:
        price = {"label": f"Price per {unit_one} (USD)", "value": p_v, "low": p_lo, "high": p_hi, "unit": "USD",
                 "type": "assumption", "source_id": None, "note": "AI estimate: no verifiable price found. Check it."}
    else:
        price = {"label": f"Price per {unit_one} (USD)", "value": None, "low": None, "high": None, "unit": "USD",
                 "type": "missing", "source_id": None, "note": "Missing: enter a typical price per unit."}
    # context sources (Wikipedia/web pages read but not used for a number) are listed too
    for e in ev.items:
        if e["id"] not in used and e["kind"] not in ("World Bank", "REST Countries"):
            src(e)
    slug = re.sub(r"[^a-z0-9]+", "-", f"{service}-{geography}".lower()).strip("-")[:40]
    pack = {
        "id": f"research-{slug}", "service": service.strip().capitalize(), "service_definition": plan.get("service_definition", ""),
        "geography": geography.strip().title(), "currency": "USD", "base_year": base_year, "units": "USD per year",
        "unit_name": unit, "buyer_name": buyer,
        "method_text": f"TAM = {buyer} x share that buys x {unit} per buyer per year x price per {unit}",
        "pack_status": "Researched live",
        "shared": {"unit_price": price},
        "segments": segments,
        "topdown": {},  # no labour-pool cross-check for researched markets
        "sam_som": {"serviceable_share": {"label": "SAM: share you can serve today", "value": 0.5, "low": 0.3, "high": 0.7,
                                          "unit": "share", "type": "assumption", "source_id": None, "note": "Assumption."},
                    "obtainable_share": {"label": "SOM: share winnable in 3 years", "value": 0.05, "low": 0.02, "high": 0.1,
                                         "unit": "share", "type": "assumption", "source_id": None, "note": "Assumption."}},
        "known_issues": ["Built by live AI research: shares and units per buyer are AI estimates, labelled as assumptions.",
                         "Numbers marked sourced were checked: the quoted sentence and number were found in the retrieved page."],
        "sources": list(used.values()),
    }
    for s in pack["sources"]:
        if not s["fact"]:
            s["fact"] = "Background reading (not used for a number)"
    return pack
