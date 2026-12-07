"""Tests for the cost engine. Every expected figure is worked out by hand in the comments,
so each one can be re-done in a spreadsheet. No AI, no cost."""

import copy
import json

import pytest

import cost
import step4_score as step4

# Small, round rates so the arithmetic is easy to follow.
# One effort day costs 500 x (1 + 0.30) = 650.
RATES = {
    "years": 2,
    "day_rate": 500,
    "risk_buffer": 0.30,
    "discount_rate": 0.10,
    "licence_increase_per_year": 0.0,
    "setup_days": {"reuse": 2, "buy": 4, "build": 0},
    "integration_days_per_system": {"reuse": 1, "buy": 2, "build": 3},
    "admin_days_per_year": {"reuse": 1, "buy": 1, "build": 0},
    "exit_days": {"reuse": 1, "buy": 2, "build": 5},
    "build": {"maintenance_share": 0.20, "hosting_per_year": 1000},
    "price_range": {"list": [1.0, 1.0], "estimated": [0.8, 1.3], "given": [1.0, 1.0]},
}

MUST_HAVES = [{"id": "M1", "text": "store contracts"}]


def reqs(users=10, integrations=("Microsoft 365 sign-in",)):
    return {"need_summary": "contract tool", "must_haves": MUST_HAVES, "total_users": users,
            "constraints": {"integrations": list(integrations)}}


def market(label="list", per_user=10.0):
    return {"products": [{
        "name": "Acme", "price": {"text": "$10 per user per month", "label": label,
                                  "per_user_per_month_usd": per_user, "source_url": "https://acme.com"},
        "must_haves": [{"must_have_id": "M1", "status": "met", "verified": True, "reason": "r"}],
    }], "sources": []}


def reuse_file():
    return {"summary": {"reuse_option": "SharePoint"}, "assessments": [{
        "app_name": "SharePoint",
        "results": [{"must_have_id": "M1", "status": "met", "reason": "r", "basis": "app_list"}]}]}


def option(result, option_id):
    return next(o for o in result["options"] if o["id"] == option_id)


def test_effort_cost_adds_the_risk_buffer():
    assert cost.effort_cost(10, RATES) == pytest.approx(6500)      # 10 x 500 x 1.3


def test_buy_option_matches_hand_calculation():
    # Licence: 10 per user per month x 10 users x 12 = 1,200 a year.
    # Year 0: setup 4 days = 2,600; integration 2 days x 1 system = 1,300  -> 3,900
    # Year 1: licence 1,200 + admin 1 day 650                              -> 1,850
    # Year 2: licence 1,200 + admin 650 + exit 2 days 1,300                -> 3,150
    # Nominal: 3,900 + 1,850 + 3,150 = 8,900
    # Present value at 10%: 3,900 + 1,850 / 1.1 + 3,150 / 1.21 = 8,185.12
    buy = option(cost.cost_options(reqs(), None, market(), RATES, {}), "buy_1")
    assert buy["total_nominal"] == {"low": 8900, "high": 8900}
    assert buy["total_pv"]["low"] == pytest.approx(8185.12, abs=0.01)
    assert buy["by_category"]["licences"] == {"low": 2400, "high": 2400}
    assert buy["by_category"]["upfront"] == {"low": 2600, "high": 2600}
    assert buy["by_category"]["integration"] == {"low": 1300, "high": 1300}
    assert buy["by_category"]["run"] == {"low": 1300, "high": 1300}
    assert buy["by_category"]["exit"] == {"low": 1300, "high": 1300}
    assert buy["price_confidence"] == "list" and buy["missing"] == []


def test_estimated_price_gives_a_licence_range():
    # Estimated price: licence 0.8 x 1,200 = 960 to 1.3 x 1,200 = 1,560 a year.
    # Low: 8,900 - 2 x 240 = 8,420. High: 8,900 + 2 x 360 = 9,620.
    buy = option(cost.cost_options(reqs(), None, market(label="estimated"), RATES, {}), "buy_1")
    assert buy["total_nominal"] == {"low": 8420, "high": 9620}
    assert buy["price_confidence"] == "estimated"


def test_licence_rises_each_year():
    # 1,200 in year 1, 1,200 x 1.05 = 1,260 in year 2.
    rates = copy.deepcopy(RATES)
    rates["licence_increase_per_year"] = 0.05
    buy = option(cost.cost_options(reqs(), None, market(), rates, {}), "buy_1")
    assert [l["low"] for l in buy["lines"] if l["category"] == "licences"] == [1200, 1260]


