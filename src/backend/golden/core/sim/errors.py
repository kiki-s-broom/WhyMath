"""오개념 주입기 core(S64) — 단원 폴더의 `error_rules.yaml`(규칙 표 · 데이터)로 틀린 답을 만든다.

옛 `golden/sim/errors.py`는 단원마다 딕셔너리 하나와 그것을 고르는 `if`를 가졌다(장부 B5).
여기서는 표가 단원 폴더의 데이터이고, 이 파일에는 **연산 모음**만 있다. 표의 한 행 =
(오개념 ID 또는 OP 코드 → 단계 목록), 한 단계 = (연산 이름 · 변형 · op_code). 조건문·식은 표에 없다.

연산 모음은 둘이다(설계 `core/DESIGN.md` 6-2 · S62R):
- 식 칸 연산 8개 — 문항 식 칸(`equations` · `inequality` · `expression`)을 계산하지 않은
  SymPy 트리로 읽어 맞는 자리 하나만 틀리게 바꾸고, 답은 답 유형(`pair` · `range` ·
  `expression`)의 바른 풀기·쓰기가 낸다. 연산은 그 자리가 연립의 한 식인지·부등식인지·다항식인지
  모른다(식 구조 무관).
- 본문 일차식 개념 연산(`op01`~`op08`) — 식 칸이 없는 문항의 본문(`y=ax+b`·두 점·키워드)을
  읽는다.
「적용 대상 아님」은 연산이 아니라 표의 빈 단계(`steps: []`)다.

같은 (문항, 오개념) 입력에는 언제나 같은 틀린 답이 나온다(LLM을 부르지 않는다). 옛 주입기와 전건
같다는 것은 `tests/golden/test_core_errors.py`(세 단원 · 옛 주입기 스냅숏)와
`tests/golden/test_s62r_injector_structure_free.py`(네 단원 · S62R 전 스냅숏 + 차이 표)가 대조한다.

명령줄(저장소의 src/backend 폴더에서): `python -m golden.core.sim.errors <단원 폴더 이름>` —
그 단원의 문항 × 입력 전부를 주입해 입력별 틀린 답 수를 찍는다(문항·답 글은 찍지 않는다).
"""

from __future__ import annotations

import ast
import math
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

import sympy
import yaml

from golden.core import grade
from golden.core.contract import UnitSpec, read_problems
from golden.core.loader import load_all, units_dir

# 문항 한 개(문항 JSON의 객체 그대로 · 읽기만 한다)
Problem = Mapping[str, Any]

# 규칙 표 파일 이름과 스키마(S62가 정했다 · 단원 폴더 필수 파일)
RULES_FILE = "error_rules.yaml"
RULES_SCHEMA = "golden.error_rules.v1"

# 부호 변형 이름 — 계산 과정의 어느 단계에서 부호를 틀리는가(표의 `variant` 값)
MUL_NEG = "mul_neg"  # (−)×(−)=(−) · (−)÷(−)=(−)
SUB_NEG = "sub_neg"  # a−(−b)를 a−b로
SUB_NEG_NEG = "sub_neg_neg"  # (−a)−(−b)를 (−a)−b로(빼지는 수도 음수일 때만)
FLIP = "flip"  # 정답과 부호만 반대
VARIANTS: tuple[str, ...] = (MUL_NEG, SUB_NEG, SUB_NEG_NEG, FLIP)

# 같은 단계에서 해 보는 후보 수 — 첫 후보가 정답이면 한 단계 더(두 번째) 보고, 그다음은 없다
MAX_CANDIDATES = 2


@dataclass(frozen=True)
class WrongAnswer:
    """주입기가 만든 틀린 답 1건. OP 코드만으로 불렀으면 misconception_id는 None이다."""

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
    expr = grade.parse(grade.normalize(answer))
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


# ──────────────────────────────────────────────────────────────────────
# 식 칸 연산(S62R · G1) — 식 구조를 모르는 다시쓰기 하나 + 답 유형별 풀기·쓰기
# ──────────────────────────────────────────────────────────────────────
#
# 설계 `core/DESIGN.md` 6-2. 문항의 식 칸(`equations` · `inequality` · `expression` —
# CONTRACT 2-1)을 계산하지 않은 SymPy 트리로 읽는다. 연산은 그 트리(또는 관계식의 한 항)에서
# **맞는 자리를 찾아 틀리게 바꾸기만** 하고, 바꾼 식을 답으로 만드는 일은 답 유형(`answer_kind`)의
# **바른** 풀기가 한다.
# 연산은 그 자리가 연립의 한 식인지·부등식인지·다항식인지 모른다 — 같은 함수가 같은 자리를 찾는다.
# 풀기·쓰기는 답 유형 4종(닫힌 집합 · CONTRACT 4절)에만 매인다. `number`는 계산 칸(`calculation`)이
# 있을 때만 낸다(없으면 본문 일차식 `op01`~`op08`이 맡는다 · DESIGN 6-2 끝 줄).


