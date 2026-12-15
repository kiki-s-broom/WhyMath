"""검증기 — 후보를 4단 검증으로 합의 통과·불일치·탈락 세 묶음으로 나눈다(S38 · 인용 F-Q2).

[단계 · 지시문 S38 할 일 2~4]
- V1 스키마: 필드 누락·모양 · LaTeX 구조(`legacy_checks.scan_latex_issue` — 옛 자산 복사) ·
  본문 길이 ≤ `style.max_chars` · 소문항 1개 · `equations` 2개 · 연계 오개념 ID가 스펙 목록 안.
- V2 수학: SymPy로 두 식이 x·y 일차식이고 해가 하나뿐이며 분모 ≤ `solution_max_denominator`이고
  `answer`와 같은지(계획서 §3-4 `v2_math`). 스펙 `answer_type: range`(S57 · 일차부등식)면
  `range_answer.range_reasons` — 부등식을 x에 대해 풀어 answer 구간과 동치·경계 정수·반직선 하나.
  스펙 `answer_type: expression`(S72)이면 `expression_answer.expression_reasons`
  — 식을 계산한 결과가
  정수 계수 다항식이고 `expand(식 - 답) == 0`이며 답 글이 전개·동류항 정리를 마친 꼴인지.
  스펙 `answer_type: number`(S72R)이면 `number_answer.number_reasons` — 세는 계산
  `calculation`(자연수와 +·-·*만)의 값이 자연수 `answer`와 같고 연산이 하나 이상인지.
  스펙 `solution_domain: rational`(S76G)이면 같은 함수의 유리수 규칙 — 정수와 +·-·*·/만 쓴
  `calculation`의 정확한 값(분수)이 정수·기약분수 `answer`와 같은지(0으로 나누기 거부).
  답 유형으로 가른다(단원 이름 비교가 아니다 · content/의 변경이지 골든 패스 분기가 아니다).
- V3 저작권: `forbidden` 정규식 · 후보끼리 상황문 문자 4-gram 자카드 ≥ 0.6이면 둘 다 탈락 ·
  두 생성 모델 사이 계수·상수 조합 완전 일치면 둘 다 탈락 · (제안값) 부등식 은행 600건과의
  상황문 유사도(같은 임계 · 스펙에 `similarity_reference`가 있으면 그 파일).
- V4 품질: 생성기와 다른 검토기 둘이 루브릭 5항목을 각 0/1로 채점 — 둘 다 5/5면 합의 통과 ·
  둘 다 3 이하면 탈락 · 그 밖은 불일치(Kiki가 S39에서 본다).

[지키는 것]
- 앞 단계에서 탈락한 후보는 뒤 단계를 돌리지 않는다(비용 — V4 호출 0회를 테스트가 센다).
- 임계값(0.6 · 3 이하)은 상수로 두고 수율 때문에 바꾸지 않는다(하지 말 것).
- 후보를 고치지 않는다. 탈락은 사유와 함께 기록만 한다.
- 검토 프롬프트에 예시 문항을 넣지 않는다 — 고정 부분을 보내기 전에 `assert_no_examples`로 검사한다.
  검토할 후보 한 개만 그 뒤에 붙는다(그것은 예시가 아니라 검토 대상이다).
- LLM 호출은 생성기와 같은 길(공통 규칙 9): 클라우드 좌석은 라우터(cloud_high 확인) +
  `golden.llm.factory.build_cloud_provider()` + 관할 게이트, 로컬 좌석은 라우터(local 확인) +
  `FixedModelOllamaProvider`. 호출마다 60초 · 재시도 1회. 실패는 타입명과 함께 기록한다.
- 검토 호출마다 `review_log.jsonl`에 한 줄씩 즉시 쓴다(중간에 멈춰도 증거가 남는다).
- `GOLDEN_FAKE_LLM=1`이면 검토기는 고정 대본(cand_id 해시로 5/5·3/5·2/5)이다 — 시험용이다.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import sympy
from sympy.parsing.sympy_parser import standard_transformations

from golden.content import expression_answer, number_answer, range_answer
from golden.content.generate import (
    _CALL_ERRORS,
    LLM_RETRIES,
    LLM_TIMEOUT_S,
    LOCAL_NUM_PREDICT,
    CallFn,
    CallResult,
    Prompt,
    assert_no_examples,
    client_supports_think,
    disables_thinking,
    usable_misconceptions,
)
from golden.content.legacy_checks import scan_latex_issue
from golden.content.spec import DEFAULT_CONTENT_DIR, REPO_ROOT, SPEC_PATH, Spec, load_spec
from golden.llm.factory import build_cloud_provider
from golden.llm.gate import guard_cloud_jurisdiction
from golden.sim.ollama_client import FixedModelOllamaProvider
from whymath_backend.config import get_settings
from whymath_backend.l3.models import RoutingRequest
from whymath_backend.l3.router import Router
from whymath_backend.l3.safe_parse import safe_parse_expr
from whymath_backend.schema.enums import LicenseType

logger = logging.getLogger(__name__)

# ── 상수(임계값은 지시문 값 — 수율 때문에 바꾸지 않는다) ─────────────────────────

SIMILARITY_THRESHOLD = 0.6  # 상황문 문자 4-gram 자카드(V3)
NGRAM = 4
CONSENSUS_SCORE = 5  # 둘 다 5/5 → 합의 통과
REJECT_MAX_SCORE = 3  # 둘 다 3 이하 → 탈락
TARGET_COUNT = 30  # 확정 문항 수(수율의 분자 상한)

# 기본 스펙(연립) 단원의 입력·출력 폴더 — 단원 폴더 안(S74에 content/ 바로 아래에서 옮김)
CANDIDATES_PATH = DEFAULT_CONTENT_DIR / "candidates.jsonl"
OUT_DIR = DEFAULT_CONTENT_DIR
INEQUALITY_BANK_PATH = (
    REPO_ROOT / "data" / "corpus" / "problem_bank_linear_inequality_system_v0" / "problems.jsonl"
)

# 검토 좌석(golden/content/MODELS.md · 생성기와 다른 모델)
REVIEW_SEAT_ENV: dict[str, str] = {"A": "GOLDEN_REVIEW_MODEL_A", "B": "GOLDEN_REVIEW_MODEL_B"}
# 검토 B는 S57에서 qwen2.5:7b → qwen3:32b로 바꿨다(Kiki 결정 2026-12-03 ① · 파이프라인 부분 재설계).
# 2단계 실측(golden/content/sys_eq/verify_report.json · S74에 단원 폴더로 옮김)에서
# qwen2.5:7b가 생성 A 후보에 5/5를 97.7%(42/43)
# 주어 불일치율 79.4%의 뿌리가 됐다(검토 A deepseek-v4-pro는 27.9%). qwen3:32b는 S37 Kiki 머신
# 진단에서 22.5초·후보 1 정상이고 학생 모델(qwen2.5:7b) 계열과 다르다. 합의 규칙·임계값·검토
# 프롬프트는 그대로다(S38 하지 말 것 · 기준 낮추기 금지) — 바뀐 것은 좌석(모델) 하나뿐이다.
DEFAULT_REVIEW_SEATS: dict[str, str] = {"A": "cloud_high", "B": "qwen3:32b"}
CLOUD_REVIEW_SEATS: frozenset[str] = frozenset({"cloud_high"})

# 루브릭 5항목(공유 계약 「검증 4단」 V4 · 순서 고정)
RUBRIC: tuple[tuple[str, str, str], ...] = (
    (
        "standards",
        "성취기준 부합",
        "미지수가 2개인 연립일차방정식을 세우거나 푸는 문항으로, [성취기준]의 범위 안에 있다",
    ),
    (
        "unambiguous",
        "중의성 없음",
        "학생에게 보이는 본문(stem)만 읽고도 무엇을 구하는지가 하나로 정해지고, 풀이에 필요한 "
        "조건이 본문에 모두 있으며, 본문이 equations·answer와 어긋나지 않는다",
    ),
    (
        "difficulty_fit",
        "난이도 라벨 적정",
        "difficulty 값이 [난이도]의 정의와 맞는다",
    ),
    (
        "distractor_valid",
        "오개념 디스트랙터 유효",
        "misconception_ids의 오개념을 가진 학생이 이 문항을 풀면 실제로 틀린 답이 나온다",
    ),
    (
        "style_natural",
        "문체 자연스러움",
        "중학생이 읽기 자연스러운 한국어이고, 힌트 칸이 정답이나 정답 값의 일부를 말하지 않는다",
    ),
)
RUBRIC_KEYS: tuple[str, ...] = tuple(key for key, _, _ in RUBRIC)

# 범위 답(range) 루브릭 — 항목 키·순서·채점(0/1)·합의 규칙은 pair와 같다. 단원을 가리키는 낱말만
# 바꾼다: `standards`의 "연립일차방정식" → "x에 대한 일차부등식", `unambiguous`의 식 칸 이름
# `equations` → `inequality`. 나머지 세 항목은 글자까지 같다(S57 할 일 ② · 기준을 낮추지 않는다).
_RANGE_RUBRIC_TEXT: dict[str, str] = {
    "standards": "x에 대한 일차부등식을 세우거나 푸는 문항으로, [성취기준]의 범위 안에 있다",
    "unambiguous": (
        "학생에게 보이는 본문(stem)만 읽고도 무엇을 구하는지가 하나로 정해지고, 풀이에 필요한 "
        "조건이 본문에 모두 있으며, 본문이 inequality·answer와 어긋나지 않는다"
    ),
}


# 식 답(expression) 루브릭 — range와 같은 방식으로 두 항목 낱말만 바꾼다(S72).
# `standards`는 단원 이름을
# 적지 않고 [성취기준] 글에 맡긴다
# (같은 답 유형을 다른 단원이 써도 맞는 문장 · 성취기준은 프롬프트에 있다).
_EXPRESSION_RUBRIC_TEXT: dict[str, str] = {
    "standards": "문자를 포함한 식을 계산해 정리하는 문항으로, [성취기준]의 범위 안에 있다",
    "unambiguous": (
        "학생에게 보이는 본문(stem)만 읽고도 무엇을 구하는지가 하나로 정해지고, 풀이에 필요한 "
        "조건이 본문에 모두 있으며, 본문이 expression·answer와 어긋나지 않는다"
    ),
}
# 수 답(number) 루브릭 — expression과 같은 방식으로 두 항목 낱말만 바꾼다(S72R).
# `standards`는 단원 이름을 적지 않고 [성취기준] 글에 맡긴다
# (같은 답 유형을 다른 단원이 써도 맞는 문장).
_NUMBER_RUBRIC_TEXT: dict[str, str] = {
    "standards": "상황을 읽고 그 수를 세거나 구하는 문항으로, [성취기준]의 범위 안에 있다",
    "unambiguous": (
        "학생에게 보이는 본문(stem)만 읽고도 무엇을 구하는지가 하나로 정해지고, 풀이에 필요한 "
        "조건이 본문에 모두 있으며, 본문이 calculation·answer와 어긋나지 않는다"
    ),
}
# 수 답 유리수(S76G · `solution_domain: rational`) — `standards`의 「세거나」는 경우의 수 낱말이라
# 유리수 단원에 맞지 않는다. 같은 방식으로 그 한 문장만 바꾼다(단원 이름은 적지 않는다)
_NUMBER_RATIONAL_RUBRIC_TEXT: dict[str, str] = {
    **_NUMBER_RUBRIC_TEXT,
    "standards": (
        "수를 계산하거나 다른 꼴로 나타내 값 하나를 구하는 문항으로, [성취기준]의 범위 안에 있다"
    ),
}
# (답 유형, 해 영역) → 루브릭 낱말 교체 표(여기 없는 조합은 아래 답 유형 표)
_RUBRIC_TEXT_BY_DOMAIN: dict[tuple[str, str], dict[str, str]] = {
    ("number", "rational"): _NUMBER_RATIONAL_RUBRIC_TEXT,
}
# 답 유형 → 루브릭 낱말 교체 표(pair는 교체 없음)
_RUBRIC_TEXT_BY_TYPE: dict[str, dict[str, str]] = {
    "pair": {},
    "range": _RANGE_RUBRIC_TEXT,
    "expression": _EXPRESSION_RUBRIC_TEXT,
    "number": _NUMBER_RUBRIC_TEXT,
}


def rubric_for(answer_type: str, domain: str | None = None) -> tuple[tuple[str, str, str], ...]:
    """답 유형별 루브릭.

    pair는 `RUBRIC` 그대로(2단계 바이트 동일) · range·expression·number는 두 항목 낱말만.
    `domain`(스펙 `solution_domain` · S76G)이 `_RUBRIC_TEXT_BY_DOMAIN`에 있으면 그 표를 쓴다
    (수 답 유리수) — 없으면 앞 글 그대로다.
    """
    if answer_type == "pair":
        return RUBRIC
    if answer_type in _RUBRIC_TEXT_BY_TYPE:
        text = _RUBRIC_TEXT_BY_DOMAIN.get(
            (answer_type, str(domain)), _RUBRIC_TEXT_BY_TYPE[answer_type]
        )
        return tuple((key, name, text.get(key, rule)) for key, name, rule in RUBRIC)
    raise ValueError(f"검증기가 모르는 answer_type {answer_type!r}")


# 답 유형 → 식 칸 이름(후보 JSON · 검토 프롬프트 · 검토 대기열이 같은 이름을 쓴다)
EXPR_FIELD: dict[str, str] = {
    "pair": "equations",
    "range": "inequality",
    "expression": "expression",
    "number": "calculation",
}

# V1 — 후보 필드(공유 계약 후보 모양 + hint1)
_TEXT_FIELDS = ("stem", "situation", "hint1")
# 소문항 표지: (1) (2) · ① ② · 줄 처음의 1) 2)
_SUBITEM = re.compile(r"\(\s*[1-9]\s*\)|[①②③④⑤⑥⑦⑧⑨]|(?:^|\s)[1-9]\)\s")

# V2 — 답 문자열: 정수 또는 분수(분자/분모)
_ANSWER = re.compile(r"^-?\d+(?:/\d+)?$")
_X, _Y = sympy.symbols("x y")
_EQ_ALLOWED = re.compile(r"^[0-9xy+\-*/^(). ]+$")
_EQ_MAX_LEN = 200
_FOREIGN_LETTER = re.compile(r"[A-Za-wz]")  # x·y 말고 다른 글자(다른 미지수·함수 이름)

# V3 — forbidden 줄마다 정규식으로 잡을 수 있는 부분(제안값 · 잡지 못하는 부분은 V4·사람 몫)
FORBIDDEN_PATTERNS: tuple[tuple[int, str, re.Pattern[str]], ...] = (
    (
        1,
        "고유명사(학교 이름)",
        re.compile(r"[가-힣]{1,10}(?:초등학교|중학교|고등학교|대학교|여중|여고)"),
    ),
    (
        2,
        "교재·기출 출처 언급",
        re.compile(r"교과서|EBS|평가원|수능|기출|문제집|인강|학원 교재"),
    ),
    (
        4,
        "그림·그래프·표에 기대는 문항",
        re.compile(r"그림|도표|(?:아래|다음|위)의?\s*(?:그래프|표|좌표평면)|그래프를\s*보고"),
    ),
)

# 단계 이름(앞에서 뒤 순서)
STAGES: tuple[str, ...] = ("v1", "v2", "v3", "v4")


class ReviewError(ValueError):
    """검토기 응답을 루브릭 점수로 읽지 못했다."""


@dataclass(frozen=True)
class Reject:
    """한 단계에서 탈락한 후보 하나 — 사유는 여러 개일 수 있다."""

    cand_id: str
    stage: str
    reasons: tuple[str, ...]


StageResult = tuple[list[dict[str, Any]], list[Reject]]


# ── V1 스키마 ─────────────────────────────────────────────────────────────────


def _spec_misconception_ids(spec: Spec) -> set[str]:
    """스펙 오개념 파일의 mis_id 전부(coverage는 이 목록의 ID여야 한다)."""
    data: Any = json.loads(spec.misconceptions_path.read_text(encoding="utf-8"))
    rows = data["misconceptions"] if isinstance(data, dict) else data
    return {str(row["mis_id"]) for row in rows}


def _str_list(value: Any, n: int) -> bool:
    """비어 있지 않은 문자열 n개짜리 목록인가."""
    return (
        isinstance(value, list)
        and len(value) == n
        and all(isinstance(v, str) and v.strip() for v in value)
    )


def v1_reasons(cand: dict[str, Any], spec: Spec, allowed_mis: set[str]) -> list[str]:
    """후보 하나의 V1 탈락 사유(없으면 빈 목록)."""
    reasons: list[str] = []
    stem = cand.get("stem")
    if not isinstance(stem, str) or not stem.strip():
        reasons.append("stem 없음")
    if cand.get("unit") != spec.unit:
        reasons.append(f"unit이 {spec.unit}이 아님({cand.get('unit')!r})")
    if spec.answer_type in ("range", "expression", "number"):
        # 범위 답 — 부등식 1개 · 답 1개(문자열) / 식 답 — 원래 식 1개 · 답 1개(문자열)
        # 수 답 — 세는 계산 1개 · 답 1개(문자열)
        for key in (EXPR_FIELD[spec.answer_type], "answer"):
            value = cand.get(key)
            if not isinstance(value, str) or not value.strip():
                reasons.append(f"{key}가 문자열 1개가 아님")
    else:
        if not _str_list(cand.get("equations"), 2):
            reasons.append("equations가 문자열 2개가 아님")
        if not _str_list(cand.get("answer"), 2):
            reasons.append("answer가 문자열 2개가 아님")
    difficulty = cand.get("difficulty")
    if isinstance(difficulty, bool) or difficulty not in spec.difficulty:
        reasons.append(f"difficulty가 {sorted(spec.difficulty)} 밖({difficulty!r})")
    mis = cand.get("misconception_ids")
    if not isinstance(mis, list) or len(mis) < int(spec.raw.get("misconception_coverage", 1)):
        reasons.append("연계 오개념이 없음(misconception_coverage)")
    elif any(str(m) not in allowed_mis for m in mis):
        unknown = sorted(str(m) for m in mis if str(m) not in allowed_mis)
        reasons.append(f"스펙 목록에 없는 오개념 ID {unknown}")
    situation = cand.get("situation")
    if not isinstance(situation, str):
        reasons.append("situation이 문자열이 아님")
    hint = cand.get("hint1")
    if not isinstance(hint, str) or not hint.strip():
        reasons.append("hint1 없음")
    if isinstance(stem, str):
        max_chars = int(dict(spec.raw.get("style") or {}).get("max_chars", 180))
        if len(stem) > max_chars:
            reasons.append(f"본문 길이 {len(stem)}자 > {max_chars}자")
        if len(set(_SUBITEM.findall(stem))) >= 2:
            reasons.append("소문항이 둘 이상")
    for key in _TEXT_FIELDS:
        text = cand.get(key)
        if isinstance(text, str):
            issue = scan_latex_issue(text)
            if issue is not None:
                reasons.append(f"LaTeX {key}: {issue}")
    return reasons


def v1_schema(cands: Sequence[dict[str, Any]], spec: Spec) -> StageResult:
    """V1 — (통과 목록, 탈락 목록)."""
    allowed = _spec_misconception_ids(spec)
    passed: list[dict[str, Any]] = []
    rejects: list[Reject] = []
    for cand in cands:
        reasons = v1_reasons(cand, spec, allowed)
        if reasons:
            rejects.append(Reject(str(cand.get("cand_id")), "v1", tuple(reasons)))
        else:
            passed.append(cand)
    return passed, rejects


# ── V2 수학 ───────────────────────────────────────────────────────────────────


def parse_equation(text: str) -> sympy.Expr:
    """'좌변 - 우변' 식 문자열 → SymPy 식(옛 안전 파서 경유). 읽지 못하면 ValueError."""
    if len(text) > _EQ_MAX_LEN or not _EQ_ALLOWED.match(text):
        raise ValueError("허용되지 않는 문자")
    expr = safe_parse_expr(
        text.replace("^", "**"),
        local_dict={"x": _X, "y": _Y},
        transformations=standard_transformations,
        evaluate=True,
    )
    if not isinstance(expr, sympy.Expr):
        raise ValueError("수식이 아님")
    return expr


def parse_answer(text: str) -> Fraction:
    """답 문자열(정수 또는 분자/분모) → 분수. 형식이 다르면 ValueError."""
    s = text.strip().replace(" ", "")
    if not _ANSWER.match(s):
        raise ValueError("정수 또는 분자/분모 꼴이 아님")
    value = Fraction(s)
    return value


def v2_reasons(cand: dict[str, Any], spec: Spec) -> list[str]:
    """후보 하나의 V2 탈락 사유(없으면 빈 목록). V1을 통과한 후보만 받는다.

    답 유형으로 가른다(단원 이름이 아니다): range는 `range_answer.range_reasons`(부등식을 x에 대해
    풀어 answer 구간과 동치 · 경계 정수 · 반직선 하나), pair는 아래 연립방정식 검사.
    """
    if spec.answer_type == "range":
        return range_answer.range_reasons(
            str(cand["inequality"]), str(cand["answer"]), spec.boundary_domain
        )
    if spec.answer_type == "expression":
        return v2_expression(cand, spec)
    if spec.answer_type == "number":
        return v2_number(cand, spec.number_domain)
    exprs: list[sympy.Expr] = []
    for i, text in enumerate(cand["equations"], start=1):
        foreign = sorted(set(_FOREIGN_LETTER.findall(str(text))))
        if foreign:
            return [f"식 {i}에 x·y 밖의 미지수 {foreign}"]
        try:
            expr = parse_equation(str(text))
        except (ValueError, SyntaxError, TypeError) as exc:
            return [f"식 {i}을 읽지 못함({type(exc).__name__})"]
        extra = sorted(str(s) for s in expr.free_symbols - {_X, _Y})
        if extra:
            return [f"식 {i}에 x·y 밖의 미지수 {extra}"]
        try:
            poly = sympy.Poly(expr, _X, _Y)
        except sympy.PolynomialError:
            return [f"식 {i}이 일차가 아님(분모·지수에 미지수)"]
        if poly.total_degree() > 1:
            return [f"식 {i}이 일차가 아님(차수 {poly.total_degree()})"]
        exprs.append(expr)
    if not any(_X in e.free_symbols for e in exprs) or not any(_Y in e.free_symbols for e in exprs):
        return ["두 식에 x와 y가 모두 나오지 않음"]
    solutions = sympy.solve(exprs, [_X, _Y], dict=True)
    if not solutions:
        return ["해가 없음"]
    if len(solutions) > 1 or set(solutions[0]) != {_X, _Y}:
        return ["해가 하나가 아님(무수히 많음)"]
    sol = solutions[0]
    max_den = int(spec.raw.get("solution_max_denominator", 5))
    values: list[Fraction] = []
    for sym in (_X, _Y):
        value = sympy.nsimplify(sol[sym])
        if not value.is_Rational:
            return [f"{sym}의 해가 유리수가 아님"]
        frac = Fraction(int(value.p), int(value.q))
        if frac.denominator > max_den:
            return [f"{sym}의 해 분모 {frac.denominator} > {max_den}"]
        values.append(frac)
    try:
        given = [parse_answer(str(a)) for a in cand["answer"]]
    except ValueError as exc:
        return [f"answer 형식({exc})"]
    if given != values:
        return [f"answer가 해와 다름(해 ({values[0]}, {values[1]}))"]
    return []


def v2_expression(cand: dict[str, Any], spec: Spec) -> list[str]:
    """식 답 V2(S72).

    정답 동치 `expand(식 - 답) == 0` · 정수 계수 다항식 · 정리된 형태(스펙 `answer_form`).

    규칙은 `expression_answer.expression_reasons`가 정본이다
    (range가 `range_answer`를 쓰는 것과 같다).
    """
    return expression_answer.expression_reasons(
        str(cand["expression"]), str(cand["answer"]), spec.answer_form
    )


def v2_number(
    cand: dict[str, Any], domain: str = number_answer.DOMAIN_POSITIVE_INTEGER
) -> list[str]:
    """수 답 V2(S72R · 해 영역 S76G).

    세는 계산 `calculation`의 값 == 자연수 `answer` · 연산이 하나 이상 · 자연수와 +·-·*만.
    `domain`이 `rational`이면 정수와 +·-·*·/만 쓴 계산의 정확한 값 == 정수·기약분수 `answer`.
    규칙은 `number_answer.number_reasons`가 정본이다
    (expression이 `expression_answer`를 쓰는 것과 같다).
    """
    return number_answer.number_reasons(str(cand["calculation"]), str(cand["answer"]), domain)


def v2_math(cands: Sequence[dict[str, Any]], spec: Spec) -> StageResult:
    """V2 — (통과 목록, 탈락 목록)."""
    passed: list[dict[str, Any]] = []
    rejects: list[Reject] = []
    for cand in cands:
        reasons = v2_reasons(cand, spec)
        if reasons:
            rejects.append(Reject(str(cand["cand_id"]), "v2", tuple(reasons)))
        else:
            passed.append(cand)
    return passed, rejects


# ── V3 저작권 ─────────────────────────────────────────────────────────────────


def char_ngrams(text: str, n: int = NGRAM) -> frozenset[str]:
    """공백을 뺀 문자 n-gram 집합."""
    s = re.sub(r"\s+", "", text)
    if len(s) < n:
        return frozenset({s}) if s else frozenset()
    return frozenset(s[i : i + n] for i in range(len(s) - n + 1))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    """자카드 유사도(둘 다 비면 0)."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def coefficient_key(equations: Sequence[str]) -> frozenset[tuple[int | str, ...]]:
    """두 식의 (x 계수, y 계수, 상수) 조합 — 부호만 맞춘다(첫 0 아닌 값이 양수).

    V2를 통과한 후보(두 식을 이미 읽었다)만 받는다. 못 읽으면 예외가 그대로 올라간다.
    """
    rows: set[tuple[int | str, ...]] = set()
    for text in equations:
        expr = sympy.expand(parse_equation(str(text)))
        coeffs = [expr.coeff(_X, 1), expr.coeff(_Y, 1), expr.subs({_X: 0, _Y: 0})]
        values = [sympy.nsimplify(c) for c in coeffs]
        sign = next((1 if v > 0 else -1 for v in values if v != 0), 1)
        rows.add(tuple(str(sign * v) for v in values))
    return frozenset(rows)


