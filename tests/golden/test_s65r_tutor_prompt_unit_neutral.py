"""S65R(G5 원인 · 단원 혼동) — 네 단원 공용 튜터 시스템 프롬프트가 단원을 말하지 않는다.

1회차 실제 모델 회귀에서 튜터가 일차함수 낱말(「기울기」·「절편」)을 다른 단원 문항에 썼다 — S59
`linear_ineq` 35세션 · S66 `sys_eq` 111 · `linear_ineq` 46 · S73 `poly_muldiv` 16(`GATE.md` 6절).
공용 시스템 프롬프트 1행이 「학생이 일차함수 문제를 스스로 풀도록」이었다(LATER S43·S62가 발견하고
미뤄 둔 갭). 단원은 사용자 프롬프트의 「단원 용어」 줄(`core/tutor.glossary` · 단원 폴더)만 알려 준다.
여기서 고정하는 것: 시스템 프롬프트에 **어느 단원의 이름도 · 어느 단원의 용어 낱말도** 없다
(단원 폴더가 늘면 검사 대상이 는다 — 이름을 적지 않는다).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from golden.core import loader
from golden.core import tutor as core_tutor

_PROMPT = (Path(__file__).resolve().parents[2] / "golden" / "tutor_prompt.md").read_text(
    encoding="utf-8"
)
_SPECS = loader.load_all()


def test_units_found() -> None:
    assert len(_SPECS) >= 4  # 공허한 통과 방지


@pytest.mark.parametrize("unit", sorted(_SPECS))
def test_system_prompt_names_no_unit(unit: str) -> None:
    spec = _SPECS[unit]
    assert spec.name_ko not in _PROMPT, spec.name_ko
    for term in core_tutor.terms(spec):
        assert term not in _PROMPT, (unit, term)


def test_unit_still_reaches_the_tutor_through_the_glossary_line() -> None:
    # 단원을 뺐어도 튜터는 사용자 프롬프트의 용어 줄로 단원을 안다 — 시스템 프롬프트가 그 줄을 가리킨다
    assert "단원 용어" in _PROMPT and "{glossary}" in core_tutor.PROMPT_HEAD
