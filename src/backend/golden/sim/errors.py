"""오개념 주입기(S17) — 문항과 오개념 ID를 받아 그 오개념을 가진 학생이 낼 틀린 답을 만든다.

LLM을 부르지 않는다. 규칙만 쓰고, 같은 (문항, 오개념) 입력에는 언제나 같은 틀린 답이 나온다
(M3 판정 오류율·오개념 검출률을 재려면 답이 흔들리면 안 된다 — 지시서 S17 목적).

흐름: 오개념 ID → (OP 코드, 변형 이름) 목록 → 문항 유형에 맞는 변형 규칙 → 후보 답 → 채점기로 확인.

- 오개념 ID는 `data/corpus/misconceptions_v1/misconceptions.json`에서 센 일차함수분 8건
  (`subunit=일차함수` 또는 성취기준 `[9수02-14/15/16]`)과 선행 부호 오개념 3건이다.
  표는 `golden/data/misconceptions_lf.json`(S26이 코퍼스에서 추출 · 11건)에서 읽는다.
  옛 로더(`whymath_backend.l1.misconception`)는 쓰지 않는다(LEGACY_MANIFEST · 새 import 금지).
- DB에 짝이 없는 OP 코드(OP_05·OP_06)는 오개념 ID 자리에 OP 코드를 그대로 넣어 부른다
  (`inject(problem, "OP_05")`). 이때 돌려주는 `misconception_id`는 None이다.
- 문항 유형에 맞지 않으면 None을 돌려주고, 부르는 쪽(S19 러너)이 다른 오개념을 고른다.
- 만든 답을 `grade.is_correct`로 채점해 정답이면 같은 규칙의 다음 후보(한 단계 더)를 쓰고,
  그것도 정답이면 None이다. 그래서 돌려주는 답은 언제나 오답이다.

OP 코드 정본은 `golden.sim.seed_extract.OP_CODES`(설명 `golden/sim/op_codes.md`)다.
실행(저장소의 src/backend 폴더에서) — 30문항 × 입력 전부 표를 CSV로 쓴다:
    python -m golden.sim.errors --csv ../../golden/reports_phase1/S17/injection_table.csv
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import math
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import sympy

from golden import grade
from golden.eval.misconception import answers_path
from golden.problems import Problem, load_problems
from golden.sim.seed_extract import OP_CODES, classify_error

# ──────────────────────────────────────────────────────────────────────
# 오개념 ID → OP 코드 표
# ──────────────────────────────────────────────────────────────────────

# 오개념 표는 `golden/data/misconceptions_lf.json`에서 읽는다
# (S26 · 일차함수분 8건 + 선행 부호 3건 = 11건).
# S17이 이 파일 안 딕셔너리로 두었던 임시 표를 S26이 파일로 옮겼다 — 주입기 동작은 그대로다
# (`test_sim_errors.py::test_committed_table_matches_code`가 S17 표 CSV와 글자 단위로 대조).
# 파일 칸: mis_id · statement · student_wrong_thinking · distractor_rule · op_code
# (주입기 규칙 순서의 OP 코드 목록 — 빈 목록 = 30문항 어디에도 맞는 규칙이 없다)
# · standard_code · source
MISCONCEPTIONS_LF_PATH = (
    Path(__file__).resolve().parents[4] / "golden" / "data" / "misconceptions_lf.json"
)

# 일차함수분과 선행 오개념을 가르는 성취기준 접두(중2 함수 = [9수02-…] · 중1 정수 = [9수01-…])
_LF_STANDARD_PREFIX = "[9수02-"

# OP 코드만으로 부를 수 있는 코드(OP_00 미분류는 만들 수 없다)
INJECTABLE_OPS: tuple[str, ...] = tuple(code for code in OP_CODES if code != "OP_00")

# 부호 변형 이름 — 계산 과정의 어느 단계에서 부호를 틀리는가
MUL_NEG = "mul_neg"  # (−)×(−)=(−) · (−)÷(−)=(−)
SUB_NEG = "sub_neg"  # a−(−b)를 a−b로
SUB_NEG_NEG = "sub_neg_neg"  # (−a)−(−b)를 (−a)−b로(빼지는 수도 음수일 때만)
FLIP = "flip"  # 정답과 부호만 반대

# OP_01(부호) 오개념의 계산 단계 변형 — 파일에는 OP 코드까지만 있고, 어느 단계에서 부호를 틀리는지는
# 틀린 답을 만드는 규칙이라 주입기가 가진다. 파일의 OP_01 오개념이 여기 없으면 읽기에서 멈춘다.
SIGN_VARIANTS: dict[str, str] = {
    "M0001": MUL_NEG,  # 음수 곱셈 — (−)×(−)=(−)
    "M0002": SUB_NEG,  # 음수 뺄셈 — 3−(−5)=3−5=−2
    "M0548": SUB_NEG_NEG,  # (−)−(−) 같은 부호 처리에서 실수
}

# 파일의 op_code 순서에 담긴 뜻(S17 표에서 옮김 — JSON에는 주석을 둘 수 없어 여기 남긴다):
# - M0568(기울기 a·b 역할 바꿈 · Δx/Δy 뒤집음)은 OP_03(뒤집음)을 먼저, OP_04를 다음에 해 본다.
#   S20 반복: 전에는 OP_04를 먼저 해 봐서 OP_04가 되는 문항(식에서 읽기·식 세우기)에서는 OP_03이
#   한 번도 나오지 않았다. 역할 바꿈(OP_04)은 M0034가 이미 맡고 있어 M0568만의 몫은 뒤집음이다.
# - M0409(하나의 x에 여러 y)·M0567(다가 대응을 함수로 봄 등)은 빈 목록이다
#   — 함수 판별 문항이 30문항에 없다.


def load_misconception_table(
    path: Path = MISCONCEPTIONS_LF_PATH,
) -> tuple[tuple[str, ...], tuple[str, ...], dict[str, tuple[tuple[str, str | None], ...]]]:
    """오개념 파일 → (일차함수분 ID들, 선행 부호 ID들, 오개념 ID → (OP 코드, 변형 이름) 목록).

    파일 순서를 그대로 지킨다(주입 표·CSV 순서가 여기에 기댄다).
    틀린 파일은 조용히 빈 표로 두지 않고 멈춘다 — 빈 표는 "오개념 없음"과 구별되지 않아
    주입기 전체가 OP 코드만으로 도는 것을 숨긴다.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw.get("misconceptions") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"오개념 파일에 misconceptions 목록이 없다: {path}")
    if raw.get("count") != len(rows):
        raise ValueError(
            f"오개념 파일 count({raw.get('count')})와 실제 건수({len(rows)})가 다르다: {path}"
        )
    linear: list[str] = []
    prerequisite: list[str] = []
    rules: dict[str, tuple[tuple[str, str | None], ...]] = {}
    for row in rows:
        mis_id = str(row["mis_id"])
        if mis_id in rules:
            raise ValueError(f"오개념 ID 중복: {mis_id}")
        steps: list[tuple[str, str | None]] = []
        for op in row["op_code"]:
            if op not in INJECTABLE_OPS:
                raise ValueError(f"{mis_id}: 주입할 수 없는 OP 코드 {op!r}")
            if op == "OP_01":
                if mis_id not in SIGN_VARIANTS:
                    raise ValueError(f"{mis_id}: OP_01인데 부호 변형(SIGN_VARIANTS)이 없다")
                steps.append((op, SIGN_VARIANTS[mis_id]))
            else:
                steps.append((op, None))
        rules[mis_id] = tuple(steps)
        if str(row["standard_code"]).startswith(_LF_STANDARD_PREFIX):
            linear.append(mis_id)
        else:
            prerequisite.append(mis_id)
    return tuple(linear), tuple(prerequisite), rules


# 일차함수분 8건 · 선행 부호 3건 · 오개념 ID → (OP 코드, 변형) 목록 — 모듈을 불러올 때 한 번 읽는다
LF_MISCONCEPTIONS, SIGN_MISCONCEPTIONS, MISCONCEPTION_RULES = load_misconception_table()

ALL_MISCONCEPTIONS: tuple[str, ...] = LF_MISCONCEPTIONS + SIGN_MISCONCEPTIONS

# OP 코드만으로 부를 때의 규칙 목록. OP_01은 계산 단계의 부호 변형을 먼저 보고, 없으면 부호 반대.
OP_RULES: dict[str, tuple[tuple[str, str | None], ...]] = {
    code: ((code, None),) for code in INJECTABLE_OPS
}
OP_RULES["OP_01"] = (
    ("OP_01", MUL_NEG),
    ("OP_01", SUB_NEG),
    ("OP_01", SUB_NEG_NEG),
    ("OP_01", FLIP),
)

