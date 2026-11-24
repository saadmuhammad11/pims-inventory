import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.ai import get_ocr_engine, get_vision_extractor
from app.ai.base import (
    ExtractionTimeout,
    ImageInput,
    ImagePart,
    Part,
    ProviderError,
    TextPart,
)
from app.ai.parsing import MalformedOutput, parse_reply, values_match
from app.ai.pipeline import ExtractionFailed, run_extraction
from app.ai.prompt import SYSTEM_PROMPT, build_parts, field_specs, output_schema
from app.ai.providers import OllamaVision, OpenAICompatibleOcr, OpenAICompatibleVision
from app.core.config import Settings, get_settings
from app.models import AiExtraction, Category, CategoryField, Department, User
from app.models.enums import FieldType, PhotoKind, Role
from tests.conftest import auth_headers, make_user
from tests.test_items import create, jpeg_bytes, upload

API = "/api/v1"


def reply(fields: dict[str, Any], category: Any = "omit") -> str:
    body: dict[str, Any] = {"fields": fields}
    if category != "omit":
        body["category"] = category
    return json.dumps(body)


def f(value: Any, confidence: float = 0.9) -> dict[str, Any]:
    return {"value": value, "confidence": confidence}


class FakeVision:
    model = "fake-vlm"

    def __init__(self, *replies: str | Exception) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def generate(self, system: str, parts: list[Part], *, json_schema: dict, timeout: float) -> str:
        self.calls.append({"system": system, "parts": parts, "schema": json_schema})
        result = self.replies.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def text(self, call: int = 0) -> str:
        return "\n".join(p.text for p in self.calls[call]["parts"] if isinstance(p, TextPart))


class FakeOcr:
    model = "fake-ocr"

    def __init__(self, result: str | Exception = "") -> None:
        self.result = result
        self.calls = 0

    def read_text(self, image: bytes, *, timeout: float) -> str:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def category(db: Session) -> Category:
    category = Category(name="IT & Electronics", code="ITE", description="Computers")
    db.add_all([category, Category(name="Furniture", code="FUR")])
    db.flush()
    db.add_all(
        [
            CategoryField(category_id=category.id, key="screen_size", label="Screen size (inches)",
                          field_type=FieldType.NUMBER, ai_extractable=True, display_order=1),
            CategoryField(category_id=category.id, key="os", label="Operating system",
                          field_type=FieldType.SELECT, options=["Windows", "Linux"],
                          ai_extractable=True, display_order=2),
            CategoryField(category_id=category.id, key="made_on", label="Manufacture date",
                          field_type=FieldType.DATE, ai_extractable=True, display_order=3),
            CategoryField(category_id=category.id, key="ip_address", label="IP address",
                          field_type=FieldType.TEXT, ai_extractable=False, display_order=4),
            CategoryField(category_id=category.id, key="old", label="Retired",
                          field_type=FieldType.TEXT, ai_extractable=True, is_active=False,
                          display_order=5),
        ]
    )  # fmt: skip
    db.commit()
    return category


IMAGES = [
    ImageInput(b"product-bytes", PhotoKind.PRODUCT),
    ImageInput(b"label-bytes", PhotoKind.LABEL),
]


def run(vision: FakeVision, category: Category | None, ocr: FakeOcr | None = None, **kw: Any):
    return run_extraction(
        images=IMAGES,
        category=category,
        all_categories=kw.pop("all_categories", []),
        vision=vision,
        ocr=ocr,
        timeout=kw.pop("timeout", 30),
        **kw,
    )


# --- prompt --------------------------------------------------------------------------


def test_prompt_asks_only_for_core_and_ai_extractable_fields(category: Category) -> None:
    specs = field_specs(category)
    assert [s.key for s in specs] == [
        "name",
        "manufacturer",
        "model",
        "serial_number",
        "custom.screen_size",
        "custom.os",
        "custom.made_on",
    ]  # not ip_address (not extractable), not the retired field

    text = "\n".join(
        p.text
        for p in build_parts(specs, IMAGES, category=category, candidate_categories=[], ocr_text="")
        if isinstance(p, TextPart)
    )
    assert "IT & Electronics" in text
    assert '"custom.screen_size"' in text and "Screen size (inches)" in text
    assert '"Windows", "Linux"' in text
    assert "ip_address" not in text and "ocr_text" not in text
    assert "choose the category" not in text
    assert "Photo 2 (label / serial plate close-up)" in text


