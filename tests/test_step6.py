"""Offline tests for step 6: fake model words, so they cost nothing."""

from types import SimpleNamespace as NS

import step4_score as step4
import step6_paper as step6

MUST_HAVES = [{"id": "M1", "text": "store contracts"}, {"id": "M2", "text": "renewal alerts"}]
REQS = {"need_summary": "contract tool", "must_haves": MUST_HAVES, "differentiation_score": 2,
        "open_questions": ["What is the budget?"]}
CONFIG = step4.load_config()
MODEL_KEYS = [p["key"] for p in step4.model_pillars(CONFIG)]
SOURCE = "https://acme.com/features"
PRICE = "https://acme.com/pricing"


def product(name, statuses=("met", "met")):
    return {"name": name, "vendor": name, "url": "https://acme.com", "summary": "s",
            "key_features": [], "constraint_notes": [],
            "price": {"text": "$10", "label": "list", "source_url": PRICE},
            "must_haves": [{"must_have_id": m["id"], "status": s, "reason": "r",
                            "source_url": SOURCE, "verified": True}
                           for m, s in zip(MUST_HAVES, statuses)]}


MARKET = {"retrieved": "2026-12-04", "products": [product("Acme", ("met", "unknown")), product("Beta")],
          "sources": [{"url": SOURCE, "title": "Acme features"}, {"url": PRICE, "title": "Acme pricing"}]}


def cost_option(oid, name, kind, pv, missing=()):
    rng = {"low": pv, "high": pv} if pv is not None else {"low": None, "high": None}
    cat = {"low": 1000.0, "high": 1000.0}
    return {"id": oid, "name": name, "kind": kind, "missing": list(missing),
            "by_category": {"upfront": cat, "integration": cat, "licences": cat if pv else rng,
                            "run": cat, "exit": cat},
            "total_nominal": rng, "total_pv": rng}


COST = {"currency": "USD", "rates": {"years": 5, "day_rate": 250, "risk_buffer": 0.3, "discount_rate": 0.1},
        "options": [cost_option("buy_1", "Acme", "buy", 12000.0),
                    cost_option("buy_2", "Beta", "buy", None, ["licence price: not published"]),
                    cost_option("build", "Build in-house", "build", None, ["build estimate (days_low, days_high)"])]}


def score():
    raw = {"scores": [{"option_id": oid, "pillar": k, "score": s, "reason": "because", "source_url": SOURCE}
                      for oid, s in {"buy_1": 5, "buy_2": 3, "build": 2}.items() for k in MODEL_KEYS],
           "build_triggers": {k: {"holds": False, "reason": "no"} for k in step4.TRIGGERS_BY_MODEL}}
    return step4.evaluate(REQS, None, MARKET, CONFIG, raw, COST)


class FakeClient:
    def __init__(self, words):
        self.words = words
        self.messages = self
        self.last_call = None

    def create(self, **kwargs):
        self.last_call = kwargs
        return NS(content=[NS(type="tool_use", name=step6.TOOL_NAME, input=self.words)],
                  stop_reason="tool_use", usage=NS(input_tokens=2000, output_tokens=400))


WORDS = {"headline": "Buy Acme: it fits best and costs least.",
         "summary": "Acme meets the needs. It costs 99,999 a year. Confirm search in a demo.",
         "why": ["Acme scores highest on fit.", "Saves 50% against Beta."],
         "risks": ["One must-have is unconfirmed; ask for a demo."]}


def test_paper_has_every_section_and_numbers_from_steps_4_and_5():
    s = score()
    paper, info = step6.write_paper(REQS, s, COST, MARKET, FakeClient(WORDS), "brief_x", "2026-12-09")
    for h in ("## Recommendation", "## Why", "## Scorecard", "## Five-year cost",
              "## Risks", "## Open questions", "## Sources"):
        assert h in paper
    rec = s["recommendation"]
    assert rec["option_id"] == "buy_1"
    assert f"**Buy: Acme**, scoring {rec['total']:.2f} out of 5" in paper
    assert "12,000" in paper                       # present value from cost.json
    assert "| Acme · Buy | 2,000 | 1,000 | 1,000 | 1,000 | 12,000 | **12,000** |" in paper
    assert "| Beta · Buy | 2,000 | unknown |" in paper


def test_model_numbers_not_in_the_facts_are_dropped():
    paper, info = step6.write_paper(REQS, score(), COST, MARKET, FakeClient(WORDS))
    assert "99,999" not in paper and "50%" not in paper
    assert "Acme meets the needs. Confirm search in a demo." in paper
    assert "Acme scores highest on fit." in paper
    assert len(info["dropped"]) == 2


def test_open_questions_add_unconfirmed_must_haves_and_missing_costs():
    paper, _ = step6.write_paper(REQS, score(), COST, MARKET, FakeClient(WORDS))
    assert "- What is the budget?" in paper
    assert "Confirm in a demo that Acme meets M2: renewal alerts." in paper


def test_sources_list_price_and_evidence_links_once():
    src = step6.sources(score(), MARKET)
    urls = [s["url"] for s in src]
    assert urls[0] == PRICE and SOURCE in urls
    assert len(urls) == len(set(urls)) <= step6.MAX_SOURCES


def test_ineligible_option_is_marked_and_explained():
    paper, _ = step6.write_paper(REQS, score(), COST, MARKET, FakeClient(WORDS))
    assert "Build in-house: not eligible (No build trigger holds)." in paper
    assert "not eligible |" in paper


def test_no_recommendation_and_no_cost():
    s = score()
    s["recommendation"], s["no_recommendation_reason"] = None, "No option is eligible."
    words = {"headline": "", "summary": "", "why": [], "risks": []}
    paper, _ = step6.write_paper(REQS, s, None, None, FakeClient(words))
    assert "**No recommendation.** No option is eligible." in paper
    assert "No cost worked out" in paper


def test_uses_small_model_and_forced_tool():
    client = FakeClient(WORDS)
    step6.write_paper(REQS, score(), COST, MARKET, client)
    call = client.last_call
    assert call["model"] == step6.MODEL
    assert call["tool_choice"] == {"type": "tool", "name": step6.TOOL_NAME}
    assert "<facts>" in call["messages"][0]["content"]
