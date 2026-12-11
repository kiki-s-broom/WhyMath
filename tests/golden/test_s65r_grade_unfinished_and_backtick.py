"""S65R — 원 기록 분류(Kiki 머신 · `golden/reports_phase3r/S65R/g5_classify.json`)가 짚은 core 원인 둘.

1. M3 「주입기 — 틀린 답이 정답과 같음」 6턴(PM-14 ×4 · LF-05 · LF-07): 주입 오답 자체는 오답인데
   (주입기가 채점기로 거른다), 주입 답이 **정답으로 받는 글의 앞부분**이라 학생 모델이 뒤를 이어
   쓰면 정답이 됐다. ⓐ PM-14의 M0561 답 `-2*b^2`는 문항 식 `-2b^2(4b-3)`의 앞부분이고, 채점기는
   전개 전 식(「정리 필요」)을 정답으로 받았다 — 다항식 30문항 중 12문항이 문항 식을 옮기기만 해도
   정답이었다. 「정리 필요」는 이제 오답이다. ⓑ LF의 OP_05 답 `4×0`은 정답으로 받는 `4×0+8`의
   앞부분이다(수 답의 계산 전 식은 S26R 고정 표 F-02가 정답으로 정했다 — 그 기준은 그대로) —
   주입기가 맞는 답의 앞부분을 오답으로 내지 않는다.
2. M5 11세션의 사유가 전부 백틱 — 앱이 그리지 않아 학생 화면에 글자로 남는다. 서버가 튜터
   문장에서 뺀다.

학생 발화 원문은 이 파일에 없다(원 기록은 커밋하지 않는다) — 입력은 주입기 결과와 문항 식으로
만든 합성 문장이다.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

import pytest
from golden.core import grade
from golden.core.sim import errors as core_errors
from golden.sim.run import core_source

from golden import problems, tutor


def _judge(pid: str, text: str) -> bool:
    spec, source = core_source(pid)
    return grade.is_correct(spec, source, text)


# ── 1. 계산 전·정리 전 식은 오답 ──────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["-2b^2(4b-3)", "-2b²(4b−3)", "-2b^2 (4b - 3)"],  # 「전개하여 정리하시오」에 문항 식 그대로
)
def test_problem_form_copy_is_wrong(text: str) -> None:
    assert _judge("PM-14", text) is False


def test_no_expression_item_passes_by_copying_its_stem() -> None:
    # 식 답 문항 전부 — 본문의 마지막 $…$ 식을 옮기기만 한 글은 정답이 아니다(고치기 전 12문항)
    checked = 0
    for unit in problems.known_units():
        spec = problems.unit_spec(unit)
        for problem in problems.load_problems(unit):
            found = re.findall(r"\$([^$]+)\$", problem["stem"])
            if problem["answer_kind"] != "expression" or not found:
                continue
            checked += 1
            assert not grade.is_correct(spec, problem, found[-1]), problem["id"]
    assert checked >= 30  # 공허한 통과 금지


@pytest.mark.parametrize(
    ("pid", "text"),
    [("LF-05", "4×0+8"), ("LF-07", "2×2+7")],  # 수 답의 계산 전 식 — F-02 기준은 그대로 정답
)
def test_number_policy_unchanged(pid: str, text: str) -> None:
    assert _judge(pid, text) is True


@pytest.mark.parametrize(
    ("pid", "text"),
    [
        ("LF-05", "8"),
        ("LF-05", "f(0)=8"),
        ("LF-05", "4×0+8=8"),  # 풀이식=답 꼴은 마지막 `=` 뒤만 본다
        ("LF-05", "답은 8이에요"),
        ("LF-05", "8.0"),
        ("LF-07", "11"),
        ("LF-14", "-3/2"),  # 정답이 분수
        ("LF-14", "-1.5"),
        ("LF-14", "3/-2"),
        ("PM-14", "-8b^3+6b^2"),
        ("PM-14", "6b^2-8b^3"),
        ("PM-14", "-2b^2(4b-3) = -8b^3+6b^2"),
    ],
)
def test_finished_forms_stay_correct(pid: str, text: str) -> None:
    # 대조군 — 고침이 정답 표기까지 오답으로 만들면 안 된다
    assert _judge(pid, text) is True


@pytest.mark.parametrize("pid", ["PM-14", "LF-05", "LF-07"])
def test_injected_answer_plus_problem_form_is_wrong(pid: str) -> None:
    # 1회차에 정답이 된 세 문항: 주입기의 모든 입력 답이 오답이고, 문항 식을 그대로 옮긴 글도 오답
    spec, source = core_source(pid)
    made = [core_errors.inject(spec, source, m) for m in core_errors.inputs_for(spec)]
    texts = [w.text for w in made if w is not None]
    assert texts  # 공허한 통과 금지
    assert not any(grade.is_correct(spec, source, t) for t in texts)


def test_whole_bank_answers_are_still_correct() -> None:
    # 네 단원 문항 전부 — 정답 칸 그대로는 정답(고침이 정답을 오답으로 만들지 않는다)
    seen = 0
    for unit in problems.known_units():
        spec = problems.unit_spec(unit)
        for problem in problems.load_problems(unit):
            assert grade.is_correct(spec, problem, str(problem["answer"])), problem["id"]
            seen += 1
    assert seen >= 120


def test_factored_answer_is_not_asked_to_expand() -> None:
    # 정답 자체가 전개 전 꼴이면 「정리 필요」로 가르지 않는다(인수분해형 단원이 와도 core 불변)
    assert grade.judge_expression("(x+1)(x-1)", "(x+1)(x-1)") == "correct"
    assert grade.compare_expression("(x+1)(x-1)", "(x+1)(x-1)") is True
    assert grade.compare_expression("(x+1)(x-1)", "x^2 - 1") is False


# ── 2. 튜터 문장의 백틱 ───────────────────────────────────────────────────


@dataclass
class _Result:
    text: str


class _BacktickProvider:
    async def generate(self, prompt: str, system: str, decision: object) -> _Result:
        return _Result("`x`에 어떤 수를 넣었는지 말해 줄래요?")


def test_tutor_reply_has_no_backtick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOLDEN_FAKE_LLM", raising=False)
    monkeypatch.setattr(tutor, "build_cloud_provider", lambda: _BacktickProvider())
    monkeypatch.setattr(tutor, "guard_cloud_jurisdiction", lambda *_: None)
    problem = problems.load_problems("linear_fn")[0]
    reply = asyncio.run(tutor.ask(problem, [], "모르겠어요"))
    assert not reply.degraded
    assert "`" not in reply.message
    assert reply.message == "x에 어떤 수를 넣었는지 말해 줄래요?"
