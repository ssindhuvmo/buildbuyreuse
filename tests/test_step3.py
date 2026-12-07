"""Offline tests for step 3: fake model answers, so they cost nothing and search nothing."""

from types import SimpleNamespace as NS

import pytest

import step3_market as step3

MUST_HAVES = [{"id": "M1", "text": "store contracts"}, {"id": "M2", "text": "renewal alerts"}]
REQS = {"need_summary": "contract tool", "must_haves": MUST_HAVES}


def search_block(*urls):
    return NS(type="web_search_tool_result",
              content=[NS(type="web_search_result", url=u, title=f"title {u}") for u in urls])


def record_block(products, notes="searched"):
    return NS(type="tool_use", name=step3.TOOL_NAME, id="t1",
              input={"products": products, "search_notes": notes})


def response(content, stop="tool_use", searches=0):
    return NS(content=content, stop_reason=stop,
              usage=NS(input_tokens=1000, output_tokens=200,
                       server_tool_use=NS(web_search_requests=searches)))


def product(name, url="https://acme.com/pricing", price_label="list", mh_url="https://acme.com/features"):
    return {
        "name": name, "vendor": name, "url": "https://acme.com", "summary": "s",
        "key_features": [{"text": "alerts", "source_url": "https://acme.com/features"},
                         {"text": "made up", "source_url": None}],
        "must_haves": [{"must_have_id": "M1", "status": "met", "reason": "r", "source_url": mh_url},
                       {"must_have_id": "M2", "status": "met", "reason": "r", "source_url": "https://nowhere.example/x"}],
        "price": {"text": "$10 per user/month", "label": price_label, "currency": "USD", "per_user_per_month": 10,
                  "source_url": url},
        "constraint_notes": [],
    }


class FakeClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.messages = self
        self.calls = []

    def create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self._responses.pop(0)


def test_claims_checked_against_urls_the_search_returned():
    client = FakeClient([response([
        search_block("https://www.acme.com/features/", "https://acme.com/pricing"),
        record_block([product("Acme")]),
    ], searches=2)])
    result, usage = step3.scan_market(REQS, client=client, today="2026-12-03")
    p = result["products"][0]

    assert [f["verified"] for f in p["key_features"]] == [True, False]   # www. and trailing slash ignored
    m1, m2 = p["must_haves"]
    assert m1["verified"] and "status_note" not in m1
    assert not m2["verified"] and m2["status_note"] == "unverified"       # URL not in search results
    assert p["must_haves_met"] == 1                                       # only sourced 'met' counts
    assert p["price"]["label"] == "list" and p["price"]["verified"]
    assert p["retrieved"] == "2026-12-03"
    assert usage["web_searches"] == 2


def test_list_price_without_matching_source_is_downgraded():
    client = FakeClient([response([search_block("https://acme.com/features"),
                                   record_block([product("Acme", url="https://acme.com/secret-pricing")])])])
    result, _ = step3.scan_market(REQS, client=client)
    price = result["products"][0]["price"]
    assert price["label"] == "estimated"
    assert "downgraded" in price["label_note"]


def test_skipped_must_haves_become_unknown():
    p = product("Acme")
    p["must_haves"] = p["must_haves"][:1]                                  # model forgot M2
    client = FakeClient([response([search_block("https://acme.com/features"), record_block([p])])])
    result, _ = step3.scan_market(REQS, client=client)
    m2 = result["products"][0]["must_haves"][1]
    assert m2["must_have_id"] == "M2" and m2["status"] == "unknown"


def test_pause_turn_is_resumed_without_extra_user_message():
    paused = response([search_block("https://acme.com/features")], stop="pause_turn")
    done = response([record_block([product("A"), product("B"), product("C")])])
    client = FakeClient([paused, done])
    result, usage = step3.scan_market(REQS, client=client)

    assert usage["rounds"] == 2
    second_call = client.calls[1]["messages"]
    assert [m["role"] for m in second_call] == ["user", "assistant"]       # resumed, no 'continue' message
    assert result["products"][0]["must_haves"][0]["verified"]              # sources from round 1 kept
    assert "warning" not in result


def test_reminds_once_if_model_ends_without_recording():
    talk = response([NS(type="text", text="Here are some products...")], stop="end_turn")
    done = response([record_block([product("A")])])
    client = FakeClient([talk, done])
    result, _ = step3.scan_market(REQS, client=client)
    assert client.calls[1]["messages"][-1]["role"] == "user"
    assert result["warning"].startswith("Only 1 products")


def test_gives_up_after_one_reminder():
    talk = response([NS(type="text", text="no")], stop="end_turn")
    client = FakeClient([talk, talk])
    with pytest.raises(RuntimeError, match="did not return"):
        step3.scan_market(REQS, client=client)


def test_caps_products_and_drops_duplicates():
    products = [product(n) for n in ["A", "a", "B", "C", "D", "E", "F"]]
    client = FakeClient([response([record_block(products)])])
    result, _ = step3.scan_market(REQS, client=client)
    assert [p["name"] for p in result["products"]] == ["A", "B", "C", "D", "E"]


def test_search_error_object_is_ignored():
    err = NS(type="web_search_tool_result", content=NS(type="web_search_tool_result_error",
                                                       error_code="max_uses_exceeded"))
    assert step3.collect_sources([err]) == {}


def test_owned_apps_are_passed_to_the_model():
    client = FakeClient([response([record_block([])])])
    step3.scan_market(REQS, owned=["SharePoint Online"], client=client)
    assert "SharePoint Online" in client.calls[0]["messages"][0]["content"]


def test_schema_is_strict_everywhere():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    schema = step3.build_schema(["M1", "M2"])
    walk(schema)
    mh = schema["properties"]["products"]["items"]["properties"]["must_haves"]["items"]
    assert mh["properties"]["must_have_id"]["enum"] == ["M1", "M2"]
