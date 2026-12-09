"""비교기 4종 — 단원을 모르는 정답 판정(S63 · 설계 `core/DESIGN.md` 4절).

`is_correct(spec, problem, text)`는 문항의 답 유형(`problem["answer_kind"]`) 하나만 보고
비교기를 고른다. 단원 ID는 보지 않는다. 답 유형이 그 단원 `UnitSpec.answer_types`에 없으면
계약 위반이라 ValueError를 낸다.
학생 입력 오류가 아니라 부르는 쪽의 오류이기 때문이다.

옛 `golden/grade.py`와 같은 출력을 내는 것이 목표다. 세 단원 × 30문항 ×
(정답 표기 변형 1 + 대표 오답 1)을 `tests/golden/characterization/grade_90.json`에 고정했고,
여기 출력은 그 파일과 같아야 한다. 옛 코드와 다른 동작은 더하지 않는다.
예: 한글 「엑스」 처리는 옛 코드에 없어 넣지 않았다 — DESIGN 4절.

전처리(공유 계약 §3-4의 「넷이 공유하는 함수 하나」 — DESIGN 4절 재해석):
- 넷이 같이 쓰는 것은 `clean()` 하나다. NFKC · 수학 기호 표(`−`·`×`·`÷`·`·`) · 공백 제거 ·
  접두·꼬리 떼기.
- `number`·`expression`은 그 뒤에 「마지막 `=` 뒤만 답」 규칙을 더한다(`-3+4=1` → `1`).
- `pair`·`range`는 이 규칙을 **일부러 쓰지 않는다**. `x=3, y=1`이 `1`로 읽히고
  `x<=2`의 `=`가 잘리기 때문이다.

비교 방법:
- `number`: `nsimplify` 후 차이 ≤ 1e-9.
- `pair`: 성분마다 `number` 비교 · 순서 x, y 고정.
- `range`: `solveset`으로 구간을 만들어 같은 집합인지 비교한다(부등호 방향·경계 포함 여부까지).
  `2x > 6`처럼 한쪽이 `x` 하나가 아니면 풀기 전 부등식이라 오답이다.
- `expression`: 동치는 옛 코드와 같게 `simplify(학생 - 정답) == 0`으로 본다. 공유 계약 §3-4는
  `expand`라 적었지만, `expand`는 약분하지 않아 `(x^2-1)/(x-1)`(정답 `x+1`)을 오답으로 만든다 —
  옛 코드와 다른 판정이라 쓰지 않았다(DECISIONS S63). `expand`는 「정리 필요」를 가르는 데만 쓴다:
  동치인데 전개하면 모양이 바뀌는 답(`(x+1)(x-1)`)은 `judge_expression`이 「맞지만 정리 필요」로
  가르고, `is_correct`에서는 옛 코드와 같게 정답이다.

파싱 실패는 오답이다. 예외를 삼키지 않고 예외 타입명을 로그에 남긴다(침묵 실패 금지).
"""

from __future__ import annotations

import logging
import re
import sys
import unicodedata
from collections.abc import Callable, Mapping
from tokenize import TokenError
from typing import Any, Literal

import sympy
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    standard_transformations,
)

from golden.core.contract import UnitSpec, read_problems
from golden.core.loader import load_all

# 학생 입력 파싱은 옛 코드의 단일 안전 진입점으로만 한다(코딩 헌법 R22-03 · 옛 grade.py와 같음).
from whymath_backend.l3.safe_parse import safe_parse_expr

logger = logging.getLogger(__name__)

# 수치 비교 허용 오차(공유 계약 §3-4)
TOLERANCE = 1e-9

# 학생 입력이 이보다 길면 파싱하지 않고 오답으로 본다(SymPy가 긴 입력에서 오래 걸리는 것을 막는다)
MAX_INPUT_LEN = 100

# 식에서 쓸 수 있는 변수는 x 하나뿐이다
_X = sympy.Symbol("x")

# `2x+1`도 읽도록 곱셈 생략 변환을 더한다
_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)

# 앞에서 떼어 낼 접두(공백이 이미 사라진 상태에서 비교)
_PREFIXES = ("정답:", "정답은", "답:", "답은", "답", "f(x)=", "y=")

