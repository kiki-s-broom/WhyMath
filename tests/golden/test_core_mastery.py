"""S64 — core 숙련도(`golden.core.mastery`)가 옛 단원별 BKT(`golden.mastery.bkt.update`)와 같다.

BKT 네 값은 세 단원이 같아 core 상수다(설계 `core/DESIGN.md` 3절). 옛 설정 파일의 단원 값이 하나라도
상수와 달라지면 이 테스트가 RED가 된다 — 그때 그 값은 `unit.yaml` 필드로 돌아온다(장부 B6).
"""

from __future__ import annotations

import pytest
from golden.core import loader
from golden.core import mastery as core
from golden.mastery import bkt, bkt_initial
from golden.problems import UNIT_PROBLEM_FILES

# 옛 길과 비교하므로 옛 길이 아는 단원만 본다 — 4번째 단원 폴더가 생겨도(S73 · .py 수정 0) 깨지지 않게
_UNITS = {n: s for n, s in loader.load_all().items() if n in UNIT_PROBLEM_FILES}
assert len(_UNITS) >= 3  # 공허한 통과 방지
_PRIORS = [0.0, 0.05, 0.2, 0.37, 0.5, 0.81, 0.99, 1.0]


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_constant_equals_every_unit_setting(unit: str) -> None:
    assert bkt.bkt_params(unit) == core.BKT
    assert core.initial() == bkt_initial(unit)


@pytest.mark.parametrize("unit", sorted(_UNITS))
@pytest.mark.parametrize("correct", [True, False])
def test_update_matches_old_per_unit(unit: str, correct: bool) -> None:
    for prior in _PRIORS:
        assert core.update(prior, correct) == bkt.update(prior, correct, unit)


def test_sequence_matches_old() -> None:
    # 관측 열 하나를 이어서 적용해도 같다(누적 오차 없음 — 같은 함수를 부르므로 정확히 같다)
    observations = [False, False, True, False, True, True, True, False, True, True]
    for unit in _UNITS:
        a = b = core.initial()
        for seen in observations:
            a, b = core.update(a, seen), bkt.update(b, seen, unit)
            assert a == b


def test_out_of_range_prior_is_an_error() -> None:
    with pytest.raises(ValueError, match="0~1"):
        core.update(1.5, True)


def test_cli(capsys: pytest.CaptureFixture[str]) -> None:
    assert core.main(["0.2", "1"]) == 0
    assert float(capsys.readouterr().out) == pytest.approx(core.update(0.2, True), abs=1e-6)


@pytest.mark.parametrize("argv", [[], ["0.2"], ["0.2", "yes"], ["abc", "1"], ["1.5", "0"]])
def test_cli_bad_arguments_exit_2(argv: list[str]) -> None:
    assert core.main(argv) == 2
