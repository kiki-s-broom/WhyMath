"""S42 특성화 — 일차함수 채점(`golden.grade.is_correct`)을 순서쌍 비교기를 넣기 **전에** 고정한다(인용 F-Q1).

다섯 걸음 ②를 자기 코드에 적용한다. 지시문 S42 할 일 1이다. 정답·오답을 맞게 매겼는지는 묻지 않고,
바뀌지 않는지만 본다. `answer_kind == "pair"` 분기(B2)가 일차함수 판정을 한 바이트라도 바꾸면 이 테스트가 빨개진다.

입력은 **사람 출처의 실제 문자열**이다. 원본 CSV는 저장소 밖에 있다(`golden/logs/` · gitignore).
그래서 그 CSV를 글자 그대로 인용한 커밋된 기록 세 곳에서 뽑았다.
- 본인(S9): `golden/reports_no_students/S9/보고.md` 40~44행
- 성인 adult-1·adult-2(S12): `golden/reports_no_students/S12/adult1_기록.md` 27~43행 · `adult2_기록.md` 39~40행
- 본인(S12 보고): `golden/reports_no_students/S12/보고.md` 74·143행

(문항, 입력)이 겹치는 것은 한 번만 넣었다. 그러면 33개이고 정답 13 · 오답 20이다. 지시문은 "정답 15·오답 15"인데,
커밋된 기록에 있는 서로 다른 사람 정답 문자열이 13개뿐이다. 그래서 찾은 것을 전부 넣었다(S42 보고 · 결정 기록).
기대값은 순서쌍 분기를 넣기 전 코드(main `a0477512` + S41 커밋)에서 이 입력들을 실제로 채점해 나온 값이다.

S68: 옛 `golden/grade.py`를 지웠다. 저장된 기대값(옛 출력)은 그대로 두고, 채점은 서버가 부르는
`golden.problems.is_correct`(core 비교기 + 문항 단원의 `UnitSpec`)로 한다 — core가 옛 출력과 같은지 본다.
"""

from __future__ import annotations

import pytest

from golden import problems

_BANK = {p["id"]: p for p in problems.load_problems()}

# (출처, 문항, 입력, 순서쌍 분기 전 is_correct)
FROZEN: list[tuple[str, str, str, bool]] = [
    ("S9 본인", "LF-01", "-12", True),
    ("S9 본인", "LF-02", "1", True),
    ("S9 본인", "LF-02", "7", False),
    ("S9 본인", "LF-03", "20", False),
    ("S9 본인", "LF-03", "12요?", False),
    ("S9 본인", "LF-03", "-4?", False),
    ("S9 본인", "LF-03", "-4", False),
    ("S9 본인", "LF-04", "-3-5=-8", True),
    ("S9 본인", "LF-05", "12", False),
    ("S9 본인", "LF-05", "4요?", False),
    ("S9 본인", "LF-05", "0이요?", False),
    ("S9 본인", "LF-05", "0", False),
    ("S12 adult1", "LF-03", "4", True),
    ("S12 adult1", "LF-04", "-8", True),
    ("S12 adult1", "LF-05", "8", True),
    ("S12 adult1", "LF-10", "9", False),
    ("S12 adult1", "LF-10", "-11", True),
    ("S12 adult1", "LF-12", "6", False),
    ("S12 adult1", "LF-12", "3", True),
    ("S12 adult1", "LF-19", "3", False),
    ("S12 adult1", "LF-19", "6", False),
    ("S12 adult1", "LF-19", "-6", True),
    ("S12 adult1", "LF-21", "y=2x+4", False),
    ("S12 adult1", "LF-21", "y=2x+3", True),
    ("S12 adult1", "LF-24", "y=-2x-2", False),
    ("S12 adult1", "LF-24", "y=-2x+2", True),
    ("S12 adult2", "LF-14", "-(9/6)", True),
    ("S12 adult2", "LF-21", "yy=2x+3", True),
    ("S12 본인", "LF-14", "-(2/3)", False),
    ("S12 본인", "LF-14", "(4-(-2))/(-4-5)", False),
    ("S12 본인", "LF-14", "6/(-9)", False),
    ("S12 본인", "LF-14", "-0.67", False),
    ("S12 본인", "LF-24", "y=-2+6", False),
]


def test_frozen_set_shape() -> None:
    assert len(FROZEN) == 33
    assert sum(1 for *_, ok in FROZEN if ok) == 13
    assert len({(pid, text) for _, pid, text, _ in FROZEN}) == 33  # 겹침 없음
    assert all(_BANK[pid]["answer_kind"] in ("number", "expression") for _, pid, _, _ in FROZEN)


@pytest.mark.parametrize(("source", "pid", "text", "expected"), FROZEN)
def test_linear_fn_grading_is_frozen(source: str, pid: str, text: str, expected: bool) -> None:
    assert problems.is_correct(_BANK[pid], text) is expected, (source, pid, text)


def test_every_linear_answer_still_grades_correct() -> None:
    for problem in _BANK.values():
        assert problems.is_correct(problem, problem["answer"]), problem["id"]


@pytest.mark.parametrize("tail", ["요", "이에요", "?"])
def test_linear_answer_with_tail_still_correct(tail: str) -> None:
    """합성 보조(사람 출처 아님) — 사람 입력에는 정답에 꼬리가 붙은 것이 없어(S12 H1) 위 32개가
    꼬리 규칙을 지키지 못한다. 30문항 정답에 꼬리를 붙여 지금처럼 정답인지 본다(S10 Kiki 결정의 꼬리)."""
    for problem in _BANK.values():
        assert problems.is_correct(problem, problem["answer"] + tail), (problem["id"], tail)
