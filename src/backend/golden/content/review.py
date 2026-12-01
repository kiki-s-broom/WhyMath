"""불일치 검토 반영 · 30개 확정 — Kiki 판정을 읽어 `problems_sys_eq.json`을 쓴다(S39 · 인용 F-Q2).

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
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from golden.content.spec import REPO_ROOT, SPEC_PATH, Spec, load_spec
from golden.content.verify import coefficient_key, load_candidates, v2_reasons

CANDIDATES_PATH = REPO_ROOT / "golden" / "content" / "candidates.jsonl"
REPORT_PATH = REPO_ROOT / "golden" / "content" / "verify_report.json"
DECISIONS_PATH = REPO_ROOT / "golden" / "content" / "review_decisions.txt"
PROBLEMS_PATH = REPO_ROOT / "golden" / "data" / "problems_sys_eq.json"
PROVENANCE_PATH = REPO_ROOT / "golden" / "data" / "problems_sys_eq_provenance.json"

REVIEW_CAP_MINUTES = 30  # Kiki 검토 상한(공유 계약 메트릭 「검토 시간」)
ID_PREFIX = "SE-"

# 단원 개념 코드 — 그래프·교점 문항은 [9수02-18], 그 밖은 [9수02-13](스펙 standards)
_GRAPH_WORDS = re.compile(r"그래프|교점|교차점|만나는 점")

# 판정 파일 줄: "시작: <ISO 시각>" · "종료: <ISO 시각>" · "살림: A-001 B-002 …" · "탈락: …"
_LINE = re.compile(r"^\s*(시작|종료|살림|탈락)\s*[:：]\s*(.*)$")
_CAND_ID = re.compile(r"\b[AB]-\d{3}\b")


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
    for raw in text.splitlines():
        if raw.lstrip().startswith("#"):
            continue
        m = _LINE.match(raw)
        if not m:
            continue
        key, value = m.group(1), m.group(2).strip()
        if key in ("시작", "종료"):
            found[key] = value
        elif key == "살림":
            saved |= set(_CAND_ID.findall(value))
        else:
            rejected |= set(_CAND_ID.findall(value))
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


def _answer_tokens(cand: dict[str, Any]) -> list[str]:
    return [str(a).strip() for a in cand["answer"]]


_HINT_NUMBER = re.compile(r"(?<![\d.])-?\d+(?:/\d+)?(?![\d.])")


def hint_leaks_answer(cand: dict[str, Any]) -> bool:
    """힌트에 정답 성분(x 값 또는 y 값)과 **값이 같은** 수가 있는가(부호 포함 · 분수 포함).

    `-3`은 3과 다른 수라 걸리지 않는다. 우연히 같은 값(곱하는 수 6과 해 y=6)도 걸린다 —
    정답 성분은 값으로 본다 — 우연히 같은 값도 걸러
    "hint1에 정답 성분 미포함"을 느슨하게 하지 않는다.
    """
    hint = str(cand.get("hint1") or "")
    answers = {Fraction(t.replace(" ", "")) for t in _answer_tokens(cand)}
    return any(Fraction(n) in answers for n in _HINT_NUMBER.findall(hint))


def concept_of(cand: dict[str, Any]) -> str:
    """성취기준 코드 — 그래프·교점을 묻는 문항은 [9수02-18], 그 밖은 [9수02-13]."""
    return "[9수02-18]" if _GRAPH_WORDS.search(str(cand.get("stem") or "")) else "[9수02-13]"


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
) -> Selection:
    """합의 통과 → 살린 불일치 순(각각 cand_id 순)으로 난이도별 목표 수까지 고른다."""
    by_id = {str(c["cand_id"]): c for c in candidates}
    chosen: list[dict[str, Any]] = []
    keys: set[frozenset[tuple[int | str, ...]]] = set()
    skipped: list[tuple[str, str]] = []
    shortfall: dict[int, int] = {}
    by_source = {"consensus": 0, "saved": 0}
    picked = {level: 0 for level in spec.difficulty}
    # 합의 통과를 모든 난이도에서 먼저 채운 뒤 살린 불일치로 넘어간다 — 같은 식 중복이 있으면
    # 합의 통과 쪽이 남는다(난이도 순서가 우선순위를 뒤집지 않게)
    for source, pool in (("consensus", consensus), ("saved", saved)):
        for cid in sorted(pool):
            cand = by_id[cid]
            level = cand.get("difficulty")
            if level not in picked or picked[level] >= spec.difficulty[level]:
                continue
            key = coefficient_key(list(cand["equations"]))
            if key in keys:
                skipped.append((cid, "이미 고른 문항과 식이 같다"))
                continue
            if hint_leaks_answer(cand):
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


def to_problems(chosen: Sequence[dict[str, Any]], spec: Spec) -> list[dict[str, Any]]:
    """고른 후보 → 문항(공유 계약 7칸 + 2단계 칸). 난이도·cand_id 순으로 SE-01부터 번호."""
    ordered = sorted(chosen, key=lambda c: (int(c["difficulty"]), str(c["cand_id"])))
    problems: list[dict[str, Any]] = []
    for i, cand in enumerate(ordered, start=1):
        for reason in v2_reasons(cand, spec):  # 확정 직전 재검산(할 일 3)
            raise ValueError(f"{cand['cand_id']} 재검산 실패: {reason}")
        x, y = _answer_tokens(cand)
        problems.append(
            {
                "id": f"{ID_PREFIX}{i:02d}",
                "stem": cand["stem"],
                "answer": f"({x}, {y})",
                "answer_kind": "pair",
                "hint1": cand["hint1"],
                "concept": concept_of(cand),
                "source": f"pipeline:{cand['gen_model']}:{cand['cand_id']}",
                "unit": spec.unit,
                "equations": list(cand["equations"]),
                "difficulty": int(cand["difficulty"]),
                "misconception_ids": list(cand["misconception_ids"]),
                "cand_id": cand["cand_id"],
            }
        )
    return problems


_PAIR_ANSWER = re.compile(r"^\((-?\d+(?:/\d+)?), (-?\d+(?:/\d+)?)\)$")


def validate_problems(problems: Sequence[dict[str, Any]], spec: Spec) -> list[str]:
    """확정 문항 파일 검사(할 일 3 · 스키마 테스트가 부른다) — 위반 사유 목록(없으면 빈 목록).

    개수·ID 중복·`answer_kind=pair`·`answer` 꼴 `(a, b)`·`equations` 2개·힌트에 정답 성분 없음 ·
    난이도 분포가 스펙과 같음 · `source`가 `pipeline:`으로 시작 · SymPy 재검산(V2).
    """
    out: list[str] = []
    if len(problems) != spec.count:
        out.append(f"문항 수 {len(problems)} != {spec.count}")
    ids = [str(p.get("id")) for p in problems]
    if len(set(ids)) != len(ids):
        out.append("ID 중복")
    counts = {level: 0 for level in spec.difficulty}
    for p in problems:
        pid = p.get("id")
        if p.get("answer_kind") != "pair":
            out.append(f"{pid}: answer_kind가 pair가 아님")
        m = _PAIR_ANSWER.match(str(p.get("answer")))
        if not m:
            out.append(f"{pid}: answer 꼴이 (a, b)가 아님")
            continue
        if not isinstance(p.get("equations"), list) or len(p["equations"]) != 2:
            out.append(f"{pid}: equations가 2개가 아님")
            continue
        if not str(p.get("source", "")).startswith("pipeline:"):
            out.append(f"{pid}: source가 pipeline:으로 시작하지 않음")
        as_cand = {**p, "answer": [m.group(1), m.group(2)]}
        if hint_leaks_answer(as_cand):
            out.append(f"{pid}: 힌트에 정답 성분")
        out += [f"{pid}: 재검산 {r}" for r in v2_reasons(as_cand, spec)]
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
) -> dict[str, Any]:
    """사이드카 — 옛 문제은행 폴더 관례의 칸 + 2단계 검토 기록(공통 규칙 10)."""
    prov = dict(spec.raw.get("provenance") or {})
    return {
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
        "corpus_name": "problems_sys_eq",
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


def main(argv: Sequence[str] | None = None) -> int:
    """CLI — `python -m golden.content.review --decisions <판정 파일>`."""
    parser = argparse.ArgumentParser(description="S39 불일치 검토 반영 · 30개 확정")
    parser.add_argument("--decisions", type=Path, default=DECISIONS_PATH)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    parser.add_argument("--candidates", type=Path, default=CANDIDATES_PATH)
    parser.add_argument("--spec", type=Path, default=SPEC_PATH)
    parser.add_argument("--out", type=Path, default=PROBLEMS_PATH)
    parser.add_argument("--provenance", type=Path, default=PROVENANCE_PATH)
    parser.add_argument("--force", action="store_true", help="이미 있는 문항 파일을 덮어쓴다")
    args = parser.parse_args(argv)

    existing = [p for p in (args.out, args.provenance) if p.exists()]
    if existing and not args.force:
        print(f"REVIEW_REFUSED 이미 있다(덮어쓰지 않는다): {[str(p) for p in existing]}")
        return 2
    spec = load_spec(args.spec)
    report: Any = json.loads(args.report.read_text(encoding="utf-8"))
    reviewed: dict[str, Any] = report["reviewed"]
    consensus = {cid for cid, v in reviewed.items() if v["bucket"] == "consensus"}
    disagree = {cid for cid, v in reviewed.items() if v["bucket"] == "disagree"}
    decisions = parse_decisions(args.decisions.read_text(encoding="utf-8"), disagree)
    candidates = load_candidates(args.candidates)
    selection = select(candidates, consensus, set(decisions.saved), spec)
    problems = to_problems(selection.chosen, spec)
    today = datetime.now(UTC).date().isoformat()
    provenance = build_provenance(problems, spec, decisions, selection, today)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(problems, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.provenance.write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    short = sum(selection.shortfall.values())
    minutes = "측정실패" if decisions.minutes is None else decisions.minutes
    print(
        f"REVIEW_DONE chosen={len(problems)} consensus_used={selection.by_source['consensus']} "
        f"saved_used={selection.by_source['saved']} saved_total={len(decisions.saved)} "
        f"minutes={minutes} shortfall={short} "
        f"shortfall_by_level={selection.shortfall} skipped={len(selection.skipped)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
