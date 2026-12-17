"""S62 — Subject Contract 로더·스키마(`golden.core.contract`·`golden.core.loader`) 동결.

①세 단원 로드·검증 통과 ②망가진 폴더는 위반으로 잡힌다(필수 파일·답 유형 오타·필드 아닌 키·폴더 이름)
③폴더를 하나 더 만들면 `load_all` 결과가 하나 는다(자동 발견) ④옛 경로와 두 벌이 같다.

S68(옛 분기 삭제): 일차함수 옛 경로 사본(`golden/data/problems_linear_fn.json`·`misconceptions_lf.json`)과
옛 주입기 표를 지웠다. ④는 지우기 직전에 뜬 스냅숏(`characterization/error_rules_legacy.json` — 옛 표의
행 모양과 지운 두 파일의 sha256 · `injector_legacy.json` — 옛 `topic_misconception` 출력)과 견준다.
S68R1(반복 회차 1): 콘텐츠 파이프라인이 확정 문항·출처 사이드카를 단원 폴더에 쓰고 읽게 바꾸고 연립·부등식
옛 경로 사본(`golden/data/problems_<unit>.json`·`…_provenance.json`)을 지웠다 — 지우기 직전 지문은
`characterization/content_paths_legacy.json`에 있다. 연립·부등식 오개념 사본
(`golden/data/misconceptions_<unit>.json`)은 문항 스펙이 그 경로를 적고 있고 스펙 글이 생성 프롬프트에
그대로 들어가 해시가 동결돼 있어(`test_content_range.py`) 남았다 — 그 둘은 파일끼리 그대로 견준다.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml
from golden.content.review import _dump_problems
from golden.core import contract, loader

_REPO = Path(__file__).resolve().parents[2]
_OLD_DATA = _REPO / "golden" / "data"
_UNITS = _REPO / "src" / "backend" / "golden" / "units"

_CHAR = Path(__file__).resolve().parent / "characterization"
# S68 직전 옛 주입기 표·지운 사본 지문 / 옛 주입기 출력(개념 오개념 고르기)
_RULES_SNAPSHOT = json.loads((_CHAR / "error_rules_legacy.json").read_text(encoding="utf-8"))
_INJECTOR_SNAPSHOT = json.loads((_CHAR / "injector_legacy.json").read_text(encoding="utf-8"))

# 단원 → 옛 경로 파일(문항 · 오개념) — 두 벌 동결의 짝
_OLD_FILES = {
    "linear_fn": ("problems_linear_fn.json", "misconceptions_lf.json"),
    "sys_eq": ("problems_sys_eq.json", "misconceptions_sys_eq.json"),
    "linear_ineq": ("problems_linear_ineq.json", "misconceptions_linear_ineq.json"),
}
# S68에서 지운 단원(옛 경로 사본 없음 — 스냅숏 지문으로 견준다)
_DELETED_UNIT = "linear_fn"
# S68R1이 문항·사이드카 사본을 지운 단원 — 지우기 직전 지문(콘텐츠 경로 스냅숏)
_CONTENT_SNAPSHOT = json.loads((_CHAR / "content_paths_legacy.json").read_text(encoding="utf-8"))[
    "units"
]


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


# ── ④ 옛 경로와 두 벌이 같다 ─────────────────────────────────────────────────


def _before_append(unit: str) -> tuple[str, str]:
    """S77: 이어 붙이기(`review --append`) 전의 문항 글·사이드카 글을 되살린다.

    S77이 문항 31~60을 파일 뒤에 이어 붙이고 사이드카에 `append_rounds`를 더했다(`record_count`도
    늘었다). 이어 붙이기는 앞 문항을 바이트 그대로 두고 회차 기록만 더하므로, 회차 기록이 말하는 만큼
    앞 문항만 CLI 직렬화기로 다시 쓰고 사이드카에서 회차 기록을 걷어 내면 이어 붙이기 전 글이 된다.
    이어 붙인 적이 없으면 지금 글을 그대로 돌려준다.
    """
    problems_text = (_UNITS / unit / "problems.json").read_text(encoding="utf-8")
    prov_path = _UNITS / unit / "problems_provenance.json"
    prov_text = prov_path.read_text(encoding="utf-8") if prov_path.is_file() else ""
    meta = json.loads(prov_text) if prov_text else {}
    rounds = meta.pop("append_rounds", None)
    if not rounds:
        return problems_text, prov_text
    rows = json.loads(problems_text)
    before = rounds[0]["record_count_before"]
    # 회차 기록이 실제 파일과 맞는다 — 뒤 문항이 회차마다 더한 ID 그대로이고 수도 맞다
    assert [p["id"] for p in rows[before:]] == [i for r in rounds for i in r["added_ids"]]
    assert meta["record_count"] == len(rows) == rounds[-1]["record_count_after"]
    meta["record_count"] = before
    return (
        _dump_problems(rows[:before]),
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
    )


def _old_problems_text(unit: str) -> str:
    """단원 폴더 `problems.json`에서 S64가 더한 칸을 걷어 낸 글 — 옛 경로 파일과 글자까지 같아야 한다.

    S64(설계 `core/DESIGN.md` 1절 「개념 오개념 고르기」): 옛 주입기가 본문 유형으로 고르던 개념 오개념을
    문항 `misconception_ids` 칸으로 옮겼다(일차함수만 · 칸이 이미 있는 단원은 옛 파일 그대로).
    """
    # S77: 이어 붙인 단원은 이어 붙이기 전 글(옛 30문항)로 견준다
    text = _before_append(unit)[0]
    if unit != _DELETED_UNIT:
        return text
    rows = json.loads(text)
    for problem in rows:
        problem.pop("misconception_ids", None)
    return json.dumps(rows, ensure_ascii=False, indent=2) + "\n"


@pytest.mark.parametrize("unit", sorted(_OLD_FILES))
def test_data_files_are_copies_of_old_paths(unit: str) -> None:
    problems_file, misconceptions_file = _OLD_FILES[unit]
    new_mis = (_UNITS / unit / "misconceptions.json").read_bytes()
    if unit == _DELETED_UNIT:
        # 지운 사본 — 지우기 직전 지문(sha256)과 견준다
        sha = _RULES_SNAPSHOT["deleted_files_sha256"]
        assert (
            not (_OLD_DATA / problems_file).exists()
            and not (_OLD_DATA / misconceptions_file).exists()
        )
        assert (
            hashlib.sha256(_old_problems_text(unit).encode("utf-8")).hexdigest()
            == sha[problems_file]
        )
        assert hashlib.sha256(new_mis).hexdigest() == sha[misconceptions_file]
    else:
        # S68R1: 문항 사본은 지웠다 — 지우기 직전 사본 지문(스냅숏)과 단원 폴더 파일이 같다
        snap = _CONTENT_SNAPSHOT[unit]
        assert snap["unit_problems_path"] == f"golden/data/{problems_file}"
        assert not (_OLD_DATA / problems_file).exists()
        assert (
            hashlib.sha256(_old_problems_text(unit).encode("utf-8")).hexdigest()
            == snap["unit_problems_sha256"]
        )
        # 오개념 사본은 남았다(스펙 경로 · 프롬프트 해시 동결) — 파일끼리 견준다
        assert new_mis == (_OLD_DATA / misconceptions_file).read_bytes()
        assert hashlib.sha256(new_mis).hexdigest() == snap["misconceptions_sha256"]


def test_only_the_topic_field_was_added() -> None:
    # 더한 칸은 일차함수 5문항이고, 그 값은 옛 `topic_misconception` 출력(스냅숏)이다(공허한 통과 방지)
    rows = json.loads((_UNITS / _DELETED_UNIT / "problems.json").read_text(encoding="utf-8"))
    topic = _INJECTOR_SNAPSHOT["units"][_DELETED_UNIT]["topic"]
    assert sum("misconception_ids" in problem for problem in rows) == 5
    assert len(rows) == len(topic) == 30
    for problem in rows:
        want = topic[problem["id"]]
        assert problem.get("misconception_ids") == ([want] if want else None), problem["id"]


@pytest.mark.parametrize("unit", sorted(_OLD_FILES))
def test_provenance_sidecar_travels_with_generated_problems(unit: str) -> None:
    # 공통 규칙 14 — 파이프라인 문항의 출처 사이드카는 문항과 함께 다닌다.
    # S68R1: 옛 경로 사본은 지웠다 — 파이프라인 단원은 지우기 직전 사본 지문(스냅숏)과 단원 폴더 파일이 같고,
    # 파이프라인을 타지 않은 단원(일차함수)은 사이드카가 없다.
    old = _OLD_DATA / _OLD_FILES[unit][0].replace(".json", "_provenance.json")
    new = _UNITS / unit / "problems_provenance.json"
    assert not old.exists()
    assert new.is_file() == (unit in _CONTENT_SNAPSHOT)
    if unit in _CONTENT_SNAPSHOT:
        # S77: 이어 붙이기가 사이드카에 회차 기록만 더했다 — 걷어 낸 글이 지우기 직전 지문과 같다
        before = _before_append(unit)[1]
        assert hashlib.sha256(before.encode("utf-8")).hexdigest() == (
            _CONTENT_SNAPSHOT[unit]["review_provenance_sha256"]
        )


def test_name_and_terms_match_old_glossary() -> None:
    # 옛 표(`golden/tutor_glossary.yaml`)는 S68R1이 지웠다(지표 단원 혼동도 단원 폴더를 읽는다) —
    # 지우기 직전 글(`characterization/glossary_legacy.json`의 `source_yaml`)과 견준다
    glossary_snapshot = json.loads((_CHAR / "glossary_legacy.json").read_text(encoding="utf-8"))
    assert not (_REPO / glossary_snapshot["source_file"]).exists()
    old = glossary_snapshot["source_yaml"]
    specs = loader.load_all()
    assert set(old["units"]) == set(_OLD_FILES)  # 옛 표는 세 단원
    for unit, entry in old["units"].items():
        assert specs[unit].name_ko == entry["name_ko"]
        lines = (_UNITS / unit / "glossary.md").read_text(encoding="utf-8").splitlines()
        terms = [line[2:] for line in lines if line.startswith("- ")]
        assert terms == entry["terms"]


# S62R(G1): 식 구조별 연산(`se_*`·`li_*`)이 식 구조 무관 연산으로 바뀌었다 — 옛 이름 → (새 이름, 변형).
# 「적용 아님」 연산은 빈 단계(`steps: []`)가 됐다. 이 표가 옛 표에서 새 표로 가는 유일한 길이다
# (값을 손으로 적지 않는다 · 설계 `core/DESIGN.md` 6-2).
_S62R_RENAME: dict[str, tuple[str, str | None] | None] = {
    "se_lhs_only": ("scale_partial", "match"),
    "se_one_equation": ("first_relation_only", None),
    "se_transpose_sign": ("transpose_keep_sign", None),
    "se_partial_multiply": ("scale_partial", "lcm"),
    "se_distribute_first_only": ("distribute_first_only", "mul"),
    "se_negative_distribute": ("distribute_keep_sign", None),
    "se_not_applicable": None,
    "li_keep_direction": ("keep_direction", None),
    "li_transpose_flips": ("flip_on_transpose", None),
    "li_transpose_sign": ("transpose_keep_sign", None),
    "li_partial_multiply": ("scale_partial", "lcm"),
    "li_not_applicable": None,
}


def _renamed(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """옛 표 행 → S62R 이름의 행(이름표에 없는 연산 — 본문 일차식 `op01`~`op08` — 은 그대로)."""
    out: list[dict[str, object]] = []
    for row in rows:
        steps = []
        for step in row["steps"]:  # type: ignore[attr-defined]
            if step["op"] not in _S62R_RENAME:
                steps.append(step)
                continue
            target = _S62R_RENAME[step["op"]]
            if target is not None:
                steps.append({"op": target[0], "variant": target[1], "op_code": step["op_code"]})
        out.append({"id": row["id"], "steps": steps})
    return out


@pytest.mark.parametrize("unit", sorted(_OLD_FILES))
def test_error_rules_match_old_injector_tables(unit: str) -> None:
    raw = yaml.safe_load((_UNITS / unit / "error_rules.yaml").read_text(encoding="utf-8"))
    assert raw["schema"] == "golden.error_rules.v1"
    expected = _RULES_SNAPSHOT["rules"][unit]
    assert len(expected) >= 6  # 표를 실제로 읽었다(공허한 통과 방지)
    assert raw["rules"] == _renamed(expected)
