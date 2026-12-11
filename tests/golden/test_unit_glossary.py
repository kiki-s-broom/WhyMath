"""S43 튜터 단원 용어 블록(분기 장부 B3 · 설정 · 인용 F-Q1) — S68부터 단원 폴더 `glossary.md`(core).

무엇을 고정하는가(지시문 S43 할 일 1)
1. 용어 블록은 설정 파일에서 읽는다 — S68: 옛 표 `golden/tutor_glossary.yaml`(튜터 쪽 · `unit_glossary`)을
   지웠고, 단원 폴더의 `glossary.md`(`golden.core.tutor.glossary`)가 정본이다. 단원 집합 = 단원 폴더
   (`load_all`) — 폴더마다 용어 파일이 있어야 한다(필수 파일 · `core/contract.py`).
2. 일차함수 블록은 기울기·절편·대입, 연립 블록은 가감법·대입법·순서쌍·두 식을 모두 만족.
3. `build_user_prompt`가 **문항의 단원** 블록을 힌트 다음 줄에 넣는다 — 연립 문항에 일차함수 블록이
   들어가지 않고 그 반대도 아니다(단원을 무시하는 구현의 반례).
4. 설정이 틀리면 빈 블록으로 두지 않고 멈춘다(빈 용어 · 빈 낱말 · 빈 이름 · 모르는 단원).
5. 시스템 프롬프트 `golden/tutor_prompt.md`는 S43이 바꾸지 않았다(지문 고정 — 지시문 「하지 말 것」).
6. 용어에 숫자가 없다(정답 유출 검사 T3R와 겹치지 않게).

S68에서 지운 테스트: `test_broken_setting_stops[no-units]`·`[empty-units]` — 지운 옛 yaml 표의
`units:` 칸 모양을 검사했다(단원 폴더에는 그 칸이 없다 · 폴더가 없으면 `test_unknown_unit_stops…`가 본다).
지운 표의 읽기 캐시를 비우던 자동 픽스처도 지웠다.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import shutil
from pathlib import Path

import pytest
from golden.core import tutor as core_tutor
from golden.core.loader import DEFAULT_UNITS_DIR, load_all

from golden import problems, tutor

_REPO = Path(__file__).resolve().parents[2]

# 시스템 프롬프트 sha256 — 튜터 개정은 정독 세션 직전 1회 원칙(S43 기준 `c2e5c8ebfd7a`).
# S65R(G5 원인): 1행의 단원 이름 「일차함수」와 5항의 단원 용어 「대입」을 뺐다 — 네 단원 공용 프롬프트가 한 단원을 말하면
# 다른 단원 튜터가 「기울기·절편」을 끌어온다(LATER S43·S62 줄 · test_s65r_tutor_prompt_unit_neutral.py)
_TUTOR_PROMPT_SHA256 = "6d610ab8fe12805f07dbf25ea094db87ad012e8913f665e1b85f14cf84c1cbfb"


def _first(unit: str) -> problems.Problem:
    return problems.load_problems(unit)[0]


def _glossary(unit: str) -> str:
    return core_tutor.glossary(load_all()[unit])


def test_glossary_file_is_the_setting_and_units_match_loader() -> None:
    assert not hasattr(tutor, "GLOSSARY_PATH") and not hasattr(tutor, "unit_glossary")  # S68 삭제
    for unit, spec in load_all().items():
        assert (spec.root / core_tutor.GLOSSARY_FILE).is_file(), unit
    assert set(load_all()) >= {"linear_fn", "sys_eq", "linear_ineq"}


def test_glossary_terms_per_unit() -> None:
    assert _glossary("linear_fn") == "일차함수 — 기울기, 절편, 대입"
    sys_eq = _glossary("sys_eq")
    assert sys_eq.startswith("연립일차방정식 — ")
    for word in ("가감법", "대입법", "순서쌍", "두 식을 모두 만족"):
        assert word in sys_eq
    # 두 단원 블록이 서로 섞이지 않는다
    assert "기울기" not in sys_eq and "가감법" not in _glossary("linear_fn")


def test_glossary_has_no_digits() -> None:
    for unit in load_all():
        assert not re.search(r"\d", _glossary(unit)), unit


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
    assert lines[2] == "단원 용어: " + _glossary(unit)
    assert lines[2].startswith(own)
    assert not any(line.startswith(other) for line in lines)
    # 용어 블록은 정확히 한 줄이다
    assert sum(line.startswith("단원 용어: ") for line in lines) == 1


def test_problem_without_unit_field_is_linear() -> None:
    """일차함수 문항에는 `unit` 칸이 없다 — 기본 단원(일차함수) 블록이 붙는다."""
    lf = _first("linear_fn")
    assert "unit" not in lf
    assert "단원 용어: 일차함수 — " in tutor.build_user_prompt(lf, [], "1")


def test_unknown_unit_stops_instead_of_empty_block() -> None:
    with pytest.raises(ValueError):
        problems.unit_spec("geometry")
    with pytest.raises(ValueError):
        tutor.build_user_prompt({**_first("sys_eq"), "unit": "geometry"}, [], "1")


@pytest.mark.parametrize(
    "body",
    ["# 용어\n", "- 기울기\n-   \n"],
    ids=["empty-terms", "blank-term"],
)
def test_broken_setting_stops(body: str, tmp_path: Path) -> None:
    root = tmp_path / "linear_fn"
    shutil.copytree(DEFAULT_UNITS_DIR / "linear_fn", root)
    (root / core_tutor.GLOSSARY_FILE).write_text(body, encoding="utf-8")
    spec = dataclasses.replace(load_all()["linear_fn"], root=root)
    with pytest.raises(ValueError, match="낱말"):
        core_tutor.glossary(spec)


def test_broken_setting_stops_on_empty_name() -> None:
    spec = dataclasses.replace(load_all()["linear_fn"], name_ko="  ")
    with pytest.raises(ValueError, match="name_ko"):
        core_tutor.glossary(spec)


def test_setting_change_reaches_prompt_without_code_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B3가 '설정'인 증거 — 단원 폴더의 값만 바꾸면 프롬프트가 바뀐다(코드는 그대로)."""
    units = tmp_path / "units"
    shutil.copytree(DEFAULT_UNITS_DIR, units)
    (units / "sys_eq" / core_tutor.GLOSSARY_FILE).write_text("- 소거\n", encoding="utf-8")
    monkeypatch.setenv("GOLDEN_UNITS_DIR", str(units))
    assert "단원 용어: 연립일차방정식 — 소거\n" in tutor.build_user_prompt(
        _first("sys_eq"), [], "1"
    )


def test_system_prompt_unchanged() -> None:
    digest = hashlib.sha256((_REPO / "golden" / "tutor_prompt.md").read_bytes()).hexdigest()
    assert digest == _TUTOR_PROMPT_SHA256
