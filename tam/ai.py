"""AI layer: reads questions, explains, challenges and drafts. It never does the maths.

Provider chain (first one with a key wins, the next is tried if a call fails):
    1. GitHub Models  - free with a GitHub account (token with models:read)
    2. Groq           - free tier, no card
    3. Google Gemini  - free tier
    4. Offline rules  - always works, no key, so the demo never breaks

All providers speak the OpenAI chat format, so one client handles all of them.
Keys come from Streamlit secrets or environment variables, never from the code.
"""
from __future__ import annotations

import json
import os
import re
import time

PROVIDERS = [
    # name, key setting, base url, default model, model setting
    # Optional first choice: any OpenAI-compatible endpoint, e.g. your company's Azure OpenAI
    # (base url like https://<resource>.openai.azure.com/openai/v1/). Set CUSTOM_AI_BASE_URL too.
    ("Company AI endpoint", "CUSTOM_AI_KEY", None, "gpt-4.1-mini", "CUSTOM_AI_MODEL"),
    ("GitHub Models", "GITHUB_TOKEN", "https://models.github.ai/inference", "openai/gpt-4.1-mini", "GITHUB_MODEL"),
    ("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile", "GROQ_MODEL"),
    ("Google Gemini", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-flash-latest", "GEMINI_MODEL"),
]

GUARDRAILS = (
    "You are the PS Market Analyst inside Preferred Square's market sizing tool. "
    "Rules: (1) Never calculate or state a TAM figure that is not in the MODEL CONTEXT; the Python engine does all arithmetic. "
    "(2) Never invent sources, URLs, statistics or dates. Only cite source IDs from the context (e.g. [S2]). "
    "If data is missing, say it is missing and suggest the kind of public source to check (regulator, statistics office) without a URL. "
    "(3) Label every number you mention as sourced, derived, proxy, assumption or user override, as the context does. "
    "(4) Be brief and plain: short sentences, no jargon, bullet points when listing."
)

_URL = re.compile(r"https?://\S+")


class AIUnavailable(Exception):
    pass


# --------------------------------------------------------------------------- plumbing
def _setting(name: str) -> str | None:
    try:
        import streamlit as st
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.environ.get(name)


def configured() -> list[tuple[str, str, str, str]]:
    """Providers that have a key: (name, key, base_url, model)."""
    out = []
    for name, key_name, url, default_model, model_name in PROVIDERS:
        key = _setting(key_name)
        url = url or _setting("CUSTOM_AI_BASE_URL")
        if key and url:
            out.append((name, key, url, _setting(model_name) or default_model))
    return out


def status() -> dict:
    c = configured()
    return {"online": bool(c), "provider": c[0][0] if c else "Offline rules",
            "model": c[0][3] if c else "built-in", "chain": [x[0] for x in c] + ["Offline rules"]}


def complete(messages: list[dict], json_mode: bool = False, max_tokens: int = 800,
             temperature: float = 0.2) -> tuple[str, str]:
    """Return (text, provider_label). Raises AIUnavailable when every provider fails."""
    errors = []
    for name, key, url, model in configured():
        try:
            from openai import OpenAI
            client = OpenAI(base_url=url, api_key=key, timeout=30, max_retries=1)
            kw = dict(model=model, messages=messages, max_tokens=max_tokens, temperature=temperature)
            if json_mode:
                kw["response_format"] = {"type": "json_object"}
            t0 = time.time()
            r = client.chat.completions.create(**kw)
            text = r.choices[0].message.content or ""
            return text, f"{name} · {model} · {time.time() - t0:.1f}s"
        except Exception as e:  # try next provider
            errors.append(f"{name}: {type(e).__name__}")
    raise AIUnavailable("; ".join(errors) or "no AI key configured")


def _json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(json)?|```$", "", text, flags=re.M).strip()
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


def model_context(pack: dict, result: dict, flags: list[dict], mc: dict | None = None,
                  overrides: dict | None = None) -> str:
    """Compact JSON the AI sees: inputs with evidence type, results, sources, flags."""
    from .engine import effective_type, flatten_inputs, label_for
    inputs = []
    for path, d in flatten_inputs(pack).items():
        inputs.append({"path": path, "label": label_for(pack, path), "value": result["values"].get(path),
                       "unit": d.get("unit"), "type": effective_type(pack, path, overrides),
                       "source": d.get("source_id"), "note": d.get("note")})
    bu = result["bottom_up"]
    ctx = {
        "market": {k: pack[k] for k in ("service", "service_definition", "geography", "currency", "base_year", "units")},
        "formula": "TAM = sum(firms x need_share x FTE_per_firm) x (onshore_wage x offshore_price_ratio)",
        "results": {
            "tam_bottom_up": round(bu["tam"]),
            "by_segment": {r.name: round(r.tam) for r in bu["segments"]},
            "tam_top_down": round(result["top_down"]["tam"]) if result["top_down"]["available"] else "not available",
            "method_gap_pct": None if result["method_gap"] is None else round(result["method_gap"] * 100, 1),
            "sam": round(result["sam_som"]["sam"]), "som": round(result["sam_som"]["som"]),
            "range_p10_p90": None if not mc else [round(mc["p10"]), round(mc["p90"])],
        },
        "inputs": inputs,
        "sources": [{k: s.get(k) for k in ("id", "title", "publisher", "published", "fact")} for s in pack["sources"]],
        "flags": [f["text"] for f in flags],
    }
    return json.dumps(ctx, ensure_ascii=False)


# --------------------------------------------------------------------------- 1. read the question
GEO_WORDS = {
    "United States": ["united states", "usa", "u.s.", " us ", "america", "american", "new york"],
    "United Kingdom": ["united kingdom", " uk", "u.k.", "britain", "british", "england", "london"],
    "India": ["india", "indian", "mumbai", "bengaluru", "delhi"],
    "Saudi Arabia": ["saudi", "ksa", "riyadh", "jeddah", "gcc"],
}
SEG_WORDS = {  # words in the question -> segment ids in the packs
    ("pe", "alt"): ["private equity", " pe ", "buyout", "lbo"],
    ("re", "alt"): ["real estate", "property", "reit", "developer"],
    ("hf", "alt"): ["hedge"],
    ("ria", "im", "pms"): ["asset manager", "investment adviser", "investment advisor", " ria", "wealth", "portfolio manag"],
    ("bd", "bank"): ["investment bank", "broker", "advisory boutique", "m&a"],
    ("corp",): ["corporate", "companies", "enterprise", "fp&a"],
    ("aif",): ["aif", "alternative investment"],
    ("cmi",): ["capital market institution", " cmi"],
}


def parse_question_offline(q: str, catalogue: list[dict]) -> dict:
    text = f" {q.lower()} "
    geo = next((g for g, words in GEO_WORDS.items() if any(w in text for w in words)), None)
    pack = next((c for c in catalogue if c["geography"] == geo), None) or catalogue[0]
    segs = []
    for ids, words in SEG_WORDS.items():
        if any(w in text for w in words):
            segs += [name for sid, name in zip(pack["segment_ids"], pack["segments"]) if sid in ids]
    yr = re.search(r"\b(20[1-3]\d)\b", q)
    is_service = any(w in text for w in ("model", "valuation", "financial", "analyst", "research", "fp&a"))
    return {"pack_id": pack["id"], "geography": pack["geography"], "segments": sorted(set(segs)) or pack["segments"],
            "base_year": int(yr.group(1)) if yr else pack["base_year"],
            "service_match": is_service,
            "reasoning": "Keyword match (offline mode)." + ("" if geo else " No geography found, defaulted to the first pack.")
                         + ("" if is_service else " The question may not be about financial modelling; draft a new market pack for it."),
            "provider": "Offline rules"}


def parse_question(q: str, catalogue: list[dict]) -> dict:
    prompt = (
        "Map the user's market-sizing question onto one of the available market packs.\n"
        f"AVAILABLE PACKS: {json.dumps(catalogue)}\n"
        f"QUESTION: {q}\n"
        "Reply as JSON: {\"pack_id\": str, \"segments\": [segment names copied exactly from that pack that the question targets; "
        "all segments if none is named], \"base_year\": int, \"service_match\": bool (false if the question is about a different service "
        "than the pack offers), \"reasoning\": one or two plain sentences, \"suggested_definition\": one sentence defining the service precisely}"
    )
    try:
        text, prov = complete([{"role": "system", "content": GUARDRAILS}, {"role": "user", "content": prompt}], json_mode=True)
        d = _json(text)
        ids = {c["id"]: c for c in catalogue}
        if d.get("pack_id") not in ids:
            raise ValueError("unknown pack")
        valid = set(ids[d["pack_id"]]["segments"])
        d["segments"] = [s for s in d.get("segments", []) if s in valid] or ids[d["pack_id"]]["segments"]
        d["geography"] = ids[d["pack_id"]]["geography"]
        d["provider"] = prov
        return d
    except Exception as e:
        out = parse_question_offline(q, catalogue)
        out["reasoning"] += f" (AI unavailable: {str(e)[:80]})"
        return out


# --------------------------------------------------------------------------- 2. explain
def explain(pack: dict, result: dict, flags: list[dict], mc: dict | None, overrides: dict | None) -> tuple[str, str]:
    ctx = model_context(pack, result, flags, mc, overrides)
    ask = ("Explain this TAM to a busy partner in under 180 words: what the formula is, which three inputs drive the "
           "number most, which inputs are sourced versus assumed, and what the top-down cross-check says. Cite source IDs.")
    try:
        return complete([{"role": "system", "content": GUARDRAILS},
                         {"role": "user", "content": f"MODEL CONTEXT: {ctx}\n\nTASK: {ask}"}])
    except AIUnavailable:
        return explain_offline(pack, result, mc), "Offline rules"


def explain_offline(pack: dict, result: dict, mc: dict | None) -> str:
    bu = result["bottom_up"]
    top = sorted(bu["segments"], key=lambda r: r.tam, reverse=True)[:3]
    cur = pack["currency"]
    lines = [f"**TAM {fmt_money(bu['tam'], cur)} per year** for {pack['service'].lower()} in {pack['geography']} ({pack['base_year']}).",
             f"It adds up, for each customer segment: firms × share with a need × analyst-equivalents (FTE) × price per FTE "
             f"({fmt_money(bu['price_per_fte'], cur)}).",
             "Biggest segments: " + ", ".join(f"{r.name} ({fmt_money(r.tam, cur)})" for r in top) + "."]
    if result["top_down"]["available"]:
        lines.append(f"The top-down check gives {fmt_money(result['top_down']['tam'], cur)} "
                     f"({result['method_gap']:+.0%} versus bottom-up).")
    if mc:
        lines.append(f"Realistic range (P10–P90): {fmt_money(mc['p10'], cur)} to {fmt_money(mc['p90'], cur)}.")
    lines.append("Firm counts are sourced; need shares, FTE per firm and the price ratio are assumptions you can change.")
    return "\n\n".join(lines)


# --------------------------------------------------------------------------- 3. challenge
def challenge(pack: dict, result: dict, flags: list[dict], torn: list[dict], mc: dict | None,
              overrides: dict | None) -> tuple[str, str]:
    ctx = model_context(pack, result, flags, mc, overrides)
    ask = ("Act as a sceptical investor reviewing this TAM. Give 5 numbered challenges, most important first. "
           "For each: the issue in one sentence, why it matters, and the specific check or source type that would resolve it. "
           "Focus on market definition (are all these firms really customers?), double counting, the largest assumptions, "
           f"stale or proxy data. The three largest swing inputs are: {[t['label'] for t in torn[:3]]}.")
    try:
        return complete([{"role": "system", "content": GUARDRAILS},
                         {"role": "user", "content": f"MODEL CONTEXT: {ctx}\n\nTASK: {ask}"}], max_tokens=900)
    except AIUnavailable:
        return challenge_offline(pack, result, flags, torn), "Offline rules"


def challenge_offline(pack: dict, result: dict, flags: list[dict], torn: list[dict]) -> str:
    out = []
    if torn:
        t = torn[0]
        out.append(f"**Biggest lever: {t['label']}.** Moving it from {t['low_value']:g} to {t['high_value']:g} swings the TAM "
                   f"from {fmt_money(t['tam_low'], pack['currency'])} to {fmt_money(t['tam_high'], pack['currency'])}. "
                   "Test it with 5–10 client conversations or PS pricing data before quoting the TAM.")
    big = max(result["bottom_up"]["segments"], key=lambda r: r.tam)
    out.append(f"**Is every firm in '{big.name}' really a customer?** It is the largest segment. Narrow it to the firms that "
               "match PS's value proposition (deal volume, team size, no in-house modelling team).")
    if any("overlap" in i.lower() for i in pack.get("known_issues", [])):
        out.append("**Double counting.** Some firms appear in more than one segment. Remove overlaps or apply an overlap discount.")
    miss = [f for f in flags if f["level"] in ("missing", "proxy", "stale")]
    if miss:
        out.append(f"**Data gaps ({len(miss)}).** {miss[0]['text']}")
    gap = result["method_gap"]
    if gap is not None:
        out.append(f"**Method check.** Top-down differs by {gap:+.0%}. " +
                   ("Close agreement, but both methods share the price assumption, so they are not fully independent."
                    if abs(gap) < 0.25 else "A large gap: one method's assumptions are likely off; reconcile before presenting."))
    return "\n\n".join(f"{i + 1}. {c}" for i, c in enumerate(out))


# --------------------------------------------------------------------------- 4. chat agent (with what-if actions)
def chat(history: list[dict], pack: dict, result: dict, flags: list[dict], mc: dict | None,
         overrides: dict | None, editable: dict[str, dict]) -> dict:
    """Return {"reply", "actions": [{"path","value"}], "provider"}.

    The agent may propose input changes (what-if). The app validates them and the
    engine recalculates; the agent never states the new TAM itself.
    """
    ctx = model_context(pack, result, flags, mc, overrides)
    paths = {p: {"label": d["label"], "unit": d.get("unit")} for p, d in editable.items()}
    sys = GUARDRAILS + (
        " You can change model inputs when the user asks a what-if question. Reply as JSON: "
        "{\"reply\": markdown answer, \"actions\": [{\"path\": one of EDITABLE paths, \"value\": number}]}. "
        "Shares are decimals (50% = 0.5). Use actions only when the user asks to change or test a value; otherwise []. "
        "When you change a value, do not state the new TAM: the app recalculates and shows it.")
    msgs = [{"role": "system", "content": sys},
            {"role": "system", "content": f"MODEL CONTEXT: {ctx}\nEDITABLE: {json.dumps(paths)}"}]
    msgs += history[-8:]
    try:
        text, prov = complete(msgs, json_mode=True, max_tokens=700)
        d = _json(text)
        acts = []
        for a in d.get("actions", []) or []:
            p, v = a.get("path"), a.get("value")
            if p in editable and isinstance(v, (int, float)):
                unit = editable[p].get("unit")
                if unit == "share" and not (0 <= v <= 1):
                    v = v / 100 if 1 < v <= 100 else None
                if v is not None and v >= 0:
                    acts.append({"path": p, "value": float(v)})
        return {"reply": str(d.get("reply", "")).strip(), "actions": acts, "provider": prov}
    except Exception as e:
        return {"reply": chat_offline(history[-1]["content"], pack, result, mc), "actions": [],
                "provider": f"Offline rules ({type(e).__name__})"}


def chat_offline(q: str, pack: dict, result: dict, mc: dict | None) -> str:
    ql = q.lower()
    if any(w in ql for w in ("source", "where", "data from")):
        return "Sources used:\n\n" + "\n".join(f"- [{s['id']}] {s['publisher']}: {s['fact']}" for s in pack["sources"])
    if any(w in ql for w in ("formula", "how", "calculat", "method")):
        return explain_offline(pack, result, mc)
    return ("The AI model is offline, so I can only answer from the model itself. Try: *'what are the sources'*, "
            "*'how is this calculated'*, or use the sliders in **Assumptions** to test a what-if.\n\n" + explain_offline(pack, result, mc))


# --------------------------------------------------------------------------- 5. draft a new market pack
def draft_pack(service: str, geography: str, base_year: int = 2025) -> tuple[dict, str]:
    """AI drafts the structure of a new pack: segments, where to look, starting assumptions.

    Every count stays MISSING until a person adds a sourced value: the AI is not allowed
    to supply market figures. Any URL in its text is removed.
    """
    from .packs import blank_pack, validate
    pack = blank_pack(service, geography, base_year)
    ask = (f"Design a bottom-up TAM structure for the service '{service}' in '{geography}', base year {base_year}. "
           "Reply as JSON: {\"service_definition\": one precise sentence, "
           "\"buyer_unit\": what one unit of purchase is (e.g. 'analyst FTE per year'), "
           "\"segments\": [3 to 6 items: {\"id\": short slug, \"name\": customer segment, "
           "\"where_to_count\": the public body or dataset that counts these firms (name only, NO URL, NO numbers), "
           "\"need_share\": decimal guess, \"need_low\": decimal, \"need_high\": decimal, "
           "\"units_per_firm\": number guess, \"units_low\": number, \"units_high\": number}], "
           "\"price_hint\": where to find the price per unit (no numbers)}. Do not provide any firm counts or market sizes.")
    try:
        text, prov = complete([{"role": "system", "content": GUARDRAILS}, {"role": "user", "content": ask}],
                              json_mode=True, max_tokens=1200)
        d = _json(text)
        pack["service_definition"] = _URL.sub("", str(d.get("service_definition", "")))
        for s in d.get("segments", [])[:6]:
            sid = re.sub(r"[^a-z0-9_]", "", str(s.get("id", "")).lower())[:12] or f"s{len(pack['segments'])}"
            nl, nv, nh = sorted([float(s.get("need_low", 0.1)), float(s.get("need_share", 0.3)), float(s.get("need_high", 0.5))])
            ul, uv, uh = sorted([float(s.get("units_low", 0.25)), float(s.get("units_per_firm", 0.5)), float(s.get("units_high", 1))])
            where = _URL.sub("", str(s.get("where_to_count", "")))
            pack["segments"].append({
                "id": sid, "name": str(s.get("name", sid))[:60],
                "count": {"label": f"Number of {s.get('name', 'firms')}", "value": None, "low": None, "high": None,
                          "unit": "firms", "type": "missing", "source_id": None,
                          "note": f"Missing. AI suggests checking: {where}. Verify and add the figure with its link and date."},
                "need_share": {"label": "Share with a need", "value": min(nv, 1), "low": min(nl, 1), "high": min(nh, 1),
                               "unit": "share", "type": "assumption", "source_id": None, "note": "AI-suggested assumption: review."},
                "fte_per_firm": {"label": d.get("buyer_unit", "Units per firm"), "value": uv, "low": ul, "high": uh,
                                 "unit": "FTE", "type": "assumption", "source_id": None, "note": "AI-suggested assumption: review."}})
        pack["known_issues"].append(f"Price hint from AI: {_URL.sub('', str(d.get('price_hint', '')))}")
        problems = validate(pack)
        if problems:
            raise ValueError("; ".join(problems))
        return pack, prov
    except Exception as e:
        pack["segments"] = [{
            "id": "seg1", "name": "Primary customer segment",
            "count": {"label": "Number of target firms", "value": None, "low": None, "high": None, "unit": "firms",
                      "type": "missing", "source_id": None, "note": "Missing: add a sourced count."},
            "need_share": {"label": "Share with a need", "value": 0.3, "low": 0.1, "high": 0.5, "unit": "share",
                           "type": "assumption", "source_id": None, "note": "Placeholder assumption."},
            "fte_per_firm": {"label": "Units per firm", "value": 0.5, "low": 0.25, "high": 1.0, "unit": "FTE",
                             "type": "assumption", "source_id": None, "note": "Placeholder assumption."}}]
        return pack, f"Offline template ({type(e).__name__})"


# --------------------------------------------------------------------------- helpers
def fmt_money(x: float | None, cur: str = "USD") -> str:
    if x is None:
        return "n/a"
    sym = {"USD": "$", "GBP": "£", "INR": "₹", "SAR": "SAR "}.get(cur, cur + " ")
    a = abs(x)
    if a >= 1e9:
        return f"{sym}{x / 1e9:,.2f}B"
    if a >= 1e8:
        return f"{sym}{x / 1e6:,.0f}M"
    if a >= 1e6:
        return f"{sym}{x / 1e6:,.1f}M"
    if a >= 1e3:
        return f"{sym}{x / 1e3:,.0f}K"
    return f"{sym}{x:,.0f}"
