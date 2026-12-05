"""S62 — 공통 규칙 6 동결: `core/` 아래 `.py`에 단원 ID·이름 문자열과 단원 비교가 0건.

단원 ID·이름 목록은 손으로 적지 않고 `load_all()`이 찾은 폴더 이름과 `name_ko`를 쓴다 — 단원 폴더가 늘면 검사 대상도 는다.
주입 테스트가 같은 검사기로 RED를 확인한다(정상 입력에서 초록인 것만으로는 보호의 증거가 아니다).
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from golden.core import loader

_CORE = Path(__file__).resolve().parents[2] / "src" / "backend" / "golden" / "core"

# 단원 비교 꼴(공통 규칙 6의 grep과 같은 세 가지)
_UNIT_COMPARE = re.compile(r"unit ==|unit_id ==|if unit")


def _hits(core_dir: Path, unit_ids: list[str]) -> tuple[int, list[str]]:
    """(스캔한 .py 수, 위반 줄 목록). 위반 = 단원 ID·이름 문자열 또는 단원 비교."""
    scanned = 0
    found: list[str] = []
    for path in sorted(core_dir.rglob("*.py")):
        scanned += 1
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if _UNIT_COMPARE.search(line) or any(uid in line for uid in unit_ids):
                found.append(f"{path.name}:{number}: {line.strip()}")
    return scanned, found


def _unit_ids() -> list[str]:
    """단원 ID와 이름(`name_ko`) 전부 — 둘 다 core에 나타나면 안 된다(원칙 ②)."""
    specs = loader.load_all()
    assert len(specs) >= 3  # 단원을 실제로 찾았다(공허한 통과 방지)
    names = [spec.name_ko for spec in specs.values() if spec.name_ko]
    assert len(names) == len(specs)
    return sorted(specs) + names


def test_core_has_no_unit_strings() -> None:
    scanned, found = _hits(_CORE, _unit_ids())
    assert scanned >= 3  # __init__·contract·loader — 스캔 0건은 실패
    assert found == []


@pytest.mark.parametrize(
    "injected",
    [
        'DEFAULT = "linear_fn"',
        "    if unit == spec.unit_id:",
        "ok = unit_id == other",
        "if unit:",
        "same = unit == other",  # `unit ==` 갈래만 걸리는 줄
        '    label = "일차함수"',  # 단원 이름(`name_ko`)
    ],
)
def test_injected_unit_string_turns_red(tmp_path: Path, injected: str) -> None:
    # 주입: core 사본에 한 줄을 넣으면 검사기가 그 줄을 잡는다
    copy = tmp_path / "core"
    shutil.copytree(_CORE, copy)
    target = copy / "contract.py"
    original = target.read_text(encoding="utf-8")
    target.write_text(original + "\n" + injected + "\n", encoding="utf-8")
    assert target.read_text(encoding="utf-8") != original  # 주입이 실제로 들어갔다
    _, found = _hits(copy, _unit_ids())
    assert len(found) == 1 and injected.strip() in found[0]
