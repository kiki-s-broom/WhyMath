"""수 답(`answer_type: number`) 수학 검사 — 경우의 수 문장제의 V2(S72R · 인용 F-Q3).

[무엇을 보나 · S72(1회차)의 `expression_answer`와 같은 자리]
- 후보의 `answer`(자연수 하나를 담은 문자열)와 `calculation`(그 수를 세는 계산 · 문자열 1개)을 본다.
  `calculation`은 자연수와 `+`·`-`·`*`·괄호만 쓴 산술식이다 —
  예 `4*3`(곱의 법칙) · `5+3`(합의 법칙) · `6+4-2`(겹치는 경우를 뺀 합) · `3*2+4`(두 법칙을 함께).
- **정답 동치:** `calculation`을 계산한 값 == `answer`(정수 비교).
- **해 영역:** 스펙 `solution_domain: positive_integer` — 답은 1 이상의 자연수이고 상한
  (`ANSWER_CAP`) 이하다(경우의 수 문항이 셀 수 있는 크기).
- **계산할 것이 있다:** 연산자가 하나도 없는 수(`12`)는 세는 과정이 없다 — 문항이 아니다
  (식 답의 「이미 정리된 식」 거부와 같은 뜻).
- 문자·나눗셈·거듭제곱·소수·0·부호만 붙인 수는 받지 않는다(중2 경우의 수의 두 법칙은 더하기·
  곱하기·겹친 것 빼기로 끝난다 — 순열·조합의 나눗셈은 고교 [12직수04-01] 범위다).
- 읽기는 SymPy 단일 입구 `safe_parse_expr`만 쓴다(expression_answer와 같다).

[core 비교기를 왜 import하지 않나]
`golden.core.grade.compare_number`는 학생 답 판정용이다(「마지막 `=` 뒤만 답」 · 계산 전 식도 정답).
이 검사는 생성된 계산 글 자체가 규칙에 맞는지 봐야 해서 그대로 쓸 수 없다. core는 고치지 않는다.

[해 영역 두 가지 · S76G]
스펙 `solution_domain`으로 갈린다(단원 이름이 아니라 스펙 값 · 없으면 `positive_integer`).
- `positive_integer`(S72R 그대로 · 경우의 수): 위 규칙. 이 길의 동작은 S76G에서
  한 글자도 바꾸지 않았다.
- `rational`(S76G · 유리수와 순환소수 같은 단원): 답은 정수 또는 기약분수 `a/b`(앞에 `-` 하나 가능 ·
  b > 1 · a와 b는 서로소). `calculation`은 정수와 `+`·`-`·`*`·`/`·괄호만 쓴 산술식이며 연산자가
  하나 이상 있다(소수·문자·거듭제곱 금지 — 순환소수는 분수로 고쳐 쓴 계산을 적는다). 0으로 나누면
  거부하고, 값은 분수로 정확히 계산해(`Fraction`) 답과 같아야 한다. 답의 분자·분모 크기 상한은
  `RATIONAL_CAP`이다. 부호만 붙인 수는 맨 앞이나 여는 괄호 바로 뒤에서만 받는다(`3*-2`는 거부 ·
  `3*(-2)`는 받음).

이 모듈은 content/의 검사 도구다. 골든 패스 채점의 단원 분기가 아니다(분기 장부 대상 아님 ·
`range_answer`·`expression_answer`와 같은 자리).
"""

from __future__ import annotations

import re
from fractions import Fraction
from math import gcd

import sympy
from sympy.parsing.sympy_parser import standard_transformations

from whymath_backend.l3.safe_parse import safe_parse_expr

# 해 영역(스펙 `solution_domain` · S76G) — 스펙 로더(`spec.NUMBER_DOMAINS`)와 같은 값
DOMAIN_POSITIVE_INTEGER = "positive_integer"
DOMAIN_RATIONAL = "rational"
NUMBER_DOMAINS: tuple[str, ...] = (DOMAIN_POSITIVE_INTEGER, DOMAIN_RATIONAL)