def test_build_matches_hand_calculation():
    # Build 100-150 days: upfront 65,000-97,500.
    # Integration 3 days x 1 system = 1,950.
    # Maintenance 20% of build days a year: 20-30 days = 13,000-19,500 a year, x 2 years.
    # Hosting 1,000 a year, x 2 years. Exit 5 days = 3,250.
    # Low:  65,000 + 1,950 + 26,000 + 2,000 + 3,250 = 98,200
    # High: 97,500 + 1,950 + 39,000 + 2,000 + 3,250 = 143,700
    estimates = {"build": {"days_low": 100, "days_high": 150}}
    build = option(cost.cost_options(reqs(), None, None, RATES, estimates), "build")
    assert build["total_nominal"] == {"low": 98200, "high": 143700}
    assert build["price_confidence"] == "estimate"


def test_build_without_estimate_is_unknown_not_guessed():
    build = option(cost.cost_options(reqs(), None, None, RATES, {}), "build")
    assert build["total_nominal"] == {"low": None, "high": None}
    assert build["complete"] is False
    assert any("build estimate" in m for m in build["missing"])


def test_unpublished_price_is_unknown():
    buy = option(cost.cost_options(reqs(), None, market(label="not_published", per_user=None), RATES, {}), "buy_1")
    assert buy["total_pv"]["low"] is None
    assert buy["price_confidence"] == "not_published"


def test_licence_from_estimates_file_fills_an_unpublished_price():
    # Flat 5,400 a year from the vendor page. Replaces 1,200 a year in the hand calculation:
    # 8,900 + 2 x (5,400 - 1,200) = 17,300.
    estimates = {"options": {"buy_1": {"licence_per_year": 5400}}}
    buy = option(cost.cost_options(reqs(), None, market(label="not_published", per_user=None),
                                   RATES, estimates), "buy_1")
    assert buy["total_nominal"] == {"low": 17300, "high": 17300}
    assert buy["price_confidence"] == "given"


def test_per_user_price_without_user_count_is_unknown():
    buy = option(cost.cost_options(reqs(users=None), None, market(), RATES, {}), "buy_1")
    assert buy["total_nominal"]["low"] is None
    # ...unless the estimates file gives the number of users.
    buy = option(cost.cost_options(reqs(users=None), None, market(), RATES, {"users": 10}), "buy_1")
    assert buy["total_nominal"]["low"] == 8900


def test_reuse_has_no_licence_cost():
    # Setup 2 days 1,300 + integration 1 day 650 + admin 2 x 650 + exit 650 = 3,900.
    reuse = option(cost.cost_options(reqs(), reuse_file(), None, RATES, {}), "reuse")
    assert reuse["total_nominal"] == {"low": 3900, "high": 3900}
    assert reuse["price_confidence"] == "owned"


def test_override_days_per_option():
    # Integration 10 days instead of 2: 8,900 + 8 x 650 = 14,100.
    estimates = {"options": {"buy_1": {"integration_days": 10}}}
    buy = option(cost.cost_options(reqs(), None, market(), RATES, estimates), "buy_1")
    assert buy["total_nominal"]["low"] == 14100


def test_no_discounting_when_rate_is_zero():
    rates = copy.deepcopy(RATES)
    rates["discount_rate"] = 0
    buy = option(cost.cost_options(reqs(), None, market(), rates, {}), "buy_1")
    assert buy["total_pv"] == buy["total_nominal"]


def test_load_rates_checks_required_keys(tmp_path):
    bad = copy.deepcopy(RATES)
    del bad["exit_days"]["build"]
    path = tmp_path / "rates.yaml"
    path.write_text(json.dumps(bad), encoding="utf-8")         # JSON is valid YAML
    with pytest.raises(ValueError, match="exit_days"):
        cost.load_rates(path)


def test_shipped_rates_file_loads():
    rates = cost.load_rates()
    assert rates["years"] == 5 and rates["risk_buffer"] == 0.30 and rates["currency"] == "USD"


def test_main_writes_cost_json(tmp_path, monkeypatch):
    req = tmp_path / "b.requirements.json"
    req.write_text(json.dumps(reqs()), encoding="utf-8")
    (tmp_path / "b.market.json").write_text(json.dumps(market()), encoding="utf-8")
    monkeypatch.setattr(cost, "DATA_DIR", tmp_path)
    (tmp_path / "b.estimates.yaml").write_text("build: {days_low: 100, days_high: 150}\n", encoding="utf-8")
    rates_path = tmp_path / "rates.yaml"
    rates_path.write_text(json.dumps(RATES), encoding="utf-8")

    assert cost.main([str(req), "--rates", str(rates_path)]) == 0
    out = json.loads((tmp_path / "b.cost.json").read_text(encoding="utf-8"))
    assert option(out, "buy_1")["total_nominal"]["low"] == 8900
    assert option(out, "build")["total_nominal"]["low"] == 98200