# 같은 규칙에서 해 보는 후보 수 — 첫 후보가 정답이면 한 단계 더(두 번째) 보고, 그다음은 없다
MAX_CANDIDATES = 2


@dataclass(frozen=True)
class WrongAnswer:
    """주입기가 만든 틀린 답 1건. OP 코드만으로 만들었으면 misconception_id는 None이다."""

    text: str
    op_code: str
    misconception_id: str | None


# ──────────────────────────────────────────────────────────────────────
# 문항 유형 판별
# ──────────────────────────────────────────────────────────────────────

F_VALUE = "f_value"  # 함숫값 f(k) · x=k일 때 y
SOLVE_COEF = "solve_coef"  # f(k)=v에서 상수 a 구하기
SLOPE_POINTS = "slope_points"  # 두 점으로 기울기
SLOPE_READ = "slope_read"  # 식에서 기울기 읽기
INCREASE = "increase"  # x가 n만큼 늘 때 y의 증가량
Y_INTERCEPT = "y_intercept"  # 식에서 y절편 읽기
X_INTERCEPT = "x_intercept"  # 식에서 x절편 구하기
Y_FROM_X_INTERCEPT = "y_from_x_intercept"  # x절편이 주어졌을 때 y절편(문자 계수)
EQUATION = "equation"  # 식 세우기(answer_kind=expression)
COUNT_DIRECTION = "count_direction"  # 증가·감소 개수 세기
BOUNDARY = "boundary"  # 증가 조건의 경곗값
COUNT_QUADRANT = "count_quadrant"  # 사분면 개수 세기
WORD = "word"  # 나머지 실생활 문항

PROBLEM_TYPES: tuple[str, ...] = (
    F_VALUE,
    SOLVE_COEF,
    SLOPE_POINTS,
    SLOPE_READ,
    INCREASE,
    Y_INTERCEPT,
    X_INTERCEPT,
    Y_FROM_X_INTERCEPT,
    EQUATION,
    COUNT_DIRECTION,
    BOUNDARY,
    COUNT_QUADRANT,
    WORD,
)

_FRAC = re.compile(r"\\frac\{(-?\d+)\}\{(\d+)\}")
_LINEAR = re.compile(r"(?:f\(x\)|y)=(?P<a>-?\d*(?:/\d+)?)x(?P<b>[+-]\d+(?:/\d+)?)?(?![\dx(+\-*/])")
_F_OF_K = re.compile(r"f\((-?\d+)\)")
_X_IS_K = re.compile(r"x=(-?\d+)일때")
_POINT = re.compile(r"\((-?\d+),(-?\d+)\)")
_GIVEN_SLOPE = re.compile(r"기울기가(-?\d+(?:/\d+)?)이고")
_INCREMENT = re.compile(r"(\d+)만큼증가")
_GIVEN_X_INTERCEPT = re.compile(r"x절편이(-?\d+)일때")
_LETTER_B_SLOPE = re.compile(r"y=(-?\d*)x\+b")
_LETTER_A_CONST = re.compile(r"f\(x\)=ax([+-]\d+)")
_F_EQUALS = re.compile(r"f\((-?\d+)\)=(-?\d+)")
_BOUNDARY = re.compile(r"\(a-(\d+)\)x")
_STEM_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _flat_stem(stem: str) -> str:
    """문항 본문에서 LaTeX 겉모양(`\\frac`·`$`·공백)을 걷어 규칙이 읽기 쉬운 한 줄로 만든다."""
    flat = _FRAC.sub(r"\1/\2", stem)
    return re.sub(r"[\s$]", "", flat.replace("\u2212", "-"))


def _coefficient(text: str) -> Fraction:
    """`-`·``(빈칸)·`3`·`1/2` 같은 계수 표기를 분수로 바꾼다."""
    if text in ("", "+"):
        return Fraction(1)
    if text == "-":
        return Fraction(-1)
    return Fraction(text)


def _lines_of(flat: str) -> list[tuple[Fraction, Fraction]]:
    """본문의 모든 일차식 (기울기, y절편). 문자 계수(`ax+5`·`3x+b`)인 식은 빠진다."""
    return [
        (_coefficient(m.group("a")), Fraction(m.group("b") or "0")) for m in _LINEAR.finditer(flat)
    ]


def problem_type(problem: Problem) -> str:
    """문항 유형을 `answer_kind`와 본문 키워드(기울기·절편·증가·사분면·상수 등)로 판별한다.

    순서가 뜻을 가진다: 식 정답 → 기울기 → 증가량 → y절편 → x절편 → 증가·감소 → 사분면 →
    상수 구하기 → 함숫값 → 나머지(실생활).
    """
    if problem["answer_kind"] == "expression":
        return EQUATION
    flat = _flat_stem(problem["stem"])
    if "기울기를구하" in flat:
        return SLOPE_POINTS if len(_POINT.findall(flat)) == 2 else SLOPE_READ
    if "증가량" in flat:
        return INCREASE
    if "y절편을구하" in flat:
        return Y_FROM_X_INTERCEPT if _GIVEN_X_INTERCEPT.search(flat) else Y_INTERCEPT
    if "x절편을구하" in flat:
        return X_INTERCEPT
    if "증가할때" in flat and "몇개" in flat:
        return COUNT_DIRECTION
    if "증가할때" in flat and _BOUNDARY.search(flat):
        return BOUNDARY
    if "사분면" in flat:
        return COUNT_QUADRANT
    if "상수" in flat and _F_EQUALS.search(flat):
        return SOLVE_COEF
    if _lines_of(flat) and (_F_OF_K.search(flat) or _X_IS_K.search(flat)):
        return F_VALUE
    return WORD


# ──────────────────────────────────────────────────────────────────────
# 문항에서 수 읽기
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Info:
    """규칙이 쓰는 문항 정보 — 유형·본문의 수·정답."""

    kind: str
    flat: str
    lines: tuple[tuple[Fraction, Fraction], ...]
    points: tuple[tuple[Fraction, Fraction], ...]
    answer_value: Fraction | None  # number 문항의 정답
    answer_line: tuple[Fraction, Fraction] | None  # expression 문항의 정답 (기울기, y절편)


def _answer_line(answer: str) -> tuple[Fraction, Fraction] | None:
    """식 정답(`2*x + 3`)을 채점기와 같은 파서로 읽어 (기울기, y절편)으로 바꾼다."""
    expr = grade._parse(grade.normalize(answer))
    coeffs = sympy.Poly(expr, sympy.Symbol("x")).all_coeffs()
    if len(coeffs) != 2:
        return None
    a, b = (sympy.nsimplify(c) for c in coeffs)
    return Fraction(int(a.p), int(a.q)), Fraction(int(b.p), int(b.q))


def _info(problem: Problem) -> _Info:
    """문항 1건을 규칙이 쓰는 모양으로 읽는다."""
    flat = _flat_stem(problem["stem"])
    kind = problem_type(problem)
    expression = problem["answer_kind"] == "expression"
    return _Info(
        kind=kind,
        flat=flat,
        lines=tuple(_lines_of(flat)),
        points=tuple((Fraction(px), Fraction(py)) for px, py in _POINT.findall(flat)),
        answer_value=None if expression else Fraction(problem["answer"]),
        answer_line=_answer_line(problem["answer"]) if expression else None,
    )


def _first(pattern: re.Pattern[str], flat: str) -> Fraction:
    """본문에서 패턴의 첫 그룹을 분수로 읽는다(유형 판별을 통과한 문항이라 반드시 있다)."""
    match = pattern.search(flat)
    if match is None:
        raise ValueError(f"본문에서 수를 찾지 못했다: {pattern.pattern}")
    return Fraction(match.group(1))


# ──────────────────────────────────────────────────────────────────────
# 계산 과정 — 부호 오개념은 "어느 단계에서" 틀리는지로 흉내 낸다
# ──────────────────────────────────────────────────────────────────────


class _Calc:
    """사칙 계산기. 변형 이름이 있으면 그 오개념대로 틀리게 계산하고, 틀린 적이 있으면 표시한다."""

    def __init__(self, variant: str | None = None) -> None:
        self.variant = variant
        self.fired = False

    def mul(self, x: Fraction, y: Fraction) -> Fraction:
        """곱셈. MUL_NEG면 (−)×(−)를 (−)로."""
        if self.variant == MUL_NEG and x < 0 and y < 0:
            self.fired = True
            return -(x * y)
        return x * y

    def div(self, x: Fraction, y: Fraction) -> Fraction:
        """나눗셈. MUL_NEG면 (−)÷(−)를 (−)로(곱셈과 같은 부호 규칙)."""
        if self.variant == MUL_NEG and x < 0 and y < 0:
            self.fired = True
            return -(x / y)
        return x / y

    def sub(self, x: Fraction, y: Fraction) -> Fraction:
        """뺄셈. SUB_NEG면 x−(−b)를 x−b로 · SUB_NEG_NEG면 x도 음수일 때만 그렇게."""
        if y < 0 and (self.variant == SUB_NEG or (self.variant == SUB_NEG_NEG and x < 0)):
            self.fired = True
            return x + y
        return x - y