# 답 상한 — 중2 경우의 수 문항이 손으로 셀 수 있는 크기(이보다 크면 문항이 아니라 계산 연습이다)
ANSWER_CAP = 10000
_MAX_LEN = 120

# 답 글 — 0으로 시작하지 않는 자연수(앞뒤 공백만 허용)
_POSITIVE_INT = re.compile(r"^[1-9]\d*$")
# 계산 글에 올 수 있는 글자 — 수·더하기·빼기·곱하기·괄호·공백
_ALLOWED = re.compile(r"^[0-9+\-*() ]+$")
# 부호만 붙인 수 — 맨 앞이나 여는 괄호·연산자 바로 뒤의 + 또는 -(공백을 걷은 글에서 본다)
_UNARY_SIGN = re.compile(r"(?:^|[(+\-*])[+\-]")
# 연산자가 없는 글 — 괄호를 걷으면 수 하나뿐
_BARE_NUMBER = re.compile(r"^\d+$")
# 계산 글 속 정수
_INT_TOKEN = re.compile(r"\d+")

# 세기 규칙 라벨(보고의 분포 · 스펙 `counting_rules` 대조) — 연산자로 가른다
OP_SUM = "합"
OP_PRODUCT = "곱"
OP_BOTH = "함께"
OP_LABELS: tuple[str, ...] = (OP_SUM, OP_PRODUCT, OP_BOTH)

# 유리수 답 계산 라벨(S76G · 보고의 분포) — 세기 규칙 낱말(합·곱)을 유리수 계산에 붙이지 않는다
OP_RAT_ADD = "덧셈·뺄셈"
OP_RAT_MUL = "곱셈·나눗셈"
OP_RAT_MIXED = "섞어서"
OP_RAT_FRACTION = "분수 하나"  # `3/9`처럼 분수 표기 하나뿐(약분 · 순환소수를 분수로)
RATIONAL_OP_LABELS: tuple[str, ...] = (OP_RAT_ADD, OP_RAT_MUL, OP_RAT_MIXED, OP_RAT_FRACTION)

# 유리수 답 크기 상한 — 답의 분자 절댓값·분모가 이보다 크면 중2 계산 문항이 아니다
RATIONAL_CAP = 10000
# 유리수 답 글 — 정수(0 포함 · 0으로 시작하는 여러 자리 금지) 또는 분자/분모(앞에 - 하나)
_RATIONAL_ANSWER = re.compile(r"^(-?)(0|[1-9]\d*)(?:/([1-9]\d*))?$")
# 유리수 계산 글에 올 수 있는 글자 — 수·네 연산·괄호·공백
_RATIONAL_ALLOWED = re.compile(r"^[0-9+\-*/() ]+$")
# 연산자 바로 뒤의 부호(`3*-2` · `1+-2` · `--3`) — 부호는 맨 앞이나 여는 괄호 바로 뒤에서만
_SIGN_AFTER_OP = re.compile(r"[+\-*/][+\-]")
# 맨 앞·여는 괄호 뒤의 + 부호(`+3` · `(+3)`) — 쓰지 않는다
_LEADING_PLUS = re.compile(r"(?:^|\()\+")
# 0으로 시작하는 여러 자리 정수(`07`)
_LEADING_ZERO = re.compile(r"(?<!\d)0\d")
# 두 항 사이의 연산자(앞이 수나 닫는 괄호) — 부호만 붙인 수와 가른다
_BINARY_OP = re.compile(r"(?<=[0-9)])[+\-*/]")
# 분수 표기 하나(`2/3` — 앞이 수·닫는 괄호가 아니고 뒤가 수·여는 괄호가 아님) — 라벨을 셀 때는
# 이것을 나눗셈이 아니라 수 하나로 본다(`2/3+1/6`은 덧셈 · `(12-1)/90`의 `/`는 나눗셈)
_FRACTION_LITERAL = re.compile(r"(?<![\d)])\d+/\d+(?![\d(])")


