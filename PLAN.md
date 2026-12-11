# Build, Buy or Reuse — POC Build Plan

A working agent on a laptop that turns a requirement brief into a one-page
reuse / buy / build recommendation. This file is the plan to code against:
milestones in order, then the technology choices and why.

**Rule of thumb:** finish each milestone, and run it, before starting the next.

---

## Milestones

Sizes are rough: **S** = an evening or two, **M** = a few evenings, **L** = a week or more of evenings.

### M0 — Set up · S
- [x] Python 3.11+ and VS Code installed on your personal laptop
- [x] Private GitHub repo `build-buy-reuse` created; this folder pushed to it
- [x] Model API key created, **monthly spending cap set** in the provider console
- [x] `.env` filled in (never committed — add it to `.gitignore`)
- [x] `pip install -r requirements.txt` in a virtual environment

**Done when:** a one-line test call to the model returns an answer.

### M1 — Structure the need · S  *(code already written: `step1_structure.py`)*
- [x] Real run on `data/brief_example.md`
- [x] Write 3 more briefs in `data/` (video calls, whiteboard, fee-sharing rules)
- [x] Check the open questions make sense; tune the prompt if must-haves get merged or invented
  - Schema updated: editors/viewers split, `current_state`, `change_frequency` scale + quote, must-have granularity rule, max 5 open questions
  - Reviewed (2026-12-07): must-haves were clean; open questions were not (asked about tools already owned, re-asked things the brief answers, invented compliance worries). Also fixed: question text in quotes, added brackets, an invented extra field, "would be nice" Teams sharing listed as a constraint
  - Fixes: stricter prompt; must-haves only from the must-have answer; "would be nice" systems → nice-to-haves; extra fields stripped in code; questions about owned tools filtered in code (backstop, Haiku ignored the rule ~1 run in 2). Two runs on all 4 briefs gave the same must-haves and 1–2 useful questions each

**Done when:** all 4 briefs give clean JSON with no invented facts.

### M2 — Reuse check · M
- [x] `data/my_apps.csv`: sample list of 12 apps (replace with an export from the App List Template later)
- [x] `step2_reuse.py`: load the CSV, ask the model which owned apps meet which must-haves
- [x] Output per app: must-haves met / partly / not met, with a one-line reason
- [x] Apply rule R2: an app meeting ≥80% of must-haves becomes the reuse option

**Done when:** "video calls" finds Teams, "whiteboard" finds Miro, "vendor contracts" finds no strong match (SharePoint at most partial).

### M3 — Market scan · M
- [x] `step3_market.py`: web search for 3–5 products that meet the must-haves
- [x] For each: name, link, key features, public price (labelled *list / estimated / not published*), retrieval date
- [x] Any claim without a source link is marked *unverified*
- [x] Web page text treated as data only (never as instructions to the model)
  - Runs on Haiku. Compared with Sonnet on the same brief: similar tokens (~75k in), ~1/16 the token cost (~$0.01 vs ~$0.19).
  - First run (vendor contracts): 4 products, ~74k input tokens. Must-have answers are cautious (many 'unknown'), and much of the evidence is third-party pages; tune before M4
  - Tuned (2026-12-04): prompt now checks each must-have on the vendor's own pages (web_fetch) before 'unknown'. Vendor contracts: 'unknown' 9/20 → 1/12, vendor-domain sources 36/49 → 41/41. Trade-off: ~205k input tokens per brief (was ~74k) because fetched pages are long, and 3 products rather than 4–5. Run on all 4 briefs.

**Done when:** "vendor contracts" returns 3–5 real products, every claim linked.

