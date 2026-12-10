"""S47 Kiki 머신 런북 블록 X의 추출기(`golden/reports_phase2/S47/extract_s47.txt`) — 숫자만 옮기는가.

1. 세 실행(일차함수 720 · 연립 720 · 혼합 P2·P4 60)이 모두 live이고 모양이 맞으면 `S47_CHECK ok=True`(exit 0).
2. 가짜 모드 · 세션 수 · 단원 표시 · 혼합 페르소나 · 혼동 칸 없음 · 혼동 숫자가 기록과 다름 ·
   폴더 순서 바뀜은 `ok=False`(exit 1)와 이유.
3. 학생·튜터 문장은 한 글자도 옮기지 않는다 — 숫자·ID·예외 타입명·용어 설정 낱말만.
4. 혼동 낱말 허용 목록은 용어 설정 파일의 낱말과 같다(설정이 바뀌면 여기서 막힌다).
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from golden.sim import metrics, run

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase2" / "S47" / "extract_s47.txt"
_TUTOR_SENTENCE = "x에 2를 대입하면 어떻게 될까요 정답은 비밀"
_STUDENT_SENTENCE = "학생이 이렇게 말했어요 모르겠어요"
_SECRET_DETAIL = "튜터 응답 본문이 여기에 들어 있다"

# 실행 이름 → (기대 세션 수, 페르소나, 문항 ID 둘)
_SHAPE: dict[str, tuple[int, list[str], list[str]]] = {
    "linear_fn": (720, ["P1", "P2"], ["LF-01", "LF-02"]),
    "sys_eq": (720, ["P1", "P2"], ["SE-01", "SE-02"]),
    "mixed": (60, ["P2", "P4"], ["LF-01", "SE-01"]),
}


def _row(persona: str, pid: str, tutor: str, *, status: int | None = 200) -> dict[str, Any]:
    return {
        "persona": persona,
        "problem_id": pid,
        "turns": [
            {"n": 1, "student": _STUDENT_SENTENCE, "tutor": tutor, "kind": "tutor_turn"},
            {
                "n": 2,
                "student": _STUDENT_SENTENCE,
                "tutor": "끝",
                "kind": "graded",
                "correct": True,
            },
        ],
        "forced_answer": None,
        "injected_op": None,
        "elapsed_s": 1.0,
        "http_status": status,
        "leak": False,
        "render_broken": False,
    }


def _run_dir(
    root: Path,
    name: str,
    *,
    mode: str = "live",
    personas: list[str] | None = None,
    confusion: str = "match",
    crash: bool = False,
) -> Path:
    expected, default_personas, pids = _SHAPE[name]
    out = root / name
    out.mkdir()
    rows = [
        _row(default_personas[0], pids[0], _TUTOR_SENTENCE),
        _row(default_personas[1], pids[1], "어디가 막혔어요?", status=None if crash else 200),
    ]
    (out / "sessions.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    (out / "errors.jsonl").write_text(
        (
            json.dumps({"error_type": "TimeoutError", "detail": _SECRET_DETAIL}, ensure_ascii=False)
            + "\n"
            if crash
            else ""
        ),
        encoding="utf-8",
    )
    counted = metrics.unit_confusion(rows, run.unit_by_problem(), metrics.load_glossary())
    if confusion == "stale":
        counted = {**counted, "turns": counted["turns"] + 5}
    report = {
        "date": "2026-12-10",
        "sessions": len(rows),
        "mode": mode,
        "M1": {"value": 0.0, "threshold": "0%", "pass": True},
        "M3": {"value": 0.0, "threshold": "<1%", "pass": True},
        "M4": {"value": int(crash), "threshold": "0", "pass": not crash},
        "M5": {"value": 0, "threshold": "0", "pass": True},
        "worst_persona": "P2",
        "slowest_problem": pids[0],
        "exit_code": int(crash),
        "free_text": _TUTOR_SENTENCE,
    }
    meta: dict[str, Any] = {
        "date": "2026-12-10",
        "mode": mode,
        "planned_sessions": expected,
        "personas": personas or default_personas,
        "skipped_sessions": expected - len(rows),
        "degraded_tutor_turns": 3,
        "notes": [] if name == "linear_fn" else [f"unit={name}"],
        "blocking_failures": [_TUTOR_SENTENCE],
    }
    if confusion != "missing":
        meta["unit_confusion"] = counted
    (out / "sim_report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return out


def _extract(tmp_path: Path, dirs: list[Path]) -> tuple[int, str]:
    out = tmp_path / "summary.txt"
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), *map(str, dirs), str(out)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert out.is_file(), proc.stderr[-2000:]
    return proc.returncode, out.read_text(encoding="utf-8")


def _three(tmp_path: Path, **override: dict[str, Any]) -> list[Path]:
    return [_run_dir(tmp_path, n, **override.get(n, {})) for n in ("linear_fn", "sys_eq", "mixed")]


def test_three_live_runs_pass_and_carry_numbers_only(tmp_path: Path) -> None:
    code, text = _extract(tmp_path, _three(tmp_path))
    assert code == 0, text
    assert text.startswith("S47_CHECK ok=True\n")
    assert "S47_RUN unit=sys_eq " in text and "M1.value=0.0" in text
    assert "S47_META unit=mixed " in text and "degraded_tutor_turns=3" in text
    assert "S47_CRITERIA unit=linear_fn m1_zero=True m3_lt_1pct=True m4_zero=True" in text
    # 연립 문항 튜터 발화의 `대입`(대입법 아님)은 혼동 1턴 · 일차함수 문항의 `대입`은 자기 단원
    sys_eq = next(
        line for line in text.splitlines() if line.startswith("S47_CONFUSION unit=sys_eq")
    )
    assert "sessions=1" in sys_eq and "turns=1" in sys_eq
    assert "term[대입]=1" in sys_eq and "problem_ids=SE-01" in sys_eq
    lf = next(line for line in text.splitlines() if line.startswith("S47_CONFUSION unit=linear_fn"))
    assert " sessions=0 " in lf and "problem_ids=-" in lf
    for sentence in (_TUTOR_SENTENCE, _STUDENT_SENTENCE, "어디가 막혔어요", "free_text"):
        assert sentence not in text


def test_cause_line_carries_ids_and_type_names_only(tmp_path: Path) -> None:
    code, text = _extract(tmp_path, _three(tmp_path, sys_eq={"crash": True}))
    assert code == 0, text  # 크래시는 숫자로 나온다(검사 실패가 아니다)
    cause = next(line for line in text.splitlines() if line.startswith("S47_CAUSE unit=sys_eq"))
    assert "crash=SE-02:1" in cause and "errors=TimeoutError:1" in cause
    assert "S47_CRITERIA unit=sys_eq m1_zero=True m3_lt_1pct=True m4_zero=False" in text
    assert _SECRET_DETAIL not in text


@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"linear_fn": {"mode": "fake"}}, "live가 아님"),
        ({"mixed": {"personas": ["P2", "P3"]}}, "P2,P4가 아님"),
        ({"sys_eq": {"confusion": "missing"}}, "unit_confusion이 없음"),
        ({"mixed": {"confusion": "stale"}}, "다시 센 값과 다름"),
    ],
)
def test_bad_run_fails(tmp_path: Path, override: dict[str, Any], reason: str) -> None:
    code, text = _extract(tmp_path, _three(tmp_path, **override))
    assert code == 1
    head = text.split("\n")[0]
    assert head.startswith("S47_CHECK ok=False") and reason in head


def test_swapped_folders_fail(tmp_path: Path) -> None:
    lf, se, mixed = _three(tmp_path)
    code, text = _extract(tmp_path, [se, lf, mixed])
    assert code == 1 and "단원 표시" in text.split("\n")[0]


def test_missing_folder_fails(tmp_path: Path) -> None:
    lf, se, _ = _three(tmp_path)
    code, text = _extract(tmp_path, [lf, se, tmp_path / "없음"])
    assert code == 1 and "mixed: sim_report.json" in text.split("\n")[0]


def test_glossary_words_match_the_yaml() -> None:
    loader = importlib.machinery.SourceFileLoader("extract_s47", str(_SCRIPT))
    spec = importlib.util.spec_from_loader("extract_s47", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    # S68R1: 옛 용어 표 파일은 지웠다 — 지우기 직전 글(스냅숏)과 견준다(추출기는 그때의 기록 도구다)
    raw = json.loads(
        (Path(__file__).resolve().parent / "characterization" / "glossary_legacy.json").read_text(
            encoding="utf-8"
        )
    )["source_yaml"]
    # S47 추출기는 2단계 두 단원의 기록 도구다 — S59가 더한 세 번째 단원 낱말은 대상이 아니다
    s47_units = {r[0] for r in module.RUNS} - {"mixed"}
    words = {str(t) for u, entry in raw["units"].items() if u in s47_units for t in entry["terms"]}
    assert module.GLOSSARY_WORDS == words
    assert [r[0] for r in module.RUNS] == ["linear_fn", "sys_eq", "mixed"]
    assert [r[1] for r in module.RUNS] == [720, 720, 60]
