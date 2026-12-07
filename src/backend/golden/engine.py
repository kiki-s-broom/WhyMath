"""골든 엔진 선택(S65) — `GOLDEN_ENGINE=core|legacy`(기본 core)로 api가 부를 엔진 하나를 고른다.

S66(2026-12-07): 2,160세션 × 두 엔진 비교가 세 단원 모두 기준 안이라(M1 차이 0 · M3 0.5%p 이내 ·
M2 0.2턴 이내 — `golden/reports_phase3/S66/보고.md`) 기본값을 core로 바꿨다. 옛 길로 돌리려면
`GOLDEN_ENGINE=legacy`로 띄운다(옛 분기 삭제는 S68).

- legacy(옛 길): `golden.problems`·`golden.grade`·`golden.tutor.build_user_prompt`·`golden.mastery`.
  데이터는 `golden/data/problems_*.json`. `GOLDEN_ENGINE=legacy`면 api의 S64까지 동작과 응답·기록이
  한 글자도 같다.
- core(새 길): `golden.core.loader.load_all()` → `read_problems(spec.root)`
  (단원 폴더 `units/<이름>/`)·`golden.core.grade.is_correct`·`golden.core.tutor.build_user_prompt`·
  `golden.core.mastery`.
  core 함수는 단원 이름을 모른다 — 단원은 `UnitSpec`으로만 넘어간다.
- 두 엔진 공통(이번 범위 밖 · 옛 것 그대로): 혼합 세션 표(`problems.SESSION_MIXES`)·서버가 받는 단원
  환경변수 이름(`GOLDEN_UNITS`)·학생 화면 모양(`problems.public_view`)·LLM 호출과 유출 검사
  (`golden.tutor.ask`)·T1 루브릭·T2 오개념 매칭·simple 숙련도(store)·응답 엔진 플래그
  `GOLDEN_MASTERY_ENGINE`.

플래그는 요청마다(호출 시점에) 읽는다 — 테스트·러너가 프로세스 안에서 바꾼다. 모르는 값은 기본값으로
조용히 넘어가지 않고 `UnknownEngineError`(ValueError)로 그 요청을 실패시킨다(앱 시작 시 `check()`도
같은 검사를 한 번 한다). 빈 문자열도 모르는 값이다 — 설정을 잘못 비운 것을 기본값으로 덮지 않는다.

캐싱하지 않는다(지시문 공통 규칙 4) — core는 요청마다 단원 폴더를 다시 읽는다.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from golden import grade, mastery, problems
from golden.core import grade as core_grade
from golden.core import mastery as core_mastery
from golden.core import tutor as core_tutor
from golden.core.contract import UnitSpec, read_problems
from golden.core.loader import load_all
from golden.store import TurnRow

# 플래그 환경변수와 엔진 이름(공유 계약 · S65)
ENGINE_ENV = "GOLDEN_ENGINE"
EngineName = Literal["legacy", "core"]
ENGINE_LEGACY: EngineName = "legacy"
ENGINE_CORE: EngineName = "core"
ENGINE_NAMES: tuple[EngineName, ...] = (ENGINE_LEGACY, ENGINE_CORE)

# 기본 엔진 — 새 길(S66 전환 · 2,160세션 × 두 엔진 차이가 기준 안). 옛 길은 GOLDEN_ENGINE=legacy
DEFAULT_ENGINE: EngineName = ENGINE_CORE

# 튜터 사용자 프롬프트를 만드는 함수(인자 없음) — `golden.tutor.ask(prompt_builder=…)`로 넘긴다
PromptBuilder = Callable[[], str]


class UnknownEngineError(ValueError):
    """`GOLDEN_ENGINE`가 core·legacy 어느 것도 아니다 — 설정 오류라 요청·앱 시작을 멈춘다."""


def engine_name(environ: Mapping[str, str] | None = None) -> EngineName:
    """지금 쓸 엔진 이름. 변수가 없으면 기본(core · S66), 정확히 `core`·`legacy`가 아니면 오류.

    `environ`을 주지 않으면 호출 시점의 `os.environ`을 읽는다.
    대소문자·앞뒤 공백도 고쳐 읽지 않는다.
    """
    raw = (os.environ if environ is None else environ).get(ENGINE_ENV)
    if raw is None:
        return DEFAULT_ENGINE
    for name in ENGINE_NAMES:
        if raw == name:
            return name
    raise UnknownEngineError(f"{ENGINE_ENV}={raw!r}는 모르는 엔진이다(받는 값: {ENGINE_NAMES})")


@dataclass(frozen=True)
class Item:
    """엔진이 고른 문항 1개.

    - `problem`: 옛 모양(키·값 전부 문자열 — 옛 `problems.load_problems`와 같은 변환). 학생 화면·
      store 기록·옛 함수(튜터 호출·T1·T2)에 넘긴다.
    - `unit`: 문항의 단원(legacy는 `problems.unit_of`, core는 단원 폴더 이름).
    - `source`: 그 엔진이 읽은 원본 문항 — 같은 엔진의 함수(채점·프롬프트)에만 넘긴다.
    - `spec`: core 엔진의 단원(legacy는 None).
    """

    problem: problems.Problem
    unit: str
    source: Mapping[str, Any]
    spec: UnitSpec | None = None


class GoldenEngine(Protocol):
    """api가 부르는 엔진 표면 — legacy·core가 같은 모양이다."""

    @property
    def name(self) -> EngineName: ...

    def known_session_units(self) -> tuple[str, ...]: ...

    def pick(self, session_unit: str, cursor: int) -> tuple[Item, int, int]: ...

    def find(self, session_unit: str, problem_id: str) -> Item | None: ...

    def is_correct(self, item: Item, student_text: str) -> bool: ...

    def prompt_builder(
        self, item: Item, history: Sequence[TurnRow], student_text: str
    ) -> PromptBuilder | None: ...

    def bkt_initial(self, unit: str) -> float: ...

    def bkt_update(self, prior: float, correct: bool, unit: str) -> float: ...


def _legacy_item(problem: problems.Problem) -> Item:
    """옛 문항 → Item(원본도 같은 문항)."""
    return Item(problem=problem, unit=problems.unit_of(problem), source=problem)


class LegacyEngine:
    """옛 길 — S64까지 api가 직접 부르던 함수를 그대로 부른다(동작 불변)."""

    @property
    def name(self) -> EngineName:
        """엔진 이름."""
        return ENGINE_LEGACY

    def known_session_units(self) -> tuple[str, ...]:
        """세션을 열 때 받는 단원 값(옛 `problems.known_session_units`)."""
        return problems.known_session_units()

    def pick(self, session_unit: str, cursor: int) -> tuple[Item, int, int]:
        """cursor 위치의 문항(옛 `problems.pick`)."""
        problem, position, total = problems.pick(session_unit, cursor)
        return _legacy_item(problem), position, total

    def find(self, session_unit: str, problem_id: str) -> Item | None:
        """이 세션 단원들의 문항 중 ID가 같은 것(옛 `problems.find_problem`)."""
        problem = problems.find_problem(session_unit, problem_id)
        return None if problem is None else _legacy_item(problem)

    def is_correct(self, item: Item, student_text: str) -> bool:
        """옛 채점기(`golden.grade.is_correct`)."""
        return grade.is_correct(item.problem, student_text)

    def prompt_builder(
        self, item: Item, history: Sequence[TurnRow], student_text: str
    ) -> PromptBuilder | None:
        """None — 튜터가 옛 `build_user_prompt`로 직접 만든다(S64까지와 같은 호출)."""
        return None

    def bkt_initial(self, unit: str) -> float:
        """그 단원 설정의 P(L0)(옛 `mastery.bkt_initial`)."""
        return mastery.bkt_initial(unit)

    def bkt_update(self, prior: float, correct: bool, unit: str) -> float:
        """그 단원 설정으로 BKT 1회(옛 `mastery.update`)."""
        return mastery.update(prior, correct, unit)


def _spec(specs: Mapping[str, UnitSpec], name: str) -> UnitSpec:
    """단원 폴더 이름 → UnitSpec. 폴더가 없으면 ValueError(옛 `problems_path`와 같은 종류).

    인자 이름이 `name`인 것은 S68 옛 길 삭제 때 단원 분기 grep에 걸리지 않게 하려는 것이다
    (단원 분기 아님).
    """
    if name not in specs:
        raise ValueError(f"모르는 단원: {name}")
    return specs[name]


def _core_problems(spec: UnitSpec) -> list[dict[str, Any]]:
    """단원 폴더의 문항(파일 순서). 비었으면 ValueError(옛 `load_problems`와 같다)."""
    items = read_problems(spec.root)
    if not items:
        raise ValueError(f"문항 파일이 비었거나 배열이 아니다: {spec.root}")
    return items


def legacy_view(source: Mapping[str, Any]) -> problems.Problem:
    """core 문항 → 옛 모양(키·값 전부 문자열). 옛 `problems.load_problems`의 변환과 같다."""
    return {str(k): str(v) for k, v in source.items()}


def _core_item(unit: str, spec: UnitSpec, source: Mapping[str, Any]) -> Item:
    """core 문항 → Item."""
    return Item(problem=legacy_view(source), unit=unit, source=source, spec=spec)


def _need_spec(item: Item) -> UnitSpec:
    """core Item의 단원. legacy Item이 core 엔진에 오면 부르는 쪽의 오류라 ValueError."""
    if item.spec is None:
        raise ValueError(f"core 엔진에 단원이 없는 문항이 왔다: {item.problem.get('id', '?')}")
    return item.spec


class CoreEngine:
    """새 길 — 단원 폴더(`units/`)와 core 함수. 혼합 표·`GOLDEN_UNITS` 규칙은 옛 길과 같다."""

    @property
    def name(self) -> EngineName:
        """엔진 이름."""
        return ENGINE_CORE

    def known_session_units(self) -> tuple[str, ...]:
        """세션을 열 때 받는 단원 값 — `load_all()`이 찾은 폴더 이름 기준.

        `GOLDEN_UNITS`(쉼표 목록 · 없으면 폴더 전부) 중 폴더가 있는 것만 받고,
        혼합 이름은 구성 단원이 모두 받을 때만 받는다
        (옛 `problems.known_session_units`와 같은 규칙 · 호출 시점에 읽는다).
        """
        found = tuple(load_all())
        raw = os.environ.get(problems.UNITS_ENV)
        names = [n.strip() for n in raw.split(",")] if raw else list(found)
        units = tuple(n for n in names if n in found)
        mixes = tuple(
            name for name, members in problems.SESSION_MIXES.items() if set(members) <= set(units)
        )
        return units + mixes

    def pick(self, session_unit: str, cursor: int) -> tuple[Item, int, int]:
        """cursor 위치의 문항 → (문항, 그 단원 안의 위치, 그 단원 문항 수).

        옛 `problems.pick`과 같은 규칙: 단원이 k개면 cursor % k로 단원,
        cursor // k로 그 단원 안을 순환한다.
        """
        units = problems.session_units(session_unit)
        unit = units[cursor % len(units)]
        spec = _spec(load_all(), unit)
        items = _core_problems(spec)
        position = (cursor // len(units)) % len(items)
        return _core_item(unit, spec, items[position]), position, len(items)

    def find(self, session_unit: str, problem_id: str) -> Item | None:
        """이 세션 단원들의 문항 중 ID가 같은 것(없으면 None — 다른 단원 문항은 이 세션에 없다)."""
        specs = load_all()
        for unit in problems.session_units(session_unit):
            spec = _spec(specs, unit)
            for source in _core_problems(spec):
                if source.get("id") == problem_id:
                    return _core_item(unit, spec, source)
        return None

    def is_correct(self, item: Item, student_text: str) -> bool:
        """core 비교기(`golden.core.grade.is_correct`)."""
        return core_grade.is_correct(_need_spec(item), item.source, student_text)

    def prompt_builder(
        self, item: Item, history: Sequence[TurnRow], student_text: str
    ) -> PromptBuilder | None:
        """core 프롬프트(`golden.core.tutor.build_user_prompt`)를 만드는 함수.

        튜터가 LLM을 실제로 부를 때만 부른다(가짜 LLM이면 옛 길처럼 프롬프트를 만들지 않는다 —
        만들다 실패해도 옛 길처럼 대체 문장으로 간다).
        """
        spec = _need_spec(item)
        source = item.source
        turns = list(history)

        def build() -> str:
            return core_tutor.build_user_prompt(spec, source, turns, student_text)

        return build

    def bkt_initial(self, unit: str) -> float:
        """core P(L0) — 단원 값은 쓰지 않는다(세 단원 같음 · core 상수)."""
        del unit
        return core_mastery.initial()

    def bkt_update(self, prior: float, correct: bool, unit: str) -> float:
        """core BKT 1회 — 단원 값은 쓰지 않는다(세 단원 같음 · core 상수)."""
        del unit
        return core_mastery.update(prior, correct)


def select(environ: Mapping[str, str] | None = None) -> GoldenEngine:
    """요청 1건이 쓸 엔진. 모르는 플래그 값이면 `UnknownEngineError`."""
    if engine_name(environ) == ENGINE_CORE:
        return CoreEngine()
    return LegacyEngine()


def check() -> EngineName:
    """앱 시작 시 검사 — 플래그 값이 맞는지, core면 단원 폴더가 하나 이상 있는지.

    엔진 이름을 돌려준다.

    요청마다 다시 읽으므로 이 검사는 빨리 멈추기 위한 것이다(나중에 값이 바뀌면 그 요청이 판정한다).
    """
    name = engine_name()
    if name == ENGINE_CORE and not load_all():
        raise FileNotFoundError("core 엔진인데 단원 폴더가 하나도 없다")
    return name