# 뒤에서 떼어 낼 꼬리. 긴 것을 먼저 본다(`8이요`에서 `요`만 떼면 `8이`가 남는다)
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
_SYMBOL_MAP = str.maketrans({"−": "-", "×": "*", "÷": "/", "·": "*"})

# 부등호 표기 통일(유니코드 ≤·≥ 계열 → `<=`·`>=`) — range만 쓴다
_RANGE_MAP = str.maketrans(
    {
        "≤": "<=",  # ≤
        "≥": ">=",  # ≥
        "≦": "<=",  # ≦
        "≧": ">=",  # ≧
        "⩽": "<=",  # ⩽
        "⩾": ">=",  # ⩾
    }
)

# 파싱 대상에 허용하는 문자(숫자·영문 소문자·연산자·괄호·소수점). 그 밖은 파싱하지 않는다
# (S73: x만 받던 것을 넓혔다 — 다항식 단원의 a·b·y·m·n)
_ALLOWED = re.compile(r"^[0-9a-z+\-*/^().]+$")

# 순서쌍 `x=3, y=1`·`x=3 y=1`(공백은 전처리에서 사라진다) 꼴
_PAIR_XY = re.compile(r"^x=(?P<x>[^,=]+?),?y=(?P<y>[^,=]+)$")

# 부등식: 왼쪽 · 부등호 · 오른쪽. `=<`·`=>`(순서를 바꿔 친 표기)도 받는다
_RANGE_RE = re.compile(r"^(?P<l>[^<>=]+)(?P<op><=|>=|=<|=>|<|>)(?P<r>[^<>=]+)$")

# 부등호 표기 → SymPy 관계 연산자
_RANGE_OPS = {"<=": "<=", ">=": ">=", "=<": "<=", "=>": ">=", "<": "<", ">": ">"}

# 「읽을 수 없는 답」으로 보고 오답(False)으로 내리는 예외 — 이것만 받는다(조용한 실패 게이트
# RS-G2). 옛 grade.py는 `except Exception`이었고 그 한 줄은 Kiki 허용(2026-11-18)이다. core는 허용
# 목록에 줄을 더하지 않고 받을 예외를 적어 좁혔다(DECISIONS S63). 무작위 입력 4만 건에서 실제로
# 잡힌 것은 ValueError(SymPy 거부 `UnsafeExpressionError` 포함) · TypeError · OverflowError ·
# ZeroDivisionError뿐이다. 나머지 다섯(SyntaxError · TokenError · AttributeError ·
# NotImplementedError · RecursionError)은 SymPy 파서·풀이가 낼 수 있는 종류라 미리 받는다.
# 목록 밖의 예외는 삼키지 않고 올라간다(숨기지 않는다).
UNREADABLE_ERRORS: tuple[type[BaseException], ...] = (
    ValueError,
    TypeError,
    ArithmeticError,
    SyntaxError,
    TokenError,
    AttributeError,
    NotImplementedError,
    RecursionError,
)

# `judge_expression`의 세 판정
ExpressionVerdict = Literal["correct", "needs_tidy", "wrong"]


# ──────────────────────────────────────────────────────────────────────
# 공유 전처리
# ──────────────────────────────────────────────────────────────────────


def strip_affixes(s: str) -> str:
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


def clean(text: str, *, extra: dict[int, str] | None = None) -> str:
    """비교기 넷이 공유하는 전처리 — NFKC · 기호 표 · (선택) 추가 표 · 공백 제거 · 접두·꼬리 떼기.

    전각 문자는 NFKC로 반각이 된다(`－１２` → `-12`). `extra`는 range의 부등호 표다.
    """
    s = unicodedata.normalize("NFKC", text).translate(_SYMBOL_MAP)
    if extra is not None:
        s = s.translate(extra)
    s = re.sub(r"\s+", "", s)
    return strip_affixes(s)


def _last_equals(s: str) -> str:
    """풀이식=답 꼴(`-3+4=1`)·`x=3`은 마지막 `=` 뒤만 답으로 본다(number·expression 전용)."""
    if "=" in s:
        return strip_affixes(s.rsplit("=", 1)[-1])
    return s


