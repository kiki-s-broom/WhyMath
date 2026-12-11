"""S65R(G5) — AI 회귀 원 기록(`sessions.jsonl`)에서 M5·M3·단원 혼동의 원인 범주와 건수만 뽑는다.

원 기록은 Kiki 머신에만 있다(학생·튜터 발화가 들어 있어 커밋하지 않는다). 이 도구는 그 파일을
읽어 **발화 원문을 하나도 출력하지 않고** 세션 위치(줄 번호 · 페르소나 · 문항 ID · 턴 번호)와
원인 범주·건수만 JSON 한 덩이로 낸다. 범주는 지시문 S65R 할 일 2의 넷(렌더 · 채점 · 튜터
프롬프트 · 학생 모델)을 기록으로 가를 수 있는 만큼 나눈 것이다.

- M5(렌더 깨짐 세션): 깨진 튜터 문장마다 사유(`metrics.render_problems`)와 그 문장이 판정
  피드백인지(서버 문구) 되묻기인지(튜터 모델), 지수(`^`·위첨자)·나눗셈(`/`·`÷`·`\\frac`·
  `\\div`) 표기가 있는지.
- M3(판정 불일치 턴): 기록된 판정과 시뮬레이터 기대값이 다른 턴을 **지금 main의 채점기**로 다시
  판정한다 — 기대값과 같아졌으면 「채점 — S63R로 닫힘」, 주입 오답을 지금도 정답으로 보면
  「주입기 — 틀린 답이 정답과 같음」, 정답 페르소나 글을 지금도 오답으로 보면 정답 글이 들어
  있는지로 「채점 — 아직 열림」과 「학생 모델 — 정답이 아닌 글」을 가른다.
- 단원 혼동(다른 단원 낱말을 쓴 튜터 되묻기): 그 낱말이 그 턴까지의 학생 글에 먼저 있었으면
  「학생 모델이 먼저 씀」, 문항 본문·힌트에 있으면 「문항 본문·힌트」, 둘 다 아니면 「튜터
  스스로(공용 시스템 프롬프트 후보)」 — 1회차 공용 프롬프트는 1행에 「일차함수」, 5항에 「대입」을
  적었다(S65R에서 고침).

명령줄(저장소의 src/backend 폴더에서):
`python -m golden.sim.g5_classify <sessions.jsonl> [<sessions.jsonl> …]` — 파일마다 결과를 낸다.
끝 줄 `G5_CLASSIFY ok=… files=… m5_sessions=… m3_turns=… confusion_sessions=…`. 읽지 못한
파일이 있거나 대상이 0이면 `ok=False`·exit 1(공허한 통과 금지).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from golden.core import grade
from golden.core.contract import UnitSpec, read_problems
from golden.core.loader import load_all
from golden.sim import metrics

# 지수·나눗셈 표기(렌더 원인 가르기 — 다항식 단원에 많다)
_CARET = re.compile(r"\^|\*\*|[⁰¹²³⁴⁵⁶⁷⁸⁹]")
_DIVISION = re.compile(r"/|÷|\\frac|\\div")

# 범주 이름(보고·테스트가 같은 글자를 쓴다)
M5_FEEDBACK = "렌더 — 판정 피드백 문구(서버)"
M5_POWER_DIV = "렌더 — 지수·나눗셈 표기(튜터 모델)"
M5_OTHER = "렌더 — 그 밖 표기(튜터 모델)"
M3_CLOSED = "채점 — S63R로 닫힘"
M3_INJECTOR = "주입기 — 틀린 답이 정답과 같음"
M3_OPEN = "채점 — 아직 열림"
M3_STUDENT = "학생 모델 — 정답이 아닌 글"
CF_STUDENT = "학생 모델이 먼저 씀"
CF_PROBLEM = "문항 본문·힌트"
CF_TUTOR = "튜터 스스로(공용 시스템 프롬프트 후보)"


def _squash(text: str) -> str:
    """비교용 — NFKC·소문자·공백 제거(지표 모듈과 같은 규칙)."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower())


def _problems() -> tuple[dict[str, tuple[UnitSpec, Mapping[str, Any]]], dict[str, str]]:
    """문항 ID → (단원 UnitSpec, 원본 문항) · 문항 ID → 단원 이름(지금 main의 단원 폴더)."""
    found: dict[str, tuple[UnitSpec, Mapping[str, Any]]] = {}
    unit_of: dict[str, str] = {}
    for name, spec in load_all().items():
        for problem in read_problems(spec.root):
            found[str(problem["id"])] = (spec, problem)
            unit_of[str(problem["id"])] = name
    return found, unit_of


def _where(line_no: int, session: Mapping[str, Any], turn: Mapping[str, Any] | None) -> str:
    """세션 위치 — 발화 없이 줄 번호·페르소나·문항 ID(·턴 번호)."""
    head = f"L{line_no} {session.get('persona')} {session.get('problem_id')}"
    return head if turn is None else f"{head} t{turn.get('n')}"


def classify_m5(sessions: Sequence[tuple[int, Mapping[str, Any]]]) -> dict[str, Any]:
    """렌더 깨짐 세션의 깨진 튜터 문장을 범주로 센다."""
    categories: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    places: list[str] = []
    broken_sessions = 0
    for line_no, session in sessions:
        if session.get("render_broken") is not True:
            continue
        broken_sessions += 1
        for turn in session.get("turns") or []:
            text = str(turn.get("tutor") or "")
            found = metrics.render_problems(text)
            if not found:
                continue
            reasons.update(found)
            if turn.get("kind") == "graded":
                category = M5_FEEDBACK
            elif _CARET.search(text) or _DIVISION.search(text):
                category = M5_POWER_DIV
            else:
                category = M5_OTHER
            categories[category] += 1
            places.append(f"{_where(line_no, session, turn)} {category} · {'+'.join(found)}")
    return {
        "sessions": broken_sessions,
        "turns_by_category": dict(categories),
        "reasons": dict(reasons),
        "places": places,
    }


