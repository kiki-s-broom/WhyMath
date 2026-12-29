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
- `pair`: 성분마다 `number` 비교 · 순서는 문항 식 칸 문자의 알파벳 순(S63R · 연립이면 x, y).
- `range`: `solveset`으로 구간을 만들어 같은 집합인지 비교한다(부등호 방향·경계 포함 여부까지).
  `2x > 6`처럼 한쪽이 문자 하나가 아니면 풀기 전 부등식이라 오답이다. 문자는 정답에서 센다(S63R).
- `expression`: 동치는 옛 코드와 같게 `simplify(학생 - 정답) == 0`으로 본다. 공유 계약 §3-4는
  `expand`라 적었지만, `expand`는 약분하지 않아 `(x^2-1)/(x-1)`(정답 `x+1`)을 오답으로 만든다 —
  옛 코드와 다른 판정이라 쓰지 않았다(DECISIONS S63). `expand`는 「정리 필요」를 가르는 데만 쓴다:
  동치인데 전개하면 모양이 바뀌는 답(`(x+1)(x-1)`)은 `judge_expression`이 「맞지만 정리 필요」로
  가르고, `is_correct`에서는 **오답**이다(S65R — 그 전엔 옛 코드와 같게 정답이라, 「전개하여
  정리하시오」 다항식 30문항 중 12문항이 문항 식을 그대로 옮기기만 해도 정답이었다). 정답 자체가
  전개 전 꼴이면 「정리 필요」로 가르지 않는다(인수분해형 정답이 와도 이 파일은 바뀌지 않는다).
  `number`의 계산 전 식(`4×0+8`)은 그대로 정답이다 — S26R 고정 표(F-02 다시 채점 방법)가 정한 기준.

되묻는 말꼬리(S87): 답 하나 뒤에 「맞아요?」·「네?」·「이야?」 같은 말이 붙은 입력은 `is_correct`가
그 말을 뗀 답으로 판정한다. 뗀 뒤에 **답 하나만** 남을 때만이다 — 한글이 남거나(부정문·다른 답) 답이
둘로 보이면 떼지 않고 옛 판정 그대로 오답이다(`_without_confirm_tail`). `clean`·`normalize`·비교기
4종은 바꾸지 않았다.

표기 가정(S63R · 설계 `core/DESIGN.md` 6-1 G2): 허용 문자 목록을 두지 않는다 — 안전 파서
(`safe_parse_expr` · 길이 상한)가 읽으면 받는다. 학생이 치는 위첨자·`√`·`π`는 NFKC **앞에**
표기 표로 바꾼다(NFKC는 `x²`를 `x2`로 무너뜨린다). 대문자는 대문자다(`X`는 `x`가 아니다).
문자 이름은 단원 데이터가 아니라 문항 식 칸·정답에서 센다 — 그래서 단원이 늘어도 이 파일은
바뀌지 않는다.

