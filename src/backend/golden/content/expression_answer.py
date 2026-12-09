"""식 답(`answer_type: expression`) 수학 검사 — 문자를 포함한 식의 계산 V2(S72 · 인용 F-Q3).

[무엇을 보나 · 지시문 S72 할 일 「V2가 expression을 모르면 v2_expression 추가」]
- 후보의 `expression`(문항이 계산하라고 하는 원래 식 · 문자열 1개)과 `answer`(계산해 정리한 식 ·
  문자열 1개)를 SymPy로 읽는다. 문자는 영어 소문자 한 글자씩이고 곱셈은 `*`로 쓴다.
- **정답 동치:** `expand(식 - 답) == 0`
  (공유 계약 비교기 표 `expression` · 지시문 S72 「`expand` 후 차 0」).
- **해 영역:** 계산 결과가 계수가 모두 정수인 다항식인가
  (스펙 `solution_domain` — 나눗셈은 나누어떨어진다).
- **정리된 형태:** 스펙 `answer_form: expanded_simplified`이면
  답 글이 전개를 마치고(괄호·나눗셈 없음)
  동류항을 모두 모았으며(항 수 = 전개한 다항식의 항 수)
  단항식마다 계수 하나·문자 한 번씩·지수 2 이상인가.
  SymPy로 읽으면 `x+x`가 `2*x`로 저절로 합쳐지므로,
  이 검사는 **읽기 전의 글**을 항·인수로 나눠 센다.
- 계산할 것이 없는 식(이미 정리된 식)은 문항이 아니다.

[core 비교기를 왜 import하지 않나]
`golden.core.grade.judge_expression`은 학생 답 판정용이다. 그 파서는 문자 `x` 하나만 받고
(`_ALLOWED`·`local_dict={"x": …}`), 동치를 `simplify`로 보며, SymPy가 읽으면서 저절로 정리하는 꼴
(`2(x+1)`·`x+x`)은 정리된 것으로 본다. 이 검사는 생성된 정답 글 자체가 정리됐는지를 봐야 하고
문자가 여럿인 식(조사표 `core/ANSWER_TYPES.md`의 예 `6x^2y - 3xy`)도 읽어야 해서 그대로 쓸 수 없다.
core는 고치지 않는다(지시문 S72 완료 기준 ③).

이 모듈은 content/의 검사 도구다. 골든 패스 채점의 단원 분기가 아니다(분기 장부 대상 아님 ·
`range_answer`와 같은 자리).
"""

from __future__ import annotations

import re
import string

import sympy
from sympy.parsing.sympy_parser import standard_transformations

from golden.content.spec import ANSWER_FORMS
from whymath_backend.l3.safe_parse import safe_parse_expr

# 문자 — 영어 소문자 한 글자씩(전부 기호로 미리 정해 두어 함수·상수 이름으로 읽히지 않게)
_LOCAL: dict[str, sympy.Symbol] = {c: sympy.Symbol(c) for c in string.ascii_lowercase}
# 식에 올 수 있는 글자 — 수·소문자·사칙·거듭제곱·괄호·소수점·공백
_ALLOWED = re.compile(r"^[0-9a-z+\-*/^(). ]+$")
_MAX_LEN = 200

# 정리된 형태 판정용 — 항 하나의 인수: 정수 · 문자 · 문자^지수
_NUMBER_FACTOR = re.compile(r"^\d+$")
_LETTER_FACTOR = re.compile(r"^([a-z])(?:\^(\d+))?$")

# 답 형태 값(스펙 `answer_form`)의 정본은 스펙 로더(`spec.ANSWER_FORMS`) — 여기서는 다시 쓰지 않는다

# 주 연산 라벨(보고의 분포 · 스펙 `operations` 대조) — 나눗셈 기호가 있으면 나눗셈 문항
OP_MULTIPLY = "×"
OP_DIVIDE = "÷"


class ExpressionParseError(ValueError):
    """식 문자열을 읽지 못했다(사유는 메시지에 있다)."""


def _compact(text: str) -> str:
    """`**`를 `^`로 바꾸고 앞뒤 공백을 걷는다(내용은 바꾸지 않는다)."""
    return text.strip().replace("**", "^")


