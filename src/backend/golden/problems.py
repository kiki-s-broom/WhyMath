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
    # S59(B1 3단원째): 중2 일차부등식 — S58 확정 30문항(답 유형 range)
    "linear_ineq": "problems_linear_ineq.json",
}

# 서버가 아는 단원 목록 환경변수(공유 계약 · 없으면 표의 전부 — S59부터 세 단원)
UNITS_ENV = "GOLDEN_UNITS"

# 혼합 세션 이름 → 번갈아 낼 단원 순서(설정 · S46). 커서를 단원 수로 나눈 나머지로 단원을 고른다
# (S59: 세 단원 순환 — 커서 0·3·6…는 첫 단원, 1·4·7…는 둘째, 2·5·8…는 셋째).
# 단원 하나짜리 세션은 이 표에 없다 — 그 단원 하나만 낸다(`session_units`).
# 적응형 선택(약한 단원 우선 등)은 넣지 않는다 — 번갈아만(지시문 S46 「하지 말 것」).
SESSION_MIXES: dict[str, tuple[str, ...]] = {
    "mixed": ("linear_fn", "sys_eq", "linear_ineq"),
}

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


def known_session_units() -> tuple[str, ...]:
    """세션을 열 때 받는 단원 값 — 아는 단원 + 구성 단원을 모두 아는 혼합 이름(S46).

    `GOLDEN_UNITS=linear_fn`처럼 한 단원만 켜 두면 `mixed`도 받지 않는다
    (빠진 단원 파일로 터지지 않게).
    """
    units = known_units()
    mixes = tuple(name for name, members in SESSION_MIXES.items() if set(members) <= set(units))
    return units + mixes


def session_units(session_unit: str) -> tuple[str, ...]:
    """세션 단원 값 → 이 세션이 내는 단원들(순서대로). 혼합 표에 없으면 그 단원 하나다."""
    return SESSION_MIXES.get(session_unit, (session_unit,))


def pick(session_unit: str, cursor: int) -> tuple[Problem, int, int]:
    """세션 cursor 위치의 문항 → (문항, 그 단원 안의 위치(0부터), 그 단원 문항 수).

    단원이 k개면 cursor % k로 단원을 고르고, cursor // k로 그 단원 안에서 순환한다(S46).
    단원 하나짜리 세션은 k=1이라 S41까지와 같다(cursor % 문항 수).
    """
    units = session_units(session_unit)
    items = load_problems(units[cursor % len(units)])
    position = (cursor // len(units)) % len(items)
    return items[position], position, len(items)


def find_problem(session_unit: str, problem_id: str) -> Problem | None:
    """이 세션이 내는 단원들의 문항 중 ID가 같은 것.

    없으면 None — 다른 단원 문항은 이 세션에 없다.
    """
    for unit in session_units(session_unit):
        for problem in load_problems(unit):
            if problem["id"] == problem_id:
                return problem
    return None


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
