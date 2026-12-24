import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import app as main
from backend import comments

client = TestClient(main.app)
URL = "/api/comments/suggest"


def body(**extra):
    students = [
        dict(ref=1, level="T", strengths=["Đọc to, rõ ràng"], needs=["Rèn chữ đều nét hơn"]),
        dict(ref=2, level="H", extra="hay giúp bạn đọc bài"),
    ]
    return dict(subject="Tiếng Việt", style="record", students=students) | extra


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.anthropic.com/v1")
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_API_KEY", "test")
    sent, replies = [], []

    def post(url, json=None, **kw):
        sent.append(json)
        reply = replies.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply, request=httpx.Request("POST", url))
        call = dict(name="write_comments", arguments=__import__("json").dumps(dict(items=reply)))
        return httpx.Response(
            200,
            json=dict(
                usage=dict(prompt_tokens=1000, completion_tokens=100),
                choices=[dict(message=dict(tool_calls=[dict(function=call)]))],
            ),
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(comments.providers.httpx, "post", post)
    return sent, replies


GOOD = "Em đọc to, rõ ràng. Em nên luyện viết chữ đều nét hơn mỗi ngày."
OTHER = "Trong giờ học, em thường xuyên giúp bạn đọc bài."


def test_offline_uses_only_selected_notes(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    r = client.post(URL, json=body()).json()
    assert r["source"] == "mock" and r["cost"]["usd"] == 0
    first, second = [x["text"] for x in r["items"]]
    assert "đọc to, rõ ràng" in first and "rèn chữ đều nét hơn" in first
    assert second == "Hay giúp bạn đọc bài."
    family = client.post(URL, json=body(style="family")).json()["items"][0]["text"]
    assert family.startswith("Con ") and " em " not in family


def test_model_retries_only_bad_drafts_and_adds_cost(model):
    sent, replies = model
    replies += [
        [dict(ref=1, text=GOOD), dict(ref=2, text="Em được 9 điểm, đọc bài rất tốt."), dict(ref=7, text=GOOD)],
        [dict(ref=2, text=OTHER)],
    ]
    r = client.post(URL, json=body()).json()
    assert [x["text"] for x in r["items"]] == [GOOD, OTHER]
    assert len(sent) == 2
    second = json.loads(sent[1]["messages"][1]["content"])
    assert [s["ref"] for s in second["students"]] == [2]
    assert r["cost"]["usd"] == pytest.approx(2 * (1000 * 0.1 + 100 * 0.5) / 1e6)


def test_missing_draft_is_reported_not_invented(model):
    _, replies = model
    replies += [[dict(ref=1, text=GOOD)], 500]
    r = client.post(URL, json=body()).json()
    assert [x["text"] for x in r["items"]] == [GOOD, None]


def test_model_failure_is_an_error(model):
    _, replies = model
    replies += [500, 500]
    assert client.post(URL, json=body()).status_code == 502


@pytest.mark.parametrize(
    "student",
    [
        dict(ref=1, level="T"),
        dict(ref=1, strengths=["Đọc tốt"], name="Nguyễn Gia Bảo"),
        dict(ref=1, strengths=["Đọc tốt"], score=9),
        dict(ref=1, strengths=["x" * 200]),
    ],
)
def test_rejects_empty_notes_and_personal_fields(student):
    assert client.post(URL, json=body(students=[student])).status_code == 422


@pytest.mark.parametrize(
    "text,style,bad",
    [
        (GOOD, "record", False),
        (GOOD, "family", True),
        ("Con viết con chữ đều nét, đọc bài rất trôi chảy.", "family", False),
        ("Em viết con chữ đều nét, đọc bài rất trôi chảy.", "record", False),
        ("Em được 10 điểm trong bài kiểm tra cuối kỳ.", "record", True),
        ("Em đọc tốt.", "record", True),
        ("Cô thấy con đọc bài trôi chảy, ngắt nghỉ đúng chỗ.", "family", True),
        ("Con kể chuyện có cảm xúc, làm cô giáo... xin lỗi, làm lớp vui.", "family", True),
        ("Con thuộc bảng nhân. Mẹ cũng mong con tiếp tục phát huy.", "family", True),
        ("Con hãy đọc to cho bố mẹ nghe mỗi ngày để tự tin hơn.", "family", False),
        ("Con lễ phép với cô giáo và đọc bài rất trôi chảy.", "family", False),
        ("Em thuộc bảng nhân 6, 7 và đặt tính cẩn thận.", "record", False),
    ],
)
def test_draft_checks(text, style, bad):
    assert bool(comments.rejected(text, style)) == bad