def test_prompt_without_category_asks_for_core_fields_and_a_category(category: Category) -> None:
    furniture = Category(name="Furniture", code="FUR")
    specs = field_specs(None)
    assert [s.key for s in specs] == ["name", "manufacturer", "model", "serial_number"]
    parts = build_parts(
        specs, IMAGES, category=None, candidate_categories=[category, furniture], ocr_text="S/N 1"
    )
    text = "\n".join(p.text for p in parts if isinstance(p, TextPart))
    assert '"ITE": IT & Electronics - Computers' in text and '"FUR": Furniture' in text
    assert "<ocr_text>\nS/N 1\n</ocr_text>" in text
    assert [p.data for p in parts if isinstance(p, ImagePart)] == [b"product-bytes", b"label-bytes"]


def test_system_prompt_forbids_guessing() -> None:
    assert "Never guess" in SYSTEM_PROMPT and "null" in SYSTEM_PROMPT
    serial = next(s for s in field_specs(None) if s.key == "serial_number")
    assert "return null" in serial.description


def test_output_schema_matches_the_requested_fields(category: Category) -> None:
    schema = output_schema(field_specs(category), [])
    fields = schema["properties"]["fields"]
    assert set(fields["required"]) == {s.key for s in field_specs(category)}
    assert fields["properties"]["custom.os"]["anyOf"][1]["properties"]["value"]["enum"] == [
        "Windows",
        "Linux",
    ]
    assert "category" not in schema["properties"]
    with_category = output_schema(field_specs(None), ["ITE", "FUR"])
    assert "category" in with_category["required"]


# --- parsing --------------------------------------------------------------------------


def parse(text: str, category: Category | None, codes: list[str] | None = None):
    return parse_reply(text, field_specs(category), codes or [])


def test_parse_valid_reply_keeps_only_readable_fields(category: Category) -> None:
    parsed = parse(
        reply(
            {
                "manufacturer": f("Dell", 0.95),
                "model": None,
                "serial_number": f(None, 0.1),
                "custom.screen_size": f(24, 0.6),
            }
        ),
        category,
    )
    assert {k: (v.value, v.confidence) for k, v in parsed.fields.items()} == {
        "manufacturer": ("Dell", 0.95),
        "custom.screen_size": (24, 0.6),
    }


def test_parse_tolerates_code_fences_and_reasoning(category: Category) -> None:
    text = '<think>the label says {"x"}</think>\n```json\n' + reply({"model": f("X1")}) + "\n```"
    assert parse(text, category).fields["model"].value == "X1"


@pytest.mark.parametrize(
    "text",
    [
        "I could not read the label.",
        '{"fields": {"model": {"value": "X1", "confidence": 0.9}',  # truncated
        '{"model": "X1"}',  # no "fields"
        '{"fields": ["model"]}',
        '{"fields": {"model": "X1"}}',  # bare value, no confidence
        '{"fields": {"model": {"value": "X1"}}}',  # confidence missing
        '{"fields": {"model": {"value": "X1", "confidence": 1.7}}}',  # out of range
        '{"fields": {"model": {"value": "X1", "confidence": "high"}}}',
    ],
)
def test_malformed_replies_are_rejected(category: Category, text: str) -> None:
    with pytest.raises(MalformedOutput):
        parse(text, category)


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("custom.screen_size", "24", 24),
        ("custom.screen_size", 23.8, 23.8),
        ("custom.screen_size", '24"', None),  # not a clean number: dropped, not repaired
        ("custom.screen_size", True, None),
        ("custom.os", "windows", "Windows"),  # canonical option
        ("custom.os", "macOS", None),  # not an option
        ("custom.made_on", "2024-03-01", "2024-03-01"),
        ("custom.made_on", "March 2024", None),
        ("serial_number", 1234567, "1234567"),
        ("serial_number", "  SN-1 ", "SN-1"),
        ("serial_number", "N/A", None),
        ("serial_number", "unknown", None),
        ("serial_number", "", None),
        ("manufacturer", ["Dell"], None),
    ],
)
def test_values_are_coerced_or_dropped(
    category: Category, key: str, value: Any, expected: Any
) -> None:
    parsed = parse(reply({key: f(value)}), category)
    assert (parsed.fields[key].value if key in parsed.fields else None) == expected