파싱 실패는 오답이다. 예외를 삼키지 않고 예외 타입명을 로그에 남긴다(침묵 실패 금지).
"""

from __future__ import annotations

import ast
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

# 답 뒤에 붙는 되묻는 말(S87) — `strip_affixes`가 `요`·`?`·`이에요`·`예요`·`맞나요`를
# 이미 뗀 뒤의 꼴이다.
# 홀로 남은 `이`는 `이예요`·`이 맞나요?`의 앞부분이다. 로그에 나온 말만 적는다(golden/LATER.md
# S18·S44·S49·S52). `넣어요?`·`대입해봐요`는 답이 아니라 풀이를 말하므로 넣지 않는다.
_CONFIRM_TAIL = re.compile(
    r"(?:(?:[이은는가])?(?:맞아|맞죠|맞지|정답)|이?네|이야|(?:이었|였)어|이)$"
)

# 말꼬리를 뗀 number·expression 답 — `=`는 이름 하나(`x=`·`f(3)=`) 뒤에만, 쉼표는 없다.
# 「마지막 `=` 뒤만 답」 규칙이 `x=3, x=4`를 `4`로 읽으므로 답이 둘이면 말꼬리를 떼지 않는다.
_ONE_VALUE = re.compile(r"^(?:[A-Za-z](?:\([^()=]*\))?=)?[^=,]+$")

# 띄어 쓴 두 답(`3 4` · `5 -1` · `3m+1 m+2`) — 공백을 지우면 다른 답이 되므로 말꼬리를 떼지 않는다.
# 식은 부호로 이어 쓴 것(`6x^3 +15x`)이 답 하나이고, 순서쌍은 `x=2 y=3`이 답 하나다.
_SPACED_PARTS = r"[0-9A-Za-z).]\s+[0-9A-Za-z(√π]"
_SPACED_ANSWERS = {
    "number": re.compile(_SPACED_PARTS + r"|\d\s+[-+]\d"),
    "range": re.compile(_SPACED_PARTS + r"|\d\s+[-+]\d"),
    "expression": re.compile(_SPACED_PARTS),
    "pair": re.compile(r"\d\s+[-+]?\d"),
}

# 표기 표(NFKC 앞 · S63R) — 위첨자 숫자 묶음 → `^(…)` · `√` 뒤 수·문자·괄호 → `sqrt(…)` · `π` → `pi`
_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_SUPERSCRIPT_RUN = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+")
_ROOT = re.compile(r"√\s*(\d+(?:\.\d+)?|[A-Za-z]|\([^()]*\))")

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

# 순서쌍 `x=3, y=1`·`x=3 y=1`(공백은 전처리에서 사라진다) 꼴 — 문자 이름은 문항 식 칸과 견준다(S63R)
_PAIR_NAMED = re.compile(r"^(?P<a>[A-Za-z])=(?P<x>[^,=]+?),?(?P<b>[A-Za-z])=(?P<y>[^,=]+)$")

# 문항 식 칸(문자 이름을 세는 곳 · CONTRACT 2-1)
_FORMULA_KEYS = ("equations", "inequality", "expression")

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


def notation(text: str) -> str:
    """표기 표 — NFKC 전에 위첨자·`√`·`π`를 파서 문법으로(`x²` → `x^(2)` · `√4` → `sqrt(4)`)."""
    s = _SUPERSCRIPT_RUN.sub(lambda m: "^(" + m.group(0).translate(_SUPERSCRIPT) + ")", text)
    s = _ROOT.sub(lambda m: "sqrt(" + m.group(1).strip("()") + ")", s)
    return s.replace("π", "pi")


def clean(text: str, *, extra: dict[int, str] | None = None) -> str:
    """비교기 넷이 공유하는 전처리 — 표기 표 · NFKC · 기호 표 · (선택) 추가 표 · 공백 · 접두·꼬리.

    전각 문자는 NFKC로 반각이 된다(`－１２` → `-12`). `extra`는 range의 부등호 표다.
    """
    s = unicodedata.normalize("NFKC", notation(text)).translate(_SYMBOL_MAP)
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
    """전처리된 문자열을 SymPy 식으로 바꾼다. 읽을 수 없으면 ValueError.

    문자 목록 판정은 없다(S63R) — 안전 파서가 식별자·크기를 거른다. 먼저 보는 것은 길이 상한과
    「식 문법은 ASCII」 하나다(학생 표기의 유니코드 기호는 표기 표·NFKC가 이미 ASCII로 바꿨다 —
    남은 비ASCII는 한글 말 등이라 식이 아니다. 안전 파서는 한글 낱자도 기호로 읽기 때문에 막는다).
    """
    if not text or len(text) > MAX_INPUT_LEN or not text.isascii():
        raise ValueError("허용되지 않는 입력")
    expr = safe_parse_expr(text.replace("^", "**"), transformations=_TRANSFORMS, evaluate=True)
    if not isinstance(expr, sympy.Expr):
        raise ValueError("수식이 아님")
    return expr


def parse_unevaluated(text: str) -> sympy.Expr:
    """문항 식 칸(전처리 전)을 계산하지 않은 SymPy 식으로 — 주입기가 식 모양을 본다(S73)."""
    clean_text = normalize(text)
    if not clean_text or len(clean_text) > MAX_INPUT_LEN or not clean_text.isascii():
        raise ValueError("허용되지 않는 입력")
    expr = safe_parse_expr(
        clean_text.replace("^", "**"), transformations=_TRANSFORMS, evaluate=False
    )
    if not isinstance(expr, sympy.Expr):
        raise ValueError("수식이 아님")
    return expr


def formula_letters(problem: Mapping[str, Any]) -> tuple[str, ...]:
    """문항 식 칸(`equations`·`inequality`·`expression`)에 나오는 문자 — 이름 순(S63R · G2 ③).

    순서쌍의 성분 순서와 이름 붙은 꼴(`x=3, y=1`)의 이름이 이것이다. 식 칸이 없으면 빈 튜플.
    로더가 목록을 문자열(`"['…', '…']"`)로 바꿔 둔 칸도 읽는다.
    """
    texts: list[str] = []
    for key in _FORMULA_KEYS:
        raw: object = problem.get(key)
        if isinstance(raw, str) and raw.strip().startswith("["):
            raw = ast.literal_eval(raw)
        if isinstance(raw, list):
            texts += [str(item) for item in raw]
        elif isinstance(raw, str):
            texts += re.split(r"<=|>=|<|>|≤|≥", raw)
    names: set[str] = set()
    for text in texts:
        names |= {
            s.name for s in parse_unevaluated(text).free_symbols if isinstance(s, sympy.Symbol)
        }
    return tuple(sorted(names))


# ──────────────────────────────────────────────────────────────────────
# 비교기 4종 — 모두 (학생 입력, 정답 문자열, 문항 문자) → bool. 읽지 못하면 ValueError
# ──────────────────────────────────────────────────────────────────────


def _same_number(student: sympy.Expr, answer: sympy.Expr) -> bool:
    """두 수가 같은지(nsimplify 후 차이 ≤ 1e-9). 변수가 남아 있으면 수가 아니므로 False."""
    if student.free_symbols or answer.free_symbols:
        return False
    diff = sympy.nsimplify(student) - sympy.nsimplify(answer)
    return bool(abs(float(diff)) <= TOLERANCE)


def compare_number(student_text: str, answer_text: str, _letters: tuple[str, ...] = ()) -> bool:
    """`number` — 마지막 `=` 뒤만 읽고 수 비교."""
    student = parse(_last_equals(clean(student_text)))
    answer = parse(_last_equals(clean(answer_text)))
    return _same_number(student, answer)


def _read_pair(text: str, letters: tuple[str, ...] = ()) -> tuple[sympy.Expr, sympy.Expr]:
    """순서쌍 입력 → (첫 성분, 둘째 성분). 순서쌍 꼴이 아니면 ValueError.

    받는 꼴: `(3, 1)` · `3, 1` · `<문자>=3, <문자>=1` · `<문자>=3 <문자>=1`. 이름 붙은 꼴은
    이름이 문항 식 칸의 문자(`letters` · 이름 순)와 그 순서대로 같을 때만 받는다
    (연립이면 `x=3, y=1`).
    성분이 둘이 아니면(`3` · `(3, 1, 2)`) 꼴이 아니다.
    """
    s = clean(text)
    match = _PAIR_NAMED.match(s)
    if match and (match.group("a"), match.group("b")) == letters:
        parts = [match.group("x"), match.group("y")]
    else:
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1]
        parts = s.split(",")
    if len(parts) != 2 or not all(parts):
        raise ValueError("순서쌍 꼴이 아니다")
    return parse(strip_affixes(parts[0])), parse(strip_affixes(parts[1]))


def compare_pair(student_text: str, answer_text: str, letters: tuple[str, ...] = ()) -> bool:
    """`pair` — 성분마다 수 비교 · 순서 고정(`(1, 3)`은 `(3, 1)`이 아니다)."""
    student = _read_pair(student_text, letters)
    answer = _read_pair(answer_text, letters)
    return _same_number(student[0], answer[0]) and _same_number(student[1], answer[1])


def _read_range(text: str) -> tuple[sympy.Symbol, sympy.Set]:
    """부등식 입력 → (문자, 해 구간). 부등식 꼴이 아니면 ValueError.

    받는 꼴: `x > 3` · `3 < x`(방향을 뒤집어 읽음) · `x ≥ -1` · `x<=2` · `x => 4`.
    한쪽이 문자 하나이고 다른 쪽이 수가 아니면(`2x>6` · `x>x` · `x<3<5`) 꼴이 아니다.
    """
    s = clean(text, extra=_RANGE_MAP)
    match = _RANGE_RE.match(s)
    if match is None:
        raise ValueError("부등식 꼴이 아니다")
    left = parse(strip_affixes(match.group("l")))
    right = parse(strip_affixes(match.group("r")))
    op = _RANGE_OPS[match.group("op")]
    # 경계 수는 nsimplify로 유리수로 — `x > 3.0`과 `x > 3`이 같은 구간이 되게
    if isinstance(left, sympy.Symbol) and not right.free_symbols:
        letter, relation = left, sympy.Rel(left, sympy.nsimplify(right), op)
    elif isinstance(right, sympy.Symbol) and not left.free_symbols:
        letter, relation = right, sympy.Rel(sympy.nsimplify(left), right, op)
    else:
        raise ValueError("한쪽이 문자 하나가 아니다")
    result = sympy.solveset(relation, letter, sympy.S.Reals)
    if not isinstance(result, sympy.Set):
        raise ValueError("구간이 아님")
    return letter, result


def compare_range(student_text: str, answer_text: str, _letters: tuple[str, ...] = ()) -> bool:
    """`range` — 두 부등식의 문자가 같고(정답의 문자 · S63R) 해 구간이 같은 집합인지."""
    student_letter, student_set = _read_range(student_text)
    answer_letter, answer_set = _read_range(answer_text)
    return bool(student_letter == answer_letter and student_set == answer_set)


def judge_expression(student_text: str, answer_text: str) -> ExpressionVerdict:
    """`expression` 세 판정 — 정답 · 맞지만 정리 필요 · 오답.

    `simplify(학생 - 정답) == 0`이면 동치다(옛 코드와 같음). 동치인데 학생 식을 전개하면
    모양이 바뀌면(`(x+1)(x-1)` → `x**2 - 1`) 「정리 필요」다 — 단 정답 자체가 전개 전 꼴이면 가르지
    않는다. SymPy가 읽으면서 자동으로 정리하는 꼴(`2(x+1)` → `2x+2` · `x+x` → `2x`)은 정리된
    것으로 본다.
    """
    student = parse(_last_equals(clean(student_text)))
    answer = parse(_last_equals(clean(answer_text)))
    if sympy.simplify(student - answer) != 0:
        return "wrong"
    if sympy.expand(student) != student and sympy.expand(answer) == answer:
        return "needs_tidy"
    return "correct"


def compare_expression(student_text: str, answer_text: str, _letters: tuple[str, ...] = ()) -> bool:
    """`expression` — 정리까지 한 동치만 정답. 「정리 필요」는 오답(S65R · 문항 식 베끼기)."""
    return judge_expression(student_text, answer_text) == "correct"


# 답 유형 → 비교기. 열쇠는 `contract.ANSWER_TYPES`와 같아야 한다(테스트가 동결)
COMPARATORS: Mapping[str, Callable[[str, str, tuple[str, ...]], bool]] = {
    "number": compare_number,
    "pair": compare_pair,
    "range": compare_range,
    "expression": compare_expression,
}


def _without_confirm_tail(kind: str, text: str) -> str:
    """답 하나 뒤의 되묻는 말(`맞아요?`·`네?`)을 뗀 답. 뗄 것이 없거나 애매하면 입력 그대로(S87).

    그대로 돌려주면 판정은 옛 코드와 같다. 되묻는 말이 남은 입력은 옛 코드에서 늘 오답(읽을 수 없음)
    이므로, 이 함수가 바꿀 수 있는 것은 「읽을 수 없음 → 답만 읽어 판정」 하나뿐이다.
    """
    s = clean(text, extra=_RANGE_MAP if kind == "range" else None)
    match = None if s.isascii() else _CONFIRM_TAIL.search(s)
    if match is None:
        return text
    rest = strip_affixes(s[: match.start()])
    if not rest.isascii():  # 한글이 남았다 — 부정문(`8이 안 맞아요`)이거나 다른 말이 섞였다
        return text
    spaced = unicodedata.normalize("NFKC", text).translate(_SYMBOL_MAP)  # 공백이 남은 글
    if _SPACED_ANSWERS[kind].search(spaced):
        return text
    if kind in ("number", "expression") and not _ONE_VALUE.match(rest):
        return text
    if kind == "pair" and "=" in unicodedata.normalize("NFKC", text):
        # 이름을 하나만 쓴 `y=2, 3`은 접두 `y=`가 떨어져 `(2, 3)`으로 읽힌다 — 둘 다 썼을 때만 뗀다
        if not _PAIR_NAMED.match(rest):
            return text
    return rest


def is_correct(spec: UnitSpec, problem: Mapping[str, Any], student_text: str) -> bool:
    """학생 답이 정답인지. 읽지 못하면(`UNREADABLE_ERRORS`) 오답(False)이고 예외 타입명을 남긴다.

    답 유형이 그 단원 `answer_types`에 없으면 학생이 아니라 부르는 쪽의 잘못이라 ValueError를 낸다.
    """
    kind = problem["answer_kind"]
    if kind not in spec.answer_types:
        raise ValueError(f"답 유형 {kind!r}가 단원 답 유형 {spec.answer_types}에 없다")
    letters = formula_letters(problem)  # 문항 데이터 오류는 학생 오답으로 삼키지 않는다(try 밖)
    try:
        return COMPARATORS[kind](
            _without_confirm_tail(kind, student_text), problem["answer"], letters
        )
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
