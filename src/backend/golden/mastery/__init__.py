"""골든 숙련도 엔진(GP-6) — simple(공유 계약)과 bkt(T3 · S32 섀도) 두 가지.

- simple: 맞으면 +0.10 · 틀리면 −0.05(공유 계약 · `golden/api.py`). `golden.students.mastery`의
  값이며 이 계약은 S32에서 바꾸지 않는다.
- bkt: `golden.mastery.bkt.update_mastery`에 core 상수(`golden.core.mastery.BKT`)를 넣어 계산한다.
  값은 `golden.mastery_shadow`에만 쌓인다. S51의 단원별 설정
  (`bkt_params(unit)`·`bkt_initial(unit)`)은 S68(옛 분기 삭제)에서 지웠다 — 세 단원 값이 같아
  core 상수가 정본이다(`core/DESIGN.md` 3절).
- 플래그 `GOLDEN_MASTERY_ENGINE=simple|bkt`(기본 simple)는 판정 응답의 `mastery`에
  **어느 엔진의 값을 실을지**만 정한다. 두 엔진의 계산·섀도 기록은 플래그와 무관하게 늘 한다.
"""

from __future__ import annotations

import os
from typing import Literal

# 플래그 이름과 엔진 이름(섀도 표 engine 열에 그대로 쓴다)
FLAG_ENV = "GOLDEN_MASTERY_ENGINE"
Engine = Literal["simple", "bkt"]
ENGINE_SIMPLE: Engine = "simple"
ENGINE_BKT: Engine = "bkt"


def response_engine() -> Engine:
    """판정 응답 `mastery`에 실을 엔진. 값이 정확히 `bkt`일 때만 bkt, 그 밖은 전부 simple.

    호출 시점에 읽는다. 오타·빈 값·대문자(`BKT`)는 simple로 떨어진다 — 기본값이 화면 계약이다.
    """
    return "bkt" if os.environ.get(FLAG_ENV) == ENGINE_BKT else "simple"


__all__ = [
    "ENGINE_BKT",
    "ENGINE_SIMPLE",
    "FLAG_ENV",
    "Engine",
    "response_engine",
]
