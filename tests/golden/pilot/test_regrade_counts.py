"""S87 — 하루치 기록 재채점 도구: 건수만 내고, 읽지 못하면 0건 통과로 보이지 않는다."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from golden.pilot.ops import regrade_counts


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    # 도구가 로그를 끄므로(학생 글이 섞이지 않게) 뒤의 시험을 위해 되돌린다
    yield
    logging.disable(logging.NOTSET)


def _row(persona: str, *turns: tuple[str, str, bool]) -> dict[str, Any]:
    return {
        "persona": persona,
        "problem_id": "SE-01",  # 정답 (2, 3)
        "turns": [{"student": s, "kind": k, "correct": c} for s, k, c in turns],
    }


def _write(path: Path, rows: list[dict[str, Any]]) -> str:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    return str(path)


def test_counts_only_the_tail_problem(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = _write(
        tmp_path / "sessions.jsonl",
        [
            _row("P2", ("(2, 3) 맞아요?", "tutor_turn", False), ("(9, 9)", "graded", False)),
            _row("P3", ("(3, 2) 맞아요?", "graded", False)),
            _row("P4", ("(2, 3)", "graded", True)),
            _row("P5", ("(2, 3) 맞아요?", "tutor_turn", False)),  # 판정까지 가지 않음 — 세지 않는다
        ],
    )
    assert regrade_counts.main([log]) == 0
    out = capsys.readouterr().out
    assert "unit=sys_eq persona=P2 wrong=1 now_right=1" in out
    assert "unit=sys_eq persona=P3 wrong=1 now_right=0" in out
    assert "REGRADE graded=3 wrong=2 now_right=1 right_to_wrong=0" in out
    assert "맞아요" not in out and "(2, 3)" not in out  # 학생 글·정답은 화면에 나오지 않는다


@pytest.mark.parametrize("text", [None, "", "{깨진 줄", '{"turns": 1}'])
def test_unreadable_log_is_not_a_pass(
    text: str | None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = tmp_path / "sessions.jsonl"
    if text is not None:
        log.write_text(text, "utf-8")
    assert regrade_counts.main([str(log)]) == 2
    assert "깨진" not in capsys.readouterr().out