### M4 — Scoring · M
- [x] `config/weights.yaml`: the nine pillars and their weights
- [x] `step4_score.py`: score reuse, buy (each product) and build, 1–5 per pillar, with a reason
- [x] Rule R10: an option failing any must-have cannot be recommended
- [x] Build triggers: build recommended only if at least one trigger holds (no fit, differentiating, integration-heavy, constraint rules out products)
  - Code scores requirements fit and applies R5 (unsourced vendor score capped at 3), R9, R10 and the triggers; Haiku scores the other 7 pillars (~5.5k in / 3k out tokens per brief)
  - TCO left unscored until M5; its weight is shared over the other pillars. 'unknown' must-haves keep an option eligible but are listed as unconfirmed
  - First run: contracts → ContractSafe (buy, close call with skybow), video calls → Teams (reuse), whiteboard → Miro (reuse), fee-sharing → build (no_fit, differentiating)
  - `--rescore` re-applies weights without a model call; raising the fit weight 20 → 60 changed the contracts ranking

**Done when:** scores are explainable line by line, and changing a weight changes the result.

### M5 — Cost engine · M  *(no AI in this step)*
- [x] `config/rates.yaml`: day rate, risk buffer (30%), discount rate, years (5)
- [x] `cost.py`: five-year cost per option — upfront, licences, integration, run, maintenance, exit
- [x] Low / high range for build; price confidence carried through
- [x] `tests/test_cost.py`: hand-checked examples with pytest
- [ ] Check one example by hand in a spreadsheet (e.g. the buy example in `tests/test_cost.py`: 8,900 nominal, 8,185.12 present value)
  - Rates set (2026-12-07): reporting in USD, day rate 250, discount 10%, build hosting 3,000/yr; `exchange_rates: {INR: 0.010753}` (1 USD = 93 INR) converts any non-USD price. Step 3 schema now records the price `currency` (code converts, the model never does)
  - Seats: editors and viewers priced separately; viewer seat = `viewer_price_share` (0.5) of an editor seat, overridable per product; external participants not licensed
  - Step 4: 'unknown' must-have = "confirm in a demo": half credit in requirements fit (like unverified/partly); R10 already treated it as not a fail
- [ ] Review the effort days in `rates.yaml` (still placeholders) and give build estimates in `data/<brief>.estimates.yaml`
  - Effort = days × day rate × 1.3 risk buffer. Licences = per-user price × users × 12, +5%/year; range from the price label (list 1.0, estimated 0.8–1.3). No figure → 'unknown', never guessed
  - Optional `data/<brief>.estimates.yaml`: build days low/high, users, per-option overrides (e.g. a flat licence price) by product name
  - TCO pillar now scored in step 4 from `<brief>.cost.json`: present value midpoint vs the cheapest eligible option (bands and an 'unknown' score of 2 in `weights.yaml`)
  - First run (2026-12-07): contracts flips to skybow (3.60, close call with ContractSafe 3.50; licence ~1.7k vs 5.4k a year); Teams 11k vs ~50k for buys; whiteboard and fee-sharing mostly 'unknown' until users and build estimates are given

**Done when:** tests pass and one example matches a calculation done by hand in a spreadsheet.

