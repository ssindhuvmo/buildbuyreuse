"""Pipeline - run steps 1 to 6 in order for one brief.

Each run gets its own folder, output/<run-id>/, holding the brief, every step's output and
run.json (tokens and cost per step). File names follow the step scripts' convention
(<brief>.requirements.json, <brief>.reuse.json, ...), so each step can also be re-run on a
run folder from the command line.

The run is split in two so a person can check the requirements before the expensive steps:
    start_run()  step 1: structure the brief
    assess()     steps 2-6: reuse check, market scan, cost, scoring, paper

Usage:
    python pipeline.py data/brief_example.md [--apps data/my_apps.csv]

Uses data/<brief>.estimates.yaml for the cost engine if it exists.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable

import yaml
from anthropic import Anthropic
from dotenv import load_dotenv

import cost as cost_engine
import step1_structure
import step2_reuse
import step3_market
import step4_score
import step6_paper

load_dotenv()

OUTPUT_DIR = Path("output")
STEP_LABELS = {
    "step1": "1. Structure the need",
    "step2": "2. Reuse check",
    "step3": "3. Market scan",
    "cost": "5. Cost engine",
    "step4": "4. Scoring",
    "step6": "6. Decision paper",
}

Progress = Callable[[str], None]


# ---------------------------------------------------------------------------
# Run folder
# ---------------------------------------------------------------------------

def brief_slug(name: str) -> str:
    """A safe file-name stem for a brief: lower case, letters, digits and underscores."""
    stem = Path(name).stem if name.endswith((".md", ".txt")) else name
    slug = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_")
    return slug or "brief"


def new_run_dir(brief: str, base: Path = OUTPUT_DIR, now: datetime | None = None) -> Path:
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    run_dir = base / f"{stamp}-{brief}"
    n = 2
    while run_dir.exists():
        run_dir = base / f"{stamp}-{brief}-{n}"
        n += 1
    run_dir.mkdir(parents=True)
    return run_dir


def list_runs(base: Path = OUTPUT_DIR) -> list[Path]:
    """Run folders, newest first."""
    if not base.exists():
        return []
    return sorted((p for p in base.iterdir() if (p / "run.json").exists()), reverse=True)


class Run:
    """One assessment: its folder, brief name and run log."""

    def __init__(self, run_dir: Path):
        self.dir = run_dir
        self.log = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        self.brief = self.log["brief"]

    def path(self, suffix: str, ext: str = "json") -> Path:
        return self.dir / f"{self.brief}.{suffix}.{ext}"

    def load(self, suffix: str) -> dict | None:
        p = self.path(suffix)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def save(self, suffix: str, data: dict) -> Path:
        p = self.path(suffix)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return p

    def paper(self) -> str | None:
        p = self.path("paper", "md")
        return p.read_text(encoding="utf-8") if p.exists() else None

    def record(self, step: str, usage: dict | None, note: str | None = None) -> None:
        entry = {"step": step, "label": STEP_LABELS[step], "model": None,
                 "input_tokens": 0, "output_tokens": 0, "web_searches": 0, "cost_usd": 0.0}
        if usage:
            entry.update({k: usage.get(k, entry[k]) for k in entry if k in usage})
        if note:
            entry["note"] = note
        # A re-run of a step replaces its earlier entry.
        self.log["steps"] = [s for s in self.log["steps"] if s["step"] != step] + [entry]
        self.log["totals"] = totals(self.log["steps"])
        self.write_log()

    def write_log(self) -> None:
        (self.dir / "run.json").write_text(json.dumps(self.log, indent=2, ensure_ascii=False), encoding="utf-8")


def totals(steps: list[dict]) -> dict:
    model_steps = [s for s in steps if s.get("model")]
    unpriced = any(s.get("cost_usd") is None for s in model_steps)   # PRICE_* not set in .env
    return {
        "input_tokens": sum(s.get("input_tokens") or 0 for s in steps),
        "output_tokens": sum(s.get("output_tokens") or 0 for s in steps),
        "web_searches": sum(s.get("web_searches") or 0 for s in steps),
        "cost_usd": None if unpriced else round(sum(s.get("cost_usd") or 0.0 for s in steps), 6),
    }


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------

def start_run(brief_text: str, brief_name: str, client: Anthropic | None = None,
              base: Path = OUTPUT_DIR) -> Run:
    """Create the run folder and run step 1."""
    if not brief_text.strip():
        raise ValueError("The brief is empty.")
    brief = brief_slug(brief_name)
    run_dir = new_run_dir(brief, base)
    (run_dir / f"{brief}.md").write_text(brief_text, encoding="utf-8")
    log = {"brief": brief, "run_id": run_dir.name, "created": datetime.now().isoformat(timespec="seconds"),
           "status": "requirements", "steps": [], "totals": totals([])}
    (run_dir / "run.json").write_text(json.dumps(log, indent=2), encoding="utf-8")

    run = Run(run_dir)
    requirements, usage = step1_structure.structure_brief(brief_text, client or Anthropic())
    run.save("requirements", requirements)
    run.record("step1", usage)
    return run


def save_requirements(run: Run, requirements: dict) -> None:
    """Store requirements a person has checked. IDs are renumbered and user totals recomputed."""
    requirements = dict(requirements)
    for key, prefix in (("must_haves", "M"), ("nice_to_haves", "N")):
        items = [i for i in requirements.get(key, []) if str(i.get("text") or "").strip()]
        requirements[key] = step1_structure._renumber(items, prefix)
    if not requirements["must_haves"]:
        raise ValueError("At least one must-have is needed.")
    requirements["total_users"] = step1_structure.total_users(requirements)
    run.save("requirements", requirements)
    run.log["requirements_confirmed"] = datetime.now().isoformat(timespec="seconds")
    run.write_log()


def save_estimates(run: Run, estimates: dict) -> None:
    """Store the cost engine's per-run inputs (build days, seats, per-option figures)."""
    run.path("estimates", "yaml").write_text(
        yaml.safe_dump(estimates, sort_keys=False, allow_unicode=True), encoding="utf-8")


