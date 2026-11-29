"""문항 스펙 로더 — `golden/content/spec_sys_eq.yaml`(S36)을 읽는다(S37 · 인용 F-Q2).

생성기(S37)와 검증기(S38)가 같은 파일을 읽는다. 스펙을 바꾸면 `spec_version`을 올린다.
`spec_hash`는 파일 내용(yaml을 읽은 값)의 해시라, 같은 판 번호에서 내용만 바뀌어도
프롬프트 해시가 달라진다.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# 저장소 뿌리(src/backend/golden/content/spec.py → parents[4])
REPO_ROOT = Path(__file__).resolve().parents[4]
SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_sys_eq.yaml"

# 스펙이 반드시 가진 키(공유 계약 스펙 표 · S36)
REQUIRED_KEYS: tuple[str, ...] = (
    "spec_version",
    "unit",
    "unit_name_ko",
    "grade",
    "standards",
    "answer_type",
    "count",
    "difficulty",
    "solution_domain",
    "misconception_coverage",
    "style",
    "forbidden",
)


class SpecError(ValueError):
    """스펙 파일이 계약 모양이 아니다 — 조용히 기본값으로 채우지 않고 멈춘다."""


@dataclass(frozen=True)
class Spec:
    """읽은 스펙 한 판. `raw`는 yaml을 읽은 값 그대로(프롬프트에 그대로 넣는다)."""

    raw: dict[str, Any]
    path: Path

    @property
    def version(self) -> int:
        """스펙 판 번호(`spec_version`)."""
        return int(self.raw["spec_version"])

    @property
    def unit(self) -> str:
        """단원 ID(예: `sys_eq`)."""
        return str(self.raw["unit"])

    @property
    def count(self) -> int:
        """최종 문항 수(30)."""
        return int(self.raw["count"])

    @property
    def difficulty(self) -> dict[int, int]:
        """난이도 → 최종 문항 수(1 기본 · 2 표준 · 3 응용)."""
        return {int(k): int(v) for k, v in dict(self.raw["difficulty"]).items()}

    @property
    def forbidden(self) -> tuple[str, ...]:
        """저작권 레일 줄(프롬프트에 그대로 들어간다)."""
        return tuple(str(line) for line in self.raw["forbidden"])

    @property
    def misconceptions_path(self) -> Path:
        """연계 오개념 파일 경로(저장소 뿌리 기준)."""
        rel = str(self.raw.get("misconceptions_path", "golden/data/misconceptions_sys_eq.json"))
        return REPO_ROOT / rel

    @property
    def hash(self) -> str:
        """스펙 내용 해시(sha256 앞 12자) — 키 순서를 고정한 JSON으로 잰다."""
        canonical = json.dumps(self.raw, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]

    def difficulty_plan(self, n: int) -> list[int]:
        """후보 n개의 난이도 목표 순서 — 최종 배분 비율을 n에 맞춰 나눈다(나머지는 표준 2에).

        예: 30문항 배분이 8/14/8이면 n=45 → 12/21/12. 목표일 뿐이고 라벨은 모델이 붙인다.
        """
        if n <= 0:
            raise SpecError(f"후보 수는 1 이상이어야 한다(받은 값 {n})")
        dist = self.difficulty
        total = sum(dist.values())
        counts = {level: (n * dist[level]) // total for level in sorted(dist)}
        counts[2 if 2 in counts else sorted(counts)[0]] += n - sum(counts.values())
        # 한 묶음 안에 난이도가 섞이도록 번갈아 늘어놓는다(1·2·3·1·2·3…)
        plan: list[int] = []
        remaining = dict(counts)
        while len(plan) < n:
            for level in sorted(remaining):
                if remaining[level] > 0:
                    plan.append(level)
                    remaining[level] -= 1
        return plan


def load_spec(path: Path = SPEC_PATH) -> Spec:
    """스펙 yaml을 읽는다. 필수 키가 빠졌거나 모양이 틀리면 `SpecError`."""
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise SpecError(f"스펙이 키-값 표가 아니다: {path}")
    missing = [key for key in REQUIRED_KEYS if key not in raw]
    if missing:
        raise SpecError(f"스펙에 필수 키가 없다: {missing} ({path})")
    if not isinstance(raw["forbidden"], list) or not raw["forbidden"]:
        raise SpecError("forbidden은 비어 있지 않은 목록이어야 한다")
    if len(raw["forbidden"]) > 5:
        raise SpecError(f"forbidden은 5줄 이내다(받은 {len(raw['forbidden'])}줄)")
    if not isinstance(raw["difficulty"], dict) or not raw["difficulty"]:
        raise SpecError("difficulty는 난이도 → 문항 수 표여야 한다")
    spec = Spec(raw=raw, path=path)
    if sum(spec.difficulty.values()) != spec.count:
        raise SpecError(f"난이도 배분 합 {sum(spec.difficulty.values())} ≠ count {spec.count}")
    return spec
