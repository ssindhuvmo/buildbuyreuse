# Build, Buy or Reuse

Turns a requirement brief into a one-page reuse / buy / build recommendation.
See PLAN.md for the milestones.

## Set up (once)

    python -m venv .venv
    .venv\Scripts\activate          # Windows
    source .venv/bin/activate       # Mac / Linux
    pip install -r requirements.txt
    copy .env.example .env          # Windows  (Mac / Linux: cp .env.example .env)

Then open .env and paste your API key.

## Run step 1

    python step1_structure.py data/brief_example.md

Writes data/brief_example.requirements.json and prints tokens and cost.
Run all briefs at once:

    python step1_structure.py data/*.md         # Mac / Linux
    python step1_structure.py data\brief_example.md data\brief_video_calls.md data\brief_whiteboard.md data\brief_fee_sharing.md   # Windows

## Run step 2 (reuse check)

Needs step 1's output and data/my_apps.csv.

    python step2_reuse.py output\brief_example.requirements.json output\brief_video_calls.requirements.json output\brief_whiteboard.requirements.json output\brief_fee_sharing.requirements.json

Writes output/<brief>.reuse.json and prints the reuse option (rule R2: at least 80% of must-haves met).
Use another app list with --apps path\to\apps.csv.

## Run step 3 (market scan)

Needs step 1's output. Uses MODEL_SMALL (Haiku) plus web search.
If step 2's <brief>.reuse.json exists, apps you already own are left out.

    python step3_market.py output\brief_example.requirements.json

Writes output/<brief>.market.json: 3-5 products, each claim with a source link. Claims whose link
was not among the pages the search returned are marked unverified, and a "list" price without a
matching source is downgraded to "estimated".

## Run the cost engine (step 5, no AI)

Needs step 1's output; uses step 2's reuse.json and step 3's market.json if they exist.
Rates and assumptions are in config/rates.yaml. Your own figures (build estimate in days,
number of users, a price you know) go in data/<brief>.estimates.yaml; see
data/brief_example.estimates.yaml.

    python cost.py output\brief_example.requirements.json

Writes output/<brief>.cost.json: the five-year cost of each option, line by line (upfront,
integration, licences, run, maintenance, exit), low and high, nominal and present value. A
cost with no figure (unpublished price, no build estimate) stays unknown and is listed as missing.
Run it before step 4, or re-run step 4 with --rescore afterwards.

## Run step 4 (scoring)

Needs step 1's output; uses step 2's reuse.json, step 3's market.json and the cost engine's
cost.json if they exist.
Weights and pillars are in config/weights.yaml.

    python step4_score.py output\brief_example.requirements.json

Writes output/<brief>.score.json: every option (reuse, each product, build) scored 1-5 on the
nine pillars, with a reason per score, the weighted total and the recommendation. Code scores
requirements fit and applies the rules (R5 cap at 3 for unsourced vendor claims, R10 no
recommendation if a must-have fails, build only if a build trigger holds). Total cost of
ownership is scored from cost.json against the cheapest eligible option (bands in
config/weights.yaml); without cost.json its weight is shared over the other pillars.

After changing a weight, re-apply it without a new model call:

    python step4_score.py output\brief_example.requirements.json --rescore

## Run step 6 (decision paper)

Needs step 1's output and step 4's score.json; uses cost.json and market.json if they exist.

    python step6_paper.py output\brief_example.requirements.json

Writes output/<brief>.paper.md: a one-page paper with the recommendation, why, scorecard,
five-year cost, risks, open questions and sources. Code builds every table and figure; the
model writes only the words, and any sentence with a number not taken from steps 4-5 is dropped.

## Run the whole assessment

From the screen (paste or upload a brief, check the requirements, give a build estimate, see
the paper, scorecard, cost and what the run cost):

    streamlit run app.py

Or from the command line, steps 1-6 in one go (uses data/<brief>.estimates.yaml if it exists):

    python pipeline.py data\brief_example.md

Each run is saved in its own folder, output/<run-id>/ (date, time and brief name): the brief,
every step's output, the estimates used and run.json with tokens and cost per step. Previous
runs can be opened again from the screen's sidebar. After a run, the build estimate can be
changed on the "Five-year cost" tab: cost, scores and paper are recalculated without a new
market scan.

## Tests (offline, free)

    pytest
