"""Offline tests for step 2: fake model answers, so they cost nothing."""

from pathlib import Path
from types import SimpleNamespace

import step2_reuse as step2

MUST_HAVES = [{"id": f"M{i}", "text": f"need {i}"} for i in range(1, 6)]   # 5 must-haves
APPS = [{"app_name": "Teams"}, {"app_name": "SharePoint"}, {"app_name": "Jira"}]


def _results(statuses, basis="app_list"):
    return [{"must_have_id": f"M{i}", "status": s, "reason": "r", "basis": basis}
            for i, s in enumerate(statuses, start=1)]


class FakeClient:
    def __init__(self, assessments):
        self._assessments = assessments
        self.messages = self
        self.last_call = None

    def create(self, **kwargs):
        self.last_call = kwargs
        return SimpleNamespace(
            content=[SimpleNamespace(type="tool_use", input={"assessments": self._assessments})],
            usage=SimpleNamespace(input_tokens=2000, output_tokens=1500),
            stop_reason="tool_use",
        )


def test_r2_picks_app_at_80_percent():
    assessments = [
        {"app_name": "Teams", "results": _results(["met", "met", "met", "met", "not_met"])},       # 4/5 = 80%
        {"app_name": "SharePoint", "results": _results(["met", "met", "met", "partly", "partly"])},  # 3/5 = 60%
        {"app_name": "Jira", "results": _results(["not_met"] * 5)},
    ]
    s = step2.summarise(step2.normalise(assessments, APPS, MUST_HAVES), MUST_HAVES)
    assert s["reuse_option"] == "Teams"
    assert s["closest_partial_match"] is None
    assert s["ranking"][0]["coverage"] == 0.8


def test_partly_does_not_count_towards_r2():
    assessments = [{"app_name": "SharePoint", "results": _results(["met", "met", "partly", "partly", "partly"])}]
    s = step2.summarise(step2.normalise(assessments, APPS, MUST_HAVES), MUST_HAVES)
    assert s["reuse_option"] is None
    assert s["closest_partial_match"] == "SharePoint"


def test_skipped_pairs_become_not_met():
    # Model only answered M1 for Teams and skipped SharePoint and Jira entirely.
    assessments = [{"app_name": "Teams", "results": _results(["met"])}]
    normalised = step2.normalise(assessments, APPS, MUST_HAVES)
    assert len(normalised) == 3
    assert all(len(a["results"]) == 5 for a in normalised)
    teams = normalised[0]["results"]
    assert teams[0]["status"] == "met"
    assert teams[1]["status"] == "not_met"
    assert teams[1]["reason"] == "Not assessed by the model."


def test_general_knowledge_met_is_flagged_to_verify():
    assessments = [{"app_name": "Teams", "results": _results(["met"] * 5, basis="general_knowledge")}]
    s = step2.summarise(step2.normalise(assessments, APPS, MUST_HAVES), MUST_HAVES)
    teams = next(a for a in s["ranking"] if a["app_name"] == "Teams")
    assert teams["to_verify"] == ["M1", "M2", "M3", "M4", "M5"]


def test_schema_only_allows_real_names_and_ids():
    schema = step2.build_schema(["Teams", "Jira"], ["M1", "M2"])
    item = schema["properties"]["assessments"]["items"]["properties"]
    assert item["app_name"]["enum"] == ["Teams", "Jira"]
    assert item["results"]["items"]["properties"]["must_have_id"]["enum"] == ["M1", "M2"]


def test_check_reuse_end_to_end_with_fake_model():
    assessments = [{"app_name": a["app_name"], "results": _results(["met"] * 5)} for a in APPS]
    client = FakeClient(assessments)
    result, usage = step2.check_reuse({"need_summary": "x", "must_haves": MUST_HAVES}, APPS, client)
    assert result["summary"]["reuse_option"] == "Jira"            # tie on counts -> alphabetical
    assert result["summary"]["other_candidates"] == ["SharePoint", "Teams"]
    assert client.last_call["tool_choice"]["name"] == "record_reuse_check"
    assert "<app_list>" in client.last_call["messages"][0]["content"]
    assert usage["output_tokens"] == 1500


def test_sample_app_list_loads():
    apps = step2.load_apps(Path(__file__).parent.parent / "data" / "my_apps.csv")
    names = [a["app_name"] for a in apps]
    assert {"Microsoft Teams", "Miro", "SharePoint Online"} <= set(names)


def test_output_file_name():
    assert step2._output_path(Path("data/brief_example.requirements.json")) == Path("data/brief_example.reuse.json")