def load_estimates(run: Run) -> dict:
    return cost_engine.load_estimates(run.path("estimates", "yaml"))


def assess(run: Run, apps_path: Path = step2_reuse.DEFAULT_APPS, client: Anthropic | None = None,
           progress: Progress | None = None) -> str:
    """Run steps 2-6 on a run whose requirements are saved. Returns the paper (Markdown)."""
    say = progress or (lambda _msg: None)
    client = client or Anthropic()
    requirements = run.load("requirements")
    if not requirements or not requirements.get("must_haves"):
        raise ValueError("No requirements with must-haves in this run; run step 1 first.")
    run.log["status"] = "running"
    run.write_log()

    say(STEP_LABELS["step2"])
    reuse, usage = step2_reuse.check_reuse(requirements, step2_reuse.load_apps(apps_path), client)
    run.save("reuse", reuse)
    run.record("step2", usage)

    say(STEP_LABELS["step3"] + " (the slow step: searches the web, a few minutes)")
    owned = [a["app_name"] for a in reuse.get("assessments", [])]
    market, usage = step3_market.scan_market(requirements, owned, client)
    run.save("market", market)
    run.record("step3", usage, market.get("warning"))

    paper = recost(run, client=client, progress=say, rescore=False)
    run.log["status"] = "done"
    run.write_log()
    return paper


def recost(run: Run, client: Anthropic | None = None, progress: Progress | None = None,
           rescore: bool = True) -> str:
    """Cost engine, scoring and paper on the saved steps 1-3.

    With rescore=True (estimates changed after a run) step 4 re-applies the weights to its
    saved model scores instead of asking the model again; only the paper needs a model call.
    """
    say = progress or (lambda _msg: None)
    client = client or Anthropic()
    requirements, reuse, market = run.load("requirements"), run.load("reuse"), run.load("market")

    say(STEP_LABELS["cost"])
    cost = cost_engine.cost_options(requirements, reuse, market, cost_engine.load_rates(), load_estimates(run))
    run.save("cost", cost)
    run.record("cost", None, "no AI")

    say(STEP_LABELS["step4"])
    config = step4_score.load_config()
    saved = run.load("score") if rescore else None
    if saved is not None:
        score = step4_score.evaluate(requirements, reuse, market, config, saved["model_output"], cost)
    else:
        score, usage = step4_score.score_options(requirements, reuse, market, config, client, cost)
        run.record("step4", usage)
    run.save("score", score)

    say(STEP_LABELS["step6"])
    paper, info = step6_paper.write_paper(requirements, score, cost, market, client, run.brief)
    run.path("paper", "md").write_text(paper, encoding="utf-8")
    dropped = f"{len(info['dropped'])} sentence(s) dropped by the number check" if info["dropped"] else None
    run.record("step6", info["usage"], dropped)
    return paper


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def _money(v: float | None) -> str:
    return f"${v:.4f}" if v is not None else "cost n/a"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run steps 1-6 for one or more briefs.")
    parser.add_argument("briefs", nargs="+", type=Path, help="Path(s) to brief Markdown files")
    parser.add_argument("--apps", type=Path, default=step2_reuse.DEFAULT_APPS,
                        help="App list CSV (default: data/my_apps.csv)")
    args = parser.parse_args(argv)

    if not os.getenv("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key.", file=sys.stderr)
        return 1
    if not args.apps.exists():
        print(f"App list not found: {args.apps}", file=sys.stderr)
        return 1

    client = Anthropic()
    for brief_path in args.briefs:
        if not brief_path.exists():
            print(f"Skipping {brief_path}: file not found")
            continue
        print(f"{brief_path.name}:")
        run = start_run(brief_path.read_text(encoding="utf-8"), brief_path.name, client)
        print(f"  {STEP_LABELS['step1']} -> {run.dir}")
        est = cost_engine.DATA_DIR / f"{run.brief}.estimates.yaml"
        if est.exists():
            shutil.copy(est, run.path("estimates", "yaml"))
            print(f"  Using {est}")
        assess(run, args.apps, client, progress=lambda m: print(f"  {m}"))

        rec = run.load("score")["recommendation"]
        print(f"  Recommended: {rec['name']} ({rec['kind']})" if rec else "  No recommendation")
        for s in run.log["steps"]:
            print(f"    {s['label']:<24} {s['input_tokens']:>8} in {s['output_tokens']:>6} out  {_money(s['cost_usd'])}")
        t = run.log["totals"]
        print(f"  Total: {t['input_tokens']} in / {t['output_tokens']} out tokens, "
              f"{t['web_searches']} searches, {_money(t['cost_usd'])}")
        print(f"  Paper: {run.path('paper', 'md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
