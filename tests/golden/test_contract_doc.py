"""S70 — 정식 Contract 문서(`core/CONTRACT.md`)가 설계(`core/DESIGN.md`)·코드·단원 폴더와 같은가(인용 F-Q3).

완료 기준 ③ 「DESIGN.md와 모순 0(필드 목록 동일 — 테스트로 대조)」의 집행이다. 대조하는 것:
①`unit.yaml` 필드 목록 = CONTRACT 1절 표 = DESIGN 2절 표 = `contract.UNIT_FIELDS` = 단원 폴더 전부의
  `unit.yaml` 키 집합. 필드마다 「다른 값을 가진 단원 2개」 칸은 DESIGN 표의 칸을 글자 그대로 옮긴 것이다.
②파일 다섯 = CONTRACT 2절 표 = DESIGN 2절 「파일 다섯」 줄 = `contract.REQUIRED_FILES`(로더 검사 목록).
③문항 칸(필수·답 유형별 식 칸·선택) = CONTRACT 2-1 표 = DESIGN 2절 「`problems.json` 칸」 줄 = 코드 상수.
④`glossary.md`는 전 단원 10줄 이내 · 규칙 표의 오개념 행 = `misconceptions.json`의 `mis_id`(2-2 끝 문장).

문서는 표 머리줄(구체 앵커)로 읽고, 앵커가 없거나 행이 0개면 실패한다(공허한 통과 금지).
대조기가 실제로 어긋남을 잡는지는 tmp_path 사본에 필드를 더하고 빼서 확인한다(주입 실재도 단언).
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
import yaml
from golden.core import contract, loader

_REPO = Path(__file__).resolve().parents[2]
_CORE = _REPO / "src" / "backend" / "golden" / "core"
_CONTRACT_DOC = _CORE / "CONTRACT.md"
_DESIGN_DOC = _CORE / "DESIGN.md"
_UNITS = _REPO / "src" / "backend" / "golden" / "units"

# 표 머리줄 앵커(문서의 표를 찾는 유일한 열쇠 — 머리줄을 바꾸면 여기도 바꾼다)
_CONTRACT_FIELD_HEAD = "| 필드 | 의미 | 허용값 | 다른 값을 가진 단원 2개(DESIGN 2절 인용) |"
_CONTRACT_FILE_HEAD = "| 파일 | 담는 것 | 장부 | 읽는 코드 | 스키마 |"
_CONTRACT_PROBLEM_HEAD = "| 칸 | 구분 | 뜻 · 허용값 |"
_DESIGN_FIELD_HEAD = "| `unit.yaml` 필드 | 뜻 | 다른 값을 가진 단원 | 장부 |"
# DESIGN 2절의 파일 다섯 줄과 문항 칸 줄(표가 아니라 목록 줄이라 줄 머리로 찾는다)
_DESIGN_FILES_MARK = "하나에 파일 다섯 —"
_DESIGN_PROBLEM_MARK = "- **`problems.json` 칸:**"

# glossary.md 줄 상한(CONTRACT 2-4 · 공유 계약 단원 추가 절차 4)
_GLOSSARY_MAX_LINES = 10

_OP_CODE = re.compile(r"OP_\d{2}")
_TICKED = re.compile(r"`([^`]+)`")


def _table(text: str, head: str) -> list[list[str]]:
    """머리줄 `head` 아래 표의 행(구분줄 다음부터 표가 끝날 때까지)을 칸 목록으로. 0행이면 실패."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == head]
    assert len(starts) == 1, f"표 머리줄이 정확히 하나가 아니다({len(starts)}개): {head}"
    rows: list[list[str]] = []
    for line in lines[starts[0] + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    assert rows, f"표에 행이 0개다: {head}"
    return rows


def _unticked(cell: str) -> str:
    """칸의 `이름` → 이름(백틱이 정확히 한 쌍이어야 한다 — 다른 모양은 표가 망가진 것)."""
    found = _TICKED.fullmatch(cell)
    assert found, f"칸이 `이름` 꼴이 아니다: {cell!r}"
    return found.group(1)


def _design_line(text: str, mark: str) -> str:
    """DESIGN에서 `mark`가 든 줄 하나(정확히 하나여야 한다)."""
    found = [line for line in text.splitlines() if mark in line]
    assert len(found) == 1, f"DESIGN에 {mark!r} 줄이 정확히 하나가 아니다({len(found)}개)"
    return found[0]


def _ticked_between(line: str, start: str, end: str) -> list[str]:
    """줄에서 `start` 뒤 `end` 앞 구간의 백틱 이름들(0개면 실패)."""
    assert start in line and end in line, f"구간 표지 없음: {start!r} … {end!r}"
    names = _TICKED.findall(line.split(start, 1)[1].split(end, 1)[0])
    assert names, f"구간에 이름이 0개다: {start!r} … {end!r}"
    return names


def _unit_keys(units_root: Path) -> dict[str, list[str]]:
    """단원 폴더 전부 → `unit.yaml` 키 목록(파일 순서). 단원 0개면 실패."""
    specs = loader.load_all(units_root)
    assert specs, f"단원 폴더가 0개다: {units_root}"
    return {name: list(contract.read_unit_yaml(spec.root)) for name, spec in specs.items()}


def field_mismatches(contract_doc: Path, design_doc: Path, units_root: Path) -> list[str]:
    """`unit.yaml` 필드 목록의 어긋남(빈 목록이면 넷이 같다). 앵커·행이 없으면 AssertionError."""
    contract_rows = _table(contract_doc.read_text(encoding="utf-8"), _CONTRACT_FIELD_HEAD)
    design_rows = _table(design_doc.read_text(encoding="utf-8"), _DESIGN_FIELD_HEAD)
    in_contract = [_unticked(row[0]) for row in contract_rows]
    in_design = [_unticked(row[0]) for row in design_rows]
    problems: list[str] = []
    if in_contract != in_design:
        problems.append(f"CONTRACT 필드 {in_contract} ≠ DESIGN 필드 {in_design}")
    if in_design != list(contract.UNIT_FIELDS):
        problems.append(f"DESIGN 필드 {in_design} ≠ contract.UNIT_FIELDS {contract.UNIT_FIELDS}")
    for unit, keys in _unit_keys(units_root).items():
        if sorted(keys) != sorted(in_design):
            problems.append(f"{unit}/unit.yaml 키 {sorted(keys)} ≠ 필드 {sorted(in_design)}")
    # 「다른 값을 가진 단원 2개」 칸은 DESIGN 표의 칸 그대로(인용) · 값이 두 개이고 서로 다르다
    design_cells = {_unticked(row[0]): row[2] for row in design_rows}
    for row in contract_rows:
        name, cell = _unticked(row[0]), row[3]
        if name in design_cells and cell != design_cells[name]:
            problems.append(f"{name}: CONTRACT 칸 {cell!r} ≠ DESIGN 칸 {design_cells[name]!r}")
        values = [v.strip() for v in cell.split(",")]
        if len(values) != 2 or len(set(values)) != 2 or not all(values):
            problems.append(f"{name}: 다른 값을 가진 단원 2개가 아니다({cell!r})")
    return problems


def file_mismatches(contract_doc: Path, design_doc: Path) -> list[str]:
    """파일 다섯 목록의 어긋남 — CONTRACT 2절 표 · DESIGN 2절 줄 · `contract.REQUIRED_FILES`."""
    rows = _table(contract_doc.read_text(encoding="utf-8"), _CONTRACT_FILE_HEAD)
    in_contract = [_unticked(row[0]) for row in rows]
    line = _design_line(design_doc.read_text(encoding="utf-8"), _DESIGN_FILES_MARK)
    in_design = _ticked_between(line, _DESIGN_FILES_MARK, "(코드 0개)")
    problems: list[str] = []
    if in_contract != in_design:
        problems.append(f"CONTRACT 파일 {in_contract} ≠ DESIGN 파일 {in_design}")
    if in_design != list(contract.REQUIRED_FILES):
        problems.append(f"DESIGN 파일 {in_design} ≠ REQUIRED_FILES {contract.REQUIRED_FILES}")
    return problems


def problem_field_mismatches(contract_doc: Path, design_doc: Path) -> list[str]:
    """문항 칸(필수·식 칸·선택)의 어긋남 — CONTRACT 2-1 표 · DESIGN 2절 줄 · 코드 상수."""
    rows = _table(contract_doc.read_text(encoding="utf-8"), _CONTRACT_PROBLEM_HEAD)
    by_kind: dict[str, list[str]] = {}
    for row in rows:
        by_kind.setdefault(row[1], []).append(_unticked(row[0]))
    line = _design_line(design_doc.read_text(encoding="utf-8"), _DESIGN_PROBLEM_MARK)
    design_required = _ticked_between(line, "필수 ", " · 답 유형별")
    design_formula = _ticked_between(line, "답 유형별 ", " · 선택")
    design_optional = _ticked_between(line, " · 선택 ", "`unit` 칸은 없다")
    formula_rows = {f"`{kind}`면 필수": [name] for kind, name in contract.FORMULA_FIELDS.items()}
    expected = {
        "필수": list(contract.PROBLEM_REQUIRED),
        **formula_rows,
        "선택": design_optional,
    }
    problems: list[str] = []
    if by_kind != expected:
        problems.append(f"CONTRACT 문항 칸 {by_kind} ≠ 기대 {expected}")
    if design_required != list(contract.PROBLEM_REQUIRED):
        problems.append(f"DESIGN 필수 칸 {design_required} ≠ PROBLEM_REQUIRED")
    if design_formula != list(contract.FORMULA_FIELDS.values()):
        problems.append(f"DESIGN 식 칸 {design_formula} ≠ FORMULA_FIELDS {contract.FORMULA_FIELDS}")
    return problems


# ──────────────────────────────────────────────────────────────────────
# 실물 대조(완료 기준 ③)
# ──────────────────────────────────────────────────────────────────────


def test_unit_yaml_fields_match_design_code_and_every_unit() -> None:
    assert field_mismatches(_CONTRACT_DOC, _DESIGN_DOC, _UNITS) == []


def test_five_files_match_design_and_loader_list() -> None:
    assert file_mismatches(_CONTRACT_DOC, _DESIGN_DOC) == []


def test_problem_fields_match_design_and_code() -> None:
    assert problem_field_mismatches(_CONTRACT_DOC, _DESIGN_DOC) == []


def test_answer_kind_row_names_exactly_the_four_types() -> None:
    rows = _table(_CONTRACT_DOC.read_text(encoding="utf-8"), _CONTRACT_PROBLEM_HEAD)
    [row] = [r for r in rows if r[0] == "`answer_kind`"]
    assert _TICKED.findall(row[2]) == list(contract.ANSWER_TYPES)


def test_glossary_is_ten_lines_or_fewer_in_every_unit() -> None:
    specs = loader.load_all(_UNITS)
    assert specs, "단원 폴더가 0개다"
    over = {
        name: n
        for name, spec in specs.items()
        if (n := len((spec.root / "glossary.md").read_text(encoding="utf-8").splitlines()))
        > _GLOSSARY_MAX_LINES
    }
    assert over == {}
    assert f"**{_GLOSSARY_MAX_LINES}줄 이내**" in _CONTRACT_DOC.read_text(encoding="utf-8")


def test_rule_rows_equal_misconception_rows_in_every_unit() -> None:
    specs = loader.load_all(_UNITS)
    assert specs, "단원 폴더가 0개다"
    for name, spec in specs.items():
        rules = yaml.safe_load((spec.root / "error_rules.yaml").read_text(encoding="utf-8"))
        rule_ids = {r["id"] for r in rules["rules"] if not _OP_CODE.fullmatch(r["id"])}
        raw = json.loads((spec.root / "misconceptions.json").read_text(encoding="utf-8"))
        mis_ids = {row["mis_id"] for row in raw["misconceptions"]}
        assert rule_ids, f"{name}: 규칙 표에 오개념 행이 0개다"
        assert rule_ids == mis_ids, name


# ──────────────────────────────────────────────────────────────────────
# 주입 — 대조기가 어긋남을 실제로 잡는가(사본 · tmp_path)
# ──────────────────────────────────────────────────────────────────────


def _copy_with(tmp_path: Path, source: Path, old: str, new: str) -> Path:
    """`source`의 사본에서 `old`(정확히 1건)를 `new`로 바꿔 tmp_path에 쓴다. 주입 실재를 단언한다."""
    original = source.read_text(encoding="utf-8")
    assert original.count(old) == 1, f"주입 자리가 정확히 1건이 아니다: {old!r}"
    mutated = original.replace(old, new)
    assert mutated != original
    target = tmp_path / source.name
    target.write_text(mutated, encoding="utf-8")
    assert target.read_text(encoding="utf-8") != original
    return target


_UNIT_ID_ROW = next(
    line
    for line in _CONTRACT_DOC.read_text(encoding="utf-8").splitlines()
    if line.startswith("| `unit_id` |")
)
_NAME_KO_ROW = next(
    line
    for line in _CONTRACT_DOC.read_text(encoding="utf-8").splitlines()
    if line.startswith("| `name_ko` |")
)
_DESIGN_NAME_KO_ROW = next(
    line
    for line in _DESIGN_DOC.read_text(encoding="utf-8").splitlines()
    if line.startswith("| `name_ko` |")
)


@pytest.mark.parametrize(
    ("doc", "old", "new"),
    [
        # CONTRACT 표에 필드 하나 더하기(초안에서 빠진 `grade`를 되살린 꼴)
        ("contract", _UNIT_ID_ROW, _UNIT_ID_ROW + "\n| `grade` | 학년 | 중2 | 중2, 중3 |"),
        # CONTRACT 표에서 필드 하나 빼기
        ("contract", _NAME_KO_ROW + "\n", ""),
        # DESIGN 표에 필드 하나 더하기
        (
            "design",
            _DESIGN_NAME_KO_ROW,
            _DESIGN_NAME_KO_ROW + "\n| `max_turns` | 되묻기 | 3, 4 | B8 |",
        ),
        # 「다른 값을 가진 단원」 칸이 DESIGN 인용과 다름
        ("contract", "| 일차함수, 연립일차방정식 |", "| 일차함수, 일차함수 |"),
    ],
    ids=["contract-add", "contract-remove", "design-add", "contract-cell"],
)
def test_injected_field_drift_is_caught(tmp_path: Path, doc: str, old: str, new: str) -> None:
    assert field_mismatches(_CONTRACT_DOC, _DESIGN_DOC, _UNITS) == []  # 주입 전 대조군
    if doc == "contract":
        mutated = _copy_with(tmp_path, _CONTRACT_DOC, old, new)
        assert field_mismatches(mutated, _DESIGN_DOC, _UNITS) != []
    else:
        mutated = _copy_with(tmp_path, _DESIGN_DOC, old, new)
        assert field_mismatches(_CONTRACT_DOC, mutated, _UNITS) != []


def test_injected_unit_yaml_key_is_caught(tmp_path: Path) -> None:
    units = tmp_path / "units"
    shutil.copytree(_UNITS, units)
    target = units / "sys_eq" / "unit.yaml"
    original = target.read_text(encoding="utf-8")
    target.write_text(original + "grade: 중2\n", encoding="utf-8")
    assert target.read_text(encoding="utf-8") != original
    assert field_mismatches(_CONTRACT_DOC, _DESIGN_DOC, units) != []


def test_injected_file_list_drift_is_caught(tmp_path: Path) -> None:
    row = next(
        line
        for line in _CONTRACT_DOC.read_text(encoding="utf-8").splitlines()
        if line.startswith("| `glossary.md` |")
    )
    mutated = _copy_with(tmp_path, _CONTRACT_DOC, row + "\n", "")
    assert file_mismatches(mutated, _DESIGN_DOC) != []


def test_injected_problem_field_drift_is_caught(tmp_path: Path) -> None:
    mutated = _copy_with(tmp_path, _CONTRACT_DOC, "| `cand_id` | 선택 |", "| `cand_id` | 필수 |")
    assert problem_field_mismatches(mutated, _DESIGN_DOC) != []


def test_missing_anchor_or_empty_table_fails_instead_of_passing(tmp_path: Path) -> None:
    # 머리줄이 바뀌면(앵커 없음) 0건 통과가 아니라 실패한다
    renamed = _copy_with(tmp_path, _CONTRACT_DOC, _CONTRACT_FIELD_HEAD, "| 필드 이름 | 뜻 |")
    with pytest.raises(AssertionError, match="표 머리줄"):
        field_mismatches(renamed, _DESIGN_DOC, _UNITS)
    # 행을 전부 지운 표도 실패한다
    (tmp_path / "empty").mkdir()
    emptied = _copy_with(
        tmp_path / "empty", _CONTRACT_DOC, _UNIT_ID_ROW + "\n" + _NAME_KO_ROW + "\n", ""
    )
    with pytest.raises(AssertionError, match="행이 0개"):
        field_mismatches(emptied, _DESIGN_DOC, _UNITS)
