"""단원 로더(S62 · 설계 `core/DESIGN.md` 2절) — `units/` 아래 폴더를 전부 읽는다.

폴더가 늘면 단원이 는다. 이 코드는 단원 이름을 모른다(공통 규칙 6).

명령줄: `python -m golden.core.loader` — 단원 폴더 전부를 읽고 검사한다(위반이 있으면 exit 1).
단원을 폴더로 더한 뒤 코드 없이 Contract를 확인하는 명령이다(단원 추가 절차 · S73).
`python -m golden.core.loader --json` — 단원 폴더 이름 목록을 JSON 한 줄로 낸다(폴더 이름 순 ·
0개면 exit 1). 야간 스모크 워크플로가 이 목록으로 matrix를 만든다(S64R · G3 — 단원 이름을 손으로
적는 곳을 없앤다).
"""

from __future__ import annotations

import json
import os
import sys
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


def main(argv: list[str] | None = None) -> int:
    """단원 폴더 전부를 검사해 한 줄씩 출력한다. 위반이 하나라도 있으면 1, 없으면 0.

    `--json`이면 검사 대신 폴더 이름 목록을 JSON 한 줄로 낸다. 그 밖의 인자는 exit 2.
    """
    args = list(argv or [])
    if args not in ([], ["--json"]):
        print("사용법: python -m golden.core.loader [--json]", file=sys.stderr)
        return 2
    specs = load_all()
    if not specs:
        print(f"단원 0개 — {units_dir()}", file=sys.stderr if args else sys.stdout)
        return 1  # 대상 0건은 통과가 아니다
    if args == ["--json"]:
        print(json.dumps(list(specs)))
        return 0
    failed = 0
    for name, spec in specs.items():
        problems = spec.validate()
        kinds = ",".join(spec.answer_types) or "-"
        print(f"{'OK  ' if not problems else 'FAIL'} {name} · {spec.name_ko} · 답 유형 {kinds}")
        for problem in problems:
            print(f"     - {problem}")
        failed += bool(problems)
    print(f"UNITS={len(specs)} · 위반 단원 {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
