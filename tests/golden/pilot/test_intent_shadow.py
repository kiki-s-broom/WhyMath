"""S80 Laya 섀도 — 골든 턴에서 레코드 1건 · 응답 영향 0 · 원문·식별자 비기록 · 실패도 레코드.

Laya 서버는 `httpx.MockTransport`로 대신한다. 응답 모양은 실물 laya-serve 0.4.15 캡처
(`fixtures/laya_systemone_responses.json` · 옛 PED-48 테스트 픽스처 복사 · 합성 문장)로 검사한다.
"""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from golden.api import app

from golden.pilot import intent_shadow

_FIXTURES = Path(__file__).with_name("fixtures")
_LAYA = json.loads((_FIXTURES / "laya_systemone_responses.json").read_text(encoding="utf-8"))
_BACKEND = Path(__file__).resolve().parents[3] / "src" / "backend"
RECORD_LOGGER = "golden.pilot.intent_shadow.record"
RAW = "민수야 010-1357-2468 모르겠어요"


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """테스트마다 Laya 환경변수·클라이언트·동시 판정 수를 비운다."""
    for name in (intent_shadow.ENV_URL, intent_shadow.ENV_KEY, intent_shadow.ENV_TIMEOUT):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(intent_shadow, "_in_flight", 0)
    yield
    intent_shadow.set_client_factory(None)


def _records(caplog: pytest.LogCaptureFixture) -> list[dict[str, object]]:
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == RECORD_LOGGER]


def _mock_laya(status: int, body: object, calls: list[httpx.Request]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, json=body)

    intent_shadow.set_client_factory(
        lambda t: httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=t)
    )


def _wrong_answer(client: TestClient, nickname: str, text: str) -> dict[str, object]:
    sid = client.post("/golden/session", json={"nickname": nickname}).json()["session_id"]
    pid = client.get(f"/golden/next?session_id={sid}").json()["id"]
    r = client.post("/golden/answer", json={"session_id": sid, "problem_id": pid, "text": text})
    assert r.status_code == 200
    body: dict[str, object] = r.json()
    assert body["kind"] == "tutor_turn"
    return body


def _assert_private(record: dict[str, object]) -> None:
    """원문·식별자·정밀 시각이 없다."""
    flat = json.dumps(record, ensure_ascii=False)
    for piece in ("민수", "010-1357-2468", "모르겠어요", "session", "problem", "nickname"):
        assert piece not in flat
    observed = str(record["observed_at"])
    assert observed.endswith(("00:00Z", "00:00+00:00"))  # 시 단위 절삭


def test_golden_turn_leaves_one_record_laya_off(caplog: pytest.LogCaptureFixture) -> None:
    """완료 기준 ③(VM 기본 = Laya 꺼짐) — 튜터 턴 1번에 레코드 1건, 규칙 칸은 채워진다."""
    caplog.set_level(logging.INFO, logger=RECORD_LOGGER)
    _wrong_answer(TestClient(app), "s80-shadow-off", RAW)
    records = _records(caplog)
    assert len(records) == 1
    record = records[0]
    assert record["laya_status"] == "off"
    assert record["rule_intent"] == "막힘표현"
    assert record["masked"] is True
    assert set(record["rule_pii_kinds"]) == {"phone", "name"}  # type: ignore[arg-type]
    _assert_private(record)