def _solve(info: _Info, calc: _Calc) -> Fraction | None:
    """number 문항을 계산 과정 그대로 푼다. 계산 과정이 정해지지 않은 유형은 None."""
    flat = info.flat
    if info.kind == F_VALUE:
        a, b = info.lines[0]
        k = _first(_F_OF_K, flat) if _F_OF_K.search(flat) else _first(_X_IS_K, flat)
        return calc.mul(a, k) + b
    if info.kind == SOLVE_COEF:
        match = _F_EQUALS.search(flat)
        assert match is not None  # 유형 판별이 이미 확인했다
        k, v = Fraction(match.group(1)), Fraction(match.group(2))
        b = _first(_LETTER_A_CONST, flat)
        return calc.div(calc.sub(v, b), k)
    if info.kind == SLOPE_POINTS:
        (x1, y1), (x2, y2) = info.points
        return calc.div(calc.sub(y2, y1), calc.sub(x2, x1))
    if info.kind == INCREASE:
        return calc.mul(info.lines[0][0], _first(_INCREMENT, flat))
    if info.kind == X_INTERCEPT:
        a, b = info.lines[0]
        return calc.div(calc.sub(Fraction(0), b), a)
    if info.kind == Y_FROM_X_INTERCEPT:
        slope_match = _LETTER_B_SLOPE.search(flat)
        if slope_match is None:
            return None
        a = _coefficient(slope_match.group(1))
        return calc.sub(Fraction(0), calc.mul(a, _first(_GIVEN_X_INTERCEPT, flat)))
    if info.kind == SLOPE_READ:
        return info.lines[0][0]
    if info.kind == Y_INTERCEPT:
        return info.lines[0][1]
    return None


def _line_from_point(slope: Fraction, info: _Info, calc: _Calc) -> tuple[Fraction, Fraction] | None:
    """기울기와 지나는 첫 점으로 y절편을 구한다(b = y₁ − a·x₁). 점이 없으면 None."""
    if not info.points:
        return None
    x1, y1 = info.points[0]
    return slope, calc.sub(y1, calc.mul(slope, x1))


def _solve_line(info: _Info, calc: _Calc) -> tuple[Fraction, Fraction] | None:
    """식 세우기 문항을 계산 과정 그대로 푼다 — (기울기, y절편). 과정이 없으면(실생활) None."""
    given = _GIVEN_SLOPE.search(info.flat)
    if len(info.points) == 2:
        (x1, y1), (x2, y2) = info.points
        return _line_from_point(calc.div(calc.sub(y2, y1), calc.sub(x2, x1)), info, calc)
    if given is not None:
        return _line_from_point(Fraction(given.group(1)), info, calc)
    if info.lines:  # 평행한 직선 — 본문의 식에서 기울기를 가져온다
        return _line_from_point(info.lines[0][0], info, calc)
    return None


# ──────────────────────────────────────────────────────────────────────
# 답 쓰기 — 학생이 칠 법한 모양, 채점기가 읽을 수 있는 모양
# ──────────────────────────────────────────────────────────────────────


def _num(value: Fraction) -> str:
    """분수를 `3`·`-3/2` 꼴로."""
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _paren(value: Fraction) -> str:
    """음수·분수면 괄호로 감싼다(`5×(-2)`·`(1/2)×10`)."""
    text = _num(value)
    return f"({text})" if value < 0 or value.denominator != 1 else text


def _lead(value: Fraction) -> str:
    """식의 맨 앞 수 — 음의 정수는 괄호 없이, 분수는 괄호로(`-3×5`·`(1/2)×10`)."""
    return _num(value) if value.denominator == 1 else f"({_num(value)})"


def _signed(value: Fraction) -> str:
    """뒤에 붙는 항 — `+3`·`-5`·0이면 빈칸."""
    if value == 0:
        return ""
    return f"+{_num(value)}" if value > 0 else f"-{_num(-value)}"


def _line_text(slope: Fraction, intercept: Fraction) -> str:
    """일차식을 `2x+3`·`-x-7`·`(1/2)x+5/2` 꼴로."""
    if slope == 0:
        return _num(intercept)
    if slope == 1:
        head = "x"
    elif slope == -1:
        head = "-x"
    else:
        head = f"{_lead(slope)}x"
    return head + _signed(intercept)


# ──────────────────────────────────────────────────────────────────────
# OP 코드별 변형 규칙 — 후보 답 목록(앞이 먼저 · 비면 이 문항에 맞지 않음)
# ──────────────────────────────────────────────────────────────────────

# 부호 반대(FLIP)를 쓰지 않는 유형 — 개수·경곗값·시간은 음수 답이 학생 오답으로 어색하다
_NO_FLIP = (COUNT_DIRECTION, COUNT_QUADRANT, BOUNDARY, WORD)


def _op01(info: _Info, variant: str | None) -> list[str]:
    """OP_01 부호 오류 — 계산 단계의 부호 변형(곱셈·뺄셈), 또는 정답과 부호만 반대."""
    if variant == FLIP:
        if info.kind in _NO_FLIP:
            return []
        if info.answer_line is not None:
            # 식 정답 — y절편 부호를 먼저 바꾸고, 한 단계 더면 기울기 부호
            a, b = info.answer_line
            flipped: list[str] = []
            if b != 0:
                flipped.append(_line_text(a, -b))
            if a != 0:
                flipped.append(_line_text(-a, b))
            return flipped
        assert info.answer_value is not None
        return [_num(-info.answer_value)] if info.answer_value != 0 else []
    calc = _Calc(variant)
    if info.kind == EQUATION:
        line = _solve_line(info, calc)
        return [_line_text(*line)] if line is not None and calc.fired else []
    value = _solve(info, calc)
    return [_num(value)] if value is not None and calc.fired else []


def _op02(info: _Info, _variant: str | None) -> list[str]:
    """OP_02 대입 오류 — f(k)를 k×(계수 합)으로, 한 단계 더면 x 자리를 비운 계수 합."""
    if info.kind != F_VALUE:
        return []
    a, b = info.lines[0]
    k = _first(_F_OF_K, info.flat) if _F_OF_K.search(info.flat) else _first(_X_IS_K, info.flat)
    return [_num(k * (a + b)), _num(a + b)]


def _op03(info: _Info, _variant: str | None) -> list[str]:
    """OP_03 기울기 분자·분모 뒤바꿈 — Δx/Δy(두 점) · 1/a(식에서 읽기)."""
    if info.kind in (SLOPE_POINTS, EQUATION) and len(info.points) == 2:
        (x1, y1), (x2, y2) = info.points
        dx, dy = x2 - x1, y2 - y1
        if dy == 0:
            return []
        if info.kind == SLOPE_POINTS:
            return [_num(dx / dy), _num(-dx / dy)]
        line = _line_from_point(dx / dy, info, _Calc())
        return [_line_text(*line)] if line is not None else []
    if info.kind == SLOPE_READ and info.lines[0][0] != 0:
        return [_num(1 / info.lines[0][0])]
    return []


def _op04(info: _Info, _variant: str | None) -> list[str]:
    """OP_04 기울기·y절편 혼동 — 읽을 때 서로 바꾸거나, 식에서 두 수를 바꿔 씀."""
    if info.kind == EQUATION:
        assert info.answer_line is not None
        a, b = info.answer_line
        return [_line_text(b, a)]
    if not info.lines:
        return []
    a, b = info.lines[0]
    if info.kind == SLOPE_READ:
        return [_num(b)]
    if info.kind in (Y_INTERCEPT, X_INTERCEPT):
        return [_num(a)]
    if info.kind == INCREASE:
        return [_num(b * _first(_INCREMENT, info.flat))]
    return []


