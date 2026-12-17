"""S40 주입기 연립방정식 규칙(분기 B5) — `golden.sim.errors`의 연립 표(인용 F-Q1).

무엇을 고정하는가(지시문 S40 할 일 2·5)
1. 같은 (문항, 오개념) 입력 → 같은 틀린 답(결정성).
2. 30문항 × 연립 오개념 9건에서 정답과 같은 출력 0건, 그리고 낸 답이 두 식을 모두 만족하지 않는다.
3. 30문항 모두 주입 답이 하나 이상 있다(P3는 주입 답이 없으면 러너가 멈춘다).
4. 규칙별 계산을 합성 문항으로 확인한다(데이터와 무관한 고정 예).
5. 단원 분기 경계: 연립 오개념은 일차함수 문항에 None · 연립 문항에 일차함수 입력은 None ·
   어느 표에도 없는 입력은 ValueError · 일차함수 입력 목록은 1단계 그대로.
6. 연립 오개념 파일과 코드 규칙의 ID 집합이 다르면 읽기에서 멈춘다.
7. 단원 로더(S41이 S40의 임시 `GOLDEN_PROBLEMS_PATH`를 대체)가 연립 30문항을 읽는다.
일차함수 규칙 회귀는 1단계 테스트(`test_sim_errors.py` 등)가 그대로 맡는다.

S68: 옛 주입기의 연립 표(`SYS_EQ_RULES` · `UNIT_RULE_TABLES` · `load_sys_eq_table`)를 지웠다. 같은 기대값을
core 주입기(`golden.core.sim.errors` + 연립 단원 폴더 `error_rules.yaml`)에 건다. 지운 코드 자체를 겨누던
두 테스트(표가 딕셔너리 둘인지 · 오개념 파일과 코드 표 대조)는 지웠다 — core에서 표는 데이터이고 망가진
표는 `test_core_errors.py::test_broken_rule_table_stops`가 막는다. 6번은 그래서 core 쪽 테스트가 맡는다.
"""

from __future__ import annotations

import ast
from fractions import Fraction

import pytest
import sympy
from golden.core.loader import load_all
from golden.core.sim import errors as core

from golden import problems as problem_bank
from golden.sim import run

_SPECS = load_all()
_SE = _SPECS["sys_eq"]
_LF = _SPECS["linear_fn"]


class _Adapter:
    """옛 `golden.sim.errors` 이름 → core 값(S68 · 값을 손으로 적지 않는다)."""

    SYS_EQ_INPUTS = core.inputs_for(_SE)
    SYS_EQ_RULES = frozenset(core.rules(_SE))
    SYS_EQ_OP = "OP_00"  # 연립 규칙은 OP 분류가 없다(옛 `SYS_EQ_OP` · 표의 op_code 칸)
    ALL_INPUTS = core.inputs_for(_LF)
    ALL_MISCONCEPTIONS = tuple(k for k, r in core.rules(_LF).items() if r.records_misconception)

    @staticmethod
    def _line(text: str) -> tuple[Fraction, Fraction, Fraction]:
        """식 칸 한 식 → (x 계수, y 계수, 우변 상수) — S62R: core 식 칸 읽기(`_side`)로 읽는다."""
        (a, b), constant = core._side(core._tree(text), tuple(sympy.symbols("x y")))
        return a, b, -constant

    @staticmethod
    def inject(problem: dict[str, str], mis_id: str) -> core.WrongAnswer | None:
        return core.inject(_SPECS[problem_bank.unit_of(problem)], problem, mis_id)

    @staticmethod
    def topic_misconception(problem: dict[str, str]) -> str | None:
        return core.topic_misconception(_SPECS[problem_bank.unit_of(problem)], problem)

    @staticmethod
    def inputs_for(problem: dict[str, str]) -> tuple[str, ...]:
        return core.inputs_for(_SPECS[problem_bank.unit_of(problem)])

    unit_of = staticmethod(problem_bank.unit_of)


e = _Adapter()


def _sys_problems() -> list[dict[str, str]]:
    """로더와 같은 모양(값을 문자열로) — 러너가 받는 문항과 같다(S68: 단원 폴더에서 읽는다)."""
    return problem_bank.load_problems("sys_eq")


def _synthetic(equations: list[str], answer: str, pid: str = "SE-T") -> dict[str, str]:
    return {
        "id": pid,
        "stem": "합성 문항",
        "answer": answer,
        "answer_kind": "pair",
        "hint1": "",
        "concept": "[9수02-13]",
        "source": "test",
        "unit": "sys_eq",
        "equations": str(equations),
        "misconception_ids": "['M0029']",
    }


