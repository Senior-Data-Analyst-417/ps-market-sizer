"""AI layer must work with no key and never put numbers or URLs into a drafted pack."""
import json

from tam import ai, engine
from tam.packs import catalogue, load_all, validate

PACKS = load_all()


def test_offline_parser_picks_geography_and_segments(monkeypatch):
    for k in ("GITHUB_TOKEN", "GROQ_API_KEY", "GEMINI_API_KEY", "CUSTOM_AI_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NO_SIGNUP_AI", "off")
    r = ai.parse_question("TAM for financial modelling for UK hedge funds in 2025", catalogue(PACKS))
    assert r["pack_id"] == "fin-modelling-uk" and r["provider"] == "Offline rules"
    r = ai.parse_question("valuation outsourcing for US private equity", catalogue(PACKS))
    assert r["segments"] == ["Private equity fund advisers"]


def test_offline_draft_is_valid_and_has_no_counts(monkeypatch):
    for k in ("GITHUB_TOKEN", "GROQ_API_KEY", "GEMINI_API_KEY", "CUSTOM_AI_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NO_SIGNUP_AI", "off")
    p, prov = ai.draft_pack("Outsourced payroll", "Germany")
    assert not validate(p)
    assert all(s["count"]["value"] is None for s in p["segments"])
    assert "http" not in json.dumps(p)
    assert engine.run(p)["bottom_up"]["tam"] == 0


def test_offline_explain_and_challenge_mention_real_numbers():
    usa = PACKS["fin-modelling-usa"]
    r = engine.run(usa)
    text = ai.explain_offline(usa, r, engine.monte_carlo(usa))
    assert ai.fmt_money(r["bottom_up"]["tam"]) in text
    ch = ai.challenge_offline(usa, r, engine.flags(usa), engine.tornado(usa))
    assert "Biggest lever" in ch


def test_research_quote_check_accepts_real_and_rejects_invented():
    from tam.research import verify_quote
    ev = {"text": "A standard packet sells for about 0.12 USD per pack. India has about 300 million households."}
    assert verify_quote(0.12, "sells for about 0.12 USD per pack", ev)
    assert verify_quote(300e6, "India has about 300 million households", ev)
    assert not verify_quote(900e6, "India has about 900 million rural people", ev)   # not in the text
    assert not verify_quote(500e6, "India has about 300 million households", ev)     # number does not match
