"""S43 튜터 단원 용어 블록(분기 장부 B3 · 설정 · 인용 F-Q1).

무엇을 고정하는가(지시문 S43 할 일 1)
1. 용어 블록은 설정 파일 `golden/tutor_glossary.yaml`에서 읽는다 — 단원 집합이 문항 로더의 단원 표와 같다
   (세 번째 단원을 로더에만 더하고 용어를 빠뜨리면 여기서 막힌다).
2. 일차함수 블록은 기울기·절편·대입, 연립 블록은 가감법·대입법·순서쌍·두 식을 모두 만족.
3. `build_user_prompt`가 **문항의 단원** 블록을 힌트 다음 줄에 넣는다 — 연립 문항에 일차함수 블록이
   들어가지 않고 그 반대도 아니다(단원을 무시하는 구현의 반례).
4. 설정이 틀리면 빈 블록으로 두지 않고 멈춘다(빈 용어 · units 없음 · 모르는 단원).
5. 시스템 프롬프트 `golden/tutor_prompt.md`는 S43이 바꾸지 않았다(지문 고정 — 지시문 「하지 말 것」).
6. 용어에 숫자가 없다(정답 유출 검사 T3R와 겹치지 않게).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from golden import problems, tutor

_REPO = Path(__file__).resolve().parents[2]

# S43 착수 기준 main `a1d20c2c`의 시스템 프롬프트 sha256 — 튜터 개정은 정독 세션 직전 1회 원칙
_TUTOR_PROMPT_SHA256 = "c2e5c8ebfd7a6d32db6a3f13d3cd4e3aef9a95e8982a208122a48bf912debd6b"


@pytest.fixture(autouse=True)
def _fresh_glossary() -> Iterator[None]:
    """설정 읽기 캐시를 테스트마다 비운다(경로를 바꿔 끼우는 테스트가 있다)."""
    tutor._glossary_table.cache_clear()
    yield
    tutor._glossary_table.cache_clear()


def _first(unit: str) -> problems.Problem:
    return problems.load_problems(unit)[0]


def test_glossary_file_is_the_setting_and_units_match_loader() -> None:
    assert tutor.GLOSSARY_PATH == _REPO / "golden" / "tutor_glossary.yaml"
    raw = yaml.safe_load(tutor.GLOSSARY_PATH.read_text(encoding="utf-8"))
    assert set(raw["units"]) == set(problems.UNIT_PROBLEM_FILES)


def test_glossary_terms_per_unit() -> None:
    assert tutor.unit_glossary("linear_fn") == "일차함수 — 기울기, 절편, 대입"
    sys_eq = tutor.unit_glossary("sys_eq")
    assert sys_eq.startswith("연립일차방정식 — ")
    for word in ("가감법", "대입법", "순서쌍", "두 식을 모두 만족"):
        assert word in sys_eq
    # 두 단원 블록이 서로 섞이지 않는다
    assert "기울기" not in sys_eq and "가감법" not in tutor.unit_glossary("linear_fn")


def test_glossary_has_no_digits() -> None:
    for unit in problems.UNIT_PROBLEM_FILES:
        assert not re.search(r"\d", tutor.unit_glossary(unit)), unit


@pytest.mark.parametrize(
    ("unit", "own", "other"),
    [
        ("sys_eq", "단원 용어: 연립일차방정식 — ", "단원 용어: 일차함수"),
        ("linear_fn", "단원 용어: 일차함수 — ", "단원 용어: 연립일차방정식"),
    ],
)
def test_prompt_carries_the_problem_units_block_after_the_hint(
    unit: str, own: str, other: str
) -> None:
    problem = _first(unit)
    lines = tutor.build_user_prompt(problem, [], "모르겠어요").split("\n")
    assert lines[1].startswith("참고 힌트")
    assert lines[2] == "단원 용어: " + tutor.unit_glossary(unit)
    assert lines[2].startswith(own)
    assert not any(line.startswith(other) for line in lines)
    # 용어 블록은 정확히 한 줄이다
    assert sum(line.startswith("단원 용어: ") for line in lines) == 1


def test_problem_without_unit_field_is_linear() -> None:
    """일차함수 문항 JSON에는 `unit` 칸이 없다 — 기본 단원(일차함수) 블록이 붙는다."""
    lf = _first("linear_fn")
    assert "unit" not in lf
    assert "단원 용어: 일차함수 — " in tutor.build_user_prompt(lf, [], "1")


def test_unknown_unit_stops_instead_of_empty_block() -> None:
    with pytest.raises(ValueError):
        tutor.unit_glossary("geometry")
    with pytest.raises(ValueError):
        tutor.build_user_prompt({**_first("sys_eq"), "unit": "geometry"}, [], "1")


@pytest.mark.parametrize(
    "body",
    [
        "schema: x\n",
        "units: {}\n",
        "units:\n  linear_fn:\n    name_ko: 일차함수\n    terms: []\n",
        "units:\n  linear_fn:\n    name_ko: ''\n    terms: [기울기]\n",
        "units:\n  linear_fn:\n    name_ko: 일차함수\n    terms: [기울기, '  ']\n",
    ],
    ids=["no-units", "empty-units", "empty-terms", "empty-name", "blank-term"],
)
def test_broken_setting_stops(body: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "tutor_glossary.yaml"
    path.write_text(body, encoding="utf-8")
    monkeypatch.setattr(tutor, "GLOSSARY_PATH", path)
    with pytest.raises(ValueError):
        tutor.unit_glossary("linear_fn")


def test_setting_change_reaches_prompt_without_code_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B3가 '설정'인 증거 — 값만 바꾸면 프롬프트가 바뀐다(코드는 그대로)."""
    path = tmp_path / "tutor_glossary.yaml"
    path.write_text(
        "units:\n  linear_fn:\n    name_ko: 함수\n    terms: [변화율]\n"
        "  sys_eq:\n    name_ko: 방정식\n    terms: [소거]\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tutor, "GLOSSARY_PATH", path)
    assert "단원 용어: 방정식 — 소거" in tutor.build_user_prompt(_first("sys_eq"), [], "1")


def test_system_prompt_unchanged() -> None:
    digest = hashlib.sha256((_REPO / "golden" / "tutor_prompt.md").read_bytes()).hexdigest()
    assert digest == _TUTOR_PROMPT_SHA256
