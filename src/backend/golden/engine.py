"""골든 엔진 — api가 부르는 문항 고르기·채점·튜터 프롬프트·bkt 섀도 계산(S65 → S68 core 하나).

S65는 `GOLDEN_ENGINE=core|legacy` 플래그로 두 엔진 중 하나를 골랐다. S66(2,160세션 × 두 엔진
비교가 세 단원 모두 기준 안)에서 기본값을 core로 바꿨고, S68(옛 분기 삭제)에서 옛 길
(`LegacyEngine`)과 플래그를 지웠다. 이제 엔진은 core 하나다.

- 문항: `golden.core.loader.load_all()` → `read_problems(spec.root)`(단원 폴더 `units/<이름>/`).
- 채점: `golden.core.grade.is_correct` · 튜터 프롬프트: `golden.core.tutor.build_user_prompt` ·
  bkt: `golden.core.mastery`. core 함수는 단원 이름을 모른다 — 단원은 `UnitSpec`으로만 넘어간다.
- 엔진 밖(옛 것 그대로 · core에 같은 역할이 없다): 혼합 세션 표(`problems.session_mixes`)·
  서버가 받는 단원 환경변수(`GOLDEN_UNITS`)·학생 화면 모양(`problems.public_view`)·
  LLM 호출과 유출 검사(`golden.tutor.ask`)·T1 루브릭·T2 오개념 매칭·simple 숙련도(store)·
  응답 엔진 플래그 `GOLDEN_MASTERY_ENGINE`.

플래그 삭제(S68 · 지시 「`legacy` 값을 넣으면 에러」): `GOLDEN_ENGINE`이 **어떤 값으로든** 설정돼
있으면 `RemovedEngineFlagError`(ValueError)로 그 요청을 실패시키고, 앱 시작 시 `check()`도 같은
검사로 멈춘다.
`core`도 거부하는 이유: 없어진 설정을 조용히 받아 주면 낡은 런북·환경이 「core를 골랐다」고 믿은 채
남는다. 값이 무엇이든 「이 플래그는 없다」를 한 번 보게 한다(`golden/DECISIONS_AUTO.md` S68 줄).
플래그는 요청마다(호출 시점에) 읽는다 — 테스트·러너가 프로세스 안에서 바꾼다.

캐싱하지 않는다(지시문 공통 규칙 4) — 요청마다 단원 폴더를 다시 읽는다.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from golden import problems
from golden.core import grade as core_grade
from golden.core import mastery as core_mastery
from golden.core import tutor as core_tutor
from golden.core.contract import UnitSpec, read_problems
from golden.core.loader import load_all
from golden.store import TurnRow

# 지운 플래그의 환경변수 이름(S65 → S68 삭제) — 값이 있으면 오류다
ENGINE_ENV = "GOLDEN_ENGINE"

# 엔진 이름 — 시뮬레이터 run_meta·요약 줄에 남는 기록값(엔진은 이것 하나뿐이다)
ENGINE_CORE = "core"

# 튜터 사용자 프롬프트를 만드는 함수(인자 없음) — `golden.tutor.ask(prompt_builder=…)`로 넘긴다
PromptBuilder = Callable[[], str]


class RemovedEngineFlagError(ValueError):
    """`GOLDEN_ENGINE`가 설정돼 있다 — 플래그는 S68에서 지웠다(옛 길 없음).

    요청·앱 시작을 멈춘다.
    """


def reject_removed_flag(environ: Mapping[str, str] | None = None) -> None:
    """`GOLDEN_ENGINE`가 있으면(값이 무엇이든 · 빈 문자열 포함) `RemovedEngineFlagError`.

    `environ`을 주지 않으면 호출 시점의 `os.environ`을 읽는다.
    """
    raw = (os.environ if environ is None else environ).get(ENGINE_ENV)
    if raw is not None:
        raise RemovedEngineFlagError(
            f"{ENGINE_ENV}={raw!r}: 엔진 플래그는 S68에서 지웠다 — 옛 길(legacy)은 없고 엔진은 "
            f"core 하나다. 환경변수 {ENGINE_ENV}를 지우고 다시 띄운다"
        )


@dataclass(frozen=True)
class Item:
    """엔진이 고른 문항 1개.

    - `problem`: 옛 모양(키·값 전부 문자열 · `problems.as_problem`). 학생 화면·store 기록·튜터 호출·
      T1·T2에 넘긴다.
    - `unit`: 문항이 있는 단원 폴더 이름.
    - `source`: 단원 폴더의 원본 문항 — core 함수(채점·프롬프트)에만 넘긴다.
    - `spec`: 그 단원의 `UnitSpec`.
    """

    problem: problems.Problem
    unit: str
    source: Mapping[str, Any]
    spec: UnitSpec


def _spec(specs: Mapping[str, UnitSpec], unit: str) -> UnitSpec:
    """단원 폴더 이름 → UnitSpec. 폴더가 없으면 ValueError(옛 `problems_path`와 같은 종류)."""
    try:
        return specs[unit]
    except KeyError:
        raise ValueError(f"모르는 단원: {unit}") from None


def _core_problems(spec: UnitSpec) -> list[dict[str, Any]]:
    """단원 폴더의 문항(파일 순서). 비었으면 ValueError."""
    items = read_problems(spec.root)
    if not items:
        raise ValueError(f"문항 파일이 비었거나 배열이 아니다: {spec.root}")
    return items


def _item(unit: str, spec: UnitSpec, source: Mapping[str, Any]) -> Item:
    """원본 문항 → Item."""
    return Item(problem=problems.as_problem(source), unit=unit, source=source, spec=spec)


class CoreEngine:
    """엔진 — 단원 폴더(`units/`)와 core 함수. 혼합 표·`GOLDEN_UNITS` 규칙은 `golden.problems`."""

    def known_session_units(self) -> tuple[str, ...]:
        """세션을 열 때 받는 단원 값(`problems.known_session_units` · 호출 시점에 읽는다)."""
        return problems.known_session_units()

    def pick(self, session_unit: str, cursor: int) -> tuple[Item, int, int]:
        """cursor 위치의 문항 → (문항, 그 단원 안의 위치, 그 단원 문항 수).

        단원이 k개면 cursor % k로 단원, cursor // k로 그 단원 안을 순환한다(S46 규칙).
        """
        units = problems.session_units(session_unit)
        unit = units[cursor % len(units)]
        spec = _spec(load_all(), unit)
        items = _core_problems(spec)
        position = (cursor // len(units)) % len(items)
        return _item(unit, spec, items[position]), position, len(items)

    def find(self, session_unit: str, problem_id: str) -> Item | None:
        """이 세션 단원들의 문항 중 ID가 같은 것(없으면 None — 다른 단원 문항은 이 세션에 없다)."""
        specs = load_all()
        for unit in problems.session_units(session_unit):
            spec = _spec(specs, unit)
            for source in _core_problems(spec):
                if source.get("id") == problem_id:
                    return _item(unit, spec, source)
        return None

    def is_correct(self, item: Item, student_text: str) -> bool:
        """core 비교기(`golden.core.grade.is_correct`)."""
        return core_grade.is_correct(item.spec, item.source, student_text)

    def prompt_builder(
        self, item: Item, history: Sequence[TurnRow], student_text: str
    ) -> PromptBuilder:
        """core 프롬프트(`golden.core.tutor.build_user_prompt`)를 만드는 함수.

        튜터가 LLM을 실제로 부를 때만 부른다(가짜 LLM이면 프롬프트를 만들지 않는다 —
        만들다 실패하면 대체 문장으로 간다).
        """
        spec = item.spec
        source = item.source
        turns = list(history)

        def build() -> str:
            return core_tutor.build_user_prompt(spec, source, turns, student_text)

        return build

    def bkt_initial(self) -> float:
        """core P(L0) — 단원과 무관한 core 상수(세 단원 같음 · `core/DESIGN.md` 3절)."""
        return core_mastery.initial()

    def bkt_update(self, prior: float, correct: bool) -> float:
        """core BKT 1회 — 단원과 무관한 core 상수로 계산한다."""
        return core_mastery.update(prior, correct)


def select(environ: Mapping[str, str] | None = None) -> CoreEngine:
    """요청 1건이 쓸 엔진(core). 지운 플래그 `GOLDEN_ENGINE`가 있으면 `RemovedEngineFlagError`."""
    reject_removed_flag(environ)
    return CoreEngine()


def check() -> str:
    """앱 시작 시 검사 — 지운 플래그가 없는지, 단원 폴더가 하나 이상 있는지. 엔진 이름을 돌려준다.

    요청마다 다시 읽으므로 이 검사는 빨리 멈추기 위한 것이다(나중에 값이 바뀌면 그 요청이 판정한다).
    """
    reject_removed_flag()
    if not load_all():
        raise FileNotFoundError("단원 폴더가 하나도 없다")
    return ENGINE_CORE