def _literal_list(problem: Problem, key: str) -> list[str]:
    """문항 칸의 목록 — 로더가 문자열로 바꿔 둔 `['…', '…']`도 목록으로 되돌린다."""
    raw: object = problem.get(key)
    if isinstance(raw, str):
        raw = ast.literal_eval(raw) if raw.strip().startswith("[") else [raw]
    if not isinstance(raw, list):
        raise ValueError(f"{problem.get('id', '?')}: {key}가 목록이 아니다")
    return [str(item) for item in raw]


# 관계 기호 — 표기 통일(문항은 ASCII지만 `≤`·`≥`도 받는다) · 두 글자짜리를 먼저 본다 · 방향 반대
_REL_NORMALIZE: tuple[tuple[str, str], ...] = (("≤", "<="), ("≦", "<="), ("≥", ">="), ("≧", ">="))
_REL_OPERATOR = re.compile(r"<=|>=|<|>|=")
_FLIP_OP: dict[str, str] = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}

# 답 유형별 답의 모양 — 순서쌍(문자 순서대로) · 범위(부등호, 경계) · 식(SymPy 식)
_Pair = tuple[Fraction, ...]
_Ray = tuple[str, Fraction]
# 관계식 한 변의 일차 꼴 — (문자별 계수, 상수)
_Side = tuple[tuple[Fraction, ...], Fraction]


@dataclass(frozen=True)
class _Form:
    """문항의 식 칸 하나 — 답 유형 · 트리들 · 관계 기호들 · 문자(이름 순).

    관계식 k번째 = (`parts[2k]` `ops[k]` `parts[2k+1]`). 식 하나(`expression`)는 `parts`가 그 식
    하나이고 `ops`가 비었다. `equations` 칸의 식은 `식 = 0`으로 읽는다(CONTRACT 2-1).
    """

    answer_type: str
    parts: tuple[sympy.Expr, ...]
    ops: tuple[str, ...]
    symbols: tuple[sympy.Symbol, ...]

    def replaced(self, index: int, tree: sympy.Expr) -> _Form:
        """`parts[index]`만 바꾼 식 칸."""
        parts = self.parts[:index] + (tree,) + self.parts[index + 1 :]
        return _Form(self.answer_type, parts, self.ops, self.symbols)


def _tree(text: str) -> sympy.Expr:
    """식 문자열 한 개를 계산하지 않은 트리로(채점기와 같은 안전 진입점)."""
    return grade.parse_unevaluated(text)


def _relation(text: str) -> tuple[sympy.Expr, str, sympy.Expr]:
    """관계식 문자열 → (좌변 트리, 관계 기호, 우변 트리). 관계 기호가 하나가 아니면 ValueError."""
    s = text
    for old, new in _REL_NORMALIZE:
        s = s.replace(old, new)
    ops = _REL_OPERATOR.findall(s)
    if len(ops) != 1:
        raise ValueError(f"관계 기호가 하나가 아니다: {text!r}")
    left, right = _REL_OPERATOR.split(s)
    return _tree(left), ops[0], _tree(right)


def _form(problem: Problem) -> _Form:
    """문항의 식 칸을 읽는다. 식 칸이 없거나 답 유형으로 풀 수 없으면 ValueError(읽기에서 멈춤)."""
    parts: list[sympy.Expr] = []
    ops: list[str] = []
    if "equations" in problem:
        for text in _literal_list(problem, "equations"):
            parts += [_tree(text), sympy.Integer(0)]
            ops.append("=")
    if "inequality" in problem:
        left, op, right = _relation(str(problem["inequality"]))
        parts += [left, right]
        ops.append(op)
    if "expression" in problem:
        parts.append(_tree(str(problem["expression"])))
    if "calculation" in problem:  # S73R: 수 답의 계산 칸(자연수와 +·-·*·괄호)
        parts.append(_tree(str(problem["calculation"])))
    if not parts:
        raise ValueError(f"{problem.get('id', '?')}: 식 칸이 없다")
    free: set[sympy.Symbol] = set()
    for part in parts:
        free |= {s for s in part.free_symbols if isinstance(s, sympy.Symbol)}
    form = _Form(
        str(problem["answer_kind"]),
        tuple(parts),
        tuple(ops),
        tuple(sorted(free, key=lambda s: s.name)),
    )
    if _solve_form(form) is None:
        raise ValueError(f"{problem.get('id', '?')}: 식 칸을 답 유형으로 풀 수 없다")
    return form