def _pair(text: str) -> tuple[Fraction, Fraction]:
    left, right = text.strip("()").split(",")
    return Fraction(left.strip()), Fraction(right.strip())


def _satisfies(equations: list[str], pair: tuple[Fraction, Fraction]) -> bool:
    x, y = sympy.symbols("x y")
    values = {x: sympy.Rational(pair[0]), y: sympy.Rational(pair[1])}
    return all(
        sympy.simplify(sympy.parse_expr(eq, local_dict={"x": x, "y": y}).subs(values)) == 0
        for eq in equations
    )


# ── 결정성 · 정답과 다름 ────────────────────────────────────────────────────


def test_same_input_same_wrong_answer() -> None:
    for problem in _sys_problems():
        for mis_id in e.SYS_EQ_INPUTS:
            first = e.inject(problem, mis_id)
            second = e.inject(problem, mis_id)
            assert first == second


def test_no_wrong_answer_equals_the_answer_or_solves_both() -> None:
    produced = 0
    for problem in _sys_problems():
        equations = ast.literal_eval(problem["equations"])
        for mis_id in e.SYS_EQ_INPUTS:
            wrong = e.inject(problem, mis_id)
            if wrong is None:
                continue
            produced += 1
            assert wrong.text != problem["answer"], (problem["id"], mis_id)
            assert _pair(wrong.text) != _pair(problem["answer"]), (problem["id"], mis_id)
            assert not _satisfies(equations, _pair(wrong.text)), (problem["id"], mis_id)
            assert wrong.misconception_id == mis_id and wrong.op_code == e.SYS_EQ_OP
    assert produced > 30  # 30문항에서 실제로 틀린 답을 만든다(공허한 통과 방지)


def test_every_problem_gets_an_injection_for_p3() -> None:
    for problem in _sys_problems():
        wrong = run.pick_injection(problem, "P3", 1)
        assert wrong is not None, problem["id"]
        assert wrong.misconception_id in e.SYS_EQ_RULES


def test_p2_round_robin_reads_the_sys_eq_table() -> None:
    """P2는 연계 오개념을 먼저 보지 않고 crc 시작점부터 단원 입력 표를 돈다 — 그 표가 연립 표여야 한다."""
    for problem in _sys_problems():
        for round_no in (1, 2, 3):
            wrong = run.pick_injection(problem, "P2", round_no)
            assert wrong is not None, (problem["id"], round_no)
            assert wrong.misconception_id in e.SYS_EQ_RULES


def test_p3_prefers_the_problems_linked_misconception() -> None:
    hits = 0
    for problem in _sys_problems():
        topic = e.topic_misconception(problem)
        assert topic is None or topic in e.SYS_EQ_RULES
        linked = e.inject(problem, topic) if topic else None
        if linked is not None:
            hits += 1
            assert run.pick_injection(problem, "P3", 2) == linked
    assert hits > 0


# ── 규칙별 계산(합성 문항) ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("equations", "answer", "mis_id", "expected"),
    [
        # 한 식만: 첫째 식 x+y=5에서 y=0 → x=5
        (["x + y - 5", "x - y - 1"], "(3, 2)", "M0029", "(5, 0)"),
        # 이항 부호: 2x+y=7 → x=(7+y)/2를 x-y=2에 넣으면 y=3, x=5
        (["2*x + y - 7", "x - y - 2"], "(3, 1)", "M0021", "(5, 3)"),
        # 한 변에만 곱함: 2x+3y=12의 좌변에만 -2/3을 곱해 3x-2y=5와 빼면 x=(12-5)/(-4/3-3)
        (["2*x + 3*y - 12", "3*x - 2*y - 5"], "(3, 2)", "M0566", "(-21/13, -64/13)"),
        # 한 항 빠뜨림: x/2+y/3=2에 6을 곱하되 우변엔 안 곱함 → 3x+2y=2와 x-y=-1
        (["(1/2)*x + (1/3)*y - 2", "x - y + 1"], "(2, 3)", "M0022", "(0, 1)"),
        # 뒷항 분배 누락: 2(x+1)+y=9 → 2x+1+y=9 와 x-y=0
        (["2*(x + 1) + y - 9", "x - y"], "(7/3, 7/3)", "M0017", "(8/3, 8/3)"),
        # 음수 분배: -2(x-3)+y=5 → -2x-6+y=5 와 x+y=8
        (["-2*(x - 3) + y - 5", "x + y - 8"], "(3, 5)", "M0018", "(-1, 9)"),
        # 빼기 뒤 괄호(앞 부호를 괄호 앞 수로): 2x-(y-3)=7 → 2x-y-3=7 와 x+y=8
        (["2*x - (y - 3) - 7", "x + y - 8"], "(4, 4)", "M0018", "(6, 2)"),
    ],
)
def test_rule_values(equations: list[str], answer: str, mis_id: str, expected: str) -> None:
    wrong = e.inject(_synthetic(equations, answer), mis_id)
    assert wrong is not None and wrong.text == expected


