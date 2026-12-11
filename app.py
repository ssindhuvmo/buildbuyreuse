"""Build, Buy or Reuse - the screen.

    streamlit run app.py

1. Paste or upload a brief      -> step 1 structures it
2. Check the requirements       -> edit, then confirm
3. Enter a build estimate       -> optional; without it build cost stays 'unknown'
4. Run the assessment           -> steps 2-6; see the paper, scorecard, cost and run cost

Every run is saved in output/<run-id>/ and can be opened again from the sidebar.
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st

import pipeline
from step2_reuse import DEFAULT_APPS

st.set_page_config(page_title="Build, Buy or Reuse", layout="wide")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def money_usd(v: float | None) -> str:
    return f"${v:.4f}" if v is not None else "n/a"


def money_range(r: dict | None, cur: str) -> str:
    if not r or r.get("low") is None:
        return "unknown"
    if round(r["low"]) == round(r["high"]):
        return f"{cur} {r['low']:,.0f}"
    return f"{cur} {r['low']:,.0f} – {r['high']:,.0f}"


def lines_to_list(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def current_run() -> pipeline.Run | None:
    d = st.session_state.get("run_dir")
    return pipeline.Run(Path(d)) if d and (Path(d) / "run.json").exists() else None


def open_run(run_dir: Path | None) -> None:
    st.session_state["run_dir"] = str(run_dir) if run_dir else None
    st.session_state.pop("error", None)


def show_error() -> None:
    if err := st.session_state.get("error"):
        st.error(err)


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

def sidebar() -> None:
    st.sidebar.title("Build, Buy or Reuse")
    if st.sidebar.button("New assessment", width="stretch"):
        open_run(None)
        st.rerun()

    runs = pipeline.list_runs()
    if runs:
        st.sidebar.subheader("Previous runs")
        names = [r.name for r in runs]
        cur = current_run()
        index = names.index(cur.dir.name) if cur and cur.dir.name in names else None
        choice = st.sidebar.selectbox("Open a run", names, index=index, placeholder="Choose a run")
        if choice and (not cur or choice != cur.dir.name):
            open_run(pipeline.OUTPUT_DIR / choice)
            st.rerun()

    st.sidebar.caption(f"App list: `{DEFAULT_APPS}`  \nModel: `{os.getenv('MODEL_SMALL', 'claude-haiku-5-5')}`")
    if not os.getenv("ANTHROPIC_API_KEY"):
        st.sidebar.error("ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key.")


# ---------------------------------------------------------------------------
# Stage 1 - the brief
# ---------------------------------------------------------------------------

def brief_stage() -> None:
    st.header("1 · The brief")
    st.write("Paste the requirement brief, or upload it as a Markdown or text file.")
    upload = st.file_uploader("Upload a brief", type=["md", "txt"])
    text = upload.getvalue().decode("utf-8", errors="replace") if upload else ""
    text = st.text_area("Brief", value=text, height=320, placeholder="What do you need, who uses it, must-haves, ...")
    name = st.text_input("Short name for this assessment", value=upload.name if upload else "",
                         placeholder="e.g. vendor contracts")
    show_error()
    if st.button("Read the brief", type="primary", disabled=not text.strip()):
        with st.spinner("Step 1: structuring the brief..."):
            try:
                run = pipeline.start_run(text, name or "brief")
            except Exception as e:  # shown on screen; the person can fix the brief and retry
                st.session_state["error"] = f"Step 1 failed: {e}"
                st.rerun()
        open_run(run.dir)
        st.rerun()


# ---------------------------------------------------------------------------
# Stage 2 and 3 - confirm requirements, enter build estimate
# ---------------------------------------------------------------------------

def items_editor(label: str, items: list[dict], key: str) -> list[dict]:
    df = pd.DataFrame({"text": [i["text"] for i in items]}, dtype="string")
    edited = st.data_editor(df, key=key, num_rows="dynamic", width="stretch", hide_index=True,
                            column_config={"text": st.column_config.TextColumn(label, width="large")})
    return [{"id": "", "text": str(t)} for t in edited["text"].tolist() if pd.notna(t) and str(t).strip()]


def optional_int(label: str, value, key: str, help: str | None = None) -> int | None:
    v = st.number_input(label, min_value=0, step=1, value=value, key=key, help=help, placeholder="not stated")
    return int(v) if v is not None else None


def confirm_stage(run: pipeline.Run) -> None:
    req = run.load("requirements")
    st.header("2 · Check the requirements")
    st.write("Step 1 read these from the brief. Correct anything wrong or missing: the rest of "
             "the assessment is judged against the **must-haves**.")

    if req.get("open_questions"):
        st.info("**Open questions from the brief** — answer them in the fields below if you can:\n\n"
                + "\n".join(f"- {q}" for q in req["open_questions"]))

    need = st.text_input("The need in one sentence", req.get("need_summary") or "")
    must = items_editor("Must-haves (each one short and testable)", req.get("must_haves", []), f"{run.dir.name}-must")
    nice = items_editor("Nice-to-haves", req.get("nice_to_haves", []), f"{run.dir.name}-nice")

    users = req.get("users") or {}
    c1, c2, c3 = st.columns(3)
    with c1:
        editors = optional_int("Editors (licensed users who change things)", users.get("editors"), f"{run.dir.name}-editors")
    with c2:
        viewers = optional_int("Viewers (licensed, read only)", users.get("viewers"), f"{run.dir.name}-viewers")
    with c3:
        external = optional_int("External participants (not licensed)", users.get("external_participants"), f"{run.dir.name}-external")

    con = req.get("constraints") or {}
    c1, c2 = st.columns(2)
    with c1:
        integrations = st.text_area("Systems it must connect to (one per line)", "\n".join(con.get("integrations", [])))
        deadline = st.text_input("Deadline", con.get("deadline") or "")
    with c2:
        compliance = st.text_area("Data and compliance rules (one per line)", "\n".join(con.get("data_and_compliance", [])))
        budget = st.text_input("Budget per year", con.get("budget_per_year") or "")

    st.header("3 · Build estimate")
    st.write("How many person-days would your team need to build it, excluding integrations "
             "(those are costed per system)? Leave blank if you have no estimate: the build "
             "option's cost then shows as *unknown*.")
    est = pipeline.load_estimates(run)
    build = est.get("build") or {}
    c1, c2, _ = st.columns(3)
    with c1:
        days_low = optional_int("Build days — low", build.get("days_low"), f"{run.dir.name}-days_low")
    with c2:
        days_high = optional_int("Build days — high", build.get("days_high"), f"{run.dir.name}-days_high")

    show_error()
    if st.button("Confirm and run the assessment", type="primary"):
        if days_low is not None and days_high is not None and days_low > days_high:
            st.session_state["error"] = "Build days: low is more than high."
            st.rerun()
        req.update({
            "need_summary": need, "must_haves": must, "nice_to_haves": nice,
            "users": {**users, "editors": editors, "viewers": viewers, "external_participants": external},
            "constraints": {**con, "integrations": lines_to_list(integrations), "deadline": deadline or None,
                            "data_and_compliance": lines_to_list(compliance), "budget_per_year": budget or None},
        })
        try:
            pipeline.save_requirements(run, req)
        except ValueError as e:
            st.session_state["error"] = str(e)
            st.rerun()
        set_build_days(run, days_low, days_high)
        run_assessment(run)


def set_build_days(run: pipeline.Run, low: int | None, high: int | None) -> None:
    est = pipeline.load_estimates(run)
    if low is None and high is None:
        est.pop("build", None)
    else:
        est["build"] = {"days_low": low if low is not None else high,
                        "days_high": high if high is not None else low}
    pipeline.save_estimates(run, est)


def run_assessment(run: pipeline.Run, recost_only: bool = False) -> None:
    title = "Recalculating cost, scores and paper..." if recost_only else "Running the assessment (steps 2–6)..."
    with st.status(title, expanded=True) as status:
        try:
            if recost_only:
                pipeline.recost(run, progress=st.write)
            else:
                pipeline.assess(run, progress=st.write)
        except Exception as e:  # keep the run folder; the person can retry from the screen
            status.update(label="The assessment stopped", state="error")
            st.session_state["error"] = f"The assessment stopped: {e}"
            st.rerun()
        status.update(label="Done", state="complete")
    st.session_state.pop("error", None)
    st.rerun()


# ---------------------------------------------------------------------------
# Stage 4 - results
# ---------------------------------------------------------------------------

def scorecard_frame(score: dict) -> pd.DataFrame:
    options = sorted(score["options"], key=lambda o: -o["total"])
    rows = {}
    for o in options:
        for p in o["scorecard"]:
            rows.setdefault(p["label"], {"Weight": f"{p['weight_share']:.0%}"})[o["name"]] = p["score"]
    df = pd.DataFrame.from_dict(rows, orient="index")
    total = {"Weight": ""} | {o["name"]: f"{o['total']:.2f}" for o in options}
    eligible = {"Weight": ""} | {o["name"]: "yes" if o["eligible"] else "no" for o in options}
    frame = pd.concat([df, pd.DataFrame([total, eligible], index=["Weighted total (out of 5)", "Can be recommended"])])
    return frame.astype(str)   # scores, totals and yes/no share a column


def cost_frame(cost: dict) -> pd.DataFrame:
    cur = cost["currency"]
    return pd.DataFrame([{
        "Option": o["name"], "Kind": o["kind"],
        "5-year cost (present value)": money_range(o["total_pv"], cur),
        "5-year cost (nominal)": money_range(o["total_nominal"], cur),
        "Price confidence": o["price_confidence"],
        "Missing figures": "; ".join(o["missing"]) or "—",
    } for o in cost["options"]])


def run_cost_frame(run: pipeline.Run) -> pd.DataFrame:
    rows = [{"Step": s["label"], "Input tokens": s["input_tokens"], "Output tokens": s["output_tokens"],
             "Web searches": s["web_searches"], "Cost": money_usd(s["cost_usd"]) if s.get("model") else "no AI",
             "Note": s.get("note", "")} for s in sorted(run.log["steps"], key=lambda s: s["label"])]
    t = run.log["totals"]
    rows.append({"Step": "Total", "Input tokens": t["input_tokens"], "Output tokens": t["output_tokens"],
                 "Web searches": t["web_searches"], "Cost": money_usd(t["cost_usd"]), "Note": ""})
    return pd.DataFrame(rows)


def results_stage(run: pipeline.Run) -> None:
    score, cost, paper = run.load("score"), run.load("cost"), run.paper()
    rec = score["recommendation"]
    st.header(run.log["brief"].replace("_", " ").capitalize())
    if rec:
        close = f" — close call with **{rec['runner_up']['name']}**" if rec.get("close_call") else ""
        st.success(f"**Recommended: {rec['name']}** ({rec['kind']}), {rec['total']} out of 5{close}")
    else:
        st.warning(f"No recommendation: {score['no_recommendation_reason']}")

    t = run.log["totals"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Run cost", money_usd(t["cost_usd"]))
    c2.metric("Tokens (in / out)", f"{t['input_tokens']:,} / {t['output_tokens']:,}")
    c3.metric("Web searches", t["web_searches"])

    tabs = st.tabs(["Decision paper", "Scorecard", "Five-year cost", "Run cost", "Requirements"])
    with tabs[0]:
        st.download_button("Download the paper (Markdown)", paper, file_name=f"{run.brief}.paper.md")
        st.markdown(paper)
    with tabs[1]:
        st.dataframe(scorecard_frame(score), width="stretch")
        st.caption("Scores 1 (poor) to 5 (best). Open an option to see the reason for each score.")
        for o in sorted(score["options"], key=lambda o: -o["total"]):
            with st.expander(f"{o['name']} ({o['kind']}) — {o['total']}"):
                if not o["eligible"]:
                    st.write(f"**Cannot be recommended:** {o['ineligible_reason']}")
                for p in o["scorecard"]:
                    src = f" [source]({p['source_url']})" if p.get("source_url") else ""
                    st.markdown(f"- **{p['label']}: {p['score']}** — {p['reason']}{src}")
    with tabs[2]:
        if cost:
            st.dataframe(cost_frame(cost), width="stretch", hide_index=True)
            st.caption(f"All figures in {cost['currency']}. Rates and assumptions: config/rates.yaml.")
        recost_form(run)
    with tabs[3]:
        st.dataframe(run_cost_frame(run), width="stretch", hide_index=True)
        st.caption(f"Saved in `{run.dir}`")
    with tabs[4]:
        req = run.load("requirements")
        st.write(req.get("need_summary", ""))
        st.markdown("**Must-haves**\n\n" + "\n".join(f"- {m['id']}: {m['text']}" for m in req["must_haves"]))


def recost_form(run: pipeline.Run) -> None:
    st.subheader("Change the build estimate")
    st.write("Recalculates cost, scores and the paper without a new market scan (one small model call for the paper).")
    build = pipeline.load_estimates(run).get("build") or {}
    with st.form("recost"):
        c1, c2, _ = st.columns(3)
        with c1:
            low = optional_int("Build days — low", build.get("days_low"), f"{run.dir.name}-re_low")
        with c2:
            high = optional_int("Build days — high", build.get("days_high"), f"{run.dir.name}-re_high")
        submitted = st.form_submit_button("Recalculate")
    if submitted:
        if low is not None and high is not None and low > high:
            st.error("Build days: low is more than high.")
            return
        set_build_days(run, low, high)
        run_assessment(run, recost_only=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    sidebar()
    run = current_run()
    if run is None:
        brief_stage()
    elif run.log["status"] == "done" and run.load("score") and run.paper():
        show_error()
        results_stage(run)
    elif run.log["status"] == "running":
        st.header("This run did not finish")
        show_error()
        st.write("Its requirements are saved. Run steps 2–6 again, or go back and change the requirements.")
        c1, c2 = st.columns(2)
        if c1.button("Run the assessment again", type="primary"):
            run_assessment(run)
        if c2.button("Back to the requirements"):
            run.log["status"] = "requirements"
            run.write_log()
            st.rerun()
    else:
        confirm_stage(run)


main()
