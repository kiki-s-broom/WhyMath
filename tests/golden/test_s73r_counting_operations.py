"""S73R 드라이런 코어 갭 동결 — 계산 칸(`calculation`)을 읽는 식 구조 무관 연산 두 개.

- `swap_sum_product`(M0599): 덧셈 자리 하나를 곱셈으로(곱셈이면 덧셈으로). 빼는 항이 있는 덧셈은 건드리지
  않는다 — 경우의 수가 음수가 되는 틀린 답(`7+2-1` → -14)은 학생이 내는 답이 아니다.
- `keep_overlap`(M0418): 덧셈에서 빼는 항(겹치는 경우)을 빼지 않는다.
- 모든 단원의 매칭용 표가 비지 않는다(`answer_table` — 빈 표는 측정 실패와 구별되지 않는다).
"""

from __future__ import annotations

from typing import Any

from golden.core.contract import read_problems
from golden.core.loader import load_all
from golden.core.sim.errors import OPERATIONS, answer_rows


def _wrong(op: str, calculation: str, answer: str) -> list[str]:
    """계산 칸 하나짜리 수 답 문항에 연산 하나를 걸어 나온 틀린 답."""
    problem: dict[str, Any] = {
        "id": "T-01",
        "stem": "",
        "answer": answer,
        "answer_kind": "number",
        "calculation": calculation,
    }
    operation = OPERATIONS[op]
    return operation.make(operation.read(problem), None)


def test_swap_sum_product_turns_sum_into_product_and_back() -> None:
    assert _wrong("swap_sum_product", "9+4", "13") == ["36"]
    assert _wrong("swap_sum_product", "8*5", "40") == ["13"]


def test_swap_sum_product_leaves_subtraction_alone() -> None:
    # 빼는 항이 있는 덧셈은 M0418 자리다 — 음수 경우의 수를 만들지 않는다
    assert _wrong("swap_sum_product", "7+2-1", "8") == []


def test_keep_overlap_drops_the_subtracted_overlap() -> None:
    assert _wrong("keep_overlap", "7+2-1", "8") == ["9"]
    assert _wrong("keep_overlap", "9+4", "13") == []


def test_counting_wrong_answers_are_positive_and_not_the_answer() -> None:
    spec = load_all()["counting_cases"]
    problems = {p["id"]: p for p in read_problems(spec.root)}
    rows = answer_rows(spec, list(problems.values()))
    assert rows
    for row in rows:
        value = int(row["wrong_answer"])
        assert value > 0, row
        assert row["wrong_answer"] != problems[row["problem_id"]]["answer"], row