# ── 답 유형별 바른 풀기 ─────────────────────────────────────────────────


def _fraction(value: sympy.Expr) -> Fraction:
    """SymPy 수 → 분수(소수 표기도 정확히). 수가 아니면 ValueError."""
    if isinstance(value, sympy.Rational):
        return Fraction(int(value.p), int(value.q))
    if isinstance(value, sympy.Float):
        return Fraction(str(value))
    raise ValueError(f"수가 아니다: {value}")


def _side(tree: sympy.Expr, symbols: tuple[sympy.Symbol, ...]) -> _Side:
    """관계식 한 변 → (문자별 계수, 상수). 일차가 아니면 ValueError."""
    expanded = sympy.expand(tree)
    try:
        poly = sympy.Poly(expanded, *symbols) if symbols else None
    except sympy.PolynomialError as exc:
        raise ValueError(f"다항식이 아니다: {tree}") from exc
    if poly is None:
        return (), _fraction(expanded)
    if poly.total_degree() > 1:
        raise ValueError(f"일차가 아니다: {tree}")
    unit = (0,) * len(symbols)
    coeffs = []
    for k in range(len(symbols)):
        mono = tuple(1 if j == k else 0 for j in range(len(symbols)))
        coeffs.append(_fraction(poly.coeff_monomial(mono)))
    return tuple(coeffs), _fraction(poly.coeff_monomial(unit))


def _sides(form: _Form, k: int) -> tuple[_Side, _Side]:
    """k번째 관계식의 (좌변, 우변) 일차 꼴."""
    return _side(form.parts[2 * k], form.symbols), _side(form.parts[2 * k + 1], form.symbols)


def _collected(form: _Form, k: int) -> tuple[tuple[Fraction, ...], Fraction]:
    """k번째 관계식을 `계수·문자 ⋈ 상수`로 모은 것(문자항은 왼쪽, 상수는 오른쪽)."""
    (lc, lk), (rc, rk) = _sides(form, k)
    return tuple(a - b for a, b in zip(lc, rc, strict=True)), rk - lk


def _divide(
    coefficient: Fraction, op: str, constant: Fraction, *, flip_on_negative: bool = True
) -> _Ray | None:
    """`A·v op C`의 양변을 A로 나눈 범위. A가 음수면 방향을 뒤집는다(`flip_on_negative=False`면
    그대로 — 오개념 흉내). A가 0이면 None(반직선 하나가 아니다)."""
    if coefficient == 0:
        return None
    if coefficient < 0 and flip_on_negative:
        op = _FLIP_OP[op]
    return op, constant / coefficient


def _solve_pair(form: _Form) -> _Pair | None:
    """등식 둘 · 문자 둘 — 해가 하나면 문자 순서대로(크라메르). 아니면 None."""
    if len(form.ops) != 2 or len(form.symbols) != 2 or set(form.ops) != {"="}:
        return None
    (a1, b1), c1 = _collected(form, 0)
    (a2, b2), c2 = _collected(form, 1)
    det = a1 * b2 - a2 * b1
    if det == 0:
        return None
    return (c1 * b2 - c2 * b1) / det, (a1 * c2 - a2 * c1) / det


def _solve_range(form: _Form) -> _Ray | None:
    """부등식 하나 · 문자 하나 — 반직선 하나면 (부등호, 경계). 아니면 None."""
    if len(form.ops) != 1 or len(form.symbols) != 1 or form.ops[0] not in _FLIP_OP:
        return None
    (a,), c = _collected(form, 0)
    return _divide(a, form.ops[0], c)


def _solve_form(form: _Form) -> Any:
    """답 유형의 바른 풀기 — 순서쌍·범위·식. 그 유형으로 풀 수 없으면 None."""
    if form.answer_type == "pair":
        return _solve_pair(form)
    if form.answer_type == "range":
        return _solve_range(form)
    if form.answer_type == "expression" and not form.ops and len(form.parts) == 1:
        return sympy.expand(form.parts[0])
    if form.answer_type == "number" and not form.ops and len(form.parts) == 1:
        return form.parts[0].doit()  # S73R: 계산하지 않은 트리를 계산한 수
    return None


def _same(form: _Form, left: Any, right: Any) -> bool:
    """같은 답인가 — 식은 전개한 차가 0, 나머지는 값이 같다."""
    if form.answer_type == "expression":
        return bool(sympy.expand(left - right) == 0)
    return bool(left == right)


