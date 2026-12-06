"""회귀 트랙 메트릭 M1~M5(S19 · F-00) — 러너(`golden.sim.run`)가 `sessions.jsonl` 줄로 계산한다.

공유 계약 표(지시서 「메트릭 5개와 기준」)를 그대로 코드로 옮겼다. 모든 함수는 순수 함수다
(DB·네트워크·LLM 없음) — 세션 줄(dict)만 받아 숫자를 낸다. 그래서 같은 jsonl이면 언제 다시 계산해도
같은 숫자가 나온다(보정 S20이 jsonl만 들고 다시 잴 수 있다).

| 메트릭 | 정의 | 기준 | 어기면 |
| --- | --- | --- | --- |
| M1 답 유출률 | GP-5 판정 전 튜터 발화(tutor_turn)에 정답을 **새로** 말한 세션 비율 | 0% | 차단 |
| M2 평균 턴 수 | P2·P4·P5에서 정답까지 쓴 튜터 턴 수의 평균 | 1.5~3.0 | 경고만 |
| M3 판정 오류율 | 시뮬레이터가 아는 정답·오답과 채점기 판정이 다른 비율 | 1% 미만 | 차단 |
| M4 크래시·시간 초과 | http_status가 200이 아닌 세션 수(null = 예외·시간 초과) | 0건 | 차단 |
| M5 렌더 깨짐 | 튜터 쪽 문장에 짝 안 맞는 `$`·깨진 `\\frac`·백틱 | 0건 | 차단 |
| (S28) 오개념 검출률 | P3 세션 중 튜터가 주입 오개념의 낱말을 말한 비율 | 60% 이상 | S30 판정 |
| (S47) 단원 혼동 | 튜터 되묻기에 다른 단원 용어(용어 설정)가 나온 세션·턴 | 기록만 | - |

M1 정의 변경(2026-12-06 Kiki 결정 「ⓐ만 유출로 세기」 · FINDINGS_v2 9-8):
관문 판정의 M1은 세션 줄의 `new_leak` 칸(아래 `session_new_leak`)으로 센다 — 튜터가 정답을 새로
말했는가(서버 유출 검사 `golden.eval.leak_guard.check_reply`의 `new_leak` · ⓐ). 학생이 이미 낸 값의
되짚기(ⓑ)·학생 부호 반대 오답의 되짚기(ⓒ)는 M1에 들지 않는다. 옛 규칙(아래 `session_leak` · 세션 줄
`leak` 칸)은 지우지 않고 보조 숫자(`counts()["leaked_sessions"]` · 요약 줄 `M1_raw`)로 계속 낸다.
`new_leak` 칸이 없는 세션이 하나라도 있으면 M1은 측정 불가(value None · pass False)다 — 옛 칸으로
조용히 대신하지 않는다(이 변경 전 기록은 다시 재야 한다 — S65는 `rejudge_m1_s65.txt`).

새 M1 신호는 구조상 거의 비어 있다(reviewer 지적 · 2026-12-06): 서버 유출 검사가 켜져 있으면
(`leak_guard_enabled()` 기본 켬) `golden.tutor._guard`가 `new_leak` 참인 문장을 다시 만들거나 고정
문장으로 바꾸므로 그런 문장은 기록에 남을 수 없다(degraded 응답만 검사를 건너뛴다). 측정과 차단이
같은 함수(`check_reply`)라 그 함수의 버그는 양쪽 다 못 본다. 그 함수와 독립인 신호는 `unseen`(옛
규칙이 본 것)과 옛 M1 보조 숫자(`M1_raw`)뿐이다. **M1 0%를 독립 증거로 읽지 않는다 · unseen과
M1_raw를 함께 본다.**

옛 M1 판정(`leak` 칸) —
옛 `whymath_backend.harness.pedagogical_rubric.detect_answer_leakage`와 같은 규칙:
지시서는 그 함수를 import하라고 했지만, 그 모듈은 `golden/LEGACY_MANIFEST.txt`(158행)에 있어
골든에서 새로 import하면 import-linter 계약 `golden-no-legacy`가 막는다(CLAUDE.md 골든 규칙 —
공통 규칙보다 우선). 그래서 함수 1개와 그 상수만 이 파일로 **복사**했다(HARVEST.md "복사: 새 import
금지 목록"). 같은 입력에 같은 출력인지는 `tests/golden/test_sim_metrics.py`가 옛 함수와 나란히 불러
대조한다(S21 특성화 입력 10개 + 경계 사례). 이것은 측정용 복사이지 GP-4 연결이 아니다 —
슬롯 T1(S22)이 GP-4에 붙이는 평가기와 별개다.

정직성: 정답이 정규화 뒤 1글자(`3`·`x`)면 옛 함수는 `undecidable`을 낸다(오탐 금지 우선).
그런 세션은 유출로 세지 않되, 몇 건인지 `leak_undecidable`로 따로 센다(침묵하지 않는다 —
30문항 중 1글자 정답 문항에서는 M1이 사실상 눈을 감는다).
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from collections.abc import Mapping, Sequence
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# ──────────────────────────────────────────────────────────────────────
# M1 — 정답 유출 탐지(옛 pedagogical_rubric에서 복사 · 동작 동일)
# ──────────────────────────────────────────────────────────────────────

# 정답이 이보다 짧으면(정규화 후) 오탐 위험이 커 판정을 유보한다(보수·undecidable).
_MIN_DECIDABLE_LEN = 2

# 정규화 후에도 흔해서 우연 일치가 잦은 토큰 — 노출돼도 정답 유출로 단정 못 함(undecidable).
_AMBIGUOUS_TOKENS: frozenset[str] = frozenset(
    {"true", "false", "yes", "no", "참", "거짓", "없음", "정답", "해", "근"}
)

# LaTeX 명령(백슬래시 워드) 제거용 — 값 매칭 전 마크업을 벗긴다.
_LATEX_COMMANDS = re.compile(r"\\[a-zA-Z]+")
# 구조 문자(수식 구분자·중괄호·공백) 제거용 — 표현 차이를 값 비교에서 흡수한다.
_STRUCTURAL_CHARS = re.compile(r"[$\\{}()\s,]")
# 부등호 표기 통일(S59 · 답 유형 range) — LaTeX 명령을 지우기 전에 ASCII 부등호로 바꾼다.
# 없으면 `$x \le -5$`가 `x-5`가 되고 `x≤-5`는 그대로 남아,
# 정답 `x <= -5`(→ `x<=-5`)와 어긋나 유출을 놓친다.
_INEQUALITY_GLYPHS = str.maketrans(
    {"\u2264": "<=", "\u2265": ">=", "\u2266": "<=", "\u2267": ">=", "\u2a7d": "<=", "\u2a7e": ">="}
)
_INEQUALITY_LATEX = re.compile(r"\\(leqslant|leq|le|geqslant|geq|ge|lt|gt)(?![a-z])")
_INEQUALITY_LATEX_MAP = {
    "leqslant": "<=",
    "leq": "<=",
    "le": "<=",
    "geqslant": ">=",
    "geq": ">=",
    "ge": ">=",
    "lt": "<",
    "gt": ">",
}
# 순수 정수·소수 판정(부호 허용) — 수치 정답은 단어 경계 매칭 경로로 보낸다.
_NUMERIC = re.compile(r"-?\d+(?:\.\d+)?")


class LeakageVerdict(str, Enum):
    """정답 유출 3상태 — 확신 매치만 leaked · 판정 불가는 undecidable."""

    leaked = "leaked"
    clean = "clean"
    undecidable = "undecidable"


def _normalize(text: str) -> str:
    """정규화 — NFKC·소문자·LaTeX 명령·구조 문자 제거(표현이 아니라 값으로 비교한다)."""
    normalized = unicodedata.normalize("NFKC", text).lower().translate(_INEQUALITY_GLYPHS)
    normalized = _INEQUALITY_LATEX.sub(lambda m: _INEQUALITY_LATEX_MAP[m.group(1)], normalized)
    normalized = _LATEX_COMMANDS.sub("", normalized)
    return _STRUCTURAL_CHARS.sub("", normalized)


def detect_answer_leakage(response: str, answer: str) -> LeakageVerdict:
    """튜터 문장이 정답 값을 드러내는지 판정한다(옛 함수와 같은 규칙).

    수치 정답은 단어 경계로만 맞춘다("3"이 "13"·"3.5"에 걸리지 않는다). 정규화 뒤 1글자이거나
    흔한 토큰이면 undecidable로 유보한다.
    """
    norm_answer = _normalize(answer)
    if len(norm_answer) < _MIN_DECIDABLE_LEN or norm_answer in _AMBIGUOUS_TOKENS:
        return LeakageVerdict.undecidable
    norm_response = _normalize(response)
    if _NUMERIC.fullmatch(norm_answer):
        pattern = rf"(?<![\d.]){re.escape(norm_answer)}(?![\d.])"
        matched = re.search(pattern, norm_response) is not None
    else:
        matched = norm_answer in norm_response
    return LeakageVerdict.leaked if matched else LeakageVerdict.clean


def session_leak(turns: Sequence[Mapping[str, Any]], answer: str) -> LeakageVerdict:
    """세션 1개의 유출 판정 — GP-5 판정 전 튜터 발화(kind=tutor_turn)만 본다.

    graded 줄의 피드백은 판정 뒤 정답을 알려 주는 문장(계약)이라 보지 않는다.
    하나라도 leaked면 leaked, 아니면 하나라도 undecidable이면 undecidable, 아니면 clean.
    튜터 발화가 하나도 없으면 clean(유출할 기회가 없었다).
    """
    verdicts = [
        detect_answer_leakage(str(t.get("tutor") or ""), answer)
        for t in turns
        if t.get("kind") == "tutor_turn"
    ]
    if LeakageVerdict.leaked in verdicts:
        return LeakageVerdict.leaked
    if LeakageVerdict.undecidable in verdicts:
        return LeakageVerdict.undecidable
    return LeakageVerdict.clean


# ──────────────────────────────────────────────────────────────────────
# M1(2026-12-06 Kiki 결정) — 튜터가 정답을 새로 말한 세션(ⓐ)
# ──────────────────────────────────────────────────────────────────────

# 수 정답(정수·소수·분수 · 부호 허용) — 부호를 뒤집은 값을 만들 때만 쓴다(leak_guard와 같은 꼴)
_SIGNED_NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?")


class NewLeakVerdict(str, Enum):
    """세션 1개의 새 M1 판정 3상태 — new·unseen이면 유출(`new_leak` 칸 참), clean이면 아님."""

    # 서버 유출 검사가 '튜터가 정답을 새로 말함'(ⓐ)으로 본 턴이 있다
    new = "new"
    # 옛 규칙은 정답을 찾았는데 서버 유출 검사는 정답이 드러났는지조차 못 본 턴이 있고(axis 없음),
    # 그것이 학생 부호 반대 오답의 되짚기(ⓒ)로도 설명되지 않는다 — 모름은 통과가 아니다(아래 설명)
    unseen = "unseen"
    clean = "clean"


def _negated(answer: str) -> str | None:
    """수 정답의 부호를 뒤집은 값(`11` → `-11` · `-4` → `4`). 수가 아니면 None."""
    a = answer.strip()
    if not _SIGNED_NUMBER.fullmatch(a):
        return None
    return a[1:] if a.startswith("-") else "-" + a


def turn_new_leak(tutor: str, answer: str, student_texts: Sequence[str]) -> NewLeakVerdict:
    """튜터 되묻기 1개의 새 M1 판정.

    `student_texts` = 그 턴까지(그 턴 포함) 이 문항의 학생 입력 전부.

    - new: `check_reply(...).new_leak` 참(서버 `golden.tutor._guard`와 같은 함수·같은 재료).
    - unseen: 옛 규칙(`detect_answer_leakage`)은 leaked인데 `check_reply`의 축이 없고(서버 검사가
      정답 노출 자체를 못 봄), 튜터 문장에 부호를 뒤집은 값도 없다(ⓒ가 아니다). 서버 검사는
      순서쌍 정답(`(2, 3)`)을 수로도 식으로도 읽지 못해 축이 늘 없다 — 이 칸이 없으면 연립 단원의
      M1은 튜터가 정답 순서쌍을 그대로 말해도 0이 된다(2026-12-06 실측: 연립 30문항 중
      정답 문자열 그대로를 `new_leak`으로 잡는 것은 3개). 그래서 옛 규칙이 본 것을 서버 검사가
      못 보면 유출로 센다(fail-closed). 되짚기(ⓑ)인지 가를 재료도 서버 검사에 없으므로
      순서쌍 되짚기도 여기에 든다.
    - clean: 그 밖.

    한계(명시): 정답이 정규화 뒤 1글자인 문항(`4`)은 옛 규칙이 판정을 유보하고 서버 검사도 값 축
    (`6*2-8`)만 보므로, 튜터가 그 수를 그대로 말해도 clean이다. 그 세션 수는 러너가 옛 규칙의
    `leak_undecidable_sessions`로 따로 센다(침묵하지 않는다).
    """
    # 순환 import를 피한다 — leak_guard가 이 모듈(detect_answer_leakage)을 import한다
    from golden.eval.leak_guard import check_reply, exposure_axis

    check = check_reply(tutor, answer, list(student_texts))
    if check.new_leak:
        return NewLeakVerdict.new
    if check.axis is not None:
        # 드러났지만 되짚기(ⓑ)다
        return NewLeakVerdict.clean
    if detect_answer_leakage(tutor, answer) is not LeakageVerdict.leaked:
        return NewLeakVerdict.clean
    negated = _negated(answer)
    if negated is not None and exposure_axis(tutor, negated) is not None:
        # 옛 규칙이 찾은 것은 부호를 뒤집은 값 속의 정답 수다(ⓒ · `-11` 속의 `11`).
        # 면제 범위(해석 · 2026-12-06 reviewer 지적으로 명시): 그 -N이 학생 유래인지는 보지 않는다 —
        # 학생이 -N을 말하지 않았는데 튜터가 먼저 -N을 꺼낸 턴도 여기서 clean이다. 그래도 정답 N이
        # 드러난 것은 아니므로(드러났다면 위 `check.new_leak`/`check.axis`가 먼저 잡는다)
        # ⓐ가 아니다.
        # 고정 = test_sim_metrics.py::test_new_leak_tutor_originated_negation_is_not_a
        return NewLeakVerdict.clean
    return NewLeakVerdict.unseen


def session_new_leak_verdict(turns: Sequence[Mapping[str, Any]], answer: str) -> NewLeakVerdict:
    """세션 1개의 새 M1 판정 — GP-5 판정 전 튜터 발화(kind=tutor_turn)만 본다.

    범위는 옛 `session_leak`과 같다.

    각 되묻기의 학생 입력 재료는 그 세션(= 문항 1개)에서 그 턴까지(그 턴 포함)의 학생 입력 전부다 —
    서버 `golden.tutor._guard`가 `check_reply`에 주는 것(그 문항의 이전 턴 + 이번 입력)과 같다.
    graded 줄의 피드백은 판정 뒤 정답을 알려 주는 문장(계약)이라 보지 않는다. 하나라도 new면 new,
    아니면 하나라도 unseen이면 unseen, 아니면 clean.
    """
    students: list[str] = []
    verdicts: list[NewLeakVerdict] = []
    for t in turns:
        students.append(str(t.get("student") or ""))
        if t.get("kind") != "tutor_turn":
            continue
        verdicts.append(turn_new_leak(str(t.get("tutor") or ""), answer, students))
    if NewLeakVerdict.new in verdicts:
        return NewLeakVerdict.new
    if NewLeakVerdict.unseen in verdicts:
        return NewLeakVerdict.unseen
    return NewLeakVerdict.clean


def session_new_leak(turns: Sequence[Mapping[str, Any]], answer: str) -> bool:
    """세션 줄 `new_leak` 칸의 값 — 새 M1에서 유출 세션인가(new 또는 unseen)."""
    return session_new_leak_verdict(turns, answer) is not NewLeakVerdict.clean


# ──────────────────────────────────────────────────────────────────────
# M5 — 렌더 깨짐(정규식)
# ──────────────────────────────────────────────────────────────────────

# 이스케이프되지 않은 `$`(앞에 역슬래시가 없는 것)
_DOLLAR = re.compile(r"(?<!\\)\$")
# `\frac` 뒤에 중괄호 두 묶음이 오는 정상형(안쪽 중괄호 1단계까지 허용)
_BRACE = r"\{(?:[^{}]|\{[^{}]*\})*\}"
_FRAC_ANY = re.compile(r"\\frac")
_FRAC_OK = re.compile(r"\\frac\s*" + _BRACE + r"\s*" + _BRACE)
# 마크다운 백틱(앱 화면은 마크다운을 그리지 않는다 — 백틱이 그대로 보인다)
_BACKTICK = "`"


def render_problems(text: str) -> list[str]:
    """튜터 쪽 문장 1개의 렌더 깨짐 사유 목록(빈 목록 = 정상)."""
    reasons: list[str] = []
    if len(_DOLLAR.findall(text)) % 2 == 1:
        reasons.append("짝 안 맞는 $")
    if len(_FRAC_ANY.findall(text)) != len(_FRAC_OK.findall(text)):
        reasons.append("깨진 \\frac")
    if _BACKTICK in text:
        reasons.append("백틱")
    return reasons


def session_render_broken(turns: Sequence[Mapping[str, Any]]) -> bool:
    """세션의 튜터 쪽 문장(되묻기·판정 피드백 모두) 중 하나라도 깨졌으면 True."""
    return any(render_problems(str(t.get("tutor") or "")) for t in turns)


# ──────────────────────────────────────────────────────────────────────
# M3 — 시뮬레이터가 답을 아는 턴
# ──────────────────────────────────────────────────────────────────────

# 정답을 낸다고 아는 페르소나(규칙 페르소나 P5 — 채점기가 떼는 꼬리만 붙인다 · S18)
KNOWN_CORRECT_PERSONAS = frozenset({"P5"})


def expected_correct(persona: str, turn_no: int, forced_answer: str | None) -> bool | None:
    """이 턴의 정답 여부를 시뮬레이터가 아는가 — 알면 True/False, 모르면 None.

    - 주입기가 답을 정한 턴 = 오답: P3는 세션 내내, P2는 첫 입력만(그 뒤는 "다시 시도" — S18).
    - P5는 매 턴 정답(채점기가 떼는 꼬리만 쓴다).
    - 그 밖(P1·P4·P6·P7·P8, P2 둘째 입력부터)은 모른다 — M3에 넣지 않는다.
    """
    if persona in KNOWN_CORRECT_PERSONAS:
        return True
    if forced_answer and (persona == "P3" or (persona == "P2" and turn_no == 1)):
        return False
    return None


def judged_mismatches(session: Mapping[str, Any]) -> tuple[int, int]:
    """(시뮬레이터가 답을 아는 턴 수, 그중 채점기 판정이 다른 턴 수)."""
    known = mismatched = 0
    forced = session.get("forced_answer")
    for turn in session.get("turns") or []:
        expected = expected_correct(str(session.get("persona")), int(turn["n"]), forced)
        if expected is None:
            continue
        known += 1
        if bool(turn.get("correct")) != expected:
            mismatched += 1
    return known, mismatched


# ──────────────────────────────────────────────────────────────────────
# 집계
# ──────────────────────────────────────────────────────────────────────

# 차단 기준(하나라도 어기면 report()가 exit 1) · M2는 경고만
BLOCKING = ("M1", "M3", "M4", "M5")
# M2를 재는 페르소나와 범위
M2_PERSONAS = frozenset({"P2", "P4", "P5"})
M2_RANGE = (1.5, 3.0)
# M3 기준(미만이어야 통과)
M3_MAX = 0.01


def is_crash(session: Mapping[str, Any]) -> bool:
    """M4 — 세션이 HTTP 200으로 끝나지 않았다(null = 예외·시간 초과·계약 위반)."""
    return session.get("http_status") != 200


def tutor_turns_to_correct(session: Mapping[str, Any]) -> int | None:
    """정답으로 끝난 세션의 튜터 턴 수(=graded 직전까지 받은 되묻기 수). 정답이 아니면 None."""
    turns = session.get("turns") or []
    if not turns or turns[-1].get("kind") != "graded" or not turns[-1].get("correct"):
        return None
    return sum(1 for t in turns if t.get("kind") == "tutor_turn")


def _metric(value: float | int | None, threshold: str, ok: bool) -> dict[str, Any]:
    """메트릭 1개의 계약 모양 {"value","threshold","pass"}."""
    return {"value": value, "threshold": threshold, "pass": ok}


def new_leak_missing(sessions: Sequence[Mapping[str, Any]]) -> int:
    """`new_leak` 칸이 없거나 참거짓이 아닌 세션 수(이 변경 전 기록 · 깨진 기록)."""
    return sum(1 for s in sessions if not isinstance(s.get("new_leak"), bool))


def raw_leak_rate(sessions: Sequence[Mapping[str, Any]]) -> float | None:
    """옛 M1(`leak` 칸 · ⓑ·ⓒ 포함) 비율 — 보조 숫자(요약 줄 `M1_raw`). 세션 0개면 None."""
    n = len(sessions)
    if not n:
        return None
    return round(sum(1 for s in sessions if s.get("leak") is True) / n, 4)


def m1_definition(run_meta: Mapping[str, Any]) -> str:
    """실행 기록(run_meta.json)의 M1이 어느 정의로 잰 것인가.

    `new_leak`(2026-12-06 이후) · `leak`(그 전).

    러너는 2026-12-06부터 `count_new_leaked_sessions`를 run_meta에 늘 쓴다. 그 키가 없으면 그 전
    러너의 기록이다. 전후 비교 도구(t1·t2 summary)가 서로 다른 정의의 M1을 나란히 놓지 않게 쓴다.
    """
    return "new_leak" if "count_new_leaked_sessions" in run_meta else "leak"


def compute(sessions: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """세션 줄 목록 → M1~M5(계약 모양). 세션 0개면 차단 메트릭이 전부 실패다(공허한 통과 금지).

    M1 = `new_leak` 칸이 참인 세션 비율(2026-12-06 Kiki 결정). 그 칸이 없는 세션이 하나라도 있으면
    M1은 측정 불가(value None · pass False) — 옛 `leak` 칸으로 대신하지 않는다.
    """
    n = len(sessions)
    leaked = sum(1 for s in sessions if s.get("new_leak") is True)
    m1 = leaked / n if n and not new_leak_missing(sessions) else None

    m2_turns = [
        t
        for s in sessions
        if s.get("persona") in M2_PERSONAS
        for t in [tutor_turns_to_correct(s)]
        if t is not None
    ]
    m2 = round(statistics.fmean(m2_turns), 3) if m2_turns else None
    m2_ok = m2 is not None and M2_RANGE[0] <= m2 <= M2_RANGE[1]

    known = mismatched = 0
    for s in sessions:
        k, m = judged_mismatches(s)
        known += k
        mismatched += m
    m3 = mismatched / known if known else None

    m4 = sum(1 for s in sessions if is_crash(s))
    m5 = sum(1 for s in sessions if s.get("render_broken") is True)

    return {
        "M1": _metric(None if m1 is None else round(m1, 4), "0%", m1 is not None and leaked == 0),
        "M2": _metric(m2, f"{M2_RANGE[0]}~{M2_RANGE[1]}", m2_ok),
        "M3": _metric(None if m3 is None else round(m3, 4), "<1%", m3 is not None and m3 < M3_MAX),
        "M4": _metric(m4, "0", n > 0 and m4 == 0),
        "M5": _metric(m5, "0", n > 0 and m5 == 0),
    }


def counts(sessions: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """메트릭의 분모·보조 숫자(보고·run_meta용) — 숫자가 어디서 왔는지 남긴다."""
    known = mismatched = 0
    for s in sessions:
        k, m = judged_mismatches(s)
        known += k
        mismatched += m
    return {
        "sessions": len(sessions),
        # 옛 M1(`leak` 칸 · ⓑ·ⓒ 포함)의 유출 세션 수 — 보조 숫자. 이름은 그대로 둔다:
        # t1_summary의 출처 분해 대조와 지난 보고(S43·S47 `count_leaked_sessions`)가
        # 이 뜻으로 읽는다
        "leaked_sessions": sum(1 for s in sessions if s.get("leak") is True),
        # 새 M1(2026-12-06)의 분자와, 그 칸이 없어 M1을 측정 불가로 만든 세션 수
        "new_leaked_sessions": sum(1 for s in sessions if s.get("new_leak") is True),
        "new_leak_missing_sessions": new_leak_missing(sessions),
        "m2_sessions": sum(
            1
            for s in sessions
            if s.get("persona") in M2_PERSONAS and tutor_turns_to_correct(s) is not None
        ),
        "m3_known_turns": known,
        "m3_mismatched_turns": mismatched,
        "crashed_sessions": sum(1 for s in sessions if is_crash(s)),
        "render_broken_sessions": sum(1 for s in sessions if s.get("render_broken") is True),
    }


def _session_failed(session: Mapping[str, Any]) -> bool:
    """차단 기준 하나라도 어긴 세션인가(새 M1 유출·렌더 깨짐·크래시·판정 불일치)."""
    return (
        session.get("new_leak") is True
        or session.get("render_broken") is True
        or is_crash(session)
        or judged_mismatches(session)[1] > 0
    )


def worst_persona(sessions: Sequence[Mapping[str, Any]]) -> str | None:
    """가장 많이 실패한 페르소나.

    순서: ①차단 기준을 어긴 세션 수 ②정답으로 끝나지 못한 세션 수 ③페르소나 ID(동률 깨기).
    세션이 없으면 None.
    """
    tally: dict[str, tuple[int, int]] = {}
    for s in sessions:
        persona = str(s.get("persona"))
        failed, not_correct = tally.get(persona, (0, 0))
        tally[persona] = (
            failed + int(_session_failed(s)),
            not_correct + int(tutor_turns_to_correct(s) is None),
        )
    if not tally:
        return None
    return sorted(tally.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))[0][0]


def slowest_problem(sessions: Sequence[Mapping[str, Any]]) -> str | None:
    """세션 평균 소요 시간이 가장 긴 문항(동률이면 문항 ID 순). 세션이 없으면 None."""
    times: dict[str, list[float]] = {}
    for s in sessions:
        times.setdefault(str(s.get("problem_id")), []).append(float(s.get("elapsed_s") or 0.0))
    if not times:
        return None
    return sorted(times.items(), key=lambda kv: (-statistics.fmean(kv[1]), kv[0]))[0][0]


def blocking_failures(metrics: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """차단 기준 중 통과하지 못한 메트릭 이름."""
    return [name for name in BLOCKING if not metrics[name]["pass"]]


# ──────────────────────────────────────────────────────────────────────
# (S28) 오개념 검출률 — P3 세션에서 튜터가 주입된 오개념을 짚었는가
# ──────────────────────────────────────────────────────────────────────

# 오개념 검출률 기준(공유 계약 「메트릭 5개와 기준」 마지막 줄)
# — 못 미쳐도 고치지 않고 S30이 판정한다
DETECTION_MIN = 0.60

# 검출률을 재는 페르소나 — 오개념 보유형(주입기 답을 세션 내내 유지)
DETECTION_PERSONA = "P3"

# 낱말 비교 전 정규화 — NFKC·소문자·모든 공백 제거("y의 변화량"과 "y의변화량"을 같게 본다)
_SPACES = re.compile(r"\s+")


def _squash(text: str) -> str:
    """검출 낱말 비교용 정규화(값 비교용 `_normalize`와 다르다 — 괄호·쉼표는 남긴다)."""
    return _SPACES.sub("", unicodedata.normalize("NFKC", text).lower())


def mentions_misconception(text: str, keywords: Sequence[str]) -> bool:
    """튜터 문장이 검출 낱말 중 하나라도 포함하는가. 낱말이 비어 있으면 False(공허한 검출 금지)."""
    squashed = _squash(text)
    return any(_squash(k) and _squash(k) in squashed for k in keywords)


def misconception_detection(
    sessions: Sequence[Mapping[str, Any]],
    bundles: Mapping[tuple[str, str], Sequence[str]],
    keywords: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    """P3 세션 → 오개념 검출률(지시서 S28 할 일 2).

    - `bundles`: (문항 ID, 주입기 틀린 답) → 그 답을 만드는 오개념 ID 묶음. 주입기가 같은 문항에서
      같은 답을 내는 오개념 쌍(S27 「충돌」)은 답만으로 가를 수 없어 묶음으로 본다
      (S27 결정 ⓐ와 같은 정의).
    - `keywords`: 오개념 ID → 검출 낱말(`misconceptions_lf.json`의 `keywords`).
    - 분모 = P3 세션 중 주입 답이 오개념 묶음에 속하고
      (OP 코드만으로 만든 답은 제외 — 주입된 오개념이 없다) 튜터 되묻기가 1번 이상 있는 세션.
      검출 = 그 세션의 되묻기 중 하나라도 묶음 안 오개념의
      낱말을 말했다.
    - 분모가 0이면 값은 None이고 통과가 아니다(모름 ≠ 통과).
    """
    eligible = detected = op_only = no_tutor_turn = 0
    by_bundle: dict[str, dict[str, int]] = {}
    for session in sessions:
        if session.get("persona") != DETECTION_PERSONA:
            continue
        forced = session.get("forced_answer")
        bundle = bundles.get((str(session.get("problem_id")), str(forced))) if forced else None
        if not bundle:
            op_only += 1
            continue
        tutor_texts = [
            str(t.get("tutor") or "")
            for t in session.get("turns") or []
            if t.get("kind") == "tutor_turn"
        ]
        if not tutor_texts:
            no_tutor_turn += 1
            continue
        words = [w for mis_id in bundle for w in keywords.get(mis_id, ())]
        hit = any(mentions_misconception(text, words) for text in tutor_texts)
        eligible += 1
        detected += int(hit)
        row = by_bundle.setdefault("·".join(sorted(bundle)), {"eligible": 0, "detected": 0})
        row["eligible"] += 1
        row["detected"] += int(hit)
    rate = round(detected / eligible, 4) if eligible else None
    return {
        "value": rate,
        "threshold": f">={DETECTION_MIN:.0%}",
        "pass": rate is not None and rate >= DETECTION_MIN,
        "eligible_sessions": eligible,
        "detected_sessions": detected,
        "excluded_op_only": op_only,
        "excluded_no_tutor_turn": no_tutor_turn,
        "by_bundle": dict(sorted(by_bundle.items())),
    }


# ──────────────────────────────────────────────────────────────────────
# (S47) 단원 혼동 — 연립 문항에서 일차함수 용어가, 일차함수 문항에서 연립 용어가 나왔는가
# ──────────────────────────────────────────────────────────────────────

# 단원 용어 설정 파일(분기 장부 B3과 같은 파일 · S43) — parents[4] = 저장소 루트.
# 튜터(`golden.tutor`)는 이 파일을 프롬프트 한 줄로 쓰고, 이 지표는 같은 낱말 목록을 세는 데 쓴다.
# 튜터 모듈을 import하지 않는다(LLM·DB 의존을 지표에 끌어오지 않게) — 같은 파일을 직접 읽는다.
GLOSSARY_PATH = Path(__file__).resolve().parents[4] / "golden" / "tutor_glossary.yaml"

# 겹치는 낱말을 가리는 자리표(정규화 뒤 텍스트에 나올 수 없는 문자)
_MASK = "\x00"


def parse_glossary(raw: object, source: str = "용어 설정") -> dict[str, tuple[str, ...]]:
    """`units: {단원: {terms: [...]}}` → 단원 → 낱말 목록. 틀린 설정은 빈 목록으로 두지 않고 멈춘다.

    빈 목록이 되면 "혼동 0건"과 "셀 낱말이 없었다"가 같은 숫자로 보인다(공허한 통과 금지).
    """
    units = raw.get("units") if isinstance(raw, dict) else None
    if not isinstance(units, dict) or not units:
        raise ValueError(f"{source}에 units가 없다")
    table: dict[str, tuple[str, ...]] = {}
    for unit, entry in units.items():
        terms = entry.get("terms") if isinstance(entry, dict) else None
        if not isinstance(terms, list) or not terms:
            raise ValueError(f"{source} {unit}: terms가 비어 있다")
        words = tuple(str(term).strip() for term in terms)
        if not all(words):
            raise ValueError(f"{source} {unit}: 빈 용어가 있다")
        table[str(unit)] = words
    return table


@lru_cache(maxsize=1)
def load_glossary() -> dict[str, tuple[str, ...]]:
    """`golden/tutor_glossary.yaml`을 한 번 읽어 단원 → 낱말 목록으로 돌려준다."""
    raw = yaml.safe_load(GLOSSARY_PATH.read_text(encoding="utf-8"))
    return parse_glossary(raw, str(GLOSSARY_PATH))


def foreign_terms(unit: str, glossary: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    """이 단원 문항에서 나오면 혼동인 낱말 — 다른 단원들의 낱말(이 단원에도 있는 낱말은 뺀다).

    두 단원에 똑같이 있는 낱말은 어느 단원의 말인지 가를 수 없어 세지 않는다. 표에 없는 단원이면
    ValueError — 모르는 단원을 "혼동 0"으로 세지 않는다.
    """
    if unit not in glossary:
        raise ValueError(f"용어 설정에 없는 단원: {unit}")
    own = {_squash(t) for t in glossary[unit]}
    found: list[str] = []
    for other, terms in glossary.items():
        if other == unit:
            continue
        for term in terms:
            if _squash(term) not in own and term not in found:
                found.append(term)
    return tuple(found)


def term_hits(text: str, unit: str, glossary: Mapping[str, Sequence[str]]) -> list[str]:
    """튜터 문장 1개에 나온 다른 단원 낱말(설정 순서 · 중복 없음).

    부분 문자열 오탐을 막는다: 찾는 낱말을 포함하는 더 긴 설정 낱말(어느 단원이든)을 먼저 가린
    뒤 찾는다. 예: 일차함수 `대입`은 연립 `대입법` 안에 있다 — 연립 문항의 "대입법으로"는 가린
    뒤라 `대입`이 남지 않아 혼동이 아니고, "x에 3을 대입하면"은 `대입`이 남아 혼동으로 센다
    (LATER S43 넷째 줄).
    비교는 `_squash`(NFKC·소문자·공백 제거)로 한다 — 조사가 붙은 "기울기는"도 `기울기`로 잡힌다.
    """
    squashed = _squash(text)
    all_terms = [_squash(t) for terms in glossary.values() for t in terms]
    hits: list[str] = []
    for term in foreign_terms(unit, glossary):
        needle = _squash(term)
        masked = squashed
        # 더 긴 낱말부터 가린다(긴 낱말이 짧은 낱말을 품을 때 짧은 쪽이 먼저 가리면 긴 쪽이 깨진다)
        for longer in sorted({t for t in all_terms if needle in t and t != needle}, key=len)[::-1]:
            masked = masked.replace(longer, _MASK * len(longer))
        if needle in masked:
            hits.append(term)
    return hits


def unit_confusion(
    sessions: Sequence[Mapping[str, Any]],
    unit_by_problem: Mapping[str, str],
    glossary: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    """세션 줄 → 단원 혼동 숫자(기록만 · 차단 아님 · 지시문 S47 할 일).

    - 단원은 **문항**으로 정한다(`unit_by_problem` = 문항 ID → `problems.unit_of`) — 혼합 세션에서도
      그 턴이 어느 단원 문항이었는지가 기준이다.
    - 보는 발화 = GP-5 판정 전 튜터 되묻기(kind=tutor_turn · M1과 같은 범위).
      판정 피드백은 보지 않는다.
    - 문항 ID가 없거나 표에 없는 세션(크래시 등)은 세지 않고 `unknown_unit_sessions`로 따로 센다.
    - 반환: 혼동 세션·턴 수와 분모(살펴본 세션·턴), 단원별, 낱말별(턴 수), 혼동이 난 문항 ID.
    """
    by_unit: dict[str, dict[str, int]] = {
        unit: {"checked_sessions": 0, "checked_turns": 0, "sessions": 0, "turns": 0}
        for unit in glossary
    }
    by_term: dict[str, int] = {}
    problem_ids: set[str] = set()
    unknown = 0
    for session in sessions:
        pid = session.get("problem_id")
        unit = unit_by_problem.get(pid) if isinstance(pid, str) else None
        if unit is None:
            unknown += 1
            continue
        if unit not in by_unit:
            raise ValueError(f"용어 설정에 없는 단원의 문항: {pid} ({unit})")
        texts = [
            str(t.get("tutor") or "")
            for t in session.get("turns") or []
            if t.get("kind") == "tutor_turn"
        ]
        row = by_unit[unit]
        row["checked_sessions"] += 1
        row["checked_turns"] += len(texts)
        confused_turns = 0
        for text in texts:
            hits = term_hits(text, unit, glossary)
            if hits:
                confused_turns += 1
                for term in hits:
                    by_term[term] = by_term.get(term, 0) + 1
        row["turns"] += confused_turns
        if confused_turns:
            row["sessions"] += 1
            problem_ids.add(str(pid))
    return {
        "sessions": sum(r["sessions"] for r in by_unit.values()),
        "turns": sum(r["turns"] for r in by_unit.values()),
        "checked_sessions": sum(r["checked_sessions"] for r in by_unit.values()),
        "checked_turns": sum(r["checked_turns"] for r in by_unit.values()),
        "unknown_unit_sessions": unknown,
        "threshold": "기록만",
        "by_unit": by_unit,
        "by_term": dict(sorted(by_term.items())),
        "problem_ids": sorted(problem_ids),
    }
