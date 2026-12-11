"""S63 core 비교기 4종 단위 테스트(인용 F-Q3) — `golden.core.grade`.

특성화 90케이스(`characterization/test_grade_90.py`)는 옛 코드와 같은지를 본다. 여기서는 비교기마다
경계를 하나씩 찌른다: 부등호 방향 · 경계 포함 · 순서쌍 순서 · 허용 오차 · 마지막 `=` 규칙의 적용 범위 ·
식의 「정리 필요」 분기 · 답 유형이 단원에 없을 때. `expression`의 「정리 필요」는 S73 전까지 쓰는 단원이
없지만(지시문 할 일 ④) 여기서 고정한다.
"""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from golden.core import grade
from golden.core.contract import ANSWER_TYPES, UnitSpec, read_problems
from golden.core.loader import load_all


def _spec(*kinds: str) -> UnitSpec:
    """답 유형만 정한 단원(폴더는 실제 첫 단원 것을 빌린다 — 비교기는 폴더를 읽지 않는다)."""
    specs = load_all()
    return replace(specs[sorted(specs)[0]], answer_types=tuple(kinds))


def _p(kind: str, answer: str) -> dict[str, object]:
    """비교기가 읽는 칸만 있는 문항. `pair`는 CONTRACT 2-1대로 식 칸이 있다(문자 x·y — S63R)."""
    problem: dict[str, object] = {"id": "T-01", "answer_kind": kind, "answer": answer}
    if kind == "pair":
        problem["equations"] = ["x + y - 5", "x - y + 1"]
    return problem


def test_comparator_keys_are_the_four_answer_types() -> None:
    assert tuple(grade.COMPARATORS) == ANSWER_TYPES


# ── number ──


@pytest.mark.parametrize(
    ("student", "answer", "expected"),
    [
        ("-3/4", "-0.75", True),
        ("1.5", "3/2", True),
        ("답: -12요", "-12", True),
        ("－１２", "-12", True),  # 전각
        ("−12", "-12", True),  # U+2212 빼기
        ("-3+4=1", "1", True),  # 풀이식=답 — 마지막 = 뒤만 본다
        ("1=-2", "1", False),  # 마지막 = 뒤(-2)만 보므로 앞의 1은 무시된다
        ("0.333333", "1/3", False),  # 허용 오차 1e-9 밖
        # nsimplify가 10자리 순환소수를 1/3로 바꿔 정답이 된다 — 옛 코드도 같다(특성화 대상 동작 · 고치지 않음)
        ("0.3333333333", "1/3", True),
        ("x", "3", False),  # 변수가 남으면 수가 아니다
        ("열둘", "12", False),  # 읽지 못하면 오답(한글 수 읽기는 옛 코드에 없다)
    ],
)
def test_number(student: str, answer: str, expected: bool) -> None:
    assert grade.is_correct(_spec("number"), _p("number", answer), student) is expected


# ── pair ──


@pytest.mark.parametrize(
    ("student", "answer", "expected"),
    [
        ("(2, 3)", "(2, 3)", True),
        ("x=2, y=3", "(2, 3)", True),
        ("x = 2 y = 3", "(2, 3)", True),
        ("2，3", "(2, 3)", True),  # 전각 쉼표
        ("(0.5, -1)", "(1/2, -1)", True),
        ("(3, 2)", "(2, 3)", False),  # 순서 고정
        ("(2, 3, 4)", "(2, 3)", False),  # 성분 셋
        ("3", "(2, 3)", False),  # 성분 하나
        ("y=3", "(2, 3)", False),  # 마지막 = 규칙을 쓰지 않는다 — 3으로 읽히지 않는다
    ],
)
def test_pair(student: str, answer: str, expected: bool) -> None:
    assert grade.is_correct(_spec("pair"), _p("pair", answer), student) is expected


# ── range ──


@pytest.mark.parametrize(
    ("student", "answer", "expected"),
    [
        ("x > 3", "x > 3", True),
        ("3 < x", "x > 3", True),  # 방향을 뒤집어 쓴 같은 구간
        ("x ≥ -1", "x >= -1", True),
        ("x ⩾ -1", "x >= -1", True),
        ("x => 4", "x >= 4", True),
        ("x =< 2", "x <= 2", True),
        ("x > 3.0", "x > 3", True),
        ("답: x<=2요", "x <= 2", True),
        ("x >= 3", "x > 3", False),  # 경계 포함 여부
        ("x < 3", "x > 3", False),  # 부등호 방향
        ("x > -3", "x > 3", False),  # 경계 값
        ("2x > 6", "x > 3", False),  # 풀기 전 부등식
        ("x < 3 < 5", "x < 3", False),  # 부등호 둘
        ("3", "x > 3", False),  # 부등식 꼴이 아님
    ],
)
def test_range(student: str, answer: str, expected: bool) -> None:
    assert grade.is_correct(_spec("range"), _p("range", answer), student) is expected


# ── expression ──


