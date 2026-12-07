"""S64 — core 주입기(`golden.core.sim.errors`)가 옛 주입기(`golden.sim.errors`)와 전건 같다.

완료 기준 ①: 세 단원 × 문항 전부 × 입력 전부(모든 단원 표의 ID + OP_00 + 오타 하나)에서
결과(틀린 답·OP 코드·오개념 ID · None · ValueError)가 같다. 매칭용 표 세 벌(커밋본)도 core가 같은
행을 만든다. 표가 데이터인지(모르는 연산·변형·중복·스키마)는 망가진 사본으로 RED를 본다.

S68: 옛 주입기를 지웠다. 옛 출력은 지우기 직전에 스냅숏
`characterization/injector_legacy.json`(만든 곳 = 그 파일 `made_by`)으로 떠 두었고, 여기서는 core를 그
스냅숏과 견준다. 옛 함수를 부르던 합성 문항 두 개(정답 칸이 식과 어긋난 부등식·순서쌍 문항, 주제 칸이 없는
연립 문항)의 옛 출력은 S67까지 이 파일이 단언하던 값을 그대로 주석에 남겼다.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from golden.core import loader
from golden.core.contract import UnitSpec, read_problems
from golden.core.sim import errors as core
from golden.eval.misconception import answers_path

_REPO = Path(__file__).resolve().parents[2]
_ALL_UNITS = loader.load_all()
# 옛 주입기 출력 스냅숏(S68 · 삭제 직전) — 단원 → {inputs_for · topic · inject}
_SNAPSHOT = json.loads(
    (Path(__file__).parent / "characterization" / "injector_legacy.json").read_text(
        encoding="utf-8"
    )
)
# 옛 길과 비교하는 테스트는 스냅숏에 있는 단원만 본다 — 4번째 단원 폴더가 생겨도(S73 · .py 수정 0)
# 스냅숏이 모르는 단원으로 깨지지 않게 한다.
_UNITS = {name: spec for name, spec in _ALL_UNITS.items() if name in _SNAPSHOT["units"]}
assert len(_UNITS) >= 3  # 공허한 통과 방지 — 교집합이 비면 수집에서 멈춘다


def _answer_file(name: str) -> Path:
    """단원 → 매칭용 표 커밋본(옛 길의 파일 이름 규칙 그대로 · T2 매칭표는 `golden/data`에 남는다)."""
    return answers_path(name)


# 어느 표에도 없는 입력(오타) · 만들 수 없는 OP 코드
_NOT_INPUTS = ("M9999", "OP_00", "op01")


def _outcome(call: object) -> object:
    """주입 결과를 스냅숏 칸 모양으로 — [글·OP·오개념] · None · "ValueError"."""
    try:
        result = call()  # type: ignore[operator]
    except ValueError:
        return "ValueError"
    if result is None:
        return None
    return [result.text, result.op_code, result.misconception_id]


def _all_inputs() -> list[str]:
    """스냅숏이 돌린 입력 목록(세 단원 표의 ID 정렬 + 표에 없는 입력 셋)."""
    inputs: list[str] = _SNAPSHOT["inputs"]
    assert inputs[-len(_NOT_INPUTS) :] == list(_NOT_INPUTS)
    return inputs


def test_three_units_found() -> None:
    assert len(_UNITS) >= 3  # 공허한 통과 방지 — 폴더를 실제로 찾았다


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_inputs_match_old_order(unit: str) -> None:
    spec = _UNITS[unit]
    assert read_problems(spec.root)
    assert list(core.inputs_for(spec)) == _SNAPSHOT["units"][unit]["inputs_for"]


def test_snapshot_inputs_cover_every_table_id() -> None:
    # 스냅숏 입력 = 세 단원 표 ID 전부 + 표에 없는 입력 셋(표가 늘면 스냅숏 비교가 새 ID를 못 본다)
    ids = sorted({i for spec in _UNITS.values() for i in core.inputs_for(spec)})
    assert ids + list(_NOT_INPUTS) == _all_inputs()


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_every_problem_every_input_matches_old(unit: str) -> None:
    spec = _UNITS[unit]
    inputs = _all_inputs()
    compared = made = 0
    frozen = _SNAPSHOT["units"][unit]["inject"]
    for problem in read_problems(spec.root):
        for mis_id in inputs:
            want = frozen[problem["id"]][mis_id]
            got = _outcome(lambda: core.inject(spec, problem, mis_id))  # noqa: B023 — 바로 부른다
            assert got == want, (problem["id"], mis_id)
            compared += 1
            made += isinstance(got, list)
    assert compared == len(read_problems(spec.root)) * len(inputs)
    assert set(frozen) == {p["id"] for p in read_problems(spec.root)}  # 스냅숏 문항 = 지금 문항
    assert made > 0  # 틀린 답을 실제로 만들었다(전부 None이면 비교가 공허하다)


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_topic_misconception_matches_old(unit: str) -> None:
    spec = _UNITS[unit]
    picked = 0
    frozen = _SNAPSHOT["units"][unit]["topic"]
    for problem in read_problems(spec.root):
        want = frozen[problem["id"]]
        assert core.topic_misconception(spec, problem) == want, problem["id"]
        picked += want is not None
    assert picked > 0


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_answer_rows_match_committed_matching_table(unit: str) -> None:
    spec = _UNITS[unit]
    committed = json.loads(_answer_file(unit).read_text(encoding="utf-8"))
    rows = core.answer_rows(spec, read_problems(spec.root))
    assert rows == committed["answers"]
    assert len(rows) == committed["count"] > 0


def test_matching_tables_total_253_rows() -> None:
    # DESIGN 2절 — 지금 파일 셋(70 · 102 · 81행)과 같은지 S64가 확인한다
    total = sum(len(core.answer_rows(s, read_problems(s.root))) for s in _UNITS.values())
    assert total == 253


def test_op_code_rows_do_not_record_a_misconception() -> None:
    spec = next(s for s in _UNITS.values() if "OP_01" in core.rules(s))
    rule = core.rules(spec)["OP_01"]
    assert not rule.records_misconception
    assert all(r.records_misconception for k, r in core.rules(spec).items() if k.startswith("M"))


def test_rule_equal_to_formula_answer_is_none_even_if_answer_field_differs() -> None:
    # 옛 순서쌍·범위 주입은 채점기가 아니라 **식에서 푼 정답**과 같은지로 버렸다. 정답 칸이 식과 어긋난
    # 문항에서만 채점기 판정과 갈린다 — 그 절을 밟는 입력(지금 데이터에는 없다)을 만들어 같이 본다.
    ineq = _UNITS["linear_ineq"]
    real = next(p for p in read_problems(ineq.root) if p["id"] == "LI-04")
    skewed = {**real, "answer": "x > 999"}  # 식은 그대로, 정답 칸만 다르게
    # 옛 출력(스냅숏): 규칙 답 = 식의 정답이라 None(실데이터)
    assert _SNAPSHOT["units"]["linear_ineq"]["inject"]["LI-04"]["M0565"] is None
    assert core.inject(ineq, real, "M0565") is None
    # 옛 `inject(skewed, "M0565")`도 None이었다(S67까지 이 테스트가 단언)
    assert core.inject(ineq, skewed, "M0565") is None

    pair_spec = _UNITS["sys_eq"]
    pair_problem = {  # 테스트 전용 꼴 — 첫째 식에서 y=0으로 둔 답이 곧 정답(2, 0)
        "id": "TEST-PAIR",
        "answer": "(5, 5)",
        "answer_kind": "pair",
        "equations": ["x + y - 2", "x - y - 2"],
    }
    # 옛 `inject(pair_problem, "M0029")`도 None이었다(S67까지 이 테스트가 단언)
    assert core.inject(pair_spec, pair_problem, "M0029") is None


def test_topic_is_none_when_problem_has_no_topic_field() -> None:
    # 주제 칸이 없는 문항은 주제 오개념이 없다 — 칸이 있으면 표에 있는 첫 ID.
    # 옛 길은 단원마다 달랐다: 본문 유형으로 고르던 단원은 칸 없이 None, 연계 칸으로 고르던 단원은
    # 칸이 없으면 ValueError. core는 규칙이 하나라 칸 없는 문항을 None으로 둔다(실데이터 90문항은
    # 양쪽 결과가 같다 — test_topic_misconception_matches_old). 차이는 이 합성 문항에서만 난다
    # (옛 `topic_misconception`은 이 문항에서 ValueError였다 — S67까지 이 테스트가 단언).
    spec = _UNITS["sys_eq"]
    problem = dict(read_problems(spec.root)[0])
    problem.pop("misconception_ids", None)
    assert core.topic_misconception(spec, problem) is None
    first = core.inputs_for(spec)[0]
    assert (
        core.topic_misconception(spec, {**problem, "misconception_ids": ["M9999", first]}) == first
    )


def test_other_unit_id_is_none_and_typo_is_an_error() -> None:
    spec = _UNITS["sys_eq"]
    problem = read_problems(spec.root)[0]
    other = next(
        m for s in _UNITS.values() for m in core.inputs_for(s) if m not in core.rules(spec)
    )
    assert core.inject(spec, problem, other) is None
    with pytest.raises(ValueError, match="규칙 표에 없음"):
        core.inject(spec, problem, "M9999")


# ── 표는 데이터다 — 망가진 사본은 읽기에서 멈춘다 ──────────────────────────────


def _broken_copy(tmp_path: Path, unit: str, edit: object) -> UnitSpec:
    """단원 폴더 셋을 임시로 복사하고 한 단원 표를 고친 뒤 그 단원을 읽는다(원본은 그대로)."""
    target = tmp_path / "units"
    for name, spec in _ALL_UNITS.items():
        shutil.copytree(spec.root, target / name)
    path = target / unit / core.RULES_FILE
    original = path.read_text(encoding="utf-8")
    raw = yaml.safe_load(original)
    edit(raw)  # type: ignore[operator]
    path.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert path.read_text(encoding="utf-8") != original  # 고침이 실제로 들어갔다
    return loader.load_all(target)[unit]


def _set_first_op(raw: dict, value: str) -> None:
    next(r for r in raw["rules"] if r["steps"])["steps"][0]["op"] = value


def _first_step(raw: dict, *, op01: bool) -> dict:
    """op01 단계(변형이 필수) 또는 op01이 아닌 단계(변형이 없어야 함) 중 첫 번째."""
    steps = (s for r in raw["rules"] for s in r["steps"])
    return next(s for s in steps if (s["op"] == "op01") is op01)


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda raw: _set_first_op(raw, "op99"), "연산 모음에 없는 연산"),
        (lambda raw: _set_first_op(raw, "print(1)"), "연산 모음에 없는 연산"),
        (
            lambda raw: raw["rules"][-1]["steps"][0].update(variant="always"),
            "맞지 않는 변형",
        ),
        # op01은 변형 넷 중 하나가 있어야 한다 — 빈 변형은 옛 표에 없던 행이다
        (lambda raw: _first_step(raw, op01=True).update(variant=None), "맞지 않는 변형"),
        # op01이 아닌 연산은 변형을 받지 않는다 — 있으면 조용히 무시하지 않고 멈춘다
        (lambda raw: _first_step(raw, op01=False).update(variant="mul_neg"), "맞지 않는 변형"),
        (lambda raw: raw["rules"][0]["steps"][0].update(op_code="OP_1x"), "OP_두자리"),
        (lambda raw: raw["rules"][0]["steps"][0].update(op_code="X"), "OP_두자리"),
        (lambda raw: raw["rules"].append(dict(raw["rules"][0])), "규칙 ID 중복"),
        (lambda raw: raw.update(schema="golden.error_rules.v0"), "스키마"),
        (lambda raw: raw["rules"][0].update(steps="op01"), "steps가 목록이 아니다"),
        (lambda raw: raw["rules"][-1]["steps"][0].update(when="x>0"), "세 칸"),
    ],
)
def test_broken_rule_table_stops(tmp_path: Path, edit: object, message: str) -> None:
    spec = _broken_copy(tmp_path, "linear_fn", edit)
    with pytest.raises(ValueError, match=message):
        core.rules(spec)


def test_rule_table_is_data_only() -> None:
    # 지시 S64 「하지 말 것」 — 단계는 연산 이름·변형·op_code 세 칸뿐(식·조건문 칸 없음)
    for spec in _UNITS.values():
        raw = yaml.safe_load((spec.root / core.RULES_FILE).read_text(encoding="utf-8"))
        for row in raw["rules"]:
            assert set(row) == {"id", "steps"}
            for step in row["steps"]:
                assert set(step) == {"op", "variant", "op_code"}
                assert step["op"] in core.OPERATIONS


# ── 명령줄 ────────────────────────────────────────────────────────────────


def test_cli_counts_without_printing_answers(capsys: pytest.CaptureFixture[str]) -> None:
    assert core.main(["linear_ineq"]) == 0
    out = capsys.readouterr().out
    assert "문항 30" in out
    assert "x <" not in out and "x >" not in out  # 틀린 답 글은 찍지 않는다


@pytest.mark.parametrize("argv", [[], ["a", "b"], ["no_such_unit"]])
def test_cli_bad_arguments_exit_2(argv: list[str]) -> None:
    assert core.main(argv) == 2