class CalculationParseError(ValueError):
    """계산 글을 읽지 못했다(사유는 메시지에 있다)."""


def _compact(text: str) -> str:
    """공백을 모두 걷는다(내용은 바꾸지 않는다)."""
    return re.sub(r"\s+", "", text)


def calculation_reasons(calculation: str) -> list[str]:
    """계산 글 모양의 탈락 사유(값은 보지 않는다 · 첫 사유에서 멈춘다)."""
    s = _compact(calculation)
    if not s:
        return ["calculation을 읽지 못함(빈 글)"]
    if len(s) > _MAX_LEN:
        return [f"calculation을 읽지 못함(길이 {len(s)} > {_MAX_LEN})"]
    if re.search(r"[A-Za-z]", s):
        return ["calculation에 문자가 있음(수와 +·-·*만 쓴다)"]
    if "/" in s or "÷" in s:
        return ["calculation에 나눗셈이 있음(+·-·*만 쓴다)"]
    if "^" in s or "**" in s:
        return ["calculation에 거듭제곱이 있음(+·-·*만 쓴다)"]
    if "." in s:
        return ["calculation에 소수가 있음(자연수만 쓴다)"]
    if not _ALLOWED.match(s):
        return ["calculation을 읽지 못함(허용되지 않는 글자)"]
    if _BARE_NUMBER.match(s.replace("(", "").replace(")", "")):
        return ["calculation에 연산이 없음(수 하나 — 세는 과정이 없다)"]
    if _UNARY_SIGN.search(s):
        return ["calculation에 부호만 붙인 수가 있음(자연수만 쓴다)"]
    if any(int(tok) == 0 for tok in _INT_TOKEN.findall(s)):
        return ["calculation에 0이 있음(자연수만 쓴다)"]
    return []


def evaluate(calculation: str) -> int:
    """계산 글 → 정수 값(옛 안전 파서 경유). 모양이 틀리거나 읽지 못하면 CalculationParseError."""
    reasons = calculation_reasons(calculation)
    if reasons:
        raise CalculationParseError(reasons[0])
    try:
        value = safe_parse_expr(
            _compact(calculation),
            local_dict={},
            transformations=standard_transformations,
            evaluate=True,
        )
    except (ValueError, SyntaxError, TypeError) as exc:
        reason = f"calculation을 읽지 못함(파싱 실패 {type(exc).__name__})"
        raise CalculationParseError(reason) from exc
    if not isinstance(value, sympy.Integer):
        raise CalculationParseError("calculation을 읽지 못함(정수가 아님)")
    return int(value)


def _check_domain(domain: str) -> None:
    """모르는 해 영역이면 ValueError — 조용히 자연수 규칙으로 읽지 않는다."""
    if domain not in NUMBER_DOMAINS:
        known = list(NUMBER_DOMAINS)
        raise ValueError(f"수 답이 모르는 solution_domain {domain!r} — 아는 값 {known}")


def number_reasons(
    calculation: str, answer: str, domain: str = DOMAIN_POSITIVE_INTEGER
) -> list[str]:
    """수 답 후보 하나의 V2 탈락 사유(없으면 빈 목록).

    첫 사유에서 멈춘다(다른 답 유형 V2와 같다). `domain`은 스펙 `solution_domain`
    (`positive_integer` 기본 — S72R 규칙 그대로 · `rational` — 유리수 규칙 · S76G).
    """
    _check_domain(domain)
    if domain == DOMAIN_RATIONAL:
        return rational_number_reasons(calculation, answer)
    a = answer.strip()
    if not _POSITIVE_INT.match(a):
        return [f"answer가 자연수가 아님({answer!r})"]
    if int(a) > ANSWER_CAP:
        return [f"answer가 상한 {ANSWER_CAP}보다 큼({a})"]
    try:
        value = evaluate(calculation)
    except CalculationParseError as exc:
        return [str(exc)]
    if value < 1:
        return [f"calculation 값이 자연수가 아님(값 {value})"]
    if value != int(a):
        return [f"answer가 calculation 값과 다름(계산 값 {value})"]
    return []


