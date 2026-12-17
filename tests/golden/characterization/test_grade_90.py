"""S63 특성화 90케이스 — 옛 채점 출력을 고정하고 core 비교기 4종이 같게 내는지 본다(인용 F-Q3).

파일 `grade_90.json`(만든 기록은 S68에 지운 `build_grade_90.py` — git 태그 `golden-branches-before-delete`에
남아 있다 · 옛 채점기·옛 주입기를 불러서 지금 트리에서는 돌지 않는다)은 세 단원 × 30문항 × (정답 표기 변형 1 + 대표 오답 1)이다.
- (S68에서 지움) 옛 길 불변: 옛 `golden.grade.is_correct`가 파일의 `legacy_output`을 낸다 — 옛 채점기를
  지워 그 테스트도 지웠다. `legacy_output`은 이제 저장된 옛 출력(스냅숏)이다.
- core 일치: `golden.core.grade.is_correct`가 `legacy_output`과 같은 값을 낸다. 다르면 파일에 `verdict`가
  빈칸으로 남아 있어야 한다(판정 전에는 core를 「맞춰」 없애지 않는다 — 지시문 하지 말 것).

`units/` 폴더의 단원 수는 박지 않는다(파일 스냅샷의 3단원·90케이스는 고정값이다). 파일에 있는 단원이
지금 `units/`에 있고, 그 단원 문항이 빠짐없이 들어 있는지만 본다.
네 번째 단원 폴더가 생겨도 이 테스트는 고칠 필요가 없다(S73 드라이런 · 공통 규칙 6 · S62 검토 반영).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from golden.core import grade as core_grade
from golden.core.contract import ANSWER_TYPES, read_problems
from golden.core.loader import load_all

_FILE = Path(__file__).with_name("grade_90.json")
_DATA: dict[str, Any] = json.loads(_FILE.read_text(encoding="utf-8"))
_CASES: list[dict[str, Any]] = _DATA["cases"]
_SPECS = load_all()

# (단원, 문항 ID, 역할, 입력, 옛 출력, core 출력, 판정) — parametrize용 평평한 줄
_ROWS = [
    (
        c["unit"],
        c["problem_id"],
        k["role"],
        k["input"],
        k["legacy_output"],
        k["core_output"],
        k["verdict"],
    )
    for c in _CASES
    for k in c["checks"]
]


def _problem(unit: str, problem_id: str) -> dict[str, Any]:
    """지금 단원 폴더에 있는 문항 한 건(파일과 어긋나면 KeyError로 실패)."""
    return {p["id"]: p for p in read_problems(_SPECS[unit].root)}[problem_id]


def test_ninety_cases_cover_every_problem_of_the_frozen_units() -> None:
    assert len(_CASES) == 90
    assert _DATA["schema"] == "golden.characterization.grade_90.v1"
    frozen_units = sorted({c["unit"] for c in _CASES})
    assert len(frozen_units) == 3
    for unit in frozen_units:
        assert unit in _SPECS, unit
        ids_now = [p["id"] for p in read_problems(_SPECS[unit].root)]
        ids_frozen = [c["problem_id"] for c in _CASES if c["unit"] == unit]
        assert len(ids_frozen) == 30, unit
        # S77: 스냅숏은 옛 30문항 전부를 문항 파일 순서 그대로 덮는다. 연립·부등식은 31~60을 뒤에 이어
        # 붙여 60문항이 됐으므로(일차함수는 30 그대로) 옛 30문항이 파일 맨 앞에 같은 순서로 남았는지 본다
        assert ids_frozen == ids_now[: len(ids_frozen)], unit
        assert len(ids_now) == (30 if unit == "linear_fn" else 60), unit
        # S77: 스냅숏이 덮지 못하는 새 문항(31~)도 채점기가 자기 정답 칸을 정답으로 받는다
        for problem in read_problems(_SPECS[unit].root)[len(ids_frozen) :]:
            assert core_grade.is_correct(_SPECS[unit], problem, problem["answer"]), problem["id"]


def test_each_case_has_one_correct_variant_and_one_wrong() -> None:
    for case in _CASES:
        roles = [k["role"] for k in case["checks"]]
        assert roles == ["정답 표기 변형", "대표 오답"], case["problem_id"]
        assert case["checks"][1]["input_source"].startswith("sim.errors.inject "), case


def test_all_four_answer_types_except_unused_are_exercised() -> None:
    # 지금 세 단원이 쓰는 답 유형 4종 모두(일차함수 number 24 · expression 6 · 연립 pair 30 · 부등식 range 30)
    kinds = Counter(c["answer_kind"] for c in _CASES)
    assert set(kinds) == set(ANSWER_TYPES)
    assert sum(kinds.values()) == 90


@pytest.mark.parametrize(("unit", "pid", "role", "text", "legacy", "core", "verdict"), _ROWS)
def test_core_matches_legacy(
    unit: str, pid: str, role: str, text: str, legacy: bool, core: bool, verdict: str
) -> None:
    got = core_grade.is_correct(_SPECS[unit], _problem(unit, pid), text)
    # 파일의 core_output이 지금 core 출력과 같아야 한다(파일이 낡지 않았다)
    assert got is core, (unit, pid, role, text)
    if core is not legacy:
        # 불일치는 판정 전까지 빈칸으로 남아 있어야 한다 — core를 맞춰 없애지 않는다
        assert verdict == "", (unit, pid, role, text)
        pytest.skip(f"불일치 · Kiki 판정 대기: {unit} {pid} {role}")
    assert got is legacy, (unit, pid, role, text)


def test_mismatch_count_is_zero() -> None:
    # 완료 기준 ① — 불일치 0. 불일치가 생기면 위 테스트는 판정 대기로 건너뛰지만 이 테스트가 빨개져
    # PR을 막는다(공통 규칙 12) — 그때는 S63을 「일부 완료 · Kiki 판정 대기」로 보고하고 이 단언을 판정 반영과 함께 고친다
    differ = [(u, p, r) for u, p, r, _, legacy, core, _ in _ROWS if legacy is not core]
    assert differ == []
