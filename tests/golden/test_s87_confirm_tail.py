"""S87 — 맞는 답 뒤에 되묻는 말(「맞아요?」·「네?」)이 붙어도 답만 보고 판정한다.

근거: 2026-12-28 1주차 기록의 결함 후보(`golden/pilot/WEEKLY.md` 「결함 후보」 ①) — 여섯 단원 모두에서
정답 뒤에 「맞아요?」·「네?」가 붙으면 오답이었다. 시작 평가(홀드아웃)도 같은 채점기를 쓴다.

여기서 지키는 것은 둘이다.
① 되묻는 말은 판정을 바꾸지 않는다: 맞는 답 + 말 = 맞음 · 틀린 답 + 말 = 틀림.
② 느슨해지지 않는다: 부정문 · 다른 수가 섞인 문장 · 답 두 개는 옛 판정 그대로 오답이다.

입력은 저장소 문항과 이 파일의 말로 만든 합성 문장이다(학생이 친 글은 없다).
"""

from __future__ import annotations

from typing import Any

import pytest
from golden.core import grade
from golden.core.contract import UnitSpec, read_problems
from golden.core.loader import load_all

from golden.pilot import ai_cohort, assessment
from golden.pilot.assessment import is_correct as assessment_is_correct
from golden.sim import run

Row = tuple[UnitSpec, dict[str, Any]]

# 떼는 말 — golden/LATER.md S18·S44·S49·S52 줄과 1주차 기록에 있는 꼴
TAILS = (
    " 맞아요?",
    " 맞아요",
    "이 맞아요?",
    " 맞죠?",
    " 네?",
    "이네요",
    "이야?",
    "이예요?",
    "였어요",
    "이 맞나요?",
    "는 정답이에요?",
    "은 정답이에요?",
    "가 맞아요?",
    " 맞지?",
    "이었어요",
)

# 떼면 안 되는 말 — 부정 · 다른 답 · 망설임 · 풀이. 정답이 앞에 있어도 오답이어야 한다
NOT_TAILS = (
    " 아니에요",
    " 아니네요",
    "이 아니야?",
    " 아니죠?",
    "이 안 맞아요",
    " 안 맞아요?",
    " 못 맞아요",
    " 틀렸네요",
    "은 정답이 아니에요",
    "이 맞아요? 아니면 99 맞아요?",
    " 아니고 99 맞아요",
    " 말고 99네요",
    " 맞아요 99",
    " 맞는지 모르겠어요",
    " 대입해봐요",
    " 넣어요?",
)


def _rows() -> list[Row]:
    """단원 여섯 개의 모든 문항 + 시작·마지막 평가의 홀드아웃 문항."""
    specs = load_all()
    units = [(spec, dict(p)) for spec in specs.values() for p in read_problems(spec.root)]
    held = [(specs[str(p["unit"])], p) for p in ai_cohort.load_holdout().values()]
    return units + held


ROWS = _rows()


def _judge(row: Row, text: str) -> bool:
    return grade.is_correct(row[0], row[1], text)


def _first(kind: str) -> Row:
    return next(row for row in ROWS if row[1]["answer_kind"] == kind)


def _with_answer(kind: str, answer: str) -> Row:
    """답만 바꾼 문항 — 경계 입력을 만들기 쉽게."""
    spec, problem = _first(kind)
    return spec, {**problem, "answer": answer}


def test_every_kind_is_covered() -> None:
    # 공허한 통과 금지 — 네 답 유형 · 여섯 단원 · 홀드아웃 40문항이 실제로 들어 있다
    assert {p["answer_kind"] for _, p in ROWS} == set(grade.COMPARATORS)
    assert len({spec.unit_id for spec, _ in ROWS}) == 6
    assert len(ROWS) == 370


def _read(row: Row, text: str) -> str:
    """비교기에 넘어가는 글 — 같은 글이면 판정도 같다(비교기는 글만 본다)."""
    return grade._without_confirm_tail(row[1]["answer_kind"], text)


@pytest.fixture(scope="module")
def wrong_answers() -> list[tuple[Row, str]]:
    """주입기의 틀린 답(페르소나 P2·P3) — 문항마다 최대 둘."""
    found = [
        ((spec, problem), wrong.text)
        for spec, problem in ROWS
        for persona in ("P2", "P3")
        if (wrong := run.pick_injection_from(spec, problem, persona, 1)) is not None
    ]
    assert len(found) >= 500  # 공허한 통과 금지
    return found


def test_right_answer_with_tail_is_right() -> None:
    assert [r[1]["id"] for r in ROWS if not _judge(r, r[1]["answer"] + TAILS[0])] == []


def test_wrong_answer_with_tail_stays_wrong(wrong_answers: list[tuple[Row, str]]) -> None:
    assert [(r[1]["id"], w) for r, w in wrong_answers if _judge(r, w + TAILS[0])] == []


@pytest.mark.parametrize("tail", TAILS[1:])
def test_every_tail_reads_the_same_answer(tail: str, wrong_answers: list[tuple[Row, str]]) -> None:
    # 위 두 검사는 첫 말로만 끝까지 판정한다. 나머지 말은 비교기에 같은 글이 넘어가는지 본다
    # (끝까지 판정하면 2분이 넘는다)
    answers = [(r, r[1]["answer"]) for r in ROWS] + wrong_answers
    for row, answer in answers:
        assert _read(row, answer + tail) == _read(row, answer + TAILS[0]), (row[1]["id"], answer)


