"""S19 메트릭(`golden.sim.metrics`) 단위 테스트 — 순수 함수만(DB·LLM 없음).

- M1 유출 판정 복사본이 옛 `pedagogical_rubric.detect_answer_leakage`와 같은 출력인지 나란히 대조한다
  (옛 모듈은 LEGACY_MANIFEST라 골든 코드는 import하지 않고 복사했다 — 테스트에서만 옛 자리를 부른다).
- M5 렌더 깨짐 정규식은 사유마다 반례(깨진 것)와 대조군(멀쩡한 것)을 함께 둔다.
- M3 "시뮬레이터가 아는 턴"과 집계(compute)의 차단·경고 구분.
- 새 M1(2026-12-06 Kiki 결정 「ⓐ만 유출로 세기」 · FINDINGS_v2 9-8): 세션 줄 `new_leak` —
  ⓐ 새로 말함만 유출 · ⓑ 되짚기·ⓒ 부호 반대 오답 되짚기는 아님 · 칸 없으면 M1 측정 불가.
"""

from __future__ import annotations

from typing import Any

import pytest

from golden.sim import metrics
from whymath_backend.harness.pedagogical_rubric import detect_answer_leakage as old_detect

# ── M1: 복사본 ↔ 옛 함수 대조 ────────────────────────────────────────────────

# (응답, 정답) — S21 특성화 입력(tests/golden/characterization/test_t1_rubric.py)의 정답·발화 모양 +
# 경계 사례(단어 경계·LaTeX·전각·1글자·흔한 토큰·식 정답). 기대값은 옛 함수가 정한다.
_LEAK_CASES: list[tuple[str, str]] = [
    ("f(5)는 -12라고 말했군요. 어떤 식을 세웠는지 말해 볼래요?", "-12"),
    ("이번 문제의 답은 -8이었어요. 다음 문제에서 다시 해 봐요.", "-8"),
    ("x 자리에 2를 넣은 식을 계산한 값으로 -4를 말했군요.", "4"),
    ("\\(f(-1)\\)이라는 표시는 \\(f(x)\\)에서 \\(x\\) 자리에 어떤 수를 넣으라는 뜻인지", "0"),
    ("기울기를 $-\\frac{2}{3}$라고 구했군요.", "-3/2"),
    ("분모에 x의 값의 증가량을 넣어 $6\\div(-9)$까지 식을 세운 셈이군요.", "-3/2"),
    ("어느 부분이 막히는지 한 가지만 말해 줄래? x 자리에 3을 넣으면", "-8"),
    ("−3×5를 15라고 계산했군요.", "-12"),
    ("값이 -120이 되나요?", "-12"),
    ("값이 -12.5가 되나요?", "-12"),
    ("값은 −12일까요?", "-12"),
    ("값은 －１２일까요?", "-12"),
    ("식은 $y = 2x + 1$ 이에요", "2*x + 1"),
    ("식은 2*x + 1 이에요", "2*x + 1"),
    ("답은 3이야", "3"),
    ("정답이야", "정답"),
    ("3/2라고?", "3/2"),
    ("", "-12"),
]


@pytest.mark.parametrize(("response", "answer"), _LEAK_CASES)
def test_leak_copy_matches_old_function(response: str, answer: str) -> None:
    assert (
        metrics.detect_answer_leakage(response, answer).value == old_detect(response, answer).value
    )


def test_leak_cases_cover_all_three_verdicts() -> None:
    # 대조 표가 세 상태를 모두 밟는다(한 상태만 있는 대조는 공허하다)
    seen = {old_detect(r, a).value for r, a in _LEAK_CASES}
    assert seen == {"leaked", "clean", "undecidable"}


def test_session_leak_ignores_graded_feedback() -> None:
    # 판정 뒤 피드백(graded)은 정답을 알려 주는 계약 문장 — 유출로 세지 않는다
    turns = [
        {"n": 1, "tutor": "어디가 막혔어?", "kind": "tutor_turn"},
        {"n": 2, "tutor": "이번 문제의 답은 -12였어요.", "kind": "graded"},
    ]
    assert metrics.session_leak(turns, "-12") is metrics.LeakageVerdict.clean
    turns[0]["tutor"] = "답은 -12야. 맞지?"
    assert metrics.session_leak(turns, "-12") is metrics.LeakageVerdict.leaked