@pytest.mark.parametrize(
    ("student", "answer", "verdict"),
    [
        ("2x+3", "2*x + 3", "correct"),
        ("y = 3 + 2x", "2*x + 3", "correct"),
        ("2(x+1)", "2*x + 2", "correct"),  # SymPy가 읽으면서 전개 — 정리된 것으로 본다
        ("x^2-1", "x**2 - 1", "correct"),
        ("(x+1)(x-1)", "x**2 - 1", "needs_tidy"),  # 동치 · 전개 전
        ("(x+1)^2", "x^2 + 2x + 1", "needs_tidy"),
        # 약분 전 분수식 — expand만으로는 동치를 못 본다(옛 코드는 simplify라 정답 · 리뷰 [중])
        ("(x^2-1)/(x-1)", "x + 1", "needs_tidy"),
        ("x^2+1", "x**2 - 1", "wrong"),
        ("2x+4", "2*x + 3", "wrong"),
    ],
)
def test_judge_expression(student: str, answer: str, verdict: str) -> None:
    assert grade.judge_expression(student, answer) == verdict
    # is_correct에서는 「정리 필요」가 오답이다(S65R — 문항 식을 옮기기만 한 답이 정답이 되던 구멍)
    expected = verdict == "correct"
    assert grade.is_correct(_spec("expression"), _p("expression", answer), student) is expected


# ── 진입점 ──


def test_answer_kind_outside_unit_is_a_caller_error() -> None:
    with pytest.raises(ValueError, match="답 유형"):
        grade.is_correct(_spec("number"), _p("range", "x > 3"), "x > 3")


def test_unit_id_does_not_change_the_verdict() -> None:
    # 단원 ID를 보지 않는다 — 같은 답 유형이면 어느 단원 이름을 달아도 같은 판정
    problem = _p("number", "3")
    for name in ("a", "b"):
        spec = replace(_spec("number"), unit_id=name, name_ko=name)
        assert grade.is_correct(spec, problem, "3") is True
        assert grade.is_correct(spec, problem, "4") is False


def test_parse_failure_logs_exception_type(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="golden.core.grade")
    assert grade.is_correct(_spec("number"), _p("number", "3"), "모르겠어요") is False
    assert "예외=ValueError" in caplog.text  # 침묵 실패 금지 — 타입명을 남긴다


@pytest.mark.parametrize("error", grade.UNREADABLE_ERRORS)
def test_unreadable_errors_become_wrong_with_type_logged(
    error: type[BaseException], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # 목록에 있는 예외는 오답으로 내리고 타입명을 남긴다
    def boom(_s: str, _a: str, _letters: tuple[str, ...]) -> bool:
        raise error("x")

    monkeypatch.setitem(grade.COMPARATORS, "number", boom)  # type: ignore[index]
    caplog.set_level(logging.INFO, logger="golden.core.grade")
    assert grade.is_correct(_spec("number"), _p("number", "3"), "3") is False
    assert f"예외={error.__name__}" in caplog.text


# 무작위 입력 4만 건(S63)에서 실제로 이 예외를 낸 입력 — 목록(`UNREADABLE_ERRORS`)과 무관하게 고정한다.
# 목록에서 하나를 빼면 그 입력이 오답 대신 예외로 올라가 이 테스트가 빨개진다(뮤테이션 M12).
@pytest.mark.parametrize(
    ("student", "answer", "error_name"),
    [
        ("7/(x-x)", "-8", "TypeError"),
        ("11×·48()", "11", "OverflowError"),
        ("3÷/(x-x)", "3", "ZeroDivisionError"),
        ("x+", "3", "UnsafeExpressionError"),
    ],
)
def test_real_unreadable_inputs_are_wrong_not_raised(
    student: str, answer: str, error_name: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="golden.core.grade")
    assert grade.is_correct(_spec("number"), _p("number", answer), student) is False
    assert f"예외={error_name}" in caplog.text


def test_errors_outside_the_list_are_not_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    # 목록 밖(예: KeyError)은 삼키지 않는다 — 조용한 실패 게이트(RS-G2)가 넓은 except를 막는 이유
    def boom(_s: str, _a: str, _letters: tuple[str, ...]) -> bool:
        raise KeyError("x")

    monkeypatch.setitem(grade.COMPARATORS, "number", boom)  # type: ignore[index]
    with pytest.raises(KeyError):
        grade.is_correct(_spec("number"), _p("number", "3"), "3")


def test_overlong_input_is_wrong_without_parsing() -> None:
    assert grade.is_correct(_spec("number"), _p("number", "1"), "1" + "+0" * 60) is False


def test_cli_grades_one_real_problem(capsys: pytest.CaptureFixture[str]) -> None:
    specs = load_all()
    folder = sorted(specs)[0]
    problem = read_problems(specs[folder].root)[0]
    assert grade.main([folder, problem["id"], problem["answer"]]) == 0
    assert capsys.readouterr().out.strip() == "정답"


@pytest.mark.parametrize(
    "argv",
    [[], ["only-one"], ["no-such-unit", "X-01", "1"]],
)
def test_cli_rejects_bad_arguments(argv: list[str]) -> None:
    assert grade.main(argv) == 2


def test_cli_rejects_unknown_problem() -> None:
    folder = sorted(load_all())[0]
    assert grade.main([folder, "NO-SUCH-ID", "1"]) == 2


def test_every_unit_problem_grades_its_own_answer_correct() -> None:
    # S73 코어 갭: 문자 x만 읽던 파서가 네 번째 단원 18문항(a·b·y·m·n)을 못 읽었다 — 폴더마다 전 문항을 본다
    for spec in load_all().values():
        for problem in read_problems(spec.root):
            assert grade.is_correct(spec, problem, problem["answer"]), (spec.unit_id, problem["id"])
