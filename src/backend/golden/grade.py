"""골든 패스 정답 판정(GP-5) — SymPy로 학생 답과 정답을 비교한다.

규칙(공유 계약):
- 정규화: 공백 제거, `답:`·`y=`·`f(x)=` 접두와 `입니다`·`이에요`·`요`·`?` 같은 꼬리 제거
  (중2 말투 꼬리 `같아요·인가요·맞나요·이요·요·?`는 S10 · Kiki 결정 2026-11-11),
  전각 숫자·기호와 `−`(U+2212)를 반각으로.
- 그 뒤에도 `=`가 남아 있으면 **마지막 `=` 뒤만** 채점한다(`-3+4=1` → `1`, `x=3` → `3`).
  학생이 풀이식과 답을 함께 쓰는 것은 자연스러운 쓰기 방식이라 정답으로 본다
  (S6·S8 실측 — Kiki 결정 2026-11-10 · CHECKLIST ⑬ 계약 변경).
- `answer_kind == "number"`: SymPy `nsimplify`로 바꾼 두 수의 차이가 1e-9 이하면 정답(1.5 = 3/2).
- `answer_kind == "expression"`: `simplify(student - answer) == 0`이면 정답. `2x+1`처럼 곱셈 기호를
  생략해도 읽는다(implicit multiplication).
- `answer_kind == "pair"`(S42): 순서쌍 성분마다 수 비교 · 순서 고정.
- `answer_kind == "range"`(S59): `x > 3`·`3 < x`·`x ≥ -1`·`x<=2` 꼴을 SymPy `solveset`으로 구간으로
  바꿔 같은 구간인지 본다(부등호 방향·경계 포함 여부까지). `≥`·`⩾`·`≧`·`=>`는 `>=`로 통일한다.
  한쪽은 `x` 하나, 다른 쪽은 수여야 한다 — `2x > 6`은 해가 아니라 풀기 전 부등식이라 오답이다.
- 파싱 실패는 오답이다. 예외를 삼키지 않고 예외 타입명을 로그에 남긴다.

부분 점수·풀이 과정 채점·오류 유형 분류는 하지 않는다(지시서 '하지 말 것').
"""

from __future__ import annotations

import logging
import re
import unicodedata

import sympy
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    standard_transformations,
)

from golden.problems import Problem

# 학생 입력 파싱은 옛 코드의 단일 안전 진입점으로만 한다(코딩 헌법 R22-03 · HARVEST.md).
# `9^9^9` 같은 거대 계산·파서 내부 eval을 통한 코드 실행을 파싱 전에 막는다.
from whymath_backend.l3.safe_parse import safe_parse_expr

logger = logging.getLogger(__name__)

# 수치 비교 허용 오차(공유 계약)
TOLERANCE = 1e-9

# 학생 입력이 이보다 길면 파싱하지 않고 오답으로 본다(SymPy가 긴 입력에서 오래 걸리는 것을 막는다)
MAX_INPUT_LEN = 100

# 식에서 쓸 수 있는 변수는 x 하나뿐이다(공유 계약: expression 정답은 변수 x만 쓴다)
_X = sympy.Symbol("x")

# `2x+1`도 읽도록 곱셈 생략 변환을 더한다
_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)

# 앞에서 떼어 낼 접두(정규화 뒤 — 공백이 이미 사라진 상태에서 비교)
_PREFIXES = ("정답:", "정답은", "답:", "답은", "답", "f(x)=", "y=")

# 뒤에서 떼어 낼 꼬리. 긴 것을 먼저 본다(`8이요`에서 `요`만 떼면 `8이`가 남는다).
# S10(Kiki 결정 2026-11-11 · 공유 계약 변경): 중2 말투 꼬리
# `같은데요·같아요·인가요·맞나요·이요·요·?` 추가.
# 근거: S11 발견 ①(정답 값을 말했는데 거부 1차 13/30) · S9 8·9·15·16행(본인도 `4요?`처럼 침).
# 앞에 말이 붙은 문장(`음... -3+4요`)은 그대로 파싱 실패 → 오답이다.
_SUFFIXES = (
    "입니다",
    "이에요",
    "같은데요",
    "같아요",
    "인가요",
    "맞나요",
    "예요",
    "이요",
    "이다",
    "요",
    "?",
    ".",
)

# 학생이 쓰는 빼기(U+2212)·곱셈(×·가운뎃점)·나눗셈(÷) 기호를 SymPy 문법으로 바꾼다
_SYMBOL_MAP = str.maketrans({"\u2212": "-", "\u00d7": "*", "\u00f7": "/", "\u00b7": "*"})

