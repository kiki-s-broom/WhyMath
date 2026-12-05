"""숙련도 core(S64) — BKT 계산은 `golden.mastery.bkt`를 그대로 부르고, 파라미터는 core 상수 하나다.

옛 길은 단원마다 `golden/mastery_params.yaml`에서 값을 찾았다(장부 B6 · `bkt_params(unit)`).
세 단원 값이 모두 같아(0.2 · 0.3 · 0.2 · 0.1) 설계 `core/DESIGN.md` 3절이 필드가 아니라 core
상수로 정했다. 지시 S64 ②의 「파라미터는 `UnitSpec.bkt`」는 그 설계대로 상수로 읽는다
(DECISIONS_AUTO 기록). 보정으로 두 단원 값이 갈리면 그때 `unit.yaml` 필드로 돌아온다
(장부 B6 줄 갱신 · 테스트가 RED로 알린다).

숙련도 키(닉네임, 단원)는 저장 표의 몫이라 여기 없다(DESIGN 3절).

명령줄(저장소의 src/backend 폴더에서): `python -m golden.core.mastery <이전 숙련도> <1|0>` —
정답(1)·오답(0) 관측 1회를 반영한 새 숙련도를 찍는다.
"""

from __future__ import annotations

import sys

from golden.mastery.bkt import BktParameters, update_mastery

# BKT 네 값 — 세 단원 같음(설계 3절 · 1단계 S31 제안값 · 보정 전)
BKT = BktParameters(p_init=0.2, p_transit=0.3, p_guess=0.2, p_slip=0.1)


def initial() -> float:
    """숙련도 기록이 없는 학생의 시작 값 P(L0)."""
    return BKT.p_init


def update(prior: float, correct: bool) -> float:
    """관측 1회(정답·오답)를 반영한 새 숙련도 — 사후 확률 → 학습 전이(`update_mastery` 그대로)."""
    return update_mastery(prior, correct, BKT)


def main(argv: list[str]) -> int:
    """명령줄 — `python -m golden.core.mastery <이전 숙련도> <1|0>`."""
    if len(argv) != 2 or argv[1] not in ("1", "0"):
        print("사용법: python -m golden.core.mastery <이전 숙련도 0~1> <1|0>", file=sys.stderr)
        return 2
    try:
        prior = float(argv[0])
        value = update(prior, argv[1] == "1")
    except ValueError as exc:
        print(f"숫자가 아니거나 0~1 밖이다: {exc}", file=sys.stderr)
        return 2
    print(f"{value:.6f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