# ---------------------------------------------------------------------------
# TCO pillar in step 4
# ---------------------------------------------------------------------------

CONFIG = step4.load_config()


def cost_file(**pv):
    """pv: option id -> (low, high) or None for unknown."""
    return {"options": [{"id": k, "missing": [] if v else ["licence price"],
                         "total_pv": {"low": v[0], "high": v[1]} if v else {"low": None, "high": None}}
                        for k, v in pv.items()]}


@pytest.mark.parametrize("ratio, expected", [(1.0, 5), (1.25, 5), (1.5, 4), (2.0, 3), (3.0, 2), (5.0, 1)])
def test_tco_bands(ratio, expected):
    c = {"total_pv": {"low": 1000 * ratio, "high": 1000 * ratio}, "missing": []}
    assert step4.tco_score(c, 1000, CONFIG)["score"] == expected


def test_tco_uses_midpoint_of_range():
    # Midpoint of 1,000-3,000 is 2,000: 2x the cheapest -> 3.
    c = {"total_pv": {"low": 1000, "high": 3000}, "missing": []}
    assert step4.tco_score(c, 1000, CONFIG)["score"] == 3


def test_unknown_cost_scores_the_configured_value():
    c = {"total_pv": {"low": None, "high": None}, "missing": ["licence price"]}
    result = step4.tco_score(c, 1000, CONFIG)
    assert result["score"] == CONFIG["tco_unknown_score"] and "licence price" in result["reason"]


def _raw(scores):
    keys = [p["key"] for p in step4.model_pillars(CONFIG)]
    return {"scores": [{"option_id": o, "pillar": k, "score": s, "reason": "r", "source_url": None}
                       for o, s in scores.items() for k in keys],
            "build_triggers": {}}


def test_step4_scores_tco_from_cost_and_weight_is_no_longer_shared_out():
    reqs_ = {"need_summary": "x", "must_haves": MUST_HAVES, "differentiation_score": 2}
    raw = _raw({"reuse": 3, "buy_1": 3, "build": 3})
    costs = cost_file(reuse=(1000, 1000), buy_1=(5000, 5000), build=(100, 100))
    result = step4.evaluate(reqs_, reuse_file(), market(), CONFIG, raw, costs)

    reuse_tco = next(l for l in option(result, "reuse")["scorecard"] if l["pillar"] == "tco")
    buy_tco = next(l for l in option(result, "buy_1")["scorecard"] if l["pillar"] == "tco")
    # Build is cheapest but not eligible (no trigger), so reuse is the yardstick.
    assert option(result, "build")["eligible"] is False
    assert reuse_tco["score"] == 5 and buy_tco["score"] == 1          # buy is 5x reuse
    assert reuse_tco["weight_share"] is not None
    shares = [l["weight_share"] for l in option(result, "reuse")["scorecard"]]
    assert sum(shares) == pytest.approx(1.0, abs=1e-3)
    # Same model scores; only cost differs, so reuse now wins.
    assert result["recommendation"]["option_id"] == "reuse"


def test_estimates_can_name_the_option_instead_of_its_id():
    estimates = {"options": {"Acme": {"integration_days": 10}}}
    buy = option(cost.cost_options(reqs(), None, market(), RATES, estimates), "buy_1")
    assert buy["total_nominal"]["low"] == 14100


# ---------------------------------------------------------------------------
# Currency
# ---------------------------------------------------------------------------

def inr_rates():
    """Report in INR; 1 USD = 90 INR."""
    rates = copy.deepcopy(RATES)
    rates.update({"currency": "INR", "exchange_rates": {"USD": 90}})
    return rates


def test_usd_vendor_price_is_converted_but_effort_is_not():
    # Licence: USD 10 x 10 users x 12 = USD 1,200 = INR 108,000 a year (x 90).
    # Effort lines are already in INR: 3,900 + 650 + 650 + 1,300 = 6,500.
    # Total: 6,500 + 2 x 108,000 = 222,500.
    result = cost.cost_options(reqs(), None, market(), inr_rates(), {})
    buy = option(result, "buy_1")
    assert result["currency"] == "INR"
    assert buy["by_category"]["licences"] == {"low": 216000, "high": 216000}
    assert buy["total_nominal"]["low"] == 222500