def _op05(info: _Info, _variant: str | None) -> list[str]:
    """OP_05 계산을 끝내지 않음 — 대입식 문자열 그대로(값이 같으면 정답이라 한 단계 더: 중간값)."""
    flat = info.flat
    if info.kind == F_VALUE:
        a, b = info.lines[0]
        k = _first(_F_OF_K, flat) if _F_OF_K.search(flat) else _first(_X_IS_K, flat)
        return [f"{_lead(a)}×{_paren(k)}{_signed(b)}", f"{_lead(a)}×{_paren(k)}"]
    if info.kind == SLOPE_POINTS:
        (x1, y1), (x2, y2) = info.points
        dy_text = f"{_num(y2)}-{_paren(y1)}"
        return [f"({dy_text})/({_num(x2)}-{_paren(x1)})", dy_text]
    if info.kind == X_INTERCEPT:
        a, b = info.lines[0]
        return [f"{_num(-b)}/{_paren(a)}", _num(-b)]
    if info.kind == INCREASE:
        return [f"{_lead(info.lines[0][0])}×{_paren(_first(_INCREMENT, flat))}"]
    if info.kind == SOLVE_COEF:
        match = _F_EQUALS.search(flat)
        assert match is not None
        k, v = Fraction(match.group(1)), Fraction(match.group(2))
        top = f"{_num(v)}{_signed(-_first(_LETTER_A_CONST, flat))}"
        return [f"({top})/{_paren(k)}", top]
    return []


def _op06(info: _Info, _variant: str | None) -> list[str]:
    """OP_06 식 세우기 실패 — 문항 본문의 첫 숫자(한 단계 더: 그다음 다른 숫자)."""
    numbers: list[str] = []
    for text in _STEM_NUMBER.findall(info.flat):
        if text not in numbers:
            numbers.append(text)
    return numbers[:MAX_CANDIDATES]


def _op07(info: _Info, _variant: str | None) -> list[str]:
    """OP_07 x절편·y절편 혼동 — 구하라는 절편 대신 다른 절편."""
    if info.kind == Y_INTERCEPT and info.lines[0][0] != 0:
        a, b = info.lines[0]
        return [_num(-b / a)]
    if info.kind == X_INTERCEPT:
        return [_num(info.lines[0][1])]
    if info.kind == Y_FROM_X_INTERCEPT:
        return [_num(_first(_GIVEN_X_INTERCEPT, info.flat))]
    return []


def _passes_first_quadrant(slope: Fraction, intercept: Fraction) -> bool:
    """직선이 제1사분면을 지나는가 — 기울기가 양수이거나 y절편이 양수면 지난다."""
    return slope > 0 or intercept > 0


def _op08(info: _Info, _variant: str | None) -> list[str]:
    """OP_08 증가·감소 방향 혼동 — 기울기 부호를 반대로 보고 푼 답."""
    if info.kind == COUNT_DIRECTION:
        return [str(sum(1 for slope, _ in info.lines if slope > 0))]
    if info.kind == BOUNDARY:
        return [_num(_first(_BOUNDARY, info.flat) - 1)]
    if info.kind == COUNT_QUADRANT:
        return [str(sum(1 for m, c in info.lines if not _passes_first_quadrant(-m, c)))]
    if info.kind == SLOPE_POINTS:
        assert info.answer_value is not None
        return [_num(-info.answer_value)]
    if info.kind == SLOPE_READ:
        return [_num(-info.lines[0][0])]
    if info.kind == EQUATION:
        assert info.answer_line is not None
        a, b = info.answer_line
        line = _line_from_point(-a, info, _Calc()) or (-a, b)
        return [_line_text(*line)]
    return []


_RULES: dict[str, Callable[[_Info, str | None], list[str]]] = {
    "OP_01": _op01,
    "OP_02": _op02,
    "OP_03": _op03,
    "OP_04": _op04,
    "OP_05": _op05,
    "OP_06": _op06,
    "OP_07": _op07,
    "OP_08": _op08,
}


# ──────────────────────────────────────────────────────────────────────
# 주입
# ──────────────────────────────────────────────────────────────────────


def _first_wrong(problem: Problem, candidates: list[str]) -> str | None:
    """후보를 앞에서부터 채점한 첫 오답. 첫 후보가 정답이면 한 단계 더, 그것도 정답이면 None."""
    for text in candidates[:MAX_CANDIDATES]:
        if not grade.is_correct(problem, text):
            return text
    return None


def inject(problem: Problem, misconception_id: str) -> WrongAnswer | None:
    """문항과 오개념 ID(또는 OP 코드)로 결정적인 틀린 답을 만든다. 문항에 맞지 않으면 None.

    `misconception_id`는 `ALL_MISCONCEPTIONS`의 ID이거나, DB에 짝이 없는 오류를 부를 때의
    OP 코드(`OP_01`~`OP_08`)다. 둘 다 아니면(오타·OP_00) ValueError — 조용히 None을 내면
    부르는 쪽이 "이 문항엔 안 맞는다"로 오해한다.
    """
    # B5(S40) — 단원별 규칙 테이블: 연립방정식 문항은 연립 표를 읽는다(일차함수 경로는 그대로)
    if unit_of(problem) == SYS_EQ_UNIT:
        return _inject_sys_eq(problem, misconception_id)
    # B5 3단원째(S58) — 일차부등식 문항은 부등식 표를 읽는다
    if unit_of(problem) == LINEAR_INEQ_UNIT:
        return _inject_linear_ineq(problem, misconception_id)
    if misconception_id in SYS_EQ_RULES or misconception_id in LINEAR_INEQ_RULES:
        return None  # 연립방정식·일차부등식 오개념은 일차함수 문항에 맞지 않는다
    if misconception_id in MISCONCEPTION_RULES:
        rules = MISCONCEPTION_RULES[misconception_id]
        recorded: str | None = misconception_id
    elif misconception_id in OP_RULES:
        rules = OP_RULES[misconception_id]
        recorded = None
    else:
        raise ValueError(f"주입할 수 없는 입력이다(오개념 ID 또는 OP_01~OP_08): {misconception_id}")
    info = _info(problem)
    for op_code, variant in rules:
        text = _first_wrong(problem, _RULES[op_code](info, variant))
        if text is not None:
            return WrongAnswer(text=text, op_code=op_code, misconception_id=recorded)
    return None


# ──────────────────────────────────────────────────────────────────────
# 연립일차방정식 규칙 표 (S40 · 분기 B5)
# ──────────────────────────────────────────────────────────────────────
#
# 규칙 표는 단원마다 따로다 — 일차함수 표(`MISCONCEPTION_RULES` — OP 코드 규칙)와
# 연립 표(`SYS_EQ_RULES` — 오개념 ID → 순서쌍 규칙) 두 딕셔너리. 어느 표를 읽을지는
# `inject`·`inputs_for`·`topic_misconception` 세 함수의 `if unit_of(...)`가 정한다(분기 B5).
# `UNIT_RULE_TABLES`는 두 표의 오개념 ID 목록을 모은 색인일 뿐 실행 경로가 읽지 않는다.
# 세 번째 표(일차부등식 `LINEAR_INEQ_RULES` · S58)는 이 색인에 없다 —
# 색인을 두 단원으로 동결한 테스트가 있어서다.
# 단원별 표 목록이 필요하면(S64 규칙 표 이전) 이 색인이 아니라 세 함수의 if를 센다.
# 연립 표의 오개념 목록은 `golden/data/misconceptions_sys_eq.json`(S36 · 9건)에서 읽고, 각 ID의
# `wrong_answer_rule`(한 줄 설명)을 아래 함수가 계산으로 옮긴다.
# 파일에 있는데 함수가 없거나 그 반대면 읽기에서 멈춘다(빈 표가 "오개념 없음"으로 보이면 안 된다).
#
# 식은 문항의 `equations`(SymPy 문자열 · `=0` 꼴 좌변 2개)를 `a·x + b·y = c`로 읽어 분수로 푼다.
# 답이 정답과 같아지는 문항에서는 None이다(그 오개념으로는 틀린 답이 생기지 않는다).
# 연립방정식 오답에 맞는 OP 코드가 없어(OP 표는 일차함수 오류 유형 · S36 `op_code: []`)
# `WrongAnswer.op_code`는 미분류 `OP_00`이고, 오개념 ID가 함께 남는다.

SYS_EQ_UNIT = "sys_eq"
LINEAR_UNIT = "linear_fn"
SYS_EQ_OP = "OP_00"

MISCONCEPTIONS_SE_PATH = (
    Path(__file__).resolve().parents[4] / "golden" / "data" / "misconceptions_sys_eq.json"
)

# 식 한 개 = (x 계수, y 계수, 우변 상수) — a·x + b·y = c
_Line = tuple[Fraction, Fraction, Fraction]
_Pair = tuple[Fraction, Fraction]

# 괄호 앞 수 — `3*(x - 2*y)` · `-2*(x + 1)` · `2*x - (y - 3)` · `(1/2)*(x + 2*y)`.
# 앞의 +·− 기호(띄어 써도)를 괄호 앞 수의 부호로 함께 읽는다(`x - 3*(y - 1)`의 괄호 앞 수는 −3)
_PAREN = re.compile(
    r"(?:(?P<sign>[+-])\s*)?(?:(?P<num>\d+(?:/\d+)?)|\((?P<frac>\d+/\d+)\))?\s*\*?\s*"
    r"\((?P<inner>[^()]+)\)"
)
# 괄호 안 두 덩이 — 첫 항과 나머지(가운데 연산자 하나)
_INNER = re.compile(r"^\s*(?P<first>-?[^+-]+?)\s*(?P<op>[+-])\s*(?P<rest>.+?)\s*$")


