"""
Build, Buy or Reuse - POC
Step 1: Structure the need

What it does
------------
Reads a requirement brief (plain text / markdown, filled in from the
Requirement Brief Template) and asks the AI model to turn it into
structured requirements: must-haves, nice-to-haves and constraints.

What you learn here
-------------------
1. Calling a model API from Python.
2. Getting STRUCTURED output reliably: we give the model a "tool" with a
   JSON schema and force it to use that tool. The model's answer then
   arrives as JSON that matches our schema, not as free text.

How to run
----------
    pip install -r requirements.txt
    copy .env.example to .env and put your API key in it
    python step1_structure.py data/brief_example.md

No API key yet? See what the output looks like:
    python step1_structure.py data/brief_example.md --dry-run
"""

import json
import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 1. The shape we want back. This is the contract between step 1 and every
#    later step (reuse check, market scan, scoring), so keep it stable.
# ---------------------------------------------------------------------------
REQUIREMENTS_SCHEMA = {
    "type": "object",
    "properties": {
        "need_summary": {
            "type": "string",
            "description": "The need in one plain sentence.",
        },
        "users": {
            "type": "object",
            "properties": {
                "count": {"type": ["integer", "null"], "description": "Total number of users, if stated."},
                "description": {"type": "string", "description": "Who the users are."},
            },
            "required": ["count", "description"],
        },
        "must_haves": {
            "type": "array",
            "description": "Things it MUST do. One capability per item, short and testable.",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "M1, M2, ..."},
                    "text": {"type": "string"},
                },
                "required": ["id", "text"],
            },
        },
        "nice_to_haves": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "N1, N2, ..."},
                    "text": {"type": "string"},
                },
                "required": ["id", "text"],
            },
        },
        "constraints": {
            "type": "object",
            "properties": {
                "deadline": {"type": ["string", "null"]},
                "budget_per_year": {"type": ["string", "null"]},
                "integrations": {"type": "array", "items": {"type": "string"}},
                "data_and_compliance": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["deadline", "budget_per_year", "integrations", "data_and_compliance"],
        },
        "differentiation_score": {
            "type": ["integer", "null"],
            "description": "1 = everyone has it, 5 = it is what makes us different. Only as stated by the user; null if not stated.",
        },
        "change_frequency": {
            "type": ["string", "null"],
            "description": "rarely / yearly / monthly, as stated; null if not stated.",
        },
        "team_capability": {
            "type": ["string", "null"],
            "description": "What the brief says about the team's ability and capacity to build or run it.",
        },
        "open_questions": {
            "type": "array",
            "description": "Gaps or ambiguities the assessor should resolve before research starts.",
            "items": {"type": "string"},
        },
    },
    "required": [
        "need_summary", "users", "must_haves", "nice_to_haves", "constraints",
        "differentiation_score", "change_frequency", "team_capability", "open_questions",
    ],
}

# ---------------------------------------------------------------------------
# 2. The instructions. Short, specific, and they forbid inventing facts.
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """You are a business analyst preparing a technology requirement for a
build, buy or reuse assessment.

Rules:
- Use only what the brief says. Never invent numbers, dates, budgets or systems.
- If something is missing or unclear, leave the field null or empty and add a
  short question to open_questions.
- Write each must-have as one testable capability (split combined ones).
- Keep the user's own words where they are clear.
- Do not recommend a solution. That happens in later steps."""


def structure_need(brief_text: str) -> dict:
    """Send the brief to the model and return the structured requirements."""
    from anthropic import Anthropic  # imported here so --dry-run works without the package
    from dotenv import load_dotenv

    load_dotenv()
    client = Anthropic()  # reads ANTHROPIC_API_KEY from the environment / .env
    model = os.getenv("BBR_MODEL", "claude-haiku-5-5")  # a small, low-cost model is enough here

    response = client.messages.create(
        model=model,
        max_tokens=2000,
        system=SYSTEM_PROMPT,
        # The trick for structured output: one tool, and we force the model to call it.
        tools=[{
            "name": "save_requirements",
            "description": "Save the structured requirements extracted from the brief.",
            "input_schema": REQUIREMENTS_SCHEMA,
        }],
        tool_choice={"type": "tool", "name": "save_requirements"},
        messages=[{"role": "user", "content": f"Here is the requirement brief:\n\n{brief_text}"}],
    )

    # The answer is in the tool_use block; its .input is already a Python dict.
    for block in response.content:
        if block.type == "tool_use":
            usage = response.usage
            print(f"[tokens in: {usage.input_tokens}, out: {usage.output_tokens}]", file=sys.stderr)
            return block.input
    raise RuntimeError("The model did not return structured requirements.")


def example_output() -> dict:
    """What a real run returns for data/brief_example.md, so you can see it without an API key."""
    return {
        "need_summary": "A tool to store and track vendor contracts and renewals.",
        "users": {"count": 48, "description": "Procurement team of 8, plus 40 managers who view contracts."},
        "must_haves": [
            {"id": "M1", "text": "Store all contracts in one central place"},
            {"id": "M2", "text": "Send renewal alerts 90 days before expiry"},
            {"id": "M3", "text": "Search contracts by vendor"},
            {"id": "M4", "text": "Control access to contracts by department"},
        ],
        "nice_to_haves": [
            {"id": "N1", "text": "E-signature"},
            {"id": "N2", "text": "Spend reports"},
            {"id": "N3", "text": "AI summary of contract terms"},
        ],
        "constraints": {
            "deadline": "Within 3 months",
            "budget_per_year": None,
            "integrations": ["Microsoft 365 sign-in", "SharePoint", "Finance system (for spend)"],
            "data_and_compliance": ["Confidential commercial contracts", "Data must stay in India"],
        },
        "differentiation_score": 2,
        "change_frequency": "rarely",
        "team_capability": "Small IT team with no spare capacity this year.",
        "open_questions": [
            "What is the annual budget? The brief leaves it blank.",
            "Which finance system needs to connect for spend data?",
        ],
    }


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python step1_structure.py <brief file> [--dry-run]")
        sys.exit(1)

    brief_path = Path(sys.argv[1])
    brief_text = brief_path.read_text(encoding="utf-8")
    dry_run = "--dry-run" in sys.argv

    result = example_output() if dry_run else structure_need(brief_text)

    # Save for step 2 (reuse check) to pick up.
    out_path = Path("output") / f"{brief_path.stem}.requirements.json"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"\nSaved to {out_path}", file=sys.stderr)
    if result["open_questions"]:
        print("\nConfirm these before moving to step 2:", file=sys.stderr)
        for q in result["open_questions"]:
            print(f"  - {q}", file=sys.stderr)


if __name__ == "__main__":
    main()
