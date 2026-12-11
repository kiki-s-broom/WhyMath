"""S63R(G2) — 채점 전처리가 문자·표기를 가정하지 않는다 · 새로 받은 표기마다 오답 대조군.

완료 기준 ③: 새로 받게 된 표기(위첨자 · `√` · `π` · 대문자 · 식 칸의 다른 문자)마다 정답 하나와
**오답 대조군 하나**를 둔다 — 대조군이 정답으로 뒤집히면 채점이 느슨해진 것이다(기준을 낮추지 않는다).
완료 기준 ②(특성화 90케이스·네 단원 자기 정답)는 `characterization/test_grade_90.py`·
`test_core_grade.py`가 그대로 본다.
"""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from golden.core import grade, loader

_BASE = next(iter(loader.load_all().values()))


def _judge(kind: str, answer: str, student: str, **fields: object) -> bool:
    """그 답 유형 하나만 가진 단원으로 한 건 판정(단원 ID는 판정에 쓰이지 않는다)."""
    spec = replace(_BASE, answer_types=(kind,))
    problem: dict[str, object] = {"id": "T-63", "answer_kind": kind, "answer": answer, **fields}
    return grade.is_correct(spec, problem, student)


# (답 유형, 정답, 새로 받는 학생 표기, 오답 대조군, 문항 식 칸)
CASES = [
    ("expression", "x^2 + 1", "x²+1", "x³+1", {}),  # 위첨자 숫자
    ("expression", "1/x", "x⁻¹", "x⁻²", {}),  # 위첨자 음수
    ("number", "9", "3²", "2³", {}),  # 수의 위첨자
    ("number", "2", "√4", "√9", {}),  # 제곱근 기호
    ("expression", "2*sqrt(x)", "2√x", "√(2x)", {}),  # 제곱근 뒤 문자·괄호
    ("number", "pi", "π", "2π", {}),  # 원주율 기호
    ("expression", "X + 1", "X+1", "x+1", {}),  # 대문자는 대문자(대소문자 구분)
    ("pair", "(3, 1)", "a=3, b=1", "x=3, y=1", {"equations": ["a + b - 4", "a - b - 2"]}),
    ("pair", "(3, 1)", "a=3 b=1", "b=3, a=1", {"equations": ["a + b - 4", "a - b - 2"]}),
    ("range", "t > 3", "t>3", "x > 3", {"inequality": "2*t > 6"}),  # 범위 문자는 정답에서
    ("range", "t <= 2", "2 ≥ t", "t ≥ 2", {"inequality": "t + 1 <= 3"}),
]


@pytest.mark.parametrize(("kind", "answer", "student", "control", "fields"), CASES)
def test_new_notation_is_correct_and_control_stays_wrong(
    kind: str, answer: str, student: str, control: str, fields: dict[str, object]
) -> None:
    assert _judge(kind, answer, student, **fields) is True
    assert _judge(kind, answer, control, **fields) is False  # 뒤집히지 않는다


def test_every_new_notation_has_a_control() -> None:
    # 표기 넷(위첨자 · √ · π · 대문자)과 문자 둘(순서쌍 · 범위)이 대조군과 함께 있다(공허한 통과 방지)
    students = "".join(case[2] for case in CASES)
    for mark in ("²", "⁻", "√", "π", "X"):
        assert mark in students, mark
    assert {case[0] for case in CASES} == {"number", "pair", "range", "expression"}


@pytest.mark.parametrize("text", ["모르겠어요", "엑스+1", "x+일"])
def test_non_ascii_words_are_unreadable_not_symbols(
    text: str, caplog: pytest.LogCaptureFixture
) -> None:
    # 허용 문자 목록을 없앴어도 한글 말은 식이 아니다 — 안전 파서가 낱자를 기호로 읽지 않게 막는다
    caplog.set_level(logging.INFO, logger="golden.core.grade")
    assert _judge("expression", "x + 1", text) is False
    assert "예외=ValueError" in caplog.text


def test_formula_letters_come_from_problem_fields() -> None:
    assert grade.formula_letters({"equations": "['2*p + q - 7', 'p + q - 5']"}) == ("p", "q")
    assert grade.formula_letters({"inequality": "3 - 2*t >= -9"}) == ("t",)
    assert grade.formula_letters({"expression": "3*m*(2*n + 1)"}) == ("m", "n")
    assert grade.formula_letters({"stem": "본문만"}) == ()


def test_problem_field_errors_are_not_swallowed_as_wrong_answers() -> None:
    # 문항 데이터가 틀린 것은 학생 오답이 아니다 — 판정 전에 올라간다
    with pytest.raises(ValueError):
        _judge("pair", "(3, 1)", "(3, 1)", equations=["x + (y"])