def op_labels(domain: str = DOMAIN_POSITIVE_INTEGER) -> tuple[str, ...]:
    """해 영역의 계산 라벨 목록(보고 분포의 칸) — 자연수는 세기 규칙, 유리수는 연산 종류."""
    _check_domain(domain)
    return RATIONAL_OP_LABELS if domain == DOMAIN_RATIONAL else OP_LABELS


def op_label(calculation: str, domain: str = DOMAIN_POSITIVE_INTEGER) -> str:
    """세기 규칙 라벨 — `*`만 있으면 곱, `+`·`-`만 있으면 합, 둘 다 있으면 함께.

    유리수(S76G)는 두 항 사이 연산자만 본다(부호만 붙인 `-`와 분수 표기 `a/b`의 `/`는 세지 않는다) —
    `+`·`-`만 덧셈·뺄셈, `*`·`/`만 곱셈·나눗셈, 둘 다면 섞어서, 분수 표기 하나뿐이면 분수 하나.
    """
    _check_domain(domain)
    if domain == DOMAIN_RATIONAL:
        ops = set(_BINARY_OP.findall(_FRACTION_LITERAL.sub("0", _compact(calculation))))
        has_add = bool(ops & {"+", "-"})
        has_mul = bool(ops & {"*", "/"})
        if has_add and has_mul:
            return OP_RAT_MIXED
        if not has_add and not has_mul:
            return OP_RAT_FRACTION
        return OP_RAT_MUL if has_mul else OP_RAT_ADD
    s = _compact(calculation)
    has_mul = "*" in s
    has_add = "+" in s or "-" in s
    if has_mul and has_add:
        return OP_BOTH
    return OP_PRODUCT if has_mul else OP_SUM


def coefficient_key(
    calculation: str, domain: str = DOMAIN_POSITIVE_INTEGER
) -> frozenset[tuple[int | str, ...]]:
    """(세기 규칙, 계산 값, 쓴 정수 여럿 — 정렬) 조합.

    같은 수들로 같은 규칙에 따라 같은 값을 세면 같은 문항으로 본다.

    V2를 통과한 후보(계산 글을 이미 읽었다)만 받는다. 못 읽으면 예외가 그대로 올라간다.
    pair·range·expression의 `coefficient_key`와 같은 뜻(두 모델 사이 조합 완전 일치 · V3)이다.
    유리수(S76G)는 (연산 라벨, 값 글 `-1/6`, 쓴 정수 절댓값들)이다.
    """
    _check_domain(domain)
    if domain == DOMAIN_RATIONAL:
        nums = sorted(int(tok) for tok in _INT_TOKEN.findall(_compact(calculation)))
        value = evaluate_rational(calculation)
        return frozenset({(op_label(calculation, domain), str(value), *nums)})
    ints = sorted(int(tok) for tok in _INT_TOKEN.findall(_compact(calculation)))
    return frozenset({(op_label(calculation), evaluate(calculation), *ints)})


# 힌트 속 홀로 선 정수(앞뒤에 숫자·소수점이 붙지 않은 것)
_HINT_INT = re.compile(r"(?<![\d.])\d+(?![\d.])")


def hint_mentions_answer(hint: str, answer: str) -> bool:
    """힌트에 답 수가 홀로 선 정수로 있는가(`12`는 걸리고 `120`·`1.2`의 일부는 걸리지 않는다).

    한글로 쓴 수(「열두」)는 보지 않는다 — V4 루브릭 `style_natural`이 사람 눈으로 본다.
    자연수 답은 S72R 규칙 그대로다. 유리수 답(음의 정수 · 분수 · S76G)은
    `_rational_hint_mentions`가 본다.
    """
    a = answer.strip()
    if not _POSITIVE_INT.match(a):
        return _rational_hint_mentions(hint, a)
    return any(int(tok) == int(a) for tok in _HINT_INT.findall(hint))


