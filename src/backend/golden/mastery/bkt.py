"""T3 숙련도 엔진 — BKT(Bayesian Knowledge Tracing) 사본(S32 · 다섯 걸음 ③ · 인용 F-06).

옛 `whymath_backend/l2/bkt.py`에서 **네 가지만** 복사했다(경계 = `golden/HARVEST.md`
「슬롯 T3 경계 (S31)」).

- `BktParameters`(파라미터 묶음 · 비퇴화 검증)
- `posterior_mastery`(관측 → 베이지안 사후)
- `apply_learning`(학습 전이)
- `update_mastery`(위 둘을 차례로)

복사한 이유: 원본을 import하면 `whymath_backend/l2/__init__.py`를 거쳐 옛 모듈 141개가
로드된다(S31 실측). 전이 의존 예산 30을 넘으므로 다섯 걸음 ③대로 복사했다.
HARVEST.md에는 "복사: 의존 과다"로 적었다. 원본은 LEGACY_MANIFEST 333행에 있어
골든에서 새로 import할 수 없다.

가져오지 않은 것:
- 망각(`apply_forgetting` · `p_forget` 필드)은 계획서 §6 금지라 버렸다.
  `BktParameters`에서 `p_forget` 필드도 뺐다.
- `BktModel`·`probability_correct`도 버렸다(적응형 문항 선택용 · §6).

남은 네 가지의 계산식·기본값·오류 문구는 원본과 한 글자도 다르지 않게 두었다.
원본과 같은 출력을 내는지는 `tests/golden/characterization/test_t3_bkt.py`가
같은 10쌍으로 원본·사본 두 대상을 함께 검사한다(S22 선례).

계산 함수(`posterior_mastery`·`apply_learning`·`update_mastery`)는 LLM·DB·파일·시간을 쓰지 않는
순수 함수다(결정적). S51(B6 · 설정): 골든이 쓰는 파라미터 값은 코드 상수가 아니라 단원별 설정 파일
`golden/mastery_params.yaml`에서 `bkt_params(unit)`이 읽는다(처음 한 번 · S43 `unit_glossary` 선례).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

# 원본의 문헌 전형값(개념별 적합 전 기본값) — 사본에서도 그대로 둔다(특성화 테스트가 고정)
_DEFAULT_P_INIT = 0.3
_DEFAULT_P_TRANSIT = 0.1
_DEFAULT_P_SLIP = 0.1
_DEFAULT_P_GUESS = 0.2


class BktParameters(BaseModel):
    """BKT 4-파라미터 — 불변(frozen)·전부 [0,1]. 원본에서 망각률 `p_forget`만 뺐다.

    `p_slip + p_guess < 1`(비퇴화)을 강제한다 — 어기면 정답이 숙달 믿음을 낮추는 모델이
    되어 교수학적으로 무의미하다(`ValueError`).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    p_init: float = Field(
        default=_DEFAULT_P_INIT, ge=0.0, le=1.0, description="P(L0) 사전 숙달 확률."
    )
    p_transit: float = Field(
        default=_DEFAULT_P_TRANSIT, ge=0.0, le=1.0, description="P(T) 학습 기회당 전이 확률."
    )
    p_slip: float = Field(
        default=_DEFAULT_P_SLIP, ge=0.0, le=1.0, description="P(S) 숙달했어도 틀릴 확률."
    )
    p_guess: float = Field(
        default=_DEFAULT_P_GUESS, ge=0.0, le=1.0, description="P(G) 미숙달인데 맞힐 확률."
    )

    @model_validator(mode="after")
    def _check_non_degenerate(self) -> Self:
        """비퇴화 검증(원본 그대로) — p_slip + p_guess ≥ 1이면 만들 수 없다."""
        total = self.p_slip + self.p_guess
        if total >= 1.0:
            raise ValueError(
                f"BKT 비퇴화 제약 위반: p_slip({self.p_slip}) + p_guess({self.p_guess}) "
                f"= {total} ≥ 1. 정답이 숙달 믿음을 높이려면 p_slip + p_guess < 1 이어야 합니다."
            )
        return self


# 단원별 파라미터 설정 파일(분기 장부 B6 · 설정 · S51) — 저장소 루트의 golden/mastery_params.yaml.
# 단원마다 값만 다르고 코드는 같다. 일차함수 값은 S31 제안값(0.2·0.3·0.1·0.2)을 그대로 옮겼다.
PARAMS_PATH = Path(__file__).resolve().parents[4] / "golden" / "mastery_params.yaml"

