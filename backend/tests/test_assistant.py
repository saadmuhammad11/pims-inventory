"""ANA, the assistant: a fake model scripts the steps; the tools and guards are real."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ai import get_chat_model
from app.ai.base import ProviderError
from app.core.config import Settings
from tests.test_reporting import hvac, icu, med, register  # noqa: F401 (fixtures)


class FakeChat:
    """Replies with the scripted steps in order and records what it was sent."""

    model = "fake"

    def __init__(self, *steps: dict[str, Any] | Exception) -> None:
        self.steps = list(steps)
        self.seen: list[list[dict[str, str]]] = []

    def complete(self, messages, *, json_schema, timeout) -> str:
        self.seen.append([dict(m) for m in messages])
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return json.dumps(step)

    def stream(self, messages, *, json_schema, timeout):
        text = self.complete(messages, json_schema=json_schema, timeout=timeout)
        for start in range(0, len(text), 7):  # arrives a few characters at a time
            yield text[start : start + 7]


def call(tool: str, **args: Any) -> dict[str, Any]:
    return {"tool": tool, "args": args, "answer": ""}


def say(text: str) -> dict[str, Any]:
    return {"tool": "answer", "args": {}, "answer": text}


@pytest.fixture
def use_model(client: TestClient):
    def install(*steps: dict[str, Any] | Exception) -> FakeChat:
        fake = FakeChat(*steps)
        client.app.dependency_overrides[get_chat_model] = lambda: fake
        return fake

    return install


def ask(client: TestClient, headers: dict, text: str, expect: int = 200, **extra: Any) -> dict:
    body = {"messages": [{"role": "user", "content": text}], **extra}
    response = client.post("/api/v1/assistant/chat", json=body, headers=headers)
    assert response.status_code == expect, response.text
    return response.json()


def tool_result(fake: FakeChat, step: int = 1) -> dict[str, Any]:
    """What the model was shown after its first tool call."""
    content = fake.seen[step][-1]["content"]
    return json.loads(content.split("\n", 1)[1].split("\n\nREMINDER", 1)[0])


def test_assistant_needs_a_token_and_reports_when_it_is_off(client, staff_headers):
    assert client.get("/api/v1/assistant").status_code == 401
    assert client.post("/api/v1/assistant/chat", json={}).status_code == 401
    info = client.get("/api/v1/assistant", headers=staff_headers).json()
    assert info["enabled"] is False and info["name"] == "ANA" and info["starters"]
    assert ask(client, staff_headers, "hello", expect=503)["detail"]


def test_answers_from_the_inventory_with_sources(client, admin_headers, use_model, med, icu):
    item = register(client, admin_headers, med, icu, manufacturer="Hamilton")
    register(client, admin_headers, med, icu, name="Infusion pump")
    fake = use_model(
        call("search_items", q="ventilator", department="icu"),
        say(f"One ventilator in ICU: {item['asset_id']}."),
    )

    reply = ask(client, admin_headers, "How many ventilators in ICU?")

    assert item["asset_id"] in reply["content"]
    assert reply["sources"] == [
        {"id": item["id"], "asset_id": item["asset_id"], "name": "Ventilator"}
    ]
    result = tool_result(fake)
    assert result["total_matches"] == 1
    assert result["items"][0]["manufacturer"] == "Hamilton"
    assert client.get("/api/v1/assistant", headers=admin_headers).json()["enabled"] is True


def test_unknown_department_lists_the_real_ones(client, admin_headers, use_model, med, icu):
    fake = use_model(call("search_items", department="Radiology"), say("No such department."))
    ask(client, admin_headers, "What is in Radiology?")
    result = tool_result(fake)
    assert "error" in result and any("ICU" in name for name in result["available_departments"])


def test_invented_asset_ids_are_sent_back_then_refused(client, admin_headers, use_model):
    fake = use_model(say("See PIMS-MED-2026-999999."), say("Still PIMS-MED-2026-999999."))
    reply = ask(client, admin_headers, "Any ventilators?")
    assert "PIMS-MED-2026-999999" not in reply["content"]
    assert "do not exist" in fake.seen[1][-1]["content"]


def test_staff_do_not_get_admin_data(
    client, staff_headers, admin_headers, use_model, med, department
):
    register(client, admin_headers, med, department, purchase_cost="5000")
    fake = use_model(call("list_alerts"), call("inventory_summary"), say("Done."))
    ask(client, staff_headers, "Show me the alerts and the repair costs")
    assert "administrators" in tool_result(fake, 1)["error"]
    summary = tool_result(fake, 2)
    assert summary["total_items"] == 1
    assert "repairs_last_12_months" not in summary and "dates_due" not in summary

    fake = use_model(call("inventory_summary"), say("Done."))
    ask(client, admin_headers, "Summary please")
    assert "repairs_last_12_months" in tool_result(fake)


def test_the_item_being_viewed_is_given_to_the_model(client, admin_headers, use_model, med, icu):
    item = register(client, admin_headers, med, icu, serial_number="SN-42")
    fake = use_model(say("It is a ventilator."))
    reply = ask(client, admin_headers, "What is this item?", item_id=item["id"])
    assert "SN-42" in fake.seen[0][0]["content"]
    assert reply["sources"][0]["asset_id"] == item["asset_id"]


def test_model_failures_and_bad_requests(client, admin_headers, use_model):
    use_model(ProviderError("down"))
    assert "try again" in ask(client, admin_headers, "hi", expect=502)["detail"]

    use_model(*[call("list_reference")] * 10)  # never answers
    ask(client, admin_headers, "hi", expect=502)

    use_model(say("hi"))
    body = {"messages": [{"role": "assistant", "content": "hello"}]}
    response = client.post("/api/v1/assistant/chat", json=body, headers=admin_headers)
    assert response.status_code == 422 and response.json()["detail"][0]["type"]


def test_the_chat_model_must_be_local():
    with pytest.raises(ValueError, match="not a local address"):
        Settings(ai_chat_base_url="https://api.example.com/v1")


def test_guides_are_listed_and_readable(client, staff_headers, use_model):
    # A plain how-to question: its guide is handed over with the question, so
    # the answer takes ONE call to the model instead of two.
    fake = use_model(say("### Register an item"))
    ask(client, staff_headers, "How do I add an item?")
    assert len(fake.seen) == 1
    assert "- register-item:" in fake.seen[0][0]["content"]  # the index is in the prompt
    handed = fake.seen[0][-1]["content"]
    assert handed.startswith("TOOL RESULT (read_guide)") and "**Save item**" in handed

    fake = use_model(call("read_guide", topic="nonsense"), say("Not sure."))
    ask(client, staff_headers, "How do I fly?")
    assert "qr-stickers" in tool_result(fake)["available_topics"]


def test_every_knowledge_file_has_a_title_and_summary():
    from app.services import assistant_knowledge as knowledge

    docs = knowledge.documents()
    assert len(docs) >= 10 and "readme" not in {topic.lower() for topic in docs}
    for doc in docs.values():
        assert doc.title and doc.summary, doc.topic
        assert doc.topic == doc.topic.lower() and " " not in doc.topic
        assert len(doc.text) < knowledge.MAX_CHARS, doc.topic


def test_a_repeated_tool_call_does_not_loop(client, staff_headers, use_model):
    again = call("read_guide", topic="repairs")
    fake = use_model(again, again, say("### Log a repair"))
    assert ask(client, staff_headers, "How do I log a repair?")["content"] == "### Log a repair"
    assert "already have the result" in fake.seen[2][-1]["content"]

    # The finished answer beside a repeated call is taken as the answer.
    use_model(again, {**again, "answer": "1. Tap **Log repair**."})
    assert ask(client, staff_headers, "How do I log a repair?")["content"].startswith("1. Tap")


def test_steps_without_a_guide_are_sent_back_then_refused(client, staff_headers, use_model):
    made_up = say("1. Open **Users**.\n2. An email is sent.")
    fake = use_model(
        made_up,
        call("read_guide", topic="manage-users-reset-password"),
        say("1. Open **Users**.\n2. Tap."),
    )
    assert ask(client, staff_headers, "Reset a password?")["content"].startswith("1. Open")
    assert "without reading a guide" in fake.seen[1][-1]["content"]

    use_model(made_up, made_up)
    assert (
        "not sure of the exact steps" in ask(client, staff_headers, "Reset a password?")["content"]
    )


def test_example_asset_ids_from_a_guide_may_be_quoted(client, staff_headers, use_model):
    use_model(call("read_guide", topic="register-item"), say("Ids look like PIMS-MED-2026-000123."))
    assert "PIMS-MED-2026-000123" in ask(client, staff_headers, "What is an asset id?")["content"]


def test_glossary_and_roles_are_always_in_the_prompt(client, staff_headers, use_model):
    fake = use_model(say("**Condemned** - declared unfit for use."))
    ask(client, staff_headers, "What does condemned mean?")
    system = fake.seen[0][0]["content"]
    assert "Declared unfit for use; awaiting disposal" in system and "| Task | Staff |" in system


def stream(client: TestClient, headers: dict, text: str) -> list[dict[str, Any]]:
    body = {"messages": [{"role": "user", "content": text}]}
    response = client.post("/api/v1/assistant/chat/stream", json=body, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in response.text.split("\n\n") if line]


def test_streaming_sends_status_then_the_answer_piece_by_piece(
    client, admin_headers, use_model, med, icu
):
    item = register(client, admin_headers, med, icu)
    text = f'One "ventilator" in ICU:\n\n| Asset ID |\n|---|\n| {item["asset_id"]} |'
    use_model(call("search_items", q="ventilator"), say(text))

    received = stream(client, admin_headers, "Any ventilators?")

    kinds = [event["type"] for event in received]
    assert kinds[0] == "status" and kinds[-1] == "done" and kinds.count("delta") > 3
    assert "".join(e["text"] for e in received if e["type"] == "delta") == text
    assert received[-1]["content"] == text
    assert received[-1]["sources"][0]["asset_id"] == item["asset_id"]


def test_streaming_takes_back_an_answer_that_fails_a_check(client, admin_headers, use_model):
    use_model(say("See PIMS-MED-2026-999999."), say("Nothing matches."))
    received = stream(client, admin_headers, "Any ventilators?")
    kinds = [event["type"] for event in received]
    assert "reset" in kinds and kinds.index("reset") > kinds.index("delta")
    after = received[kinds.index("reset") + 1 :]
    assert "".join(e["text"] for e in after if e["type"] == "delta") == "Nothing matches."


def test_streaming_reports_failures(client, admin_headers, staff_headers, use_model):
    use_model(ProviderError("down"))
    assert stream(client, admin_headers, "hi")[-1]["type"] == "error"
    client.app.dependency_overrides[get_chat_model] = lambda: None
    body = {"messages": [{"role": "user", "content": "hi"}]}
    response = client.post("/api/v1/assistant/chat/stream", json=body, headers=staff_headers)
    assert response.status_code == 503
    assert client.post("/api/v1/assistant/chat/stream", json=body).status_code == 401


def test_an_empty_answer_is_asked_for_again(client, staff_headers, use_model):
    fake = use_model(say(""), say("You're welcome!"))
    assert ask(client, staff_headers, "thanks")["content"] == "You're welcome!"
    assert "was empty" in fake.seen[1][-1]["content"]


def test_search_can_page_through_results(client, admin_headers, use_model, med, icu):
    for number in range(3):
        register(client, admin_headers, med, icu, name=f"Pump {number}")
    fake = use_model(call("search_items", q="pump", limit=2, offset=2), say("**1** more."))
    ask(client, admin_headers, "next")
    page = tool_result(fake)
    assert page["total_matches"] == 3 and page["showing_rows"] == "3-3"
    assert page["more_available"] is False and page["items"][0]["name"] == "Pump 2"


class CutOff(FakeChat):
    """A model whose reply runs out of room before the JSON is closed."""

    def complete(self, messages, *, json_schema, timeout) -> str:
        return super().complete(messages, json_schema=json_schema, timeout=timeout)[:-25]


def test_an_answer_that_runs_out_of_room_is_kept_not_failed(client, admin_headers):
    long_answer = "The inventory has **74** items.\n\n" + "| Row | Items |\n" * 12
    for path in ("chat", "chat/stream"):
        client.app.dependency_overrides[get_chat_model] = lambda: CutOff(say(long_answer))
        body = {"messages": [{"role": "user", "content": "Summary?"}]}
        response = client.post(f"/api/v1/assistant/{path}", json=body, headers=admin_headers)
        assert response.status_code == 200
        assert "cut short" in response.text and "**74**" in response.text
        assert '"error"' not in response.text


def test_summary_is_short_and_details_are_separate_sections(
    client, admin_headers, staff_headers, use_model, med, icu
):
    register(client, admin_headers, med, icu, condition_rating=2)
    fake = use_model(call("inventory_summary"), say("Done."))
    ask(client, admin_headers, "Summary")
    summary = tool_result(fake)
    assert summary["replacement_candidates_total"] == 1 and "most_urgent_items" not in summary
    assert len(json.dumps(summary)) < 2500

    fake = use_model(call("inventory_summary", section="replacement"), say("Done."))
    reply = ask(client, admin_headers, "What should we replace?")
    assert tool_result(fake)["replacement_candidates"]["total"] == 1
    assert reply["sources"][0]["name"] == "Ventilator"

    fake = use_model(call("inventory_summary", section="repairs"), say("Done."))
    ask(client, staff_headers, "Repair costs?")
    assert "administrators" in tool_result(fake)["error"]


def test_asset_ids_of_other_departments_and_deleted_items_count_as_invented(
    db, admin, staff, department
):
    from datetime import UTC, datetime

    from app.models import Category, Department, Item
    from app.models.enums import ItemStatus
    from app.services.assistant import _invented

    elsewhere = Department(name="Stores", code="STO")
    category = Category(name="Pumps", code="PMP")
    db.add_all([elsewhere, category])
    db.flush()

    def item(number: int, owner: Department) -> Item:
        row = Item(
            asset_id=f"PIMS-PMP-2026-{number:06d}",
            name="Pump",
            category_id=category.id,
            department_id=owner.id,
            status=ItemStatus.IN_USE,
            created_by_id=admin.id,
        )
        db.add(row)
        return row

    mine, theirs = item(1, department), item(2, elsewhere)
    db.flush()
    text = f"See {mine.asset_id} and {theirs.asset_id}."
    assert _invented(db, admin, text) == []
    assert _invented(db, staff, text) == [theirs.asset_id]
    # Any capitals: a lower-case id is checked like the real spelling.
    assert _invented(db, staff, text.lower()) == [theirs.asset_id]
    assert _invented(db, admin, "See pims-pmp-2026-999999.") == ["PIMS-PMP-2026-999999"]
    mine.deleted_at = datetime.now(UTC)
    db.flush()
    assert _invented(db, admin, text) == [mine.asset_id]


def test_wild_numbers_from_the_model_are_a_narrower_search_not_an_error(db, admin):
    """The model writes tool arguments: an absurd offset or day count must not
    reach the database or date arithmetic as it is."""
    from app.services import assistant

    run = assistant._Run(db, admin)
    result = assistant._search_items(
        run, {"offset": 10**30, "warranty_expiring_days": 10**30, "condition_max": -5}
    )
    assert "error" not in result and result["showing_rows"] == "none"


def test_a_question_that_is_not_plain_is_left_to_the_model(client, staff_headers, use_model):
    fake = use_model(call("read_guide", topic="change-my-own-password"), say("### Change it"))
    ask(client, staff_headers, "How do I change my password?")  # two guides could fit
    assert len(fake.seen) == 2 and "TOOL RESULT" not in fake.seen[0][-1]["content"]


def test_urdu_questions_are_answered_in_urdu(client, staff_headers, use_model):
    fake = use_model(say("آپ کے شعبے میں **3** چیزیں ہیں۔"))
    ask(client, staff_headers, "کتنی چیزیں ہیں؟")
    assert "LANGUAGE: the user reads Urdu" in fake.seen[0][0]["content"]
    fake = use_model(say("Fine."))
    ask(client, staff_headers, "How many items?", language="ur")
    assert "LANGUAGE: the user reads Urdu" in fake.seen[0][0]["content"]
    fake = use_model(say("Fine."))
    ask(client, staff_headers, "How many items?")
    assert "LANGUAGE" not in fake.seen[0][0]["content"]
    starters = client.get("/api/v1/assistant", params={"language": "ur"}, headers=staff_headers)
    assert all("\u0600" <= s[0] <= "\u06ff" for s in starters.json()["starters"])


def test_the_new_tools_keep_to_each_users_rights(
    client, staff_headers, admin_headers, use_model, med, icu
):
    for tool in ("downtime", "replacement_plan", "contracts"):
        fake = use_model(call(tool), say("Only administrators."))
        ask(client, staff_headers, "Show me")
        assert "error" in tool_result(fake), tool
        fake = use_model(call(tool), say("Here."))
        ask(client, admin_headers, "Show me")
        assert "error" not in tool_result(fake), tool
    # Everyone sees their own planned maintenance and tickets; compliance is
    # the administration's.
    fake = use_model(call("maintenance_due"), say("None due."))
    ask(client, staff_headers, "What maintenance is due?")
    assert tool_result(fake)["total_matches"] == 0
    fake = use_model(call("maintenance_due", section="compliance"), say("No."))
    ask(client, staff_headers, "Compliance?")
    assert "error" in tool_result(fake)
    fake = use_model(call("tickets", view="queue"), say("No."))
    ask(client, staff_headers, "The queue?")
    assert "error" in tool_result(fake)  # staff do not manage tickets
    fake = use_model(call("tickets"), say("None."))
    ask(client, staff_headers, "My tickets?")
    assert tool_result(fake)["view"] == "reported"


def test_an_item_tells_who_to_call_and_what_is_due(client, admin_headers, use_model, med, icu):
    from datetime import timedelta

    from app.core import clock

    item = register(client, admin_headers, med, icu, name="CT")
    today = clock.today()
    client.post(
        "/api/v1/contracts",
        headers=admin_headers,
        json={
            "vendor": "Siemens",
            "contract_type": "cmc",
            "start_date": str(today),
            "end_date": str(today + timedelta(days=300)),
            "response_days": 2,
            "item_ids": [item["id"]],
        },
    )
    client.post(
        f"/api/v1/categories/{med.id}/pm-tasks",
        headers=admin_headers,
        json={"name": "Service", "interval_months": 6},
    )
    fake = use_model(call("get_item", asset_id=item["asset_id"]), say("Siemens covers it."))
    ask(client, admin_headers, "Who do I call about the CT?")
    facts = tool_result(fake)
    assert facts["service_contracts"][0]["vendor"] == "Siemens"
    assert facts["service_contracts"][0]["comes_within_days"] == 2
    assert facts["planned_maintenance"][0]["task"] == "Service"
    assert facts["open_fault_tickets"] == []


def test_an_item_shows_only_the_tickets_the_asker_may_open(
    client, db, admin_headers, staff_headers, use_model, med, department
):
    """The ticket API shows a ticket to its reporter, its assignee and who
    manages it - ANA's item facts follow the same rule."""
    from app.models.enums import Role
    from tests.conftest import auth_headers, make_user

    item = register(client, admin_headers, med, department, name="Monitor")
    colleague = make_user(db, "colleague", Role.STAFF, department_id=department.id)
    reported = client.post(
        f"/api/v1/items/{item['id']}/problems",
        headers=auth_headers(client, colleague),
        json={"problem_type": "not_working", "note": "No display"},
    )
    assert reported.status_code == 201, reported.text

    def tickets_seen(headers: dict) -> list:
        fake = use_model(call("get_item", asset_id=item["asset_id"]), say("Done."))
        ask(client, headers, "Tell me about the monitor")
        return tool_result(fake)["open_fault_tickets"]

    assert tickets_seen(staff_headers) == []  # someone else's report
    assert len(tickets_seen(auth_headers(client, colleague))) == 1
    assert len(tickets_seen(admin_headers)) == 1