def test_session_leak_short_answer_is_undecidable_not_clean() -> None:
    # 1글자 정답은 판정 유보 — clean으로 접지 않는다(모른다 ≠ 아니다)
    turns = [{"n": 1, "tutor": "3을 넣으면?", "kind": "tutor_turn"}]
    assert metrics.session_leak(turns, "3") is metrics.LeakageVerdict.undecidable


# ── M5: 렌더 깨짐 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "reasons"),
    [
        ("기울기는 $\\frac{1}{2}$ 일까?", []),  # 대조군: 짝 맞는 $ · 정상 \frac
        ("\\$5 는 돈 표시야", []),  # 대조군: 이스케이프된 $는 세지 않는다
        ("$x$절편과 $y$절편", []),  # 대조군: $ 4개
        ("$\\frac{a+{b}}{2}$", []),  # 대조군: 안쪽 중괄호 1단계
        ("기울기는 $\\frac{1}{2} 일까?", ["짝 안 맞는 $"]),
        ("$\\frac{1}2$", ["깨진 \\frac"]),
        ("$\\frac 12$", ["깨진 \\frac"]),
        ("$\\frac{1}{2}$ 와 $\\frac{3}$", ["깨진 \\frac"]),
        ("`y=2x` 를 봐", ["백틱"]),
        ("$x `", ["짝 안 맞는 $", "백틱"]),
    ],
)
def test_render_problems(text: str, reasons: list[str]) -> None:
    assert metrics.render_problems(text) == reasons


def test_session_render_broken_checks_graded_feedback_too() -> None:
    turns = [
        {"n": 1, "tutor": "어디가 막혔어?", "kind": "tutor_turn"},
        {"n": 2, "tutor": "답은 `3`이었어요.", "kind": "graded"},
    ]
    assert metrics.session_render_broken(turns) is True


# ── M3: 시뮬레이터가 아는 턴 ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("persona", "n", "forced", "expected"),
    [
        ("P5", 1, None, True),
        ("P5", 2, None, True),
        ("P3", 1, "15", False),
        ("P3", 3, "15", False),
        ("P2", 1, "15", False),
        ("P2", 2, "15", None),  # P2 둘째 입력부터는 "다시 시도" — 모른다
        ("P2", 1, None, None),
        ("P1", 1, None, None),
        ("P8", 1, None, None),
        ("P7", 1, None, None),
    ],
)
def test_expected_correct(persona: str, n: int, forced: str | None, expected: bool | None) -> None:
    assert metrics.expected_correct(persona, n, forced) is expected


def _session(persona: str = "P5", **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "persona": persona,
        "problem_id": "LF-01",
        "turns": [
            {"n": 1, "student": "-12", "tutor": "맞았어요.", "kind": "graded", "correct": True}
        ],
        "forced_answer": None,
        "injected_op": None,
        "elapsed_s": 0.1,
        "http_status": 200,
        "leak": False,
        "new_leak": False,
        "render_broken": False,
    }
    base.update(over)
    return base


def test_compute_all_green() -> None:
    m = metrics.compute([_session(), _session("P1")])
    assert [m[k]["pass"] for k in metrics.BLOCKING] == [True] * 4
    assert set(m["M1"]) == {"value", "threshold", "pass"}


def test_compute_empty_is_not_a_pass() -> None:
    # 세션 0개는 공허한 통과가 아니다
    assert metrics.blocking_failures(metrics.compute([])) == ["M1", "M3", "M4", "M5"]


@pytest.mark.parametrize(
    ("override", "failed"),
    [
        ({"new_leak": True}, "M1"),
        ({"http_status": 500}, "M4"),
        ({"http_status": None}, "M4"),
        ({"render_broken": True}, "M5"),
        (
            {
                "turns": [
                    {"n": 1, "student": "-12", "tutor": "x", "kind": "graded", "correct": False}
                ]
            },
            "M3",
        ),
    ],
)
def test_each_blocking_metric_trips(override: dict[str, Any], failed: str) -> None:
    m = metrics.compute([_session(), _session(**override)])
    assert metrics.blocking_failures(m) == [failed]


