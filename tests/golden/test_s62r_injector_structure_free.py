"""S62R(G1) — 오답 주입 연산이 식 구조를 모른다 · 네 단원 특성화가 같다(다른 칸은 이유 표대로).

완료 기준 ①: 네 단원 × 문항 전부 × 입력 전부(모든 단원 표의 ID + 표에 없는 입력 셋)의 주입 결과
(틀린 답 · OP 코드 · 오개념 ID · None · ValueError)가 바꾸기 전 스냅숏
`characterization/injector_s62r_before.json`과 같다. 다른 칸은 `injector_s62r_diff.json`에 적힌 것뿐이고
그 칸은 적힌 「뒤」 값과 같다(표가 비교 결과와 한 칸도 어긋나면 RED).
완료 기준 ④: 연산 모음에 식 구조 전용 연산(`se_*`·`li_*`·`pm_*`)이 없다 · 같은 오개념은 단원이 달라도
같은 연산 이름이다(설계 `core/DESIGN.md` 6-2).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from golden.core import grade, loader
from golden.core.contract import read_problems
from golden.core.sim import errors as core

_CHAR = Path(__file__).parent / "characterization"
_BEFORE = json.loads((_CHAR / "injector_s62r_before.json").read_text(encoding="utf-8"))
_DIFF = json.loads((_CHAR / "injector_s62r_diff.json").read_text(encoding="utf-8"))["differences"]
_ALL = loader.load_all()
# 스냅숏이 아는 단원만(드라이런 단원 폴더가 생겨도 .py 수정 없이 깨지지 않게 · S73 규칙 그대로)
_UNITS = {name: spec for name, spec in _ALL.items() if name in _BEFORE["units"]}

# 식 칸 연산 8개(설계 6-2 표) — 이름이 곧 계약이다(CONTRACT 2-3)
FORM_OPERATIONS = (
    "distribute_first_only",
    "distribute_keep_sign",
    "exponent_product",
    "transpose_keep_sign",
    "scale_partial",
    "keep_direction",
    "flip_on_transpose",
    "first_relation_only",
    "swap_sum_product",  # S73R 계산 칸(calculation)
    "keep_overlap",  # S73R 계산 칸(calculation)
)
# 본문 일차식 개념 연산(일차함수 본문 글을 읽는다 · 설계 6-2 끝 줄이 남겼다)
TEXT_OPERATIONS = tuple(f"op0{n}" for n in range(1, 9))


def _outcome(call: object) -> object:
    try:
        result = call()  # type: ignore[operator]
    except ValueError:
        return "ValueError"
    if result is None:
        return None
    return [result.text, result.op_code, result.misconception_id]


def test_snapshot_covers_four_units() -> None:
    assert len(_UNITS) == 4  # 공허한 통과 방지 — 네 단원 폴더를 실제로 찾았다
    assert _BEFORE["inputs"][-3:] == ["M9999", "OP_00", "op01"]


def test_diff_table_rows_are_unique_and_reasoned() -> None:
    keys = [(d["unit"], d["problem_id"], d["input"]) for d in _DIFF]
    assert len(keys) == len(set(keys))
    assert all(d["reason"] and d["before"] != d["after"] for d in _DIFF)


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_injection_matches_snapshot_except_diff_table(unit: str) -> None:
    spec = _UNITS[unit]
    snap = _BEFORE["units"][unit]
    assert list(core.inputs_for(spec)) == snap["inputs_for"]
    expected_diff = {(d["problem_id"], d["input"]): d for d in _DIFF if d["unit"] == unit}
    seen_diff: set[tuple[str, str]] = set()
    problems = read_problems(spec.root)
    # S77: 스냅숏은 옛 30문항에서 떴다. 연립·부등식·다항식은 31~60을 뒤에 이어 붙여 60문항이 됐다
    # (일차함수는 30 그대로) — 옛 문항은 파일 맨 앞에 같은 순서로 남아 있고, 그 30문항은 전건 그대로 견준다
    assert len(snap["inject"]) == 30
    assert len(problems) == (30 if unit == "linear_fn" else 60)
    legacy, fresh = problems[:30], problems[30:]
    assert [p["id"] for p in legacy] == list(snap["inject"])
    for problem in legacy:
        for mis_id in _BEFORE["inputs"]:
            got = _outcome(lambda p=problem, m=mis_id: core.inject(spec, p, m))
            want = snap["inject"][problem["id"]][mis_id]
            key = (problem["id"], mis_id)
            if key in expected_diff:
                assert want == expected_diff[key]["before"], key
                assert got == expected_diff[key]["after"], key
                seen_diff.add(key)
            else:
                assert got == want, key
    assert seen_diff == set(expected_diff)  # 표에 적힌 차이가 실제로 났다(남은 줄 없음)

    # S77: 새 문항(31~)은 스냅숏 값이 없다 — 같은 성질을 본다. ①옛 문항 전부에서 ValueError였던 입력은
    # 새 문항에서도 ValueError ②만든 틀린 답은 채점기가 실제로 오답이라 한다 ③실제로 만들었다
    always_error = {
        m
        for m in _BEFORE["inputs"]
        if all(snap["inject"][p["id"]][m] == "ValueError" for p in legacy)
    }
    assert always_error >= {"M9999", "op01"}
    made = 0
    for problem in fresh:
        for mis_id in _BEFORE["inputs"]:
            got = _outcome(lambda p=problem, m=mis_id: core.inject(spec, p, m))
            if mis_id in always_error:
                assert got == "ValueError", (problem["id"], mis_id)
            elif isinstance(got, list):
                assert not grade.is_correct(spec, problem, got[0]), (problem["id"], mis_id)
                made += 1
    assert not fresh or made > 0


def test_no_structure_specific_operation_left() -> None:
    names = set(core.OPERATIONS)
    assert not [n for n in names if n.startswith(("se_", "li_", "pm_"))]
    assert names == set(FORM_OPERATIONS) | set(TEXT_OPERATIONS)


def test_same_misconception_same_operation_across_units() -> None:
    # 같은 오개념 ID가 두 단원 이상 표에 있으면 단계의 연산 이름 줄이 같다(구조가 달라도 같은 연산)
    by_id: dict[str, set[tuple[str, ...]]] = {}
    for spec in _ALL.values():
        raw = yaml.safe_load((spec.root / core.RULES_FILE).read_text(encoding="utf-8"))
        for row in raw["rules"]:
            if row["id"].startswith("M"):
                ops = tuple(step["op"] for step in row["steps"])
                by_id.setdefault(row["id"], set()).add(ops)
    shared = {mid: ops for mid, ops in by_id.items() if len(ops) > 1}
    assert shared == {}, shared
    # 실제로 두 단원이 같은 연산을 쓰는 ID가 있다(공허한 통과 방지 — M0021 연립·부등식 · M0017 연립·다항식)
    assert {"M0017", "M0018", "M0021", "M0022"} <= set(by_id)


def test_tables_use_only_form_or_text_operations() -> None:
    for spec in _ALL.values():
        for rule in core.rules(spec).values():
            for step in rule.steps:
                assert step.op in FORM_OPERATIONS + TEXT_OPERATIONS, (spec.unit_id, step.op)


def _contract_rules_section() -> str:
    """`core/CONTRACT.md` 2-3절(규칙 언어) 본문."""
    text = (Path(core.__file__).parents[1] / "CONTRACT.md").read_text(encoding="utf-8")
    start = text.index("### 2-3.")
    return text[start : text.index("### 2-4.", start)]


def test_contract_operation_list_matches_code() -> None:
    # 완료 기준 ④ 문서 쪽 — 2-3절이 코드의 연산 이름 전부를 적고, 옛 구조 전용 이름은 적지 않는다
    section = _contract_rules_section()
    for name in FORM_OPERATIONS:
        assert f"`{name}`" in section, name
    assert "`op01`~`op08`" in section
    assert not re.findall(r"`(?:se|li|pm)_[a-z_]+`", section)
    for name, operation in core.OPERATIONS.items():
        for variant in operation.variants:
            if variant is not None and name in FORM_OPERATIONS:
                assert f"`{variant}`" in section, (name, variant)
