"""문항 스펙 로더 — `golden/content/spec_sys_eq.yaml`(S36)·`spec_linear_ineq.yaml`(S56)을 읽는다.

(S37 · 인용 F-Q2 · S57에서 range 답 유형의 선택 키 `id_prefix`·`boundary_domain`·
`inequality_signs`·`similarity_reference`를 읽는 속성을 더했다 — 필수 키는 늘리지 않았다.
S72에서 답 유형 `expression`과 그 선택 키 `answer_form`·`operations`를 더했다 — 필수 키는 그대로다.
S72R에서 답 유형 `number`를 더했다 — 새 검사 키는 없다. S76G에서 number의
`solution_domain`을 검사 키로 읽는다(`positive_integer`·`rational` — 다른 값이면 멈춘다).
스펙의 설명 키 `counting_rules`는 검사하지 않는다(`operations`와 섞지 않는다 —
검증기는 `operations`를 「`÷` 줄 = 나눗셈」으로 읽는다).)

생성기(S37)와 검증기(S38)가 같은 파일을 읽는다. 스펙을 바꾸면 `spec_version`을 올린다.
`spec_hash`는 파일 내용(yaml을 읽은 값)의 해시라, 같은 판 번호에서 내용만 바뀌어도
프롬프트 해시가 달라진다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# 저장소 뿌리(src/backend/golden/content/spec.py → parents[4])
REPO_ROOT = Path(__file__).resolve().parents[4]
SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_sys_eq.yaml"
# 기본 스펙 단원의 콘텐츠 폴더(`golden/content/<단원>/`) — 단원 ID를 코드에 다시 적지 않으려고
# 기본 스펙 파일 이름(`spec_<단원>.yaml`)에서 끌어낸다(S74 · 연립 2단계 파일도 단원 폴더로 옮김).
DEFAULT_CONTENT_DIR = REPO_ROOT / "golden" / "content" / SPEC_PATH.stem.removeprefix("spec_")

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


# 생성기·검증기가 아는 답 유형(조사표 `golden/core/ANSWER_TYPES.md`) — 모르는 값이면 멈춘다
#: pair  = 순서쌍 (x, y) · 연립일차방정식(2단계 S36)
#: range = x 하나의 범위(일차부등식의 해) · 일차부등식(3단계 S56·S57)
#: expression = 문자를 포함한 식(계산해 정리한 다항식) · 네 번째 단원(3단계 S71 스펙 · S72)
#: number = 자연수 하나(세는 계산 `calculation`의 값) · 드라이런 단원(반복 회차 S71R 스펙 · S72R)
ANSWER_TYPES: tuple[str, ...] = ("pair", "range", "expression", "number")

# 식 답의 정답 글 형태(스펙 `answer_form`) — 검증기(`expression_answer.ANSWER_FORMS`)와 같은 값
ANSWER_FORMS: frozenset[str] = frozenset({"expanded_simplified"})

# 수 답의 해 영역(스펙 `solution_domain` · S76G) — 검사기(`number_answer.NUMBER_DOMAINS`)와 같은 값.
# positive_integer = 자연수(경우의 수 · S72R) · rational = 정수 또는 기약분수(유리수와 순환소수)
NUMBER_DOMAINS: tuple[str, ...] = ("positive_integer", "rational")
DEFAULT_NUMBER_DOMAIN = "positive_integer"

# 범위 답의 정답 부등호 라벨(스펙 `inequality_signs`의 키)
INEQUALITY_SIGN_KEYS: frozenset[str] = frozenset({"<", ">", "≤", "≥"})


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
    def misconception_slots(self) -> tuple[str, ...] | None:
        """재생성 스펙 부분집합의 오개념 슬롯(S48) — 없으면 None(전체 스펙 · 오개념 목록 전부)."""
        slots = self.raw.get("misconception_slots")
        if slots is None:
            return None
        return tuple(str(s) for s in slots)

    @property
    def answer_type(self) -> str:
        """답 유형(`pair`·`range`·`expression`·`number`).

        생성 출력 모양·V1·V2·V3·검토 표시가 이 값으로 갈린다.
        """
        return str(self.raw["answer_type"])

    @property
    def number_domain(self) -> str:
        """수 답의 해 영역(S76G) — 스펙 `solution_domain`, 없으면 `positive_integer`.

        답 유형이 `number`일 때만 뜻이 있다(다른 답 유형의 `solution_domain`은 설명 글이다 —
        그 값을 받는 검사기는 이 값을 무시한다).
        """
        value = self.raw.get("solution_domain")
        return DEFAULT_NUMBER_DOMAIN if value is None else str(value)

    @property
    def id_prefix(self) -> str | None:
        """확정 문항 ID 접두(예: `LI-`) — 없으면 None(2단계 스펙 · 확정 단계의 기존 규칙 `SE-`)."""
        value = self.raw.get("id_prefix")
        return None if value is None else str(value)

    @property
    def boundary_domain(self) -> str | None:
        """범위 답 경계값의 수 범위(예: `integer`) — 없으면 None(검사하지 않는다)."""
        value = self.raw.get("boundary_domain")
        return None if value is None else str(value)

    @property
    def inequality_signs(self) -> dict[str, int] | None:
        """정답 부등호 종류 → 목표 문항 수(범위 답 · 보고의 분포 대조용) — 없으면 None."""
        value = self.raw.get("inequality_signs")
        if value is None:
            return None
        return {str(k): int(v) for k, v in dict(value).items()}

    @property
    def answer_form(self) -> str | None:
        """식 답의 정답 글 형태(예: `expanded_simplified`).

        없으면 None(정리 여부를 검사하지 않는다).
        """
        value = self.raw.get("answer_form")
        return None if value is None else str(value)

    @property
    def operations(self) -> dict[str, int] | None:
        """문항의 주 연산 → 목표 문항 수(식 답 · 보고의 분포 대조용).

        강제하지 않는다 — 없으면 None.
        """
        value = self.raw.get("operations")
        if value is None:
            return None
        return {str(k): int(v) for k, v in dict(value).items()}

    @property
    def similarity_reference(self) -> Path | None:
        """V3 유사도 대조군 파일(뿌리 기준 · 폴더면 그 안의 `problems.jsonl`) — 없으면 None."""
        rel = self.raw.get("similarity_reference")
        if rel is None:
            return None
        path = REPO_ROOT / str(rel)
        return path / "problems.jsonl" if path.suffix != ".jsonl" else path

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


def subset_spec(spec: Spec, slots: Sequence[tuple[int, Sequence[str]]]) -> Spec:
    """재생성용 스펙 부분집합(S48) — 자리마다 (난이도, 오개념 슬롯)만 받는다.

    공통 규칙 11: 생성기에 넘기는 것은 **스펙 부분집합뿐**이다. 이 함수는 문항 ID·본문·결함 사유·
    학생 문장을 받을 길이 아예 없다(인자가 난이도와 오개념 ID뿐). 바뀌는 칸은 셋이다.
    - `count`: 자리 수
    - `difficulty`: 자리들의 난이도별 수(예: 난이도 1 자리 하나면 `{1: 1}`)
    - `misconception_slots`: 자리들의 오개념 ID 합집합(정렬) — 생성기가 이 ID만 프롬프트에 싣는다
    그 밖의 칸(성취기준·forbidden·style·답 유형)은 원 스펙 그대로다. 판 번호는 그대로이고
    해시는 내용이 달라 바뀐다(후보의 `prompt_hash`로 어느 부분집합에서 나왔는지 구분된다).
    """
    if not slots:
        raise SpecError("재생성 자리가 비었다")
    levels: dict[int, int] = {}
    mis: set[str] = set()
    for level, ids in slots:
        if int(level) not in spec.difficulty:
            raise SpecError(f"스펙에 없는 난이도 {level!r}")
        if not ids:
            raise SpecError("오개념 슬롯이 빈 자리가 있다(misconception_coverage)")
        levels[int(level)] = levels.get(int(level), 0) + 1
        mis |= {str(m) for m in ids}
    raw = dict(spec.raw)
    raw["count"] = len(slots)
    raw["difficulty"] = dict(sorted(levels.items()))
    raw["misconception_slots"] = sorted(mis)
    return Spec(raw=raw, path=spec.path)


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
    if spec.answer_type not in ANSWER_TYPES:
        raise SpecError(f"모르는 answer_type {spec.answer_type!r} — 아는 값 {list(ANSWER_TYPES)}")
    if spec.answer_type == "number" and spec.number_domain not in NUMBER_DOMAINS:
        raise SpecError(
            f"수 답의 모르는 solution_domain {spec.number_domain!r} — "
            f"아는 값 {list(NUMBER_DOMAINS)}"
        )
    if "inequality_signs" in raw:
        if not isinstance(raw["inequality_signs"], dict) or not raw["inequality_signs"]:
            raise SpecError("inequality_signs는 부등호 → 문항 수 표여야 한다")
        signs = spec.inequality_signs or {}
        unknown = sorted(set(signs) - INEQUALITY_SIGN_KEYS)
        if unknown:
            raise SpecError(f"inequality_signs에 모르는 부등호 {unknown}")
        if sum(signs.values()) != spec.count:
            raise SpecError(f"부등호 배분 합 {sum(signs.values())} ≠ count {spec.count}")
    if "answer_form" in raw and spec.answer_form not in ANSWER_FORMS:
        raise SpecError(f"모르는 answer_form {spec.answer_form!r} — 아는 값 {sorted(ANSWER_FORMS)}")
    if "operations" in raw:
        if not isinstance(raw["operations"], dict) or not raw["operations"]:
            raise SpecError("operations는 주 연산 → 문항 수 표여야 한다")
        ops = spec.operations or {}
        if sum(ops.values()) != spec.count:
            raise SpecError(f"주 연산 배분 합 {sum(ops.values())} ≠ count {spec.count}")
    return spec
