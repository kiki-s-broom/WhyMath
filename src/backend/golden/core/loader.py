"""단원 로더(S62 · 설계 `core/DESIGN.md` 2절) — `units/` 아래 폴더를 전부 읽는다.

폴더가 늘면 단원이 는다. 이 코드는 단원 이름을 모른다(공통 규칙 6).
"""

from __future__ import annotations

import os
from pathlib import Path

from golden.core.contract import ANSWER_TYPES, UnitSpec, read_problems, read_unit_yaml

# `units/` 경로 덮어쓰기 환경변수(공유 계약 · 테스트용)
UNITS_DIR_ENV = "GOLDEN_UNITS_DIR"

# 기본 `units/` — 이 파일의 부모의 부모(src/backend/golden) 아래
DEFAULT_UNITS_DIR = Path(__file__).resolve().parents[1] / "units"


def units_dir() -> Path:
    """`GOLDEN_UNITS_DIR`가 있으면 그 경로, 없으면 기본 `units/`. 호출 시점에 읽는다."""
    raw = os.environ.get(UNITS_DIR_ENV)
    return Path(raw) if raw else DEFAULT_UNITS_DIR


def read_unit(root: Path) -> UnitSpec:
    """폴더 하나 → `UnitSpec`. 망가진 폴더도 빈 값으로 읽는다 — 틀린 곳은 `validate()`가 말한다.

    `answer_types`는 문항의 `answer_kind` 중 4종 안의 값을 4종 순서로 모은 것이다.
    """
    raw = read_unit_yaml(root)
    kinds = {p.get("answer_kind") for p in read_problems(root)}
    unit_id = raw.get("unit_id")
    name_ko = raw.get("name_ko")
    return UnitSpec(
        unit_id=unit_id if isinstance(unit_id, str) else "",
        name_ko=name_ko if isinstance(name_ko, str) else "",
        root=root,
        answer_types=tuple(t for t in ANSWER_TYPES if t in kinds),
    )


def load_all(root: Path | None = None) -> dict[str, UnitSpec]:
    """`units/` 아래 폴더 전부 → {폴더 이름: UnitSpec}(폴더 이름 순).

    점·밑줄로 시작하는 폴더는 건너뛴다.
    """
    base = root if root is not None else units_dir()
    if not base.is_dir():
        raise FileNotFoundError(f"단원 폴더가 없다: {base}")
    return {
        child.name: read_unit(child)
        for child in sorted(base.iterdir())
        if child.is_dir() and not child.name.startswith((".", "_"))
    }
