"""특성화 90케이스를 만든 기록(S63) — `grade_90.json`을 다시 만들 때 쓴다(테스트가 부르지 않는다).

세 단원 × 30문항 × (정답 표기 변형 1 + 대표 오답 1)을 **옛** `golden.grade.is_correct`에 넣어 출력을 적는다.
같은 입력을 core 비교기(`golden.core.grade.is_correct`)에도 넣어 `core_output`으로 함께 적는다.
두 값이 다르면 `verdict`를 빈칸으로 두고 고치지 않는다. Kiki가 「옛 코드 오류」/「core 오류」를 적는다.

입력을 고른 방법(학생 실제 문자열은 저장소에 없다 — 2단계·S58 로그는 Kiki 머신에만 있다 · DECISIONS):
- 정답 표기 변형: 정답 문자열을 답 유형마다 정해진 한 가지 규칙으로 바꾼다. 아래 `_correct_variant`.
- 대표 오답: AI 학생 주입기(`golden.sim.errors.inject`)가 그 문항에 만드는 첫 틀린 답이다.
  오개념 순서는 문항 개념 오개념(`topic_misconception`)을 먼저, 그다음 `inputs_for` 순서다.

다시 만들기(저장소 뿌리에서): `cd src/backend && python ../../tests/golden/characterization/build_grade_90.py`
— 결과를 커밋된 파일과 견줘 보고, 다르면 왜 달라졌는지 적은 뒤에만 덮어쓴다.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from golden.core import grade as core_grade
from golden.core.contract import read_problems
from golden.core.loader import load_all

from golden import grade as legacy_grade
from golden.sim import errors

OUT = Path(__file__).with_name("grade_90.json")

# `(2, 3)` 꼴 정답에서 두 성분을 꺼낸다
_PAIR = re.compile(r"^\((?P<x>[^,]+),(?P<y>[^,]+)\)$")


def _correct_variant(kind: str, answer: str) -> str:
    """정답 문자열을 답 유형마다 한 가지 규칙으로 바꾼다(전처리를 지나가게 하려는 표기 변형)."""
    if kind == "number":
        return f"답: {answer}"
    if kind == "expression":
        return "y = " + answer.replace("*", "")
    if kind == "pair":
        match = _PAIR.match(answer.replace(" ", ""))
        if match:
            return f"x={match.group('x')}, y={match.group('y')}"
        return answer
    # range — 유니코드 부등호와 접두
    return "답: " + answer.replace("<=", "≤").replace(">=", "≥")


def _wrong(problem: dict[str, Any]) -> tuple[str, str]:
    """주입기가 이 문항에 만드는 첫 틀린 답과 그 출처(오개념 ID 또는 OP 코드)."""
    topic = errors.topic_misconception(problem)
    order = ([topic] if topic else []) + [m for m in errors.inputs_for(problem) if m != topic]
    for item in order:
        made = errors.inject(problem, item)
        if made is not None:
            return made.text, item
    raise RuntimeError(f"주입기가 틀린 답을 만들지 못함: {problem['id']}")


def build() -> list[dict[str, Any]]:
    """90케이스를 만든다. 단원 폴더 이름 순 · 문항 파일 순."""
    cases: list[dict[str, Any]] = []
    for folder, spec in sorted(load_all().items()):
        for problem in read_problems(spec.root):
            wrong_text, wrong_source = _wrong(problem)
            checks = []
            for role, text, source in (
                ("정답 표기 변형", _correct_variant(problem["answer_kind"], problem["answer"]), ""),
                ("대표 오답", wrong_text, f"sim.errors.inject {wrong_source}"),
            ):
                legacy = legacy_grade.is_correct(problem, text)  # type: ignore[arg-type]
                core = core_grade.is_correct(spec, problem, text)
                checks.append(
                    {
                        "role": role,
                        "input": text,
                        "input_source": source,
                        "legacy_output": legacy,
                        "core_output": core,
                        "judge": "",
                        "verdict": "",
                    }
                )
            cases.append(
                {
                    "unit": folder,
                    "problem_id": problem["id"],
                    "answer_kind": problem["answer_kind"],
                    "answer": problem["answer"],
                    "checks": checks,
                }
            )
    return cases


def main() -> int:
    """`grade_90.json`을 쓴다. 옛·core 출력이 다른 줄 수를 찍는다."""
    cases = build()
    payload = {
        "schema": "golden.characterization.grade_90.v1",
        "about": (
            "S63 특성화 — 옛 golden.grade.is_correct 출력 고정. core_output이 legacy_output과 다르면 "
            "verdict를 비워 두고 Kiki가 '옛 코드 오류'/'core 오류'를 적는다. 만든 기록: build_grade_90.py"
        ),
        "cases": cases,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    differ = sum(1 for c in cases for k in c["checks"] if k["legacy_output"] != k["core_output"])
    print(f"CASES={len(cases)} CHECKS={2 * len(cases)} DIFFER={differ}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