def parse_expression(text: str) -> sympy.Expr:
    """식 문자열 → SymPy 식(옛 안전 파서 경유). 읽지 못하면 ExpressionParseError.

    문자 이름은 한 글자여야 한다 — `xy`처럼 `*` 없이 붙여 쓰면 기호 하나로 읽히므로 거부한다.
    """
    s = _compact(text)
    if not s or len(s) > _MAX_LEN or not _ALLOWED.match(s):
        raise ExpressionParseError("허용되지 않는 문자")
    try:
        expr = safe_parse_expr(
            s.replace("^", "**"),
            local_dict=dict(_LOCAL),
            transformations=standard_transformations,
            evaluate=True,
        )
    except (ValueError, SyntaxError, TypeError) as exc:
        raise ExpressionParseError(f"파싱 실패 {type(exc).__name__}") from exc
    if not isinstance(expr, sympy.Expr):
        raise ExpressionParseError("수식이 아님")
    long_names = sorted(str(sym) for sym in expr.free_symbols if len(str(sym)) != 1)
    if long_names:
        raise ExpressionParseError(f"문자를 * 없이 붙여 썼다 {long_names}")
    return expr


def _symbols(*exprs: sympy.Expr) -> list[sympy.Symbol]:
    """식들에 나온 문자(이름순)."""
    found: set[sympy.Symbol] = set()
    for expr in exprs:
        found |= {s for s in expr.free_symbols if isinstance(s, sympy.Symbol)}
    return sorted(found, key=str)


def integer_polynomial(expr: sympy.Expr, symbols: list[sympy.Symbol]) -> sympy.Poly | None:
    """`expr`를 전개한 것이 계수가 모두 정수인 다항식이면 그 `Poly`, 아니면 None."""
    expanded = sympy.expand(expr)
    # 예외를 삼키지 않으려고 Poly를 만들기 전에 다항식인지 먼저 묻는다(분모에 문자가 남으면 False)
    if not symbols or not expanded.is_polynomial(*symbols):
        return None
    poly = sympy.Poly(expanded, *symbols)
    if not all(c.is_Integer for c in poly.coeffs()):
        return None
    return poly


def split_terms(text: str) -> list[str]:
    """괄호 없는 식 글 → 항 글 목록(부호는 뗀다).

    맨 앞 부호와 `^`·`*` 바로 뒤 부호는 가르지 않는다.
    """
    s = re.sub(r"\s+", "", _compact(text))
    terms: list[str] = []
    current = ""
    for i, ch in enumerate(s):
        if ch in "+-" and i > 0 and s[i - 1] not in "^*":
            terms.append(current)
            current = ""
            continue
        current += ch
    terms.append(current)
    return [t.lstrip("+-") for t in terms]


def tidy_reasons(answer: str) -> list[str]:
    """답 글이 「전개하고 동류항을 모은 꼴」인지 — 아니면 사유(첫 사유에서 멈춘다).

    1. 괄호·나눗셈이 없다(전개를 마쳤다).
    2. 항마다 인수가 정수 하나 이하 · 같은 문자는 한 번 · 지수는 2 이상 정수 · 계수 1은 쓰지 않는다.
    3. 항 수가 전개한 다항식의 항 수와 같다(동류항이 남지 않았다).
    """
    s = _compact(answer)
    if any(ch in s for ch in "()/"):
        return ["answer가 전개되지 않음(괄호·나눗셈이 남음)"]
    terms = split_terms(s)
    for term in terms:
        if not term:
            return ["answer의 항이 비었다(부호가 겹침)"]
        factors = term.split("*")
        numbers = [f for f in factors if _NUMBER_FACTOR.match(f)]
        letters: list[str] = []
        for factor in factors:
            if _NUMBER_FACTOR.match(factor):
                continue
            found = _LETTER_FACTOR.match(factor)
            if found is None:
                return [f"answer의 단항식이 정리되지 않음({term})"]
            exponent = found.group(2)
            if exponent is not None and int(exponent) < 2:
                return [f"answer의 단항식이 정리되지 않음({term} · 지수 {exponent})"]
            letters.append(found.group(1))
        if len(numbers) > 1 or (numbers and letters and numbers[0] == "1"):
            return [f"answer의 단항식이 정리되지 않음({term} · 계수)"]
        if len(set(letters)) != len(letters):
            return [f"answer의 단항식이 정리되지 않음({term} · 같은 문자가 둘)"]
    try:
        expanded = sympy.expand(parse_expression(s))
    except ExpressionParseError as exc:
        return [f"answer 형식({exc})"]
    if len(sympy.Add.make_args(expanded)) != len(terms):
        return ["answer에 동류항이 남음"]
    return []


