"""튜터 사용자 프롬프트 core(S64) — 단원 값은 `{glossary}` 슬롯 하나로만 들어온다.

옛 `golden/tutor.py`는 단원 용어를 `golden/tutor_glossary.yaml`의 단원 표에서 문항 `unit` 칸으로
찾았다(장부 B3). 여기서는 단원 폴더의 `glossary.md`(낱말 목록)와 `unit.yaml`의 `name_ko`
(단원 이름)로 한 줄을 만들어 템플릿의 `{glossary}` 자리에 넣는다. 나머지 줄(문제·힌트·대화·
되묻기 차례)은 단원을 모른다.

- 시스템 프롬프트 `golden/tutor_prompt.md`는 건드리지 않는다(지시 S64 ①).
- LLM 호출·유출 검사(`ask`)는 아직 옛 `golden/tutor.py`에 있다 — api 연결은 S65.
- 되묻기 상한 3은 세 단원이 같아 core 상수다(설계 `core/DESIGN.md` 3절).
- 옛 `build_user_prompt`와 글자까지 같은지는 `tests/golden/test_core_tutor.py`가 세 단원 문항 전부로
  본다.

명령줄(저장소의 src/backend 폴더에서): `python -m golden.core.tutor <단원 폴더 이름>` — 그 단원의
용어 줄을 찍는다(문제·학생 글은 찍지 않는다).
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from golden.core.contract import UnitSpec
from golden.core.loader import load_all, units_dir

# 단원 용어 파일(단원 폴더 필수 파일 · 장부 B3) — 낱말은 `- `로 시작하는 줄
GLOSSARY_FILE = "glossary.md"
_TERM_MARK = "- "

# 한 문제에서 쓸 수 있는 튜터 되묻기 최대 횟수(세 단원 같음 → 상수 · DESIGN 3절)
MAX_TUTOR_TURNS = 3

# 프롬프트에 싣는 지난 대화 수(옛 코드 그대로 — 최근 3턴)
HISTORY_TURNS = 3

# 사용자 프롬프트 머리 — 단원이 들어오는 자리는 `{glossary}` 하나다
PROMPT_HEAD = (
    "문제: {stem}\n참고 힌트(정답 아님, 그대로 읽지 말 것): {hint1}\n단원 용어: {glossary}"
)


class Turn(Protocol):
    """지난 대화 한 턴 — 학생 글과 튜터 글(옛 `golden.store.TurnRow`가 이 모양이다)."""

    @property
    def student_text(self) -> str: ...

    @property
    def tutor_text(self) -> str: ...


def terms(spec: UnitSpec) -> tuple[str, ...]:
    """단원 용어 낱말 목록(`glossary.md`의 `- ` 줄 · 파일 순서).

    낱말이 없거나 빈 낱말이 있으면 멈춘다(빈 목록은 "용어 없음"과 구별되지 않는다).
    S68R1: 지표 단원 혼동(`golden.sim.metrics.load_glossary`)도 이 목록을 센다 — 튜터 프롬프트 줄과
    지표가 같은 파일·같은 읽기 규칙을 쓴다(옛 `golden/tutor_glossary.yaml` 단원 표를 지웠다).
    """
    path = spec.root / GLOSSARY_FILE
    words = tuple(
        line[len(_TERM_MARK) :].strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith(_TERM_MARK)
    )
    if not words or not all(words):
        raise ValueError(f"용어 파일에 낱말이 없거나 빈 낱말이 있다: {path}")
    return words


def glossary(spec: UnitSpec) -> str:
    """단원 용어 한 줄 `단원 이름 — 낱말, 낱말, …`.

    이름·낱말이 비면 멈춘다(빈 줄은 "용어 블록 없음"과 구별되지 않는다).
    """
    if not spec.name_ko.strip():
        raise ValueError(f"단원 이름(name_ko)이 비었다: {spec.root}")
    return f"{spec.name_ko.strip()} — {', '.join(terms(spec))}"


def build_user_prompt(
    spec: UnitSpec, problem: Mapping[str, Any], history: Sequence[Turn], student_text: str
) -> str:
    """LLM에 보낼 사용자 프롬프트 — 문제 본문·hint1·단원 용어·이번 문제 대화(최근 3턴)·학생 입력.

    닉네임·세션 ID·정답은 넣지 않는다(옛 코드와 같은 미성년자 데이터 규칙 · 모르면 누설도 못 한다).
    마지막 되묻기에는 학생의 다음 입력이 바로 채점된다는 줄을 붙인다(옛 S10).
    """
    turn_no = len(history) + 1
    lines = [
        PROMPT_HEAD.format(stem=problem["stem"], hint1=problem["hint1"], glossary=glossary(spec))
    ]
    for turn in history[-HISTORY_TURNS:]:
        lines.append(f"학생: {turn.student_text}")
        lines.append(f"튜터: {turn.tutor_text}")
    lines.append(f"학생: {student_text}")
    turn_line = f"되묻기 차례: {MAX_TUTOR_TURNS}번 중 {turn_no}번째"
    if turn_no >= MAX_TUTOR_TURNS:
        turn_line += " — 마지막 되묻기다. 학생의 다음 입력이 바로 채점된다."
    lines.append(turn_line)
    lines.append("위 학생 말에 대한 튜터의 다음 한 마디를 써라.")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    """명령줄 — `python -m golden.core.tutor <단원 폴더 이름>`. 용어 줄 하나를 찍는다."""
    if len(argv) != 1:
        print("사용법: python -m golden.core.tutor <단원 폴더 이름>", file=sys.stderr)
        return 2
    specs = load_all()
    if argv[0] not in specs:
        print(f"단원 폴더가 없다: {argv[0]} ({units_dir()})", file=sys.stderr)
        return 2
    print(glossary(specs[argv[0]]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