def test_inr_vendor_price_is_converted_to_usd():
    # INR 900 per user per month x 12 x 10 users = INR 108,000 = USD 1,080 a year at 0.01.
    # Effort 3,900 + 650 + 650 + 1,300 = 6,500. Total: 6,500 + 2 x 1,080 = 8,660.
    rates = copy.deepcopy(RATES)
    rates["exchange_rates"] = {"INR": 0.01}
    m = market()
    m["products"][0]["price"].update({"currency": "INR", "per_user_per_month": 900})
    del m["products"][0]["price"]["per_user_per_month_usd"]
    buy = option(cost.cost_options(reqs(), None, m, rates, {}), "buy_1")
    assert buy["total_nominal"]["low"] == 8660
    assert "x 0.01 USD/INR" in buy["lines"][2]["basis"]


def test_price_in_a_currency_without_a_rate_is_unknown():
    m = market()
    m["products"][0]["price"].update({"currency": "EUR", "per_user_per_month": 10})
    buy = option(cost.cost_options(reqs(), None, m, RATES, {}), "buy_1")
    assert buy["total_nominal"]["low"] is None
    assert any("no exchange rate for EUR" in x for x in buy["missing"])


def test_estimates_licence_in_another_currency():
    usd = {"options": {"Acme": {"licence_per_year": 1000, "licence_currency": "USD"}}}   # 90,000 INR
    inr = {"options": {"Acme": {"licence_per_year": 90000}}}                            # reporting currency
    a = option(cost.cost_options(reqs(), None, market(), inr_rates(), usd), "buy_1")
    b = option(cost.cost_options(reqs(), None, market(), inr_rates(), inr), "buy_1")
    assert a["total_nominal"] == b["total_nominal"] == {"low": 186500, "high": 186500}


def test_tco_reason_uses_the_currency():
    c = {"total_pv": {"low": 1000, "high": 1000}, "missing": []}
    assert "INR 1,000" in step4.tco_score(c, 1000, CONFIG, "INR")["reason"]


# ---------------------------------------------------------------------------
# Editors and viewers
# ---------------------------------------------------------------------------

def split_reqs(editors, viewers, external=None):
    r = reqs(users=None)
    r["users"] = {"editors": editors, "viewers": viewers, "external_participants": external}
    r["total_users"] = (editors or 0) + (viewers or 0)
    return r


def test_viewers_are_priced_at_a_share_of_an_editor_seat():
    # 8 editors + 40 viewers x 0.5 = 28 seats, not 48. USD 10 x 12 x 28 = 3,360 a year.
    rates = copy.deepcopy(RATES)
    rates["viewer_price_share"] = 0.5
    buy = option(cost.cost_options(split_reqs(8, 40), None, market(), rates, {}), "buy_1")
    licence = [l for l in buy["lines"] if l["category"] == "licences"][0]
    assert licence["low"] == 3360
    assert "8 editors + 40 viewers x 0.5" in licence["basis"]


def test_viewer_share_can_be_set_per_product():
    # Viewers free for this product: 8 x 10 x 12 = 960 a year.
    rates = copy.deepcopy(RATES)
    rates["viewer_price_share"] = 0.5
    estimates = {"options": {"Acme": {"viewer_price_share": 0}}}
    buy = option(cost.cost_options(split_reqs(8, 40), None, market(), rates, estimates), "buy_1")
    assert [l for l in buy["lines"] if l["category"] == "licences"][0]["low"] == 960


def test_external_participants_are_not_licensed():
    # 15 hosts, 50 guests: only the 15 are licensed. 10 x 12 x 15 = 1,800.
    buy = option(cost.cost_options(split_reqs(15, None, external=50), None, market(), RATES, {}), "buy_1")
    assert [l for l in buy["lines"] if l["category"] == "licences"][0]["low"] == 1800


def test_estimates_can_give_editors_and_viewers():
    rates = copy.deepcopy(RATES)
    rates["viewer_price_share"] = 0.5
    estimates = {"editors": 20, "viewers": 10}                      # 25 seats -> 3,000 a year
    buy = option(cost.cost_options(split_reqs(None, None), None, market(), rates, estimates), "buy_1")
    assert [l for l in buy["lines"] if l["category"] == "licences"][0]["low"] == 3000