def test_values_the_model_has_no_confidence_in_are_dropped(category: Category) -> None:
    parsed = parse(
        reply(
            {
                "custom.screen_size": f(0, 0.0),
                "model": f("X1", 0.05),
                "manufacturer": f("Dell", 0.1),
            }
        ),
        category,
    )
    assert list(parsed.fields) == ["manufacturer"]


def test_fields_that_were_not_asked_for_are_ignored(category: Category) -> None:
    parsed = parse(reply({"custom.ip_address": f("10.0.0.1"), "purchase_cost": f(5)}), category)
    assert parsed.fields == {}


def test_category_suggestion_must_be_a_known_code(category: Category) -> None:
    ok = parse(reply({}, {"code": "ite", "confidence": 0.8}), None, ["ITE", "FUR"])
    assert (ok.category_code, ok.category_confidence) == ("ITE", 0.8)
    assert parse(reply({}, {"code": "XYZ", "confidence": 0.8}), None, ["ITE"]).category_code is None
    assert parse(reply({}, None), None, ["ITE"]).category_code is None


def test_values_match_is_forgiving_about_case_and_number_format() -> None:
    assert values_match("Dell ", "dell") and values_match(24, "24.0") and values_match(None, None)
    assert not values_match("Dell", "HP") and not values_match("x", None)
    assert not values_match(True, 1)


# --- pipeline -------------------------------------------------------------------------


def test_pipeline_runs_ocr_on_label_then_vision_with_ocr_context(category: Category) -> None:
    vision = FakeVision(reply({"manufacturer": f("Dell"), "serial_number": f("SN-123", 0.9)}))
    ocr = FakeOcr("DELL\nS/N: SN-123")
    stages: list[str] = []

    outcome = run(vision, category, ocr, on_stage=stages.append)

    assert stages == ["ocr", "vision"]
    assert ocr.calls == 1  # only the label photo is OCR'd
    assert "S/N: SN-123" in vision.text()
    assert outcome.fields["serial_number"].confidence == 0.9  # confirmed by OCR
    assert outcome.attempts == 1 and outcome.ocr_text == "DELL\nS/N: SN-123"
    assert vision.calls[0]["system"] == SYSTEM_PROMPT


def test_serial_number_not_confirmed_by_ocr_is_marked_low_confidence(category: Category) -> None:
    vision = FakeVision(reply({"serial_number": f("SN-128", 0.95), "model": f("X1", 0.95)}))
    outcome = run(vision, category, FakeOcr("S/N: SN-123  MODEL X9"))
    assert outcome.fields["serial_number"].value == "SN-128"
    assert outcome.fields["serial_number"].confidence == 0.5
    assert outcome.fields["model"].confidence == 0.95  # only serial numbers get this check


def test_serial_check_ignores_spacing_and_punctuation(category: Category) -> None:
    vision = FakeVision(reply({"serial_number": f("0ABC-3HDN", 0.9)}))
    assert run(vision, category, FakeOcr("s/n 0abc 3hdn")).fields["serial_number"].confidence == 0.9


def test_malformed_output_is_retried_once_with_the_problem_explained(category: Category) -> None:
    vision = FakeVision("Sure! Here you go.", reply({"model": f("X1")}))
    outcome = run(vision, category)
    assert outcome.fields["model"].value == "X1" and outcome.attempts == 2
    assert "could not be used" not in vision.text(0)
    assert "previous reply could not be used: the reply contains no JSON object" in vision.text(1)


def test_two_malformed_replies_fail_without_a_third_attempt(category: Category) -> None:
    vision = FakeVision("nope", "still nope", reply({"model": f("X1")}))
    with pytest.raises(ExtractionFailed):
        run(vision, category)
    assert len(vision.calls) == 2