# ── 유리수 해 영역(S76G) ─────────────────────────────────────────────────────

# 힌트 속 분수 — `1/3`·`-1/3`·`1 / 3`(사이 공백) · LaTeX `\frac{1}{3}`·`\dfrac{1}{3}`·`\tfrac` ·
# 한글 「3분의 1」 — 앞뒤에 숫자가 붙은 것은 아니다(`11/3` 속 `1/3`은 아니다)
_HINT_SLASH = re.compile(r"(?<![\d.])(-?)\s*(\d+)\s*/\s*(\d+)(?![\d.])")
_HINT_FRAC = re.compile(r"(-?)\s*\\[dt]?frac\s*\{\s*(\d+)\s*\}\s*\{\s*(\d+)\s*\}")
_HINT_KO_FRAC = re.compile(r"(?<![\d.])(\d+)\s*분의\s*(\d+)(?![\d.])")
# 힌트 속 홀로 선 정수(부호 포함) — 분수의 분자·분모 자리는 아래에서 지운 뒤 센다
_HINT_SIGNED_INT = re.compile(r"(?<![\d./])(-?)(\d+)(?![\d./])")


def _rational_hint_mentions(hint: str, answer: str) -> bool:
    """유리수 답(자연수 밖)이 힌트에 값으로 있는가 — 기약분수 답 `a/b`는 같은 값의 분수 표기
    (`a/b`·LaTeX 분수 명령·「b분의 a」 · 약분 전 `2/6`도 값이 같으면 걸린다)를, 정수 답(0·음수)은
    부호까지 같은 홀로 선 정수를 찾는다. 분수 답은 분자를 `-`와 함께 본다(`-1/3` 답에 `1/3`은
    값이 달라 걸리지 않는다 — range의 `-5`는 5와 다르다와 같은 규칙).
    답 글이 유리수 꼴이 아니면 False(V2가 이미 걸렀다).
    """
    if not _RATIONAL_ANSWER.match(answer):
        return False
    target = Fraction(answer)  # 위 꼴(분모 0 없음)이면 Fraction이 실패하지 않는다
    found: list[Fraction] = []
    rest = hint
    for pattern in (_HINT_FRAC, _HINT_SLASH):
        for sign, num, den in pattern.findall(rest):
            if int(den) != 0:
                found.append(Fraction(int(num), int(den)) * (-1 if sign else 1))
        rest = pattern.sub(" ", rest)
    for den, num in _HINT_KO_FRAC.findall(rest):
        if int(den) != 0:
            found.append(Fraction(int(num), int(den)))
    rest = _HINT_KO_FRAC.sub(" ", rest)
    if target.denominator == 1:
        found += [Fraction(int(n) * (-1 if s else 1)) for s, n in _HINT_SIGNED_INT.findall(rest)]
    return any(value == target for value in found)


def rational_answer_reasons(answer: str) -> list[str]:
    """유리수 답 글의 탈락 사유 — 정수 또는 기약분수 `a/b`(b > 1 · 서로소) · 크기 상한.

    확정 단계(`review._number_row_reasons`)도 같은 함수로 답 꼴을 다시 본다.
    """
    a = answer.strip()
    found = _RATIONAL_ANSWER.match(a)
    if not found:
        return [f"answer가 정수나 분수(a/b)가 아님({answer!r})"]
    sign, num_text, den_text = found.groups()
    num = int(num_text)
    if sign and num == 0:
        return [f"answer가 -0임({answer!r})"]
    if den_text is not None:
        den = int(den_text)
        if den == 1:
            return [f"answer의 분모가 1임(정수로 쓴다 · {answer!r})"]
        if num == 0:
            return [f"answer의 분자가 0임(0으로 쓴다 · {answer!r})"]
        if gcd(num, den) != 1:
            return [f"answer가 기약분수가 아님({answer!r})"]
        if den > RATIONAL_CAP:
            return [f"answer의 분모가 상한 {RATIONAL_CAP}보다 큼({a})"]
    if num > RATIONAL_CAP:
        return [f"answer의 크기가 상한 {RATIONAL_CAP}보다 큼({a})"]
    return []