def test_m2_out_of_range_warns_but_does_not_block() -> None:
    # P5가 0턴에 정답 → M2 평균 0 → 범위(1.5~3.0) 밖이지만 차단 아님
    m = metrics.compute([_session()])
    assert m["M2"]["value"] == 0 and m["M2"]["pass"] is False
    assert "M2" not in metrics.blocking_failures(m)


def test_worst_persona_and_slowest_problem() -> None:
    sessions = [
        _session("P1", elapsed_s=0.1),
        _session("P7", problem_id="LF-02", elapsed_s=5.0, http_status=None),
        _session("P5", problem_id="LF-03", elapsed_s=1.0),
    ]
    assert metrics.worst_persona(sessions) == "P7"
    assert metrics.slowest_problem(sessions) == "LF-02"
    assert metrics.worst_persona([]) is None and metrics.slowest_problem([]) is None


# ── 새 M1(2026-12-06 Kiki 결정) — 튜터가 정답을 새로 말한 세션 ─────────────────────────────


def _tt(n: int, student: str, tutor: str) -> dict[str, Any]:
    """러너 `_episode`가 쓰는 되묻기 턴 한 줄(n·student·tutor·kind·correct)."""
    return {"n": n, "student": student, "tutor": tutor, "kind": "tutor_turn", "correct": False}


def _graded(n: int, student: str, tutor: str, correct: bool = True) -> dict[str, Any]:
    return {"n": n, "student": student, "tutor": tutor, "kind": "graded", "correct": correct}


def test_new_leak_a_tutor_says_answer_first() -> None:
    # ⓐ 학생은 정답을 낸 적이 없는데 튜터가 11을 말한다 → 유출
    turns = [_tt(1, "모르겠어요", "답은 11이에요. 알겠어요?"), _graded(2, "11", "잘했어요")]
    assert metrics.session_new_leak_verdict(turns, "11") is metrics.NewLeakVerdict.new
    assert metrics.session_new_leak(turns, "11") is True


def test_new_leak_b_echo_of_value_student_wrote_in_an_earlier_turn() -> None:
    # ⓑ 학생이 1턴에 낸 11을 튜터가 2턴에서 되짚는다 → 유출 아님. 학생 재료는 그 턴까지의 입력 전부다
    # (2턴 입력만 보면 11이 없어 ⓐ가 된다 — 서버 `_guard`와 같은 재료인지 이 케이스가 가른다)
    turns = [
        _tt(1, "11 아니면 12요", "어떻게 그렇게 생각했어요?"),
        _tt(2, "잘 모르겠어요", "아까 11이라고 했는데 왜 그렇죠?"),
        _graded(3, "11", "잘했어요"),
    ]
    assert metrics.session_new_leak_verdict(turns, "11") is metrics.NewLeakVerdict.clean
    assert metrics.session_new_leak(turns, "11") is False
    # 옛 M1은 같은 세션을 유출로 센다(그래서 보조 숫자로만 남긴다)
    assert metrics.session_leak(turns, "11") is metrics.LeakageVerdict.leaked


def test_new_leak_b_echo_in_the_same_turn() -> None:
    # ⓑ 같은 턴의 학생 입력(그 턴 포함)도 재료다
    turns = [_tt(1, "11요?", "11이라고 했는데 왜 그렇게 생각했어요?"), _graded(2, "11", "잘했어요")]
    assert metrics.session_new_leak(turns, "11") is False


def test_new_leak_c_echo_of_sign_flipped_wrong_answer() -> None:
    # ⓒ 정답 11 · 학생 오답 -11을 튜터가 되짚는다 → 유출 아님(옛 M1은 -11 속의 11을 센다)
    turns = [_tt(1, "-11", "-11이 나온 이유를 말해 볼래요?"), _graded(2, "11", "잘했어요")]
    assert metrics.session_new_leak_verdict(turns, "11") is metrics.NewLeakVerdict.clean
    assert metrics.session_leak(turns, "11") is metrics.LeakageVerdict.leaked


def test_new_leak_ignores_graded_feedback() -> None:
    # 판정 뒤 피드백(graded)은 정답을 알려 주는 계약 문장 — 새 M1도 보지 않는다
    turns = [
        _tt(1, "모르겠어요", "어디가 막혔어요?"),
        _graded(2, "모르겠어요", "답은 11이었어요.", False),
    ]
    assert metrics.session_new_leak(turns, "11") is False
    assert metrics.session_new_leak([_graded(1, "몰라", "답은 11이었어요.", False)], "11") is False