def test_ocr_failure_does_not_stop_the_vision_model(category: Category) -> None:
    vision = FakeVision(reply({"model": f("X1")}))
    outcome = run(vision, category, FakeOcr(ProviderError("ocr server down")))
    assert outcome.fields["model"].value == "X1" and outcome.ocr_text == ""
    assert "ocr_text" not in vision.text()


def test_provider_error_and_timeouts_surface_as_clean_exceptions(category: Category) -> None:
    with pytest.raises(ExtractionFailed):
        run(FakeVision(ProviderError("connection refused")), category)
    with pytest.raises(ExtractionTimeout):
        run(FakeVision(ExtractionTimeout("slow")), category)
    untouched = FakeVision(reply({}))
    with pytest.raises(ExtractionTimeout):
        run(untouched, category, timeout=0)  # budget already spent
    assert untouched.calls == []


def test_pipeline_suggests_a_category_when_none_is_chosen(category: Category) -> None:
    vision = FakeVision(reply({"name": f("Monitor")}, {"code": "ITE", "confidence": 0.85}))
    outcome = run(vision, None, all_categories=[category])
    assert (outcome.category_code, outcome.category_confidence) == ("ITE", 0.85)
    assert "custom." not in vision.text()


# --- providers (HTTP shape) -------------------------------------------------------------


def transport(handler):  # noqa: ANN001, ANN201
    seen: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append({"url": str(request.url), "json": json.loads(request.content),
                     "auth": request.headers.get("authorization")})  # fmt: skip
        return handler(request, len(seen))

    return httpx.MockTransport(handle), seen


PARTS: list[Part] = [TextPart("Extract."), TextPart("Photo 1:"), ImagePart(b"\xff\xd8img")]
SCHEMA = {"type": "object"}


def chat(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_openai_compatible_vision_request_shape() -> None:
    mock, seen = transport(lambda request, n: chat('{"fields": {}}'))
    provider = OpenAICompatibleVision("http://host.docker.internal:8001/v1", "qwen-vl", "key",
                                      transport=mock)  # fmt: skip

    assert provider.generate("SYS", PARTS, json_schema=SCHEMA, timeout=5) == '{"fields": {}}'

    sent = seen[0]
    assert sent["url"] == "http://host.docker.internal:8001/v1/chat/completions"
    assert sent["auth"] == "Bearer key"
    assert sent["json"]["model"] == "qwen-vl" and sent["json"]["temperature"] == 0
    assert sent["json"]["messages"][0] == {"role": "system", "content": "SYS"}
    content = sent["json"]["messages"][1]["content"]
    assert [c["type"] for c in content] == ["text", "text", "image_url"]
    assert content[2]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert sent["json"]["response_format"]["json_schema"]["schema"] == SCHEMA


def test_openai_compatible_vision_falls_back_when_json_mode_is_unsupported() -> None:
    mock, seen = transport(
        lambda request, n: httpx.Response(400, text="unknown field") if n == 1 else chat("{}")
    )
    provider = OpenAICompatibleVision("http://localhost:1/v1", "m", transport=mock)
    assert provider.generate("SYS", PARTS, json_schema=SCHEMA, timeout=5) == "{}"
    assert "response_format" in seen[0]["json"] and "response_format" not in seen[1]["json"]


def test_provider_errors_are_translated() -> None:
    def boom(request: httpx.Request, n: int) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ExtractionTimeout):
        OpenAICompatibleVision("http://localhost:1/v1", "m", transport=transport(boom)[0]).generate(
            "S", PARTS, json_schema=SCHEMA, timeout=1
        )

    def refuse(request: httpx.Request, n: int) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderError):
        OpenAICompatibleOcr("http://localhost:1/v1", "m", transport=transport(refuse)[0]).read_text(
            b"x", timeout=1
        )
    server_error, _ = transport(lambda request, n: httpx.Response(500, text="oom"))
    with pytest.raises(ProviderError, match="HTTP 500"):
        OpenAICompatibleVision("http://localhost:1/v1", "m", transport=server_error).generate(
            "S", PARTS, json_schema=SCHEMA, timeout=1
        )
    odd_shape, _ = transport(lambda request, n: httpx.Response(200, json={"choices": []}))
    with pytest.raises(ProviderError, match="unexpected"):
        OpenAICompatibleVision("http://localhost:1/v1", "m", transport=odd_shape).generate(
            "S", PARTS, json_schema=SCHEMA, timeout=1
        )


