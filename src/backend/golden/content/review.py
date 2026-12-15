"""불일치 검토 반영 · 30개 확정 — Kiki 판정을 읽어 단원 폴더 `problems.json`을 쓴다(S39 · F-Q2).

[무엇을 지키나 · 지시문 S39 할 일 2~3]
- 통과 집합 = V4 합의 통과 ∪ Kiki가 살린 불일치. Kiki 판정에 없는 불일치는 탈락이다
  (30분이 지나 못 본 것도 탈락 — 할 일 1).
- 고르는 순서: 합의 통과 전부 → 살린 불일치, 각 묶음 안에서는 `cand_id` 순(사람 선호 배제).
  난이도별 목표는 스펙 `difficulty`(8/14/8). 난이도 라벨은 바꾸지 않는다(하지 말 것).
- 이미 고른 문항과 계수·상수 조합이 같은 후보는 건너뛴다
  (같은 문항 두 번 금지 · S38 `duplicates_reaching_v4`).
- 힌트가 정답 성분을 말하는 후보는 건너뛴다(공유 계약 "hint1은 정답을 말하지 않는다").
- 고른 30개는 V2(`verify.v2_reasons`)를 다시 돌려 하나라도 걸리면 쓰지 않고 멈춘다(할 일 3).
- 문항 본문·식·답·힌트를 고치지 않는다. 후보 칸을 그대로 옮기고 계약 칸만 덧붙인다.
- 모자라면 채운 만큼만 쓰고 난이도별 부족 수를 돌려준다(할 일 5 — 스펙 완화 금지).

[범위 답 단원(S58 · 3단계 일차부등식 · `--spec golden/content/spec_linear_ineq.yaml`)]
- 같은 절차를 스펙의 답 유형(`answer_type`)으로 갈라 쓴다: 경로는 스펙의 `unit`에서(`unit_paths`),
  ID 접두는 스펙 `id_prefix`에서(`LI-`), 식 칸은 `inequality`, 답은 `x <op> <정수>` 꼴 문자열
  (ASCII 부등호 `<`·`>`·`<=`·`>=` · 공백 하나씩 — `canonical_range`).
- 중복은 `verify.combo_key(cand, "range")`(계수·상수·부등호 방향), 힌트 검사는 경계값 하나를
  정답 성분으로 본다(값 기준 · 부호 포함 — `-5`는 5와 다르다).
- 2단계(연립 · pair) 동작은 그대로다(`--spec`을 주지 않으면 연립 스펙).

[식 답 단원(S72 · `answer_type: expression` · 스펙 `id_prefix`가 접두)]
- 식 칸은 `expression`(계산 전 원래 식 · 후보 글 그대로),
  답은 후보 `answer` 글 그대로(앞뒤 공백만 걷음 ·
  V2가 이미 「전개·동류항 정리를 마친 꼴」인지 봤다 — 고치지 않는다).
- 중복은 `verify.combo_key(cand, "expression")`(주 연산·계산 결과),
  힌트 검사는 답 전체 글이나 계수가 붙은
  답의 항(`6x^2` 꼴)이 힌트에 그대로 있으면 정답 성분으로 본다
  (`expression_answer.hint_mentions_answer`).
- 성취기준 코드는 단원 고정값 표에 없으면 스펙 `standards`가 하나뿐일 때
  그 코드를 쓴다(단원 ID를 코드에
  적지 않는다 · `concept_for`). 확정 파일 경로는 `--out`·`--provenance`로 준다(S72 산출물은
  `golden/data/` — 단원 폴더 `units/<unit>/`는 S73이 만든다).

[수 답 단원(S72R · `answer_type: number` · 스펙 `id_prefix`가 접두)]
- 식 칸은 `calculation`(답을 세는 산술식 · 후보 글 그대로), 답은 자연수 글(앞뒤 공백만 걷음 ·
  `canonical_number`). core 계약은 number 문항에 식 칸을 요구하지 않는다 — `calculation`은
  확정 때 다시 계산하는 근거로 함께 남긴다(문항 줄 검사가 계산 = 답을 다시 본다).
- 중복은 `verify.combo_key(cand, "number")`(세기 규칙·계산 값·쓴 정수들), 힌트 검사는 답 수가
  힌트에 홀로 선 정수로 있으면 정답 성분으로 본다(`number_answer.hint_mentions_answer`).
- 성취기준 코드는 식 답 단원과 같은 규칙(스펙 `standards`가 하나면 그 코드 · `concept_for`).

[이어 붙이기(S76G · `--append`)]
- 기존 단원의 확정 문항을 **그대로 두고** 스펙 `count`(예: 30 → 60)까지 모자란 수만
  새 후보에서 고른다. 고르는 규칙은 1회차와 같다(합의 통과 → 살린 불일치, 각각 cand_id 순 ·
  같은 식 금지 · 힌트 누설 금지 · V2 재검산). 같은 식 검사는 **기존 문항까지** 본다
  (`select(prior=…)` — S58 재실행 회차와 같은 길).
- 새 문항 ID는 기존 ID 번호 다음부터 스펙 `id_prefix` + 두 자리(`CC-31`…)로 잇는다.
- 난이도 분포는 **기존 + 새 문항을 합쳐** 스펙과 대조한다
  (기존이 어느 난이도에서 이미 목표를 넘으면 거부).
- 기존 문항 파일은 CLI 출력 서식과 바이트까지 같아야 한다(다시 쓸 때 기존 줄이 바뀌지 않게 —
  `run_regenerate`와 같은 확인). 기존 줄은 한 글자도 바꾸지 않고 뒤에 새 줄만 붙는다.
- 후보 ID는 회차 머리(`R<N>A-`·`R<N>B-` · N ≥ 2 · 파이프라인 `--round N`)여야 하고 기존 문항의
  `cand_id`와 겹치면 거부한다(기본 경로의 1회차 후보를 잘못 읽는 것을 막는다).
- 출처 사이드카는 기존 칸을 그대로 두고 `append_rounds` 목록에 이번 회차 기록을 덧붙인다.
  `record_count`만 합친 수로 바꾸며 바꾸기 전 값은 그 회차 기록의 `record_count_before`에 남는다.
- 플래그가 없으면 앞 동작 그대로다(결과 파일이 있으면 거부 · `--force`만 덮어씀).

[S68R1 — 확정 파일 경로 규칙 하나]
확정 문항·출처 사이드카는 어느 단원이든 단원 폴더(`units/<unit>/problems.json`·
`problems_provenance.json` · core 로더의 `units_dir()`)에 쓴다. 옛 경로 사본
(`golden/data/problems_<unit>.json`·`…_provenance.json`)과 연립 상수
(`PROBLEMS_PATH`·`PROVENANCE_PATH`)를 지웠다 — 사본은 단원 폴더 파일과 바이트까지 같았다
(지우기 직전 sha256은 `tests/golden/characterization/content_paths_legacy.json`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from golden.content import expression_answer, number_answer, range_answer
from golden.content.generate import (
    RegenTarget,
    load_regen_targets,
    parse_target_ids,
    regen_id_prefix,
    regen_run_dir,
)
from golden.content.spec import DEFAULT_CONTENT_DIR, REPO_ROOT, SPEC_PATH, Spec, load_spec
from golden.content.verify import combo_key, load_candidates, v2_reasons
from golden.core.loader import units_dir

CONTENT_ROOT = REPO_ROOT / "golden" / "content"
# 기본 스펙(연립) 단원의 검토 입력·출력 — 단원 폴더 안(S74에 content/ 바로 아래에서 옮김)
CANDIDATES_PATH = DEFAULT_CONTENT_DIR / "candidates.jsonl"
REPORT_PATH = DEFAULT_CONTENT_DIR / "verify_report.json"
DECISIONS_PATH = DEFAULT_CONTENT_DIR / "review_decisions.txt"
# 단원 폴더의 확정 파일 이름(문항 = Subject Contract 필수 파일 · 출처 사이드카는 공통 규칙 14)
PROBLEMS_FILE = "problems.json"
PROVENANCE_FILE = "problems_provenance.json"

# 후보·검증 보고·판정 파일은 어느 단원이든 단원 폴더 content/<unit>/에 산다. 2단계 연립은
# content/ 바로 아래에 두었다가 S74에 단원 폴더로 옮겼다(단원별 폴더 표 `UNIT_CONTENT_DIRS` 삭제).
# 성취기준 코드는 단원 표 없이 스펙·확정 문항에서 끌어낸다
# (`concept_for` · S74 `UNIT_FIXED_CONCEPTS` 삭제).

# 교체 전 문항 보관 폴더(S48 · 삭제 금지 — 교체된 문항은 여기로 옮겨 남는다)
ARCHIVE_DIR = REPO_ROOT / "golden" / "content" / "replaced"

REVIEW_CAP_MINUTES = 30  # Kiki 검토 상한(공유 계약 메트릭 「검토 시간」)
# 재실행 회차 후보 ID(S58) — `R2A-001`처럼 회차(2 이상)·좌석·세 자리 번호
_EXTRA_ROUND_ID = re.compile(r"R(?:[2-9]|[1-9]\d+)[AB]-\d{3}")
ID_PREFIX = "SE-"

# 단원 개념 코드 — 그래프·교점 문항은 [9수02-18], 그 밖은 [9수02-13](스펙 standards)
_GRAPH_WORDS = re.compile(r"그래프|교점|교차점|만나는 점")

# 판정 파일 줄: "시작: <ISO 시각>" · "종료: <ISO 시각>" · "살림: A-001 B-002 …" · "탈락: …"
_LINE = re.compile(r"^\s*(시작|종료|살림|탈락)\s*[:：]\s*(.*)$")
# 1회차 후보(A-001)와 재생성 후보(R1A-001 · S48)를 함께 읽는다 — 재생성 ID를 놓쳐
# "살림"이 조용히 빈 목록이 되지 않게
_CAND_ID = re.compile(r"\b(?:R\d+)?[AB]-\d{3}\b")


@dataclass(frozen=True)
class UnitPaths:
    """단원 하나의 검토 입력·출력 파일 경로."""

    candidates: Path
    report: Path
    decisions: Path
    problems: Path
    provenance: Path


def unit_paths(spec: Spec) -> UnitPaths:
    """스펙의 `unit`으로 경로를 정한다 — 어느 단원이든 단원 폴더(S74부터 연립도).

    확정 파일은 어느 단원이든 단원 폴더의 `problems.json`과 `problems_provenance.json`이다(S68R1).
    """
    content = CONTENT_ROOT / spec.unit
    return UnitPaths(
        candidates=content / "candidates.jsonl",
        report=content / "verify_report.json",
        decisions=content / "review_decisions.txt",
        problems=units_dir() / spec.unit / PROBLEMS_FILE,
        provenance=units_dir() / spec.unit / PROVENANCE_FILE,
    )


def id_prefix(spec: Spec) -> str:
    """확정 문항 ID 접두 — 스펙 `id_prefix`(예: `LI-`), 없으면 2단계 규칙 `SE-`."""
    return spec.id_prefix or ID_PREFIX


class DecisionError(ValueError):
    """판정 파일을 읽을 수 없거나 내용이 계약과 다르다."""


@dataclass(frozen=True)
class Decisions:
    """Kiki 판정 — 시작·종료 시각과 살림·탈락 목록."""

    started: datetime
    ended: datetime
    saved: frozenset[str]
    rejected: frozenset[str]

    @property
    def minutes(self) -> float | None:
        """검토 시간(분). 시작과 종료가 같으면 None — 측정 실패(0분 통과로 위장하지 않는다)."""
        if self.ended == self.started:
            return None
        return round((self.ended - self.started).total_seconds() / 60, 1)


def parse_decisions(text: str, disagree_ids: set[str]) -> Decisions:
    """판정 파일 → Decisions. 시각이 없거나 불일치 밖 ID·겹친 ID가 있으면 DecisionError."""
    found: dict[str, str] = {}
    saved: set[str] = set()
    rejected: set[str] = set()
    # 지금 읽는 목록 — "살림:" 다음 줄부터 ID를 한 줄에 하나씩 적어도 그 목록으로 읽는다
    # (S58 실측: Kiki 판정 글이 이 모양이었고, 같은 줄만 읽으면 살린 19개가 조용히 빈 목록이 됐다)
    current: str | None = None
    for raw in text.splitlines():
        if raw.lstrip().startswith("#"):
            continue
        m = _LINE.match(raw)
        if m:
            current, value = m.group(1), m.group(2).strip()
            if current in ("시작", "종료"):
                found[current] = value
                continue
        else:
            value = raw
        ids = set(_CAND_ID.findall(value))
        if not ids:
            continue
        if current == "살림":
            saved |= ids
        elif current == "탈락":
            rejected |= ids
        else:
            # 어느 목록 줄 뒤인지 모르는 ID — 버리지 않고 멈춘다(조용히 탈락으로 세지 않는다)
            raise DecisionError(f"살림:·탈락: 줄 밖에 있는 ID {sorted(ids)}")
    for key in ("시작", "종료"):
        if key not in found:
            raise DecisionError(f"{key} 시각이 없다(검토 시간 메트릭)")
    try:
        started = datetime.fromisoformat(found["시작"])
        ended = datetime.fromisoformat(found["종료"])
    except ValueError as exc:
        raise DecisionError(f"시각을 읽지 못함({exc})") from exc
    if started.tzinfo is None or ended.tzinfo is None:
        raise DecisionError("시각에 시간대가 없다(예: +09:00)")
    if ended < started:
        raise DecisionError("종료가 시작보다 앞이다")
    outside = sorted((saved | rejected) - disagree_ids)
    if outside:
        raise DecisionError(f"불일치 묶음에 없는 ID {outside}")
    both = sorted(saved & rejected)
    if both:
        raise DecisionError(f"살림과 탈락에 함께 있는 ID {both}")
    return Decisions(started, ended, frozenset(saved), frozenset(rejected))


# 범위 답 — 공백을 걷은 뒤 `x 부등호 수`(정수 또는 분자/분모)
# · 확정 파일의 꼴(공백 하나씩 · 정수 경계)
_RANGE_PARTS = re.compile(r"^x(<=|>=|<|>)(-?\d+(?:/\d+)?)$")
_CANONICAL_RANGE = re.compile(r"^x (<|>|<=|>=) -?\d+$")


def range_parts(answer: str) -> tuple[str, Fraction]:
    """범위 답 문자열 → (부등호, 경계). 표기는 `range_answer.normalize`로 맞춘다(`≤`→`<=` 등).

    꼴이 `x 부등호 수`가 아니면 ValueError(x가 오른쪽·두 겹 부등식·다른 미지수는 받지 않는다).
    """
    found = _RANGE_PARTS.match(re.sub(r"\s+", "", range_answer.normalize(answer)))
    if not found:
        raise ValueError(f"'x 부등호 수' 꼴이 아님: {answer!r}")
    return found.group(1), Fraction(found.group(2))


def canonical_range(answer: str) -> str:
    """확정 파일의 답 꼴 — `x <op> <경계>`(ASCII 부등호 · 공백 하나씩). 예: `x <= -5`."""
    op, bound = range_parts(answer)
    return f"x {op} {bound}"


def canonical_expression(answer: str) -> str:
    """확정 파일의 식 답 — 후보 글 그대로(앞뒤 공백만 걷음). 정리된 꼴이 아니면 ValueError."""
    reasons = expression_answer.tidy_reasons(answer)
    if reasons:
        raise ValueError(f"식 답이 정리된 꼴이 아님: {reasons[0]}")
    return answer.strip()


# 확정 파일의 수 답 꼴 — 0으로 시작하지 않는 자연수
_POSITIVE_INT = re.compile(r"^[1-9]\d*$")


def canonical_number(answer: str, domain: str = number_answer.DOMAIN_POSITIVE_INTEGER) -> str:
    """확정 파일의 수 답 — 자연수 글(앞뒤 공백만 걷음). 자연수가 아니면 ValueError.

    해 영역이 `rational`(S76G)이면 정수 또는 기약분수 글(`number_answer.rational_answer_reasons`).
    """
    text = answer.strip()
    if domain == number_answer.DOMAIN_RATIONAL:
        reasons = number_answer.rational_answer_reasons(text)
        if reasons:
            raise ValueError(f"수 답이 정수·기약분수가 아님: {reasons[0]}")
        return text
    if not _POSITIVE_INT.match(text):
        raise ValueError(f"수 답이 자연수가 아님: {answer!r}")
    return text


def _answer_tokens(cand: dict[str, Any], answer_type: str = "pair") -> list[str]:
    """힌트 검사에 쓰는 정답 성분 — pair는 x·y 두 값, range는 경계값 하나."""
    if answer_type == "range":
        return [str(range_parts(str(cand["answer"]))[1])]
    return [str(a).strip() for a in cand["answer"]]


_HINT_NUMBER = re.compile(r"(?<![\d.])-?\d+(?:/\d+)?(?![\d.])")


def hint_leaks_answer(cand: dict[str, Any], answer_type: str = "pair") -> bool:
    """힌트에 정답 성분(pair: x 값 또는 y 값 · range: 경계값)과 **값이 같은** 수가 있는가
    (부호 포함 · 분수 포함).

    `-3`은 3과 다른 수라 걸리지 않는다. 우연히 같은 값(곱하는 수 6과 해 y=6)도 걸린다 —
    정답 성분은 값으로 본다 — 우연히 같은 값도 걸러
    "hint1에 정답 성분 미포함"을 느슨하게 하지 않는다.
    """
    hint = str(cand.get("hint1") or "")
    if answer_type == "expression":
        # 식 답 — 수 하나가 아니라 답 글·계수 붙은 항으로 본다
        # (수 하나로 보면 거의 모든 힌트가 걸린다)
        return expression_answer.hint_mentions_answer(hint, str(cand["answer"]))
    if answer_type == "number":
        # 수 답 — 답 수가 힌트에 홀로 선 정수로 있으면 누설이다(`120` 속 `12`는 아니다)
        return number_answer.hint_mentions_answer(hint, str(cand["answer"]))
    answers = {Fraction(t.replace(" ", "")) for t in _answer_tokens(cand, answer_type)}
    return any(Fraction(n) in answers for n in _HINT_NUMBER.findall(hint))


def concept_of(cand: dict[str, Any]) -> str:
    """성취기준 코드 — 그래프·교점을 묻는 문항은 [9수02-18], 그 밖은 [9수02-13]."""
    return "[9수02-18]" if _GRAPH_WORDS.search(str(cand.get("stem") or "")) else "[9수02-13]"


def _spec_codes(spec: Spec) -> list[str]:
    """스펙 `standards`의 성취기준 코드 목록(순서 그대로)."""
    return [
        str(s["code"])
        for s in (spec.raw.get("standards") or [])
        if isinstance(s, dict) and s.get("code")
    ]


def _confirmed_single_code(spec: Spec) -> str | None:
    """단원 확정 문항(`units/<unit>/problems.json`)의 성취기준이 모두 같으면 그 코드.

    다르거나 파일이 없으면 None.
    """
    path = units_dir() / spec.unit / PROBLEMS_FILE
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("problems", [])
    codes = {str(p.get("concept")) for p in items if isinstance(p, dict) and p.get("concept")}
    return codes.pop() if len(codes) == 1 else None


def concept_for(cand: dict[str, Any], spec: Spec) -> str:
    """문항의 성취기준 코드 — 단원 표 없이 스펙·확정 문항에서 끌어낸다(S74).

    1. 스펙 `standards`가 하나뿐이면 그 코드(S72 · 다항식).
    2. 본문 규칙(`concept_of` · 그래프·교점 → [9수02-18], 그 밖 [9수02-13])의 답이 스펙 코드 안에
       있으면 그 값(연립 — 2단계 규칙 그대로).
    3. 단원 확정 문항의 성취기준이 하나로 같고 스펙 코드 안이면 그 값(일차부등식 30문항 모두
       [9수02-12] · S58 결정을 데이터에서 읽는다).
    4. 셋 다 아니면 ValueError — 스펙에 없는 코드를 조용히 붙이지 않는다.
    """
    codes = _spec_codes(spec)
    if len(codes) == 1:
        return codes[0]
    by_stem = concept_of(cand)
    if by_stem in codes:
        return by_stem
    confirmed = _confirmed_single_code(spec)
    if confirmed is not None and confirmed in codes:
        return confirmed
    raise ValueError(
        f"성취기준을 정할 수 없다 — 스펙 코드 {codes} · 본문 규칙 {by_stem} · 확정 문항 {confirmed}"
    )


# 답 유형 → 문항의 식 칸 이름(후보 칸을 그대로 옮긴다)
EXPR_FIELDS: dict[str, str] = {
    "pair": "equations",
    "range": "inequality",
    "expression": "expression",
    "number": "calculation",
}


def _answer_text(cand: dict[str, Any], answer_type: str, domain: str | None = None) -> str:
    """확정 파일의 `answer` 문자열.

    pair `(x, y)` · range `x <op> <경계>` · expression 후보 글 그대로 · number 자연수 글
    (해 영역 `rational`이면 정수·기약분수 글 · S76G).
    """
    if answer_type == "range":
        return canonical_range(str(cand["answer"]))
    if answer_type == "expression":
        return canonical_expression(str(cand["answer"]))
    if answer_type == "number":
        return canonical_number(
            str(cand["answer"]), domain or number_answer.DOMAIN_POSITIVE_INTEGER
        )
    x, y = _answer_tokens(cand)
    return f"({x}, {y})"


def _expr_value(cand: dict[str, Any], answer_type: str) -> Any:
    """확정 파일의 식 칸 값.

    pair는 식 2개 목록, range는 부등식 문자열 1개, expression은 원래 식 1개, number는 세는 계산 1개.
    """
    if answer_type == "range":
        return str(cand["inequality"])
    if answer_type == "expression":
        return str(cand["expression"])
    if answer_type == "number":
        return str(cand["calculation"])
    return list(cand["equations"])


@dataclass
class Selection:
    """고른 결과와 건너뛴 사유."""

    chosen: list[dict[str, Any]]
    shortfall: dict[int, int]
    skipped: list[tuple[str, str]] = field(default_factory=list)
    by_source: dict[str, int] = field(default_factory=dict)


def select(
    candidates: Sequence[dict[str, Any]],
    consensus: set[str],
    saved: set[str],
    spec: Spec,
    prior: Selection | None = None,
) -> Selection:
    """합의 통과 → 살린 불일치 순(각각 cand_id 순)으로 난이도별 목표 수까지 고른다.

    `prior`가 있으면(S58 재실행 회차) 그 결과를 그대로 두고 **모자란 자리만** 이 후보들로 채운다 —
    앞 회차에서 고른 문항은 밀려나지 않고, 같은 식 검사는 앞 회차에서 고른 문항까지 본다.
    돌려주는 `chosen`은 앞 회차 것 + 이번에 고른 것, `by_source`·`skipped`는 이번 회차 것만이다.
    """
    by_id = {str(c["cand_id"]): c for c in candidates}
    chosen: list[dict[str, Any]] = [] if prior is None else list(prior.chosen)
    keys: set[frozenset[tuple[int | str, ...]]] = {
        combo_key(c, spec.answer_type, spec.number_domain) for c in chosen
    }
    skipped: list[tuple[str, str]] = []
    shortfall: dict[int, int] = {}
    by_source = {"consensus": 0, "saved": 0}
    picked = {level: 0 for level in spec.difficulty}
    for c in chosen:
        picked[int(c["difficulty"])] += 1
    # 합의 통과를 모든 난이도에서 먼저 채운 뒤 살린 불일치로 넘어간다 — 같은 식 중복이 있으면
    # 합의 통과 쪽이 남는다(난이도 순서가 우선순위를 뒤집지 않게)
    for source, pool in (("consensus", consensus), ("saved", saved)):
        for cid in sorted(pool):
            cand = by_id[cid]
            level = cand.get("difficulty")
            if level not in picked or picked[level] >= spec.difficulty[level]:
                continue
            key = combo_key(cand, spec.answer_type, spec.number_domain)
            if key in keys:
                skipped.append((cid, "이미 고른 문항과 식이 같다"))
                continue
            if hint_leaks_answer(cand, spec.answer_type):
                skipped.append((cid, "힌트가 정답 성분을 말한다"))
                continue
            chosen.append(cand)
            keys.add(key)
            by_source[source] += 1
            picked[level] += 1
    for level, need in sorted(spec.difficulty.items()):
        if picked[level] < need:
            shortfall[level] = need - picked[level]
    return Selection(chosen=chosen, shortfall=shortfall, skipped=skipped, by_source=by_source)


def problem_row(cand: dict[str, Any], spec: Spec, problem_id: str) -> dict[str, Any]:
    """후보 하나 → 문항 한 줄(공유 계약 7칸 + 2단계 칸). 확정 직전 V2 재검산에 걸리면 ValueError.

    본문·식·답·힌트는 후보 칸 그대로 옮긴다(고치지 않는다). S39 확정과 S48 교체가 같이 쓴다.
    """
    for reason in v2_reasons(cand, spec):  # 확정 직전 재검산(S39 할 일 3)
        raise ValueError(f"{cand['cand_id']} 재검산 실패: {reason}")
    kind = spec.answer_type
    return {
        "id": problem_id,
        "stem": cand["stem"],
        "answer": _answer_text(cand, kind, spec.number_domain),
        "answer_kind": kind,
        "hint1": cand["hint1"],
        "concept": concept_for(cand, spec),
        "source": f"pipeline:{cand['gen_model']}:{cand['cand_id']}",
        "unit": spec.unit,
        EXPR_FIELDS[kind]: _expr_value(cand, kind),
        "difficulty": int(cand["difficulty"]),
        "misconception_ids": list(cand["misconception_ids"]),
        "cand_id": cand["cand_id"],
    }


def to_problems(chosen: Sequence[dict[str, Any]], spec: Spec) -> list[dict[str, Any]]:
    """고른 후보 → 문항(공유 계약 7칸 + 단원 칸). 난이도·cand_id 순으로 `<접두>01`부터 번호."""
    ordered = sorted(chosen, key=lambda c: (int(c["difficulty"]), str(c["cand_id"])))
    prefix = id_prefix(spec)
    return [problem_row(cand, spec, f"{prefix}{i:02d}") for i, cand in enumerate(ordered, start=1)]


_PAIR_ANSWER = re.compile(r"^\((-?\d+(?:/\d+)?), (-?\d+(?:/\d+)?)\)$")


def _pair_row_reasons(p: dict[str, Any], spec: Spec) -> tuple[list[str], bool]:
    """pair 문항 한 줄의 위반 사유 · 난이도를 셀지(꼴이 깨지면 세지 않는다 — S39 그대로)."""
    pid = p.get("id")
    out: list[str] = []
    m = _PAIR_ANSWER.match(str(p.get("answer")))
    if not m:
        return [f"{pid}: answer 꼴이 (a, b)가 아님"], False
    if not isinstance(p.get("equations"), list) or len(p["equations"]) != 2:
        return [f"{pid}: equations가 2개가 아님"], False
    if not str(p.get("source", "")).startswith("pipeline:"):
        out.append(f"{pid}: source가 pipeline:으로 시작하지 않음")
    as_cand = {**p, "answer": [m.group(1), m.group(2)]}
    if hint_leaks_answer(as_cand):
        out.append(f"{pid}: 힌트에 정답 성분")
    out += [f"{pid}: 재검산 {r}" for r in v2_reasons(as_cand, spec)]
    return out, True


def _range_row_reasons(p: dict[str, Any], spec: Spec) -> tuple[list[str], bool]:
    """range 문항 한 줄의 위반 사유 · 난이도를 셀지.

    답 꼴 `x <op> <정수>`(공백 하나씩 · ASCII 부등호) · `inequality` 문자열 있음 · `pipeline:` ·
    힌트에 경계값 없음 · V2(`range_reasons` — 부등식이 x 하나의 일차식이고 해가 반직선 하나이며
    경계가 정수이고 답과 같은 집합인가).
    """
    pid = p.get("id")
    out: list[str] = []
    if not _CANONICAL_RANGE.match(str(p.get("answer"))):
        return [f"{pid}: answer 꼴이 'x 부등호 정수'가 아님"], False
    if not isinstance(p.get("inequality"), str) or not p["inequality"].strip():
        return [f"{pid}: inequality가 없음"], False
    if not str(p.get("source", "")).startswith("pipeline:"):
        out.append(f"{pid}: source가 pipeline:으로 시작하지 않음")
    if hint_leaks_answer(p, "range"):
        out.append(f"{pid}: 힌트에 정답 성분")
    out += [f"{pid}: 재검산 {r}" for r in v2_reasons(p, spec)]
    return out, True


def _expression_row_reasons(p: dict[str, Any], spec: Spec) -> tuple[list[str], bool]:
    """expression 문항 한 줄의 위반 사유 · 난이도를 셀지(S72).

    `expression` 문자열 있음 · 답이 정리된 꼴(전개·동류항 · `expression_answer.tidy_reasons`) ·
    `pipeline:` · 힌트에 정답 성분 없음 · V2(`expand(식 - 답) == 0` · 정수 계수 다항식).
    """
    pid = p.get("id")
    out: list[str] = []
    if not isinstance(p.get("expression"), str) or not p["expression"].strip():
        return [f"{pid}: expression이 없음"], False
    if not isinstance(p.get("answer"), str) or expression_answer.tidy_reasons(p["answer"]):
        return [f"{pid}: answer가 정리된 식 꼴이 아님"], False
    if not str(p.get("source", "")).startswith("pipeline:"):
        out.append(f"{pid}: source가 pipeline:으로 시작하지 않음")
    if hint_leaks_answer(p, "expression"):
        out.append(f"{pid}: 힌트에 정답 성분")
    out += [f"{pid}: 재검산 {r}" for r in v2_reasons(p, spec)]
    return out, True


def _number_row_reasons(p: dict[str, Any], spec: Spec) -> tuple[list[str], bool]:
    """number 문항 한 줄의 위반 사유 · 난이도를 셀지(S72R).

    `calculation` 문자열 있음 · 답이 자연수 글 · `pipeline:` · 힌트에 답 수 없음 ·
    V2 재계산(`number_answer.number_reasons` — 계산 값 == 답 · 연산 하나 이상 · 자연수와 +·-·*만).
    해 영역 `rational`(S76G)이면 답 꼴은 정수·기약분수 글(앞뒤 공백 없음)이고
    재계산도 유리수 규칙이다.
    """
    pid = p.get("id")
    out: list[str] = []
    if not isinstance(p.get("calculation"), str) or not p["calculation"].strip():
        return [f"{pid}: calculation이 없음"], False
    answer = p.get("answer")
    if spec.number_domain == number_answer.DOMAIN_RATIONAL:
        if (
            not isinstance(answer, str)
            or answer != answer.strip()
            or number_answer.rational_answer_reasons(answer)
        ):
            return [f"{pid}: answer가 정수·기약분수 글이 아님"], False
    elif not isinstance(answer, str) or not _POSITIVE_INT.match(answer):
        return [f"{pid}: answer가 자연수 글이 아님"], False
    if not str(p.get("source", "")).startswith("pipeline:"):
        out.append(f"{pid}: source가 pipeline:으로 시작하지 않음")
    if hint_leaks_answer(p, "number"):
        out.append(f"{pid}: 힌트에 정답 성분")
    out += [f"{pid}: 재검산 {r}" for r in v2_reasons(p, spec)]
    return out, True


# 답 유형 → 문항 한 줄 검사(데이터 표 — 단원 이름이 아니라 답 유형으로 고른다)
_ROW_CHECKS = {
    "pair": _pair_row_reasons,
    "range": _range_row_reasons,
    "expression": _expression_row_reasons,
    "number": _number_row_reasons,
}


def validate_problems(problems: Sequence[dict[str, Any]], spec: Spec) -> list[str]:
    """확정 문항 파일 검사(할 일 3 · 스키마 테스트가 부른다) — 위반 사유 목록(없으면 빈 목록).

    공통: 개수 · ID 중복 · ID 접두(스펙 `id_prefix`, 없으면 `SE-`) · `answer_kind`가 스펙 답 유형 ·
    난이도 분포가 스펙과 같음. 답 유형별(`_ROW_CHECKS`): pair는 `answer` 꼴 `(a, b)`·`equations`
    2개, range는 `answer` 꼴 `x <op> <정수>`·`inequality` 있음. 둘 다 `source`가 `pipeline:` ·
    힌트에 정답 성분 없음 · SymPy 재검산(V2).
    """
    out: list[str] = []
    if len(problems) != spec.count:
        out.append(f"문항 수 {len(problems)} != {spec.count}")
    ids = [str(p.get("id")) for p in problems]
    if len(set(ids)) != len(ids):
        out.append("ID 중복")
    prefix = id_prefix(spec)
    counts = {level: 0 for level in spec.difficulty}
    for p in problems:
        pid = p.get("id")
        if not str(pid).startswith(prefix):
            out.append(f"{pid}: ID 접두가 {prefix}가 아님")
        if p.get("answer_kind") != spec.answer_type:
            out.append(f"{pid}: answer_kind가 {spec.answer_type}가 아님")
        reasons, counted = _ROW_CHECKS[spec.answer_type](p, spec)
        out += reasons
        if not counted:
            continue
        level = p.get("difficulty")
        if level in counts:
            counts[level] += 1
        else:
            out.append(f"{pid}: 난이도 {level!r}")
    if len(problems) == spec.count and counts != spec.difficulty:
        out.append(f"난이도 분포 {counts} != {spec.difficulty}")
    return out


def build_provenance(
    problems: Sequence[dict[str, Any]],
    spec: Spec,
    decisions: Decisions,
    selection: Selection,
    today: str,
    extra_round: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """사이드카 — 옛 문제은행 폴더 관례의 칸 + 2단계 검토 기록(공통 규칙 10).

    `extra_round`(S58 재실행 회차로 부족분을 채웠을 때)가 있으면
    `review_status.extra_round`에 그대로 싣는다.
    `chosen_from_consensus`·`chosen_from_saved`는 두 회차를 합한 수다(합 = 문항 수).
    """
    prov = dict(spec.raw.get("provenance") or {})
    meta: dict[str, Any] = {
        "pool": "whymath-original",
        "source_citation": (
            "출처: WhyMath 자체 생성(문항 파이프라인 · 생성 모델 2개 → 검증 V1~V4 → "
            "Kiki 불일치 검토). 교과서·EBS·평가원 본문 복제 0."
        ),
        "license_notice": (
            "모든 문항은 AI가 생성한 WhyMath 저작물이다(license=WHYMATH_GENERATED · "
            "source_type=자체생성 · generation_type=FULLY_GENERATED)."
        ),
        "license": prov.get("license", "WHYMATH_GENERATED"),
        "source_type": prov.get("source_type", "자체생성"),
        "generation_type": prov.get("generation_type", "FULLY_GENERATED"),
        "corpus_name": f"problems_{spec.unit}",
        "record_count": len(problems),
        "generated": today,
        "generation_method": (
            "golden.content.generate(생성 A·B) → golden.content.verify(V1~V4) → "
            "golden.content.review(S39 Kiki 판정)"
        ),
        "spec_version": spec.version,
        "spec_hash": spec.hash,
        "review_status": {
            "note": "V4 합의 통과 → Kiki가 살린 불일치 순으로 고름(사람 선호 배제 · cand_id 순)",
            "kiki_review_minutes": decisions.minutes,
            "kiki_review_minutes_note": (
                None
                if decisions.minutes is not None
                else "측정 실패 — 판정 글의 시작·종료 시각이 같다(실제 검토 시간을 알 수 없다)"
            ),
            "kiki_review_cap_minutes": REVIEW_CAP_MINUTES,
            "saved_disagree": len(decisions.saved),
            "chosen_from_consensus": selection.by_source.get("consensus", 0),
            "chosen_from_saved": selection.by_source.get("saved", 0),
            "shortfall_by_difficulty": {str(k): v for k, v in selection.shortfall.items()},
        },
    }
    if extra_round is not None:
        meta["review_status"]["extra_round"] = extra_round
    target = spec.inequality_signs
    if target is not None:
        # 범위 답 — 정답 부등호 분포를 스펙 제안값과 나란히 적는다(기록만 · 강제하지 않는다:
        # 스펙이 "제안값"이라 부르고 S58 완료 기준에 없다)
        meta["answer_signs"] = answer_sign_counts(problems)
        meta["answer_signs_target"] = dict(target)
        meta["answer_signs_note"] = "스펙 inequality_signs는 제안값 — 대조 기록만(강제 안 함)"
    return meta


def answer_sign_counts(problems: Sequence[dict[str, Any]]) -> dict[str, int]:
    """확정 문항의 정답 부등호 라벨(`<`·`>`·`≤`·`≥`) 수 — 부등식을 풀어 센다
    (검증 보고와 같은 셈)."""
    counts = {label: 0 for label in range_answer.SIGN_LABELS}
    for p in problems:
        label = range_answer.answer_sign(str(p["inequality"]))
        if label is None:  # 재검산을 통과한 문항이면 나올 수 없다 — 조용히 빼면 분포가 줄어든다
            raise ValueError(f"{p.get('id')}: 해가 반직선 하나가 아니라 부등호를 셀 수 없다")
        counts[label] += 1
    return counts


# ── 재생성 교체(S48 · --regenerate) ──────────────────────────────────────────
# 재생성 후보(`golden/content/<단원>/regen/r<회차>/`)의 검증 결과와 (필요하면) Kiki 판정을 읽어
# 결함 자리를 같은 `SE-xx` ID로 교체한다. 고르는 규칙은 S39와 같다(합의 통과 → 살린 불일치,
# 각각 cand_id 순 · 같은 식 중복 금지 · 힌트에 정답 성분 금지 · V2 재검산).
# 교체 전 문항은 보관 폴더로 옮긴다(삭제 금지).
# 교체할 후보가 없으면 그 자리는 **실패로 기록**하고 원 문항을 그대로 둔다(29개로 줄이지 않는다).


# 두 좌석이 모두 후보 0개일 때 실패 사유(검증 보고 없음 — 런북 블록 R이 검증을 건너뛴다)
ZERO_CANDIDATES_REASON = "재생성 후보 0개 — 생성 A·B 모두 0"


class RegenError(ValueError):
    """교체 단계를 계약대로 돌릴 수 없다 — 아무 파일도 쓰지 않고 멈춘다."""


@dataclass
class RegenPick:
    """대상 자리 하나의 교체 결정. `new`가 None이면 교체 실패이고 `reason`에 원인이 있다."""

    problem_id: str
    old_cand_id: str
    new: dict[str, Any] | None
    bucket: str | None
    reason: str = ""
    skipped: list[tuple[str, str]] = field(default_factory=list)


def pick_replacements(
    targets: Sequence[RegenTarget],
    problems: Sequence[dict[str, Any]],
    candidates: Sequence[dict[str, Any]],
    consensus: set[str],
    saved: set[str],
    spec: Spec,
) -> list[RegenPick]:
    """대상 자리마다 교체 후보 하나를 고른다(합의 통과 → 살린 불일치, 각각 cand_id 순).

    맞는 후보: 난이도가 자리와 같음 · 자리의 오개념 슬롯을 모두 가짐 · 대상 밖 문항과 앞서 고른
    교체 후보와 식이 같지 않음 · 힌트가 정답 성분을 말하지 않음 · V2 재검산 통과.
    """
    by_id = {str(c["cand_id"]): c for c in candidates}
    target_ids = {t.problem_id for t in targets}
    keys = {
        combo_key(p, spec.answer_type, spec.number_domain)
        for p in problems
        if p["id"] not in target_ids
    }
    rows = {str(p["id"]): p for p in problems}
    used: set[str] = set()
    picks: list[RegenPick] = []
    for target in targets:
        pick = RegenPick(target.problem_id, str(rows[target.problem_id]["cand_id"]), None, None)
        for bucket, pool in (("consensus", consensus), ("saved", saved)):
            for cid in sorted(pool):
                cand = by_id[cid]
                if cid in used:
                    continue
                why = regen_misfit(cand, target, keys, spec)
                if why == "":
                    continue  # 난이도·슬롯이 다른 후보는 건너뜀 목록에 적지 않는다
                if why is not None:
                    pick.skipped.append((cid, why))
                    continue
                pick.new, pick.bucket = cand, bucket
                used.add(cid)
                keys.add(combo_key(cand, spec.answer_type, spec.number_domain))
                break
            if pick.new is not None:
                break
        if pick.new is None:
            pick.reason = (
                f"맞는 후보 없음 — 합의 통과 {len(consensus)} · 살린 불일치 {len(saved)} 가운데 "
                f"난이도 {target.difficulty}·슬롯 {','.join(target.misconception_ids)}에 맞고 "
                f"건너뛰지 않은 후보가 없다(건너뜀 {len(pick.skipped)})"
            )
        picks.append(pick)
    return picks


def regen_misfit(
    cand: dict[str, Any], target: RegenTarget, keys: set[Any], spec: Spec
) -> str | None:
    """후보가 재생성 자리에 맞지 않는 까닭 — 맞으면 None(기계 조건만 · 사람 판정은 따로).

    난이도가 다르거나 자리의 오개념 슬롯을 다 갖지 않으면 빈 문자열(건너뜀 목록에 적지 않는 꼴),
    `keys`(남은 문항·앞서 고른 후보의 식)와 같거나 힌트가 정답을 말하거나
    V2 재검산이 실패하면 그 사유.
    """
    if cand.get("difficulty") != target.difficulty:
        return ""
    if not set(target.misconception_ids) <= {str(m) for m in cand.get("misconception_ids") or []}:
        return ""
    if combo_key(cand, spec.answer_type, spec.number_domain) in keys:
        return "남은 문항·앞서 고른 후보와 식이 같다"
    if hint_leaks_answer(cand, spec.answer_type):
        return "힌트가 정답 성분을 말한다"
    if v2_reasons(cand, spec):
        return "V2 재검산 실패"
    return None


def _dump_problems(problems: Sequence[dict[str, Any]]) -> str:
    """확정 문항 파일 서식(S39 CLI와 같다 — 바꾸면 교체 밖 줄까지 바뀐다)."""
    return json.dumps(list(problems), ensure_ascii=False, indent=2) + "\n"


def apply_replacements(
    problems: Sequence[dict[str, Any]], picks: Sequence[RegenPick], spec: Spec
) -> list[dict[str, Any]]:
    """교체된 자리만 새 문항 줄로 바꾼 목록(순서·개수 그대로 · 실패한 자리는 원 문항 그대로)."""
    new_rows = {p.problem_id: p.new for p in picks if p.new is not None}
    out: list[dict[str, Any]] = []
    for row in problems:
        cand = new_rows.get(str(row["id"]))
        out.append(dict(row) if cand is None else problem_row(cand, spec, str(row["id"])))
    return out


def _rel(path: Path) -> str:
    """저장소 뿌리 기준 경로(뿌리 밖이면 그대로)."""
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _gen_tokens(run_dir: Path) -> dict[str, Any]:
    """생성 요약(`summary_A.json`·`summary_B.json` — 런북이 남긴다). 없으면 그 좌석은 '미확인'."""
    out: dict[str, Any] = {}
    for seat in ("A", "B"):
        path = run_dir / f"summary_{seat}.json"
        if not path.is_file():
            out[seat] = "미확인 — 요약 파일 없음"
            continue
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        out[seat] = {
            k: data.get(k)
            for k in ("gen_model", "requested", "written", "calls", "input_tokens", "output_tokens")
        }
    return out


def run_regenerate(
    target_ids: Sequence[str],
    *,
    round_no: int,
    run_dir: Path,
    problems_path: Path,
    provenance_path: Path,
    archive_dir: Path,
    spec: Spec,
    today: str,
    allow_fake: bool = False,
) -> dict[str, Any]:
    """교체 단계 전체 — 결과 기록(`regen_result.json`의 내용)을 돌려준다. 계약 위반은 RegenError.

    가짜 생성기 후보(`generation_method="fake"`)는 `allow_fake`(가짜 모드)일 때만 받는다 —
    시험용 정형구 문항이 실제 확정 파일에 들어가지 않게 한다.
    """
    original_text = problems_path.read_text(encoding="utf-8")
    problems: list[dict[str, Any]] = json.loads(original_text)
    if _dump_problems(problems) != original_text:
        raise RegenError("확정 파일 서식이 CLI 출력과 다르다 — 다시 쓰면 교체 밖 줄도 바뀐다")
    targets = load_regen_targets(problems_path, target_ids)
    prefix = f"R{round_no}"
    for t in targets:
        row = next(p for p in problems if p["id"] == t.problem_id)
        if str(row["cand_id"]).startswith(prefix):
            raise RegenError(f"{t.problem_id}는 이미 {round_no}회차 후보로 교체됐다")
        archive = archive_dir / f"{t.problem_id}_{row['cand_id']}.json"
        if archive.exists():
            raise RegenError(f"보관 파일이 이미 있다(덮어쓰지 않는다): {archive}")
    if not run_dir.is_dir():
        raise RegenError(f"회차 폴더가 없다: {run_dir}")
    cand_path = run_dir / "candidates.jsonl"
    report_path = run_dir / "verify_report.json"
    candidates = load_candidates(cand_path) if cand_path.is_file() else []
    # 두 좌석이 모두 0개를 내면 런북이 검증을 건너뛴다 — 후보도 검증 보고도 없다. 이것은 거부가
    # 아니라 교체 실패다(지시문 「교체 실패면 실패로 기록」). 후보는 있는데 보고만 없으면 검증을
    # 안 돌린 것이라 아래에서 그대로 거부한다(둘을 가른다)
    zero_candidates = not candidates and not report_path.exists()
    allowed = (regen_id_prefix(round_no, "A") + "-", regen_id_prefix(round_no, "B") + "-")
    stray = sorted(
        str(c["cand_id"]) for c in candidates if not str(c["cand_id"]).startswith(allowed)
    )
    if stray:
        raise RegenError(f"{round_no}회차 후보가 아닌 ID {stray[:3]}")
    fake = sorted(str(c["cand_id"]) for c in candidates if c.get("generation_method") == "fake")
    if fake and not allow_fake:
        raise RegenError(
            f"가짜 생성기 후보 {fake[:3]} — 가짜 모드(GOLDEN_FAKE_LLM=1)가 아니면 받지 않는다"
        )
    report: Any
    if zero_candidates:
        report = {"candidates": 0, "stopped_after": "none", "reviewed": {}, "tokens": None}
    else:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("candidates") != len(candidates) or report.get("stopped_after") != "v4":
            raise RegenError("검증 보고가 후보 파일과 맞지 않거나 V4까지 돌지 않았다")
    reviewed: dict[str, Any] = report["reviewed"]
    unknown = sorted(set(reviewed) - {str(c["cand_id"]) for c in candidates})
    if unknown:
        raise RegenError(f"검증 보고에 후보 파일에 없는 ID {unknown[:3]}")
    consensus = {cid for cid, v in reviewed.items() if v["bucket"] == "consensus"}
    disagree = {cid for cid, v in reviewed.items() if v["bucket"] == "disagree"}
    decisions_path = run_dir / "review_decisions.txt"
    minutes: float | None = None
    minutes_note: str | None = None
    saved: set[str] = set()
    if zero_candidates:
        minutes_note = "재생성 후보 0개 — 검토할 것이 없다"
    elif decisions_path.is_file():
        decisions = parse_decisions(decisions_path.read_text(encoding="utf-8"), disagree)
        saved = set(decisions.saved)
        minutes = decisions.minutes
        if minutes is None:
            minutes_note = "측정 실패 — 판정 글의 시작·종료 시각이 같다"
    elif not disagree:
        minutes_note = "불일치 0개 — Kiki 검토 없음"
    else:
        trial = pick_replacements(targets, problems, candidates, consensus, set(), spec)
        # 합의 통과로 못 채운 자리마다, 불일치 후보 하나하나를 기계 조건(난이도·슬롯·
        # 남은 문항과 식 중복·힌트·V2)에 대 본다. 하나라도 맞으면 Kiki 판정이 결과를
        # 바꿀 수 있으니 판정을 요구한다. 하나도 맞지 않을 때만(S59 ⑫ — 후보가 자리의
        # 슬롯을 다 갖지 못함) 교체 실패로 기록한다. 「모두 살려 차례로 고르기」로 재면
        # 대상이 여럿일 때 식 중복 때문에 일부만 살리는 편이 더 채우는 경우를 놓친다
        # (golden-reviewer 반례) — 그래서 후보·자리를 하나씩 따로, 넉넉한 쪽으로 잰다.
        unfilled = [t for t, p in zip(targets, trial, strict=True) if p.new is None]
        kept_keys = {
            combo_key(p, spec.answer_type, spec.number_domain)
            for p in problems
            if p["id"] not in {t.problem_id for t in targets}
        }
        by_id = {str(c["cand_id"]): c for c in candidates}
        usable = sorted(
            cid
            for cid in disagree
            if any(regen_misfit(by_id[cid], t, set(kept_keys), spec) is None for t in unfilled)
        )
        if usable:
            raise RegenError(
                f"불일치 {len(disagree)}개를 Kiki가 봐야 한다(합의 통과로 다 채우지 못함 · "
                f"자리에 맞을 수 있는 불일치 {usable[:3]}) — 판정 파일이 없다: {decisions_path}"
            )
        if not unfilled:
            minutes_note = f"불일치 {len(disagree)}개는 보지 않음 — 합의 통과로 모두 교체됨"
        else:
            minutes_note = (
                f"불일치 {len(disagree)}개는 보지 않음 — 모두 살려도 기계 조건(난이도·오개념 "
                "슬롯·식 중복·힌트·V2)에 맞는 후보가 없어 Kiki 판정이 결과를 바꿀 수 없다"
            )
    picks = pick_replacements(targets, problems, candidates, consensus, saved, spec)
    if zero_candidates:
        for p in picks:
            p.reason = ZERO_CANDIDATES_REASON
    new_problems = apply_replacements(problems, picks, spec)
    problems_out = validate_problems(new_problems, spec)
    if problems_out:
        raise RegenError(f"교체 뒤 확정 파일 검사 실패: {problems_out[:3]}")
    replaced = [p for p in picks if p.new is not None]
    failed = [p for p in picks if p.new is None]
    archives: dict[str, str] = {}
    for p in replaced:
        old = next(row for row in problems if row["id"] == p.problem_id)
        assert p.new is not None
        archive = archive_dir / f"{p.problem_id}_{p.old_cand_id}.json"
        archives[p.problem_id] = _rel(archive)
        record = {
            "archived": today,
            "round": round_no,
            "replaced_by": p.new["cand_id"],
            "regen_dir": _rel(run_dir),
            "problem": old,
        }
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", "utf-8")
    if replaced:
        problems_path.write_text(_dump_problems(new_problems), encoding="utf-8")
    entry = {
        "round": round_no,
        "date": today,
        "regen_dir": _rel(run_dir),
        "targets": list(target_ids),
        "replaced": [
            {
                "id": p.problem_id,
                "old_cand_id": p.old_cand_id,
                "new_cand_id": p.new["cand_id"] if p.new else None,
                "bucket": p.bucket,
                "archive": archives[p.problem_id],
            }
            for p in replaced
        ],
        "failed": [{"id": p.problem_id, "reason": p.reason} for p in failed],
        "candidates": len(candidates),
        "kiki_review_minutes": minutes,
        "kiki_review_minutes_note": minutes_note,
    }
    meta: Any = json.loads(provenance_path.read_text(encoding="utf-8"))
    meta["regeneration"] = [*list(meta.get("regeneration") or []), entry]
    provenance_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", "utf-8")
    v4 = report.get("v4") or {}
    return {
        **entry,
        "success_rate": round(len(replaced) / len(targets), 4),
        "verified": not zero_candidates,
        "regen_yield": round(len(replaced) / len(candidates), 4) if candidates else None,
        "v1_fail": report.get("v1_fail"),
        "v2_fail": report.get("v2_fail"),
        "v3_fail": report.get("v3_fail"),
        "v4": {k: v4.get(k) for k in ("consensus", "disagree", "reject")},
        "saved_disagree": len(saved),
        "tokens_generate": _gen_tokens(run_dir),
        "tokens_review": report.get("tokens"),
        "cost_usd": None,  # cloud_mid·cloud_high 단가 미등재 — 토큰만 기록(S38과 같다)
        "skipped": {p.problem_id: p.skipped for p in picks},
    }


def regen_main(args: argparse.Namespace) -> int:
    """`--regenerate SE-06` 교체 단계. 거부는 exit 2(아무것도 쓰지 않음) · 실패 자리가 있어도 0."""
    spec = load_spec(args.spec)
    run_dir: Path = args.regen_dir or regen_run_dir(args.round, spec.unit)
    result_path = run_dir / "regen_result.json"
    if result_path.exists():
        print(f"REGEN_REFUSED 이미 교체 단계를 돌렸다(덮어쓰지 않는다): {result_path}")
        return 2
    try:
        result = run_regenerate(
            parse_target_ids(args.regenerate, id_prefix(spec)),
            round_no=args.round,
            run_dir=run_dir,
            problems_path=args.out,
            provenance_path=args.provenance,
            archive_dir=args.archive_dir,
            spec=spec,
            today=datetime.now(UTC).date().isoformat(),
            allow_fake=os.environ.get("GOLDEN_FAKE_LLM") == "1",
        )
    except (RegenError, DecisionError, ValueError, FileNotFoundError) as exc:
        print(f"REGEN_REFUSED {type(exc).__name__}: {exc}")
        return 2
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(
        f"REGEN_REPLACE_DONE round={result['round']} targets={len(result['targets'])} "
        f"replaced={len(result['replaced'])} failed={len(result['failed'])} "
        f"success_rate={result['success_rate']} candidates={result['candidates']} "
        f"regen_yield={result['regen_yield']} minutes={result['kiki_review_minutes']}"
    )
    for f in result["failed"]:
        print(f"REGEN_FAILED {f['id']} {f['reason']}")
    return 0


def fill_from_extra_round(
    round_dir: Path,
    selection: Selection,
    first_candidates: Sequence[dict[str, Any]],
    spec: Spec,
    first_minutes: float | None = None,
) -> tuple[Selection, dict[str, Any]] | str:
    """재실행 회차(S58 · S39 「30개가 안 차면」)로 1회차의 모자란 자리만 채운다.

    읽는 것: `<폴더>/candidates.jsonl` · `verify_report.json` · (있으면) `review_decisions.txt`.
    순서는 1회차와 같다 — 이 회차의 합의 통과 → 이 회차에서 Kiki가 살린 불일치(각각 cand_id 순).
    1회차에서 고른 문항은 그대로 두고, 같은 식 검사는 1회차에서 고른 문항까지 본다.

    돌려주는 것: (합친 Selection, 사이드카 `extra_round` 칸) 또는 멈출 사유 한 줄(문자열).
    - `REVIEW_REFUSED …` — 부족분이 없다 · 후보 ID가 1회차와 겹친다(회차 머리 없이 돌린 폴더) ·
      회차 머리(`R<N>A-`·`R<N>B-`)가 아닌 ID · 검증 보고가 후보 파일과 안 맞거나 V4까지 안 돌았다 ·
      판정 파일이 읽히지 않는다(`DecisionError` — 불일치가 아닌 ID 등)
    - `REVIEW_WAIT_KIKI …` — 합의 통과로는 모자라고, 모자란 난이도에 판정 안 된 불일치가 남았다
      (판정 파일이 없을 때만 · 판정 파일이 있으면 그 판정이 끝이다 — 그래도 모자라면 채운 수로 확정)

    검토 시간 상한(공유 계약 「검토 시간」)은 **두 회차 합**으로 본다 — 회차를 나눠 상한을
    피하지 않게 `kiki_review_minutes_total`·`within_cap`을 함께 적는다(한쪽이 측정 실패면 합도
    측정 실패).
    """
    if not selection.shortfall:
        return "REVIEW_REFUSED 1회차로 이미 다 찼다 — --extra-round를 쓰지 않는다"
    # 두 좌석이 모두 0개를 냈거나 검증이 돌지 않으면 파일이 없다 — 예외로 터지지 않고 거부한다
    # (채울 재료가 없으므로 2회차를 다시 돌린다 · 아무것도 쓰지 않는다)
    needed = ("candidates.jsonl", "verify_report.json")
    missing = [n for n in needed if not (round_dir / n).is_file()]
    if missing:
        return f"REVIEW_REFUSED 2회차 폴더에 {missing}가 없다(0개였거나 검증이 돌지 않았다)"
    report: Any = json.loads((round_dir / "verify_report.json").read_text(encoding="utf-8"))
    candidates = load_candidates(round_dir / "candidates.jsonl")
    cand_ids = {str(c["cand_id"]) for c in candidates}
    first_ids = {str(c["cand_id"]) for c in first_candidates}
    clash = sorted(cand_ids & first_ids)
    if clash:
        return f"REVIEW_REFUSED 1회차와 후보 ID가 겹친다(--round 없이 돌린 폴더?): {clash[:5]}"
    # 회차 머리 검사 — `R<N>A-`·`R<N>B-`(N ≥ 2)가 아니면 받지 않는다(재생성 회차와 같은 규칙)
    stray = sorted(cid for cid in cand_ids if not _EXTRA_ROUND_ID.fullmatch(cid))
    if stray:
        return f"REVIEW_REFUSED 재실행 회차 ID(R<N>A-·R<N>B-)가 아니다: {stray[:5]}"
    # 검증 보고 무결성 — 후보 파일과 개수가 같고 V4까지 돌았어야 한다(`run_regenerate`와 같은 확인)
    if report.get("candidates") != len(candidates) or report.get("stopped_after") != "v4":
        return "REVIEW_REFUSED 검증 보고가 후보 파일과 맞지 않거나 V4까지 돌지 않았다"
    reviewed: dict[str, Any] = report["reviewed"]
    unknown = sorted(set(reviewed) - cand_ids)
    if unknown:
        return f"REVIEW_REFUSED 검증 보고에 후보 파일에 없는 ID {unknown[:5]}"
    consensus = {cid for cid, v in reviewed.items() if v["bucket"] == "consensus"}
    disagree = {cid for cid, v in reviewed.items() if v["bucket"] == "disagree"}
    decisions_path = round_dir / "review_decisions.txt"
    try:
        decisions = (
            parse_decisions(decisions_path.read_text(encoding="utf-8"), disagree)
            if decisions_path.exists()
            else None
        )
    except DecisionError as exc:
        return f"REVIEW_REFUSED 2회차 판정 파일을 읽을 수 없다: {exc}"
    saved = set() if decisions is None else set(decisions.saved)
    filled = select(candidates, consensus, saved, spec, prior=selection)
    if filled.shortfall and decisions is None:
        level_of = {str(c["cand_id"]): c.get("difficulty") for c in candidates}
        pending = sorted(cid for cid in disagree if level_of.get(cid) in filled.shortfall)
        if pending:
            return (
                f"REVIEW_WAIT_KIKI 합의 통과로 채운 뒤에도 부족 {filled.shortfall} — "
                f"모자란 난이도의 불일치 {len(pending)}개에 Kiki 판정이 필요하다: {pending}"
            )
    # 검토 시간 합 — 2회차 판정이 없으면 2회차 검토는 0분, 있는데 측정 실패면 합도 측정 실패
    second = 0.0 if decisions is None else decisions.minutes
    total = None if first_minutes is None or second is None else first_minutes + second
    extra = {
        "round_dir": round_dir.name,
        "candidates": len(candidates),
        "consensus": len(consensus),
        "disagree": len(disagree),
        "shortfall_before": {str(k): v for k, v in selection.shortfall.items()},
        "chosen": filled.by_source["consensus"] + filled.by_source["saved"],
        "chosen_from_consensus": filled.by_source["consensus"],
        "chosen_from_saved": filled.by_source["saved"],
        "chosen_ids": sorted(str(c["cand_id"]) for c in filled.chosen[len(selection.chosen) :]),
        "saved_total": 0 if decisions is None else len(decisions.saved),
        "kiki_review_minutes": None if decisions is None else decisions.minutes,
        "kiki_review_note": (
            "판정 파일 없음 — 합의 통과만으로 채웠다" if decisions is None else None
        ),
        "kiki_review_minutes_total": total,
        "kiki_review_cap_minutes": REVIEW_CAP_MINUTES,
        "within_cap": None if total is None else total <= REVIEW_CAP_MINUTES,
    }
    merged = Selection(
        chosen=filled.chosen,
        shortfall=filled.shortfall,
        skipped=selection.skipped + filled.skipped,
        by_source={
            "consensus": selection.by_source["consensus"] + filled.by_source["consensus"],
            "saved": selection.by_source["saved"] + filled.by_source["saved"],
        },
    )
    return merged, extra


# ── 이어 붙이기(S76G · --append) ─────────────────────────────────────────────


class AppendError(ValueError):
    """이어 붙이기를 계약대로 돌릴 수 없다 — 아무 파일도 쓰지 않고 멈춘다."""


@dataclass
class AppendResult:
    """이어 붙이기 결과 — 합친 문항 · 새 문항 · 고른 결과 · 새 사이드카(회차 기록을 덧붙인 것)."""

    problems: list[dict[str, Any]]
    added: list[dict[str, Any]]
    selection: Selection
    provenance: dict[str, Any]


def _id_number(problem_id: str, prefix: str) -> int | None:
    """`<접두><숫자>` 꼴 ID의 번호 — 꼴이 아니면 None."""
    found = re.fullmatch(re.escape(prefix) + r"(\d+)", problem_id)
    return int(found.group(1)) if found else None


def existing_append_reasons(existing: Sequence[dict[str, Any]], spec: Spec) -> list[str]:
    """기존 문항에 이어 붙일 수 있는가 — 막는 사유 목록(없으면 빈 목록).

    합친 분포를 재려면 모든 기존 문항에 스펙 난이도가 있어야 하고, 같은 식 검사를 하려면 답 유형이
    스펙과 같고 식 칸이 있어야 한다. ID는 스펙 접두 + 번호 꼴이어야 번호를 이을 수 있다.
    """
    out: list[str] = []
    prefix = id_prefix(spec)
    if len(existing) >= spec.count:
        out.append(f"기존 문항 {len(existing)}개가 이미 스펙 count {spec.count} 이상이다")
    field_name = EXPR_FIELDS[spec.answer_type]
    counts = {level: 0 for level in spec.difficulty}
    for p in existing:
        pid = str(p.get("id"))
        if _id_number(pid, prefix) is None:
            out.append(f"{pid}: ID가 {prefix}+번호 꼴이 아님(번호를 이을 수 없다)")
        if p.get("answer_kind") != spec.answer_type:
            out.append(f"{pid}: answer_kind {p.get('answer_kind')!r} ≠ 스펙 {spec.answer_type}")
        if field_name not in p:
            out.append(f"{pid}: 식 칸 {field_name}이 없음(같은 식 검사를 할 수 없다)")
        level = p.get("difficulty")
        if isinstance(level, bool) or level not in counts:
            levels = sorted(spec.difficulty)
            out.append(f"{pid}: 난이도 {level!r}가 스펙 {levels} 밖(합친 분포를 잴 수 없다)")
            continue
        counts[level] += 1
    for level, n in sorted(counts.items()):
        if n > spec.difficulty[level]:
            target = spec.difficulty[level]
            out.append(f"난이도 {level}: 기존 {n}개가 스펙 목표 {target}개보다 많다")
    return out


def validate_append(
    existing: Sequence[dict[str, Any]], added: Sequence[dict[str, Any]], spec: Spec
) -> list[str]:
    """이어 붙인 결과 검사 — 새 문항 줄 검사(답 유형별 `_ROW_CHECKS`) + 합친 ID·개수·난이도 분포.

    기존 문항 줄은 다시 검사하지 않는다(확정 때 이미 봤고 이 단계는 그 줄을 바꾸지 않는다).
    합친 수가 count와 같으면 난이도 분포가 스펙과 정확히 같아야 하고, 모자라면(부족분) 난이도마다
    목표를 넘지 않아야 한다.
    """
    out: list[str] = []
    combined = [*existing, *added]
    ids = [str(p.get("id")) for p in combined]
    if len(set(ids)) != len(ids):
        out.append("ID 중복")
    old_cands = {str(p.get("cand_id")) for p in existing if p.get("cand_id")}
    prefix = id_prefix(spec)
    for p in added:
        pid = p.get("id")
        if not str(pid).startswith(prefix):
            out.append(f"{pid}: ID 접두가 {prefix}가 아님")
        if p.get("answer_kind") != spec.answer_type:
            out.append(f"{pid}: answer_kind가 {spec.answer_type}가 아님")
        if str(p.get("cand_id")) in old_cands:
            out.append(f"{pid}: 후보 {p.get('cand_id')}가 기존 문항과 겹친다")
        reasons, _counted = _ROW_CHECKS[spec.answer_type](p, spec)
        out += reasons
    if len(combined) > spec.count:
        out.append(f"합친 문항 수 {len(combined)} > {spec.count}")
    counts = {level: 0 for level in spec.difficulty}
    for p in combined:
        level = p.get("difficulty")
        if level in counts:
            counts[level] += 1
        else:
            out.append(f"{p.get('id')}: 난이도 {level!r}")
    for level, n in sorted(counts.items()):
        if n > spec.difficulty[level]:
            out.append(f"난이도 {level}: 합친 {n}개 > 스펙 {spec.difficulty[level]}개")
    if len(combined) == spec.count and counts != spec.difficulty:
        out.append(f"합친 난이도 분포 {counts} != {spec.difficulty}")
    return out


def run_append(
    existing_text: str,
    provenance: dict[str, Any],
    candidates: Sequence[dict[str, Any]],
    consensus: set[str],
    decisions: Decisions,
    spec: Spec,
    today: str,
    *,
    candidates_path: Path,
    extra_round_dir: Path | None = None,
) -> AppendResult:
    """이어 붙이기 한 회차 — 합친 문항과 새 사이드카를 돌려준다(파일은 쓰지 않는다 · 호출자가 쓴다).

    계약 위반은 `AppendError`(아무것도 쓰지 않음). 재실행 회차(`extra_round_dir`)를 함께 주면
    이 회차로 모자란 자리를 그 폴더의 후보로 더 채운다(`fill_from_extra_round` 그대로).
    """
    existing: list[dict[str, Any]] = json.loads(existing_text)
    if not isinstance(existing, list) or _dump_problems(existing) != existing_text:
        raise AppendError("기존 문항 파일 서식이 CLI 출력과 다르다 — 다시 쓰면 기존 줄도 바뀐다")
    blocked = existing_append_reasons(existing, spec)
    if blocked:
        raise AppendError(f"기존 문항에 이어 붙일 수 없다: {blocked[:5]}")
    cand_ids = {str(c["cand_id"]) for c in candidates}
    stray = sorted(cid for cid in cand_ids if not _EXTRA_ROUND_ID.fullmatch(cid))
    if stray:
        raise AppendError(
            "이어 붙이기 후보는 회차 ID(R<N>A-·R<N>B- · 파이프라인 --round N)여야 한다: "
            f"{stray[:5]}"
        )
    old_cands = {str(p.get("cand_id")) for p in existing if p.get("cand_id")}
    clash = sorted(cand_ids & old_cands)
    if clash:
        raise AppendError(f"기존 문항의 후보 ID와 겹친다(다른 --round로 다시 돈다): {clash[:5]}")
    prior = Selection(
        chosen=list(existing), shortfall={}, skipped=[], by_source={"consensus": 0, "saved": 0}
    )
    selection = select(candidates, consensus, set(decisions.saved), spec, prior=prior)
    extra: dict[str, Any] | None = None
    if extra_round_dir is not None:
        filled = fill_from_extra_round(
            extra_round_dir, selection, candidates, spec, decisions.minutes
        )
        if isinstance(filled, str):
            raise AppendError(filled)
        selection, extra = filled
    new_cands = selection.chosen[len(existing) :]
    if not new_cands:
        raise AppendError(f"새로 고른 문항이 0개다(부족 {selection.shortfall}) — 쓸 것이 없다")
    prefix = id_prefix(spec)
    start = max(_id_number(str(p["id"]), prefix) or 0 for p in existing) + 1 if existing else 1
    ordered = sorted(new_cands, key=lambda c: (int(c["difficulty"]), str(c["cand_id"])))
    added = [
        problem_row(cand, spec, f"{prefix}{n:02d}") for n, cand in enumerate(ordered, start=start)
    ]
    problems_out = validate_append(existing, added, spec)
    if problems_out:
        raise AppendError(f"이어 붙인 결과 검사 실패: {problems_out[:5]}")
    combined = [*existing, *added]
    after = {level: 0 for level in spec.difficulty}
    for p in combined:
        after[int(p["difficulty"])] += 1
    rounds = list(provenance.get("append_rounds") or [])
    entry: dict[str, Any] = {
        "round": len(rounds) + 1,
        "date": today,
        "spec_version": spec.version,
        "spec_hash": spec.hash,
        "candidates": _rel(candidates_path),
        "record_count_before": provenance.get("record_count", len(existing)),
        "existing_problems": len(existing),
        "added": len(added),
        "record_count_after": len(combined),
        "added_ids": [str(p["id"]) for p in added],
        "added_cand_ids": [str(p["cand_id"]) for p in added],
        "chosen_from_consensus": selection.by_source.get("consensus", 0),
        "chosen_from_saved": selection.by_source.get("saved", 0),
        "saved_disagree": len(decisions.saved),
        "kiki_review_minutes": decisions.minutes,
        "kiki_review_minutes_note": (
            None
            if decisions.minutes is not None
            else "측정 실패 — 판정 글의 시작·종료 시각이 같다(실제 검토 시간을 알 수 없다)"
        ),
        "kiki_review_cap_minutes": REVIEW_CAP_MINUTES,
        "shortfall_by_difficulty": {str(k): v for k, v in selection.shortfall.items()},
        "difficulty_after": {str(k): v for k, v in sorted(after.items())},
        "difficulty_target": {str(k): v for k, v in sorted(spec.difficulty.items())},
    }
    if extra is not None:
        entry["extra_round"] = extra
    meta = dict(provenance)
    meta["record_count"] = len(combined)
    meta["append_rounds"] = [*rounds, entry]
    return AppendResult(problems=combined, added=added, selection=selection, provenance=meta)


def append_main(args: argparse.Namespace, spec: Spec) -> int:
    """`--append` 이어 붙이기. 거부는 exit 2(아무것도 쓰지 않음) · Kiki 판정 대기는 exit 3."""
    missing = [str(p) for p in (args.out, args.provenance) if not p.exists()]
    if missing:
        print(f"REVIEW_REFUSED --append는 기존 문항·출처 파일이 있어야 한다(없음): {missing}")
        return 2
    try:
        report: Any = json.loads(args.report.read_text(encoding="utf-8"))
        reviewed: dict[str, Any] = report["reviewed"]
        consensus = {cid for cid, v in reviewed.items() if v["bucket"] == "consensus"}
        disagree = {cid for cid, v in reviewed.items() if v["bucket"] == "disagree"}
        decisions = parse_decisions(args.decisions.read_text(encoding="utf-8"), disagree)
        candidates = load_candidates(args.candidates)
        provenance: Any = json.loads(args.provenance.read_text(encoding="utf-8"))
        if not isinstance(provenance, dict):
            raise AppendError("출처 사이드카가 키-값 표가 아니다")
        result = run_append(
            args.out.read_text(encoding="utf-8"),
            provenance,
            candidates,
            consensus,
            decisions,
            spec,
            datetime.now(UTC).date().isoformat(),
            candidates_path=args.candidates,
            extra_round_dir=args.extra_round,
        )
    except (AppendError, DecisionError, ValueError, FileNotFoundError, KeyError) as exc:
        text = str(exc)
        shown = (
            text if text.startswith("REVIEW_") else f"REVIEW_REFUSED {type(exc).__name__}: {text}"
        )
        print(shown)
        return 3 if text.startswith("REVIEW_WAIT_KIKI") else 2
    args.out.write_text(_dump_problems(result.problems), encoding="utf-8")
    args.provenance.write_text(
        json.dumps(result.provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    last = result.provenance["append_rounds"][-1]
    print(
        f"REVIEW_APPEND_DONE existing={last['existing_problems']} added={last['added']} "
        f"total={last['record_count_after']} consensus_used={last['chosen_from_consensus']} "
        f"saved_used={last['chosen_from_saved']} "
        f"shortfall_by_level={result.selection.shortfall} ids={last['added_ids'][:1]}…"
        f"{last['added_ids'][-1:]}"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI — `python -m golden.content.review --decisions <판정 파일>`(S39 확정) ·
    `--spec golden/content/spec_linear_ineq.yaml`(S58 · 범위 답 단원 확정) ·
    `--regenerate SE-06`(S48 결함 자리 교체 — 대상 ID 접두·회차 폴더는 스펙 단원을 따른다 ·
    일차부등식이면 `--regenerate LI-24 --round 3` · S59 ⑫).

    경로 칸(`--decisions`·`--report`·`--candidates`·`--out`·`--provenance`)을 주지 않으면 스펙의
    단원으로 정한다(`unit_paths` — 연립 스펙이면 2단계 경로 그대로)."""
    parser = argparse.ArgumentParser(description="S39·S58 불일치 검토 반영 · 30개 확정")
    parser.add_argument("--spec", type=Path, default=SPEC_PATH)
    parser.add_argument("--decisions", type=Path, default=None, help="기본: 단원 폴더의 판정 파일")
    parser.add_argument("--report", type=Path, default=None, help="기본: 단원 폴더의 검증 보고")
    parser.add_argument("--candidates", type=Path, default=None, help="기본: 단원 폴더의 후보")
    parser.add_argument("--out", type=Path, default=None, help="기본: 단원 폴더의 problems.json")
    parser.add_argument(
        "--provenance", type=Path, default=None, help="기본: 단원 폴더의 problems_provenance.json"
    )
    parser.add_argument("--force", action="store_true", help="이미 있는 문항 파일을 덮어쓴다")
    parser.add_argument(
        "--append",
        action="store_true",
        help="이어 붙이기(S76G) — 기존 문항을 그대로 두고 스펙 count까지 모자란 수만 새 후보에서 "
        "골라 ID를 이어 붙인다(--candidates·--report·--decisions는 이번 회차 폴더의 파일)",
    )
    parser.add_argument(
        "--regenerate",
        default=None,
        help="결함 자리 교체(S48) — 대상 ID(SE-06,SE-11 · 일차부등식 스펙이면 LI-24). "
        "회차 폴더의 후보·검증 보고·판정을 읽어 같은 ID로 교체하고 "
        "교체 전 문항은 보관 폴더로 옮긴다",
    )
    parser.add_argument("--round", type=int, default=1, help="재생성 회차(S48)")
    parser.add_argument(
        "--regen-dir",
        type=Path,
        default=None,
        help="회차 폴더(기본: golden/content/<단원>/regen/r<회차>)",
    )
    parser.add_argument("--archive-dir", type=Path, default=ARCHIVE_DIR)
    parser.add_argument(
        "--extra-round",
        type=Path,
        default=None,
        help="재실행 회차 폴더(S58) — 1회차로 모자란 자리만 이 폴더의 후보·보고·판정으로 채운다",
    )
    args = parser.parse_args(argv)
    spec = load_spec(args.spec)
    paths = unit_paths(spec)
    for name in ("decisions", "report", "candidates"):
        if getattr(args, name) is None:
            setattr(args, name, getattr(paths, name))
    args.out = args.out or paths.problems
    args.provenance = args.provenance or paths.provenance
    if args.append and (args.force or args.regenerate is not None):
        print("REVIEW_REFUSED --append는 --force·--regenerate와 함께 쓰지 않는다")
        return 2
    if args.regenerate is not None:
        return regen_main(args)
    if args.append:
        return append_main(args, spec)

    existing = [p for p in (args.out, args.provenance) if p.exists()]
    if existing and not args.force:
        print(f"REVIEW_REFUSED 이미 있다(덮어쓰지 않는다): {[str(p) for p in existing]}")
        return 2
    report: Any = json.loads(args.report.read_text(encoding="utf-8"))
    reviewed: dict[str, Any] = report["reviewed"]
    consensus = {cid for cid, v in reviewed.items() if v["bucket"] == "consensus"}
    disagree = {cid for cid, v in reviewed.items() if v["bucket"] == "disagree"}
    decisions = parse_decisions(args.decisions.read_text(encoding="utf-8"), disagree)
    candidates = load_candidates(args.candidates)
    selection = select(candidates, consensus, set(decisions.saved), spec)
    extra: dict[str, Any] | None = None
    if args.extra_round is not None:
        filled = fill_from_extra_round(
            args.extra_round, selection, candidates, spec, decisions.minutes
        )
        if isinstance(filled, str):
            print(filled)
            return 3 if filled.startswith("REVIEW_WAIT_KIKI") else 2
        selection, extra = filled
    problems = to_problems(selection.chosen, spec)
    today = datetime.now(UTC).date().isoformat()
    provenance = build_provenance(problems, spec, decisions, selection, today, extra)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(problems, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.provenance.write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    short = sum(selection.shortfall.values())
    minutes = "측정실패" if decisions.minutes is None else decisions.minutes
    if extra is not None:
        print(
            f"EXTRA_ROUND dir={args.extra_round} filled={extra['chosen']} "
            f"consensus_used={extra['chosen_from_consensus']} "
            f"saved_used={extra['chosen_from_saved']} "
            f"minutes={extra['kiki_review_minutes']} "
            f"minutes_total={extra['kiki_review_minutes_total']} within_cap={extra['within_cap']}"
        )
    print(
        f"REVIEW_DONE chosen={len(problems)} consensus_used={selection.by_source['consensus']} "
        f"saved_used={selection.by_source['saved']} saved_total={len(decisions.saved)} "
        f"minutes={minutes} shortfall={short} "
        f"shortfall_by_level={selection.shortfall} skipped={len(selection.skipped)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