def normalize(text: str) -> str:
    """number·expression 답의 전처리 전부(공유 전처리 + 마지막 `=` 규칙 · 옛 `grade.normalize`).

    주입기(`core/sim/errors.py`)가 식 정답을 읽을 때 쓴다(S64).
    """
    return _last_equals(clean(text))


def parse(text: str) -> sympy.Expr:
    """전처리된 문자열을 SymPy 식으로 바꾼다. 읽을 수 없으면 ValueError."""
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


def parse_unevaluated(text: str) -> sympy.Expr:
    """문항 식 칸(전처리 전)을 계산하지 않은 SymPy 식으로 — 주입기가 식 모양을 본다(S73)."""
    clean_text = normalize(text)
    if len(clean_text) > MAX_INPUT_LEN or not _ALLOWED.match(clean_text):
        raise ValueError("허용되지 않는 입력")
    expr = safe_parse_expr(
        clean_text.replace("^", "**"), transformations=_TRANSFORMS, evaluate=False
    )
    if not isinstance(expr, sympy.Expr):
        raise ValueError("수식이 아님")
    return expr


# ──────────────────────────────────────────────────────────────────────
# 비교기 4종 — 모두 (학생 입력, 정답 문자열) → bool. 읽지 못하면 ValueError
# ──────────────────────────────────────────────────────────────────────


def _same_number(student: sympy.Expr, answer: sympy.Expr) -> bool:
    """두 수가 같은지(nsimplify 후 차이 ≤ 1e-9). 변수가 남아 있으면 수가 아니므로 False."""
    if student.free_symbols or answer.free_symbols:
        return False
    diff = sympy.nsimplify(student) - sympy.nsimplify(answer)
    return bool(abs(float(diff)) <= TOLERANCE)


def compare_number(student_text: str, answer_text: str) -> bool:
    """`number` — 마지막 `=` 뒤만 읽고 수 비교."""
    student = parse(_last_equals(clean(student_text)))
    answer = parse(_last_equals(clean(answer_text)))
    return _same_number(student, answer)


def _read_pair(text: str) -> tuple[sympy.Expr, sympy.Expr]:
    """순서쌍 입력 → (x 성분, y 성분). 순서쌍 꼴이 아니면 ValueError.

    받는 꼴: `(3, 1)` · `3, 1` · `x=3, y=1` · `x=3 y=1`.
    성분이 둘이 아니면(`3` · `(3, 1, 2)`) 꼴이 아니다.
    """
    s = clean(text)
    match = _PAIR_XY.match(s)
    if match:
        parts = [match.group("x"), match.group("y")]
    else:
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1]
        parts = s.split(",")
    if len(parts) != 2 or not all(parts):
        raise ValueError("순서쌍 꼴이 아니다")
    return parse(strip_affixes(parts[0])), parse(strip_affixes(parts[1]))


def compare_pair(student_text: str, answer_text: str) -> bool:
    """`pair` — 성분마다 수 비교 · 순서 고정(`(1, 3)`은 `(3, 1)`이 아니다)."""
    student = _read_pair(student_text)
    answer = _read_pair(answer_text)
    return _same_number(student[0], answer[0]) and _same_number(student[1], answer[1])


def _read_range(text: str) -> sympy.Set:
    """부등식 입력 → 해 구간(SymPy 집합). 부등식 꼴이 아니면 ValueError.

    받는 꼴: `x > 3` · `3 < x`(방향을 뒤집어 읽음) · `x ≥ -1` · `x<=2` · `x => 4`.
    한쪽이 `x` 하나이고 다른 쪽이 수가 아니면(`2x>6` · `x>x` · `x<3<5`) 꼴이 아니다.
    """
    s = clean(text, extra=_RANGE_MAP)
    match = _RANGE_RE.match(s)
    if match is None:
        raise ValueError("부등식 꼴이 아니다")
    left = parse(strip_affixes(match.group("l")))
    right = parse(strip_affixes(match.group("r")))
    op = _RANGE_OPS[match.group("op")]
    # 경계 수는 nsimplify로 유리수로 — `x > 3.0`과 `x > 3`이 같은 구간이 되게
    if left == _X and not right.free_symbols:
        relation = sympy.Rel(_X, sympy.nsimplify(right), op)
    elif right == _X and not left.free_symbols:
        relation = sympy.Rel(sympy.nsimplify(left), _X, op)
    else:
        raise ValueError("한쪽이 x 하나가 아니다")
    result = sympy.solveset(relation, _X, sympy.S.Reals)
    if not isinstance(result, sympy.Set):
        raise ValueError("구간이 아님")
    return result