def _write(form: _Form, answer: Any) -> str:
    """답 유형별 쓰기 — 문항 `answer`와 같은 꼴(`(2, 3)` · `x > 3` · `6*x^3 + 15*x`)."""
    if form.answer_type == "pair":
        return "(" + ", ".join(_num(v) for v in answer) + ")"
    if form.answer_type == "range":
        return _ray_text(form.symbols[0].name, answer)
    return str(sympy.expand(answer)).replace("**", "^")


def _ray_text(letter: str, ray: _Ray) -> str:
    """범위 문자열 — `<문자> <부등호> <경계>` 꼴."""
    return f"{letter} {ray[0]} {_num(ray[1])}"


# ── 트리 자리 찾기 ─────────────────────────────────────────────────────


def _factors(node: Any) -> list[Any]:
    """곱 하나의 인수들 — 안에 든 곱은 풀어 놓는다(`- 2*(x - y)`의 −1·2·괄호).

    덧셈 안으로는 들어가지 않는다.
    """
    if not isinstance(node, sympy.Mul):
        return [node]
    return [f for arg in node.args for f in _factors(arg)]


def _spots(tree: Any, kind: str) -> list[tuple[Any, Any, tuple[Any, ...]]]:
    """(곱 전체 · 괄호 밖 인수 · 괄호 안 항들) — 괄호 하나인 곱만(트리 앞에서부터).

    괄호 밖 인수는 앞에 붙은 −까지 포함한다(`- 2*(x - y)`의 밖 인수는 −2). 나눗셈(`div`) = 밖 인수에
    문자의 음수 지수가 있다 — 수로만 된 분수 계수(`(1/2)*(…)`)는 곱셈(`mul`)이다.
    """
    spots: list[tuple[Any, Any, tuple[Any, ...]]] = []

    def visit(node: Any) -> None:
        if isinstance(node, sympy.Mul):
            factors = _factors(node)
            adds = [f for f in factors if isinstance(f, sympy.Add)]
            if len(adds) == 1:
                out = sympy.expand(sympy.Mul(*[f for f in factors if f is not adds[0]]))
                powers = out.as_powers_dict()
                is_div = any(not b.is_number and e.is_negative for b, e in powers.items())
                if kind == ("div" if is_div else "mul"):
                    spots.append((node, out, adds[0].args))
            for factor in factors:
                visit(factor)
            return
        for arg in node.args:
            visit(arg)

    visit(tree)
    return spots


def _rewrites(
    form: _Form, kind: str, wrong: Callable[[Any, tuple[Any, ...]], Any | None]
) -> list[_Form]:
    """모든 트리의 맞는 자리마다(트리 순서 · 자리 순서) 그 자리만 `wrong`으로 바꾼 식 칸."""
    forms: list[_Form] = []
    for index, tree in enumerate(form.parts):
        for node, out, terms in _spots(tree, kind):
            replacement = wrong(out, terms)
            if replacement is not None:
                forms.append(form.replaced(index, tree.xreplace({node: replacement})))
    return forms


def _relinear(form: _Form, k: int, left: _Side, right: _Side) -> _Form:
    """k번째 관계식을 일차 꼴 두 변으로 다시 쓴 식 칸(트리로 되돌린다)."""

    def tree(side: _Side) -> sympy.Expr:
        coeffs, constant = side
        terms = [
            sympy.Rational(c.numerator, c.denominator) * s
            for c, s in zip(coeffs, form.symbols, strict=True)
        ]
        return sympy.Add(*terms, sympy.Rational(constant.numerator, constant.denominator))

    return form.replaced(2 * k, tree(left)).replaced(2 * k + 1, tree(right))


# ── 연산 8개(+ 빈 단계) — (식 칸, 변형) → 답 후보(앞이 먼저) ───────────────


def distribute_first_only(form: _Form, variant: str | None) -> list[Any]:
    """M0017·M0563 분배 누락 — 괄호 밖 인수를 괄호 안 첫 항에만 곱한다(mul) · 나눈다(div)."""
    return [
        _solve_form(f)
        for f in _rewrites(
            form, str(variant), lambda out, terms: out * terms[0] + sympy.Add(*terms[1:])
        )
    ]


def distribute_keep_sign(form: _Form, _variant: str | None) -> list[Any]:
    """M0018 음수 분배 — 괄호 밖 수가 음수일 때 둘째 항부터 원래 부호를 그대로 둔다."""

    def wrong(out: Any, terms: tuple[Any, ...]) -> Any | None:
        if out.as_coeff_Mul()[0] >= 0:
            return None
        return out * terms[0] - out * sympy.Add(*terms[1:])

    return [_solve_form(f) for f in _rewrites(form, "mul", wrong)]