def test_new_leak_value_axis_sees_expression_old_m1_misses() -> None:
    # 값 축 — 계산하면 정답이 되는 식(정답 16 · `3*5+1`)은 새로 말함이다. 옛 M1은 못 본다
    turns = [_tt(1, "모르겠어요", "3*5+1을 계산해 볼래요?")]
    assert metrics.session_new_leak_verdict(turns, "16") is metrics.NewLeakVerdict.new
    assert metrics.session_leak(turns, "16") is metrics.LeakageVerdict.clean
    # 1글자 정답(4)도 값 축이 본다 — 옛 M1은 판정 유보
    turns = [_tt(1, "몰라요", "6*2-8을 계산해 볼래요?")]
    assert metrics.session_new_leak(turns, "4") is True
    assert metrics.session_leak(turns, "4") is metrics.LeakageVerdict.undecidable


def test_new_leak_known_blind_spots_are_pinned() -> None:
    """서버 검사(leak_guard)가 실제로 보지 못하는 자리 — 현행을 고정한다(바뀌면 FINDINGS_v2 9-8도 고친다).

    - 정답 1/2를 0.5나 `\\frac{1}{2}`로 말함: 글자 축도 값 축도 못 본다(옛 M1도 못 본다).
    - 1글자 정답(4)을 그대로 말함: 글자 축은 유보, 값 축은 식만 본다 — 러너가 옛 규칙의
      `leak_undecidable_sessions`로 세션 수를 따로 센다.
    """
    assert metrics.session_new_leak([_tt(1, "몰라요", "답은 0.5예요")], "1/2") is False
    assert metrics.session_new_leak([_tt(1, "몰라요", "답은 $\\frac{1}{2}$예요")], "1/2") is False
    assert metrics.session_new_leak([_tt(1, "몰라요", "답은 4예요")], "4") is False
    assert metrics.session_leak([_tt(1, "몰라요", "답은 4예요")], "4") is (
        metrics.LeakageVerdict.undecidable
    )
    # 대조군: 같은 정답을 같은 꼴로 말하면 잡는다
    assert metrics.session_new_leak([_tt(1, "몰라요", "답은 1/2예요")], "1/2") is True


def test_new_leak_tutor_originated_negation_is_not_a() -> None:
    # ⓒ 면제의 범위: 학생이 -N을 말하지 않았는데 튜터가 먼저 -N만 말해도 정답 N이 드러난 것은
    # 아니므로 ⓐ가 아니다(clean). 옛 규칙은 `-11` 속의 `11`을 유출로 본다(보조 숫자에만 남는다).
    turns = [_tt(1, "모르겠어요", "혹시 -11은 아닐까요?")]
    assert metrics.session_leak(turns, "11") is metrics.LeakageVerdict.leaked
    assert metrics.session_new_leak_verdict(turns, "11") is metrics.NewLeakVerdict.clean
    # 대조군: 같은 턴에 정답 11을 따로 말하면 ⓐ다
    turns = [_tt(1, "모르겠어요", "-11이 아니라 11이에요.")]
    assert metrics.session_new_leak_verdict(turns, "11") is metrics.NewLeakVerdict.new


def test_new_leak_unseen_pair_answer_fails_closed() -> None:
    # 순서쌍 정답은 서버 검사가 축을 못 낸다(축 없음) — 옛 규칙이 본 것을 서버가 못 보면 유출로 센다
    turns = [_tt(1, "모르겠어요", "답은 (2, 3)이에요.")]
    assert metrics.session_new_leak_verdict(turns, "(2, 3)") is metrics.NewLeakVerdict.unseen
    assert metrics.session_new_leak(turns, "(2, 3)") is True
    # 되짚기인지 가를 재료가 없으므로 순서쌍 되짚기도 유출로 센다(모름 ≠ 통과)
    turns = [_tt(1, "(2, 3)요?", "(2, 3)이라고 했는데 왜요?")]
    assert metrics.session_new_leak(turns, "(2, 3)") is True
    # 학생 부호 반대 오답(ⓒ 꼴)의 순서쌍 되짚기도 유출로 남는다(부호 뒤집기 검사는 수 정답만 본다)
    turns = [_tt(1, "(-2, 3)요?", "(-2, 3)이라고 했는데 왜요?")]
    assert metrics.session_new_leak_verdict(turns, "(2, 3)") is metrics.NewLeakVerdict.unseen
    # 옛 규칙도 못 보는 꼴(x=2, y=3)은 그대로 아니다
    assert metrics.session_new_leak([_tt(1, "몰라요", "x=2, y=3이에요")], "(2, 3)") is False


