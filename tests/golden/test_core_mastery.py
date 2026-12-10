"""S64 — core 숙련도(`golden.core.mastery`)가 옛 단원별 BKT(`golden.mastery.bkt.update`)와 같다.

BKT 네 값은 세 단원이 같아 core 상수다(설계 `core/DESIGN.md` 3절). 단원 값이 갈리면 그 값은
`unit.yaml` 필드로 돌아온다(장부 B6).

S68: 옛 단원별 설정 파일(`golden/mastery_params.yaml`)과 `bkt.update(…, unit)`을 지웠다. 옛 출력은 지우기
직전에 스냅숏 `characterization/engine_legacy.json`의 `bkt`(단원별 네 값 + 관측 열 T·F·T·T·F·F·T의
값)로 떠 두었고, 여기서는 core를 그 스냅숏과 견준다. 옛 함수와 prior 여러 개를 직접 견주던
`test_update_matches_old_per_unit`은 옛 함수가 사라져 스냅숏 관측 열 비교로 바뀌었다.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from golden.core import loader
from golden.core import mastery as core
from golden.mastery.bkt import BktParameters, update_mastery

# 옛 숙련도 출력 스냅숏(S68 · 삭제 직전) — 단원 → {params · sequence_TFTTFFT}
_SNAPSHOT = json.loads(
    (Path(__file__).parent / "characterization" / "engine_legacy.json").read_text(encoding="utf-8")
)["bkt"]
# 스냅숏에 있는 단원만 본다 — 4번째 단원 폴더가 생겨도(S73 · .py 수정 0) 깨지지 않게
_UNITS = {n: s for n, s in loader.load_all().items() if n in _SNAPSHOT}
assert len(_UNITS) >= 3  # 공허한 통과 방지
_PRIORS = [0.0, 0.05, 0.2, 0.37, 0.5, 0.81, 0.99, 1.0]
_SEQUENCE = [True, False, True, True, False, False, True]  # 스냅숏 열 이름 TFTTFFT


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_constant_equals_every_unit_setting(unit: str) -> None:
    assert BktParameters(**_SNAPSHOT[unit]["params"]) == core.BKT
    assert core.initial() == _SNAPSHOT[unit]["params"]["p_init"]


@pytest.mark.parametrize("correct", [True, False])
def test_update_is_the_shared_bkt_formula(correct: bool) -> None:
    # core는 남은 공용 식(`golden.mastery.bkt.update_mastery`)에 상수를 넣은 것과 같다
    for prior in _PRIORS:
        assert core.update(prior, correct) == update_mastery(prior, correct, core.BKT)


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_sequence_matches_old(unit: str) -> None:
    # 관측 열 하나를 이어서 적용해도 옛 값과 정확히 같다(누적 오차 없음)
    value = core.initial()
    got = []
    for seen in _SEQUENCE:
        value = core.update(value, seen)
        got.append(value)
    assert got == _SNAPSHOT[unit]["sequence_TFTTFFT"]


def test_out_of_range_prior_is_an_error() -> None:
    with pytest.raises(ValueError, match="0~1"):
        core.update(1.5, True)


def test_cli(capsys: pytest.CaptureFixture[str]) -> None:
    assert core.main(["0.2", "1"]) == 0
    assert float(capsys.readouterr().out) == pytest.approx(core.update(0.2, True), abs=1e-6)


@pytest.mark.parametrize("argv", [[], ["0.2"], ["0.2", "yes"], ["abc", "1"], ["1.5", "0"]])
def test_cli_bad_arguments_exit_2(argv: list[str]) -> None:
    assert core.main(argv) == 2
