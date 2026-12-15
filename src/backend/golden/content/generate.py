"""생성기 — 모델 좌석 하나가 같은 스펙에서 문항 후보 N개를 낸다(S37 · 인용 F-Q2).

[무엇을 지키나 · 지시문 S37 할 일 1~4]
- 프롬프트는 **스펙을 그대로 넣고 출력 형식만 지정**한다. 예시 문항은 넣지 않는다
  (`assert_no_examples`가 보내기 직전에 검사한다 — 걸리면 LLM을 부르지 않는다).
- `forbidden` 5줄과 `style`은 스펙 안에 그대로 들어간다.
- 연계 오개념은 `mis_id`·`prompt_description`·`wrong_answer_rule`만 넣는다.
  DB 원문 `distractor_rule`·`student_wrong_thinking`에는 식이 들어 있어 예시 문항 역할을
  할 수 있으므로 넣지 않는다(S36 보고 "다음 작업이 알아야 할 것").
- LLM 호출은 클라우드 좌석이면 라우터 + `golden.llm.factory.build_cloud_provider()`
  (관할 게이트 포함), 로컬 좌석이면 `golden.sim.ollama_client.FixedModelOllamaProvider`
  경유다(공통 규칙 9). 호출마다 제한 시간 60초 · 재시도 1회.
  실패는 삼키지 않고 예외 타입명을 버림 기록에 남긴다.
- 응답을 JSON으로 읽지 못하면 그 묶음 전체를 버리고 사유를 버림 기록에 남긴다.
  JSON 객체로 읽힌 항목은 필드가 빠졌거나 모양이 틀려도 **그대로 후보로 적는다**
  — 고르는 것은 V1~V4의 일이다(하지 말 것).
- 후보는 한 줄씩 즉시 flush한다(중간에 멈춰도 쓴 만큼 남는다).
- `GOLDEN_FAKE_LLM=1`이면 결정론 생성기가 낸다 — 파이프라인 시험용이지 문항 후보가 아니다
  (`generation_method="fake"`).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import inspect
import json
import logging
import math
import os
import random
import re
import sys
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import httpx
import sympy
import yaml
from ollama import AsyncClient
from ollama import ResponseError as OllamaResponseError

from golden.content.spec import (
    DEFAULT_CONTENT_DIR,
    REPO_ROOT,
    SPEC_PATH,
    Spec,
    load_spec,
    subset_spec,
)
from golden.core.loader import units_dir
from golden.llm.factory import build_cloud_provider
from golden.llm.gate import guard_cloud_jurisdiction
from golden.sim.ollama_client import FixedModelOllamaProvider
from whymath_backend.config import get_settings
from whymath_backend.l3.models import RoutingRequest
from whymath_backend.l3.router import Router
from whymath_backend.schema.enums import LicenseType

logger = logging.getLogger(__name__)

# 좌석 이름 → 환경변수 · 기본 좌석(golden/content/MODELS.md · S37에서 생성 B·검토 B를 맞바꿈)
SEAT_ENV: dict[str, str] = {"A": "GOLDEN_GEN_MODEL_A", "B": "GOLDEN_GEN_MODEL_B"}
# 좌석 B는 S37 진단(2026-11-30 · 런북 블록 P) 뒤 바꿈 — 처음 값 qwen3:30b-a3b는
# 생각 전용 판이라 think=False를 무시했다(보고 8절)
DEFAULT_SEATS: dict[str, str] = {"A": "cloud_mid", "B": "qwen3-coder:30b"}
# 클라우드 좌석 이름(그 밖의 값은 로컬 Ollama 모델 태그로 읽는다)
CLOUD_SEATS: frozenset[str] = frozenset({"cloud_mid"})

LLM_TIMEOUT_S = 60.0  # 호출 1회 제한 시간(지시문 할 일 2)
LLM_RETRIES = 1  # 실패하면 한 번 더
BATCH_SIZE = 5  # 한 번 부를 때 요청하는 후보 수(클라우드·가짜)
# 로컬 좌석은 한 번에 3개 — 30b 로컬 모델이 후보 5개 JSON을 60초 안에 다 쓰지 못할 수 있다
LOCAL_BATCH_SIZE = 3
MAX_EXTRA_CALLS = 2  # 버린 묶음이 있으면 더 부르는 상한(낸 만큼만 기록 — "막히면")
# 로컬 모델 출력 길이 상한. S37 1차 실행(2026-11-30)에서 4096이던 상한이 60초 제한보다 길었다 —
# Phaiakes9의 qwen3:30b-a3b 실측 58~71 토큰/초(docs/ops/amd395_local_llm_performance.md)로
# 4096토큰은 58~70초다. 2048이면 29~35초에 끝나므로, 출력이 길어져도 시간 초과 대신 잘린 응답이
# 남아 버림 기록(raw_head)에서 원인을 볼 수 있다. 후보 3개 JSON은 약 1,000토큰이다.
LOCAL_NUM_PREDICT = 2048
# Qwen3 계열은 기본으로 답하기 전에 생각 글을 길게 쓴다. S37 2차 실행(2026-11-30)에서 확인했다 —
# 프롬프트 앞의 `/no_think`를 붙였는데도 17묶음 모두 출력 2048토큰을 생각 글로 다 쓰고 답 칸
# (`response`)이 비었다(Ollama가 생각 글을 `thinking` 칸으로 따로 나눈다). 그래서 프롬프트 신호가
# 아니라 ollama API의 `think=False`로 끈다. 이 인자는 ollama 파이썬 클라이언트 0.5부터 있다 —
# 저장소 고정판은 0.6.3(`infra/ci/constraints-py312.txt`)이고, 모르는 판이면 부르기 전에 멈춘다.
# 호출 실패(시간 초과·연결 오류)가 연달아 이만큼 나면 멈춘다 — S37 1차 실행은 13묶음 26분을
# 아무것도 못 쓰고 태웠다. 멈춘 사실은 요약 줄과 버림 기록에 남는다(조용히 끝내지 않는다).
CONSECUTIVE_CALL_FAIL_LIMIT = 3

# 기본 스펙(연립) 단원의 후보·버림 기록 — 단원 폴더 안(S74에 content/ 바로 아래에서 옮김)
CANDIDATES_PATH = DEFAULT_CONTENT_DIR / "candidates.jsonl"
REJECTS_PATH = DEFAULT_CONTENT_DIR / "generate_rejects.jsonl"
# 재생성(S48) — 확정 문항 파일(대상 자리의 난이도·오개념 슬롯을 읽는 곳)과 회차 폴더의 경로 규칙.
# S68R1: 모든 단원이 같은 규칙 하나다 — 확정 문항은 단원 폴더(`units/<unit>/problems.json` · core
# 로더의 `units_dir()`), 회차 폴더는 `golden/content/<unit>/regen/r<회차>`. 연립만 2단계 경로
# (`golden/data/problems_sys_eq.json` · `golden/content/regen/`)를 쓰던 단원 비교 분기를 지웠고,
# 2단계 r1 기록 폴더는 `golden/content/sys_eq/regen/r1`로 옮겼다(내용 그대로 · git mv).
# 확정 문항 파일 이름(Subject Contract 필수 파일 · `golden.core.contract.REQUIRED_FILES`)
UNIT_PROBLEMS_FILE = "problems.json"
# 재생성 좌석당 후보 수 = 자리 수 × 이 비율(올림) — 1회차와 같은 비율(좌석당 45개 ÷ 30자리 = 1.5)
REGEN_PER_SEAT_RATIO = (45, 30)

# 해가 하나뿐인 문항에서 디스트랙터가 될 수 없는 오개념(S36 · wrong_answer_rule에 이렇게 적었다)
_NOT_APPLICABLE_MARK = "적용 대상 아님"

# 예시 문항 탐지(지시문 할 일 5-③) — 말머리 낱말 · 두 미지수 식 · 순서쌍 수
_EXAMPLE_WORDS: tuple[str, ...] = ("예를 들어", "예시", "예:", "예)", "보기:")
_TWO_VAR_EQUATION = re.compile(
    r"-?\d*\s*\*?\s*[xy]\s*[+\-]\s*\d*\s*\*?\s*[xy]\s*=\s*-?\d+", re.IGNORECASE
)
_NUMBER_PAIR = re.compile(r"\(\s*-?\d+(?:/\d+)?\s*,\s*-?\d+(?:/\d+)?\s*\)")
_SENTENCE_SPLIT = re.compile(r"[.!?。\n]+")
_HANGUL = re.compile(r"[가-힣]")
_DIGIT_GROUP = re.compile(r"\d+")
# 문장 끝 서술 어미(따옴표·괄호·공백을 걷은 뒤 마지막 글자) · 문제 질문 어미
_STATEMENT_END = re.compile(r"[다요오까라]$")
_QUESTION_END = re.compile(r"(시오|하라|여라|인가|일까|는가|얼마)$")
_TRAILING = " \t\"'”’)」』]>"


# 좌석 호출이 낼 수 있는 실패 — 넓은 except 대신 이 목록만 잡는다.
# 그 밖의 예외는 실행을 멈추고 드러난다. 제한 시간 · 연결(OSError) ·
# 제공자 설정·응답 오류(ValueError·RuntimeError — 좌석 미설정·관할 차단 포함) ·
# HTTP 오류 · Ollama 응답 오류
_CALL_ERRORS: tuple[type[BaseException], ...] = (
    TimeoutError,
    OSError,
    ValueError,
    RuntimeError,
    httpx.HTTPError,
    OllamaResponseError,
)


class ExamplePromptError(ValueError):
    """프롬프트에 예시 문항이 들어 있다 — 보내지 않는다(공통 규칙 6)."""


class ResponseParseError(ValueError):
    """응답을 후보 JSON 배열로 읽지 못했다(그 묶음은 버리고 사유를 남긴다)."""


@dataclass(frozen=True)
class Prompt:
    """한 번 부를 때의 시스템·사용자 프롬프트와 해시."""

    system: str
    user: str

    @property
    def hash(self) -> str:
        """시스템+사용자 프롬프트 sha256 앞 12자(지시문 할 일 3)."""
        return hashlib.sha256((self.system + "\n" + self.user).encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class CallResult:
    """LLM 1회 결과 — 텍스트 · 토큰 · 실제 모델 ID."""

    text: str
    input_tokens: int | None
    output_tokens: int | None
    model_id: str
    served_model: str | None = None


# 좌석 하나를 부르는 함수 모양(테스트는 가짜로 바꾼다)
CallFn = Callable[[Prompt], Awaitable[CallResult]]


@dataclass
class RunSummary:
    """생성 1회(좌석 하나)의 숫자 — 보고에 그대로 옮긴다."""

    seat: str
    gen_model: str
    generation_method: str
    spec_version: int
    spec_hash: str
    requested: int
    written: int = 0
    calls: int = 0
    rejected_batches: int = 0
    extra_items_dropped: int = 0
    non_object_items: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tokens_unknown_calls: int = 0
    elapsed_s: float = 0.0
    reject_reasons: list[str] = field(default_factory=list)
    stopped_early: str = ""  # 연속 호출 실패로 멈췄으면 그 사유(멈추지 않았으면 빈 문자열)

    def line(self) -> str:
        """한 줄 요약(런북이 클립보드로 옮긴다 · 문항 문장은 없다)."""
        return (
            f"GEN_DONE seat={self.seat} model={self.gen_model} method={self.generation_method} "
            f"spec_version={self.spec_version} spec_hash={self.spec_hash} "
            f"requested={self.requested} written={self.written} calls={self.calls} "
            f"rejected_batches={self.rejected_batches} extra_dropped={self.extra_items_dropped} "
            f"non_object_items={self.non_object_items} "
            f"tokens_in={self.input_tokens} tokens_out={self.output_tokens} "
            f"tokens_unknown_calls={self.tokens_unknown_calls} elapsed_s={self.elapsed_s:.1f} "
            f"stopped_early={'yes' if self.stopped_early else 'no'}"
        )


# ── 오개념 ─────────────────────────────────────────────────────────────────────


def usable_misconceptions(spec: Spec) -> list[dict[str, str]]:
    """프롬프트에 넣을 오개념 — `mis_id`·`prompt_description`·`wrong_answer_rule`만.

    해가 하나뿐인 문항에서 디스트랙터가 될 수 없다고 S36이 적은 항목은 뺀다.
    """
    data: Any = json.loads(spec.misconceptions_path.read_text(encoding="utf-8"))
    rows = data["misconceptions"] if isinstance(data, dict) else data
    out: list[dict[str, str]] = []
    for row in rows:
        rule = str(row.get("wrong_answer_rule") or "")
        if _NOT_APPLICABLE_MARK in rule:
            continue
        out.append(
            {
                "mis_id": str(row["mis_id"]),
                "prompt_description": str(row.get("prompt_description") or ""),
                "wrong_answer_rule": rule,
            }
        )
    slots = spec.misconception_slots
    if slots is not None:
        # 재생성 스펙 부분집합(S48) — 그 자리의 오개념 슬롯만 싣는다. 슬롯이 쓸 수 있는 목록에
        # 없으면(적용 대상 아님 표시 · 파일에 없음) 조용히 빼지 않고 멈춘다
        known = {m["mis_id"] for m in out}
        missing = sorted(set(slots) - known)
        if missing:
            raise ValueError(f"오개념 슬롯을 쓸 수 없다: {missing} ({spec.misconceptions_path})")
        out = [m for m in out if m["mis_id"] in set(slots)]
    if not out:
        raise ValueError(f"쓸 수 있는 오개념이 없다: {spec.misconceptions_path}")
    return out


# ── 프롬프트 ───────────────────────────────────────────────────────────────────

# 시스템 프롬프트 = 머리(_HEAD_INTRO) + 답 유형별 출력 모양(_SHAPE_BY_TYPE) + 꼬리(_HEAD_TAIL).
# pair 조립 결과(`_SYSTEM_HEAD`)는 2단계(S37) 글과 바이트까지 같다 — 프롬프트를 손보지 않는다
# (S57 하지 말 것 · 해시는 테스트가 동결). range는 출력 모양 두 줄만 다르다(S57 할 일 ②).
_HEAD_INTRO = (
    "너는 한국 중학교 2학년 수학 문항을 새로 창작하는 출제자다.\n"
    "아래 [스펙]을 그대로 따라 문항 후보를 만든다. [스펙]의 "
    "forbidden 줄은 반드시 지킨다.\n"
    "모든 문항은 네가 처음 쓰는 창작이어야 한다. 교과서·문제집·기출 "
    "문항을 떠올려 옮기거나 고치지 않는다.\n"
    "\n"
    "[출력 형식]\n"
    "JSON 배열 하나만 출력한다. 배열 밖에는 아무 글도 쓰지 "
    "않는다. 배열의 원소 하나가 후보 하나이고 키는 아래 일곱 개다.\n"
    '- "stem": 학생에게 보일 문항 본문(한국어 · 수식은 $로 '
    "감싼 LaTeX · 상황문이 있으면 본문에 함께 · 스펙의 "
    "max_chars 이하)\n"
)
_SHAPE_BY_TYPE: dict[str, str] = {
    "pair": (
        '- "equations": 연립방정식의 두 식을 담은 문자열 두 '
        "개. 각 식은 SymPy가 읽을 수 있는 '좌변 - 우변' 꼴(그 "
        "값이 0이 되는 식)이며 미지수는 x와 y, 곱셈은 *로 쓴다\n"
        '- "answer": 해를 [x의 값, y의 값] 순서의 문자열 두 '
        "개로. 정수 또는 기약분수(분자/분모)\n"
    ),
    "range": (
        '- "inequality": x에 대한 일차부등식 하나를 담은 문자열 한 '
        "개. SymPy가 읽을 수 있는 꼴로 좌변과 우변 사이에 부등호(<, >, <=, >=) "
        "하나만 쓰며 미지수는 x 하나, 곱셈은 *로 쓴다\n"
        '- "answer": 해를 x의 범위로 쓴 문자열 한 개. x를 왼쪽에 두고 '
        "부등호(<, >, <=, >=) 하나와 정수 하나를 쓴다\n"
    ),
    # 식 답(S72) — 출력 모양 두 줄만 다르다(range와 같은 방식). 문자는 소문자 한 글자씩이라고만 적고
    # 어느 문자를 쓸지는 정하지 않는다(스펙이 정하지 않았다 · 조사표 예도 문자가 여럿인 식이다)
    "expression": (
        '- "expression": 문항이 계산하라고 하는 식(계산하기 전의 원래 식) 하나를 담은 문자열 한 '
        "개. SymPy가 읽을 수 있는 꼴로 문자는 영어 소문자 한 글자씩, 곱셈은 *, 거듭제곱은 ^, "
        "나눗셈은 /로 쓰고 나누는 식과 나뉘는 식은 각각 괄호로 묶는다\n"
        '- "answer": 그 식을 계산해 전개하고 동류항을 모두 모은 식을 담은 문자열 한 개. '
        "expression과 같은 꼴로 쓰되 괄호와 /는 쓰지 않으며 계수는 모두 정수다\n"
    ),
    # 수 답(S72R) — 출력 모양 두 줄만 다르다(expression과 같은 방식).
    # 세는 과정을 산술식 하나로 적게 해 검증기가 SymPy로 다시 계산한다
    # (답 수만 받으면 맞는지 확인할 길이 없다)
    "number": (
        '- "calculation": 답을 세는 계산을 담은 문자열 한 개. 자연수와 +, -, *, 괄호만 쓰는 '
        "산술식이며(문자·나눗셈·거듭제곱·소수는 쓰지 않는다) 연산자를 하나 이상 쓴다. 더하는 "
        "경우는 +, 잇달아 모두 일어나는 경우는 *, 겹쳐 두 번 센 경우를 빼는 것은 -로 쓴다\n"
        '- "answer": 그 계산의 값인 자연수 하나를 담은 문자열 한 개(숫자만 쓴다)\n'
    ),
}
# 수 답 유리수 해 영역(S76G · 스펙 `solution_domain: rational`) — 자연수 줄(위 `number`)은
# 그대로 두고 유리수 단원만 이 두 줄을 쓴다. 세는 낱말(경우·잇달아)을 쓰지 않는다.
# 숫자를 적지 않는다
# (예시 문항 검사 `assert_no_examples`가 숫자 든 문장을 센다)
_NUMBER_RATIONAL_SHAPE = (
    '- "calculation": 답을 구하는 계산을 담은 문자열 한 개. 정수와 +, -, *, /, 괄호만 쓰는 '
    "산술식이며(문자·거듭제곱·소수점은 쓰지 않는다) 연산자를 하나 이상 쓴다. 분수는 분자/분모로 "
    "쓰고 음수는 괄호로 묶는다. 순환소수나 소수는 분수로 고친 값으로 계산식에 쓰며, 순환소수를 "
    "분수로 고치는 문항이면 그 고치는 계산(전체 수에서 순환하지 않는 부분을 빼고 알맞은 수로 "
    "나누는 계산)을 적는다\n"
    '- "answer": 그 계산의 값인 유리수 하나를 담은 문자열 한 개. 정수이면 정수로, 아니면 '
    "기약분수(분자/분모 · 음수면 맨 앞에 -)로 쓴다(소수점·순환마디 표기는 쓰지 않는다)\n"
)
# 답 유형 → 해 영역 → 출력 모양을 갈아 끼우는 표(여기 없는 조합은 `_SHAPE_BY_TYPE` 그대로)
_SHAPE_BY_DOMAIN: dict[tuple[str, str], str] = {("number", "rational"): _NUMBER_RATIONAL_SHAPE}
_HEAD_TAIL = (
    '- "difficulty": 난이도 정수(1 기본 · 2 표준 · '
    "3 응용)\n"
    '- "misconception_ids": 아래 [연계 오개념]의 '
    "mis_id 가운데 이 문항에서 실제로 나올 수 있는 것 한 개 "
    "이상\n"
    '- "situation": 상황문(상황 없이 식만 주는 문항이면 빈 '
    "문자열)\n"
    '- "hint1": 처음 막힌 학생에게 줄 힌트 한 문장. 정답이나 '
    "정답의 일부 값을 말하지 않는다\n"
    "\n"
    "[연계 오개념] — 디스트랙터 유효(학생이 이 오개념을 가졌을 때 "
    "실제로 틀린 답이 나오는 문항)를 위한 목록이다.\n"
    "문항 본문에 오개념을 적지 않는다.\n"
)
_SYSTEM_HEAD = _HEAD_INTRO + _SHAPE_BY_TYPE["pair"] + _HEAD_TAIL


def system_head(answer_type: str, domain: str | None = None) -> str:
    """답 유형별 시스템 프롬프트 머리 — 모르는 답 유형이면 ValueError(조용히 pair로 쓰지 않는다).

    `domain`(스펙 `solution_domain` · S76G)이 표 `_SHAPE_BY_DOMAIN`에 있으면 그 출력 모양을 쓴다 —
    수 답 유리수. 없으면(자연수 · 다른 답 유형) 앞 글 그대로다(프롬프트 해시 그대로).
    """
    if answer_type not in _SHAPE_BY_TYPE:
        raise ValueError(f"생성기가 모르는 answer_type {answer_type!r}")
    shape = _SHAPE_BY_DOMAIN.get((answer_type, str(domain)), _SHAPE_BY_TYPE[answer_type])
    return _HEAD_INTRO + shape + _HEAD_TAIL


def build_prompt(
    spec: Spec, misconceptions: Sequence[dict[str, str]], targets: Sequence[int], batch_no: int
) -> Prompt:
    """한 묶음 프롬프트 — 스펙 전체(yaml 그대로) + 출력 형식 + 오개념 목록. 예시 문항은 없다."""
    spec_text = yaml.safe_dump(spec.raw, allow_unicode=True, sort_keys=False, width=10_000).strip()
    # forbidden은 yaml 표기(따옴표 이스케이프)와 상관없이 원문 그대로 한 번 더 싣는다(공통 규칙 6)
    forbidden_lines = "\n".join(f"- {line}" for line in spec.forbidden)
    mis_lines = "\n".join(
        f"- {m['mis_id']}: {m['prompt_description']}"
        f" — 틀린 답이 나오는 방식: {m['wrong_answer_rule']}"
        for m in misconceptions
    )
    head = system_head(spec.answer_type, spec.number_domain)
    system = (
        f"{head}{mis_lines}\n\n[forbidden — 반드시 지킨다]\n"
        f"{forbidden_lines}\n\n"
        f"[스펙]\n{spec_text}\n"
    )
    target_text = ", ".join(str(level) for level in targets)
    user = (
        "이번 묶음에서 만들 후보 수와 난이도 목표(후보 순서대로)는 아래 값을 따른다.\n"
        f"batch: {batch_no}\n"
        f"count: {len(targets)}\n"
        f"difficulty_targets: [{target_text}]\n"
        "같은 묶음 안에서 계수·상수·상황이 서로 겹치지 않게 하라. JSON 배열만 출력하라."
    )
    prompt = Prompt(system=system, user=user)
    assert_no_examples(prompt.system + "\n" + prompt.user)
    return prompt


def _tail(sentence: str) -> str:
    """문장 끝의 따옴표·괄호·공백을 걷어 낸 글(어미 판정용)."""
    return sentence.strip().rstrip(_TRAILING)


def _numeric_statement(sentence: str) -> bool:
    """숫자가 든 완성 문장 — 한글이 있고 수 덩어리가 2개 이상이며 서술 어미로 끝난다."""
    return (
        bool(_HANGUL.search(sentence))
        and len(_DIGIT_GROUP.findall(sentence)) >= 2
        and bool(_STATEMENT_END.search(_tail(sentence)))
    )


def example_findings(text: str) -> list[str]:
    """프롬프트 글에서 예시 문항 신호를 찾는다(빈 목록이면 깨끗).

    지시문 할 일 5-③("예를 들어"·"예시:"·숫자가 든 완성 문장 2개 이상)을 네 축으로 잰다.
    - 말머리 낱말("예를 들어"·"예시" 등)은 하나만 있어도 신호다.
    - 두 미지수 식(`2x+3y=7` 꼴)이나 순서쌍 수(`(3, 1)` 꼴)가 든 문장이 2개 이상이면 신호다.
    - 숫자가 든 완성 문장(한글 · 수 덩어리 2개 이상 · 서술 어미로 끝남)이 2개 이상이면 신호다
      — 식 없이 수만 든 상황문 예시를 잡는다.
    - 숫자가 든 한글 문장 바로 뒤에 문제 질문 어미 문장("…구하시오"·"…얼마인가")이 오면 신호다
      — 숫자 문장 하나 + 질문 하나로 된 짧은 상황문 예시를 잡는다.
    """
    found = [f"말머리 {word!r}" for word in _EXAMPLE_WORDS if word in text]
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]
    equation_sentences = [
        s for s in sentences if _TWO_VAR_EQUATION.search(s) or _NUMBER_PAIR.search(s)
    ]
    if len(equation_sentences) >= 2:
        found.append(f"식·순서쌍이 든 문장 {len(equation_sentences)}개")
    numeric = [s for s in sentences if _numeric_statement(s)]
    if len(numeric) >= 2:
        found.append(f"숫자가 든 완성 문장 {len(numeric)}개")
    for before, after in zip(sentences, sentences[1:], strict=False):
        has_number = bool(_HANGUL.search(before)) and bool(_DIGIT_GROUP.search(before))
        if has_number and _QUESTION_END.search(_tail(after)):
            found.append("숫자 문장 뒤 질문 문장")
            break
    return found


def assert_no_examples(text: str) -> None:
    """예시 문항 신호가 있으면 `ExamplePromptError` — LLM을 부르기 전에 멈춘다."""
    found = example_findings(text)
    if found:
        raise ExamplePromptError(f"프롬프트에 예시 문항 신호가 있다: {found}")


# ── 응답 읽기 ──────────────────────────────────────────────────────────────────

_FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$", re.MULTILINE)
# 생각 글 — 닫는 태그가 없으면(출력 상한에서 잘림) 끝까지 걷는다.
# 남는 게 없으면 파싱 실패로 기록된다
_THINK_BLOCK = re.compile(r"<think>.*?(?:</think>|\Z)", re.DOTALL)


def parse_response(text: str) -> list[dict[str, Any]]:
    """응답 → JSON 객체 목록(`parse_response_detail`의 객체 쪽)."""
    return parse_response_detail(text)[0]


def parse_response_detail(text: str) -> tuple[list[dict[str, Any]], int]:
    """응답 → JSON 객체 목록. 배열을 찾지 못하거나 객체가 하나도 없으면 `ResponseParseError`.

    코드 펜스와 배열 앞뒤 글은 걷어 낸다. `{"candidates": [...]}` 꼴도 받는다.
    배열 안의 객체가 아닌 원소는 그 원소만 버리고 그 수를 함께 돌려준다 — 호출자가 버림 기록에
    남긴다(조용히 건너뛰지 않는다). 객체가 하나도 없으면 실패다.
    """
    # Qwen3 생각 글(<think>…</think>)을 먼저 걷는다 — 그 안의 대괄호가 배열 찾기를 흐리지 않게
    body = _FENCE.sub("", _THINK_BLOCK.sub("", text).strip())
    start, end = body.find("["), body.rfind("]")
    data: Any
    try:
        if start != -1 and end > start:
            data = json.loads(body[start : end + 1])
        else:
            data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ResponseParseError(f"JSON으로 읽지 못함({type(exc).__name__}: {exc.msg})") from exc
    if isinstance(data, dict) and isinstance(data.get("candidates"), list):
        data = data["candidates"]
    if not isinstance(data, list):
        raise ResponseParseError(f"JSON 배열이 아님({type(data).__name__})")
    objects = [dict(item) for item in data if isinstance(item, dict)]
    if not objects:
        kinds = [type(item).__name__ for item in data[:3]]
        raise ResponseParseError(f"후보 객체가 없음(원소 {len(data)}개 · {kinds})")
    return objects, len(data) - len(objects)


# 후보 한 줄의 계약 필드(공유 계약 「후보·문항 JSON 모양」 + hint1) — 답 유형별로 식 칸만 다르다
_ITEM_FIELDS: tuple[str, ...] = (
    "stem",
    "equations",
    "answer",
    "difficulty",
    "misconception_ids",
    "situation",
    "hint1",
)
_ITEM_FIELDS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "pair": _ITEM_FIELDS,
    "range": tuple("inequality" if k == "equations" else k for k in _ITEM_FIELDS),
    "expression": tuple("expression" if k == "equations" else k for k in _ITEM_FIELDS),
    "number": tuple("calculation" if k == "equations" else k for k in _ITEM_FIELDS),
}


def to_candidate(
    item: dict[str, Any],
    *,
    cand_id: str,
    spec: Spec,
    gen_model: str,
    prompt_hash: str,
    seat: str,
    batch_no: int,
    method: str,
    served_model: str | None = None,
) -> dict[str, Any]:
    """모델이 낸 객체 하나 → 후보 한 줄. 빠진 필드는 null로 두고 고치지 않는다(V1이 판정)."""
    record: dict[str, Any] = {"cand_id": cand_id, "unit": spec.unit}
    for key in _ITEM_FIELDS_BY_TYPE[spec.answer_type]:
        record[key] = item.get(key)
    record.update(
        {
            "gen_model": gen_model,
            "spec_version": spec.version,
            "prompt_hash": prompt_hash,
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "seat": seat,
            "batch": batch_no,
            "generation_method": method,
            "served_model": served_model,
        }
    )
    return record


# ── LLM 좌석 ───────────────────────────────────────────────────────────────────


def resolve_seat(seat: str) -> str:
    """좌석(A·B) → 모델 좌석 값(환경변수 우선 · 없으면 MODELS.md 기본값)."""
    if seat not in SEAT_ENV:
        raise ValueError(f"좌석은 A 또는 B다(받은 값 {seat!r})")
    return os.environ.get(SEAT_ENV[seat]) or DEFAULT_SEATS[seat]


def _routing_request(*, local: bool) -> RoutingRequest:
    """생성 호출의 라우팅 요청 — 문항은 자체 생성이라 반출 가능 등급이다.

    로컬 좌석은 예산 0(라우터가 LOCAL을 강제)으로 LOCAL 결정을 받는다.
    """
    return RoutingRequest(
        task_type="generate",
        difficulty="medium",
        requires_reasoning=True,
        student_subscription="premium",
        budget_krw=0.0 if local else 100.0,
        data_licenses=(LicenseType.WHYMATH_GENERATED,),
    )


def cloud_call() -> tuple[CallFn, str]:
    """클라우드 좌석(cloud_mid) 호출 함수와 모델 ID — 라우터 결정이 cloud_mid가 아니면 멈춘다."""
    decision = Router().route(_routing_request(local=False))
    if str(getattr(decision.cost_tier, "value", decision.cost_tier)) != "cloud_mid":
        raise RuntimeError(f"라우터가 생성 요청을 cloud_mid가 아닌 {decision.cost_tier}로 결정했다")
    provider = build_cloud_provider()
    model_id = get_settings().openrouter_model_mid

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


def disables_thinking(model_tag: str) -> bool:
    """이 로컬 모델 태그에 생각 글 끄기(`think=False`)를 거는가 — Qwen3 계열만."""
    return model_tag.strip().lower().startswith("qwen3")


def client_supports_think() -> bool:
    """설치된 ollama 파이썬 클라이언트의 `AsyncClient.generate`가 `think` 인자를 받는가."""
    return "think" in inspect.signature(AsyncClient.generate).parameters


def local_call(model_tag: str) -> tuple[CallFn, str]:
    """로컬 Ollama 좌석 호출 함수 — 라우터 결정이 local이 아니면 멈춘다."""
    decision = Router().route(_routing_request(local=True))
    if str(getattr(decision.cost_tier, "value", decision.cost_tier)) != "local":
        raise RuntimeError(f"라우터가 로컬 생성 요청을 {decision.cost_tier}로 결정했다")
    think: bool | None = None
    if disables_thinking(model_tag):
        if not client_supports_think():
            # 끄지 못한 채 부르면 묶음마다 출력 상한을 생각 글로 다 쓴다(S37 2차 · 17묶음)
            # — 부르기 전에 멈춘다
            raise RuntimeError(
                "ollama 파이썬 클라이언트가 think 인자를 모른다 — "
                "python -m pip install -c infra/ci/constraints-py312.txt ollama "
                "로 0.6.3에 맞춘 뒤 다시"
            )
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


# ── 가짜 생성기(GOLDEN_FAKE_LLM=1) ────────────────────────────────────────────


def fake_call(spec: Spec, seat: str) -> tuple[CallFn, str]:
    """결정론 가짜 좌석 — 스펙 해시에서 난수 시드를 뽑아 정형구 문항 JSON을 낸다(시험용)."""
    rng = random.Random(int(spec.hash, 16) + ord(seat))
    mis_ids = [m["mis_id"] for m in usable_misconceptions(spec)]
    counter = {"n": 0}
    targets_re = re.compile(r"difficulty_targets: \[([0-9, ]*)\]")

    def _one(level: int) -> dict[str, Any]:
        while True:
            a, b, c, d = (rng.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5]) for _ in range(4))
            if a * d - b * c != 0:
                break
        x0, y0 = rng.randint(-6, 6), rng.randint(-6, 6)
        e, f = a * x0 + b * y0, c * x0 + d * y0
        counter["n"] += 1
        return {
            "stem": (
                "다음 연립방정식을 푸시오. "
                f"$\\begin{{cases}} {a}x + ({b})y = {e} \\\\ {c}x + ({d})y = {f} \\end{{cases}}$"
            ),
            "equations": [f"{a}*x + ({b})*y - ({e})", f"{c}*x + ({d})*y - ({f})"],
            "answer": [str(x0), str(y0)],
            "difficulty": level,
            "misconception_ids": [mis_ids[counter["n"] % len(mis_ids)]],
            "situation": "",
            "hint1": "한 미지수를 없애려면 두 식을 어떻게 더하거나 빼면 될까요?",
        }

    # 범위 답 가짜 문항 — 정답 부등호 네 종류를 차례로 돌린다(`<`·`>`·`≤`·`≥` 분포가 고르게)
    range_ops: tuple[str, ...] = ("<", ">", "<=", ">=")
    flip = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
    latex_op = {"<": "<", ">": ">", "<=": "\\le", ">=": "\\ge"}

    def _one_range(level: int) -> dict[str, Any]:
        a = rng.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5])  # x 계수(0 아님 → 해는 반직선)
        c = rng.randint(-9, 9)
        b = rng.randint(-6, 6)  # 경계(정수 · boundary_domain integer)
        op = range_ops[counter["n"] % len(range_ops)]
        counter["n"] += 1
        # a*x + c OP a*b + c 의 해: a > 0이면 x OP b, a < 0이면 방향이 뒤집힌다
        answer_op = op if a > 0 else flip[op]
        rhs = a * b + c
        return {
            "stem": f"다음 부등식을 푸시오. ${a}x + ({c}) {latex_op[op]} {rhs}$",
            "inequality": f"{a}*x + ({c}) {op} {rhs}",
            "answer": f"x {answer_op} {b}",
            "difficulty": level,
            "misconception_ids": [mis_ids[counter["n"] % len(mis_ids)]],
            "situation": "",
            "hint1": "x의 계수로 양변을 나눌 때 부등호의 방향은 어떻게 될까요?",
        }

    # 식 답 가짜 문항 — (단항식)×(다항식)과 (다항식)÷(단항식)을 번갈아 낸다(스펙 operations 15·15).
    # 문자는 x만 쓰는 문항과 x·y를 쓰는 문항이 섞인다(검사기가 문자 여럿을 읽는지 시험하려고)
    xs, ys = sympy.Symbol("x"), sympy.Symbol("y")

    def _text(expr: sympy.Expr) -> str:
        return str(expr).replace("**", "^")

    def _one_expression(level: int) -> dict[str, Any]:
        k = rng.choice([-4, -3, -2, 2, 3, 4, 5])  # 단항식 계수(0·±1 아님)
        p = rng.randint(1, 2)  # 단항식 x의 지수
        mono = k * xs**p
        second = ys if counter["n"] % 4 < 2 else sympy.Integer(1)
        b1, b2 = rng.choice([-5, -3, -2, 2, 3, 5]), rng.choice([-6, -4, -1, 1, 4, 6])
        poly = b1 * xs ** rng.randint(1, 2) + b2 * second
        divide = counter["n"] % 2 == 1
        counter["n"] += 1
        product = sympy.expand(mono * poly)
        if divide:
            expression = f"({_text(product)})/({_text(mono)})"
            divisor = sympy.latex(mono) if k > 0 else f"({sympy.latex(mono)})"
            latex = f"({sympy.latex(product)}) \\div {divisor}"
            answer = _text(sympy.expand(poly))
            hint = "나뉘는 식의 각 항을 나누는 식으로 나눌 때 계수와 지수는 어떻게 될까요?"
        else:
            expression = f"{_text(mono)}*({_text(poly)})"
            latex = f"{sympy.latex(mono)}({sympy.latex(poly)})"
            answer = _text(product)
            hint = "괄호 안의 각 항에 앞의 단항식을 곱할 때 지수는 어떻게 될까요?"
        return {
            "stem": f"다음 식을 계산하시오. ${latex}$",
            "expression": expression,
            "answer": answer,
            "difficulty": level,
            "misconception_ids": [mis_ids[counter["n"] % len(mis_ids)]],
            "situation": "",
            "hint1": hint,
        }

    # 수 답 가짜 문항(S72R) — 합의 법칙 · 곱의 법칙 · 두 법칙을 함께를 차례로 돌린다(스펙 세기 규칙
    # 12·12·6과 같은 세 갈래). 힌트에는 수를 쓰지 않는다(답 수가 힌트에 새지 않게)
    def _one_number(level: int) -> dict[str, Any]:
        rule = counter["n"] % 3
        counter["n"] += 1
        if rule == 0:
            a, b = rng.randint(3, 15), rng.randint(3, 15)
            stem = (
                f"빨간 구슬 {a}개와 파란 구슬 {b}개가 든 주머니에서 구슬 한 개를 꺼내는 "
                "경우의 수를 구하시오."
            )
            calculation, value = f"{a}+{b}", a + b
            hint = "두 가지 색의 구슬을 동시에 꺼낼 수 있는지 생각해 볼까요?"
        elif rule == 1:
            a, b = rng.randint(2, 12), rng.randint(2, 12)
            stem = (
                f"모자 {a}종류와 목도리 {b}종류 중에서 하나씩 골라 함께 착용하는 "
                "경우의 수를 구하시오."
            )
            calculation, value = f"{a}*{b}", a * b
            hint = "모자를 하나 고를 때마다 목도리를 고르는 방법은 몇 가지씩일까요?"
        else:
            a, b, c = rng.randint(2, 9), rng.randint(2, 9), rng.randint(2, 12)
            stem = (
                f"윗옷 {a}벌과 바지 {b}벌 중에서 하나씩 골라 입거나, 원피스 {c}벌 중에서 "
                "한 벌을 골라 입는 경우의 수를 구하시오."
            )
            calculation, value = f"{a}*{b}+{c}", a * b + c
            hint = "윗옷과 바지를 함께 입는 경우와 원피스를 입는 경우를 나누어 세어 볼까요?"
        return {
            "stem": stem,
            "calculation": calculation,
            "answer": str(value),
            "difficulty": level,
            "misconception_ids": [mis_ids[counter["n"] % len(mis_ids)]],
            "situation": "",
            "hint1": hint,
        }

    # 수 답 유리수 가짜 문항(S76G · `solution_domain: rational`) — 분수 덧셈 · 순환소수를 분수로 ·
    # 음수 분수 곱을 차례로 돌린다. 힌트에는 수를 쓰지 않는다(답이 힌트에 새지 않게)
    def _one_rational(level: int) -> dict[str, Any]:
        rule = counter["n"] % 3
        counter["n"] += 1
        if rule == 0:
            b, d = rng.randint(2, 9), rng.randint(2, 9)
            a, c = rng.randint(1, b - 1), rng.randint(1, d - 1)
            stem = (
                "다음을 계산하여 기약분수로 나타내시오. "
                f"$\\frac{{{a}}}{{{b}}} + \\frac{{{c}}}{{{d}}}$"
            )
            calculation, value = f"{a}/{b}+{c}/{d}", Fraction(a, b) + Fraction(c, d)
            hint = "두 분수의 분모를 같게 만든 뒤 분자끼리 더해 볼까요?"
        elif rule == 1:
            a = rng.randint(1, 8)
            b = rng.choice([x for x in range(10) if x != a])
            stem = f"순환소수 $0.{a}\\dot{{{b}}}$를 기약분수로 나타내시오."
            calculation, value = f"({10 * a + b}-{a})/90", Fraction(9 * a + b, 90)
            hint = "순환하지 않는 부분과 순환마디를 나누어 분모를 어떻게 정할지 생각해 볼까요?"
        else:
            b, d = rng.randint(2, 9), rng.randint(2, 9)
            a, c = rng.randint(1, 9), rng.randint(1, 9)
            stem = (
                "다음을 계산하여 기약분수로 나타내시오. "
                f"$\\left(-\\frac{{{a}}}{{{b}}}\\right) \\times \\frac{{{c}}}{{{d}}}$"
            )
            calculation, value = f"(-{a}/{b})*{c}/{d}", Fraction(-a, b) * Fraction(c, d)
            hint = "부호를 먼저 정하고 분자는 분자끼리, 분모는 분모끼리 곱해 볼까요?"
        return {
            "stem": stem,
            "calculation": calculation,
            "answer": str(value),
            "difficulty": level,
            "misconception_ids": [mis_ids[counter["n"] % len(mis_ids)]],
            "situation": "",
            "hint1": hint,
        }

    # 답 유형 → 가짜 문항 하나를 만드는 함수(모르는 답 유형이면 부르기 전에 멈춘다)
    rational = spec.answer_type == "number" and spec.number_domain == "rational"
    makers: dict[str, Callable[[int], dict[str, Any]]] = {
        "pair": _one,
        "range": _one_range,
        "expression": _one_expression,
        "number": _one_rational if rational else _one_number,
    }
    if spec.answer_type not in makers:
        raise ValueError(f"가짜 생성기가 모르는 answer_type {spec.answer_type!r}")
    make = makers[spec.answer_type]

    async def _call(prompt: Prompt) -> CallResult:
        match = targets_re.search(prompt.user)
        levels = [int(x) for x in match.group(1).split(",")] if match else [2]
        text = json.dumps([make(level) for level in levels], ensure_ascii=False)
        return CallResult(text=text, input_tokens=0, output_tokens=0, model_id=f"fake-{seat}")

    return _call, f"fake-{seat}"


# ── 실행 ───────────────────────────────────────────────────────────────────────


async def _call_with_retry(call: CallFn, prompt: Prompt) -> CallResult:
    """제한 시간 60초 · 재시도 1회. 마지막 실패는 그대로 올린다(호출자가 사유를 남긴다)."""
    last: BaseException | None = None
    for attempt in range(LLM_RETRIES + 1):
        try:
            return await asyncio.wait_for(call(prompt), timeout=LLM_TIMEOUT_S)
        except _CALL_ERRORS as exc:  # 타입명은 아래 경고와 버림 기록에 남는다
            last = exc
            logger.warning("golden 생성기 호출 실패(%d회째): %s", attempt + 1, type(exc).__name__)
    assert last is not None
    raise last


def _existing_ids(path: Path) -> set[str]:
    """이미 적힌 후보 ID(같은 좌석을 두 번 덧붙이지 않게)."""
    if not path.exists():
        return set()
    ids: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            ids.add(str(json.loads(line)["cand_id"]))
    return ids


async def generate(
    spec: Spec,
    seat: str,
    n: int,
    *,
    out_path: Path,
    rejects_path: Path,
    call: CallFn | None = None,
    gen_model: str | None = None,
    id_prefix: str | None = None,
) -> RunSummary:
    """좌석 하나로 후보 n개를 만들어 `out_path`에 한 줄씩 덧붙인다.

    후보 ID는 `<id_prefix>-001`부터다(`id_prefix`를 주지 않으면 좌석 이름 — 1회차 `A-001`).
    재생성(S48)은 `R1A`처럼 회차를 붙여 1회차 후보 ID와 겹치지 않게 한다.

    `call`을 주지 않으면 좌석 값으로 고른다 — `GOLDEN_FAKE_LLM=1`이면 가짜, `cloud_mid`면 클라우드,
    그 밖은 로컬 Ollama 모델 태그. 버린 묶음은 `rejects_path`에 사유와 함께 남긴다.
    """
    method = "llm"
    batch_size = BATCH_SIZE
    if call is None:
        if os.environ.get("GOLDEN_FAKE_LLM") == "1":
            call, gen_model = fake_call(spec, seat)
            method = "fake"
        else:
            seat_value = resolve_seat(seat)
            if seat_value in CLOUD_SEATS:
                call, gen_model = cloud_call()
            else:
                call, gen_model = local_call(seat_value)
                batch_size = LOCAL_BATCH_SIZE
    model_name = gen_model or "unknown"
    summary = RunSummary(
        seat=seat,
        gen_model=model_name,
        generation_method=method,
        spec_version=spec.version,
        spec_hash=spec.hash,
        requested=n,
    )
    prefix = id_prefix or seat
    if any(cid.startswith(f"{prefix}-") for cid in _existing_ids(out_path)):
        raise FileExistsError(f"{out_path}에 {prefix} 후보가 이미 있다 — 덧붙이지 않는다")
    misconceptions = usable_misconceptions(spec)
    plan = spec.difficulty_plan(n)
    started = time.monotonic()
    batch_no = 0
    max_calls = -(-n // batch_size) + MAX_EXTRA_CALLS
    call_fail_streak = 0  # 연달아 난 호출 실패 수(파싱 실패는 세지 않는다 — 모델은 답했다)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with (
        out_path.open("a", encoding="utf-8") as out,
        rejects_path.open("a", encoding="utf-8") as rej,
    ):
        while summary.written < n and summary.calls < max_calls:
            batch_no += 1
            targets = plan[summary.written : summary.written + batch_size]
            prompt = build_prompt(spec, misconceptions, targets, batch_no)
            summary.calls += 1
            reason: str | None = None
            items: list[dict[str, Any]] = []
            bad = 0
            result: CallResult | None = None
            try:
                result = await _call_with_retry(call, prompt)
                items, bad = parse_response_detail(result.text)
            except ResponseParseError as exc:
                reason = f"파싱 실패 — {exc}"
            except _CALL_ERRORS as exc:  # 호출 실패도 묶음 버림으로 기록(침묵 금지)
                reason = f"호출 실패 — {type(exc).__name__}"
            call_fail_streak = call_fail_streak + 1 if result is None else 0
            if result is not None:
                if result.input_tokens is None or result.output_tokens is None:
                    summary.tokens_unknown_calls += 1
                summary.input_tokens += result.input_tokens or 0
                summary.output_tokens += result.output_tokens or 0
            if bad:
                summary.non_object_items += bad
                rej.write(
                    json.dumps(
                        {
                            "seat": seat,
                            "batch": batch_no,
                            "prompt_hash": prompt.hash,
                            "reason": f"객체가 아닌 원소 {bad}개 버림(객체는 후보로 적음)",
                            "raw_head": result.text[:500] if result is not None else "",
                            "at": datetime.now(UTC).isoformat(timespec="seconds"),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                rej.flush()
            if reason is not None:
                summary.rejected_batches += 1
                summary.reject_reasons.append(reason)
                rej.write(
                    json.dumps(
                        {
                            "seat": seat,
                            "batch": batch_no,
                            "prompt_hash": prompt.hash,
                            "reason": reason,
                            "raw_head": (result.text[:500] if result is not None else ""),
                            "at": datetime.now(UTC).isoformat(timespec="seconds"),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                rej.flush()
                logger.warning("golden 생성기 묶음 %d 버림: %s", batch_no, reason)
                if call_fail_streak >= CONSECUTIVE_CALL_FAIL_LIMIT:
                    summary.stopped_early = (
                        f"호출 실패 {call_fail_streak}회 연속 — 남은 묶음을 부르지 않고 멈춤"
                    )
                    summary.reject_reasons.append(summary.stopped_early)
                    rej.write(
                        json.dumps(
                            {
                                "seat": seat,
                                "batch": batch_no,
                                "prompt_hash": prompt.hash,
                                "reason": summary.stopped_early,
                                "raw_head": "",
                                "at": datetime.now(UTC).isoformat(timespec="seconds"),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    rej.flush()
                    logger.warning("golden 생성기 멈춤: %s", summary.stopped_early)
                    break
                continue
            room = n - summary.written
            summary.extra_items_dropped += max(0, len(items) - room)
            for item in items[:room]:
                summary.written += 1
                record = to_candidate(
                    item,
                    cand_id=f"{prefix}-{summary.written:03d}",
                    spec=spec,
                    gen_model=model_name,
                    prompt_hash=prompt.hash,
                    seat=seat,
                    batch_no=batch_no,
                    method=method,
                    served_model=result.served_model if result is not None else None,
                )
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                out.flush()
    summary.elapsed_s = time.monotonic() - started
    return summary


# ── 재생성(S48 · --regenerate) ──────────────────────────────────────────────────
# 결함 문항을 손으로 고치지 않고 같은 파이프라인을 다시 태운다(지시문 S48 할 일 1).
# 대상 문항 ID는 확정 파일에서 그 자리의 난이도·오개념 슬롯을 찾는 데만 쓴다.
# 프롬프트로 가는 길(`subset_spec`)은 (난이도, 오개념 ID)만 받으므로
# 문항 ID·본문·결함 사유·학생 문장이 실릴 수 없다.

# 대상 ID 접두 — 스펙의 확정 ID 접두(`LI-` 등)를 받는다 · 주지 않으면 2단계 규칙 `SE-`(S59 ⑫)
DEFAULT_TARGET_PREFIX = "SE-"
_PREFIX_SHAPE = re.compile(r"^[A-Z]{2}-$")


@dataclass(frozen=True)
class RegenTarget:
    """재생성 자리 하나. `problem_id`는 기록·보고용이고 `slot()`만 생성기로 간다."""

    problem_id: str
    difficulty: int
    misconception_ids: tuple[str, ...]

    def slot(self) -> tuple[int, tuple[str, ...]]:
        """스펙 부분집합의 재료 — (난이도, 오개념 슬롯)."""
        return (self.difficulty, self.misconception_ids)


def parse_target_ids(text: str, prefix: str = DEFAULT_TARGET_PREFIX) -> list[str]:
    """`SE-06,SE-11`(일차부등식 스펙이면 `LI-24`) → ID 목록.

    형식이 틀리거나 겹치거나 다른 단원 접두면 ValueError(조용히 건너뛰지 않는다).
    """
    if not _PREFIX_SHAPE.match(prefix):
        raise ValueError(f"대상 ID 접두는 대문자 두 글자와 '-'다(받은 값 {prefix!r})")
    shape = re.compile(rf"^{re.escape(prefix)}\d{{2}}$")
    ids = [t for t in re.split(r"[,\s]+", text) if t]
    bad = [t for t in ids if not shape.match(t)]
    if not ids or bad:
        raise ValueError(f"재생성 대상은 {prefix}01 꼴 ID다(받은 값 {text!r})")
    if len(set(ids)) != len(ids):
        raise ValueError(f"재생성 대상이 겹친다: {ids}")
    return ids


def load_regen_targets(problems_path: Path, ids: Sequence[str]) -> list[RegenTarget]:
    """확정 문항 파일에서 대상 자리의 난이도·오개념 슬롯을 읽는다. 없는 ID면 ValueError."""
    rows: Any = json.loads(problems_path.read_text(encoding="utf-8"))
    by_id = {str(row.get("id")): row for row in rows}
    missing = [pid for pid in ids if pid not in by_id]
    if missing:
        raise ValueError(f"확정 문항 파일에 없는 ID {missing} ({problems_path})")
    out: list[RegenTarget] = []
    for pid in ids:
        row = by_id[pid]
        mis = tuple(str(m) for m in row.get("misconception_ids") or [])
        if not mis:
            raise ValueError(f"{pid}에 오개념 슬롯이 없다")
        out.append(RegenTarget(pid, int(row["difficulty"]), mis))
    return out


def regen_spec(spec: Spec, targets: Sequence[RegenTarget]) -> Spec:
    """대상 자리들 → 스펙 부분집합(난이도·오개념 슬롯만 바뀐다 · `spec.subset_spec`)."""
    return subset_spec(spec, [t.slot() for t in targets])


def regen_n_per_seat(k: int) -> int:
    """자리 k개를 다시 만들 때 좌석당 후보 수 — 1회차 비율(45 ÷ 30)을 올림."""
    num, den = REGEN_PER_SEAT_RATIO
    return math.ceil(k * num / den)


def regen_id_prefix(round_no: int, seat: str) -> str:
    """재생성 후보 ID 머리 — `R<회차><좌석>`(예: R1A-001 · 1회차 A-001과 겹치지 않는다)."""
    if round_no < 1:
        raise ValueError(f"회차는 1 이상이다(받은 값 {round_no})")
    return f"R{round_no}{seat}"


def regen_run_dir(round_no: int, unit: str) -> Path:
    """회차 폴더 `golden/content/<unit>/regen/r<회차>` — 후보·버림·검증 보고·판정·결과가 함께 산다.

    단원마다 폴더가 달라 같은 회차 번호가 두 단원에서 섞이지 않는다(S59 ⑫ · S68R1부터 모든 단원).
    """
    return REPO_ROOT / "golden" / "content" / unit / "regen" / f"r{round_no}"


def unit_problems_path(unit: str) -> Path:
    """재생성 대상을 읽는 확정 문항 파일 — 단원 폴더의 `problems.json`(S68R1 · `units/`가 정본)."""
    return units_dir() / unit / UNIT_PROBLEMS_FILE


# ── 로컬 좌석 진단(--probe) ─────────────────────────────────────────────────────
# S37 2·3차 실행에서 좌석 B가 `/no_think`·`think=False`에도 17묶음 모두 생각 글로 출력 상한을
# 다 썼다(응답이 영어 생각 글로 시작 · 여는 `<think>` 태그 없음). 템플릿이 생각을 미리 채우는
# "생각 전용" 판일 수 있다. 좌석 모델을 고르기 전에 모델마다 한 번만 물어 사실을 본다.
PROBE_WARMUP_TIMEOUT_S = 180.0  # 모델 적재(17GB급 첫 적재 십수 초)는 60초 제한에서 뺀다
_PROBE_HEAD_CHARS = 300


async def probe_local(spec: Spec, model_tag: str, *, client: Any = None) -> dict[str, Any]:
    """로컬 모델 한 개 진단 — 후보 1개 요청을 한 번 보내고 사실만 모은다(파일에 쓰지 않는다).

    모으는 것: 기능 목록(`capabilities`) · 템플릿에 `<think>`가 있는가 · 걸린 시간 · 출력 토큰 ·
    끝난 이유(`done_reason`) · 답 칸·생각 칸 글자 수 · 읽힌 후보 객체 수 · 답 칸 앞 300자.
    읽힌 후보 수는 답 칸만 본다(생성은 답 칸이 비면 생각 칸을 읽는다 — 그 차이를 보려는 진단이다).
    재시도는 하지 않는다(한 번의 사실을 본다).
    """
    decision = Router().route(_routing_request(local=True))
    if str(getattr(decision.cost_tier, "value", decision.cost_tier)) != "local":
        raise RuntimeError(f"라우터가 로컬 진단 요청을 {decision.cost_tier}로 결정했다")
    info: dict[str, Any] = {"model": model_tag, "think_sent": None, "error": ""}
    think: bool | None = None
    if disables_thinking(model_tag) and client_supports_think():
        think = False
        info["think_sent"] = False
    # 공통 규칙 9 — 생성과 같은 골든 Ollama 제공자 경유(원시 응답 경로 `generate_raw`)
    provider = FixedModelOllamaProvider(
        model_tag,
        client=client,
        timeout=PROBE_WARMUP_TIMEOUT_S,
        num_predict=LOCAL_NUM_PREDICT,
        think=think,
    )
    try:
        shown = await provider.show()
        info["capabilities"] = list(getattr(shown, "capabilities", None) or [])
        info["template_has_think"] = "<think>" in str(getattr(shown, "template", "") or "")
    except _CALL_ERRORS as exc:  # 진단이라 멈추지 않고 사유를 남긴다
        info["capabilities"] = None
        info["template_has_think"] = None
        info["error"] = f"show 실패 — {type(exc).__name__}"
    misconceptions = usable_misconceptions(spec)
    prompt = build_prompt(spec, misconceptions, [2], 1)
    try:
        # 적재용 한 번(출력 1토큰) — 시간 재기에서 뺀다(블록 G의 `ollama run … "hi"`와 같은 몫)
        await asyncio.wait_for(
            provider.generate_raw("ok", "", decision, num_predict=1),
            timeout=PROBE_WARMUP_TIMEOUT_S,
        )
        started = time.monotonic()
        resp = await asyncio.wait_for(
            provider.generate_raw(prompt.user, prompt.system, decision),
            timeout=LLM_TIMEOUT_S,
        )
        info["elapsed_s"] = round(time.monotonic() - started, 1)
    except _CALL_ERRORS as exc:
        info["error"] = f"generate 실패 — {type(exc).__name__}"
        info["parsed_objects"] = 0
        return info
    response = str(getattr(resp, "response", "") or "")
    thinking = str(getattr(resp, "thinking", "") or "")
    info["eval_count"] = getattr(resp, "eval_count", None)
    info["done_reason"] = getattr(resp, "done_reason", None)
    info["response_chars"] = len(response)
    info["thinking_chars"] = len(thinking)
    info["response_starts_like_thinking"] = response.lstrip().startswith(("Okay", "<think>"))
    try:
        objects, _bad = parse_response_detail(response)
        info["parsed_objects"] = len(objects)
    except ResponseParseError as exc:
        info["parsed_objects"] = 0
        info["parse_error"] = str(exc)
    info["response_head"] = response[:_PROBE_HEAD_CHARS]
    return info


def main(argv: Sequence[str] | None = None) -> int:
    """`python -m golden.content.generate --seat A --n 45` — 끝에 GEN_DONE 한 줄. 0개면 exit 1."""
    parser = argparse.ArgumentParser(description="문항 후보 생성기(S37)")
    parser.add_argument("--spec", type=Path, default=SPEC_PATH)
    parser.add_argument("--seat", choices=sorted(SEAT_ENV), required=True)
    parser.add_argument(
        "--n", type=int, default=None, help="좌석 후보 수(기본 45 · 재생성은 자리 수 × 1.5 올림)"
    )
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--rejects", type=Path, default=None)
    parser.add_argument(
        "--regenerate",
        default=None,
        help="결함 문항 재생성(S48) — 대상 ID(SE-06,SE-11 · 일차부등식 스펙이면 LI-24). 그 자리의 "
        "난이도·오개념 슬롯만 스펙 부분집합으로 넘긴다",
    )
    parser.add_argument(
        "--problems", type=Path, default=None, help="기본: 스펙 단원의 확정 문항 파일"
    )
    parser.add_argument(
        "--round",
        type=int,
        default=1,
        help="회차(후보 ID 머리 R<회차>) — 재생성(S48)이거나, 2 이상이면 같은 스펙 재실행(S58)",
    )
    parser.add_argument("--summary", type=Path, default=None, help="요약 JSON을 쓸 경로(선택)")
    parser.add_argument(
        "--probe",
        action="store_true",
        help="로컬 좌석 진단 — 후보 1개 요청 한 번 · PROBE 한 줄 · 파일에 쓰지 않음",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    spec = load_spec(args.spec)
    if args.probe:
        seat_value = resolve_seat(args.seat)
        if seat_value in CLOUD_SEATS:
            parser.error("--probe는 로컬 좌석만 진단한다(클라우드 좌석 값: " + seat_value + ")")
        info = asyncio.run(probe_local(spec, seat_value))
        print("PROBE " + json.dumps(info, ensure_ascii=False))
        return 0 if info.get("parsed_objects", 0) > 0 else 1
    n: int = 45 if args.n is None else args.n
    out_path: Path = CANDIDATES_PATH if args.out is None else args.out
    rejects_path: Path = REJECTS_PATH if args.rejects is None else args.rejects
    id_prefix: str | None = None
    if args.regenerate is not None:
        problems_path: Path = args.problems or unit_problems_path(spec.unit)
        prefix = spec.id_prefix or DEFAULT_TARGET_PREFIX
        targets = load_regen_targets(problems_path, parse_target_ids(args.regenerate, prefix))
        run_dir = regen_run_dir(args.round, spec.unit)
        spec = regen_spec(spec, targets)
        n = regen_n_per_seat(len(targets)) if args.n is None else args.n
        out_path = run_dir / "candidates.jsonl" if args.out is None else args.out
        rejects_path = run_dir / "generate_rejects.jsonl" if args.rejects is None else args.rejects
        id_prefix = regen_id_prefix(args.round, args.seat)
        # 대상 ID는 화면에만 적는다(프롬프트로 가지 않는다)
        print(
            f"REGEN_SPEC round={args.round} targets={','.join(t.problem_id for t in targets)} "
            f"spec_hash={spec.hash} difficulty={spec.difficulty} "
            f"slots={','.join(spec.misconception_slots or ())} n_per_seat={n} prefix={id_prefix}"
        )
    elif args.round > 1:
        # 같은 스펙·같은 프롬프트로 한 번 더 돌린다(S58 · S39 「30개가 안 차면」) — 후보 ID만
        # `R<회차><좌석>-`로 바꿔 1회차 `A-001`과 겹치지 않게 한다
        if args.out is None:
            # 기본 경로는 2단계 연립 후보 파일이다 — 다른 단원 회차 후보를 거기 덧붙이지 않는다
            parser.error("--round 2 이상은 --out(회차 폴더의 후보 파일)을 함께 준다")
        id_prefix = regen_id_prefix(args.round, args.seat)
    summary = asyncio.run(
        generate(
            spec, args.seat, n, out_path=out_path, rejects_path=rejects_path, id_prefix=id_prefix
        )
    )
    if args.summary is not None:
        args.summary.write_text(
            json.dumps(summary.__dict__, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(summary.line())
    for reason in summary.reject_reasons:
        print(f"GEN_REJECT seat={summary.seat} {reason}")
    return 0 if summary.written > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