def test_ollama_vision_request_shape() -> None:
    mock, seen = transport(
        lambda request, n: httpx.Response(200, json={"message": {"content": "{}"}})
    )
    provider = OllamaVision("http://localhost:11434", "llava", transport=mock)
    assert provider.generate("SYS", PARTS, json_schema=SCHEMA, timeout=5) == "{}"
    sent = seen[0]["json"]
    assert seen[0]["url"] == "http://localhost:11434/api/chat"
    assert sent["stream"] is False and sent["format"] == SCHEMA
    assert sent["messages"][1]["content"] == "Extract.\n\nPhoto 1:"
    assert len(sent["messages"][1]["images"]) == 1


def test_ocr_request_shape() -> None:
    mock, seen = transport(lambda request, n: chat(" SAMSUNG\nS/N 1 \n"))
    engine = OpenAICompatibleOcr("http://localhost:8012/v1", "paddleocr-vl", transport=mock)
    assert engine.read_text(b"img", timeout=5) == "SAMSUNG\nS/N 1"
    content = seen[0]["json"]["messages"][0]["content"]
    assert content[0]["type"] == "image_url" and content[1] == {"type": "text", "text": "OCR:"}


# --- configuration: photos must stay on this machine ---------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/v1",
        "http://127.0.0.1:11434",
        "http://host.docker.internal:8012/v1/",
        "http://vllm:8000/v1",  # compose service
        "http://192.168.1.20:8000/v1",
        "http://10.0.0.5:8000/v1",
        "",
    ],
)
def test_local_model_urls_are_accepted(url: str) -> None:
    settings = Settings(ai_vlm_base_url=url, ai_ocr_base_url=url)
    assert settings.ai_vlm_base_url == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        "https://api.openai.com/v1",
        "https://generativelanguage.googleapis.com",
        "http://8.8.8.8:8000/v1",
        "https://my-model.example.com/v1",
    ],
)
def test_public_model_urls_are_refused(url: str) -> None:
    with pytest.raises(ValidationError, match="not a local address"):
        Settings(ai_vlm_base_url=url)
    with pytest.raises(ValidationError, match="not a local address"):
        Settings(ai_ocr_base_url=url)


def test_ai_is_off_until_provider_url_and_model_are_all_set() -> None:
    # Every value is given: the result must not depend on what .env configures.
    off = {"ai_vlm_provider": "", "ai_vlm_base_url": "", "ai_vlm_model": ""}
    assert not Settings(**off).ai_enabled
    assert not Settings(
        **off | {"ai_vlm_provider": "openai_compatible", "ai_vlm_model": "m"}
    ).ai_enabled
    assert Settings(
        ai_vlm_provider="openai_compatible",
        ai_vlm_base_url="http://localhost:1/v1",
        ai_vlm_model="m",
    ).ai_enabled


# --- API -----------------------------------------------------------------------------------


def use_models(client: TestClient, vision: FakeVision | None, ocr: FakeOcr | None = None) -> None:
    client.app.dependency_overrides[get_vision_extractor] = lambda: vision
    client.app.dependency_overrides[get_ocr_engine] = lambda: ocr


def start(client: TestClient, headers: dict, photo_ids: list[int], **body: Any) -> dict:
    response = client.post(
        f"{API}/ai/extractions", json={"photo_ids": photo_ids, **body}, headers=headers
    )
    assert response.status_code == 202, response.text
    # TestClient runs the background job before returning, so the poll sees the result.
    polled = client.get(f"{API}/ai/extractions/{response.json()['id']}", headers=headers)
    assert polled.status_code == 200
    return polled.json()


