"""Subject Contract — 단원 폴더 하나의 모양과 검사(S62 · 설계 `core/DESIGN.md` 2절).

단원 하나 = 폴더 하나(`units/<unit_id>/`) = 파일 다섯 개 · 코드 0개.
`unit.yaml` 필드는 두 개뿐이다(`unit_id`·`name_ko`) — 필드는 두 단원 이상이 다른 값일 때만 둔다
(공통 규칙 5). 세 단원이 같은 값(BKT·되묻기 상한·숙련도 키·학년)은 필드가 아니라 core 상수다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# 답 유형 4종(S56 조사표 `core/ANSWER_TYPES.md`로 닫힌 집합 · 늘리는 것은 core 변경)
ANSWER_TYPES: tuple[str, ...] = ("number", "pair", "range", "expression")

# 단원 폴더의 필수 파일 다섯(이름이 고정이라 필드가 없다 · 장부 B1·B3·B4·B5)
REQUIRED_FILES: tuple[str, ...] = (
    "unit.yaml",
    "problems.json",
    "misconceptions.json",
    "error_rules.yaml",
    "glossary.md",
)

# `unit.yaml` 필드 — 이것 말고 다른 키가 있으면 위반이다(필드는 늘지 않는다 · DESIGN 2절)
UNIT_FIELDS: tuple[str, ...] = ("unit_id", "name_ko")

# 문항 필수 칸(공유 계약 문항 스키마 · DESIGN 2절)
PROBLEM_REQUIRED: tuple[str, ...] = (
    "id",
    "stem",
    "answer",
    "answer_kind",
    "hint1",
    "concept",
    "source",
)

# 답 유형 → 문항이 꼭 가져야 하는 식 칸(DESIGN 1절 「문항의 식 칸」 · 없는 유형은 본문에서 읽는다)
FORMULA_FIELDS: dict[str, str] = {"pair": "equations", "range": "inequality"}


@dataclass(frozen=True)
class UnitSpec:
    """단원 하나. `answer_types`는 저장하지 않고 로더가 문항에서 셈한 값이다(DESIGN 2절)."""

    unit_id: str
    name_ko: str
    root: Path
    answer_types: tuple[str, ...]

    def validate(self) -> list[str]:
        """위반 목록(빈 목록이면 통과). 파일이 없으면 그 파일의 내용 검사는 건너뛴다(위반은 1건)."""
        problems: list[str] = []
        for name in REQUIRED_FILES:
            if not (self.root / name).is_file():
                problems.append(f"필수 파일 없음: {name}")
        if (self.root / "unit.yaml").is_file():
            problems.extend(_check_unit_yaml(self.root))
        if (self.root / "problems.json").is_file():
            problems.extend(_check_problems(self.root / "problems.json"))
        return problems


def read_unit_yaml(root: Path) -> dict[str, Any]:
    """`unit.yaml` → 딕셔너리(파일이 없거나 딕셔너리가 아니면 빈 딕셔너리 — 검사는 validate 몫)."""
    path = root / "unit.yaml"
    if not path.is_file():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


def read_problems(root: Path) -> list[dict[str, Any]]:
    """`problems.json` → 문항 목록(파일이 없거나 목록이 아니면 빈 목록 — 검사는 validate 몫)."""
    path = root / "problems.json"
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [p for p in raw if isinstance(p, dict)] if isinstance(raw, list) else []


def _check_unit_yaml(root: Path) -> list[str]:
    """`unit.yaml` 검사 — 필드가 정확히 두 개 · `unit_id` = 폴더 이름 · `name_ko`가 비지 않음."""
    raw = read_unit_yaml(root)
    problems: list[str] = []
    for key in sorted(set(raw) - set(UNIT_FIELDS)):
        problems.append(f"unit.yaml: 필드가 아니다 {key!r}(DESIGN 2절 · 다른 값일 때만 필드)")
    for key in UNIT_FIELDS:
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            problems.append(f"unit.yaml: {key} 없음")
    unit_id = raw.get("unit_id")
    if isinstance(unit_id, str) and unit_id and unit_id != root.name:
        problems.append(f"unit.yaml: unit_id {unit_id!r} ≠ 폴더 이름 {root.name!r}")
    return problems


def _check_problems(path: Path) -> list[str]:
    """`problems.json` 검사 — 비지 않은 목록 · 필수 칸 · 답 유형 4종 · 식 칸 · ID 중복 없음."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        return ["problems.json: 문항 목록이 비었거나 목록이 아니다"]
    problems: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            problems.append(f"problems.json[{index}]: 문항이 객체가 아니다")
            continue
        label = str(item.get("id", f"#{index}"))
        for key in PROBLEM_REQUIRED:
            if key not in item:
                problems.append(f"problems.json {label}: 필수 칸 없음 {key}")
        kind = item.get("answer_kind")
        if kind not in ANSWER_TYPES:
            problems.append(f"problems.json {label}: answer_kind {kind!r}는 4종 밖")
        elif kind in FORMULA_FIELDS and FORMULA_FIELDS[kind] not in item:
            problems.append(f"problems.json {label}: {kind} 문항에 {FORMULA_FIELDS[kind]} 칸 없음")
        if label in seen:
            problems.append(f"problems.json {label}: ID 중복")
        seen.add(label)
    return problems
