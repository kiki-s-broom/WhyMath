"""S62 — Subject Contract 로더·스키마(`golden.core.contract`·`golden.core.loader`) 동결.

①세 단원 로드·검증 통과 ②망가진 폴더는 위반으로 잡힌다(필수 파일·답 유형 오타·필드 아닌 키·폴더 이름)
③폴더를 하나 더 만들면 `load_all` 결과가 하나 는다(자동 발견) ④옛 경로와 두 벌이 같다(S68까지 공존).
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml
from golden.core import contract, loader

from golden.sim import errors as old_errors

_REPO = Path(__file__).resolve().parents[2]
_OLD_DATA = _REPO / "golden" / "data"
_UNITS = _REPO / "src" / "backend" / "golden" / "units"

# 단원 → 옛 경로 파일(문항 · 오개념) — 두 벌 동결의 짝
_OLD_FILES = {
    "linear_fn": ("problems_linear_fn.json", "misconceptions_lf.json"),
    "sys_eq": ("problems_sys_eq.json", "misconceptions_sys_eq.json"),
    "linear_ineq": ("problems_linear_ineq.json", "misconceptions_linear_ineq.json"),
}


def _copy_units(tmp_path: Path) -> Path:
    """세 단원 폴더를 임시 `units/`로 복사한다(원본은 건드리지 않는다)."""
    target = tmp_path / "units"
    shutil.copytree(_UNITS, target)
    return target


# ── ① 세 단원 로드·검증 ────────────────────────────────────────────────────────


def test_load_all_finds_the_three_units_in_folder_name_order() -> None:
    # 세 단원이 있는지와 순서만 본다 — 단원 수를 박지 않는다(폴더를 더해도 이 테스트는 그대로 · 단원 추가 절차 6)
    specs = loader.load_all()
    assert set(_OLD_FILES) <= set(specs)
    assert list(specs) == sorted(specs)  # 폴더 이름 순(DESIGN 3절)
    assert {k: v.unit_id for k, v in specs.items()} == {k: k for k in specs}


@pytest.mark.parametrize("unit", sorted(loader.load_all()))
def test_each_unit_validates_clean(unit: str) -> None:
    # 실제 `units/`의 폴더 전부 — 새 폴더도 자동으로 이 검사를 받는다
    assert loader.load_all()[unit].validate() == []


def test_answer_types_are_derived_from_problems() -> None:
    # 저장하지 않는 파생값 — 일차함수는 한 단원에 답 유형 둘(장부 B2)
    specs = loader.load_all()
    assert specs["linear_fn"].answer_types == ("number", "expression")
    assert specs["sys_eq"].answer_types == ("pair",)
    assert specs["linear_ineq"].answer_types == ("range",)


def test_units_dir_env_overrides_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    units = _copy_units(tmp_path)
    monkeypatch.setenv(loader.UNITS_DIR_ENV, str(units))
    assert loader.units_dir() == units
    assert all(spec.root.parent == units for spec in loader.load_all().values())


def test_missing_units_dir_is_an_error_not_zero_units(tmp_path: Path) -> None:
    # 폴더가 없을 때 "단원 0개"로 위장하지 않는다
    with pytest.raises(FileNotFoundError):
        loader.load_all(tmp_path / "없음")


# ── ② 망가진 폴더는 위반으로 잡힌다 ───────────────────────────────────────────


@pytest.mark.parametrize("name", contract.REQUIRED_FILES)
def test_missing_required_file_is_exactly_one_violation(tmp_path: Path, name: str) -> None:
    units = _copy_units(tmp_path)
    (units / "sys_eq" / name).unlink()
    found = loader.load_all(units)["sys_eq"].validate()
    assert found == [f"필수 파일 없음: {name}"]


def test_answer_kind_typo_is_a_violation(tmp_path: Path) -> None:
    units = _copy_units(tmp_path)
    path = units / "linear_ineq" / "problems.json"
    items = json.loads(path.read_text(encoding="utf-8"))
    items[0]["answer_kind"] = "rnage"
    path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    found = loader.load_all(units)["linear_ineq"].validate()
    assert len(found) == 1 and "'rnage'" in found[0] and "4종 밖" in found[0]


def test_formula_field_missing_is_a_violation(tmp_path: Path) -> None:
    units = _copy_units(tmp_path)
    path = units / "sys_eq" / "problems.json"
    items = json.loads(path.read_text(encoding="utf-8"))
    del items[3]["equations"]
    path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    found = loader.load_all(units)["sys_eq"].validate()
    assert len(found) == 1 and "equations 칸 없음" in found[0]


@pytest.mark.parametrize("key", ["bkt", "max_turns", "answer_type", "grade", "mastery_key"])
def test_non_field_key_in_unit_yaml_is_a_violation(tmp_path: Path, key: str) -> None:
    # 초안의 필드 다섯은 DESIGN 2절에서 빠졌다 — 되살아나면 위반(필드는 늘지 않는다)
    units = _copy_units(tmp_path)
    path = units / "linear_fn" / "unit.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw[key] = 0.5
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    found = loader.load_all(units)["linear_fn"].validate()
    assert len(found) == 1 and repr(key) in found[0]


def test_unit_id_must_equal_folder_name(tmp_path: Path) -> None:
    units = _copy_units(tmp_path)
    shutil.move(str(units / "sys_eq"), str(units / "renamed"))
    found = loader.load_all(units)["renamed"].validate()
    assert len(found) == 1 and "폴더 이름" in found[0]


def test_cli_exit_code_follows_violations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # 명령줄 진입점: 깨끗하면 0, 위반 단원이 하나라도 있으면 1, 단원 0개도 1(공허한 통과 금지)
    units = _copy_units(tmp_path)
    monkeypatch.setenv(loader.UNITS_DIR_ENV, str(units))
    assert loader.main([]) == 0
    assert f"UNITS={len(loader.load_all())} · 위반 단원 0" in capsys.readouterr().out
    (units / "sys_eq" / "glossary.md").unlink()
    assert loader.main([]) == 1
    assert "필수 파일 없음: glossary.md" in capsys.readouterr().out
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv(loader.UNITS_DIR_ENV, str(empty))
    assert loader.main([]) == 1


# ── ③ 자동 발견 ───────────────────────────────────────────────────────────────


def test_adding_a_folder_adds_a_unit(tmp_path: Path) -> None:
    # 폴더가 늘면 단원이 는다 — 코드는 모른다(S73 자동 parametrize의 근거)
    units = _copy_units(tmp_path)
    before = loader.load_all(units)
    extra = units / "zz_extra"
    shutil.copytree(units / "sys_eq", extra)
    path = extra / "unit.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["unit_id"] = "zz_extra"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    after = loader.load_all(units)
    assert len(before) >= 3 and len(after) == len(before) + 1
    assert after["zz_extra"].validate() == []


def test_hidden_and_underscore_folders_are_skipped(tmp_path: Path) -> None:
    units = _copy_units(tmp_path)
    (units / ".cache").mkdir()
    (units / "__pycache__").mkdir()
    assert list(loader.load_all(units)) == list(loader.load_all())


# ── ④ 옛 경로와 두 벌이 같다(S68까지 공존) ────────────────────────────────────


def _expected_problems_text(unit: str) -> str:
    """단원 폴더 `problems.json`이 가져야 할 글 — 옛 경로 파일 그대로, 단 S64가 더한 칸 하나만 다르다.

    S64(설계 `core/DESIGN.md` 1절 「개념 오개념 고르기」): 옛 주입기가 본문 유형으로 고르던 개념 오개념을
    문항 `misconception_ids` 칸으로 옮겼다. 그 값은 옛 `topic_misconception`의 출력이어야 하고, 그 밖의
    칸·순서·글자는 옛 파일과 같아야 한다. 칸이 이미 있는 단원은 옛 파일 그대로다.
    """
    old_text = (_OLD_DATA / _OLD_FILES[unit][0]).read_text(encoding="utf-8")
    old = json.loads(old_text)
    if all("misconception_ids" in problem for problem in old):
        return old_text
    for problem in old:
        topic = old_errors.topic_misconception(problem)
        if topic is not None:
            problem["misconception_ids"] = [topic]
    return json.dumps(old, ensure_ascii=False, indent=2) + "\n"


@pytest.mark.parametrize("unit", sorted(_OLD_FILES))
def test_data_files_are_copies_of_old_paths(unit: str) -> None:
    _problems, misconceptions = _OLD_FILES[unit]
    actual = (_UNITS / unit / "problems.json").read_text(encoding="utf-8")
    assert actual == _expected_problems_text(unit)
    assert (_UNITS / unit / "misconceptions.json").read_bytes() == (
        _OLD_DATA / misconceptions
    ).read_bytes()


def test_only_the_topic_field_was_added() -> None:
    # 위 기대값이 옛 파일에서 실제로 달라진 단원은 하나뿐이고, 더한 칸은 5문항이다(공허한 통과 방지)
    changed = [
        unit
        for unit in _OLD_FILES
        if _expected_problems_text(unit)
        != (_OLD_DATA / _OLD_FILES[unit][0]).read_text(encoding="utf-8")
    ]
    assert changed == ["linear_fn"]
    added = json.loads((_UNITS / "linear_fn" / "problems.json").read_text(encoding="utf-8"))
    assert sum("misconception_ids" in problem for problem in added) == 5


@pytest.mark.parametrize("unit", sorted(_OLD_FILES))
def test_provenance_sidecar_travels_with_generated_problems(unit: str) -> None:
    # 공통 규칙 14 — 파이프라인 문항의 출처 사이드카는 문항과 함께 다닌다(옛 경로에 있으면 단원 폴더에도)
    old = _OLD_DATA / _OLD_FILES[unit][0].replace(".json", "_provenance.json")
    new = _UNITS / unit / "problems_provenance.json"
    assert new.is_file() == old.is_file()
    if old.is_file():
        assert new.read_bytes() == old.read_bytes()


def test_name_and_terms_match_old_glossary() -> None:
    old = yaml.safe_load((_REPO / "golden" / "tutor_glossary.yaml").read_text(encoding="utf-8"))
    specs = loader.load_all()
    assert set(old["units"]) == set(_OLD_FILES)  # 옛 표는 세 단원(S68까지)
    for unit, entry in old["units"].items():
        assert specs[unit].name_ko == entry["name_ko"]
        lines = (_UNITS / unit / "glossary.md").read_text(encoding="utf-8").splitlines()
        terms = [line[2:] for line in lines if line.startswith("- ")]
        assert terms == entry["terms"]


def _old_rule_rows(unit: str) -> list[dict[str, object]]:
    """옛 주입기 표 → error_rules.yaml 행 모양(연산 이름 = 옛 함수 이름에서 앞 밑줄을 뗀 것)."""
    rows: list[dict[str, object]] = []

    def step(fn: Callable[..., object], variant: str | None, code: str) -> dict[str, object]:
        return {"op": fn.__name__.lstrip("_"), "variant": variant, "op_code": code}

    if unit == "linear_fn":
        for key, steps in [*old_errors.MISCONCEPTION_RULES.items(), *old_errors.OP_RULES.items()]:
            rows.append({"id": key, "steps": [step(old_errors._RULES[c], v, c) for c, v in steps]})
    elif unit == "sys_eq":
        for key, fn in old_errors.SYS_EQ_RULES.items():
            rows.append({"id": key, "steps": [step(fn, None, old_errors.SYS_EQ_OP)]})
    else:
        for key, fn in old_errors.LINEAR_INEQ_RULES.items():
            rows.append({"id": key, "steps": [step(fn, None, old_errors.LINEAR_INEQ_OP)]})
    return rows


@pytest.mark.parametrize("unit", sorted(_OLD_FILES))
def test_error_rules_match_old_injector_tables(unit: str) -> None:
    raw = yaml.safe_load((_UNITS / unit / "error_rules.yaml").read_text(encoding="utf-8"))
    assert raw["schema"] == "golden.error_rules.v1"
    expected = _old_rule_rows(unit)
    assert len(expected) >= 6  # 표를 실제로 읽었다(공허한 통과 방지)
    assert raw["rules"] == expected