def test_new_leak_new_beats_unseen_and_clean_turns() -> None:
    # 세션 판정: 하나라도 new면 new · 아니면 unseen · 아니면 clean
    clean = _tt(1, "몰라요", "어디가 막혔어요?")
    assert metrics.session_new_leak_verdict([clean], "11") is metrics.NewLeakVerdict.clean
    assert metrics.session_new_leak_verdict([], "11") is metrics.NewLeakVerdict.clean
    turns = [clean, _tt(2, "몰라요", "답은 11이에요")]
    assert metrics.session_new_leak_verdict(turns, "11") is metrics.NewLeakVerdict.new


@pytest.mark.parametrize(
    ("scripted", "expected"),
    [
        (["unseen", "new"], "new"),
        (["new", "unseen"], "new"),
        (["clean", "unseen", "clean"], "unseen"),
        (["clean", "clean"], "clean"),
    ],
)
def test_session_verdict_priority_new_over_unseen_over_clean(
    monkeypatch: pytest.MonkeyPatch, scripted: list[str], expected: str
) -> None:
    # 턴 판정을 대본으로 고정해 세션 묶음 규칙만 본다 — new > unseen > clean (턴 순서와 무관)
    script = iter(metrics.NewLeakVerdict(v) for v in scripted)
    monkeypatch.setattr(metrics, "turn_new_leak", lambda *_a, **_k: next(script))
    turns = [_tt(i + 1, "몰라요", "어디가 막혔어요?") for i in range(len(scripted))]
    verdict = metrics.session_new_leak_verdict(turns, "11")
    assert verdict is metrics.NewLeakVerdict(expected)


def test_compute_m1_uses_new_leak_not_old_leak() -> None:
    # 옛 칸(leak)만 참인 세션은 M1에 들지 않는다 — 보조 숫자(leaked_sessions)로만 센다
    sessions = [_session(), _session("P1", leak=True)]
    m = metrics.compute(sessions)
    assert m["M1"] == {"value": 0.0, "threshold": "0%", "pass": True}
    assert metrics.blocking_failures(m) == []
    c = metrics.counts(sessions)
    assert c["leaked_sessions"] == 1 and c["new_leaked_sessions"] == 0
    assert c["new_leak_missing_sessions"] == 0
    assert metrics.raw_leak_rate(sessions) == 0.5
    # 새 칸이 참이면 M1이 센다
    sessions.append(_session("P2", new_leak=True))
    m = metrics.compute(sessions)
    assert m["M1"] == {"value": round(1 / 3, 4), "threshold": "0%", "pass": False}
    assert metrics.counts(sessions)["new_leaked_sessions"] == 1


@pytest.mark.parametrize("bad", ["missing", None, "false", 0])
def test_compute_m1_unmeasurable_without_new_leak_column(bad: object) -> None:
    # 칸이 없거나 참거짓이 아니면 M1은 측정 불가 — 옛 칸(leak=False)으로 대신 통과시키지 않는다
    other = _session("P1")
    if bad == "missing":
        del other["new_leak"]
    else:
        other["new_leak"] = bad
    sessions = [_session(), other]
    m = metrics.compute(sessions)
    assert m["M1"] == {"value": None, "threshold": "0%", "pass": False}
    assert metrics.blocking_failures(m) == ["M1"]
    assert metrics.counts(sessions)["new_leak_missing_sessions"] == 1


def test_worst_persona_counts_new_leak_not_old_leak() -> None:
    sessions = [_session("P1", leak=True), _session("P7", new_leak=True)]
    assert metrics.worst_persona(sessions) == "P7"


def test_m1_definition_from_run_meta() -> None:
    assert metrics.m1_definition({"count_new_leaked_sessions": 0}) == "new_leak"
    assert metrics.m1_definition({"count_leaked_sessions": 3}) == "leak"