def test_golden_turn_with_laya_records_and_response_unchanged(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """완료 기준 ③ — Laya를 켠 턴도 레코드 1건이고, 학생 응답은 Laya를 끈 턴과 글자까지 같다."""
    caplog.set_level(logging.INFO, logger=RECORD_LOGGER)
    with TestClient(app) as client:
        off = _wrong_answer(client, "s80-shadow-a", RAW)
        caplog.clear()
        calls: list[httpx.Request] = []
        _mock_laya(200, _LAYA["responses"]["pii"], calls)
        monkeypatch.setenv(intent_shadow.ENV_URL, "http://127.0.0.1:18080")
        monkeypatch.setenv(intent_shadow.ENV_KEY, "test-key")
        on = _wrong_answer(client, "s80-shadow-b", RAW)
        deadline = time.monotonic() + 5
        while not _records(caplog) and time.monotonic() < deadline:
            time.sleep(0.02)
    assert on == off  # 응답 영향 0
    records = _records(caplog)
    assert len(records) == 1 and len(calls) == 1
    record = records[0]
    assert record["laya_status"] == "ok"
    assert record["laya_intent"] == "answer_only"
    assert record["pii_prob"] == 1.0
    _assert_private(record)
    # Laya에는 원문이 간다(내부망 · 규칙이 놓친 것을 세려면 원문이어야 한다) — 레코드에는 없다
    assert json.loads(calls[0].content)["state"] == RAW


def test_observe_parses_real_laya_surface(caplog: pytest.LogCaptureFixture) -> None:
    """실물 응답 두 건이 경계 스키마를 넘는다."""
    caplog.set_level(logging.INFO, logger=RECORD_LOGGER)
    for key in ("pii", "hint"):
        caplog.clear()
        _mock_laya(200, _LAYA["responses"][key], [])
        asyncio.run(
            intent_shadow.observe("힌트 좀", url="http://127.0.0.1:1", api_key="k", timeout_s=2)
        )
        (record,) = _records(caplog)
        assert record["laya_status"] == "ok"
        assert record["laya_intent"] in intent_shadow.LAYA_TO_RULE_INTENT


@pytest.mark.parametrize(
    ("status", "body", "failure"),
    [(500, {"error": "x"}, "HTTPStatusError"), (200, {"answers": {}}, "ValidationError")],
)
def test_observe_failure_still_leaves_record(
    caplog: pytest.LogCaptureFixture, status: int, body: object, failure: str
) -> None:
    """실패도 레코드 1건 — 예외 타입명과 HTTP 상태(침묵 실패 금지)."""
    caplog.set_level(logging.INFO)
    _mock_laya(status, body, [])
    asyncio.run(intent_shadow.observe(RAW, url="http://127.0.0.1:1", api_key="k", timeout_s=2))
    (record,) = _records(caplog)
    assert record["laya_status"] == "failed"
    assert record["failure"] == failure
    assert record["http_status"] == status
    _assert_private(record)


@pytest.mark.parametrize(
    "url", ["https://laya.example.com", "http://8.8.8.8:80", "http://127.0.0.1:1/v1/systemone"]
)
def test_external_url_is_refused_without_call(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    """내부망이 아닌 URL은 호출 0회 · `refused` 레코드(학생 발화를 밖으로 보내지 않는다)."""
    caplog.set_level(logging.INFO, logger=RECORD_LOGGER)
    calls: list[httpx.Request] = []
    _mock_laya(200, _LAYA["responses"]["pii"], calls)
    monkeypatch.setenv(intent_shadow.ENV_URL, url)
    monkeypatch.setenv(intent_shadow.ENV_KEY, "k")
    intent_shadow.spawn(RAW)
    (record,) = _records(caplog)
    assert record["laya_status"] == "refused"
    assert calls == []


def test_overloaded_skips_call(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """동시 판정이 차 있으면 호출 0회 · `overloaded` 레코드."""
    caplog.set_level(logging.INFO, logger=RECORD_LOGGER)
    monkeypatch.setenv(intent_shadow.ENV_URL, "http://127.0.0.1:1")
    monkeypatch.setenv(intent_shadow.ENV_KEY, "k")
    monkeypatch.setattr(intent_shadow, "_in_flight", intent_shadow.MAX_IN_FLIGHT)
    intent_shadow.spawn(RAW)
    (record,) = _records(caplog)
    assert record["laya_status"] == "overloaded"


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("그냥 답 알려줘", "포기"),
        ("모르겠어요", "막힘표현"),
        ("왜 기울기가 2예요", "질문"),
        ("y=2x+1", "답시도"),
        ("음 알겠어", "이해확인"),
    ],
)
def test_rule_classifier_matches_old_priority(text: str, intent: str) -> None:
    """복사한 규칙 분류기 — 옛 우선순위(포기 > 막힘 > 질문 > 답시도 > 이해확인)."""
    solution = intent_shadow.has_solution(text)
    assert (
        intent_shadow.classify_student_intent(student_input=text, has_solution=solution) == intent
    )


def test_api_does_not_use_shadow_result() -> None:
    """관측만 — api.py는 섀도 호출의 돌려준 값을 어디에도 쓰지 않는다(문장으로만 부른다)."""
    tree = ast.parse((_BACKEND / "golden" / "api.py").read_text(encoding="utf-8"))
    uses = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "intent_shadow"
    ]
    assert len(uses) == 1
    parents = [
        n for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
    ]
    assert any(p.value.func is uses[0] for p in parents)  # type: ignore[attr-defined]