def expression_reasons(expression: str, answer: str, answer_form: str | None) -> list[str]:
    """식 답 후보 하나의 V2 탈락 사유(없으면 빈 목록). 첫 사유에서 멈춘다(pair·range V2와 같다)."""
    try:
        expr = parse_expression(expression)
    except ExpressionParseError as exc:
        return [f"식을 읽지 못함({exc})"]
    if not expr.free_symbols:
        return ["식에 문자가 없음"]
    if not tidy_reasons(expression):
        # 식 글 자체가 이미 정리된 꼴이면 계산할 것이 없다(SymPy가 읽으며 저절로 푸는 `2*(x+1)`은
        # 글에 괄호가 있어 정리된 꼴이 아니다 — 읽은 값이 아니라 글로 판정한다)
        return ["계산할 것이 없음(이미 정리된 식)"]
    try:
        given = parse_expression(answer)
    except ExpressionParseError as exc:
        return [f"answer 형식({exc})"]
    symbols = _symbols(expr, given)
    result = integer_polynomial(expr, symbols)
    if result is None:
        return ["계산 결과가 정수 계수 다항식이 아님(나누어떨어지지 않음 등)"]
    if sympy.expand(expr - given) != 0:
        shown = _compact(str(result.as_expr()))
        return [f"answer가 계산 결과와 다름(계산 결과 {shown})"]
    if answer_form is not None and answer_form not in ANSWER_FORMS:
        return [f"모르는 answer_form {answer_form!r}"]
    if answer_form == "expanded_simplified":
        return tidy_reasons(answer)
    return []


def op_label(expression: str) -> str:
    """주 연산 라벨 — 식 글에 나눗셈 기호가 있으면 `÷`, 없으면 `×`."""
    return OP_DIVIDE if "/" in expression else OP_MULTIPLY


def letters_label(expression: str) -> str:
    """식에 나온 문자(쉼표로 이음 · 예 `x,y`) — V2를 통과한 후보만 받는다."""
    return ",".join(str(s) for s in _symbols(parse_expression(expression)))


def coefficient_key(expression: str) -> frozenset[tuple[int | str, ...]]:
    """식의 (주 연산, 계산 결과) 조합 — 같은 연산으로 같은 결과를 내는 문항은 같은 문항으로 본다.

    V2를 통과한 후보(식을 이미 읽었다)만 받는다. 못 읽으면 예외가 그대로 올라간다.
    pair·range의 `coefficient_key`와 같은 뜻(두 모델 사이 계수·상수 조합 완전 일치 · V3)이다.
    """
    expanded = sympy.expand(parse_expression(expression))
    return frozenset({(op_label(expression), str(expanded))})


def answer_terms(answer: str) -> list[str]:
    """힌트 검사용 답 성분 — 답의 항 가운데 계수(절댓값 2 이상)와 문자가 함께 있는 것을 `6x^2` 꼴로.

    계수 없는 항(`x`)이나 상수항만 있는 항은 힌트에 흔히 나오는 글이라 성분으로 세지 않는다
    (세면 모든 힌트가 걸린다). 답 전체 글은 따로 본다(`hint_mentions_answer`).
    """
    out: list[str] = []
    for term in split_terms(answer):
        compact = term.replace("*", "")
        found = re.match(r"^(\d+)([a-z].*)$", compact)
        if found and int(found.group(1)) >= 2:
            out.append(compact)
    return out


def _compact_hint(text: str) -> str:
    """힌트 글에서 공백·`$`·`*`·중괄호를 걷고 `**`를 `^`로(LaTeX `x^{2}`도 `x^2`로)."""
    s = text.replace("**", "^")
    return re.sub(r"[\s$*{}]", "", s)


def hint_mentions_answer(hint: str, answer: str) -> bool:
    """힌트에 답 전체 글이나 답의 성분(`answer_terms`)이 그대로 있는가."""
    compact_hint = _compact_hint(hint)
    whole = _compact_hint(answer)
    if whole and whole in compact_hint:
        return True
    return any(term in compact_hint for term in answer_terms(answer))