@pytest.mark.parametrize(
    ("equations", "answer", "mis_id"),
    [
        (["x + y - 7", "x - y - 3"], "(5, 2)", "M0566"),  # y 계수가 이미 반대 — 곱할 필요 없음
        (["2*x + y - 7", "x + y - 5"], "(2, 3)", "M0022"),  # 분수 계수 없음
        (["2*x + y - 7", "x + y - 5"], "(2, 3)", "M0017"),  # 괄호 없음
        (["2*(x + 1) + y - 9", "x - y"], "(7/3, 7/3)", "M0018"),  # 괄호 앞이 양수
        (["x + y - 5", "x - y - 5"], "(5, 0)", "M0029"),  # 정답의 y가 0 — 정답과 같아 걸리지 않음
        (["x + y - 5", "x - y - 1"], "(3, 2)", "M0228"),  # 해가 하나뿐 — 적용 대상 아님
        (["x + y - 5", "x - y - 1"], "(3, 2)", "M0571"),
        (["x + y - 5", "x - y - 1"], "(3, 2)", "M0023"),
    ],
)
def test_rule_not_applicable_is_none(equations: list[str], answer: str, mis_id: str) -> None:
    assert e.inject(_synthetic(equations, answer), mis_id) is None


# ── 식 칸 읽기(S62R: 채점기와 같은 안전 진입점 + 일차 꼴) ─────────────────────


def test_linear_parser_matches_sympy_on_all_equations() -> None:
    x, y = sympy.symbols("x y")
    for problem in _sys_problems():
        for text in ast.literal_eval(problem["equations"]):
            a, b, c = e._line(text)
            expected = sympy.expand(sympy.parse_expr(text, local_dict={"x": x, "y": y}))
            assert sympy.expand(a * x + b * y - c - expected) == 0, (problem["id"], text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "0.1*x + 0.25*y - 1",
            (Fraction(1, 10), Fraction(1, 4), Fraction(1)),
        ),  # 소수는 정확한 분수
        ("-(x - 3)", (Fraction(-1), Fraction(0), Fraction(-3))),
        ("2*(x + 1)/3 - y", (Fraction(2, 3), Fraction(-1), Fraction(-2, 3))),
    ],
)
def test_linear_parser_values(text: str, expected: tuple[Fraction, Fraction, Fraction]) -> None:
    assert e._line(text) == expected


@pytest.mark.parametrize("text", ["x*y - 1", "x/y", "x**2", "2*z + 1", "(x + 1", "x + y -"])
def test_linear_parser_rejects_non_linear_or_broken(text: str) -> None:
    with pytest.raises(ValueError):
        e._line(text)


# ── 단원 분기 경계 ──────────────────────────────────────────────────────────


def test_unit_tables_are_disjoint() -> None:
    # S68: 옛 `UNIT_RULE_TABLES` 대신 단원 폴더 두 표 — 연립 입력과 일차함수 입력은 겹치지 않는다
    assert set(e.SYS_EQ_INPUTS).isdisjoint(e.ALL_INPUTS)


def test_linear_problems_are_untouched() -> None:
    linear = problem_bank.load_problems()
    assert all(e.unit_of(p) == "linear_fn" for p in linear)
    assert e.inputs_for(linear[0]) == e.ALL_INPUTS
    for mis_id in e.SYS_EQ_INPUTS:
        assert e.inject(linear[0], mis_id) is None


def test_linear_inputs_on_sys_eq_are_none_and_typos_raise() -> None:
    problem = _sys_problems()[0]
    assert e.inputs_for(problem) == e.SYS_EQ_INPUTS
    assert e.inject(problem, e.ALL_MISCONCEPTIONS[0]) is None
    assert e.inject(problem, "OP_02") is None
    with pytest.raises(ValueError, match="주입할 수 없는 입력"):
        e.inject(problem, "M9999")


# ── 단원 로더(S41 · S40 임시 덮어쓰기를 대체) ───────────────────────────────


def test_unit_loader_reads_sys_eq() -> None:
    assert problem_bank.load_problems()[0]["id"].startswith("LF-")
    loaded = problem_bank.load_problems("sys_eq")
    assert len(loaded) == 60 and loaded[0]["id"] == "SE-01"  # S77: 4단계 60문항(30 + 이어 붙인 30)
    assert problem_bank.unit_spec("sys_eq").root == _SE.root  # S68: 문항 출처는 단원 폴더
    assert e.unit_of(loaded[0]) == "sys_eq"