def unit_of(problem: Problem) -> str:
    """문항의 단원 — `unit` 칸이 없으면 일차함수(골든 패스 1단계 문항)."""
    return str(problem.get("unit") or LINEAR_UNIT)


def _literal_list(problem: Problem, key: str) -> list[str]:
    """문항 칸의 목록 — 로더가 문자열로 바꿔 둔 `['…', '…']`도 목록으로 되돌린다."""
    raw: object = problem.get(key)
    if isinstance(raw, str):
        raw = ast.literal_eval(raw) if raw.strip().startswith("[") else [raw]
    if not isinstance(raw, list):
        raise ValueError(f"{problem.get('id', '?')}: {key}가 목록이 아니다")
    return [str(item) for item in raw]


# 일차식 토큰 — 수(정수·소수) · 미지수 x·y · 연산자 · 괄호
_TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<var>[xy])|(?P<op>[-+*/()]))")


class _LinearParser:
    """`=0` 꼴 좌변 일차식 문자열 → (x 계수, y 계수, 상수). SymPy 파서를 부르지 않는다.

    CAS 파서는 안전 진입점(`whymath_backend.l3.safe_parse`)으로만 불러야 하는데(tests/infra
    CAS 진입점 거버넌스), 주입기는 옛 모듈을 import하지 않는다(`test_sim_errors.py` — LLM·옛
    로더 없음). 그래서 일차식만 읽는 작은 재귀 하강 파서를 둔다. 곱은 한쪽이 상수일 때만,
    나눗셈은 상수로만 허용한다(그 밖은 일차식이 아니므로 ValueError). 수는 분수로 정확히 읽는다.
    """

    def __init__(self, text: str) -> None:
        self.tokens: list[str] = []
        pos = 0
        while pos < len(text):
            match = _TOKEN.match(text, pos)
            if match is None or match.end() == pos:
                if text[pos:].strip() == "":
                    break
                raise ValueError(f"읽을 수 없는 문자: {text!r}")
            self.tokens.append(match.group("num") or match.group("var") or match.group("op"))
            pos = match.end()
        self.index = 0

    def _peek(self) -> str | None:
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def _take(self) -> str:
        token = self._peek()
        if token is None:
            raise ValueError("식이 중간에 끝났다")
        self.index += 1
        return token

    def parse(self) -> _Line:
        form = self._expr()
        if self._peek() is not None:
            raise ValueError(f"남은 토큰: {self.tokens[self.index:]}")
        return form

    def _expr(self) -> _Line:
        form = self._term()
        while self._peek() in ("+", "-"):
            sign = 1 if self._take() == "+" else -1
            other = self._term()
            form = (form[0] + sign * other[0], form[1] + sign * other[1], form[2] + sign * other[2])
        return form

    def _term(self) -> _Line:
        form = self._factor()
        while self._peek() in ("*", "/"):
            op = self._take()
            other = self._factor()
            if op == "/":
                if other[0] or other[1] or other[2] == 0:
                    raise ValueError("상수가 아닌 수(또는 0)로 나눈다")
                form = (form[0] / other[2], form[1] / other[2], form[2] / other[2])
            elif other[0] == 0 and other[1] == 0:
                form = (form[0] * other[2], form[1] * other[2], form[2] * other[2])
            elif form[0] == 0 and form[1] == 0:
                form = (other[0] * form[2], other[1] * form[2], other[2] * form[2])
            else:
                raise ValueError("미지수끼리 곱한다(일차식이 아님)")
        return form

    def _factor(self) -> _Line:
        token = self._take()
        zero = Fraction(0)
        if token == "-":
            inner = self._factor()
            return (-inner[0], -inner[1], -inner[2])
        if token == "+":
            return self._factor()
        if token == "(":
            inner = self._expr()
            if self._take() != ")":
                raise ValueError("괄호가 닫히지 않았다")
            return inner
        if token == "x":
            return (Fraction(1), zero, zero)
        if token == "y":
            return (zero, Fraction(1), zero)
        if token[0].isdigit():
            return (zero, zero, Fraction(token))
        raise ValueError(f"뜻밖의 토큰: {token}")


def _line(text: str) -> _Line:
    """`=0` 꼴 좌변 문자열 → (a, b, c) — a·x + b·y = c. 일차가 아니면 ValueError."""
    a, b, constant = _LinearParser(text).parse()
    return a, b, -constant


def _solve_pair(first: _Line, second: _Line) -> _Pair | None:
    """두 식의 해(크라메르) — 해가 하나가 아니면 None."""
    a1, b1, c1 = first
    a2, b2, c2 = second
    det = a1 * b2 - a2 * b1
    if det == 0:
        return None
    return (c1 * b2 - c2 * b1) / det, (a1 * c2 - a2 * c1) / det


@dataclass(frozen=True)
class _SysInfo:
    """연립 문항 한 개 — 식 문자열 2개와 그 계수, 정답 순서쌍."""

    texts: tuple[str, str]
    lines: tuple[_Line, _Line]
    answer: _Pair


def _sys_info(problem: Problem) -> _SysInfo:
    texts = _literal_list(problem, "equations")
    if len(texts) != 2:
        raise ValueError(f"{problem.get('id', '?')}: 식이 2개가 아니다")
    lines = (_line(texts[0]), _line(texts[1]))
    answer = _solve_pair(*lines)
    if answer is None:
        raise ValueError(f"{problem.get('id', '?')}: 해가 하나가 아니다")
    return _SysInfo((texts[0], texts[1]), lines, answer)


def _se_one_equation(info: _SysInfo) -> _Pair | None:
    """M0029 한 식만 대입 — 첫째 식에서 y=0으로 둔 x와 y=0(첫째 식의 x 계수가 0이면 x=0과 y)."""
    a, b, c = info.lines[0]
    if a != 0:
        return c / a, Fraction(0)
    if b != 0:
        return Fraction(0), c / b
    return None


def _se_lhs_only(info: _SysInfo) -> _Pair | None:
    """M0566 소거 때 한 변에만 곱함 — 첫째 식의 좌변에만 수를 곱해 y 계수를 맞추고 빼서 x,
    그 x를 곱하지 않은 둘째 식에 넣어 y. 곱할 필요가 없는 문항(계수가 같거나 반대)은 None."""
    (a1, b1, c1), (a2, b2, c2) = info.lines
    if 0 in (a1, b1, a2, b2) or abs(a1) == abs(a2) or abs(b1) == abs(b2):
        return None
    factor = b2 / b1
    denominator = factor * a1 - a2
    if denominator == 0:
        return None
    x = (c1 - c2) / denominator  # 우변 c1에는 곱하지 않았다
    return x, (c2 - a2 * x) / b2


def _se_transpose_sign(info: _SysInfo) -> _Pair | None:
    """M0021 이항 시 부호 안 바꿈 — 첫째 식을 x에 대해 정리하며 y항을 부호 그대로 넘긴 식
    x = (c1 + b1·y)/a1을 둘째 식에 대입해 y, 같은 식으로 x."""
    (a1, b1, c1), (a2, b2, c2) = info.lines
    if a1 == 0 or b1 == 0:
        return None
    denominator = a2 * b1 / a1 + b2
    if denominator == 0:
        return None
    y = (c2 - a2 * c1 / a1) / denominator
    return (c1 + b1 * y) / a1, y


def _se_partial_multiply(info: _SysInfo) -> _Pair | None:
    """M0022 양변에 곱할 때 한 항 빠뜨림 — 분수 계수가 있는 첫 식에 분모의 최소공배수를 곱하되
    우변 상수항에는 곱하지 않은 식과 다른 식을 함께 푼다. 분수 계수 식이 없으면 None."""
    for index, (a, b, c) in enumerate(info.lines):
        if a.denominator == 1 and b.denominator == 1:
            continue
        multiplier = Fraction(math.lcm(a.denominator, b.denominator, c.denominator))
        wrong: _Line = (a * multiplier, b * multiplier, c)
        other = info.lines[1 - index]
        return _solve_pair(wrong, other) if index == 0 else _solve_pair(other, wrong)
    return None


