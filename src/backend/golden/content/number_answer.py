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

이 모듈은 content/의 검사 도구다. 골든 패스 채점의 단원 분기가 아니다(분기 장부 대상 아님 ·
`range_answer`·`expression_answer`와 같은 자리).
"""

from __future__ import annotations

import re

import sympy
from sympy.parsing.sympy_parser import standard_transformations

from whymath_backend.l3.safe_parse import safe_parse_expr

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


def number_reasons(calculation: str, answer: str) -> list[str]:
    """수 답 후보 하나의 V2 탈락 사유(없으면 빈 목록).

    첫 사유에서 멈춘다(다른 답 유형 V2와 같다).
    """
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


def op_label(calculation: str) -> str:
    """세기 규칙 라벨 — `*`만 있으면 곱, `+`·`-`만 있으면 합, 둘 다 있으면 함께."""
    s = _compact(calculation)
    has_mul = "*" in s
    has_add = "+" in s or "-" in s
    if has_mul and has_add:
        return OP_BOTH
    return OP_PRODUCT if has_mul else OP_SUM


def coefficient_key(calculation: str) -> frozenset[tuple[int | str, ...]]:
    """(세기 규칙, 계산 값, 쓴 정수 여럿 — 정렬) 조합.

    같은 수들로 같은 규칙에 따라 같은 값을 세면 같은 문항으로 본다.

    V2를 통과한 후보(계산 글을 이미 읽었다)만 받는다. 못 읽으면 예외가 그대로 올라간다.
    pair·range·expression의 `coefficient_key`와 같은 뜻(두 모델 사이 조합 완전 일치 · V3)이다.
    """
    ints = sorted(int(tok) for tok in _INT_TOKEN.findall(_compact(calculation)))
    return frozenset({(op_label(calculation), evaluate(calculation), *ints)})


# 힌트 속 홀로 선 정수(앞뒤에 숫자·소수점이 붙지 않은 것)
_HINT_INT = re.compile(r"(?<![\d.])\d+(?![\d.])")


def hint_mentions_answer(hint: str, answer: str) -> bool:
    """힌트에 답 수가 홀로 선 정수로 있는가(`12`는 걸리고 `120`·`1.2`의 일부는 걸리지 않는다).

    한글로 쓴 수(「열두」)는 보지 않는다 — V4 루브릭 `style_natural`이 사람 눈으로 본다.
    """
    a = answer.strip()
    if not _POSITIVE_INT.match(a):
        return False
    return any(int(tok) == int(a) for tok in _HINT_INT.findall(hint))