def compare_range(student_text: str, answer_text: str) -> bool:
    """`range` — 두 부등식의 해 구간이 같은 집합인지."""
    return bool(_read_range(student_text) == _read_range(answer_text))


def judge_expression(student_text: str, answer_text: str) -> ExpressionVerdict:
    """`expression` 세 판정 — 정답 · 맞지만 정리 필요 · 오답.

    `simplify(학생 - 정답) == 0`이면 동치다(옛 코드와 같음). 동치인데 학생 식을 전개하면
    모양이 바뀌면(`(x+1)(x-1)` → `x**2 - 1`) 「정리 필요」다. SymPy가 읽으면서 자동으로 정리하는 꼴
    (`2(x+1)` → `2x+2` · `x+x` → `2x`)은 정리된 것으로 본다.
    """
    student = parse(_last_equals(clean(student_text)))
    answer = parse(_last_equals(clean(answer_text)))
    if sympy.simplify(student - answer) != 0:
        return "wrong"
    if sympy.expand(student) != student:
        return "needs_tidy"
    return "correct"


def compare_expression(student_text: str, answer_text: str) -> bool:
    """`expression` — 동치면 정답(정리 필요도 정답 · 옛 코드와 같음)."""
    return judge_expression(student_text, answer_text) != "wrong"


# 답 유형 → 비교기. 열쇠는 `contract.ANSWER_TYPES`와 같아야 한다(테스트가 동결)
COMPARATORS: Mapping[str, Callable[[str, str], bool]] = {
    "number": compare_number,
    "pair": compare_pair,
    "range": compare_range,
    "expression": compare_expression,
}


def is_correct(spec: UnitSpec, problem: Mapping[str, Any], student_text: str) -> bool:
    """학생 답이 정답인지. 읽지 못하면(`UNREADABLE_ERRORS`) 오답(False)이고 예외 타입명을 남긴다.

    답 유형이 그 단원 `answer_types`에 없으면 학생이 아니라 부르는 쪽의 잘못이라 ValueError를 낸다.
    """
    kind = problem["answer_kind"]
    if kind not in spec.answer_types:
        raise ValueError(f"답 유형 {kind!r}가 단원 답 유형 {spec.answer_types}에 없다")
    try:
        return COMPARATORS[kind](student_text, problem["answer"])
    except UNREADABLE_ERRORS as exc:  # 읽을 수 없는 답은 오답. 침묵 실패 금지라 타입명을 남긴다
        logger.info(
            "golden.core.grade 파싱 실패 → 오답 처리 problem_id=%s 예외=%s",
            problem.get("id", "?"),
            type(exc).__name__,
        )
        return False


def main(argv: list[str]) -> int:
    """명령줄 — `python -m golden.core.grade <단원 폴더 이름> <문항 ID> <학생 입력>`.

    판정 한 건을 `정답`/`오답`으로 찍는다. 단원·문항이 없거나 인자 수가 틀리면 exit 2.
    """
    if len(argv) != 3:
        print("사용법: python -m golden.core.grade <단원 폴더 이름> <문항 ID> <학생 입력>")
        return 2
    folder, problem_id, text = argv
    specs = load_all()
    spec = specs.get(folder)
    if spec is None:
        print(f"단원 폴더 없음: {folder} (있는 것: {', '.join(sorted(specs))})")
        return 2
    found = [p for p in read_problems(spec.root) if p.get("id") == problem_id]
    if not found:
        print(f"문항 없음: {problem_id}")
        return 2
    print("정답" if is_correct(spec, found[0], text) else "오답")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