def _paren_rewrite(text: str, negative_only: bool, multiply_rest: bool) -> str | None:
    """괄호 하나를 틀리게 푼 식 문자열. 맞는 괄호가 없으면 None.

    - M0017(`multiply_rest=False`): 괄호 앞 수를 첫 항에만 곱하고 뒤 항은 그대로 둔다.
    - M0018(`negative_only=True`·`multiply_rest=True`): 괄호 앞이 음수일 때 뒤 항에도 곱하되
      부호는 바꾸지 않는다(크기만 곱한다).
    """
    for match in _PAREN.finditer(text):
        size = Fraction(match.group("num") or match.group("frac") or 1)
        k = -size if match.group("sign") == "-" else size
        if k == 1 or (negative_only and k > 0):
            continue
        inner = _INNER.match(match.group("inner"))
        if inner is None:
            continue
        first, op, rest = inner.group("first"), inner.group("op"), inner.group("rest")
        if re.search(r"[+-]", rest):
            continue  # 괄호 안 세 항 이상은 다루지 않는다(뒤 항 묶음의 부호가 모호해진다)
        rest_part = f"{abs(k)}*({rest})" if multiply_rest else f"({rest})"
        # 앞의 부호까지 바꿔 쓰므로 맨 앞에 +를 붙인다(`2*x - (…)` → `2*x + (-1)*(…) …`)
        wrong = f" + ({k})*({first}) {op} {rest_part}"
        return text[: match.start()] + wrong + text[match.end() :]
    return None


def _se_paren(info: _SysInfo, negative_only: bool, multiply_rest: bool) -> _Pair | None:
    for index, text in enumerate(info.texts):
        rewritten = _paren_rewrite(text, negative_only, multiply_rest)
        if rewritten is None:
            continue
        wrong = _line(rewritten)
        other = info.lines[1 - index]
        return _solve_pair(wrong, other) if index == 0 else _solve_pair(other, wrong)
    return None


def _se_distribute_first_only(info: _SysInfo) -> _Pair | None:
    """M0017 뒷항 분배 누락 — 괄호 앞 수를 괄호 안 첫 항에만 곱한 식으로 푼다."""
    return _se_paren(info, negative_only=False, multiply_rest=False)


def _se_negative_distribute(info: _SysInfo) -> _Pair | None:
    """M0018 음수 분배 — 괄호 앞이 음수일 때 둘째 항의 부호를 바꾸지 않은 식으로 푼다."""
    return _se_paren(info, negative_only=True, multiply_rest=True)


def _se_not_applicable(_info: _SysInfo) -> _Pair | None:
    """해가 하나뿐인 문항에서는 걸리지 않는 오개념(평행·일치·0·x=0 · S36 「적용 대상 아님」)."""
    return None


# 오개념 ID → 순서쌍 규칙. 파일(S36)의 9건과 같은 집합이어야 한다(읽기에서 대조).
_SYS_EQ_RULE_FUNCTIONS: dict[str, Callable[[_SysInfo], _Pair | None]] = {
    "M0566": _se_lhs_only,
    "M0029": _se_one_equation,
    "M0228": _se_not_applicable,
    "M0571": _se_not_applicable,
    "M0021": _se_transpose_sign,
    "M0022": _se_partial_multiply,
    "M0023": _se_not_applicable,
    "M0017": _se_distribute_first_only,
    "M0018": _se_negative_distribute,
}