def classify_m3(
    sessions: Sequence[tuple[int, Mapping[str, Any]]],
    problems: Mapping[str, tuple[UnitSpec, Mapping[str, Any]]],
) -> dict[str, Any]:
    """판정 불일치 턴을 지금 main의 채점기로 다시 판정해 범주로 센다."""
    categories: Counter[str] = Counter()
    places: list[str] = []
    known = 0
    unknown_problem = 0
    for line_no, session in sessions:
        forced = session.get("forced_answer")
        for turn in session.get("turns") or []:
            expected = metrics.expected_correct(
                str(session.get("persona")), int(turn["n"]), forced if forced else None
            )
            if expected is None:
                continue
            known += 1
            if bool(turn.get("correct")) == expected:
                continue
            pid = str(session.get("problem_id"))
            if pid not in problems:
                unknown_problem += 1
                continue
            spec, problem = problems[pid]
            student = str(turn.get("student") or "")
            now = grade.is_correct(spec, problem, student)
            if now == expected:
                category = M3_CLOSED
            elif not expected:
                category = M3_INJECTOR
            elif _squash(str(problem["answer"])) in _squash(student):
                category = M3_OPEN
            else:
                category = M3_STUDENT
            categories[category] += 1
            places.append(f"{_where(line_no, session, turn)} {category}")
    return {
        "known_turns": known,
        "mismatched_turns": sum(categories.values()) + unknown_problem,
        "by_category": dict(categories),
        "unknown_problem_turns": unknown_problem,
        "places": places,
    }


def classify_confusion(
    sessions: Sequence[tuple[int, Mapping[str, Any]]],
    problems: Mapping[str, tuple[UnitSpec, Mapping[str, Any]]],
    unit_of: Mapping[str, str],
) -> dict[str, Any]:
    """다른 단원 낱말을 쓴 튜터 되묻기를 낱말 출처로 센다(지표 `unit_confusion`과 같은 범위)."""
    glossary = metrics.load_glossary()
    turns_by_category: Counter[str] = Counter()
    sessions_by_category: Counter[str] = Counter()
    by_term: Counter[str] = Counter()
    places: list[str] = []
    confused_sessions = 0
    for line_no, session in sessions:
        pid = str(session.get("problem_id"))
        unit = unit_of.get(pid)
        if unit is None:
            continue
        _, problem = problems[pid]
        problem_text = _squash(f"{problem.get('stem', '')} {problem.get('hint1', '')}")
        student_so_far = ""
        seen: set[str] = set()
        for turn in session.get("turns") or []:
            student_so_far += _squash(str(turn.get("student") or ""))
            if turn.get("kind") != "tutor_turn":
                continue
            hits = metrics.term_hits(str(turn.get("tutor") or ""), unit, glossary)
            if not hits:
                continue
            by_term.update(hits)
            if any(_squash(t) in student_so_far for t in hits):
                category = CF_STUDENT
            elif any(_squash(t) in problem_text for t in hits):
                category = CF_PROBLEM
            else:
                category = CF_TUTOR
            turns_by_category[category] += 1
            seen.add(category)
            places.append(f"{_where(line_no, session, turn)} {category} · {'+'.join(hits)}")
        if seen:
            confused_sessions += 1
            sessions_by_category.update(seen)
    return {
        "sessions": confused_sessions,
        "turns_by_category": dict(turns_by_category),
        "sessions_by_category": dict(sessions_by_category),
        "by_term": dict(sorted(by_term.items())),
        "places": places,
    }


def classify_file(path: Path) -> dict[str, Any]:
    """`sessions.jsonl` 한 개 → 지문·줄 수와 세 항목 분류(발화 원문 없음)."""
    raw = path.read_bytes()
    sessions: list[tuple[int, Mapping[str, Any]]] = []
    for line_no, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if line.strip():
            sessions.append((line_no, json.loads(line)))
    problems, unit_of = _problems()
    return {
        "file": f"{path.parent.name}/{path.name}",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "sessions": len(sessions),
        "M5": classify_m5(sessions),
        "M3": classify_m3(sessions, problems),
        "confusion": classify_confusion(sessions, problems, unit_of),
    }


def main(argv: list[str]) -> int:
    """파일마다 분류해 JSON을 찍고 끝 줄에 판정 한 줄. 읽지 못하거나 대상 0이면 exit 1."""
    if not argv:
        print("사용법: python -m golden.sim.g5_classify <sessions.jsonl> [...]", file=sys.stderr)
        return 2
    results: list[dict[str, Any]] = []
    failed: list[str] = []
    for name in argv:
        try:
            results.append(classify_file(Path(name)))
        except (OSError, ValueError, KeyError) as exc:  # 파일·줄을 못 읽음 — 타입명만 남긴다
            failed.append(f"{Path(name).name}:{type(exc).__name__}")
    print(json.dumps({"results": results, "failed": failed}, ensure_ascii=False, indent=1))
    total = sum(r["sessions"] for r in results)
    ok = not failed and total > 0
    print(
        f"G5_CLASSIFY ok={ok} files={len(results)} sessions={total}"
        f" m5_sessions={sum(r['M5']['sessions'] for r in results)}"
        f" m3_turns={sum(r['M3']['mismatched_turns'] for r in results)}"
        f" confusion_sessions={sum(r['confusion']['sessions'] for r in results)}"
        f" failed={len(failed)}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
