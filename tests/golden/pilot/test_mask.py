"""S80 마스킹 필터 — 패턴별 긍정·부정 · 과잉 허용 · 튜터로 가는 모든 경로 · 로그에 원문 없음.

합성 주입 세트 `fixtures/pii_injection.json`의 값은 전부 지어낸 것이다(실제 사람·번호·학교 아님).
"""

from __future__ import annotations

import ast
import json
import logging
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from golden.api import app
from golden.store import TurnRow

from golden import tutor
from golden.pilot import mask

_FIXTURES = Path(__file__).with_name("fixtures")
_INJECTION = json.loads((_FIXTURES / "pii_injection.json").read_text(encoding="utf-8"))
_POSITIVE: list[dict[str, str]] = _INJECTION["positive"]
_NEGATIVE: list[str] = _INJECTION["negative"]
_BACKEND = Path(__file__).resolve().parents[3] / "src" / "backend"

KINDS = ("phone", "email", "rrn", "school", "name")


def test_injection_set_has_twenty_or_more_per_pattern() -> None:
    """지시서 ②ⓒ — 패턴마다 20개 이상."""
    counts = Counter(item["kind"] for item in _POSITIVE)
    assert set(counts) == set(KINDS)
    assert all(counts[kind] >= 20 for kind in KINDS), counts


@pytest.mark.parametrize(
    "item", _POSITIVE, ids=[f"{i['kind']}-{n}" for n, i in enumerate(_POSITIVE)]
)
def test_positive_is_masked(item: dict[str, str]) -> None:
    """긍정 — 주입한 값이 결과에 남지 않고 `[가림]`이 생기며, 그 종류 코드가 잡힌다(누락 불허)."""
    out, kinds = mask.mask_with_kinds(item["text"])
    assert item["must_hide"] not in out
    assert mask.MASK in out
    assert item["kind"] in kinds


@pytest.mark.parametrize("text", _NEGATIVE)
def test_negative_math_talk_is_untouched(text: str) -> None:
    """부정 — 수학 발화(순환소수 숫자열·조사 붙은 수학 낱말·"하는 중")는 그대로 간다."""
    assert mask.mask(text) == text
    assert mask.detect(text) == ()


@pytest.mark.parametrize(
    "text",
    [
        "답은 하나야",  # "하나"는 이름이기도 해서 목록에 없다 — 과잉으로 가린다
        "정수야 이거",  # 같은 이유(정수·지수·상수)
        "선생님이 그랬어",  # 호칭 + 님 — 가려도 튜터는 되묻기를 만든다
        "답이가 뭐야",
    ],
)
def test_over_masking_is_accepted(text: str) -> None:
    """과잉 허용(지시서) — 이름과 겹치는 낱말은 일부러 가린다. 바뀌면 누락 쪽으로 기운 것이다."""
    assert mask.MASK in mask.mask(text)


def test_mask_is_idempotent_and_kinds_carry_no_text() -> None:
    """두 번 가려도 같고, 종류 코드에는 일치 문자열이 없다."""
    for item in _POSITIVE:
        once = mask.mask(item["text"])
        assert mask.mask(once) == once
        assert all(kind in KINDS for kind in mask.detect(item["text"]))


def test_mask_turns_masks_student_text_only_and_keeps_originals() -> None:
    """지난 대화 사본만 가리고(학생 글) 원래 행은 그대로다."""
    rows = [TurnRow(1, "민수야 010-2345-6789", "어디서 막혔어?", "tutor_turn")]
    masked = mask.mask_turns(rows)
    assert "010-2345-6789" not in masked[0].student_text
    assert masked[0].tutor_text == "어디서 막혔어?"
    assert rows[0].student_text == "민수야 010-2345-6789"


# ── 튜터로 가는 모든 경로 ─────────────────────────────────────────────────────


def test_only_tutor_llm_call_site_passes_masked_text() -> None:
    """골든 안에서 `tutor.ask`를 부르는 곳은 api.py 하나이고, 학생 글 인자는 가린 사본이다.

    새 호출부가 생기면(가리지 않은 채 LLM으로 가는 길) 이 테스트가 빨개진다.
    """
    calls: list[tuple[str, ast.Call]] = []
    for path in (_BACKEND / "golden").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "ask"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "tutor"
            ):
                calls.append((path.relative_to(_BACKEND).as_posix(), node))
    assert [p for p, _ in calls] == ["golden/api.py"]
    call = calls[0][1]
    names = [a.id for a in call.args if isinstance(a, ast.Name)]
    assert names[1:] == ["masked_history", "masked_text"]


@dataclass
class _Result:
    text: str


class _CapturingProvider:
    """클라우드 프로바이더 자리 — LLM 요청 본문(사용자 프롬프트)을 가로채 둔다."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate(self, prompt: str, system: str, decision: Any) -> _Result:
        self.prompts.append(prompt)
        return _Result("어느 부분에서 막혔는지 말해 줄래?")


def _assert_no_raw(caplog: pytest.LogCaptureFixture, raws: list[str]) -> None:
    """어느 로거의 어느 레코드에도 원문 조각이 없다."""
    for record in caplog.records:
        text = record.getMessage()
        for raw in raws:
            assert raw not in text, f"로그에 원문이 남았다: {record.name}"


def test_e2e_llm_request_body_is_masked_and_logs_have_no_raw(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """완료 기준 ② — 발화에 전화번호·이메일을 넣고 LLM 요청 본문을 가로채 `[가림]`을 확인한다.

    두 턴을 보내 둘째 요청의 지난 대화(첫 턴 학생 글)도 가려졌는지 본다. 로그 전체에 원문이 없다.
    """
    provider = _CapturingProvider()
    monkeypatch.delenv(
        "GOLDEN_FAKE_LLM", raising=False
    )  # 가짜 모드를 끄고 프로바이더를 바꿔 끼운다
    monkeypatch.setattr(tutor, "build_cloud_provider", lambda: provider)
    monkeypatch.setattr(tutor, "guard_cloud_jurisdiction", lambda *_: None)
    caplog.set_level(logging.DEBUG)
    phone, email = "010-2468-1357", "kim.test@naver.com"
    client = TestClient(app)
    sid = client.post("/golden/session", json={"nickname": "s80-mask"}).json()["session_id"]
    pid = client.get(f"/golden/next?session_id={sid}").json()["id"]
    for text in (f"민수야 몰라 {phone}", f"메일 {email} 로 보내줘 서울한빛중 다녀"):
        r = client.post("/golden/answer", json={"session_id": sid, "problem_id": pid, "text": text})
        assert r.status_code == 200
        assert r.json()["kind"] == "tutor_turn"
    assert len(provider.prompts) == 2
    for prompt in provider.prompts:
        assert mask.MASK in prompt
        for raw in (phone, email, "민수야", "한빛중"):
            assert raw not in prompt
    _assert_no_raw(caplog, [phone, email, "민수야"])


def test_log_guard_turns_red_when_raw_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    """주입 — 로그에 원문을 쓰면 위 검사가 RED를 낸다(검사의 변별력 확인)."""
    caplog.set_level(logging.DEBUG)
    logging.getLogger("golden.pilot.intent_shadow").warning("원문 유출 주입 010-2468-1357")
    with pytest.raises(AssertionError):
        _assert_no_raw(caplog, ["010-2468-1357"])