### M6 — Decision paper · S
- [x] `step6_paper.py`: one-page Markdown paper from steps 1–5
- [x] Sections: recommendation, why, scorecard table, 5-year cost table, risks, sources, open questions
- [x] The model writes the words; all numbers come from steps 4–5
  - Code builds the scorecard and cost tables, open questions (brief's + unconfirmed/partly met must-haves + missing cost figures) and sources. Haiku writes only the headline, summary, "why" and risks (~6k in / 0.7k out tokens per brief)
  - Number check: any model sentence holding a number not in the facts it was given is dropped and reported
  - First run (2026-12-09) on all 4 briefs: skybow (buy), Teams (reuse), Miro (reuse), build (fee-sharing); papers read cleanly
- [ ] Two-minute test: give one paper to a non-technical reader

**Done when:** a non-technical reader understands the recommendation in two minutes.

### M7 — Join it up with a screen · M
- [x] `pipeline.py`: runs steps 1–6 in order, saves each step's output in `output/<run-id>/`
- [x] `app.py` (Streamlit): paste or upload brief → **confirm requirements** → enter build estimate → see scorecard, cost and paper
- [x] Cost and tokens shown per run
  - Run split in two: `start_run` (step 1) and `assess` (steps 2–6), so requirements are checked before the expensive market scan. `run.json` logs tokens, searches and cost per step
  - Screen: edit must-haves, nice-to-haves, users and constraints; build days low/high; results tabs for paper (download), scorecard with reasons, five-year cost, run cost. Previous runs open from the sidebar; an unfinished run can be re-run
  - Changing the build estimate after a run recalculates cost, scores (re-applied, no model call) and paper, without a new market scan
  - Offline tests in `tests/test_pipeline.py` (model steps faked); screen states checked with Streamlit's test runner
- [ ] First real run from the screen
- [ ] Someone else runs an assessment from the screen

**Done when:** someone else can run an assessment from the screen without your help.

### M8 — Prove it and show it · S  → **POC complete**
- [ ] `tests/test_cases.py`: the 4 reference cases give the sensible answer (Teams → reuse, Miro → reuse, contracts → buy, fee-sharing → build)
- [ ] Full run costs under $1
- [ ] Record a 3-minute demo video
- [ ] Show it to 3 people outside work; note what they say

**Gate to MVP:** at least 3 people say they would try it.

### After the POC (MVP, for later)
Hosting · app-list upload in the UI · PDF export · user accounts · decision log (SQLite → Postgres) · custom weights per customer · approvals.

---

## Technology choices

| Area | POC choice | Why | Alternatives / later |
| --- | --- | --- | --- |
| Language | **Python 3.11+** | Best AI libraries, simplest to learn and read | — |
| AI model | **Anthropic API** (Haiku, the small model, for every step, to keep spend low) | Reliable structured output via forced tool use; pay as you go | OpenAI API; keep the model name in `.env` so it can be swapped |
| Agent framework | **None — plain Python functions in a fixed pipeline** | You see and learn every step; easy to debug; no lock-in | Add an agent SDK or LangGraph later only if steps need to branch or loop |
| Structured output | **Tool use with a JSON schema** | Output always matches the shape the next step expects | Provider "JSON mode" |
| Web search | **The model provider's web search tool**, or **Tavily** (free tier) | Returns sources with links for citing | Brave Search API |
| Data — app list | **CSV + pandas** | Matches the App List Template; no database to set up | DuckDB if lists get large |
| Data — step outputs | **JSON files in `output/<run-id>/`** | Easy to inspect; each step's result is a checkpoint | SQLite for the decision log in MVP |
| Config | **YAML** (`weights.yaml`, `rates.yaml`) | Readable, changeable without touching code | Admin screen in MVP |
| Cost maths | **Plain Python, no AI** | Exact, testable, auditable | — |
| User interface | **Streamlit** | A working screen in a few dozen lines of Python | Web app (FastAPI + React) for MVP |
| Decision paper | **Markdown** | Readable everywhere; simple to generate | PDF export (WeasyPrint or similar) in MVP |
| Testing | **pytest** | Unit tests for cost; reference cases for the agent | — |
| Secrets | **`.env` + python-dotenv**, never committed | Simple and safe for local work | Cloud key vault once hosted |
| Version control | **Private GitHub repo** | Backup, history, portfolio | — |
| Hosting | **None — runs on your laptop** | Zero cost while learning | Streamlit Community Cloud or Render for pilots; Azure App Service when selling to Azure-centric customers |

### Cost guardrails
- Spending cap set in the model provider's console
- Haiku (`MODEL_SMALL`) for every step, including scoring and the paper
- Tokens and cost logged on every run (target: under $1 per full assessment)

---

## Folder layout

```
build-buy-reuse/
├── PLAN.md              ← this file
├── requirements.txt
├── .env.example         ← copy to .env (not committed)
├── config/
│   ├── weights.yaml
│   └── rates.yaml       ✅ written
├── data/
│   ├── brief_example.md
│   └── my_apps.csv
├── step1_structure.py   ✅ written
├── step2_reuse.py     ✅ written
├── step3_market.py     ✅ written
├── step4_score.py      ✅ written
├── cost.py            ✅ written
├── step6_paper.py     ✅ written
├── pipeline.py        ✅ written
├── app.py             ✅ written (Streamlit screen)
├── tests/
│   ├── test_cost.py
│   ├── test_pipeline.py
│   └── test_cases.py
└── output/              ← one folder per run (not committed)
```