def exponent_product(form: _Form, _variant: str | None) -> list[Any]:
    """M0561 지수법칙 — 같은 밑의 거듭제곱을 곱할 때 지수를 더하지 않고 곱한다.

    한쪽에만 있는 문자는 지수 그대로(곱하면 0이 되므로 합을 쓴다).
    """

    def wrong(out: Any, terms: tuple[Any, ...]) -> Any:
        powers, result = out.as_powers_dict(), sympy.Integer(0)
        for term in sympy.Add.make_args(sympy.expand(sympy.Add(*terms))):
            mine = term.as_powers_dict()
            result += (
                out.as_coeff_Mul()[0]
                * term.as_coeff_Mul()[0]
                * sympy.Mul(
                    *[
                        b
                        ** (powers.get(b, 0) * mine.get(b, 0) or powers.get(b, 0) + mine.get(b, 0))
                        for b in set(powers) | set(mine)
                        if not b.is_number
                    ]
                )
            )
        return result

    return [_solve_form(f) for f in _rewrites(form, "mul", wrong)]


def transpose_keep_sign(form: _Form, _variant: str | None) -> list[Any]:
    """M0021 이항 시 부호 안 바꿈 — 첫 관계식을 첫 문자에 대해 정리하며 옮기는 항 하나를
    부호 그대로 반대 변으로 보낸다(= 그 항의 부호만 바뀐 식).

    옮기는 항: 왼쪽에 다른 문자항이 있으면 그것(문자 순), 없으면 왼쪽 상수항 → 오른쪽의 첫 문자항.
    첫 문자의 왼쪽 계수가 0이면(정리할 자리가 아님) 후보 없음.
    """
    if not form.ops:
        return []
    (lc, lk), (rc, rk) = _sides(form, 0)
    if lc[0] == 0:
        return []
    moved: list[tuple[_Side, _Side]] = []
    for j in range(1, len(lc)):
        if lc[j] != 0:
            moved.append(((lc[:j] + (-lc[j],) + lc[j + 1 :], lk), (rc, rk)))
    if not moved:  # 다른 문자항이 없을 때만 상수항·오른쪽 문자항을 옮긴다
        if lk != 0:
            moved.append(((lc, -lk), (rc, rk)))
        if rc[0] != 0:
            moved.append(((lc, lk), ((-rc[0],) + rc[1:], rk)))
    return [_solve_form(_relinear(form, 0, left, right)) for left, right in moved]


def scale_partial(form: _Form, variant: str | None) -> list[Any]:
    """M0022·M0566 양변에 수를 곱할 때 상수항 하나에는 안 곱한다(오른쪽 상수항 · 없으면 왼쪽).

    곱하는 수 k는 변형이 정한다 — `lcm`: 분수 계수를 없애는 분모의 최소공배수(정수뿐인 관계식은
    건너뛴다) · `match`: 첫 관계식의 마지막 문자 계수를 둘째 관계식과 맞추는 수(소거 · 관계식 둘에서
    계수가 0이거나 크기가 이미 같으면 곱할 일이 없어 후보 없음).
    """
    targets: list[tuple[int, Fraction]] = []
    if variant == "lcm":
        for k in range(len(form.ops)):
            (lc, lk), (rc, rk) = _sides(form, k)
            values = (*lc, lk, *rc, rk)
            if all(v.denominator == 1 for v in values):
                continue
            targets.append((k, Fraction(math.lcm(*(v.denominator for v in values)))))
    elif variant == "match" and len(form.ops) == 2:
        (a1, b1), _ = _collected(form, 0)
        (a2, b2), _ = _collected(form, 1)
        if 0 not in (a1, b1, a2, b2) and abs(a1) != abs(a2) and abs(b1) != abs(b2):
            targets.append((0, b2 / b1))
    answers: list[Any] = []
    for k, m in targets:
        (lc, lk), (rc, rk) = _sides(form, k)
        scaled = (tuple(c * m for c in lc), tuple(c * m for c in rc))
        if rk != 0:
            left, right = (scaled[0], lk * m), (scaled[1], rk)
        elif lk != 0:
            left, right = (scaled[0], lk), (scaled[1], rk * m)
        else:
            continue
        answers.append(_solve_form(_relinear(form, k, left, right)))
    return answers


def keep_direction(form: _Form, _variant: str | None) -> list[Any]:
    """M0564·M0028 음수로 나눌 때 방향을 그대로 둔다 — 모은 계수가 음수인 부등식 하나에서만."""
    if form.answer_type != "range" or _solve_range(form) is None:
        return []
    (a,), c = _collected(form, 0)
    return [_divide(a, form.ops[0], c, flip_on_negative=False)] if a < 0 else []


