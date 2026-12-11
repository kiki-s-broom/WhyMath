"""S42 판정 분기 B2 — 채점의 답 유형 순서쌍(`answer_kind == "pair"`) (인용 F-Q1).

S68: 옛 `golden/grade.py`를 지웠다 — 같은 입력·같은 기대값을 core 비교기
(`golden.core.grade.is_correct` + 연립 `UnitSpec`)에 건다. 로그 이름은 `golden.core.grade`다.

지시문 S42 할 일 3이 정한 것을 고정한다.
- 정답 표기 8종: 괄호 · 괄호 없음 · `x=…, y=…` · `x=… y=…` · 전각 쉼표 · `−` · 꼬리 · 분수
- 오답 5종: 순서 바뀜 · 성분 하나만 · `3` · 빈 입력 · `(3, 1, 2)`
- 파싱 불가 → False와 예외 타입명 로그
일차함수 판정 불변은 `characterization/test_grade_linear_fn_frozen.py`가 맡는다.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

import pytest
from golden.core import grade as core_grade
from golden.core.loader import load_all

from golden import problems

_LOGGER = core_grade.__name__  # "golden.core.grade"


class _Grade:
    """옛 `grade.is_correct(problem, text)` 호출 모양 그대로 core 비교기를 부른다(연립 단원)."""

    @staticmethod
    def is_correct(problem: Mapping[str, str], text: str) -> bool:
        return core_grade.is_correct(load_all()["sys_eq"], problem, text)


grade = _Grade()

# 순서쌍 문항은 CONTRACT 2-1대로 식 칸(`equations`)을 가진다 — 이름 붙은 꼴의 문자는 거기서 센다(S63R)
_PROBLEM = {
    "id": "SE-T",
    "answer": "(3, 1)",
    "answer_kind": "pair",
    "equations": ["x + y - 4", "x - y - 2"],
}
_NEGATIVE = {"id": "SE-N", "answer": "(-2, 5)", "answer_kind": "pair"}
_FRACTION = {"id": "SE-F", "answer": "(10/3, 4/3)", "answer_kind": "pair"}


@pytest.mark.parametrize(
    ("problem", "text"),
    [
        (_PROBLEM, "(3, 1)"),
        (_PROBLEM, "3, 1"),
        (_PROBLEM, "x=3, y=1"),
        (_PROBLEM, "x=3 y=1"),
        (_PROBLEM, "(3，1)"),  # 전각 쉼표
        (_NEGATIVE, "(−2, 5)"),  # 수학 빼기 기호
        (_PROBLEM, "(3, 1)이에요"),  # 꼬리는 일차함수와 같은 규칙으로 뗀다
        (_FRACTION, "(10/3, 4/3)"),
    ],
)
def test_pair_notations_are_correct(problem: dict[str, str], text: str) -> None:
    assert grade.is_correct(problem, text) is True


@pytest.mark.parametrize("text", ["(1, 3)", "(3, )", "3", "", "(3, 1, 2)"])
def test_pair_wrong_answers(text: str) -> None:
    assert grade.is_correct(_PROBLEM, text) is False


def test_pair_value_equality_not_text() -> None:
    assert grade.is_correct(_PROBLEM, "(6/2, 1)") is True  # 값이 같으면 정답(일차함수와 같은 규칙)
    assert grade.is_correct(_PROBLEM, "(3, 2)") is False


def test_prefix_is_stripped_for_pairs_too() -> None:
    assert grade.is_correct(_PROBLEM, "답: (3, 1)") is True  # 할 일 2 — 접두도 일차함수와 같은 규칙


def test_wrong_component_count_logs_value_error(caplog: pytest.LogCaptureFixture) -> None:
    """순서쌍 고유 경로 — 성분이 셋이면 ValueError로 오답 · 타입명 로그."""
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        assert grade.is_correct(_PROBLEM, "(3, 1, 2)") is False
    assert any("ValueError" in record.getMessage() for record in caplog.records)


def test_unparseable_pair_logs_exception_type(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        assert grade.is_correct(_PROBLEM, "모르겠어요") is False
    assert any("ValueError" in record.getMessage() for record in caplog.records)


def test_every_sys_eq_answer_grades_itself_correct() -> None:
    """확정 30문항의 정답 문자열이 스스로 정답이다(넓은 except가 pair도 덮으므로 — 허용 목록 근거)."""
    for problem in problems.load_problems("sys_eq"):
        assert grade.is_correct(problem, problem["answer"]), problem["id"]
        assert problems.is_correct(problem, problem["answer"]), problem["id"]  # 서버 경로
