"""슬롯 T2 매칭(S27 · 다섯 걸음 ③) — 틀린 답 → 오개념 ID 또는 None.

옛 코드에는 일차함수용 "틀린 답 → 오개념 ID" 함수가 없다(S26 HARVEST T2 경계).
그래서 지시서 할 일 1의 ②대로 **주입기 규칙을 거꾸로** 쓴다:

- 주입기(`golden.sim.errors`)가 30문항 × 오개념 11건에 대해 만드는 틀린 답을 미리 계산해
  `golden/data/misconception_answers_lf.json`(70행)에 커밋해 두었다
  (`python -m golden.sim.errors --answers-json …`).
  커밋본과 지금 주입기가 같은지는 테스트가 대조한다.
- 학생 답을 그 문항의 틀린 답들과 **채점기 규칙 그대로**(`problems.is_correct` → core 비교기 —
  SymPy 값·식 동치, 말꼬리·마지막 `=` 뒤 처리 포함) 비교해, 파일 순서로 처음 같은 것의 오개념 ID를
  돌려준다.

이 모듈은 시뮬레이터 패키지(`golden.sim`)를 import하지 않는다 — 학생 응답 경로(api)가 시드를 읽는
코드와 한 프로세스 import 그래프로 묶이지 않게, 표는 파일로만 받는다(공통 규칙 7의 취지).

한계(숨기지 않는다): 같은 문항에서 두 오개념이 **같은 틀린 답**을 내면 답만으로는 둘을 가를 수 없다.
그때는 파일 순서상 앞의 ID가 나온다(S27 보고 「충돌」 — M0035·M0569 · M0034·M0568 · M0002·M0548).
플래그 `GOLDEN_T2_MISCONCEPTION=1`일 때만 api가 부르고, 결과는 `golden.eval_log`에 기록한다.

S28은 매칭이 있으면 그 오개념의 한 줄 설명(`misconception_description` — 오개념 파일의
`prompt_description`)을 튜터 사용자 프롬프트에 넣었다. S30 판정(효과 없음 · 잠정 · AI 대체)으로
그 주입은 되돌렸다 — 지금 튜터는 설명을 받지 않는다. 설명 데이터와 이 함수는 기록·측정용으로
남겼고, 설명에 숫자가 없다는 데이터 계약은 테스트가 지킨다.

S43(분기 장부 B4 · 데이터): 단원마다 **파일만** 다르다. `UNIT_ANSWER_FILES` 표가 단원 → 매칭용 표
파일을 정하고 `answers_path(unit)`가 그 표를 읽는다. 매칭 규칙(`is_correct`로 틀린 답과 비교)은 세
단원이 같은 코드다 — 순서쌍·범위 비교는 채점기가 `answer_kind`로 이미 한다(B2).

S68(옛 분기 삭제): 오개념 파일은 단원 폴더의 `misconceptions.json`(`units/`가 정본)에서 읽는다 —
옛 경로 사본(`golden/data/misconceptions_lf.json`)과 표의 오개념 파일 칸을 지웠다. 매칭용 표
(`golden/data/misconception_answers_*.json`)는 core에 같은 역할이 없어(core는 행을 만드는
`golden.core.sim.errors.answer_rows`만 있고 api는 시뮬레이터 패키지를 import하지 않는다)
옛 표 그대로 남겼다(`golden/LATER.md` S68 줄).
연립 매칭용 표는 `golden/data/misconception_answers_sys_eq.json`
(`python -m golden.sim.errors --answers-json … --unit sys_eq`)이다. 오개념 DB 전체
(`data/corpus/misconceptions_v1/`)는 읽지 않는다 — 단원 파일 두 개만 읽는다.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from golden.problems import DEFAULT_UNIT, Problem, is_correct, unit_of, unit_spec

# 플래그 이름(공유 계약 · 기본 0)
FLAG_ENV = "GOLDEN_T2_MISCONCEPTION"

# eval_log에 함께 남기는 매칭기 판 — 표나 규칙이 바뀌면 올린다(기록끼리 섞어 세지 않게)
T2_MATCHER_VERSION = "t2-match-v1"

# 매칭용 표 폴더 — 저장소 루트의 golden/data(parents[4] = eval → golden → backend → src → 루트)
DATA_DIR = Path(__file__).resolve().parents[4] / "golden" / "data"

# 단원 폴더의 오개념 파일 이름(Subject Contract 필수 파일 · `core/contract.py` REQUIRED_FILES)
MISCONCEPTIONS_FILE = "misconceptions.json"

# 단원 → 매칭용 표 파일 — 데이터(분기 장부 B4 · S43). 파일은 `golden/data/` 아래다.
# core에 같은 역할이 없어 S68에서 지우지 않았다(`golden/LATER.md` S68 줄).
UNIT_ANSWER_FILES: dict[str, str] = {
    "linear_fn": "misconception_answers_lf.json",
    "sys_eq": "misconception_answers_sys_eq.json",
    # S59(B4 3단원째): 매칭용 표는 S58 주입기 규칙으로 만든다
    "linear_ineq": "misconception_answers_linear_ineq.json",
}


def misconceptions_path(unit: str = DEFAULT_UNIT) -> Path:
    """단원의 오개념 파일 — 단원 폴더의 `misconceptions.json`(S68 · `units/`가 정본).

    폴더가 없는 단원이면 ValueError(`problems.unit_spec`).
    """
    return unit_spec(unit).root / MISCONCEPTIONS_FILE


def answers_path(unit: str = DEFAULT_UNIT) -> Path:
    """단원의 매칭용 표(주입기가 만든 문항별 오개념 틀린 답 · 일차함수 S27 · 연립 S43).

    모르는 단원이면 ValueError(빈 표 금지).
    """
    if unit not in UNIT_ANSWER_FILES:
        raise ValueError(f"매칭용 표가 없는 단원: {unit}")
    return DATA_DIR / UNIT_ANSWER_FILES[unit]


# 일차함수 매칭용 표 경로(1단계부터의 이름 — 옛 호출부·테스트가 쓴다)
ANSWERS_PATH = answers_path(DEFAULT_UNIT)


def misconception_enabled() -> bool:
    """`GOLDEN_T2_MISCONCEPTION=1`일 때만 참. 호출 시점에 읽는다(기본 끔)."""
    return os.environ.get(FLAG_ENV) == "1"


@lru_cache(maxsize=None)
def answer_table(unit: str = DEFAULT_UNIT) -> dict[str, tuple[tuple[str, str], ...]]:
    """문항 ID → ((오개념 ID, 틀린 답), …) 파일 순서 그대로. 단원마다 처음 한 번만 읽는다.

    틀린 파일은 빈 표로 두지 않고 멈춘다 — 빈 표는 "어떤 답도 오개념이 아니다"와 구별되지 않아
    매칭률 0이 측정 실패가 아니라 결과처럼 보이게 된다.
    """
    path = answers_path(unit)
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw.get("answers") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"매칭용 표에 answers 목록이 없다: {path}")
    if raw.get("count") != len(rows):
        raise ValueError(f"매칭용 표 count({raw.get('count')})와 실제 행 수({len(rows)})가 다르다")
    table: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        table.setdefault(str(row["problem_id"]), []).append(
            (str(row["mis_id"]), str(row["wrong_answer"]))
        )
    return {problem_id: tuple(pairs) for problem_id, pairs in table.items()}


def match_misconception(problem: Problem, student_text: str, unit: str | None = None) -> str | None:
    """학생 답이 이 문항의 어떤 오개념 틀린 답과 같으면 그 오개념 ID, 아니면 None.

    비교는 채점기와 같은 규칙이다.
    틀린 답을 "정답" 자리에 넣은 문항으로 `is_correct`(core 비교기)를 부른다.
    그래서 `12요`·`f(5)=12`·`-3×5+3=12`처럼 채점기가 받아들이는 모양은 여기서도 같은 답으로 본다.
    연립 문항(`answer_kind="pair"`)은 채점기의 순서쌍 비교(B2)를 그대로 탄다.
    여기서 갈라지지 않는다.

    `unit`은 어느 단원의 매칭용 표를 읽을지다(S43 · B4).
    주지 않으면 문항의 `unit` 칸(없으면 일차함수)이다.
    """
    table = answer_table(unit_of(problem) if unit is None else unit)
    for mis_id, wrong_answer in table.get(problem["id"], ()):
        if is_correct({**problem, "answer": wrong_answer}, student_text):
            return mis_id
    return None


@lru_cache(maxsize=None)
def description_table(unit: str = DEFAULT_UNIT) -> dict[str, str]:
    """오개념 ID → 튜터 프롬프트용 한 줄 설명(`prompt_description`). 단원마다 처음 한 번만 읽는다.

    틀린 파일은 멈춘다(빈 표 금지 — 설명이 없으면 매칭이 있어도 튜터에 아무것도 안 가는데,
    그것이 "매칭 없음"과 구별되지 않는다).
    """
    path = misconceptions_path(unit)
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw.get("misconceptions") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"오개념 파일에 misconceptions 목록이 없다: {path}")
    table: dict[str, str] = {}
    for row in rows:
        description = str(row.get("prompt_description") or "").strip()
        if not description:
            raise ValueError(f"{row.get('mis_id')}: prompt_description이 비어 있다")
        table[str(row["mis_id"])] = description
    return table


def misconception_description(mis_id: str, unit: str = DEFAULT_UNIT) -> str:
    """오개념 ID → 한 줄 설명. 표에 없는 ID면 KeyError(매칭표와 오개념 파일이 어긋난 것)."""
    return description_table(unit)[mis_id]