def combo_key(
    cand: dict[str, Any], answer_type: str, domain: str | None = None
) -> frozenset[tuple[int | str, ...]]:
    """후보의 계수·상수 조합 — pair는 두 식(`coefficient_key`), range는 부등식(부등호 방향 포함),
    expression은 (주 연산, 계산 결과), number는 (세기 규칙, 계산 값, 쓴 정수들).

    `domain`은 수 답의 해 영역(스펙 `number_domain` · S76G) — 없으면 자연수(S72R 그대로).
    다른 답 유형은 보지 않는다."""
    if answer_type == "range":
        return range_answer.coefficient_key(str(cand["inequality"]))
    if answer_type == "expression":
        return expression_answer.coefficient_key(str(cand["expression"]))
    if answer_type == "number":
        return number_answer.coefficient_key(
            str(cand["calculation"]), domain or number_answer.DOMAIN_POSITIVE_INTEGER
        )
    return coefficient_key(list(cand["equations"]))


def load_bank_texts(path: Path = INEQUALITY_BANK_PATH) -> list[tuple[str, str]]:
    """부등식 은행 (problem_id, 발문) — 없으면 빈 목록(보고에 '검사 못 함'으로 남는다)."""
    if not path.is_file():
        return []
    out: list[tuple[str, str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out.append((str(row.get("problem_id")), str(row.get("question_text") or "")))
    return out


def v3_copyright(
    cands: Sequence[dict[str, Any]],
    spec: Spec,
    bank: Sequence[tuple[str, str]] = (),
) -> StageResult:
    """V3 — (통과 목록, 탈락 목록). 짝 검사는 V3에 들어온 후보끼리만 본다."""
    reasons: dict[str, list[str]] = {str(c["cand_id"]): [] for c in cands}
    # ① forbidden 정규식
    for cand in cands:
        text = " ".join(str(cand.get(k) or "") for k in _TEXT_FIELDS)
        for line_no, label, pattern in FORBIDDEN_PATTERNS:
            found = pattern.search(text)
            if found:
                reasons[str(cand["cand_id"])].append(
                    f"forbidden {line_no}줄 {label}: {found.group(0)!r}"
                )
    # ② 상황문 4-gram 자카드 ≥ 0.6 → 둘 다(상대 ID)
    grams = {
        str(c["cand_id"]): char_ngrams(str(c.get("situation") or ""))
        for c in cands
        if str(c.get("situation") or "").strip()
    }
    ids = sorted(grams)
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            score = jaccard(grams[a], grams[b])
            if score >= SIMILARITY_THRESHOLD:
                reasons[a].append(f"상황문 유사 {b} (자카드 {score:.2f})")
                reasons[b].append(f"상황문 유사 {a} (자카드 {score:.2f})")
    # ③ 두 모델 사이 계수·상수 조합 완전 일치 → 둘 다
    keys = {str(c["cand_id"]): combo_key(c, spec.answer_type, spec.number_domain) for c in cands}
    by_model: dict[str, str] = {str(c["cand_id"]): str(c.get("gen_model")) for c in cands}
    for i, a in enumerate(ids_all := sorted(keys)):
        for b in ids_all[i + 1 :]:
            if by_model[a] == by_model[b] or keys[a] != keys[b]:
                continue
            reasons[a].append(f"두 모델 사이 계수·상수 일치 {b}")
            reasons[b].append(f"두 모델 사이 계수·상수 일치 {a}")
    # ④ (제안값) 부등식 은행 발문과의 유사도
    bank_grams = [(pid, char_ngrams(text)) for pid, text in bank if text.strip()]
    for cid, g in grams.items():
        for pid, bg in bank_grams:
            score = jaccard(g, bg)
            if score >= SIMILARITY_THRESHOLD:
                reasons[cid].append(f"부등식 은행 {pid}와 유사 (자카드 {score:.2f})")
                break
    passed = [c for c in cands if not reasons[str(c["cand_id"])]]
    rejects = [Reject(cid, "v3", tuple(rs)) for cid, rs in reasons.items() if rs]
    return passed, rejects


def duplicate_groups(
    cands: Sequence[dict[str, Any]], answer_type: str = "pair", domain: str | None = None
) -> list[list[str]]:
    """같은 계수·상수 조합을 가진 후보 묶음(정보 — 탈락 사유가 아니다 · S39가 고를 때 본다)."""
    groups: dict[frozenset[tuple[int | str, ...]], list[str]] = {}
    for cand in cands:
        key = combo_key(cand, answer_type, domain)
        groups.setdefault(key, []).append(str(cand["cand_id"]))
    return sorted((sorted(g) for g in groups.values() if len(g) > 1), key=lambda g: g[0])


# ── V4 검토기 ─────────────────────────────────────────────────────────────────

_REVIEW_SYSTEM_HEAD = (
    "너는 한국 중학교 2학년 수학 문항을 검토하는 검토자다. 문항을 고치거나 다시 쓰지 않는다.\n"
    "[검토할 후보] 하나를 아래 [루브릭] 다섯 항목으로 채점한다. 항목마다 점수는 0 또는 1\n"
    "확실히 충족할 때만 만점을 준다.\n"
    "학생에게는 stem만 보인다. equations·answer·misconception_ids·hint1은 출제자가 "
    "적은 내부 정보다.\n"
)
# 범위 답 머리 — 식 칸 이름만 다르다(equations → inequality)
_REVIEW_SYSTEM_HEAD_RANGE = _REVIEW_SYSTEM_HEAD.replace("equations·answer", "inequality·answer")
# 답 유형 → 검토 머리(식 칸 이름만 다르다 · S72 expression)
_REVIEW_HEAD_BY_TYPE: dict[str, str] = {
    "pair": _REVIEW_SYSTEM_HEAD,
    "range": _REVIEW_SYSTEM_HEAD_RANGE,
    "expression": _REVIEW_SYSTEM_HEAD.replace("equations·answer", "expression·answer"),
    "number": _REVIEW_SYSTEM_HEAD.replace("equations·answer", "calculation·answer"),
}


def build_review_prompt(spec: Spec, cand: dict[str, Any]) -> Prompt:
    """검토 프롬프트 — 고정 부분(루브릭·스펙 요약·오개념)을 예시 문항 검사한 뒤 후보를 붙인다."""
    head = _REVIEW_HEAD_BY_TYPE[spec.answer_type]
    lines = [head, "[루브릭]"]
    for key, name, rule in rubric_for(spec.answer_type, spec.number_domain):
        lines.append(f"- {key}({name}): {rule}")
    lines.append("")
    lines.append("[성취기준]")
    for std in spec.raw.get("standards") or []:
        # 코드와 문장을 다른 줄에 둔다(코드 속 숫자가 문장 숫자로 세이지 않게)
        lines.append(f"- code: {std.get('code')}")
        lines.append(f"  statement: {std.get('statement')}")
    lines.append("")
    lines.append("[난이도] 1 기본 · 2 표준 · 3 응용")
    lines.append("")
    lines.append("[연계 오개념]")
    for mis in usable_misconceptions(spec):
        lines.append(
            f"- {mis['mis_id']}: {mis['prompt_description']} / 틀린 답 규칙: "
            f"{mis['wrong_answer_rule']}"
        )
    lines.append("")
    lines.append("[출력 형식]")
    lines.append("JSON 객체 하나만 출력한다. 키는 " + ", ".join(RUBRIC_KEYS) + " 다섯 개와 note다.")
    lines.append("- 다섯 키의 값: 정수 0 또는 1")
    lines.append("- note: 만점을 주지 않은 항목이 있으면 그 까닭 한 문장(없으면 빈 문자열)")
    system = "\n".join(lines)
    assert_no_examples(system)  # 고정 부분에 예시 문항이 있으면 보내지 않는다(공통 규칙 6)
    shown = {
        k: cand.get(k)
        for k in (
            "stem",
            "situation",
            EXPR_FIELD[spec.answer_type],
            "answer",
            "difficulty",
            "misconception_ids",
            "hint1",
        )
    }
    user = "[검토할 후보]\n" + json.dumps(shown, ensure_ascii=False, indent=1)
    return Prompt(system=system, user=user)


_OBJECT = re.compile(r"\{.*\}", re.DOTALL)
_THINK = re.compile(r"<think>.*?(?:</think>|\Z)", re.DOTALL)


def parse_review(text: str) -> tuple[dict[str, int], str]:
    """검토기 응답 → (루브릭 점수, note). 키가 빠졌거나 0/1이 아니면 ReviewError."""
    body = _THINK.sub("", text)
    found = _OBJECT.search(body)
    if not found:
        raise ReviewError("JSON 객체가 없음")
    try:
        data: Any = json.loads(found.group(0))
    except json.JSONDecodeError as exc:
        raise ReviewError(f"JSON으로 읽지 못함({type(exc).__name__})") from exc
    if not isinstance(data, dict):
        raise ReviewError("JSON 객체가 아님")
    scores: dict[str, int] = {}
    for key in RUBRIC_KEYS:
        value = data.get(key)
        if isinstance(value, bool):
            value = int(value)
        if value not in (0, 1):
            raise ReviewError(f"{key} 점수가 0/1이 아님({value!r})")
        scores[key] = int(value)
    return scores, str(data.get("note") or "")


@dataclass
class SeatStats:
    """검토 좌석 하나의 숫자."""

    seat: str
    model: str
    calls: int = 0
    errors: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tokens_unknown_calls: int = 0
    elapsed_s: float = 0.0
    error_kinds: Counter[str] = field(default_factory=Counter)

    def as_dict(self) -> dict[str, Any]:
        """보고용."""
        return {
            "seat": self.seat,
            "model": self.model,
            "calls": self.calls,
            "errors": self.errors,
            "error_kinds": dict(self.error_kinds),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "tokens_unknown_calls": self.tokens_unknown_calls,
            "elapsed_s": round(self.elapsed_s, 1),
        }


@dataclass
class Reviewer:
    """검토 좌석 하나 — 호출 함수와 기록."""

    seat: str
    model: str
    call: CallFn
    stats: SeatStats


def resolve_review_seat(seat: str) -> str:
    """검토 좌석(A·B) → 모델 좌석 값(환경변수 우선 · 없으면 MODELS.md 기본값)."""
    if seat not in REVIEW_SEAT_ENV:
        raise ValueError(f"검토 좌석은 A 또는 B다(받은 값 {seat!r})")
    return os.environ.get(REVIEW_SEAT_ENV[seat]) or DEFAULT_REVIEW_SEATS[seat]


def _review_routing(*, local: bool) -> RoutingRequest:
    """검토 호출 라우팅 — 클라우드는 cloud_high(어려움 등급 killer), 로컬은 예산 0."""
    return RoutingRequest(
        task_type="review",
        difficulty="medium" if local else "killer",
        requires_reasoning=True,
        student_subscription="premium",
        budget_krw=0.0 if local else 10_000.0,
        data_licenses=(LicenseType.WHYMATH_GENERATED,),
    )


def _tier(decision: Any) -> str:
    return str(getattr(decision.cost_tier, "value", decision.cost_tier))


def cloud_review_call() -> tuple[CallFn, str]:
    """클라우드 검토 좌석(cloud_high) — 라우터 결정이 cloud_high가 아니면 멈춘다."""
    decision = Router().route(_review_routing(local=False))
    if _tier(decision) != "cloud_high":
        raise RuntimeError(
            f"라우터가 검토 요청을 cloud_high가 아닌 {decision.cost_tier}로 결정했다"
        )
    provider = build_cloud_provider()
    model_id = get_settings().openrouter_model_high

    async def _call(prompt: Prompt) -> CallResult:
        guard_cloud_jurisdiction(provider, decision)  # 보내기 직전 관할 판정
        result = await provider.generate(prompt.user, prompt.system, decision)
        usage = result.usage
        return CallResult(
            text=result.text,
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
            model_id=model_id,
            served_model=usage.served_model if usage else None,
        )

    return _call, model_id


def local_review_call(model_tag: str) -> tuple[CallFn, str]:
    """로컬 검토 좌석 — 라우터 결정이 local이 아니면 멈춘다."""
    decision = Router().route(_review_routing(local=True))
    if _tier(decision) != "local":
        raise RuntimeError(f"라우터가 로컬 검토 요청을 {decision.cost_tier}로 결정했다")
    think: bool | None = None
    if disables_thinking(model_tag):
        if not client_supports_think():
            raise RuntimeError("ollama 파이썬 클라이언트가 think 인자를 모른다")
        think = False
    provider = FixedModelOllamaProvider(
        model_tag, timeout=LLM_TIMEOUT_S, num_predict=LOCAL_NUM_PREDICT, think=think
    )

    async def _call(prompt: Prompt) -> CallResult:
        result = await provider.generate(prompt.user, prompt.system, decision)
        usage = result.usage
        return CallResult(
            text=result.text,
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
            model_id=model_tag,
            served_model=usage.served_model if usage else None,
        )

    return _call, model_tag


FAKE_PATTERNS: tuple[int, ...] = (5, 3, 2)  # 가짜 검토기 점수 배분(지시문 할 일 5)


def fake_scores(cand_id: str, seat: str) -> dict[str, int]:
    """가짜 검토 점수 — sha256(cand_id|seat)로 5/5·3/5·2/5 중 하나(결정론)."""
    digest = int(hashlib.sha256(f"{cand_id}|{seat}".encode()).hexdigest(), 16)
    total = FAKE_PATTERNS[digest % len(FAKE_PATTERNS)]
    return {key: (1 if i < total else 0) for i, key in enumerate(RUBRIC_KEYS)}


def fake_review_call(seat: str) -> tuple[CallFn, str]:
    """가짜 검토 좌석 — 프롬프트 속 후보 ID 대신 stem 해시를 쓰지 않고 cand_id 해시로 답한다."""
    pattern = re.compile(r'"cand_id_for_fake": "([^"]+)"')

    async def _call(prompt: Prompt) -> CallResult:
        found = pattern.search(prompt.user)
        cid = found.group(1) if found else prompt.hash
        scores = fake_scores(cid, seat)
        return CallResult(
            text=json.dumps({**scores, "note": ""}, ensure_ascii=False),
            input_tokens=0,
            output_tokens=0,
            model_id=f"fake-review-{seat}",
        )

    return _call, f"fake-review-{seat}"


def make_reviewer(seat: str) -> Reviewer:
    """좌석 → 검토기(가짜 모드면 고정 대본)."""
    if os.environ.get("GOLDEN_FAKE_LLM") == "1":
        call, model = fake_review_call(seat)
    else:
        value = resolve_review_seat(seat)
        if value in CLOUD_REVIEW_SEATS:
            call, model = cloud_review_call()
        else:
            call, model = local_review_call(value)
    return Reviewer(seat=seat, model=model, call=call, stats=SeatStats(seat=seat, model=model))


async def _call_with_retry(call: CallFn, prompt: Prompt) -> CallResult:
    """제한 시간 60초 · 재시도 1회. 마지막 실패는 그대로 올린다."""
    last: BaseException | None = None
    for attempt in range(LLM_RETRIES + 1):
        try:
            return await asyncio.wait_for(call(prompt), timeout=LLM_TIMEOUT_S)
        except _CALL_ERRORS as exc:  # 타입명은 경고와 검토 기록에 남는다
            last = exc
            logger.warning("golden 검토기 호출 실패(%d회째): %s", attempt + 1, type(exc).__name__)
    assert last is not None
    raise last


async def v4_review(
    cand: dict[str, Any],
    reviewer_seat: Reviewer,
    spec: Spec,
    log: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, int]:
    """검토기 하나가 후보 하나를 채점한다 → 루브릭 5항목 0/1. 실패는 ReviewError(사유 포함)."""
    stats = reviewer_seat.stats
    prompt = build_review_prompt(spec, cand)
    if os.environ.get("GOLDEN_FAKE_LLM") == "1":
        # 가짜 대본이 후보를 알아볼 수 있게 ID를 붙인다(실제 호출에는 붙지 않는다)
        prompt = Prompt(
            system=prompt.system,
            user=prompt.user
            + "\n"
            + json.dumps({"cand_id_for_fake": cand["cand_id"]}, ensure_ascii=False),
        )
    started = time.monotonic()
    stats.calls += 1
    entry: dict[str, Any] = {
        "cand_id": cand["cand_id"],
        "seat": reviewer_seat.seat,
        "model": reviewer_seat.model,
        "prompt_hash": prompt.hash,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    try:
        result = await _call_with_retry(reviewer_seat.call, prompt)
    except _CALL_ERRORS as exc:
        stats.errors += 1
        stats.error_kinds[f"호출 실패 — {type(exc).__name__}"] += 1
        stats.elapsed_s += time.monotonic() - started
        entry.update({"error": f"호출 실패 — {type(exc).__name__}"})
        if log:
            log(entry)
        raise ReviewError(f"호출 실패 — {type(exc).__name__}") from exc
    stats.elapsed_s += time.monotonic() - started
    if result.input_tokens is None or result.output_tokens is None:
        stats.tokens_unknown_calls += 1
    stats.input_tokens += result.input_tokens or 0
    stats.output_tokens += result.output_tokens or 0
    entry.update(
        {
            "served_model": result.served_model,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
        }
    )
    try:
        scores, note = parse_review(result.text)
    except ReviewError as exc:
        stats.errors += 1
        stats.error_kinds["응답 읽기 실패"] += 1
        entry.update({"error": f"응답 읽기 실패 — {exc}", "raw_head": result.text[:300]})
        if log:
            log(entry)
        raise ReviewError(f"응답 읽기 실패 — {exc}") from exc
    entry.update({"scores": scores, "note": note})
    if log:
        log(entry)
    return scores


def classify(scores_a: dict[str, int] | None, scores_b: dict[str, int] | None) -> str:
    """두 검토 점수 → consensus·disagree·reject. 한쪽이라도 없으면 disagree(사람이 본다)."""
    if scores_a is None or scores_b is None:
        return "disagree"
    total_a, total_b = sum(scores_a.values()), sum(scores_b.values())
    if total_a == CONSENSUS_SCORE and total_b == CONSENSUS_SCORE:
        return "consensus"
    if total_a <= REJECT_MAX_SCORE and total_b <= REJECT_MAX_SCORE:
        return "reject"
    return "disagree"


# ── 전체 실행 ─────────────────────────────────────────────────────────────────


@dataclass
class VerifyResult:
    """검증 1회의 결과(보고·검토 대기열의 재료)."""

    candidates: list[dict[str, Any]]
    rejects: list[Reject]
    reviewed: dict[str, dict[str, Any]]  # cand_id → {"A": scores|None, "B": ..., "bucket": ...}
    seat_stats: list[SeatStats]
    stopped_after: str
    duplicates: list[list[str]]
    bank_checked: int
    started_at: str
    finished_at: str = ""
    answer_type: str = "pair"  # 검토 대기열의 식 칸 · 보고의 부등호 분포(range)


async def run_verify(
    cands: Sequence[dict[str, Any]],
    spec: Spec,
    *,
    reviewers: Sequence[Reviewer] | None = None,
    bank: Sequence[tuple[str, str]] = (),
    stop_after: str = "v4",
    log: Callable[[dict[str, Any]], None] | None = None,
) -> VerifyResult:
    """V1 → V2 → V3 → V4. 앞에서 탈락한 후보는 뒤를 돌리지 않는다."""
    started = datetime.now(UTC).isoformat(timespec="seconds")
    rejects: list[Reject] = []
    p1, r1 = v1_schema(cands, spec)
    p2, r2 = v2_math(p1, spec)
    p3, r3 = v3_copyright(p2, spec, bank)
    rejects += r1 + r2 + r3
    reviewed: dict[str, dict[str, Any]] = {}
    stats: list[SeatStats] = []
    if stop_after == "v4":
        if reviewers is None:
            reviewers = [make_reviewer("A"), make_reviewer("B")]
        if len({r.model for r in reviewers}) != len(reviewers):
            raise ValueError("검토기 둘이 같은 모델이다")
        gen_models = {str(c.get("gen_model")) for c in cands}
        if any(r.model in gen_models for r in reviewers):
            raise ValueError("검토기에 생성기 모델을 쓰지 않는다(하지 말 것)")
        stats = [r.stats for r in reviewers]
        for cand in p3:
            outcomes = await asyncio.gather(
                *(v4_review(cand, r, spec, log) for r in reviewers), return_exceptions=True
            )
            scores: dict[str, Any] = {}
            for r, out in zip(reviewers, outcomes, strict=True):
                if isinstance(out, ReviewError):
                    scores[r.seat] = None
                    scores[f"{r.seat}_error"] = str(out)
                elif isinstance(out, BaseException):
                    raise out  # 검토 실패가 아닌 예외는 삼키지 않는다
                else:
                    scores[r.seat] = out
            bucket = classify(scores.get("A"), scores.get("B"))
            scores["bucket"] = bucket
            reviewed[str(cand["cand_id"])] = scores
    return VerifyResult(
        candidates=list(cands),
        rejects=rejects,
        reviewed=reviewed,
        seat_stats=stats,
        stopped_after=stop_after,
        duplicates=duplicate_groups(p3, spec.answer_type, spec.number_domain),
        bank_checked=len(bank),
        started_at=started,
        finished_at=datetime.now(UTC).isoformat(timespec="seconds"),
        answer_type=spec.answer_type,
    )


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def build_report(res: VerifyResult, spec: Spec) -> dict[str, Any]:
    """verify_report.json(공유 계약 키 + 보조 칸)."""
    total = len(res.candidates)
    stage_fail = Counter(r.stage for r in res.rejects)
    reached_v4 = total - sum(stage_fail[s] for s in ("v1", "v2", "v3"))
    buckets = Counter(v["bucket"] for v in res.reviewed.values())
    consensus, disagree, reject = buckets["consensus"], buckets["disagree"], buckets["reject"]
    by_id = {str(c["cand_id"]): c for c in res.candidates}
    by_difficulty: dict[str, dict[str, int]] = {}
    for bucket in ("consensus", "disagree"):
        counts = Counter(
            str(by_id[cid].get("difficulty"))
            for cid, v in res.reviewed.items()
            if v["bucket"] == bucket
        )
        by_difficulty[bucket] = {str(k): counts.get(str(k), 0) for k in sorted(spec.difficulty)}
    by_seat: dict[str, dict[str, int]] = {}
    for cand in res.candidates:
        seat = str(cand.get("seat"))
        row = by_seat.setdefault(
            seat,
            {
                "candidates": 0,
                "v1": 0,
                "v2": 0,
                "v3": 0,
                "consensus": 0,
                "disagree": 0,
                "reject": 0,
            },
        )
        row["candidates"] += 1
    for rej in res.rejects:
        by_seat[str(by_id[rej.cand_id].get("seat"))][rej.stage] += 1
    for cid, v in res.reviewed.items():
        by_seat[str(by_id[cid].get("seat"))][v["bucket"]] += 1
    # 검토기마다 생성 좌석별 만점(5/5) 비율 — 같은 계열을 덜 의심하는지(MODELS.md)
    reviewer_full: dict[str, dict[str, Any]] = {}
    for st in res.seat_stats:
        per: dict[str, Any] = {}
        for gen_seat in sorted(by_seat):
            got = [
                v[st.seat]
                for cid, v in res.reviewed.items()
                if str(by_id[cid].get("seat")) == gen_seat and v.get(st.seat) is not None
            ]
            full = sum(1 for s in got if sum(s.values()) == CONSENSUS_SCORE)
            per[gen_seat] = {"scored": len(got), "full": full, "rate": _rate(full, len(got))}
        reviewer_full[st.seat] = per
    fill = {
        str(level): {"target": need, "consensus": by_difficulty["consensus"].get(str(level), 0)}
        for level, need in sorted(spec.difficulty.items())
    }
    most = stage_fail.most_common(1)[0][0] if stage_fail else None
    signs = answer_sign_report(res, spec) if spec.answer_type == "range" else None
    shapes = expression_shape_report(res, spec) if spec.answer_type == "expression" else None
    number_shapes = number_shape_report(res, spec) if spec.answer_type == "number" else None
    if res.stopped_after == "v4" and reject > max(stage_fail.values(), default=0):
        most = "v4"
    v4_done = res.stopped_after == "v4"
    return {
        "spec_version": spec.version,
        "spec_hash": spec.hash,
        "candidates": total,
        "v1_fail": stage_fail["v1"],
        "v2_fail": stage_fail["v2"],
        "v3_fail": stage_fail["v3"],
        "reached_v4": reached_v4,
        "v4": {"consensus": consensus, "disagree": disagree, "reject": reject} if v4_done else None,
        "yield": _rate(min(consensus, TARGET_COUNT), total) if v4_done else None,
        "yield_max": _rate(min(consensus + disagree, TARGET_COUNT), total) if v4_done else None,
        "auto_pass_rate": _rate(consensus, reached_v4) if v4_done else None,
        "disagree_rate": _rate(disagree, reached_v4) if v4_done else None,
        "most_failed_stage": most,
        "tokens": {st.seat: st.as_dict() for st in res.seat_stats},
        "cost_usd": None,  # cloud_high 단가 미등재(router 단가표) — 토큰만 기록한다
        "by_difficulty": by_difficulty,
        "difficulty_fill": fill,
        "by_seat": by_seat,
        "reviewer_full_rate_by_gen_seat": reviewer_full,
        "duplicates_reaching_v4": res.duplicates,
        "inequality_bank_checked": res.bank_checked,
        **({"answer_signs": signs} if signs is not None else {}),
        **({"expression_shapes": shapes} if shapes is not None else {}),
        **({"number_shapes": number_shapes} if number_shapes is not None else {}),
        "stopped_after": res.stopped_after,
        "started_at": res.started_at,
        "finished_at": res.finished_at,
        "rejects": [
            {"cand_id": r.cand_id, "stage": r.stage, "reasons": list(r.reasons)}
            for r in sorted(res.rejects, key=lambda r: r.cand_id)
        ],
        "reviewed": {cid: res.reviewed[cid] for cid in sorted(res.reviewed)},
    }


def answer_sign_report(res: VerifyResult, spec: Spec) -> dict[str, Any]:
    """정답 부등호 분포(range) — V2 통과 후보·합의 통과·합의+불일치를 스펙 목표와 나란히 센다.

    라벨은 부등식을 풀어 계산한다(후보의 answer 글이 아니다 · 후보를 고치지 않는다).
    """
    failed_early = {r.cand_id for r in res.rejects if r.stage in ("v1", "v2")}
    labels: dict[str, str | None] = {
        str(c["cand_id"]): range_answer.answer_sign(str(c.get("inequality")))
        for c in res.candidates
        if str(c["cand_id"]) not in failed_early
    }

    def _count(ids: Sequence[str]) -> dict[str, int]:
        counts = Counter(labels[cid] for cid in ids if labels.get(cid))
        return {sign: counts.get(sign, 0) for sign in range_answer.SIGN_LABELS}

    consensus = [cid for cid, v in res.reviewed.items() if v["bucket"] == "consensus"]
    either = [cid for cid, v in res.reviewed.items() if v["bucket"] in ("consensus", "disagree")]
    target = spec.inequality_signs
    return {
        "target": (
            None if target is None else {s: target.get(s, 0) for s in range_answer.SIGN_LABELS}
        ),
        "passed_v2": _count(sorted(labels)),
        "consensus": _count(consensus),
        "consensus_or_disagree": _count(either),
    }


def expression_shape_report(res: VerifyResult, spec: Spec) -> dict[str, Any]:
    """식 답(S72) 분포 — 주 연산(`×`·`÷`)과 쓴 문자를 V2 통과·합의 통과·합의+불일치로 센다.

    주 연산 목표는 스펙 `operations`(키에 `÷`가 든 줄이 나눗셈)와 나란히 적는다
    (기록만 · 강제 안 함).
    쓴 문자 분포는 다음 작업(S73 드라이런 · 채점기가 읽는 문자)이 볼 사실이다.
    """
    failed_early = {r.cand_id for r in res.rejects if r.stage in ("v1", "v2")}
    exprs = {
        str(c["cand_id"]): str(c.get("expression"))
        for c in res.candidates
        if str(c["cand_id"]) not in failed_early
    }

    def _ops(ids: Sequence[str]) -> dict[str, int]:
        counts = Counter(expression_answer.op_label(exprs[cid]) for cid in ids if cid in exprs)
        return {
            op: counts.get(op, 0)
            for op in (expression_answer.OP_MULTIPLY, expression_answer.OP_DIVIDE)
        }

    def _letters(ids: Sequence[str]) -> dict[str, int]:
        counts = Counter(expression_answer.letters_label(exprs[cid]) for cid in ids if cid in exprs)
        return dict(sorted(counts.items()))

    consensus = [cid for cid, v in res.reviewed.items() if v["bucket"] == "consensus"]
    either = [cid for cid, v in res.reviewed.items() if v["bucket"] in ("consensus", "disagree")]
    target = spec.operations
    target_ops: dict[str, int] | None = None
    if target is not None:
        div = sum(n for key, n in target.items() if expression_answer.OP_DIVIDE in key)
        target_ops = {
            expression_answer.OP_MULTIPLY: sum(target.values()) - div,
            expression_answer.OP_DIVIDE: div,
        }
    return {
        "operations_target": target_ops,
        "operations_passed_v2": _ops(sorted(exprs)),
        "operations_consensus": _ops(consensus),
        "operations_consensus_or_disagree": _ops(either),
        "letters_passed_v2": _letters(sorted(exprs)),
        "letters_consensus_or_disagree": _letters(either),
    }


def _counting_rule_target(spec: Spec) -> dict[str, int] | None:
    """스펙 설명 키 `counting_rules`(검사하지 않는 키)를 세기 규칙 라벨로 묶는다 — 기록용.

    키에 「함께」가 있으면 함께, 아니면 「곱」이 있으면 곱, 그 밖은 합. 모양이 표가 아니면 None.
    """
    raw = spec.raw.get("counting_rules")
    if not isinstance(raw, dict) or not raw:
        return None
    out = {label: 0 for label in number_answer.OP_LABELS}
    for key, n in raw.items():
        text = str(key)
        if number_answer.OP_BOTH in text:
            label = number_answer.OP_BOTH
        elif number_answer.OP_PRODUCT in text:
            label = number_answer.OP_PRODUCT
        else:
            label = number_answer.OP_SUM
        out[label] += int(n)
    return out


def number_shape_report(res: VerifyResult, spec: Spec) -> dict[str, Any]:
    """수 답(S72R) 분포 — 세기 규칙(합·곱·함께)을 V2 통과·합의 통과·합의+불일치로 센다.

    목표는 스펙 설명 키 `counting_rules`를 묶어 나란히 적는다(기록만 · 강제 안 함).
    유리수 해 영역(S76G)은 칸이 연산 종류(덧셈·뺄셈 · 곱셈·나눗셈 · 섞어서)다.
    """
    domain = spec.number_domain
    labels = number_answer.op_labels(domain)
    failed_early = {r.cand_id for r in res.rejects if r.stage in ("v1", "v2")}
    calcs = {
        str(c["cand_id"]): str(c.get("calculation"))
        for c in res.candidates
        if str(c["cand_id"]) not in failed_early
    }

    def _rules(ids: Sequence[str]) -> dict[str, int]:
        counts = Counter(number_answer.op_label(calcs[cid], domain) for cid in ids if cid in calcs)
        return {label: counts.get(label, 0) for label in labels}

    consensus = [cid for cid, v in res.reviewed.items() if v["bucket"] == "consensus"]
    either = [cid for cid, v in res.reviewed.items() if v["bucket"] in ("consensus", "disagree")]
    return {
        "rules_target": _counting_rule_target(spec),
        "rules_passed_v2": _rules(sorted(calcs)),
        "rules_consensus": _rules(consensus),
        "rules_consensus_or_disagree": _rules(either),
    }


def build_review_queue(res: VerifyResult) -> str:
    """review_queue.md — 불일치 문항만 · 전문 + 두 검토기 채점표 · 어긋난 항목만 굵게."""
    by_id = {str(c["cand_id"]): c for c in res.candidates}
    disagree = sorted(cid for cid, v in res.reviewed.items() if v["bucket"] == "disagree")
    lines = [
        "# 검토 대기열 — V4 불일치 문항(S38 → S39)",
        "",
        f"> 불일치 {len(disagree)}개. 검토기 A·B가 루브릭 5항목을 0/1로 매겼고, 둘이 어긋난 항목만 "
        "굵게 적었다. 이 파일에는 불일치 문항만 있다(합의 통과·탈락은 `verify_report.json`).",
        "",
    ]
    for cid in disagree:
        cand = by_id[cid]
        v = res.reviewed[cid]
        lines += [
            f"## {cid}",
            "",
            f"- 생성 모델: `{cand.get('gen_model')}` · 난이도 {cand.get('difficulty')} · "
            f"오개념 {', '.join(str(m) for m in cand.get('misconception_ids') or [])}",
            f"- 본문: {cand.get('stem')}",
            f"- 상황문: {cand.get('situation') or '(없음)'}",
            f"- 식: `{cand.get(EXPR_FIELD.get(res.answer_type, 'equations'))}` · "
            f"답: `{cand.get('answer')}`",
            f"- 힌트: {cand.get('hint1')}",
            "",
            "| 항목 | 검토 A | 검토 B |",
            "| --- | ---: | ---: |",
        ]
        sa, sb = v.get("A"), v.get("B")
        for key, name, _ in RUBRIC:
            a = "-" if sa is None else str(sa[key])
            b = "-" if sb is None else str(sb[key])
            label = f"{name}(`{key}`)"
            if a != b:
                label, a, b = f"**{label}**", f"**{a}**", f"**{b}**"
            lines.append(f"| {label} | {a} | {b} |")
        total_a = "-" if sa is None else str(sum(sa.values()))
        total_b = "-" if sb is None else str(sum(sb.values()))
        lines.append(f"| 합계 | {total_a} | {total_b} |")
        for seat in ("A", "B"):
            if v.get(f"{seat}_error"):
                lines.append(f"\n- 검토 {seat} 실패: {v[f'{seat}_error']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def load_candidates(path: Path) -> list[dict[str, Any]]:
    """candidates.jsonl → 후보 목록."""
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _summary_line(report: dict[str, Any]) -> str:
    """한 줄 요약(런북이 클립보드로 옮긴다 · 문항 문장은 없다)."""
    v4 = report["v4"] or {}
    toks = " ".join(
        f"tok_{s}={t['input_tokens']}/{t['output_tokens']} err_{s}={t['errors']}"
        for s, t in report["tokens"].items()
    )
    return (
        f"VERIFY_DONE candidates={report['candidates']} v1_fail={report['v1_fail']} "
        f"v2_fail={report['v2_fail']} v3_fail={report['v3_fail']} "
        f"reached_v4={report['reached_v4']} "
        f"consensus={v4.get('consensus')} disagree={v4.get('disagree')} reject={v4.get('reject')} "
        f"yield={report['yield']} auto_pass={report['auto_pass_rate']} "
        f"disagree_rate={report['disagree_rate']} {toks} stopped_after={report['stopped_after']}"
    ).strip()


def main(argv: Sequence[str] | None = None) -> int:
    """CLI — `python -m golden.content.verify --out-dir <폴더>`."""
    parser = argparse.ArgumentParser(description="S38 검증기 4단")
    parser.add_argument("--candidates", type=Path, default=CANDIDATES_PATH)
    parser.add_argument("--spec", type=Path, default=SPEC_PATH)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--stop-after", choices=("v3", "v4"), default="v4")
    parser.add_argument("--no-bank", action="store_true", help="부등식 은행 유사도 검사를 건너뛴다")
    parser.add_argument("--force", action="store_true", help="이미 있는 보고 파일을 덮어쓴다")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    out_dir: Path = args.out_dir
    report_path = out_dir / "verify_report.json"
    queue_path = out_dir / "review_queue.md"
    log_path = out_dir / "review_log.jsonl"
    existing = [p for p in (report_path, queue_path, log_path) if p.exists()]
    if existing and not args.force:
        print(f"VERIFY_REFUSED 이미 있다(덮어쓰지 않는다): {[str(p) for p in existing]}")
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.force and log_path.exists():
        log_path.unlink()

    spec = load_spec(args.spec)
    cands = load_candidates(args.candidates)
    bank_path = spec.similarity_reference or INEQUALITY_BANK_PATH
    if not args.no_bank and spec.similarity_reference is not None and not bank_path.is_file():
        # 스펙이 대조군을 적었는데 없으면 0건 검사로 넘어가지 않고 멈춘다(빈 스캔은 통과가 아니다)
        print(f"VERIFY_REFUSED 스펙의 similarity_reference가 없다: {bank_path}")
        return 2
    bank = [] if args.no_bank else load_bank_texts(bank_path)

    def _log(entry: dict[str, Any]) -> None:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            fh.flush()

    res = asyncio.run(run_verify(cands, spec, bank=bank, stop_after=args.stop_after, log=_log))
    report = build_report(res, spec)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    if res.stopped_after == "v4":
        queue_path.write_text(build_review_queue(res), encoding="utf-8")
    print(_summary_line(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
