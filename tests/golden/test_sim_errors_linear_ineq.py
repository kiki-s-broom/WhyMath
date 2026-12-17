"""S58 주입기 일차부등식 규칙(분기 B5 3단원째) — `golden.sim.errors`의 부등식 표(인용 F-Q1).

무엇을 고정하는가(지시문 S58 할 일 ②)
1. 규칙별 계산을 손으로 만든 부등식 문자열로 확인한다(문항이 아니라 시험 입력이다):
   M0564·M0028 음수 계수일 때 방향만 반대 · 양수 계수면 None / M0565 이항마다 뒤집고 음수 나눗셈은
   그대로(상쇄되면 None) / M0021 이항 부호 안 바꿈 → 경계가 달라짐 / M0022 분수·소수 계수일 때만 /
   M0023 언제나 None.
2. 결정성 · 틀린 답은 정답과 같은 집합이 아니다(SymPy 안전 진입점 `range_answer`로 대조).
3. S57 실제 후보(V4까지 간 44개)를 문항 줄로 바꿔 주입 답이 하나 이상인 후보 수를 센다(정보 —
   과반이면 통과). 확정 30문항 파일이 생기면 30개 모두 주입 답이 하나 이상(P3가 멈추지 않게).
4. 단원 분기 경계: 부등식 오개념은 일차함수·연립 문항에 None · 부등식 문항에 다른 단원 입력은 None ·
   어느 표에도 없는 입력은 ValueError · 파일과 코드의 ID 집합이 다르면 읽기에서 멈춘다.
5. 일차식 파서는 SymPy 파서를 부르지 않는다(CAS 진입점 거버넌스) — 부등식 정답이 후보 답과 같다.

S68: 옛 주입기의 부등식 표(`LINEAR_INEQ_RULES` · `load_linear_ineq_table`)를 지웠다. 같은 기대값을 core
주입기(`golden.core.sim.errors` + 부등식 단원 폴더 `error_rules.yaml`)에 건다. 지운 코드 자체를 겨누던
테스트 하나(오개념 파일과 코드 표 대조 — 4번 끝)는 지웠다 — core에서 표는 데이터이고 망가진 표는
`test_core_errors.py::test_broken_rule_table_stops`가 막는다. 러너(`run.pick_injection`)는 S68부터 문항을
단원 폴더에서 ID로 찾으므로(core 원본 문항) 러너 테스트는 시험 입력이 아니라 확정 문항으로 본다.
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from golden.core.loader import load_all
from golden.core.sim import errors as core

from golden import problems as problem_bank
from golden.content import range_answer
from golden.sim import run

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CONTENT = _REPO_ROOT / "golden" / "content" / "linear_ineq"
_SPECS = load_all()
_LI = _SPECS["linear_ineq"]
_LF = _SPECS["linear_fn"]


class _Adapter:
    """옛 `golden.sim.errors` 이름 → core 값(S68 · 값을 손으로 적지 않는다)."""

    LINEAR_INEQ_INPUTS = core.inputs_for(_LI)
    LINEAR_INEQ_RULES = frozenset(core.rules(_LI))
    LINEAR_INEQ_OP = "OP_00"  # 부등식 규칙은 OP 분류가 없다(옛 `LINEAR_INEQ_OP` · 표의 op_code 칸)
    ALL_INPUTS = core.inputs_for(_LF)
    ALL_MISCONCEPTIONS = tuple(k for k, r in core.rules(_LF).items() if r.records_misconception)
    MISCONCEPTION_RULES = frozenset(ALL_MISCONCEPTIONS)
    WrongAnswer = core.WrongAnswer

    # S62R: 부등식 전용 함수(`_li_info` 등)가 식 구조 무관 식 칸 연산으로 바뀌었다 — 같은 값을 그쪽에서 읽는다
    @staticmethod
    def _ray_text(ray: Any) -> str:
        return core._ray_text("x", ray)

    @staticmethod
    def _li_answer(problem: Any) -> Any:
        """문항 식 칸을 읽어 바른 풀기로 낸 정답 범위(읽지 못하면 ValueError)."""
        return core._solve_form(core._form(problem))

    @staticmethod
    def _scale_lcm(problem: Any) -> list[Any]:
        """`scale_partial`(변형 lcm)의 후보 범위 목록 — 옛 `_li_partial_multiply`."""
        return core.scale_partial(core._form(problem), "lcm")

    @staticmethod
    def inject(problem: Any, mis_id: str) -> core.WrongAnswer | None:
        return core.inject(_SPECS[problem_bank.unit_of(problem)], problem, mis_id)

    @staticmethod
    def topic_misconception(problem: Any) -> str | None:
        return core.topic_misconception(_SPECS[problem_bank.unit_of(problem)], problem)

    @staticmethod
    def inputs_for(problem: Any) -> tuple[str, ...]:
        return core.inputs_for(_SPECS[problem_bank.unit_of(problem)])


e = _Adapter()


def _row(inequality: str, answer: str, mis: list[str] | None = None, pid: str = "LI-T") -> Any:
    """로더와 같은 모양(값을 문자열로)의 부등식 문항 줄 — 시험 입력."""
    return {
        "id": pid,
        "stem": "시험 입력",
        "answer": answer,
        "answer_kind": "range",
        "hint1": "",
        "concept": "[9수02-12]",
        "source": "test",
        "unit": "linear_ineq",
        "inequality": inequality,
        "misconception_ids": str(mis or ["M0564"]),
    }


def _candidate_rows() -> list[Any]:
    """S57 후보 중 V4까지 간 것(검증 보고 `reviewed`)을 문항 줄로."""
    reviewed = json.loads((_CONTENT / "verify_report.json").read_text(encoding="utf-8"))["reviewed"]
    rows: list[Any] = []
    for line in (_CONTENT / "candidates.jsonl").read_text(encoding="utf-8").splitlines():
        cand = json.loads(line)
        if cand["cand_id"] in reviewed:
            rows.append(
                _row(cand["inequality"], cand["answer"], cand["misconception_ids"], cand["cand_id"])
            )
    return rows


def _same_set(inequality: str, answer: str) -> bool:
    """답 문자열의 구간이 부등식의 해 집합과 같은가(SymPy 안전 진입점)."""
    solution = range_answer.solve(range_answer.parse_inequality(inequality))
    return bool(range_answer.parse_answer(answer) == solution)


def _correct(inequality: str) -> str:
    """주입기 파서가 푼 정답(분수로 정확히) — 소수 계수에서 부동소수 경계가 나는 SymPy 경로를 피한다
    (S57 보고: `0.5*x` 꼴에서 `solveset` 경계가 10.0000…이 된다). 정수 계수 입력은 `_same_set`이 따로 대조한다."""
    return e._ray_text(e._li_answer(_row(inequality, "x > 0")))


def _text(problem: Any, mis_id: str) -> str | None:
    wrong = e.inject(problem, mis_id)
    return None if wrong is None else wrong.text


# ── 규칙별 계산(손으로 만든 부등식) ────────────────────────────────────────


@pytest.mark.parametrize(
    ("inequality", "answer", "mis_id", "expected"),
    [
        # 음수 계수 — 경계 그대로 · 방향만 반대 · 포함 그대로
        ("-2*x + 4 > 10", "x < -3", "M0564", "x > -3"),
        ("-2*x + 4 > 10", "x < -3", "M0028", "x > -3"),
        ("x + 1 <= 4*x - 5", "x >= 2", "M0564", "x <= 2"),  # 모은 계수 -3
        # M0565: 이항 1번(상수) + 음수 계수 → 상쇄 None 은 아래 표 · 이항 2번 + 음수 계수 → 반대
        ("-2*x + 5 > x - 1", "x < 2", "M0565", "x > 2"),
        ("2*x + 3 < 9", "x < 3", "M0565", "x > 3"),  # 이항 1번 + 양수 계수 → 뒤집힘
        # M0021: 상수항을 부호 그대로 옮김 → 경계가 달라짐(방향은 바르게)
        ("x + 9 <= 4", "x <= -5", "M0021", "x <= 13"),
        ("-3*x + 5 < 20", "x > -5", "M0021", "x > -25/3"),
        # 왼쪽 상수항이 없으면 오른쪽 x항을 부호 그대로 옮김
        ("3*x <= x + 8", "x <= 4", "M0021", "x <= 2"),
        # M0022: 분모 최소공배수를 곱하되 오른쪽 상수항엔 안 곱함
        ("x/3 + 2 <= 6", "x <= 12", "M0022", "x <= 0"),
        ("(1/2)*x - 3 > (1/3)*x + 1", "x > 24", "M0022", "x > 19"),
        # 소수도 분수로 정확히 — 10을 곱하되 오른쪽 1엔 안 곱함: 5x-20 > 2x+1
        ("0.5*x - 2 > 0.2*x + 1", "x > 10", "M0022", "x > 7"),
        # 오른쪽 상수항이 없으면 왼쪽 상수항에 안 곱함
        ("x/3 - 2 >= x/2", "x <= -12", "M0022", "x <= -2"),
    ],
)
def test_rule_values(inequality: str, answer: str, mis_id: str, expected: str) -> None:
    assert _correct(inequality) == answer  # 시험 입력 자체가 맞는지 먼저
    assert _text(_row(inequality, answer), mis_id) == expected


@pytest.mark.parametrize(
    ("inequality", "answer", "mis_id"),
    [
        ("2*x + 4 > 10", "x > 3", "M0564"),  # 양수 계수 — 정답과 같아 걸리지 않는다
        ("2*x + 4 > 10", "x > 3", "M0028"),
        ("3*x <= 30", "x <= 10", "M0564"),
        ("-2*x + 4 > 10", "x < -3", "M0565"),  # 이항 1번 + 음수 계수 — 두 실수 상쇄
        ("3*x <= 30", "x <= 10", "M0565"),  # 이항 0번 + 양수 계수 — 정답 그대로
        ("3*x <= 30", "x <= 10", "M0021"),  # 옮길 항이 없다
        ("2*x + 4 > 10", "x > 3", "M0022"),  # 계수가 모두 정수
        ("x/2 < x/3 + 0", "x < 0", "M0022"),  # 상수항이 없다(빠뜨릴 항 없음)
        ("-2*x + 4 > 10", "x < -3", "M0023"),  # 0·x 꼴은 나오지 않는다
        ("x/3 + 2 <= 6", "x <= 12", "M0023"),
    ],
)
def test_rule_not_applicable_is_none(inequality: str, answer: str, mis_id: str) -> None:
    assert _correct(inequality) == answer
    assert e.inject(_row(inequality, answer), mis_id) is None


def test_keep_direction_needs_the_collected_coefficient_negative() -> None:
    # 왼쪽 x 계수는 양수지만 오른쪽으로 더 큰 x항이 있다 — 모으면 음수라 걸린다
    assert _text(_row("x + 1 <= 4*x - 5", "x >= 2"), "M0564") == "x <= 2"
    # 왼쪽 x 계수는 음수지만 모으면 양수 — 걸리지 않는다
    assert _text(_row("-x + 1 <= -4*x + 7", "x <= 2"), "M0564") is None


def test_partial_multiply_rule_itself_skips_integer_coefficients() -> None:
    # 정수 계수면 곱하는 수가 1이라 inject의 「정답과 같으면 None」도 같은 결과를 낸다 — 규칙 함수가
    # 스스로 None을 내는지(wrong_answer_rule 「계수가 처음부터 정수인 문항에서는 걸리지 않는다」)를 따로 본다
    assert e._scale_lcm(_row("2*x + 4 > 10", "x > 3")) == []
    assert e._scale_lcm(_row("x/3 + 2 <= 6", "x <= 12")) == [("<=", 0)]


def test_wrong_answer_shape_and_op_code() -> None:
    wrong = e.inject(_row("-2*x + 4 > 10", "x < -3"), "M0564")
    assert wrong == e.WrongAnswer(text="x > -3", op_code="OP_00", misconception_id="M0564")
    assert e.LINEAR_INEQ_OP == "OP_00"


# ── 실제 S57 후보 ───────────────────────────────────────────────────────────


def test_parser_answer_matches_every_candidate_answer() -> None:
    rows = _candidate_rows()
    assert len(rows) == 44  # S57 V4 도달 수(합의 16 + 불일치 28)
    for problem in rows:
        assert e._ray_text(e._li_answer(problem)) == problem["answer"], problem["id"]


def test_candidates_determinism_and_never_correct() -> None:
    produced = 0
    for problem in _candidate_rows():
        for mis_id in e.LINEAR_INEQ_INPUTS:
            first, second = e.inject(problem, mis_id), e.inject(problem, mis_id)
            assert first == second
            if first is None:
                continue
            produced += 1
            assert first.text != problem["answer"], (problem["id"], mis_id)
            assert not _same_set(problem["inequality"], first.text), (problem["id"], mis_id)
            assert first.misconception_id == mis_id and first.op_code == e.LINEAR_INEQ_OP
    assert produced > 44  # 실제로 틀린 답을 만든다(공허한 통과 방지)


def test_most_candidates_get_an_injection() -> None:
    rows = _candidate_rows()
    covered = [p["id"] for p in rows if any(e.inject(p, m) for m in e.LINEAR_INEQ_INPUTS)]
    missing = sorted({p["id"] for p in rows} - set(covered))
    # S58 실측: 44개 중 41개. 빠진 3개(B-005·B-006·B-015)는 `a·x 부등호 c`(a>0 · 옮길 항 없음)라
    # 방향·이항·곱셈 실수가 모두 정답과 같다 — 실패가 아니라 정보(문항이 오개념을 못 끌어낸다)
    assert len(covered) * 2 > len(rows), missing
    assert missing == ["B-005", "B-006", "B-015"]


# ── 단원 분기 경계 ──────────────────────────────────────────────────────────


def test_linear_ineq_table_reads_the_file_in_order() -> None:
    assert e.LINEAR_INEQ_INPUTS == ("M0564", "M0028", "M0565", "M0021", "M0022", "M0023")
    assert set(e.LINEAR_INEQ_INPUTS).isdisjoint(e.MISCONCEPTION_RULES)


def test_runner_reads_the_linear_ineq_table() -> None:
    problem = _row("-2*x + 4 > 10", "x < -3", ["M0028", "M0021"])
    assert e.inputs_for(problem) == e.LINEAR_INEQ_INPUTS
    assert e.topic_misconception(problem) == "M0028"
    # 러너는 단원 폴더의 문항을 ID로 찾는다(S68) — 확정 문항으로 P3·P2 경로를 본다
    confirmed = problem_bank.load_problems("linear_ineq")
    checked = 0
    for real in confirmed:
        topic = e.topic_misconception(real)
        linked = e.inject(real, topic) if topic else None
        if linked is not None:
            assert run.pick_injection(real, "P3", 1) == linked
            checked += 1
        for round_no in (1, 2, 3):
            wrong = run.pick_injection(real, "P2", round_no)
            assert wrong is not None and wrong.misconception_id in e.LINEAR_INEQ_RULES
    assert checked > 0  # 연계 오개념 경로를 실제로 밟았다


def test_other_unit_inputs_on_linear_ineq_are_none_and_typos_raise() -> None:
    problem = _row("-2*x + 4 > 10", "x < -3")
    assert e.inject(problem, e.ALL_MISCONCEPTIONS[0]) is None
    assert e.inject(problem, "OP_02") is None
    assert e.inject(problem, "M0566") is None  # 연립 전용 오개념
    with pytest.raises(ValueError, match="주입할 수 없는 입력"):
        e.inject(problem, "M9999")


def test_linear_ineq_inputs_on_other_units_are_none() -> None:
    linear = problem_bank.load_problems()
    assert e.inputs_for(linear[0]) == e.ALL_INPUTS
    sys_eq = problem_bank.load_problems("sys_eq")
    for mis_id in ("M0564", "M0028", "M0565"):
        assert e.inject(linear[0], mis_id) is None
        assert e.inject(sys_eq[0], mis_id) is None


@pytest.mark.parametrize("text", ["x + y < 3", "1 < x < 3", "x = 3", "x*x > 1", "x > "])
def test_inequality_parser_rejects(text: str) -> None:
    with pytest.raises(ValueError):
        e._li_answer(_row(text, "x > 0"))


def test_inequality_letter_comes_from_the_field() -> None:
    # S62R: 문자는 식 칸에서 셈한다(옛 파서는 x만 알았다 · DESIGN 6-1 G1) — 범위 하나면 읽는다
    assert e._li_answer(_row("2*z > 1", "z > 1/2")) == (">", Fraction(1, 2))


# ── 확정 30문항(파일이 생긴 뒤) ─────────────────────────────────────────────


def test_every_confirmed_problem_gets_an_injection_for_p3() -> None:
    # S68: 확정 30문항은 단원 폴더에 있다(옛 `golden/data` 경로 대기 skip을 지웠다 — 파일은 S58 뒤로 늘 있다)
    problems = problem_bank.load_problems("linear_ineq")
    assert len(problems) == 60  # S77: 4단계 60문항(30 + 이어 붙인 30)
    for problem in problems:
        wrong = run.pick_injection(problem, "P3", 1)
        assert wrong is not None, problem["id"]
        assert wrong.misconception_id in e.LINEAR_INEQ_RULES
        assert not _same_set(problem["inequality"], wrong.text), problem["id"]