# 파싱 대상에 허용하는 문자(숫자·x·연산자·괄호·소수점). 그 밖의 글자가 있으면 파싱하지 않는다
# (1차 거름망 — 크기·구조 상한은 safe_parse_expr가 본다)
_ALLOWED = re.compile(r"^[0-9x+\-*/^().]+$")


def normalize(text: str) -> str:
    """학생 입력을 SymPy가 읽을 수 있는 모양으로 다듬는다.

    전각 문자는 NFKC로 반각이 된다(`－１２` → `-12`). U+2212 같은 수학 기호는 표로 바꾼다.
    """
    s = unicodedata.normalize("NFKC", text).translate(_SYMBOL_MAP)
    s = re.sub(r"\s+", "", s)
    s = _strip_affixes(s)
    # 풀이식=답 꼴(`-3+4=1`)·`x=3`은 마지막 `=` 뒤만 답으로 본다(CHECKLIST ⑬ · Kiki 결정 11-10).
    # `y=`·`f(x)=` 접두는 위에서 이미 떼었으므로 식 정답(`2x+1`)은 영향이 없다.
    if "=" in s:
        s = _strip_affixes(s.rsplit("=", 1)[-1])
    return s


def _strip_affixes(s: str) -> str:
    """접두·꼬리를 뗀다. 여러 겹일 수 있어(`답: y = 2x+1 입니다`) 더 뗄 것이 없을 때까지 반복."""
    changed = True
    while changed:
        changed = False
        for prefix in _PREFIXES:
            if s.startswith(prefix):
                s = s[len(prefix) :]
                changed = True
        for suffix in _SUFFIXES:
            if s.endswith(suffix):
                s = s[: -len(suffix)]
                changed = True
    return s


def _parse(text: str) -> sympy.Expr:
    """정규화된 문자열을 SymPy 식으로 바꾼다. 읽을 수 없으면 ValueError."""
    if not text or len(text) > MAX_INPUT_LEN or not _ALLOWED.match(text):
        raise ValueError("허용되지 않는 입력")
    expr = safe_parse_expr(
        text.replace("^", "**"),
        local_dict={"x": _X},
        transformations=_TRANSFORMS,
        evaluate=True,
    )
    if not isinstance(expr, sympy.Expr):
        raise ValueError("수식이 아님")
    return expr


# 순서쌍(S42 · B2) — `x=3, y=1`·`x=3 y=1`(공백은 정규화에서 사라진다) 꼴. 괄호 꼴은 아래 함수가 본다
_PAIR_XY = re.compile(r"^x=(?P<x>[^,=]+?),?y=(?P<y>[^,=]+)$")


def _parse_pair(text: str) -> tuple[sympy.Expr, sympy.Expr] | None:
    """순서쌍 입력 → (x 성분, y 성분). 순서쌍 꼴이 아니면 None(성분을 읽지 못하면 ValueError).

    받는 꼴: `(3, 1)` · `3, 1` · `x=3, y=1` · `x=3 y=1` · 전각 쉼표(NFKC로 반각) · `−`(U+2212).
    접두·꼬리(`답:`·`요`·`?` 등)는 일차함수와 같은 규칙으로 뗀다. 마지막 `=` 뒤만 보는 일차함수
    규칙은 쓰지 않는다(`x=3, y=1`을 `1`로 읽게 되므로 — 순서쌍 파싱이 그 규칙보다 먼저다).
    성분이 둘이 아니면(`3` · `(3, 1, 2)`) None이다.
    """
    s = unicodedata.normalize("NFKC", text).translate(_SYMBOL_MAP)
    s = re.sub(r"\s+", "", s)
    s = _strip_affixes(s)
    match = _PAIR_XY.match(s)
    if match:
        parts = [match.group("x"), match.group("y")]
    else:
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1]
        parts = s.split(",")
    if len(parts) != 2 or not all(parts):
        return None
    return _parse(_strip_affixes(parts[0])), _parse(_strip_affixes(parts[1]))


def _same_pair(
    student: tuple[sympy.Expr, sympy.Expr], answer: tuple[sympy.Expr, sympy.Expr]
) -> bool:
    """두 순서쌍이 같은지 — 성분마다 `_same_number` · 순서 고정(`(1, 3)`은 `(3, 1)`이 아니다)."""
    return _same_number(student[0], answer[0]) and _same_number(student[1], answer[1])


# 범위(S59 · B2 3단원째) — 부등호 표기 통일(유니코드 ≤·≥ 계열 → `<=`·`>=`)
_RANGE_MAP = str.maketrans(
    {
        "\u2264": "<=",  # ≤
        "\u2265": ">=",  # ≥
        "\u2266": "<=",  # ≦
        "\u2267": ">=",  # ≧
        "\u2a7d": "<=",  # ⩽
        "\u2a7e": ">=",  # ⩾
    }
)

