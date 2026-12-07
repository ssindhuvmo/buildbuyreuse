"""Offline test for step 1: uses a fake model response, so it costs nothing."""

from types import SimpleNamespace

import step1_structure as step1


class FakeClient:
    def __init__(self, tool_input):
        self._tool_input = tool_input
        self.messages = self
        self.last_call = None

    def create(self, **kwargs):
        self.last_call = kwargs
        return SimpleNamespace(
            content=[SimpleNamespace(type="tool_use", input=self._tool_input)],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=400),
        )


def _fake_output():
    return {
        "need_summary": "A tool to store and track vendor contracts and renewals.",
        "users": {"editors": 8, "viewers": 40, "external_participants": None,
                  "description": "Procurement team of 8, plus 40 managers who view contracts."},
        "must_haves": [{"id": "X", "text": " Central contract store "}, {"id": "Y", "text": "Renewal alerts"}],
        "nice_to_haves": [{"id": "Z", "text": "E-signature"}],
        "constraints": {"deadline": "Within 3 months", "budget_per_year": None,
                        "integrations": [], "data_and_compliance": []},
        "differentiation_score": 2,
        "change_frequency": "rarely",
        "change_frequency_quote": "Rarely.",
        "team_capability": "Small IT team, no spare capacity this year.",
        "current_state": "Using a shared spreadsheet today; renewals get missed.",
        "open_questions": [f"Q{i}" for i in range(7)],
    }


def test_post_processing_in_code():
    client = FakeClient(_fake_output())
    req, usage = step1.structure_brief("any brief", client)

    assert [m["id"] for m in req["must_haves"]] == ["M1", "M2"]
    assert req["must_haves"][0]["text"] == "Central contract store"
    assert req["nice_to_haves"][0]["id"] == "N1"
    assert len(req["open_questions"]) == 5
    assert req["total_users"] == 48
    assert usage["input_tokens"] == 1000


def test_drops_fields_not_in_schema():
    output = _fake_output()
    output["change_frequency_quote_placeholder"] = "n/a"
    req, _ = step1.structure_brief("any brief", FakeClient(output))
    assert "change_frequency_quote_placeholder" not in req


def test_drops_questions_about_existing_tools():
    questions = [
        "Does the company's existing Microsoft 365 subscription include a video-call tool?",
        "Which Miro plan or licences, if any, are already held by the teams using it?",
        "Which existing products does the company already pay for?",
        "How many people will take part in workshops?",
        "Do placement agent fees follow the same rule types as co-investor splits?",
    ]
    assert step1._clean_questions(questions) == questions[3:]


def test_forces_the_tool_and_wraps_brief():
    client = FakeClient(_fake_output())
    step1.structure_brief("my brief text", client)
    call = client.last_call
    assert call["tool_choice"] == {"type": "tool", "name": "record_requirements"}
    assert "<brief>\nmy brief text\n</brief>" in call["messages"][0]["content"]


def test_total_users_none_when_not_stated():
    assert step1.total_users({"users": {"editors": None, "viewers": None}}) is None
