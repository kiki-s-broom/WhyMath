"""골든 패스 문항 공급(GP-2) — 단원 폴더(`units/<이름>/` · core 로더) 위의 옛 모양 보기와
세션 단원 규칙.

S68(옛 분기 삭제): 옛 경로 표(`UNIT_PROBLEM_FILES` → `golden/data/problems_*.json`)와 옛 고르기 함수
(`pick`·`find_problem` — 같은 규칙이 `golden.engine.CoreEngine`에 있다)를 지웠다. 문항은 이제
단원 폴더 하나에서만 읽는다(`golden.core.loader.load_all` → `golden.core.contract.read_problems`).

이 모듈에 남은 것(core에 같은 역할이 없어 지우지 않았다 — `golden/LATER.md` S68 줄):
- 혼합 세션 표(`SESSION_MIXES`)·서버가 받는 단원 환경변수(`GOLDEN_UNITS`)·옛 클라이언트 기본 단원
  (`DEFAULT_UNIT`) — 세션 규칙이지 단원 데이터가 아니다.
- 학생 화면 모양(`public_view`) — api 응답 계약.
- 옛 모양 보기(`as_problem` · 값 전부 문자열) — store 기록·튜터 호출·T1·T2·시뮬레이터가 이
  모양을 쓴다.
- 채점 한 줄(`is_correct`) — core 비교기(`golden.core.grade.is_correct`)에 문항 단원의 `UnitSpec`을
  붙여 부르는 얇은 길이다(비교 규칙은 core에만 있다).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from golden.core import grade as core_grade
from golden.core.contract import UnitSpec, read_problems
from golden.core.loader import load_all

# 기본 단원(옛 클라이언트는 unit을 보내지 않는다 — 일차함수 그대로)
DEFAULT_UNIT = "linear_fn"

# 서버가 아는 단원 목록 환경변수(공유 계약 · 없으면 단원 폴더 전부)
UNITS_ENV = "GOLDEN_UNITS"

# 혼합 세션 이름 → 번갈아 낼 단원 순서(설정 · S46). 커서를 단원 수로 나눈 나머지로 단원을 고른다
# (S59: 세 단원 순환 — 커서 0·3·6…는 첫 단원, 1·4·7…는 둘째, 2·5·8…는 셋째).
# 단원 하나짜리 세션은 이 표에 없다 — 그 단원 하나만 낸다(`session_units`).
# 적응형 선택(약한 단원 우선 등)은 넣지 않는다 — 번갈아만(지시문 S46 「하지 말 것」).
SESSION_MIXES: dict[str, tuple[str, ...]] = {
    "mixed": ("linear_fn", "sys_eq", "linear_ineq"),
}

# 문항 1건 = 공유 계약의 문항 JSON 스키마(id·stem·answer·answer_kind·hint1·concept·source)를
# 값 전부 문자열로 본 옛 모양
Problem = dict[str, str]


def unit_spec(unit: str) -> UnitSpec:
    """단원 폴더 이름 → `UnitSpec`. 폴더가 없으면 ValueError(옛 `problems_path`와 같은 종류).

    부를 때마다 단원 폴더를 다시 읽는다(캐싱 금지 · 지시문 공통 규칙 4).
    """
    try:
        return load_all()[unit]
    except KeyError:
        raise ValueError(f"모르는 단원: {unit}") from None


def known_units() -> tuple[str, ...]:
    """서버가 받는 단원 — `GOLDEN_UNITS`(쉼표 목록 · 없으면 폴더 전부) 중 단원 폴더가 있는 것만.

    호출 시점에 읽는다(테스트가 수집 뒤에 바꾼다). 폴더가 없는 이름은 버린다 — 문항 파일이 없는
    단원을 받으면 GP-2에서 터지기 때문이다.
    """
    found = tuple(load_all())
    raw = os.environ.get(UNITS_ENV)
    names = [n.strip() for n in raw.split(",")] if raw else list(found)
    return tuple(n for n in names if n in found)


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


def as_problem(source: Mapping[str, Any]) -> Problem:
    """단원 폴더의 원본 문항 → 옛 모양(키·값 전부 문자열 · 1단계부터의 변환 그대로)."""
    return {str(k): str(v) for k, v in source.items()}


def load_problems(unit: str = DEFAULT_UNIT) -> list[Problem]:
    """단원 폴더의 문항을 옛 모양으로(파일 순서 그대로 · 기본은 일차함수). 비었으면 ValueError."""
    spec = unit_spec(unit)
    items = read_problems(spec.root)
    if not items:
        raise ValueError(f"문항 파일이 비었거나 배열이 아니다: {spec.root}")
    return [as_problem(item) for item in items]


def unit_of(problem: Mapping[str, Any]) -> str:
    """문항의 단원 — 문항 JSON의 `unit` 칸, 칸이 없으면 기본 단원(일차함수 문항은 칸이 없다).

    값을 읽기만 하고 단원으로 갈라지지 않는다(T2 매칭표·채점 한 줄이 단원 폴더를 찾는 열쇠).
    """
    return str(problem.get("unit") or DEFAULT_UNIT)


def is_correct(problem: Mapping[str, Any], student_text: str) -> bool:
    """학생 답이 정답인지 — core 비교기에 문항 단원(`unit_of`)의 `UnitSpec`을 붙여 부른다.

    비교 규칙·파싱 실패 처리(오답 + 예외 타입명 로그)는 `golden.core.grade.is_correct` 그대로다.
    """
    return core_grade.is_correct(unit_spec(unit_of(problem)), problem, student_text)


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