# 왼쪽 · 부등호 · 오른쪽. `=<`·`=>`(순서를 바꿔 친 표기)도 받는다
_RANGE_RE = re.compile(r"^(?P<l>[^<>=]+)(?P<op><=|>=|=<|=>|<|>)(?P<r>[^<>=]+)$")

# 표기 → SymPy 관계 연산자
_RANGE_OPS = {"<=": "<=", ">=": ">=", "=<": "<=", "=>": ">=", "<": "<", ">": ">"}


def _parse_range(text: str) -> sympy.Set | None:
    """부등식 입력 → 해 구간(SymPy 집합). 부등식 꼴이 아니면 None(양변을 읽지 못하면 ValueError).

    받는 꼴: `x > 3` · `3 < x`(방향을 뒤집어 읽음) · `x ≥ -1` · `x<=2` · `x => 4` · 접두·꼬리
    (`답:`·`요`·`?` 등 일차함수와 같은 규칙). 마지막 `=` 뒤만 보는 규칙은 쓰지 않는다(`x<=2`의
    `=`를 자르게 되므로 — 범위 파싱이 그 규칙보다 먼저다).
    한쪽이 `x` 하나이고 다른 쪽이 수가 아니면(`2x>6` · `x>x` · `x<3<5`) None이다.
    """
    s = unicodedata.normalize("NFKC", text).translate(_SYMBOL_MAP).translate(_RANGE_MAP)
    s = re.sub(r"\s+", "", s)
    s = _strip_affixes(s)
    match = _RANGE_RE.match(s)
    if match is None:
        return None
    left = _parse(_strip_affixes(match.group("l")))
    right = _parse(_strip_affixes(match.group("r")))
    op = _RANGE_OPS[match.group("op")]
    # 경계 수는 nsimplify로 유리수로 — `x > 3.0`과 `x > 3`이 같은 구간이 되게
    if left == _X and not right.free_symbols:
        relation = sympy.Rel(_X, sympy.nsimplify(right), op)
    elif right == _X and not left.free_symbols:
        relation = sympy.Rel(sympy.nsimplify(left), _X, op)
    else:
        return None
    return sympy.solveset(relation, _X, sympy.S.Reals)


def _same_number(student: sympy.Expr, answer: sympy.Expr) -> bool:
    """두 수가 같은지(nsimplify 후 차이 ≤ 1e-9). 변수가 남아 있으면 수가 아니므로 False."""
    if student.free_symbols or answer.free_symbols:
        return False
    diff = sympy.nsimplify(student) - sympy.nsimplify(answer)
    return bool(abs(float(diff)) <= TOLERANCE)


def _same_expression(student: sympy.Expr, answer: sympy.Expr) -> bool:
    """두 식이 같은지(simplify(student - answer) == 0)."""
    return bool(sympy.simplify(student - answer) == 0)


def is_correct(problem: Problem, student_text: str) -> bool:
    """학생 답이 정답인지 판정한다. 파싱 실패는 오답(False)이며 예외 타입명을 로그에 남긴다."""
    try:
        # B2(S42) — 답 유형 순서쌍은 따로 읽고 비교한다(일차함수 경로는 아래 그대로)
        if problem["answer_kind"] == "pair":
            student_pair = _parse_pair(student_text)
            answer_pair = _parse_pair(problem["answer"])
            if student_pair is None or answer_pair is None:
                raise ValueError("순서쌍 꼴이 아니다")
            return _same_pair(student_pair, answer_pair)
        # B2 3단원째(S59) — 답 유형 범위는 두 부등식의 해 구간이 같은지 본다
        if problem["answer_kind"] == "range":
            student_set = _parse_range(student_text)
            answer_set = _parse_range(problem["answer"])
            if student_set is None or answer_set is None:
                raise ValueError("부등식 꼴이 아니다")
            return bool(student_set == answer_set)
        student = _parse(normalize(student_text))
        answer = _parse(normalize(problem["answer"]))
        if problem["answer_kind"] == "expression":
            return _same_expression(student, answer)
        return _same_number(student, answer)
    except Exception as exc:  # noqa: BLE001 — 파싱 실패는 오답. 침묵 실패 금지라 타입명을 남긴다
        logger.info(
            "golden.grade 파싱 실패 → 오답 처리 problem_id=%s 예외=%s",
            problem.get("id", "?"),
            type(exc).__name__,
        )
        return False