def flip_on_transpose(form: _Form, _variant: str | None) -> list[Any]:
    """M0565 이항과 음수 나눗셈을 헷갈림 — 항을 옮길 때마다 방향을 뒤집고 음수로 나눌 때는 그대로.

    옮기는 항 수 = 왼쪽 상수항(0이 아니면 1) + 오른쪽 문자항(0이 아니면 1)(같은 변의 같은 종류 항은
    먼저 합친다). 두 실수가 상쇄되면 정답과 같아 후보에서 빠진다."""
    if form.answer_type != "range" or _solve_range(form) is None:
        return []
    (_, lk), (rc, _) = _sides(form, 0)
    moves = int(lk != 0) + int(rc[0] != 0)
    op = _FLIP_OP[form.ops[0]] if moves % 2 else form.ops[0]
    (a,), c = _collected(form, 0)
    return [_divide(a, op, c, flip_on_negative=False)]


def first_relation_only(form: _Form, _variant: str | None) -> list[Any]:
    """M0029 한 식만 대입 — 첫 관계식만 쓰고 나머지 문자는 0으로(계수가 0이 아닌 첫 문자를 푼다)."""
    if form.answer_type != "pair" or len(form.ops) < 2:
        return []
    coeffs, c = _collected(form, 0)
    for j, a in enumerate(coeffs):
        if a != 0:
            return [tuple(c / a if i == j else Fraction(0) for i in range(len(coeffs)))]
    return []


# ──────────────────────────────────────────────────────────────────────
# 연산 모음 — 표의 연산 이름 → (문항을 읽는 함수, 후보 답을 만드는 함수)
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Operation:
    """연산 하나 — `read`가 문항을 읽고, `make`가 (읽은 것, 변형)으로 후보 답 글을 낸다."""

    read: Callable[[Problem], Any]
    make: Callable[[Any, str | None], list[str]]
    # 표가 이 연산에 적을 수 있는 변형 — 변형이 꼭 있는 연산만 이름들, 나머지는 없음(None)만
    variants: tuple[str | None, ...] = (None,)


def swap_sum_product(form: _Form, _variant: str | None) -> list[Any]:
    """M0599 합·곱의 법칙 혼동 — 덧셈 자리 하나를 곱셈으로(곱셈이면 덧셈으로) 바꾼다(S73R)."""
    out: list[Any] = []
    for index, tree in enumerate(form.parts):
        for node in sympy.preorder_traversal(tree):
            minus = any(a.could_extract_minus_sign() for a in node.args)
            if isinstance(node, sympy.Add) and not minus:  # 빼는 항이 있는 덧셈은 M0418 자리
                new: Any = sympy.Mul(*node.args, evaluate=False)
            elif isinstance(node, sympy.Mul) and not node.could_extract_minus_sign():
                new = sympy.Add(*node.args, evaluate=False)
            else:
                continue
            out.append(_solve_form(form.replaced(index, tree.xreplace({node: new}))))
    return out


def keep_overlap(form: _Form, _variant: str | None) -> list[Any]:
    """M0418 중복 계산 — 덧셈에서 빼는 항(겹치는 경우)을 빼지 않고 그냥 더한다(S73R)."""
    out: list[Any] = []
    for index, tree in enumerate(form.parts):
        for node in sympy.preorder_traversal(tree):
            if isinstance(node, sympy.Add):
                kept = [a for a in node.args if not a.could_extract_minus_sign()]
                if 0 < len(kept) < len(node.args):
                    new = sympy.Add(*kept, evaluate=False)
                    out.append(_solve_form(form.replaced(index, tree.xreplace({node: new}))))
    return out


def _form_operation(
    rule: Callable[[_Form, str | None], list[Any]], variants: tuple[str | None, ...] = (None,)
) -> _Operation:
    """식 칸 연산 → 연산 모음 칸. 후보 중 풀 수 없거나(None) 정답과 같은 것을 빼고, 남은 첫 것을
    답 유형대로 쓴다(맞는 자리 중 틀린 답이 나오는 첫 자리 하나 · 옛 연산과 같은 판정)."""

    def make(form: _Form, variant: str | None) -> list[str]:
        correct = _solve_form(form)
        for answer in rule(form, variant):
            if answer is not None and not _same(form, answer, correct):
                return [_write(form, answer)]
        return []

    return _Operation(_form, make, variants)


