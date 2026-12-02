"""골든 패스 문항 공급(GP-2) — golden/data/problems_linear_fn.json 30문항을 순서대로 낸다."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

# 저장소 루트 기준 문항 폴더 — parents[3] = src/backend/golden → src/backend → src → 저장소 루트
DATA_DIR = Path(__file__).resolve().parents[3] / "golden" / "data"

# 기본 단원(옛 클라이언트는 unit을 보내지 않는다 — 일차함수 그대로)
DEFAULT_UNIT = "linear_fn"

# 단원 → 문항 파일(설정 · 분기 장부 B1 · S41). 세 번째 단원은 이 표에 한 줄을 더한다.
UNIT_PROBLEM_FILES: dict[str, str] = {
    "linear_fn": "problems_linear_fn.json",
    "sys_eq": "problems_sys_eq.json",
}

# 서버가 아는 단원 목록 환경변수(공유 계약 · 기본 "linear_fn,sys_eq")
UNITS_ENV = "GOLDEN_UNITS"

# 일차함수 문항 파일(1단계부터의 이름 — 옛 호출부·테스트가 쓴다)
PROBLEMS_PATH = DATA_DIR / UNIT_PROBLEM_FILES[DEFAULT_UNIT]

# 문항 1건 = 공유 계약의 문항 JSON 스키마(id·stem·answer·answer_kind·hint1·concept·source)
Problem = dict[str, str]


def known_units() -> tuple[str, ...]:
    """서버가 받는 단원 — `GOLDEN_UNITS`(쉼표 목록 · 없으면 표의 전부) 중 표에 있는 것만.

    호출 시점에 읽는다(테스트가 수집 뒤에 바꾼다). 표에 없는 이름은 버린다 — 파일이 없는 단원을
    받으면 GP-2에서 터지기 때문이다.
    """
    raw = os.environ.get(UNITS_ENV)
    names = [n.strip() for n in raw.split(",")] if raw else list(UNIT_PROBLEM_FILES)
    return tuple(n for n in names if n in UNIT_PROBLEM_FILES)


def problems_path(unit: str = DEFAULT_UNIT) -> Path:
    """단원의 문항 파일 경로. 모르는 단원이면 ValueError."""
    if unit not in UNIT_PROBLEM_FILES:
        raise ValueError(f"모르는 단원: {unit}")
    return DATA_DIR / UNIT_PROBLEM_FILES[unit]


def unit_of(problem: Problem) -> str:
    """문항의 단원 — 연립 문항 JSON의 `unit` 칸, 칸이 없으면 기본 단원(일차함수 문항은 칸이 없다).

    S43: 튜터 용어 블록(B3)·오개념 매칭(B4)이 문항 단위로 단원을 읽는다.
    혼합 세션에서도 문항의 단원이 맞는 값이다.
    값을 읽기만 하고 단원으로 갈라지지 않는다.
    """
    return problem.get("unit") or DEFAULT_UNIT


def load_problems(unit: str = DEFAULT_UNIT) -> list[Problem]:
    """단원의 문항 파일을 읽어 문항 목록을 돌려준다(파일 순서 그대로 · 기본은 일차함수)."""
    path = problems_path(unit)
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"문항 파일이 비었거나 배열이 아니다: {path}")
    return [{str(k): str(v) for k, v in item.items()} for item in raw]


def public_view(problem: Problem, index: int, total: int) -> dict[str, object]:
    """학생에게 내보낼 모양 — 정답·힌트는 빼고, GOLDEN_TEST_MODE=1일 때만 `_test_answer`를 붙인다.

    환경변수는 import 시점이 아니라 호출 시점에 읽는다(테스트 픽스처가 수집 뒤에 켜기 때문).
    """
    view: dict[str, object] = {
        "id": problem["id"],
        "stem": problem["stem"],
        "index": index,
        "total": total,
    }
    if os.environ.get("GOLDEN_TEST_MODE") == "1":
        view["_test_answer"] = problem["answer"]
    return view
