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

## Tests (offline, free)

    pytest
