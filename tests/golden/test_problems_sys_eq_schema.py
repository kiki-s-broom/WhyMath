"""S39 확정 문항 30개(단원 폴더 `units/sys_eq/problems.json` · S68R1 전 `golden/data/problems_sys_eq.json`)의
모양·재검산 동결(인용 F-Q2).

지시문 S39 할 일 3: 30개 · ID 중복 없음 · answer_kind=pair · answer 형식 "(a, b)" · equations 2개 ·
hint1에 정답 성분 미포함 · 난이도 분포 8/14/8 · source가 "pipeline:"으로 시작 · 문항마다 V2(sympy)
재검산 통과. 검사 본체는 `golden.content.review.validate_problems`(확정 직전에 CLI도 같은 검사를 쓴다)
이고, 이 테스트는 그것을 **실제 확정 파일**에 돌린다 — 파일이 손으로 바뀌면 여기서 빨강이 된다.
사이드카(`problems_provenance.json`)는 저작권 레일 세 칸과 개수 일치를 본다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from golden.content.review import unit_paths, validate_problems
from golden.content.spec import SPEC_PATH, load_spec

# S68R1: 확정 파일은 리뷰 CLI의 기본 경로 그대로(단원 폴더) — 옛 연립 상수는 지웠다
_PATHS = unit_paths(load_spec(SPEC_PATH))
PROBLEMS_PATH = _PATHS.problems
PROVENANCE_PATH = _PATHS.provenance


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def test_confirmed_file_passes_validate_problems() -> None:
    problems = _load(PROBLEMS_PATH)
    spec = load_spec(SPEC_PATH)
    assert len(problems) == spec.count == 30  # 이 회차는 미달 없이 30개(S39 보고)
    assert validate_problems(problems, spec) == []


def test_ids_run_se01_to_se30() -> None:
    problems = _load(PROBLEMS_PATH)
    assert [p["id"] for p in problems] == [f"SE-{n:02d}" for n in range(1, 31)]


def test_provenance_matches_and_keeps_copyright_rail() -> None:
    problems = _load(PROBLEMS_PATH)
    meta = _load(PROVENANCE_PATH)
    assert meta["record_count"] == len(problems)
    assert meta["license"] == "WHYMATH_GENERATED"
    assert meta["source_type"] == "자체생성"
    assert meta["generation_type"] == "FULLY_GENERATED"
    status = meta["review_status"]
    assert status["chosen_from_consensus"] + status["chosen_from_saved"] == len(problems)
    # 검토 시간이 없으면(시작=종료) 0분이 아니라 null + 사유로 남아야 한다
    if status["kiki_review_minutes"] is None:
        assert "측정 실패" in status["kiki_review_minutes_note"]