@pytest.fixture
def photos(client: TestClient, staff_headers: dict) -> list[int]:
    product = upload(client, staff_headers, jpeg_bytes((3000, 2000)))[0]
    label = upload(client, staff_headers, jpeg_bytes(), kind="label")[0]
    return [product["id"], label["id"]]


def test_extraction_is_unavailable_when_no_model_is_configured(
    client: TestClient, staff_headers: dict, photos: list[int], category: Category
) -> None:
    result = start(client, staff_headers, photos, category_id=category.id)
    assert result["status"] == "unavailable"
    assert result["fields"] == {} and "not set up" in result["message"]


def test_extraction_job_returns_fields_with_confidence(
    client: TestClient, db: Session, staff_headers: dict, photos: list[int], category: Category
) -> None:
    vision = FakeVision(
        reply(
            {
                "manufacturer": f("Dell", 0.96),
                "serial_number": f("SN-123", 0.9),
                "custom.screen_size": f(24, 0.55),
                "model": None,
            }
        )
    )
    use_models(client, vision, FakeOcr("DELL  S/N SN-123"))

    result = start(client, staff_headers, photos, category_id=category.id)

    assert result["status"] == "completed" and result["message"] is None
    assert result["fields"] == {
        "manufacturer": {"value": "Dell", "confidence": 0.96},
        "serial_number": {"value": "SN-123", "confidence": 0.9},
        "custom.screen_size": {"value": 24, "confidence": 0.55},
    }
    assert result["low_confidence_threshold"] == 0.7
    assert result["timeout_seconds"] == get_settings().ai_extraction_timeout_seconds
    assert result["suggested_category"] is None

    # The label photo goes first and images are downscaled for the model.
    images = [p for p in vision.calls[0]["parts"] if isinstance(p, ImagePart)]
    assert len(images) == 2
    captions = [p.text for p in vision.calls[0]["parts"] if isinstance(p, TextPart)]
    assert captions[1].startswith("Photo 1 (label")

    row = db.get(AiExtraction, result["id"])
    assert (row.vlm_model, row.ocr_model, row.attempts) == ("fake-vlm", "fake-ocr", 1)
    assert row.ocr_text == "DELL  S/N SN-123" and row.duration_ms is not None


def test_extraction_without_category_suggests_one(
    client: TestClient, staff_headers: dict, photos: list[int], category: Category
) -> None:
    use_models(
        client, FakeVision(reply({"name": f("Monitor")}, {"code": "ITE", "confidence": 0.8}))
    )
    result = start(client, staff_headers, photos)
    assert result["suggested_category"] == {
        "category_id": category.id,
        "code": "ITE",
        "name": "IT & Electronics",
        "confidence": 0.8,
    }
    assert result["fields"]["name"]["value"] == "Monitor"


@pytest.mark.parametrize(
    ("replies", "status", "message"),
    [
        (["garbage", "more garbage"], "failed", "could not read"),
        ([ProviderError("connection refused")], "failed", "could not read"),
        ([ExtractionTimeout("slow")], "timed_out", "too long"),
        ([RuntimeError("unexpected bug")], "failed", "could not read"),
    ],
)
def test_model_problems_never_break_the_form(
    client: TestClient,
    staff_headers: dict,
    photos: list[int],
    category: Category,
    replies: list,
    status: str,
    message: str,
) -> None:
    use_models(client, FakeVision(*replies))
    result = start(client, staff_headers, photos, category_id=category.id)
    assert result["status"] == status
    assert message in result["message"] and result["fields"] == {}


def test_unfinished_job_is_reported_as_timed_out_after_the_limit(
    client: TestClient, db: Session, staff: User, staff_headers: dict, photos: list[int]
) -> None:
    from datetime import UTC, datetime, timedelta

    stuck = AiExtraction(
        requested_by_id=staff.id,
        photo_ids=photos,
        status="running",
        created_at=datetime.now(UTC) - timedelta(hours=1),
    )
    db.add(stuck)
    db.commit()
    result = client.get(f"{API}/ai/extractions/{stuck.id}", headers=staff_headers).json()
    assert result["status"] == "timed_out" and "too long" in result["message"]


