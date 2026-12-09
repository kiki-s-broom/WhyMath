"""오개념 주입기 core(S64) — 단원 폴더의 `error_rules.yaml`(규칙 표 · 데이터)로 틀린 답을 만든다.

옛 `golden/sim/errors.py`는 단원마다 딕셔너리 하나와 그것을 고르는 `if`를 가졌다(장부 B5).
여기서는 표가 단원 폴더의 데이터이고, 이 파일에는 **연산 모음**만 있다. 표의 한 행 =
(오개념 ID 또는 OP 코드 → 단계 목록), 한 단계 = (연산 이름 · 변형 · op_code). 조건문·식은 표에 없다.

연산 모음은 단원이 아니라 **문항의 식 구조**로 나뉜다(설계 `core/DESIGN.md` 2절):
- 본문 일차식(`op01`~`op08`) — 본문의 `y=ax+b`·두 점·키워드를 읽는다(number·expression 답).
- 식 두 개(`se_*`) — 문항 `equations` 칸(`=0` 꼴 좌변 2개)을 읽어 순서쌍 답을 만든다.
- 부등식 하나(`li_*`) — 문항 `inequality` 칸을 읽어 범위 답을 만든다.
연산 이름은 S62가 옛 함수 이름에서 앞 밑줄만 떼어 적은 그대로다
(`tests/golden/test_core_contract.py`가 동결).

같은 (문항, 오개념) 입력에는 언제나 같은 틀린 답이 나온다(LLM을 부르지 않는다). 옛 주입기와 전건
같다는 것은 `tests/golden/test_core_errors.py`가 세 단원 × 문항 × 입력 전부로 대조한다.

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

# 문항 식 파싱은 옛 코드의 단일 안전 진입점으로만 한다(코딩 헌법 R22-03 · core/grade.py와 같음).
from whymath_backend.l3.safe_parse import safe_parse_expr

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
# 식 두 개(문항 `equations`) — 순서쌍 답
# ──────────────────────────────────────────────────────────────────────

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

    옛 주입기에서 그대로 옮겼다(옛 주입기는 옛 모듈을 import하지 않으려고 이 파서를 두었다 ·
    core는 채점기 `core.grade`를 거쳐 안전 진입점 `safe_parse`를 쓰지만, 식 칸 읽기는 옛 결과와
    같게 이 파서로 한다). 일차식만 읽는 작은 재귀 하강 파서다. 곱은 한쪽이 상수일 때만,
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
            raise ValueError(f"남은 토큰: {self.tokens[self.index :]}")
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
    """식 두 개 문항 한 개 — 식 문자열 2개와 그 계수, 정답 순서쌍."""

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


def _pair_text(pair: _Pair) -> str:
    """순서쌍 문자열 — 문항 `answer`와 같은 `(x, y)` 꼴."""
    return f"({_num(pair[0])}, {_num(pair[1])})"


# ──────────────────────────────────────────────────────────────────────
# 부등식 하나(문항 `inequality`) — 범위 답
# ──────────────────────────────────────────────────────────────────────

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


def _ray_text(ray: _Ray) -> str:
    """범위 문자열 — 문항 `answer`와 같은 `x <op> <경계>` 꼴."""
    return f"x {ray[0]} {_num(ray[1])}"


# 다항식 식 하나(`expression` · S73 코어 갭) — (단항식)×(다항식)·(다항식)÷(단항식) 자리를
# SymPy 구조로 읽는다
def _pm_info(problem: Problem) -> Any:
    """문항 `expression`을 계산하지 않은 채(괄호 구조를 남겨) 읽는다."""
    text = grade.normalize(str(problem["expression"])).replace("^", "**")
    return safe_parse_expr(text, transformations=grade._TRANSFORMS, evaluate=False)


def _pm_spots(expr: Any, kind: str) -> list[tuple[Any, Any, tuple[Any, ...]]]:
    """(곱 전체 · 괄호 밖 인수 · 괄호 안 항들) — 괄호 하나인 곱만. 나눗셈 = 밖 인수의 음수 지수."""
    spots = []
    for node in sympy.preorder_traversal(expr):
        is_mul = isinstance(node, sympy.Mul)
        adds = [a for a in node.args if isinstance(a, sympy.Add)] if is_mul else []
        if len(adds) == 1:
            out = sympy.expand(sympy.Mul(*[a for a in node.args if a is not adds[0]]))
            is_div = any(e.is_negative for e in out.as_powers_dict().values())
            if kind == ("div" if is_div else "mul"):
                spots.append((node, out, adds[0].args))
    return spots


def _pm_text(expr: Any, node: Any, wrong: Any) -> list[str]:
    """그 자리만 틀리게 바꾼 식을 전개한 문자열(`^` 표기) 하나."""
    return [str(sympy.expand(expr.xreplace({node: wrong}))).replace("**", "^")]


def _pm_first_only(expr: Any, variant: str | None) -> list[str]:
    """M0017·M0563 분배 누락 — 괄호 밖 인수를 첫 항에만 곱하거나(mul) 나눈다(div)."""
    for node, out, terms in _pm_spots(expr, str(variant)):
        return _pm_text(expr, node, out * terms[0] + sympy.Add(*terms[1:]))
    return []


def _pm_negative(expr: Any, _variant: str | None) -> list[str]:
    """M0018 음수 분배 — 밖 계수가 음수일 때 둘째 항부터 원래 부호를 그대로 둔다."""
    for node, out, terms in _pm_spots(expr, "mul"):
        if out.as_coeff_Mul()[0] < 0:
            return _pm_text(expr, node, out * terms[0] - out * sympy.Add(*terms[1:]))
    return []


def _pm_exponent_product(expr: Any, _variant: str | None) -> list[str]:
    """M0561 지수법칙 — 같은 문자의 거듭제곱을 곱할 때 지수를 더하지 않고 곱한다.

    한쪽에만 있는 문자는 지수 그대로(곱하면 0이 되므로 합을 쓴다).
    """
    for node, out, terms in _pm_spots(expr, "mul"):
        powers, wrong = out.as_powers_dict(), sympy.Integer(0)
        for term in sympy.Add.make_args(sympy.expand(sympy.Add(*terms))):
            mine = term.as_powers_dict()
            wrong += (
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
        return _pm_text(expr, node, wrong)
    return []


# ──────────────────────────────────────────────────────────────────────
# 연산 모음 — 표의 연산 이름 → (문항을 읽는 함수, 후보 답을 만드는 함수)
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Operation:
    """연산 하나 — `read`가 문항을 식 구조 정보로 읽고, `make`가 (정보, 변형)으로 후보 답을 낸다."""

    read: Callable[[Problem], Any]
    make: Callable[[Any, str | None], list[str]]
    # 표가 이 연산에 적을 수 있는 변형 — 부호 연산만 변형이 꼭 있고, 나머지는 없음(None)만
    variants: tuple[str | None, ...] = (None,)


def _pair_candidates(
    rule: Callable[[_SysInfo], _Pair | None],
) -> Callable[[Any, str | None], list[str]]:
    """순서쌍 규칙 → 후보 답 목록. 답이 없거나 정답과 같으면 빈 목록(옛 순서쌍 주입과 같은 판정)."""

    def make(info: _SysInfo, _variant: str | None) -> list[str]:
        pair = rule(info)
        return [] if pair is None or pair == info.answer else [_pair_text(pair)]

    return make


def _ray_candidates(
    rule: Callable[[_IneqInfo], _Ray | None],
) -> Callable[[Any, str | None], list[str]]:
    """범위 규칙 → 후보 답 목록. 답이 없거나 정답과 같으면 빈 목록(옛 범위 주입과 같은 판정)."""

    def make(info: _IneqInfo, _variant: str | None) -> list[str]:
        ray = rule(info)
        return [] if ray is None or ray == info.answer else [_ray_text(ray)]

    return make


OPERATIONS: Mapping[str, _Operation] = {
    # 본문 일차식
    "op01": _Operation(_info, _op01, VARIANTS),
    "op02": _Operation(_info, _op02),
    "op03": _Operation(_info, _op03),
    "op04": _Operation(_info, _op04),
    "op05": _Operation(_info, _op05),
    "op06": _Operation(_info, _op06),
    "op07": _Operation(_info, _op07),
    "op08": _Operation(_info, _op08),
    # 식 두 개(`equations`)
    "se_lhs_only": _Operation(_sys_info, _pair_candidates(_se_lhs_only)),
    "se_one_equation": _Operation(_sys_info, _pair_candidates(_se_one_equation)),
    "se_transpose_sign": _Operation(_sys_info, _pair_candidates(_se_transpose_sign)),
    "se_partial_multiply": _Operation(_sys_info, _pair_candidates(_se_partial_multiply)),
    "se_distribute_first_only": _Operation(_sys_info, _pair_candidates(_se_distribute_first_only)),
    "se_negative_distribute": _Operation(_sys_info, _pair_candidates(_se_negative_distribute)),
    "se_not_applicable": _Operation(_sys_info, _pair_candidates(_se_not_applicable)),
    # 부등식 하나(`inequality`)
    "li_keep_direction": _Operation(_li_info, _ray_candidates(_li_keep_direction)),
    "li_transpose_flips": _Operation(_li_info, _ray_candidates(_li_transpose_flips)),
    "li_transpose_sign": _Operation(_li_info, _ray_candidates(_li_transpose_sign)),
    "li_partial_multiply": _Operation(_li_info, _ray_candidates(_li_partial_multiply)),
    "li_not_applicable": _Operation(_li_info, _ray_candidates(_li_not_applicable)),
    # 다항식 식 하나(`expression` · S73)
    "pm_first_only": _Operation(_pm_info, _pm_first_only, ("mul", "div")),
    "pm_negative": _Operation(_pm_info, _pm_negative),
    "pm_exponent_product": _Operation(_pm_info, _pm_exponent_product),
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