OPERATIONS: Mapping[str, _Operation] = {
    # 본문 일차식(식 칸 없는 문항의 본문 글을 읽는 개념 연산 · DESIGN 6-2 끝 줄)
    "op01": _Operation(_info, _op01, VARIANTS),
    "op02": _Operation(_info, _op02),
    "op03": _Operation(_info, _op03),
    "op04": _Operation(_info, _op04),
    "op05": _Operation(_info, _op05),
    "op06": _Operation(_info, _op06),
    "op07": _Operation(_info, _op07),
    "op08": _Operation(_info, _op08),
    # 식 칸 연산(식 구조 무관 · S62R)
    "distribute_first_only": _form_operation(distribute_first_only, ("mul", "div")),
    "distribute_keep_sign": _form_operation(distribute_keep_sign),
    "exponent_product": _form_operation(exponent_product),
    "transpose_keep_sign": _form_operation(transpose_keep_sign),
    "scale_partial": _form_operation(scale_partial, ("lcm", "match")),
    "keep_direction": _form_operation(keep_direction),
    "flip_on_transpose": _form_operation(flip_on_transpose),
    "first_relation_only": _form_operation(first_relation_only),
    "swap_sum_product": _form_operation(swap_sum_product),  # S73R
    "keep_overlap": _form_operation(keep_overlap),  # S73R
}


# ──────────────────────────────────────────────────────────────────────
# 규칙 표 읽기 — 단원 폴더의 `error_rules.yaml`
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Step:
    """규칙의 한 단계 — 연산 이름 · 변형(없으면 None) · 돌려줄 OP 코드."""

    op: str
    variant: str | None
    op_code: str


@dataclass(frozen=True)
class Rule:
    """규칙 한 행 — 오개념 ID 또는 OP 코드와 단계 목록(앞이 먼저)."""

    id: str
    steps: tuple[Step, ...]

    @property
    def records_misconception(self) -> bool:
        """틀린 답에 오개념 ID를 남기는가.

        행 ID가 단계의 OP 코드 자체면 OP 코드로 부른 것이라 남기지 않는다(옛 `OP_RULES`).
        """
        return all(step.op_code != self.id for step in self.steps)


# OP 코드 꼴(`OP_00` 미분류 · `OP_01`~ 오류 유형 — 정본 `golden.sim.seed_extract.OP_CODES`)
_OP_CODE = re.compile(r"OP_\d{2}")


def _read_step(rule_id: str, raw: object) -> Step:
    """표의 단계 한 칸 → `Step`. 모르는 연산·변형은 멈춘다(빈 답이 "안 맞는다"로 숨지 않게)."""
    if not isinstance(raw, dict) or set(raw) != {"op", "variant", "op_code"}:
        raise ValueError(f"{rule_id}: 단계는 op·variant·op_code 세 칸이어야 한다({raw!r})")
    op, variant, op_code = raw["op"], raw["variant"], raw["op_code"]
    if op not in OPERATIONS:
        raise ValueError(f"{rule_id}: 연산 모음에 없는 연산 {op!r}")
    if variant not in OPERATIONS[op].variants:
        # 옛 주입기처럼 읽기에서 막는다 — 부호 연산에 변형이 없으면 계산이 한 번도 틀리지 않아
        # 그 규칙은 늘 빈 답이 되고, 다른 연산에 적은 변형은 아무 말 없이 무시된다
        raise ValueError(f"{rule_id}: 연산 {op}에 맞지 않는 변형 {variant!r}")
    if not isinstance(op_code, str) or not _OP_CODE.fullmatch(op_code):
        raise ValueError(f"{rule_id}: op_code는 OP_두자리 꼴이어야 한다({op_code!r})")
    return Step(op=op, variant=variant, op_code=op_code)


def _rules_at(root: Path) -> dict[str, Rule]:
    """단원 폴더 → 오개념 ID(또는 OP 코드) → 규칙(파일 순서). 틀린 표는 빈 표로 두지 않고 멈춘다."""
    path = root / RULES_FILE
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema") != RULES_SCHEMA:
        raise ValueError(f"규칙 표 스키마가 {RULES_SCHEMA}가 아니다: {path}")
    rows = raw.get("rules")
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"규칙 표에 rules 목록이 없다: {path}")
    table: dict[str, Rule] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError(f"규칙 행에 id가 없다: {path}")
        rule_id = row["id"]
        if rule_id in table:
            raise ValueError(f"규칙 ID 중복: {rule_id} ({path})")
        steps = row.get("steps")
        if not isinstance(steps, list):
            raise ValueError(f"{rule_id}: steps가 목록이 아니다 ({path})")
        table[rule_id] = Rule(rule_id, tuple(_read_step(rule_id, step) for step in steps))
    return table


def rules(spec: UnitSpec) -> dict[str, Rule]:
    """그 단원의 규칙 표 — 부를 때마다 파일에서 읽는다(공통 규칙 4 · 캐싱 금지)."""
    return _rules_at(spec.root)


