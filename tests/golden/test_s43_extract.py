"""S43 Kiki 머신 런북 블록 X의 추출기(`golden/reports_phase2/S43/extract_s43.txt`) — 숫자만 옮기는가.

1. 두 단원 모두 live · 120세션 · 단원 표시가 맞으면 `S43_CHECK ok=True`(exit 0).
2. 가짜 모드·세션 수 부족·단원 표시 어긋남은 `ok=False`(exit 1)와 이유.
3. 학생·튜터 문장처럼 보이는 문자열 값은 한 글자도 옮기지 않는다(ID·모드·날짜만).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = (
    Path(__file__).resolve().parents[2] / "golden" / "reports_phase2" / "S43" / "extract_s43.txt"
)
_SENTENCE = "튜터가 이렇게 말했어요 정답은 비밀"


def _run_dir(root: Path, unit: str, *, mode: str = "live", sessions: int = 120) -> Path:
    out = root / unit
    out.mkdir()
    report = {
        "date": "2026-12-03",
        "sessions": sessions,
        "mode": mode,
        "M1": {"value": 0.0, "threshold": "0%", "pass": True},
        "M4": {"value": 0, "threshold": "0", "pass": True},
        "worst_persona": "P3",
        "slowest_problem": "SE-11" if unit == "sys_eq" else "LF-12",
        "exit_code": 0,
        "free_text": _SENTENCE,
    }
    meta = {
        "date": "2026-12-03",
        "mode": mode,
        "skipped_sessions": 0,
        "degraded_tutor_turns": 2,
        "notes": ["unit=sys_eq"] if unit == "sys_eq" else [],
        "personas": ["P1", "P2"],
        "blocking_failures": [_SENTENCE],
    }
    (out / "sim_report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return out


def _extract(tmp_path: Path, lf: Path, se: Path) -> tuple[int, str]:
    out = tmp_path / "summary.txt"
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), str(lf), str(se), str(out)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    return proc.returncode, out.read_text(encoding="utf-8")


def test_two_live_runs_pass_and_carry_numbers_only(tmp_path: Path) -> None:
    code, text = _extract(tmp_path, _run_dir(tmp_path, "linear_fn"), _run_dir(tmp_path, "sys_eq"))
    assert code == 0
    assert text.startswith("S43_CHECK ok=True\n")
    assert "S43_RUN unit=sys_eq " in text and "M1.value=0.0" in text
    assert "slowest_problem=SE-11" in text and "degraded_tutor_turns=2" in text
    assert _SENTENCE not in text and "free_text" not in text


@pytest.mark.parametrize(
    ("kwargs", "unit", "reason"),
    [
        ({"mode": "fake"}, "sys_eq", "live가 아님"),
        ({"sessions": 100}, "linear_fn", "기대 120"),
    ],
)
def test_bad_run_fails(tmp_path: Path, kwargs: dict[str, object], unit: str, reason: str) -> None:
    dirs = {u: _run_dir(tmp_path, u, **(kwargs if u == unit else {})) for u in ("linear_fn", "sys_eq")}  # type: ignore[arg-type]
    code, text = _extract(tmp_path, dirs["linear_fn"], dirs["sys_eq"])
    assert code == 1
    assert text.startswith("S43_CHECK ok=False") and reason in text.split("\n")[0]


def test_swapped_folders_fail(tmp_path: Path) -> None:
    """두 폴더를 바꿔 넘기면 단원 표시가 맞지 않아 실패한다."""
    lf = _run_dir(tmp_path, "linear_fn")
    se = _run_dir(tmp_path, "sys_eq")
    code, text = _extract(tmp_path, se, lf)
    assert code == 1 and "단원 표시" in text.split("\n")[0]
