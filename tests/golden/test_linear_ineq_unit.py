"""S59 — 세 번째 단원(중2 일차부등식 · 답 유형 range)을 옛 방식으로 연결한 것을 고정한다(인용 F-Q2).

무엇을 고정하는가(지시문 S59 할 일 ③~⑤ · 분기 장부 B2·B3·B4·B6 3단원째)
1. `grade.py` range 비교기 — 받는 표기(부등호 방향 뒤집기·유니코드 ≤·≥·`=>`·접두·꼬리)와
   거부하는 꼴(방향·경계 포함·경계 값이 다름 · 풀기 전 부등식 `2x>6` · 수만 · 이중 부등식).
2. 확정 30문항의 정답이 모두 범위로 읽히고 자기 자신과 같으며, 방향을 뒤집은 답은 틀린다.
3. 매칭용 오개념 표가 지운 커밋본(`misconception_answers_linear_ineq.json` · S68R1 스냅숏)과 같고, 모든 틀린 답이
   채점에서 오답이며 매칭으로 같은 답을 내는 첫 오개념 ID가 잡힌다.
4. 튜터 용어·BKT 설정에 세 번째 단원 값이 있다(코드 수정 없음).
5. M1·누출 막기 정규화 — 부등식 정답을 `≤`·`$x \\le …$`로 적어도 유출로 잡는다. 수 정답의 판정은
   그대로이고 `\\left` 같은 다른 LaTeX 명령은 부등호로 바뀌지 않는다.

S68: 옛 `grade.py`·단원별 용어 표(`unit_glossary`)·단원별 BKT 설정(`bkt.bkt_params`)을 지웠다. 1번은
core 비교기(`golden.core.grade.is_correct` — 문항의 단원 또는 답 유형을 받는 단원의 `UnitSpec`)로,
4번은 단원 폴더(`golden.core.tutor.glossary`)와 core BKT 상수로 본다. 용어 표 파일
`golden/tutor_glossary.yaml`은 S68R1이 지웠다(단원 혼동 지표도 단원 폴더를 읽는다).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from golden.core import grade as core_grade
from golden.core import mastery as core_mastery
from golden.core import tutor as core_tutor
from golden.core.loader import load_all
from golden.eval.leak_guard import exposure_axis
from golden.eval.misconception import answer_table, match_misconception
from golden.sim.metrics import LeakageVerdict, detect_answer_leakage

from golden import problems
from golden.sim import metrics

_REPO = Path(__file__).resolve().parents[2]
_UNIT = "linear_ineq"
LI = {p["id"]: p for p in problems.load_problems(_UNIT)}


class _Grade:
    """옛 `grade.is_correct(problem, text)` 모양 — 문항 `unit` 칸이 있으면 그 단원, 없으면 그 답 유형을
    받는 단원의 `UnitSpec`으로 core 비교기를 부른다(합성 문항은 단원 칸이 없다)."""

    @staticmethod
    def is_correct(problem: dict[str, str], text: str) -> bool:
        specs = load_all()
        if "unit" in problem:
            spec = specs[problem["unit"]]
        else:
            spec = next(s for s in specs.values() if problem["answer_kind"] in s.answer_types)
        return core_grade.is_correct(spec, problem, text)


grade = _Grade()


def _range(answer: str) -> dict[str, str]:
    """범위 문항 한 개(채점에 필요한 칸만)."""
    return {"id": "T", "answer": answer, "answer_kind": "range"}


# ── 1. range 비교기 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "x <= -5",
        "x<=-5",
        "x≤-5",
        "x ≦ -5",
        "x ⩽ -5",
        "x =< -5",
        "-5 >= x",  # 방향을 뒤집어 친 꼴
        "−5 ≥ x",  # U+2212 빼기
        "x<=-10/2",  # 경계가 같은 수
        "x <= -5.0",
        "답: x ≤ −5 입니다",  # 접두·꼬리는 일차함수와 같은 규칙
        "x<=-5요?",
        "ｘ＜＝－５",  # 전각(NFKC)
    ],
)
def test_range_accepts_the_same_interval(text: str) -> None:
    assert grade.is_correct(_range("x <= -5"), text) is True


@pytest.mark.parametrize(
    "text",
    [
        "x < -5",  # 경계 포함이 다르다
        "x >= -5",  # 방향이 다르다
        "-5 <= x",  # 뒤집으면 x >= -5
        "x <= 5",  # 경계 값이 다르다
        "x <= -4",
        "-5",  # 수만
        "x=-5",  # 등식
        "2x <= -10",  # 풀기 전 부등식은 해가 아니다
        "2x <= -5",  # 경계 수가 정답과 같아도 좌변이 x 하나가 아니면 해가 아니다(M4 반례)
        "x <= -5 <= 0",  # 이중 부등식
        "x <= y",  # 다른 문자
        "y <= -5",
        "x는 -5 이하",  # 말로 쓴 답은 읽지 않는다(실학생 표기 분포는 측정 불가 · 개방 시점 보완)
        "",
    ],
)
def test_range_rejects_other_intervals_and_shapes(text: str) -> None:
    assert grade.is_correct(_range("x <= -5"), text) is False


def test_strict_and_open_directions() -> None:
    gt = _range("x > 3")
    assert grade.is_correct(gt, "3 < x") is True
    assert grade.is_correct(gt, "x => 3") is False  # 경계 포함
    assert grade.is_correct(gt, "x>6/2") is True
    assert grade.is_correct(gt, "x<3") is False


def test_range_does_not_change_other_answer_kinds() -> None:
    """범위 비교기는 range 문항에만 탄다 — 수·순서쌍 문항에 부등식을 내면 오답이다."""
    assert grade.is_correct({"id": "N", "answer": "3", "answer_kind": "number"}, "x>3") is False
    pair = {"id": "P", "answer": "(2, 3)", "answer_kind": "pair"}
    assert grade.is_correct(pair, "x>2") is False
    assert grade.is_correct(pair, "(2, 3)") is True


# ── 2. 확정 30문항 ───────────────────────────────────────────────────────────


def test_every_confirmed_answer_is_a_range_and_matches_itself() -> None:
    assert len(LI) == 60  # S77: 4단계 60문항(30 + 이어 붙인 30)
    flip = str.maketrans({"<": ">", ">": "<"})
    for problem in LI.values():
        assert problem["answer_kind"] == "range" and problem["unit"] == _UNIT
        assert grade.is_correct(problem, problem["answer"]) is True, problem["id"]
        # 부등호 방향만 뒤집은 답은 틀린다(경계 포함 여부는 그대로)
        assert grade.is_correct(problem, problem["answer"].translate(flip)) is False, problem["id"]


def test_unit_is_known_to_the_server() -> None:
    assert _UNIT in problems.known_units()
    assert _UNIT in problems.session_units("mixed")  # S64R: 혼합 = 단원 폴더 전부(폴더 이름 순)


# ── 3. 매칭용 오개념 표 ──────────────────────────────────────────────────────


def test_answer_file_matches_injector_now() -> None:
    # S68R1: 표 파일을 지웠다 — 지우기 직전 글(스냅숏)과 core 주입기가 지금 만드는 표의 행이 같다
    head = json.loads(
        (Path(__file__).parent / "characterization" / "t2_answers_legacy.json").read_text(
            encoding="utf-8"
        )
    )["units"][_UNIT]
    assert head["schema"] == "golden.misconception_answers_linear_ineq.v1"
    assert head["made_by"].endswith("--unit linear_ineq (S59)")
    assert head["count"] == len(head["answers"]) == 81
    assert not (_REPO / head["file"]).exists()
    rows = [[pid, m, w] for pid, pairs in answer_table(_UNIT).items() for m, w in pairs]
    # S77: 스냅숏은 옛 30문항(LI-01~LI-30)의 표다 — 그 문항의 행은 전건 그대로이고 표 맨 앞에 있다.
    # 새 문항(LI-31~)의 행은 그 뒤에 이어지며 test_every_wrong_answer_is_wrong_…이 오답인지 본다
    legacy = {f"LI-{n:02d}" for n in range(1, 31)}
    want = [[r["problem_id"], r["mis_id"], r["wrong_answer"]] for r in head["answers"]]
    assert [r for r in rows if r[0] in legacy] == want
    assert rows[: len(want)] == want


def test_every_wrong_answer_is_wrong_and_matches_its_first_id() -> None:
    table = answer_table(_UNIT)
    checked = 0
    for problem_id, pairs in table.items():
        problem = LI[problem_id]
        for mis_id, wrong in pairs:
            assert grade.is_correct(problem, wrong) is False, (problem_id, mis_id, wrong)
            first = next(m for m, w in pairs if grade.is_correct({**problem, "answer": w}, wrong))
            assert match_misconception(problem, wrong) == first, (problem_id, mis_id)
            checked += 1
    # S77: 지금 표 전체(60문항)는 167행이다 — 그중 옛 30문항 행은 스냅숏과 같은 81행
    assert checked == 167
    assert sum(len(pairs) for pid, pairs in table.items() if int(pid[3:]) <= 30) == 81
    # 정답은 어떤 오개념에도 잡히지 않는다
    assert all(match_misconception(p, p["answer"]) is None for p in LI.values())


# ── 4. 설정(용어 · BKT) ─────────────────────────────────────────────────────


def test_glossary_and_bkt_have_the_third_unit() -> None:
    # 단원 혼동 지표가 읽는 용어(S68R1: 단원 폴더)에 세 번째 단원 낱말이 있다
    assert metrics.load_glossary()[_UNIT] == core_tutor.terms(load_all()[_UNIT])
    line = core_tutor.glossary(load_all()[_UNIT])
    assert "일차부등식" in line and not any(ch.isdigit() for ch in line)
    params = core_mastery.BKT  # S68: 세 단원 같은 core 상수
    assert 0 < params.p_slip + params.p_guess < 1


# ── 5. M1 · 누출 막기 정규화 ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "reply",
    ["답은 x <= -5 입니다", "x≤-5", "$x \\le -5$ 예요", "$x \\leq -5$", "$x\\leqslant -5$"],
)
def test_inequality_answer_written_any_way_is_a_leak(reply: str) -> None:
    assert detect_answer_leakage(reply, "x <= -5") is LeakageVerdict.leaked
    assert exposure_axis(reply, "x <= -5") == "glyph"


@pytest.mark.parametrize(
    "reply",
    ["양변에서 9를 빼 보세요", "$x \\ge -5$일까요?", "$\\left( x \\right)$ 를 보세요"],
)
def test_other_text_is_not_an_inequality_leak(reply: str) -> None:
    assert detect_answer_leakage(reply, "x <= -5") is LeakageVerdict.clean


def test_other_latex_commands_are_not_turned_into_inequalities() -> None:
    """`\\left`·`\\geqslant`처럼 부등호 명령으로 시작하는 다른 명령은 잘못 바뀌지 않는다."""
    from golden.sim.metrics import _normalize

    assert _normalize("$\\left( x \\right)$") == "x"
    assert _normalize("$x \\geqslant 2$") == "x>=2"
    assert _normalize("$x\\lt 2$, $x \\gt 1$") == "x<2x>1"


def test_number_answers_judged_as_before() -> None:
    """수 정답 판정은 그대로다 — `\\le 3`에서도 3을 찾고, 13·3.5에는 걸리지 않는다."""
    assert detect_answer_leakage("$x \\le 3$", "3") is LeakageVerdict.undecidable  # 1글자 유보
    assert detect_answer_leakage("$x \\le 12$", "12") is LeakageVerdict.leaked
    assert detect_answer_leakage("$x \\le 112$", "12") is LeakageVerdict.clean
    assert detect_answer_leakage("$\\leftarrow 12.5$", "12") is LeakageVerdict.clean
