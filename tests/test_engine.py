"""Checks the engine against hand calculations. Run:  python -m pytest -q"""
import math

from tam import engine
from tam.packs import load_all

PACKS = load_all()
USA = PACKS["fin-modelling-usa"]


def test_all_packs_validate():
    assert set(PACKS) == {"fin-modelling-usa", "fin-modelling-uk", "fin-modelling-india", "fin-modelling-ksa"}


def test_usa_base_matches_hand_calculation():
    price = 102740 * 0.35  # 35,959
    hand = (2047 * 0.70 * 2.0 + 503 * 0.60 * 1.5 + 1875 * 0.40 * 1.0
            + 12391 * 0.15 * 0.3 + 3184 * 0.40 * 1.0 + 21041 * 0.30 * 0.5) * price
    r = engine.run(USA)
    assert math.isclose(r["bottom_up"]["tam"], hand, rel_tol=1e-12)
    assert math.isclose(r["bottom_up"]["price_per_fte"], 35959.0)


def test_usa_top_down_matches_hand_calculation():
    hand = 377200 * 0.47 * 0.05 * 102740 * 0.35
    assert math.isclose(engine.run(USA)["top_down"]["tam"], hand, rel_tol=1e-12)


def test_scenarios_are_ordered():
    s = engine.scenarios(USA)
    assert s["low"] < s["base"] < s["high"]


def test_override_changes_result_and_type():
    base = engine.run(USA)["bottom_up"]["tam"]
    o = {"shared.offshore_price_ratio": 0.5}
    new = engine.run(USA, o)["bottom_up"]["tam"]
    assert math.isclose(new / base, 0.5 / 0.35)
    assert engine.effective_type(USA, "shared.offshore_price_ratio", o) == "override"


def test_tornado_sorted_and_swing_positive():
    t = engine.tornado(USA)
    assert t and all(t[i]["swing"] >= t[i + 1]["swing"] for i in range(len(t) - 1))
    assert t[0]["tam_high"] > t[0]["tam_low"]


def test_missing_segment_is_flagged_not_crashing():
    uk = PACKS["fin-modelling-uk"]
    r = engine.run(uk)
    assert "Investment banks & advisory boutiques" in r["bottom_up"]["missing_segments"]
    assert r["top_down"]["available"] is False
    assert any(f["level"] == "missing" for f in engine.flags(uk))


def test_filling_missing_value_adds_segment():
    uk = PACKS["fin-modelling-uk"]
    before = engine.run(uk)["bottom_up"]["tam"]
    after = engine.run(uk, {"seg.bank.count": 100})["bottom_up"]["tam"]
    assert math.isclose(after - before, 100 * 0.40 * 1.0 * 102740 * 0.35)


def test_sam_som():
    r = engine.run(USA)
    ss = r["sam_som"]
    assert math.isclose(ss["sam"], r["bottom_up"]["tam"] * 0.60)
    assert math.isclose(ss["som"], ss["sam"] * 0.05)


def test_monte_carlo_is_reproducible_and_ordered():
    a, b = engine.monte_carlo(USA), engine.monte_carlo(USA)
    assert a["p10"] == b["p10"] and a["p90"] == b["p90"]
    assert a["p10"] < a["p50"] < a["p90"]
