"""S58 확정 문항 30개(단원 폴더 `units/linear_ineq/problems.json` · S68R1 전 `golden/data/problems_linear_ineq.json`)의
모양·재검산 동결(인용 F-Q2).

지시문 S58 할 일 ①: 30개 · ID `LI-01`~`LI-30` · answer_kind=range · answer `x <op> <정수>` 꼴 ·
inequality 있음 · hint1에 경계값 미포함 · 난이도 분포 8/14/8 · source가 "pipeline:"으로 시작 ·
문항마다 V2(sympy) 재검산 통과. 검사 본체는 `golden.content.review.validate_problems`(range 분기)이고,
이 테스트는 그것을 **실제 확정 파일**에 돌린다 — 파일이 손으로 바뀌면 여기서 빨강이 된다.
확정 파일은 Kiki 불일치 검토 뒤에 생긴다 — 그 전에는 사유를 밝히고 건너뛴다(통과로 위장하지 않는다).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from golden.content.review import unit_paths, validate_problems
from golden.content.spec import REPO_ROOT, load_spec

_SPEC = load_spec(REPO_ROOT / "golden" / "content" / "spec_linear_ineq.yaml")
_PATHS = unit_paths(_SPEC)

pytestmark = pytest.mark.skipif(
    not _PATHS.problems.exists(),
    reason="problems_linear_ineq.json 아직 없음 — Kiki 불일치 검토 뒤 review --spec이 쓴다(S58)",
)


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def test_confirmed_file_passes_validate_problems() -> None:
    problems = _load(_PATHS.problems)
    # S77: 4단계가 31~60을 뒤에 이어 붙였다. S58 확정분(앞 30개)은 3단계 스펙(30개)으로 그대로 검사하고,
    # 파일 전체(60개)는 4단계 스펙(`golden/pilot/content/spec_linear_ineq.yaml` · 60개 · 16/28/16)으로 본다
    assert _SPEC.count == 30
    assert validate_problems(problems[: _SPEC.count], _SPEC) == []
    pilot = load_spec(REPO_ROOT / "golden" / "pilot" / "content" / "spec_linear_ineq.yaml")
    assert len(problems) == pilot.count == 60
    assert validate_problems(problems, pilot) == []


def test_ids_run_li01_to_li30() -> None:
    problems = _load(_PATHS.problems)
    # S77: LI-01~LI-30(S58) 뒤에 LI-31~LI-60(4단계 이어 붙이기)이 이어진다
    assert [p["id"] for p in problems] == [f"LI-{n:02d}" for n in range(1, 61)]


def test_provenance_matches_and_keeps_copyright_rail() -> None:
    problems = _load(_PATHS.problems)
    meta = _load(_PATHS.provenance)
    assert meta["record_count"] == len(problems)
    assert meta["corpus_name"] == "problems_linear_ineq"
    assert meta["license"] == "WHYMATH_GENERATED"
    assert meta["source_type"] == "자체생성"
    assert meta["generation_type"] == "FULLY_GENERATED"
    status = meta["review_status"]
    # S77: `review_status`·`answer_signs`는 S58 확정분(앞 30개)을, `append_rounds`는 이어 붙인 회차를
    # 적는다 — 앞 개수는 S58 확정분 수와 같고, 회차 기록을 합하면 파일 전체 수와 같다
    rounds = meta["append_rounds"]
    first = status["chosen_from_consensus"] + status["chosen_from_saved"]
    assert first == rounds[0]["record_count_before"] == 30
    added = sum(r["chosen_from_consensus"] + r["chosen_from_saved"] for r in rounds)
    assert added == sum(r["added"] for r in rounds)
    assert first + added == len(problems)
    assert sum(meta["answer_signs"].values()) == first
    if status["kiki_review_minutes"] is None:
        assert "측정 실패" in status["kiki_review_minutes_note"]
