"""Offline tests for the pipeline: every model step is faked, so they cost nothing."""

import json
from datetime import datetime

import pytest

import pipeline

REQS = {"need_summary": "contract tool", "users": {"editors": 3, "viewers": None},
        "must_haves": [{"id": "M1", "text": "store contracts"}], "nice_to_haves": [],
        "constraints": {"integrations": []}, "open_questions": []}


def usage(i, o, cost=0.01, searches=0):
    return {"model": "haiku", "input_tokens": i, "output_tokens": o, "web_searches": searches, "cost_usd": cost}


@pytest.fixture
def fake_steps(monkeypatch):
    calls = []

    def step(name, result):
        def fn(*args, **kwargs):
            calls.append(name)
            return result() if callable(result) else result
        return fn

    monkeypatch.setattr(pipeline.step1_structure, "structure_brief", step("step1", (dict(REQS), usage(100, 50))))
    monkeypatch.setattr(pipeline.step2_reuse, "load_apps", lambda path: [])
    monkeypatch.setattr(pipeline.step2_reuse, "check_reuse",
                        step("step2", ({"assessments": [{"app_name": "Teams"}]}, usage(200, 80))))
    monkeypatch.setattr(pipeline.step3_market, "scan_market",
                        step("step3", ({"products": []}, usage(1000, 300, 0.05, 4))))
    monkeypatch.setattr(pipeline.cost_engine, "cost_options",
                        lambda req, reuse, market, rates, est: {"options": [], "estimates": est})
    monkeypatch.setattr(pipeline.step4_score, "score_options",
                        step("step4", ({"recommendation": None, "options": [], "model_output": {"x": 1}},
                                       usage(300, 100))))
    monkeypatch.setattr(pipeline.step4_score, "evaluate",
                        lambda *a: calls.append("rescore") or {"recommendation": None, "options": []})
    monkeypatch.setattr(pipeline.step6_paper, "write_paper",
                        step("step6", ("# Paper", {"usage": usage(400, 60), "dropped": []})))
    return calls


def test_brief_slug():
    assert pipeline.brief_slug("Vendor Contracts.md") == "vendor_contracts"
    assert pipeline.brief_slug("  ") == "brief"


def test_new_run_dir_never_reuses_a_folder(tmp_path):
    now = datetime(2026, 12, 11, 9, 30)
    a = pipeline.new_run_dir("x", tmp_path, now)
    b = pipeline.new_run_dir("x", tmp_path, now)
    assert a.name == "20261211-093000-x" and b.name == "20261211-093000-x-2"


def test_full_run_saves_every_step_in_its_own_folder(tmp_path, fake_steps):
    run = pipeline.start_run("We need a contract tool.", "Contracts.md", client=object(), base=tmp_path)
    assert run.dir.parent == tmp_path and run.brief == "contracts"
    assert (run.dir / "contracts.md").read_text(encoding="utf-8") == "We need a contract tool."

    paper = pipeline.assess(run, client=object())
    assert paper == "# Paper"
    assert fake_steps == ["step1", "step2", "step3", "step4", "step6"]
    for suffix in ("requirements", "reuse", "market", "cost", "score"):
        assert run.path(suffix).exists(), suffix
    assert run.path("paper", "md").exists()

    log = json.loads((run.dir / "run.json").read_text(encoding="utf-8"))
    assert log["status"] == "done"
    assert [s["step"] for s in log["steps"]] == ["step1", "step2", "step3", "cost", "step4", "step6"]
    assert log["totals"] == {"input_tokens": 2000, "output_tokens": 590, "web_searches": 4, "cost_usd": 0.09}


def test_owned_apps_from_step2_are_passed_to_the_market_scan(tmp_path, fake_steps, monkeypatch):
    seen = {}
    monkeypatch.setattr(pipeline.step3_market, "scan_market",
                        lambda req, owned, client: seen.setdefault("owned", owned) and ({"products": []}, usage(1, 1)))
    run = pipeline.start_run("brief", "b", client=object(), base=tmp_path)
    pipeline.assess(run, client=object())
    assert seen["owned"] == ["Teams"]


def test_recost_rescores_without_asking_the_model_again(tmp_path, fake_steps):
    run = pipeline.start_run("brief", "b", client=object(), base=tmp_path)
    pipeline.assess(run, client=object())
    pipeline.save_estimates(run, {"build": {"days_low": 10, "days_high": 20}})
    fake_steps.clear()

    pipeline.recost(run, client=object())
    assert fake_steps == ["rescore", "step6"]
    assert run.load("cost")["estimates"] == {"build": {"days_low": 10, "days_high": 20}}
    # step 4's earlier model usage is still counted once
    assert [s["step"] for s in run.log["steps"]].count("step4") == 1


def test_totals_unknown_when_a_model_step_has_no_price():
    steps = [{"model": "haiku", "input_tokens": 1, "output_tokens": 1, "cost_usd": None},
             {"model": None, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}]
    assert pipeline.totals(steps)["cost_usd"] is None


def test_save_requirements_renumbers_and_drops_blank_items(tmp_path, fake_steps):
    run = pipeline.start_run("brief", "b", client=object(), base=tmp_path)
    req = dict(REQS, must_haves=[{"id": "", "text": "a"}, {"id": "", "text": " "}, {"id": "M9", "text": "b"}],
               users={"editors": 2, "viewers": 5})
    pipeline.save_requirements(run, req)
    saved = run.load("requirements")
    assert saved["must_haves"] == [{"id": "M1", "text": "a"}, {"id": "M2", "text": "b"}]
    assert saved["total_users"] == 7


def test_save_requirements_needs_a_must_have(tmp_path, fake_steps):
    run = pipeline.start_run("brief", "b", client=object(), base=tmp_path)
    with pytest.raises(ValueError):
        pipeline.save_requirements(run, dict(REQS, must_haves=[]))


def test_empty_brief_is_refused(tmp_path):
    with pytest.raises(ValueError):
        pipeline.start_run("   ", "b", client=object(), base=tmp_path)