# 설정 한 단원이 가져야 하는 키 — 1단계(S31) 이름 그대로. 더도 덜도 받지 않는다.
PARAM_KEYS = frozenset({"p_init", "p_transit", "p_guess", "p_slip"})


@lru_cache(maxsize=1)
def _params_table() -> dict[str, BktParameters]:
    """설정 파일 → 단원 → `BktParameters`. 처음 한 번만 읽는다.

    틀린 설정은 기본값으로 메우지 않고 멈춘다(ValueError) — 조용히 옛 기본값(0.3·0.1·…)으로 돌면
    섀도 값이 바뀐 것을 아무도 모른다. 막는 것: units 없음·빈 units · 키 빠짐·남는 키 ·
    숫자가 아닌 값(문자열·참거짓) · 0~1 밖 · 비퇴화 위반(`BktParameters`가 ValueError).
    """
    raw = yaml.safe_load(PARAMS_PATH.read_text(encoding="utf-8"))
    units = raw.get("units") if isinstance(raw, dict) else None
    if not isinstance(units, dict) or not units:
        raise ValueError(f"BKT 설정에 units가 없다: {PARAMS_PATH}")
    table: dict[str, BktParameters] = {}
    for unit, entry in units.items():
        if not isinstance(entry, dict) or set(entry) != PARAM_KEYS:
            got = sorted(entry) if isinstance(entry, dict) else type(entry).__name__
            raise ValueError(f"BKT 설정 {unit}: 키는 {sorted(PARAM_KEYS)}여야 한다(받음: {got})")
        for key, value in entry.items():
            # bool은 int의 하위형이라 따로 막는다(true가 1.0으로 읽히지 않게)
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ValueError(f"BKT 설정 {unit}.{key}: 숫자가 아니다({value!r})")
        table[str(unit)] = BktParameters(**{key: float(value) for key, value in entry.items()})
    return table


def bkt_params(unit: str) -> BktParameters:
    """단원의 BKT 파라미터(S51 · B6 · 설정). 설정에 없는 단원이면 ValueError."""
    table = _params_table()
    if unit not in table:
        raise ValueError(f"BKT 파라미터가 없는 단원: {unit}")
    return table[unit]


def posterior_mastery(prior: float, correct: bool, params: BktParameters) -> float:
    """관측(정/오답) 뒤, 학습 전이 전의 베이지안 사후 숙달 확률 P(L|obs) — 원본 그대로.

    `prior`는 0~1이어야 한다(범위 밖이면 ValueError).
    """
    if not 0.0 <= prior <= 1.0:
        raise ValueError(f"prior(사전 숙달 확률)는 0~1이어야 합니다(받음: {prior}).")
    if correct:
        num = prior * (1.0 - params.p_slip)
        denom = num + (1.0 - prior) * params.p_guess
    else:
        num = prior * params.p_slip
        denom = num + (1.0 - prior) * (1.0 - params.p_guess)
    if denom == 0.0:
        # prior=0·guess=0(정답) 또는 prior=1·slip=0(오답) 같은 극단 — 정보가 없으니 prior 그대로
        return prior
    return num / denom


def apply_learning(posterior: float, params: BktParameters) -> float:
    """학습 전이 — 관측 뒤 학습 기회가 미숙달분을 p_transit만큼 숙달로 끌어올린다(원본 그대로)."""
    return posterior + (1.0 - posterior) * params.p_transit


def update_mastery(prior: float, correct: bool, params: BktParameters) -> float:
    """관측 1회 처리 — 사후(`posterior_mastery`) → 학습 전이(`apply_learning`). 원본 그대로."""
    return apply_learning(posterior_mastery(prior, correct, params), params)


def update(prior: float, correct: bool, unit: str) -> float:
    """그 단원의 파라미터로 관측 1회를 반영한 새 숙련도(S32 모양 + S51 단원 인자).

    단원은 값으로만 넘겨 설정 표에서 찾는다 — 단원 이름으로 갈라지는 줄은 없다.
    """
    return update_mastery(prior, correct, bkt_params(unit))


__all__ = [
    "PARAMS_PATH",
    "PARAM_KEYS",
    "BktParameters",
    "apply_learning",
    "bkt_params",
    "posterior_mastery",
    "update",
    "update_mastery",
]