def rational_calculation_reasons(calculation: str) -> list[str]:
    """유리수 계산 글 모양의 탈락 사유(값은 보지 않는다 · 첫 사유에서 멈춘다)."""
    s = _compact(calculation)
    if not s:
        return ["calculation을 읽지 못함(빈 글)"]
    if len(s) > _MAX_LEN:
        return [f"calculation을 읽지 못함(길이 {len(s)} > {_MAX_LEN})"]
    if re.search(r"[A-Za-z]", s):
        return ["calculation에 문자가 있음(정수와 +·-·*·/만 쓴다)"]
    if "÷" in s or "×" in s:
        return ["calculation에 ÷·× 기호가 있음(/·*로 쓴다)"]
    if "^" in s or "**" in s:
        return ["calculation에 거듭제곱이 있음(+·-·*·/만 쓴다)"]
    if "." in s:
        return ["calculation에 소수가 있음(순환소수·소수는 분수로 고쳐 쓴다)"]
    if not _RATIONAL_ALLOWED.match(s):
        return ["calculation을 읽지 못함(허용되지 않는 글자)"]
    if _LEADING_ZERO.search(s):
        return ["calculation에 0으로 시작하는 수가 있음"]
    if not _BINARY_OP.search(s):
        return ["calculation에 연산이 없음(수 하나 — 계산하는 과정이 없다)"]
    if _SIGN_AFTER_OP.search(s) or _LEADING_PLUS.search(s):
        return ["calculation에 연산자 바로 뒤 부호가 있음(음수는 괄호로 묶는다)"]
    if any(int(tok) > RATIONAL_CAP for tok in _INT_TOKEN.findall(s)):
        return [f"calculation에 상한 {RATIONAL_CAP}보다 큰 수가 있음"]
    return []


def evaluate_rational(calculation: str) -> Fraction:
    """유리수 계산 글 → 정확한 분수 값(옛 안전 파서 경유).

    모양이 틀리거나 읽지 못하거나 0으로 나누면 CalculationParseError.
    """
    reasons = rational_calculation_reasons(calculation)
    if reasons:
        raise CalculationParseError(reasons[0])
    try:
        value = safe_parse_expr(
            _compact(calculation),
            local_dict={},
            transformations=standard_transformations,
            evaluate=True,
        )
    except ZeroDivisionError as exc:
        raise CalculationParseError("calculation에 0으로 나누기가 있음") from exc
    except (ValueError, SyntaxError, TypeError) as exc:
        reason = f"calculation을 읽지 못함(파싱 실패 {type(exc).__name__})"
        raise CalculationParseError(reason) from exc
    # 0으로 나누면 SymPy가 zoo(복소 무한)·nan을 낸다 — 값이 유리수가 아니면 그것뿐이다
    if value.has(sympy.zoo, sympy.nan):
        raise CalculationParseError("calculation에 0으로 나누기가 있음")
    if not isinstance(value, sympy.Rational):
        raise CalculationParseError("calculation을 읽지 못함(유리수가 아님)")
    return Fraction(int(value.p), int(value.q))


def rational_number_reasons(calculation: str, answer: str) -> list[str]:
    """유리수 해 영역 후보 하나의 V2 탈락 사유 — 답 꼴 → 계산 글 → 값 같음 순(첫 사유에서 멈춤)."""
    reasons = rational_answer_reasons(answer)
    if reasons:
        return reasons
    try:
        value = evaluate_rational(calculation)
    except CalculationParseError as exc:
        return [str(exc)]
    if value != Fraction(answer.strip()):
        return [f"answer가 calculation 값과 다름(계산 값 {value})"]
    return []
