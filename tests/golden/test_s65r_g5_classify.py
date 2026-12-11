"""S65R(G5) — 원 기록 분류 도구 `golden.sim.g5_classify`를 합성 기록으로 시험한다.

원 기록은 Kiki 머신에만 있어 여기서는 범주마다 한 줄씩 만든 합성 `sessions.jsonl`로 본다.
가장 중요한 성질: 출력에 학생·튜터 **발화 원문이 하나도 없다**(표지 문자열로 확인).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from golden.core import loader
from golden.core.contract import read_problems

from golden.sim import g5_classify as g5

_MARK = "비밀표지XYZ"  # 발화에만 넣는 표지 — 출력에 나오면 원문이 샌 것이다


def _first(unit: str) -> dict[str, Any]:
    return dict(read_problems(loader.load_all()[unit].root)[0])


def _session(persona: str, pid: str, turns: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    row = {"persona": persona, "problem_id": pid, "turns": turns, "forced_answer": None}
    row.update(extra)
    return row


def _write(tmp_path: Path, rows: list[dict[str, Any]]) -> Path:
    path = tmp_path / "run" / "sessions.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", "utf-8")
    return path


def test_categories_and_no_utterance_in_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    se = _first("sys_eq")
    stem = f"{se.get('stem', '')}{se.get('hint1', '')}"
    assert "기울기" not in stem  # 「튜터 스스로」 범주가 문항 본문 때문에 갈리지 않는다
    t = lambda n, kind, student, tutor, correct=False: {  # noqa: E731
        "n": n,
        "kind": kind,
        "student": f"{student} {_MARK}" if student else student,
        "tutor": tutor,
        "correct": correct,
    }
    rows = [
        # M5 셋: 지수 표기 · 판정 피드백 · 그 밖
        _session("P1", se["id"], [t(1, "tutor_turn", "", f"$x^2 {_MARK}")], render_broken=True),
        _session("P1", se["id"], [t(1, "graded", "", f"`x` {_MARK}")], render_broken=True),
        _session("P1", se["id"], [t(1, "tutor_turn", "", f"$abc {_MARK}")], render_broken=True),
        # M3 넷: 정답 페르소나 P5(기대 True) · 주입 P3(기대 False)
        _session("P5", se["id"], [{**t(1, "graded", "", "피드백"), "student": se["answer"]}]),
        _session(
            "P3",
            se["id"],
            [{**t(1, "graded", "", "피드백", True), "student": se["answer"]}],
            forced_answer=se["answer"],
        ),
        _session("P5", se["id"], [t(1, "graded", "모르겠어요", "피드백")]),
        _session("P5", se["id"], [{**t(1, "graded", "", "피드백"), "student": se["answer"] * 2}]),
        # 단원 혼동 둘: 학생이 먼저 씀 · 튜터 스스로
        _session(
            "P1", se["id"], [t(1, "tutor_turn", "기울기가 뭐예요", f"기울기를 볼까요 {_MARK}")]
        ),
        _session("P1", se["id"], [t(1, "tutor_turn", "몰라요", f"기울기를 생각해 봐요 {_MARK}")]),
    ]
    path = _write(tmp_path, rows)
    assert g5.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert _MARK not in out and "모르겠어요" not in out and "기울기가 뭐예요" not in out
    result = json.loads(out[: out.rindex("\nG5_CLASSIFY")])["results"][0]
    assert result["sessions"] == len(rows) and result["file"] == "run/sessions.jsonl"
    assert result["M5"]["sessions"] == 3
    assert result["M5"]["turns_by_category"] == {
        g5.M5_POWER_DIV: 1,
        g5.M5_FEEDBACK: 1,
        g5.M5_OTHER: 1,
    }
    assert result["M3"]["by_category"] == {
        g5.M3_CLOSED: 1,
        g5.M3_INJECTOR: 1,
        g5.M3_STUDENT: 1,
        g5.M3_OPEN: 1,
    }
    assert result["confusion"]["sessions"] == 2
    assert result["confusion"]["turns_by_category"] == {g5.CF_STUDENT: 1, g5.CF_TUTOR: 1}
    assert result["confusion"]["by_term"] == {"기울기": 2}
    assert "G5_CLASSIFY ok=True files=1 sessions=9 m5_sessions=3 m3_turns=4" in out


def test_unreadable_or_empty_is_not_a_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert g5.main([str(tmp_path / "없음.jsonl")]) == 1
    assert "ok=False" in capsys.readouterr().out
    empty = tmp_path / "e" / "sessions.jsonl"
    empty.parent.mkdir()
    empty.write_text("", encoding="utf-8")
    assert g5.main([str(empty)]) == 1  # 대상 0 = 공허한 통과 아님
    assert g5.main([]) == 2