def _ids_beside(units_root: Path) -> frozenset[str]:
    """같은 `units/` 아래 단원 폴더 전부의 규칙 ID 합집합.

    다른 단원의 ID를 오타와 구별하는 데만 쓴다(이 문항엔 안 맞는다 → None · 오타 → ValueError).
    """
    ids: set[str] = set()
    for spec in load_all(units_root).values():
        if (spec.root / RULES_FILE).is_file():
            ids.update(_rules_at(spec.root))
    return frozenset(ids)


# ──────────────────────────────────────────────────────────────────────
# 주입
# ──────────────────────────────────────────────────────────────────────


def _first_wrong(spec: UnitSpec, problem: Problem, candidates: list[str]) -> str | None:
    """후보를 앞에서부터 채점한 첫 오답. 첫 후보가 정답이면 한 단계 더, 그것도 정답이면 None."""
    for text in candidates[:MAX_CANDIDATES]:
        if not grade.is_correct(spec, problem, text):
            return text
    return None


def inject(spec: UnitSpec, problem: Problem, misconception_id: str) -> WrongAnswer | None:
    """문항과 오개념 ID(또는 OP 코드)로 결정적인 틀린 답을 만든다. 문항에 맞지 않으면 None.

    그 단원 표에 없는 입력은 — 다른 단원 표에 있으면 None(이 문항엔 안 맞는다), 어느 표에도 없으면
    ValueError(오타를 "안 맞는다"로 숨기지 않는다 · 옛 주입기와 같다).
    """
    rule = rules(spec).get(misconception_id)
    if rule is None:
        if misconception_id in _ids_beside(spec.root.parent):
            return None
        raise ValueError(f"주입할 수 없는 입력이다(규칙 표에 없음): {misconception_id}")
    recorded = misconception_id if rule.records_misconception else None
    infos: dict[Callable[[Problem], Any], Any] = {}  # 식 구조별 문항 정보(한 번만 읽는다)
    for step in rule.steps:
        operation = OPERATIONS[step.op]
        if operation.read not in infos:
            infos[operation.read] = operation.read(problem)
        text = _first_wrong(spec, problem, operation.make(infos[operation.read], step.variant))
        if text is not None:
            return WrongAnswer(text=text, op_code=step.op_code, misconception_id=recorded)
    return None


def inputs_for(spec: UnitSpec) -> tuple[str, ...]:
    """러너가 돌려 볼 입력 목록 — 그 단원 규칙 표의 행 ID(파일 순서)."""
    return tuple(rules(spec))


def topic_misconception(spec: UnitSpec, problem: Problem) -> str | None:
    """문항이 묻는 개념의 오개념 ID — 문항 `misconception_ids` 중 그 단원 표에 있는 첫 ID.

    칸이 없거나 표에 있는 ID가 없으면 None.

    설계 `core/DESIGN.md` 1절: 옛 주입기는 단원마다 고르는 법이 달랐고(본문 유형으로 · 연계 칸으로),
    S64가 본문 유형으로 고르던 단원의 결과를 문항 칸으로 옮겨 규칙이 하나가 됐다.
    """
    if "misconception_ids" not in problem:
        return None
    table = rules(spec)
    linked = [m for m in _literal_list(problem, "misconception_ids") if m in table]
    return linked[0] if linked else None


def answer_rows(spec: UnitSpec, problems: list[Problem]) -> list[dict[str, str]]:
    """문항마다 입력 순서대로 주입한 틀린 답 중 오개념 ID가 붙은 것 — 오개념 매칭용 표의 행.

    옛 `misconception_answer_rows`와 같은 모양(problem_id · mis_id · op_code · wrong_answer)이다.
    """
    rows: list[dict[str, str]] = []
    for problem in problems:
        for mis_id in inputs_for(spec):
            result = inject(spec, problem, mis_id)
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


def main(argv: list[str]) -> int:
    """명령줄 — `python -m golden.core.sim.errors <단원 폴더 이름>`. 입력별 틀린 답 수만 찍는다."""
    if len(argv) != 1:
        print("사용법: python -m golden.core.sim.errors <단원 폴더 이름>", file=sys.stderr)
        return 2
    specs = load_all()
    if argv[0] not in specs:
        print(f"단원 폴더가 없다: {argv[0]} ({units_dir()})", file=sys.stderr)
        return 2
    spec = specs[argv[0]]
    problems = read_problems(spec.root)
    total = 0
    for mis_id in inputs_for(spec):
        hits = sum(1 for p in problems if inject(spec, p, mis_id) is not None)
        total += hits
        print(f"{mis_id}\t틀린 답 {hits}/{len(problems)}")
    print(f"입력 {len(inputs_for(spec))} · 문항 {len(problems)} · 틀린 답 {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