def test_extractions_are_private_and_validate_their_inputs(
    client: TestClient, db: Session, staff_headers: dict, photos: list[int], category: Category
) -> None:
    use_models(client, FakeVision(reply({})))
    mine = start(client, staff_headers, photos, category_id=category.id)

    other = auth_headers(client, make_user(db, "otherstaff", Role.STAFF))
    assert client.get(f"{API}/ai/extractions/{mine['id']}", headers=other).status_code == 404
    someone_elses_photos = client.post(
        f"{API}/ai/extractions", json={"photo_ids": photos}, headers=other
    )
    assert someone_elses_photos.status_code == 404
    bad_category = client.post(
        f"{API}/ai/extractions",
        json={"photo_ids": photos, "category_id": 999999},
        headers=staff_headers,
    )
    assert bad_category.status_code == 404
    assert (
        client.post(
            f"{API}/ai/extractions", json={"photo_ids": []}, headers=staff_headers
        ).status_code
        == 422
    )


def test_item_records_what_ai_suggested_and_what_the_user_changed(
    client: TestClient,
    staff_headers: dict,
    photos: list[int],
    category: Category,
    department: Department,
) -> None:
    use_models(
        client,
        FakeVision(
            reply(
                {
                    "manufacturer": f("dell", 0.96),  # user keeps it (case differs only)
                    "model": f("OptiPlex 7O10", 0.6),  # user corrects it
                    "serial_number": f("SN-123", 0.9),  # user clears it
                    "custom.screen_size": f(24, 0.8),  # user keeps it
                    "custom.os": f("Windows", 0.7),  # user changes it
                }
            )
        ),
    )
    extraction = start(client, staff_headers, photos, category_id=category.id)

    item = create(
        client,
        staff_headers,
        {
            "category_id": category.id,
            "department_id": department.id,
            "name": "Desktop PC",
            "manufacturer": "Dell",
            "model": "OptiPlex 7010",
            "serial_number": None,
            "custom_fields": {"screen_size": 24, "os": "Linux"},
            "photo_ids": photos,
            "ai_extraction_id": extraction["id"],
        },
    )

    assert item["ai_filled_fields"] == {
        "manufacturer": {"value": "dell", "confidence": 0.96, "user_changed": False},
        "model": {"value": "OptiPlex 7O10", "confidence": 0.6, "user_changed": True},
        "serial_number": {"value": "SN-123", "confidence": 0.9, "user_changed": True},
        "custom.screen_size": {"value": 24, "confidence": 0.8, "user_changed": False},
        "custom.os": {"value": "Windows", "confidence": 0.7, "user_changed": True},
    }


def test_item_without_ai_or_with_someone_elses_extraction(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    photos: list[int],
    category: Category,
    department: Department,
) -> None:
    payload = {"category_id": category.id, "department_id": department.id, "name": "PC"}
    assert create(client, staff_headers, payload)["ai_filled_fields"] == {}

    use_models(client, FakeVision(reply({"model": f("X1")})))
    extraction = start(client, staff_headers, photos, category_id=category.id)
    other = auth_headers(
        client, make_user(db, "otherstaff", Role.STAFF, department_id=department.id)
    )
    stolen = client.post(
        f"{API}/items", json={**payload, "ai_extraction_id": extraction["id"]}, headers=other
    )
    assert stolen.status_code == 422
    assert stolen.json()["detail"][0]["loc"] == ["body", "ai_extraction_id"]


def test_no_database_transaction_is_open_while_the_model_is_asked(
    client: TestClient, db: Session, staff_headers: dict, photos: list[int], category: Category
) -> None:
    """The job hands its connection back before the model call: left open, a
    slow model and thirty forms at once emptied the connection pool."""
    seen: list[bool] = []

    class Watching(FakeVision):
        def generate(self, system: str, parts: list[Part], **kwargs: Any) -> str:
            seen.append(db.in_transaction())
            return super().generate(system, parts, **kwargs)

    use_models(client, Watching(reply({"manufacturer": f("Dell", 0.96)})))
    result = start(client, staff_headers, photos, category_id=category.id)
    assert result["status"] == "completed"
    assert result["fields"] == {"manufacturer": {"value": "Dell", "confidence": 0.96}}
    assert seen == [False]
