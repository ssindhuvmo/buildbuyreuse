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