@pytest.mark.parametrize("text", NOT_TAILS)
def test_negation_or_other_value_is_wrong(text: str) -> None:
    assert [p["id"] for s, p in ROWS if _judge((s, p), p["answer"] + text)] == []
    # 비교기가 거르기 전에 떼지 않는다 — 입력이 그대로 넘어간다
    assert all(_read(row, row[1]["answer"] + text) == row[1]["answer"] + text for row in ROWS)


@pytest.mark.parametrize(
    ("kind", "answer", "text"),
    [
        # 답이 둘 — 「마지막 `=` 뒤만 답」 규칙이 뒤의 것만 읽지 않게
        ("number", "4", "x=3, x=4 맞아요?"),
        ("number", "4", "x=3 x=4 맞아요?"),
        ("number", "4", "3, x=4 네?"),
        ("number", "4", "3 x=4 맞죠?"),
        ("number", "4", "x=3 맞아요? x=4 맞아요?"),
        ("number", "4", "x=3 아니면 x=4 맞아요?"),
        ("expression", "2*x+3", "y=x+1, y=2x+3 맞아요?"),
        ("pair", "(2, 3)", "(3, 2) (2, 3) 맞아요?"),
        ("pair", "(2, 3)", "(2, 3) 또는 (3, 2) 맞아요?"),
        ("range", "x > 3", "x > 5, x > 3 맞아요?"),
        # 띄어 쓴 두 수 — 공백을 지우면 다른 수(`34` · `5-1`)가 된다
        ("number", "34", "3 4 맞아요?"),
        ("number", "4", "5 -1 맞아요?"),
        ("range", "x > 4", "x > 5 -1 맞아요?"),
        # 띄어 쓴 두 식 — 공백을 지우면 `4m+2` · `2(4)`로 읽힌다
        ("expression", "4*m+2", "3m+1 m+2 맞아요?"),
        ("expression", "4*m+2", "3m+1. m+2 맞아요?"),
        ("expression", "3*x+12", "3 (x+4) 맞아요?"),
        ("number", "8", "2 (4) 맞아요?"),
        # 답이 아닌 꼴 — 풀기 전 식 · 다르다는 표시 · 부등식
        ("number", "4", "3x=4 맞아요?"),
        ("number", "4", "x!=4 맞아요?"),
        ("number", "4", "x≠4 맞아요?"),
        ("number", "4", "x<=4 맞아요?"),
        ("range", "x > 3", "2x > 6 맞아요?"),
        # 이름을 하나만 쓰거나 순서를 바꾼 순서쌍
        ("pair", "(2, 3)", "y=2, 3 맞아요?"),
        ("pair", "(2, 3)", "y=2, x=3 맞아요?"),
        ("pair", "(2, 3)", "(3, 2) 맞아요?"),
    ],
)
def test_ambiguous_answer_with_tail_is_wrong(kind: str, answer: str, text: str) -> None:
    assert _judge(_with_answer(kind, answer), text) is False


@pytest.mark.parametrize(
    ("kind", "answer", "text"),
    [
        ("number", "4", "x=4 맞아요?"),
        ("number", "4", "f(3)=4 네?"),
        ("number", "-1/2", "답은 −1/2 이 맞아요?"),
        ("number", "4", "4요 맞아요?"),
        ("expression", "2*x+3", "y = 2x + 3 맞아요?"),
        ("expression", "2*x-3", "2x -3 맞죠?"),
        ("expression", "6*x^3+15*x", "6x^3 +15x 맞아요?"),
        ("expression", "-6*x^2-15*x", "-6x² -15x 맞아요?"),
        ("expression", "5-2*x", "5 -2x 맞아요?"),
        ("pair", "(2, 3)", "x=2 y=3 맞아요?"),
        ("pair", "(2, 3)", "x=2, y=3 맞아요?"),
        ("pair", "(2, 3)", "２，３ 네?"),
        ("range", "x <= 3", "x ≤ 3 맞아요?"),
    ],
)
def test_written_forms_of_one_answer_with_tail(kind: str, answer: str, text: str) -> None:
    assert _judge(_with_answer(kind, answer), text) is True


def test_assessment_screen_uses_the_same_rule() -> None:
    # 시작 평가는 한 번만 낼 수 있어 여기서 틀리면 점수가 그대로 깎인다
    held = list(ai_cohort.load_holdout().values())
    assert len(held) == 40
    for item in held:
        assert assessment_is_correct(item, f"{item['answer']} 맞아요?"), item["id"]
        assert not assessment_is_correct(item, f"{item['answer']} 아니에요"), item["id"]


def test_cohort_design_scores_do_not_move() -> None:
    # AI 코호트의 시작 평가 답은 되묻는 말 규칙과 무관하다 — 이미 낸 점수(설계값)가 그대로다
    forms, by_id = assessment._bank()
    for member in ai_cohort.load_cohort():
        expected = 0 if member.persona in ("P2", "P3") else 10
        for ids in forms.values():
            answers = [(by_id[i], ai_cohort.assessment_answer(member, by_id[i])) for i in ids]
            assert sum(assessment_is_correct(*pair) for pair in answers) == expected