def load_sys_eq_table(
    path: Path = MISCONCEPTIONS_SE_PATH,
) -> dict[str, Callable[[_SysInfo], _Pair | None]]:
    """연립 오개념 파일 → 오개념 ID → 규칙(파일 순서). 파일과 코드의 ID 집합이 다르면 멈춘다."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw.get("misconceptions") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"연립 오개념 파일에 misconceptions 목록이 없다: {path}")
    if raw.get("count") != len(rows):
        raise ValueError(f"연립 오개념 파일 count와 실제 건수가 다르다: {path}")
    ids = [str(row["mis_id"]) for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError(f"연립 오개념 ID 중복: {path}")
    missing = sorted(set(ids) - set(_SYS_EQ_RULE_FUNCTIONS))
    extra = sorted(set(_SYS_EQ_RULE_FUNCTIONS) - set(ids))
    if missing or extra:
        raise ValueError(f"연립 규칙과 파일이 다르다 — 규칙 없음 {missing} · 파일에 없음 {extra}")
    return {mis_id: _SYS_EQ_RULE_FUNCTIONS[mis_id] for mis_id in ids}


SYS_EQ_RULES = load_sys_eq_table()
SYS_EQ_INPUTS: tuple[str, ...] = tuple(SYS_EQ_RULES)

# 단원 → 오개념 ID 목록 색인(테스트·보고용) — 실행 경로는 세 함수의 if다.
# OP 코드 입력은 들어 있지 않다(러너의 일차함수 입력 표는 `ALL_INPUTS`).
UNIT_RULE_TABLES: dict[str, tuple[str, ...]] = {
    LINEAR_UNIT: tuple(MISCONCEPTION_RULES),
    SYS_EQ_UNIT: SYS_EQ_INPUTS,
}


def _pair_text(pair: _Pair) -> str:
    """순서쌍 문자열 — 문항 `answer`와 같은 `(x, y)` 꼴."""
    return f"({_num(pair[0])}, {_num(pair[1])})"


def _inject_sys_eq(problem: Problem, misconception_id: str) -> WrongAnswer | None:
    """연립 문항의 틀린 답. 연립 표에 없는 입력(일차함수 오개념·OP 코드)은 맞지 않아 None,
    어느 표에도 없는 입력은 ValueError(오타를 "안 맞는다"로 숨기지 않는다)."""
    if misconception_id not in SYS_EQ_RULES:
        if (
            misconception_id in MISCONCEPTION_RULES
            or misconception_id in OP_RULES
            or misconception_id in LINEAR_INEQ_RULES  # 일차부등식 오개념(S58)도 연립엔 안 맞는다
        ):
            return None
        raise ValueError(f"주입할 수 없는 입력이다(연립 오개념 ID): {misconception_id}")
    info = _sys_info(problem)
    pair = SYS_EQ_RULES[misconception_id](info)
    if pair is None or pair == info.answer:
        return None
    return WrongAnswer(text=_pair_text(pair), op_code=SYS_EQ_OP, misconception_id=misconception_id)


# ──────────────────────────────────────────────────────────────────────
# 일차부등식 규칙 표 (S58 · 분기 B5 3단원째 · 옛 방식)
# ──────────────────────────────────────────────────────────────────────
#
# 세 번째 표 `LINEAR_INEQ_RULES`(오개념 ID → 범위 규칙). 어느 표를 읽을지는 위 연립과 같은 세 함수
# (`inject`·`inputs_for`·`topic_misconception`)의 `if unit_of(problem) == LINEAR_INEQ_UNIT:`가
# 정한다(장부 B5 「3단원째」). 오개념 목록은
# `golden/data/misconceptions_linear_ineq.json`(S56 · 6건)에서 읽고, 각 ID의
# `wrong_answer_rule` 한 줄을 아래 함수가 계산으로 옮긴다.
# 파일과 코드의 ID 집합이 다르면 읽기에서 멈춘다.
#
# 문항의 `inequality`(부등호 하나인 문자열)를 좌변·우변 일차식으로 읽어(`_LinearParser` · 분수로
# 정확히 · SymPy 파서를 부르지 않는다) 학생의 풀이 순서를 흉내 낸다 —
# x항은 왼쪽, 상수항은 오른쪽으로 모아 `A·x op C`를 만든 뒤 양변을 A로 나눈다.
# 틀린 답은 문항 `answer`와 같은 `x <op> <경계>` 꼴
# (ASCII 부등호 · 공백 하나씩 · 경계가 정수가 아니면 `7/3`)이다. 정답과 같아지면 None.
# 범위 오답에 맞는 OP 코드가 없어(S56 `op_code: []`) `op_code`는 연립과 같은 미분류 `OP_00`이다.

LINEAR_INEQ_UNIT = "linear_ineq"
LINEAR_INEQ_OP = "OP_00"

MISCONCEPTIONS_LI_PATH = (
    Path(__file__).resolve().parents[4] / "golden" / "data" / "misconceptions_linear_ineq.json"
)

# 부등호 방향 반대(포함 여부는 그대로)
_FLIP_OP: dict[str, str] = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
# 부등호 표기 통일(문항은 ASCII지만 `≤`·`≥`도 받는다) · 부등호 하나(두 글자짜리를 먼저 본다)
_INEQ_NORMALIZE: tuple[tuple[str, str], ...] = (("≤", "<="), ("≦", "<="), ("≥", ">="), ("≧", ">="))
_INEQ_OPERATOR = re.compile(r"<=|>=|<|>")

# 한 변 = (x 계수, 상수) · 범위 = (부등호, 경계) — x op 경계
_Side = tuple[Fraction, Fraction]
_Ray = tuple[str, Fraction]


@dataclass(frozen=True)
class _IneqInfo:
    """부등식 문항 한 개 — 좌변·부등호·우변(정리 전)과 정답 범위."""

    left: _Side
    op: str
    right: _Side
    answer: _Ray

    @property
    def coefficient(self) -> Fraction:
        """x항을 왼쪽으로 모은 x 계수 A(= 좌변 x 계수 − 우변 x 계수)."""
        return self.left[0] - self.right[0]

    @property
    def constant(self) -> Fraction:
        """상수항을 오른쪽으로 모은 상수 C(= 우변 상수 − 좌변 상수)."""
        return self.right[1] - self.left[1]


def _ineq_side(text: str) -> _Side:
    """부등식 한 변 → (x 계수, 상수). x 밖의 미지수나 일차가 아니면 ValueError."""
    a, b, constant = _LinearParser(text).parse()
    if b != 0:
        raise ValueError(f"x 밖의 미지수가 있다: {text!r}")
    return a, constant


def _parse_inequality(text: str) -> tuple[_Side, str, _Side]:
    """부등식 문자열 → (좌변, 부등호, 우변). 부등호가 하나가 아니면 ValueError."""
    s = text
    for old, new in _INEQ_NORMALIZE:
        s = s.replace(old, new)
    ops = _INEQ_OPERATOR.findall(s)
    if len(ops) != 1 or "=" in _INEQ_OPERATOR.sub("", s):
        raise ValueError(f"부등호가 하나가 아니다: {text!r}")
    left, right = _INEQ_OPERATOR.split(s)
    return _ineq_side(left), ops[0], _ineq_side(right)


def _divide(
    coefficient: Fraction, op: str, constant: Fraction, *, flip_on_negative: bool = True
) -> _Ray | None:
    """`A·x op C`의 양변을 A로 나눈 범위. A가 음수면 방향을 뒤집는다(`flip_on_negative=False`면
    그대로 — 오개념 흉내). A가 0이면 None(반직선 하나가 아니다)."""
    if coefficient == 0:
        return None
    if coefficient < 0 and flip_on_negative:
        op = _FLIP_OP[op]
    return op, constant / coefficient


def _li_info(problem: Problem) -> _IneqInfo:
    """문항의 `inequality`를 읽어 정답 범위까지 계산한다. 읽지 못하거나 범위가 아니면 ValueError."""
    text = problem.get("inequality")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{problem.get('id', '?')}: inequality 칸이 없다")
    left, op, right = _parse_inequality(text)
    answer = _divide(left[0] - right[0], op, right[1] - left[1])
    if answer is None:
        raise ValueError(f"{problem.get('id', '?')}: x 계수가 0이라 범위 답이 아니다")
    return _IneqInfo(left, op, right, answer)


def _li_keep_direction(info: _IneqInfo) -> _Ray | None:
    """M0564·M0028 음수로 나눌 때 방향을 그대로 둔다 — 모은 x 계수가 음수일 때만: 경계는 같고 방향만
    반대(포함 여부 그대로). 계수가 양수면 정답과 같아 None."""
    if info.coefficient >= 0:
        return None
    return _divide(info.coefficient, info.op, info.constant, flip_on_negative=False)


def _li_transpose_flips(info: _IneqInfo) -> _Ray | None:
    """M0565 이항과 음수 나눗셈을 헷갈림 — 항을 옮길 때마다 방향을 뒤집고
    음수로 나눌 때는 그대로 둔다.

    옮기는 항 수 = 왼쪽 상수항(0이 아니면 1) + 오른쪽 x항(0이 아니면 1)
    (같은 변의 같은 종류 항은 먼저 합친다). 옮긴 수가 홀수이고 계수가 음수거나,
    짝수이고 계수가 양수면 두 실수가 상쇄돼 정답과 같다(부르는 쪽이 None으로 바꾼다)."""
    moves = int(info.left[1] != 0) + int(info.right[0] != 0)
    op = _FLIP_OP[info.op] if moves % 2 else info.op
    return _divide(info.coefficient, op, info.constant, flip_on_negative=False)


def _li_transpose_sign(info: _IneqInfo) -> _Ray | None:
    """M0021 이항 시 부호 안 바꿈(방향은 바르게) — 왼쪽 상수항을 부호 그대로 오른쪽으로
    옮긴 식을 먼저,
    왼쪽 상수항이 없으면 오른쪽 x항을 부호 그대로 왼쪽으로 옮긴 식을 푼다(정답과 다른 첫 범위)."""
    (a_left, c_left), (a_right, c_right) = info.left, info.right
    tries: list[tuple[Fraction, Fraction]] = []
    if c_left != 0:
        tries.append((info.coefficient, c_right + c_left))
    if a_right != 0:
        tries.append((a_left + a_right, info.constant))
    for coefficient, constant in tries:
        ray = _divide(coefficient, info.op, constant)
        if ray is not None and ray != info.answer:
            return ray
    return None


def _li_partial_multiply(info: _IneqInfo) -> _Ray | None:
    """M0022 양변에 곱할 때 한 항 빠뜨림 — 분수·소수 계수가 있으면 분모의 최소공배수를 양변에 곱하되
    오른쪽 상수항(없으면 왼쪽 상수항)에는 곱하지 않은 식을 푼다.
    계수·상수가 모두 정수이거나 상수항이 없으면 None."""
    (a_left, c_left), (a_right, c_right) = info.left, info.right
    values = (a_left, c_left, a_right, c_right)
    if all(v.denominator == 1 for v in values):
        return None
    m = Fraction(math.lcm(*(v.denominator for v in values)))
    if c_right != 0:
        left, right = (a_left * m, c_left * m), (a_right * m, c_right)
    elif c_left != 0:
        left, right = (a_left * m, c_left), (a_right * m, c_right * m)
    else:
        return None
    return _divide(left[0] - right[0], info.op, right[1] - left[1])


def _li_not_applicable(_info: _IneqInfo) -> _Ray | None:
    """M0023 0·x 꼴을 잘못 읽음 — 경계가 정수인 범위 하나가 답인 문항에서는 나오지 않는 꼴(S56)."""
    return None


# 오개념 ID → 범위 규칙. 파일(S56)의 6건과 같은 집합이어야 한다(읽기에서 대조).
_LINEAR_INEQ_RULE_FUNCTIONS: dict[str, Callable[[_IneqInfo], _Ray | None]] = {
    "M0564": _li_keep_direction,
    "M0028": _li_keep_direction,
    "M0565": _li_transpose_flips,
    "M0021": _li_transpose_sign,
    "M0022": _li_partial_multiply,
    "M0023": _li_not_applicable,
}


def load_linear_ineq_table(
    path: Path = MISCONCEPTIONS_LI_PATH,
) -> dict[str, Callable[[_IneqInfo], _Ray | None]]:
    """부등식 오개념 파일 → 오개념 ID → 규칙(파일 순서). 파일과 코드의 ID 집합이 다르면 멈춘다."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw.get("misconceptions") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"부등식 오개념 파일에 misconceptions 목록이 없다: {path}")
    if raw.get("count") != len(rows):
        raise ValueError(f"부등식 오개념 파일 count와 실제 건수가 다르다: {path}")
    ids = [str(row["mis_id"]) for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError(f"부등식 오개념 ID 중복: {path}")
    missing = sorted(set(ids) - set(_LINEAR_INEQ_RULE_FUNCTIONS))
    extra = sorted(set(_LINEAR_INEQ_RULE_FUNCTIONS) - set(ids))
    if missing or extra:
        raise ValueError(f"부등식 규칙과 파일이 다르다 — 규칙 없음 {missing} · 파일에 없음 {extra}")
    return {mis_id: _LINEAR_INEQ_RULE_FUNCTIONS[mis_id] for mis_id in ids}


LINEAR_INEQ_RULES = load_linear_ineq_table()
LINEAR_INEQ_INPUTS: tuple[str, ...] = tuple(LINEAR_INEQ_RULES)


def _ray_text(ray: _Ray) -> str:
    """범위 문자열 — 문항 `answer`와 같은 `x <op> <경계>` 꼴."""
    return f"x {ray[0]} {_num(ray[1])}"


def _inject_linear_ineq(problem: Problem, misconception_id: str) -> WrongAnswer | None:
    """부등식 문항의 틀린 답. 다른 표의 입력(일차함수 오개념·OP 코드·연립 전용 오개념)은 맞지 않아
    None, 어느 표에도 없는 입력은 ValueError(오타를 "안 맞는다"로 숨기지 않는다)."""
    if misconception_id not in LINEAR_INEQ_RULES:
        if (
            misconception_id in MISCONCEPTION_RULES
            or misconception_id in OP_RULES
            or misconception_id in SYS_EQ_RULES
        ):
            return None
        raise ValueError(f"주입할 수 없는 입력이다(부등식 오개념 ID): {misconception_id}")
    info = _li_info(problem)
    ray = LINEAR_INEQ_RULES[misconception_id](info)
    if ray is None or ray == info.answer:
        return None
    return WrongAnswer(
        text=_ray_text(ray), op_code=LINEAR_INEQ_OP, misconception_id=misconception_id
    )


def inputs_for(problem: Problem) -> tuple[str, ...]:
    """러너가 돌려 볼 입력 목록 — 연립 문항이면 연립 오개념, 부등식 문항이면 부등식 오개념(S58),
    아니면 1단계 그대로(`ALL_INPUTS`)."""
    if unit_of(problem) == SYS_EQ_UNIT:
        return SYS_EQ_INPUTS
    if unit_of(problem) == LINEAR_INEQ_UNIT:
        return LINEAR_INEQ_INPUTS
    return ALL_INPUTS


# ──────────────────────────────────────────────────────────────────────
# 표 — 30문항 × 입력 전부 (보고용 CSV)
# ──────────────────────────────────────────────────────────────────────

ALL_INPUTS: tuple[str, ...] = ALL_MISCONCEPTIONS + INJECTABLE_OPS

# 문항이 묻는 개념에 딸린 오개념 — 오개념 보유형(P3)은 이것부터 쓴다(S20 반복).
# 지금은 기울기 하나뿐이다: 기울기를 묻는 문항(두 점·식에서 읽기)과 두 점으로 식을 세우는 문항.
# 다른 유형까지 넓히지 않은 이유: 보정에서 빠진 것이 기울기 뒤집기(OP_03)였고, 넓히면 다른 코드
# 분포까지 함께 바뀐다(가짜 모드 실측 — 함숫값 11문항이 OP_02로 쏠리고 OP_01이 66→18건)
SLOPE_MISCONCEPTION = "M0568"


def topic_misconception(problem: Problem) -> str | None:
    """문항이 묻는 개념의 오개념 ID — 기울기를 묻거나 두 점으로 식을 세우면 M0568, 아니면 None.

    연립방정식 문항(B5)은 문항에 연계된 오개념(`misconception_ids`) 중 연립 표에 있는 첫 ID다.
    일차부등식 문항(B5 3단원째 · S58)도 같은 방식으로 부등식 표에 있는 첫 ID다.
    """
    if unit_of(problem) == SYS_EQ_UNIT:
        linked = [m for m in _literal_list(problem, "misconception_ids") if m in SYS_EQ_RULES]
        return linked[0] if linked else None
    if unit_of(problem) == LINEAR_INEQ_UNIT:
        linked = [m for m in _literal_list(problem, "misconception_ids") if m in LINEAR_INEQ_RULES]
        return linked[0] if linked else None
    info = _info(problem)
    if info.kind in (SLOPE_POINTS, SLOPE_READ):
        return SLOPE_MISCONCEPTION
    if info.kind == EQUATION and len(info.points) == 2:
        return SLOPE_MISCONCEPTION
    return None


TABLE_COLUMNS = ("입력", "오개념ID", "문항", "유형", "정답", "틀린답", "OP", "분류기재분류")


def injection_table(problems: list[Problem]) -> list[dict[str, str]]:
    """문항 × 입력 전부의 주입 결과. 맞지 않는 조합은 틀린답·OP가 빈칸이다.

    `분류기재분류`는 S16 분류기(`classify_error`)가 그 틀린 답을 어느 OP로 보는지다 — 주입한 OP와
    다르면 두 표의 규칙 순서가 다른 곳이다(S20 보정이 참고한다). 판정 기준이 아니다.
    """
    rows: list[dict[str, str]] = []
    for problem in problems:
        kind = problem_type(problem)
        for item in ALL_INPUTS:
            result = inject(problem, item)
            rows.append(
                {
                    "입력": item,
                    "오개념ID": item if item in MISCONCEPTION_RULES else "",
                    "문항": problem["id"],
                    "유형": kind,
                    "정답": problem["answer"],
                    "틀린답": result.text if result else "",
                    "OP": result.op_code if result else "",
                    "분류기재분류": (classify_error(problem, result.text) or "") if result else "",
                }
            )
    return rows


def write_table(path: Path, problems: list[Problem]) -> list[dict[str, str]]:
    """주입 표를 CSV(UTF-8, BOM 없음, 줄바꿈 LF)로 쓴다."""
    rows = injection_table(problems)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TABLE_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return rows


# S27 매칭용 표 — 30문항 × 오개념 11건 중 틀린 답이 만들어지는 조합만(파일 순서 · 문항 순서)
MISCONCEPTION_ANSWERS_PATH = (
    Path(__file__).resolve().parents[4] / "golden" / "data" / "misconception_answers_lf.json"
)


def misconception_answer_rows(problems: list[Problem]) -> list[dict[str, str]]:
    """문항마다 오개념 ID 순서대로 주입한 틀린 답 — `golden.eval.misconception`이 거꾸로 읽는다.

    OP 코드만으로 부른 답(오개념 ID 없음)은 넣지 않는다. 매칭은 "틀린 답 → 오개념 ID"라서
    ID가 없는 답은 쓸 데가 없다.

    S43: 입력 목록은 `inputs_for(problem)`(B5 — 이미 단원으로 갈리는 자리)에서 받고 오개념 ID가 붙은
    결과만 남긴다. 일차함수는 `ALL_INPUTS = ALL_MISCONCEPTIONS + OP`라 S27 표와 글자까지 같다
    (테스트가 커밋본과 대조). 연립 문항은 연립 표의 오개념 ID 순서다. 새 단원 분기는 없다.
    """
    rows: list[dict[str, str]] = []
    for problem in problems:
        for mis_id in inputs_for(problem):
            result = inject(problem, mis_id)
            if result is None or result.misconception_id is None:
                continue
            rows.append(
                {
                    "problem_id": problem["id"],
                    "mis_id": mis_id,
                    "op_code": result.op_code,
                    "wrong_answer": result.text,
                }
            )
    return rows


# 매칭용 표 파일의 출처 줄(단원 → made_by 문자열 · 데이터) — 일차함수는 S27 커밋본 그대로
ANSWERS_MADE_BY: dict[str, str] = {
    LINEAR_UNIT: "python -m golden.sim.errors --answers-json (S27)",
    SYS_EQ_UNIT: "python -m golden.sim.errors --answers-json --unit sys_eq (S43)",
    LINEAR_INEQ_UNIT: "python -m golden.sim.errors --answers-json --unit linear_ineq (S59)",
}


def misconception_answers_document(problems: list[Problem], unit: str = LINEAR_UNIT) -> str:
    """매칭용 표 파일의 글 전체(UTF-8 · 들여쓰기 2 · 끝 줄바꿈 1개) — 테스트가 커밋본과 대조한다.

    `unit`은 파일 머리(schema·made_by)만 정한다 — schema는 매칭용 표 파일 이름에서 온다(S43 · B4).
    """
    rows = misconception_answer_rows(problems)
    document = {
        "schema": f"golden.{answers_path(unit).stem}.v1",
        "made_by": ANSWERS_MADE_BY[unit],
        "count": len(rows),
        "answers": rows,
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    """표를 CSV로 쓰고 입력별 적용 가능 문항 수를 찍는다."""
    parser = argparse.ArgumentParser(description="오개념 주입기 표(30문항 × 입력 전부)")
    parser.add_argument("--csv", type=Path, help="쓸 CSV 경로")
    parser.add_argument(
        "--answers-json", type=Path, help="S27 매칭용 오개념별 틀린 답 표(JSON)를 쓸 경로"
    )
    parser.add_argument(
        "--unit",
        default=LINEAR_UNIT,
        help="--answers-json의 단원(S43 · 기본 linear_fn · --csv는 일차함수 표 그대로)",
    )
    args = parser.parse_args(argv)
    if args.csv is None and args.answers_json is None:
        parser.error("--csv 또는 --answers-json 중 하나는 있어야 한다")
    if args.answers_json is not None:
        args.answers_json.parent.mkdir(parents=True, exist_ok=True)
        text = misconception_answers_document(load_problems(args.unit), args.unit)
        args.answers_json.write_text(text, encoding="utf-8")
        print(f"매칭용 표 {json.loads(text)['count']}행 · 파일 {args.answers_json}")
        if args.csv is None:
            return 0
    rows = write_table(args.csv, load_problems())
    for item in ALL_INPUTS:
        hits = [row for row in rows if row["입력"] == item and row["틀린답"]]
        print(f"{item}\t적용 문항 {len(hits)}/30")
    print(f"행 {len(rows)} · 파일 {args.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
