"""S69 — 앱 골든 코드(`src/mobile/lib/golden/*.dart` · `lib/main_golden.dart`)에 단원 ID·이름 문자열 0건.

앱은 단원을 하나도 모른다 — 단원 선택은 `GET /golden/units` 목록으로만 그린다. 그래서 `units/`에
폴더를 더하면 앱 코드 변경 없이 단원이 나타난다(공유 계약 · S73 드라이런의 `.dart` 0줄 근거).

찾는 문자열은 박아 두지 않고 `load_all()`에서 읽는다 — 폴더가 늘면 그 단원의 ID·이름도 자동으로 검사한다.
주석도 검사한다(주석의 단원 이름도 "앱이 이 단원을 안다"는 흔적이라 S69가 지웠다).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from golden.core import loader

_REPO = Path(__file__).resolve().parents[2]
_LIB = _REPO / "src" / "mobile" / "lib"

# 검사 대상 — 골든 화면 폴더 전부 + 골든 진입점
_TARGETS = sorted((_LIB / "golden").glob("*.dart")) + [_LIB / "main_golden.dart"]


def _unit_strings() -> set[str]:
    """찾을 문자열 — 단원 폴더 전부의 ID·이름(빈 값 제외)."""
    found: set[str] = set()
    for unit_id, spec in loader.load_all().items():
        found.update(s for s in (unit_id, spec.unit_id, spec.name_ko) if s)
    return found


def hits(text: str, needles: set[str]) -> list[str]:
    """`text`에 나타난 단원 문자열(정렬). ID는 단어 경계로 찾는다(`unit_a`가 `unit_ab`에 걸리지 않게)."""
    out = set()
    for needle in needles:
        pattern = rf"(?<![A-Za-z0-9_]){re.escape(needle)}(?![A-Za-z0-9_])"
        if re.search(pattern, text):
            out.add(needle)
    return sorted(out)


def test_targets_exist_and_are_nonempty() -> None:
    # 대상 0건은 통과가 아니다 — 골든 화면 6파일 + 진입점
    assert len(_TARGETS) >= 7
    assert all(path.is_file() and path.read_text(encoding="utf-8").strip() for path in _TARGETS)


def test_unit_strings_come_from_the_unit_folders() -> None:
    # 세 단원의 ID·이름 = 최소 6개(폴더가 늘면 같이 는다)
    needles = _unit_strings()
    assert len(needles) >= 2 * len(loader.load_all()) >= 6


@pytest.mark.parametrize("path", _TARGETS, ids=lambda p: p.name)
def test_dart_has_no_unit_ids_or_names(path: Path) -> None:
    assert hits(path.read_text(encoding="utf-8"), _unit_strings()) == [], path.name


def test_injected_unit_id_is_caught() -> None:
    # 주입 RED — 실제 dart 파일에 단원 ID 하나를 넣으면 잡힌다(문자열 리터럴 · 주석 둘 다)
    unit_id, spec = next(iter(loader.load_all().items()))
    base = (_LIB / "golden" / "golden_api.dart").read_text(encoding="utf-8")
    assert hits(base, _unit_strings()) == []
    literal = base + f"\nconst String kDefaultUnit = '{unit_id}';\n"
    assert unit_id in hits(literal, _unit_strings())
    comment = base + f"\n// {spec.name_ko} 문항이면 다른 안내\n"
    assert spec.name_ko in hits(comment, _unit_strings())


def test_word_boundary_does_not_overmatch() -> None:
    # 경계 절의 반례 — 단원 ID를 품은 더 긴 식별자는 단원 문자열이 아니다
    unit_id = next(iter(loader.load_all()))
    assert hits(f"final x = '{unit_id}_extra';", {unit_id}) == []
    assert hits(f"final x = 'pre{unit_id}';", {unit_id}) == []
    assert hits(f"final x = '{unit_id}';", {unit_id}) == [unit_id]
