"""범위 답(`answer_type: range`) 수학 검사 — x 하나의 일차부등식 V2(S57 · 인용 F-Q2).

[무엇을 보나 · 지시문 S57 할 일 ①]
- 후보의 `inequality`(문자열 1개)를 SymPy로 읽어 x에 대해 푼다(`solveset` · 실수 범위).
- 해가 반직선 하나인가(빈 집합·모든 실수·양쪽이 막힌 구간이 아님) · 경계가 정수인가
  (스펙 `boundary_domain: integer`) · x 밖의 미지수가 없는가 · 일차인가.
- 후보의 `answer`(문자열 1개 · `x > 3`·`x <= -1` 꼴)를 같은 구간으로 읽어 해와 **집합으로**
  같은지 본다.
- 정답 부등호 종류 라벨(`<`·`>`·`≤`·`≥`)을 해 구간에서 계산한다(보고의 부등호 분포 · 스펙
  `inequality_signs` 대비). 라벨은 후보에 써 넣지 않는다(후보를 고치지 않는다 — S38 지키는 것).

[표기 통일]
- `≤`·`<=`·`=<`·`\\le`·`\\leq`는 모두 `<=`, `≥`·`>=`·`=>`·`\\ge`·`\\geq`는 모두 `>=`로 읽는다.
- 부등호는 하나만 받는다(`1 < x < 3` 같은 두 겹 부등식은 범위 답 하나가 아니다).

이 모듈은 content/의 검사 도구다. 골든 패스 채점(`golden.grade`)의 단원 분기가 아니다
(분기 장부 `core/HISTORY.md` 대상 아님 · S70 이동 전 `golden/CONTRACT.md`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

import sympy
from sympy.parsing.sympy_parser import standard_transformations

from whymath_backend.l3.safe_parse import safe_parse_expr

# 미지수
X = sympy.Symbol("x")

# 정답 부등호 종류 라벨(스펙 `inequality_signs`의 키와 같은 글자)
SIGN_LABELS: tuple[str, ...] = ("<", ">", "≤", "≥")

# 표기 통일 표 — 긴 것부터 바꾼다(`\\leq`를 `\\le`보다 먼저)
_NORMALIZE: tuple[tuple[str, str], ...] = (
    ("\\leq", "<="),
    ("\\geq", ">="),
    ("\\le", "<="),
    ("\\ge", ">="),
    ("\\lt", "<"),
    ("\\gt", ">"),
    ("≤", "<="),
    ("≦", "<="),
    ("≥", ">="),
    ("≧", ">="),
    ("=<", "<="),
    ("=>", ">="),
)
# 부등호 하나(두 글자짜리를 먼저 본다)
_OPERATOR = re.compile(r"<=|>=|<|>")
# 식 한쪽에 올 수 있는 글자 — 수·x·사칙·거듭제곱·괄호·소수점·공백
_SIDE_ALLOWED = re.compile(r"^[0-9x+\-*/^(). ]+$")
_SIDE_MAX_LEN = 200
# x 말고 다른 글자(다른 미지수·함수 이름)
_FOREIGN_LETTER = re.compile(r"[A-Za-wyz]")
# 답 꼴: x 부등호 수(정수 또는 분자/분모) — x는 왼쪽에만
_ANSWER = re.compile(r"^x(<=|>=|<|>)(-?\d+(?:/\d+)?)$")


class RangeParseError(ValueError):
    """부등식·답 문자열을 범위로 읽지 못했다(사유는 메시지에 있다)."""


@dataclass(frozen=True)
class Inequality:
    """읽은 부등식 하나 — 좌변·부등호·우변(부등호는 `<`·`>`·`<=`·`>=` 넷 중 하나)."""

    lhs: sympy.Expr
    op: str
    rhs: sympy.Expr

    def relation(self) -> sympy.Basic:
        """SymPy 관계식(`Lt`·`Gt`·`Le`·`Ge`)."""
        maker = {"<": sympy.Lt, ">": sympy.Gt, "<=": sympy.Le, ">=": sympy.Ge}[self.op]
        result: sympy.Basic = maker(self.lhs, self.rhs)
        return result


def normalize(text: str) -> str:
    """부등호 표기를 `<`·`>`·`<=`·`>=` 넷으로 맞추고 `$`를 걷는다(내용은 바꾸지 않는다)."""
    s = text.replace("$", "")
    for old, new in _NORMALIZE:
        s = s.replace(old, new)
    return s


def _parse_side(text: str) -> sympy.Expr:
    """부등식 한쪽 → SymPy 식(옛 안전 파서 경유). 읽지 못하면 RangeParseError."""
    s = text.strip()
    if not s or len(s) > _SIDE_MAX_LEN or not _SIDE_ALLOWED.match(s):
        raise RangeParseError("허용되지 않는 문자")
    try:
        expr = safe_parse_expr(
            s.replace("^", "**"),
            local_dict={"x": X},
            transformations=standard_transformations,
            evaluate=True,
        )
    except (ValueError, SyntaxError, TypeError) as exc:
        raise RangeParseError(f"식을 읽지 못함({type(exc).__name__})") from exc
    if not isinstance(expr, sympy.Expr):
        raise RangeParseError("수식이 아님")
    return expr


def parse_inequality(text: str) -> Inequality:
    """부등식 문자열 → `Inequality`. 부등호가 하나가 아니거나 읽지 못하면 RangeParseError."""
    s = normalize(text)
    ops = _OPERATOR.findall(s)
    if len(ops) != 1 or "=" in _OPERATOR.sub("", s):
        raise RangeParseError("부등호가 하나가 아님")
    left, right = _OPERATOR.split(s)
    return Inequality(lhs=_parse_side(left), op=ops[0], rhs=_parse_side(right))


def parse_answer(text: str) -> sympy.Set:
    """답 문자열(`x > 3`·`x ≤ -1` 꼴) → 실수 구간. 꼴이 다르면 RangeParseError."""
    s = re.sub(r"\s+", "", normalize(text))
    found = _ANSWER.match(s)
    if not found:
        raise RangeParseError("'x 부등호 수' 꼴이 아님")
    op, num = found.group(1), Fraction(found.group(2))
    bound = sympy.Rational(num.numerator, num.denominator)
    intervals: dict[str, sympy.Set] = {
        "<": sympy.Interval.open(-sympy.oo, bound),
        "<=": sympy.Interval(-sympy.oo, bound),
        ">": sympy.Interval.open(bound, sympy.oo),
        ">=": sympy.Interval(bound, sympy.oo),
    }
    return intervals[op]


def ray_parts(sol: sympy.Set) -> tuple[sympy.Expr, str] | None:
    """해 집합이 반직선 하나면 (경계, 부등호 라벨), 아니면 None."""
    if not isinstance(sol, sympy.Interval):
        return None
    if sol.start == -sympy.oo and sol.end != sympy.oo:
        return sol.end, ("<" if sol.right_open else "≤")
    if sol.end == sympy.oo and sol.start != -sympy.oo:
        return sol.start, (">" if sol.left_open else "≥")
    return None


def solve(ineq: Inequality) -> sympy.Set:
    """부등식을 실수 범위에서 x에 대해 푼 해 집합."""
    result: sympy.Set = sympy.solveset(ineq.relation(), X, domain=sympy.S.Reals)
    return result


def range_reasons(inequality: str, answer: str, boundary_domain: str | None) -> list[str]:
    """범위 답 후보 하나의 V2 탈락 사유(없으면 빈 목록). 첫 사유에서 멈춘다(pair V2와 같다)."""
    foreign = sorted(set(_FOREIGN_LETTER.findall(_strip_latex_commands(normalize(inequality)))))
    if foreign:
        return [f"부등식에 x 밖의 미지수 {foreign}"]
    try:
        ineq = parse_inequality(inequality)
    except RangeParseError as exc:
        return [f"부등식을 읽지 못함({exc})"]
    expr = sympy.expand(ineq.lhs - ineq.rhs)
    extra = sorted(str(s) for s in expr.free_symbols - {X})
    if extra:
        return [f"부등식에 x 밖의 미지수 {extra}"]
    if X not in (ineq.lhs.free_symbols | ineq.rhs.free_symbols):
        return ["부등식에 x가 없음"]
    if X in expr.free_symbols:
        try:
            poly = sympy.Poly(expr, X)
        except sympy.PolynomialError:
            return ["일차가 아님(분모·지수에 미지수)"]
        if poly.degree() > 1:
            return [f"일차가 아님(차수 {poly.degree()})"]
    sol = solve(ineq)
    if sol == sympy.S.EmptySet:
        return ["해가 없음"]
    if sol == sympy.S.Reals:
        return ["해가 모든 실수"]
    parts = ray_parts(sol)
    if parts is None:
        return [f"해가 반직선 하나가 아님({sol})"]
    bound, _label = parts
    if boundary_domain == "integer" and not bound.is_integer:
        return [f"경계 {bound}가 정수가 아님"]
    try:
        given = parse_answer(answer)
    except RangeParseError as exc:
        return [f"answer 형식({exc})"]
    if given != sol:
        return [f"answer가 해와 다름(해 {format_ray(sol)})"]
    return []


def _strip_latex_commands(text: str) -> str:
    """백슬래시 명령(`\\frac` 등)을 걷는다 — 미지수 글자 검사가 명령 이름을 잡지 않게."""
    return re.sub(r"\\[A-Za-z]+", "", text)


def format_ray(sol: sympy.Set) -> str:
    """반직선 해 → `x > 3` 꼴 글(반직선이 아니면 SymPy 표기 그대로)."""
    parts = ray_parts(sol)
    if parts is None:
        return str(sol)
    bound, label = parts
    return f"x {label} {bound}"


def answer_sign(inequality: str) -> str | None:
    """정답 부등호 종류 라벨 — 부등식을 풀어 반직선이면 `<`·`>`·`≤`·`≥`, 아니면 None.

    V2를 통과한 후보(부등식을 이미 읽었다)만 받는다. 못 읽으면 RangeParseError가 그대로 올라간다
    (라벨 없음으로 삼키면 분포 숫자가 조용히 줄어든다).
    """
    sol = solve(parse_inequality(inequality))
    parts = ray_parts(sol)
    return parts[1] if parts is not None else None


def coefficient_key(inequality: str) -> frozenset[tuple[int | str, ...]]:
    """부등식의 (x 계수, 상수, 부등호) 조합 — 부호만 맞춘다(x 계수가 양수가 되게 · 방향도 함께).

    V2를 통과한 후보(부등식을 이미 읽었다)만 받는다. 못 읽으면 예외가 그대로 올라간다.
    pair의 `verify.coefficient_key`와 같은 뜻(두 모델 사이 계수·상수 조합 완전 일치 · V3)이다.
    """
    ineq = parse_inequality(inequality)
    expr = sympy.expand(ineq.lhs - ineq.rhs)
    a, c = sympy.nsimplify(expr.coeff(X, 1)), sympy.nsimplify(expr.subs({X: 0}))
    op = ineq.op
    if a < 0:
        flip = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
        a, c, op = -a, -c, flip[op]
    return frozenset({(str(a), str(c), op)})
