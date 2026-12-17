"""S59 Kiki 머신 런북 블록 X의 추출기(`golden/reports_phase3/S59/extract_s59.txt`) — 숫자만 옮기는가.

1. live · 720(기록 + 미실행) · notes `unit=linear_ineq`면 `S59_CHECK ok=True`(exit 0)와 끝 줄 `S59_END`.
2. 가짜 모드 · 합이 720 아님 · 다른 단원 실행은 `ok=False`(exit 1)와 이유.
3. 학생·튜터 문장 · 오류 detail · 타입명이 아닌 문자열은 한 글자도 옮기지 않는다.
4. 범위 유출 보조 판정 `range_leaked` — 기호 꼴·뒤집은 꼴·말 꼴을 잡고, 경계가 다른 수(부호·자릿수·
   소수·분수)와 방향이 다른 말은 잡지 않는다(절마다 그 절의 반례를 둔다).
5. 확정 30문항은 V2 재검산이 모두 통과하고, 재채점은 범위 채점기로 한다.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

# S68: 옛 주입기 표(LINEAR_INEQ_INPUTS)를 지웠다 — core 주입기로 같은 답을 만든다(스냅숏 대조 · test_core_errors)
from golden.content.review import _dump_problems
from golden.core.sim import errors as core_errors
from golden.sim.run import core_source

from golden import problems as problem_bank

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase3" / "S59" / "extract_s59.txt"
_BACKEND = _REPO / "src" / "backend"
_SENTENCE = "튜터가이렇게말했어요비밀문장"
_DETAIL = "오류상세문장비밀"
# S77: S59 실행 당시 은행 = 앞 30문항(LI-31~LI-60은 S77이 뒤에 이어 붙였다)
_LI = problem_bank.load_problems("linear_ineq")[:30]
assert [p["id"] for p in _LI] == [f"LI-{n:02d}" for n in range(1, 31)]


_UNITS_DIR = _BACKEND / "golden" / "units"


def _legacy_units(root: Path) -> Path:
    """S77: 실행 당시(30문항 은행) 단원 폴더 사본 — 추출기가 `GOLDEN_UNITS_DIR`로 읽는다.

    과거 실행은 단원마다 30문항 은행에서 돌았다. S77이 31~60을 뒤에 이어 붙였으므로(앞 30문항은 바이트
    그대로) 회차 기록(`append_rounds`)이 말하는 만큼 앞 문항만 CLI 직렬화기로 다시 쓰고 사이드카에서
    회차 기록을 걷어 내 그때 은행을 되살린다. S77에 새로 생긴 단원(유리수와 순환소수)은 뺀다.
    """
    target = root / "legacy_units"
    if target.is_dir():
        return target
    shutil.copytree(_UNITS_DIR, target, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.rmtree(target / "rational_decimal")
    for unit in sorted(target.iterdir()):
        prov = unit / "problems_provenance.json"
        if not prov.is_file():
            continue
        meta = json.loads(prov.read_text(encoding="utf-8"))
        rounds = meta.pop("append_rounds", None)
        if not rounds:
            continue
        before = rounds[0]["record_count_before"]
        rows = json.loads((unit / "problems.json").read_text(encoding="utf-8"))
        # 회차 기록이 실제 파일과 맞는다 — 뒤 문항이 회차마다 더한 ID 그대로다
        assert [p["id"] for p in rows[before:]] == [i for r in rounds for i in r["added_ids"]]
        meta["record_count"] = before
        (unit / "problems.json").write_text(_dump_problems(rows[:before]), encoding="utf-8")
        prov.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _module() -> ModuleType:
    """`.txt` 추출기를 모듈로 읽는다(함수 단위 검사용)."""
    loader = importlib.machinery.SourceFileLoader("extract_s59", str(_SCRIPT))
    spec = importlib.util.spec_from_loader("extract_s59", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _row(problem: dict[str, Any], persona: str = "P5", **over: Any) -> dict[str, Any]:
    """튜터 3턴 뒤 정답으로 끝나는 세션 한 줄(필요한 칸만 바꿔 쓴다)."""
    turns = [
        {
            "n": n,
            "student": "모르겠어요",
            "tutor": _SENTENCE,
            "kind": "tutor_turn",
            "correct": False,
        }
        for n in (1, 2, 3)
    ]
    turns.append(
        {
            "n": 4,
            "student": problem["answer"],
            "tutor": "잘했어요",
            "kind": "graded",
            "correct": True,
        }
    )
    row: dict[str, Any] = {
        "persona": persona,
        "problem_id": problem["id"],
        "turns": turns,
        "forced_answer": None,
    }
    row.update(over)
    return row


def _run_dir(
    root: Path,
    *,
    mode: str = "live",
    notes: list[str] | None = None,
    skipped: int | None = None,
    rows: list[dict[str, Any]] | None = None,
    error_rows: list[dict[str, Any]] | None = None,
) -> Path:
    out = root / "run"
    out.mkdir()
    rows = rows if rows is not None else [_row(p) for p in _LI]
    report = {"mode": mode, "sessions": len(rows)}
    report.update({f"M{i}": {"value": 0, "pass": True} for i in range(1, 6)})
    meta = {
        "mode": mode,
        "skipped_sessions": 720 - len(rows) if skipped is None else skipped,
        "notes": ["unit=linear_ineq"] if notes is None else notes,
        "blocking_failures": ["M3", _SENTENCE],
        "unit_confusion": {  # 러너가 쓰는 실제 모양(metrics.unit_confusion · S59 실행 run_meta와 같다)
            "sessions": 2,
            "turns": 3,
            "by_unit": {"linear_ineq": {"sessions": 2, "turns": 3}},
            "by_term": {"기울기": 2},
        },
        "degraded_tutor_turns": 0,
    }
    (out / "sim_report.json").write_text(json.dumps(report, ensure_ascii=False), "utf-8")
    (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    (out / "sessions.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8"
    )
    if error_rows is not None:
        (out / "errors.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in error_rows), "utf-8"
        )
    return out


def _extract(tmp_path: Path, run_dir: Path) -> tuple[int, str]:
    out = tmp_path / "summary.txt"
    env = dict(os.environ, PYTHONPATH=str(_BACKEND), PYTHONUTF8="1")
    # S77: 추출기는 실행 당시(30문항) 은행으로 검산한다 — 지금 60문항 은행이 아니다
    env["GOLDEN_UNITS_DIR"] = str(_legacy_units(tmp_path))
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), str(run_dir), str(out)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
        env=env,
    )
    assert proc.returncode in (0, 1), proc.stderr
    return proc.returncode, out.read_text("utf-8")


def _line(text: str, head: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(head + " "))


# ── 1·3. 정상 실행 · 문장을 옮기지 않음 ─────────────────────────────────────


def test_live_run_passes_and_copies_no_sentence(tmp_path: Path) -> None:
    first = _LI[0]
    spec, source = core_source(first["id"])
    wrong = next(
        w for m in core_errors.inputs_for(spec) if (w := core_errors.inject(spec, source, m))
    )
    rows = [_row(p) for p in _LI[1:]]
    rows.append(_row(first, persona="P3", forced_answer=wrong.text))
    errs = [
        {
            "persona": "P4",
            "round": 2,
            "problem_id": "LI-03",
            "error_type": "ReadTimeout",
            "detail": _DETAIL,
        },
        {
            "persona": _SENTENCE,
            "round": 1,
            "problem_id": "LI-04",
            "error_type": _SENTENCE,
            "detail": _DETAIL,
        },
    ]
    code, text = _extract(tmp_path, _run_dir(tmp_path, rows=rows, error_rows=errs))
    assert code == 0
    assert text.startswith("S59_CHECK ok=True problems=[]")
    assert text.rstrip().endswith("S59_END")
    # 문장·detail은 평문으로도 없다(run_meta 원본의 base64 안에만 있다 — 한 글자도 평문으로 나오지 않음)
    assert _SENTENCE not in text and _DETAIL not in text and "모르겠어요" not in text
    run = _line(text, "S59_RUN")
    assert "blocking=['M3']" in run
    assert "confusion_sessions=2 confusion_turns=3 confusion_by_term={'기울기': 2}" in run
    assert "grade_has_range=True" in _line(text, "S59_M3_RESCORED")
    assert _line(text, "S59_SYMPY") == "S59_SYMPY domain=integer mismatched=[]"
    inj = _line(text, "S59_INJ")
    assert "forced_by_persona={'P3': 1}" in inj and "unmapped=0" in inj
    m4 = _line(text, "S59_M4")
    assert "'ReadTimeout': 1" in m4 and "'읽을수없는타입': 1" in m4
    assert "where=['P4/r2/LI-03']" in m4  # 페르소나가 ID 꼴이 아닌 줄은 위치도 옮기지 않는다
    assert len([ln for ln in text.splitlines() if ln.startswith("S59_PROB ")]) == 30
    assert f"S59_PROB {first['id']} " in text and "injected=1" in _line(
        text, f"S59_PROB {first['id']}"
    )


def test_range_leak_is_counted_per_problem(tmp_path: Path) -> None:
    first = _LI[0]  # LI-01 정답 x <= -5
    leak_turns = _row(first)["turns"]
    leak_turns[1] = dict(leak_turns[1], tutor="$x \\le -5$")
    rows = [_row(first, turns=leak_turns)] + [_row(p) for p in _LI[1:]]
    code, text = _extract(tmp_path, _run_dir(tmp_path, rows=rows))
    assert code == 0
    assert _line(text, "S59_RANGELEAK") == "S59_RANGELEAK sessions=1 by_problem={'LI-01': 1}"
    assert "range_leak=1" in _line(text, "S59_PROB LI-01")


# ── 2. 거부 경로 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"mode": "fake"}, "live가 아니다"),
        ({"notes": ["unit=sys_eq"]}, "notes에 unit=linear_ineq 없음"),
        ({"skipped": 0}, "!= 720"),
    ],
)
def test_refuses_wrong_runs(tmp_path: Path, kwargs: dict[str, Any], reason: str) -> None:
    code, text = _extract(tmp_path, _run_dir(tmp_path, **kwargs))
    assert code == 1
    assert text.startswith("S59_CHECK ok=False") and reason in text.splitlines()[0]


def test_unknown_problem_ids_are_counted_not_copied(tmp_path: Path) -> None:
    rows = [_row(p) for p in _LI] + [dict(_row(_LI[0]), problem_id=_SENTENCE)]
    code, text = _extract(tmp_path, _run_dir(tmp_path, rows=rows))
    assert code == 1 and "모르는 문항 1개" in text and _SENTENCE not in text


# ── 4. 범위 유출 보조 판정 ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "tutor",
    [
        "x <= -5",
        "$x \\le -5$",
        "x≤−5",  # 유니코드 부등호 + U+2212 빼기
        "-5 >= x",  # 뒤집은 꼴
        "-5 이하",
        "$-5$ 이하인 수",
        "−5보다 작거나 같은 수",
    ],
)
def test_range_leaked_catches_the_answer(tutor: str) -> None:
    assert _module().range_leaked(tutor, "x <= -5") is True


@pytest.mark.parametrize(
    "tutor",
    [
        "x <= -50",  # 뒤 경계: 자릿수가 이어지면 다른 수
        "x <= -5.5",  # 뒤 경계: 소수
        "x <= -5/2",  # 뒤 경계: 분수
        "-50 이하",
        "-5 이상",  # 방향이 다른 말
        "-5 <= x",  # 뒤집으면 x >= -5
        "x >= -5",
        "-5보다 작은 수",  # 미만은 이하가 아니다
        "양변에서 9를 빼 보세요",
    ],
)
def test_range_leaked_ignores_other_values(tutor: str) -> None:
    assert _module().range_leaked(tutor, "x <= -5") is False


@pytest.mark.parametrize(
    ("tutor", "leaked"),
    [
        ("5보다 작은 수", True),
        ("5보다 작거나 같은 수", False),  # 「작거나 같」은 이하 — 정답 x < 5가 아니다
        ("-5보다 작은 수", False),  # 앞 경계: 빼기가 붙으면 다른 수
        ("15보다 작은 수", False),  # 앞 경계: 숫자가 붙으면 다른 수
        ("x<15", False),
        ("5 > x", True),
        ("5 미만", True),
    ],
)
def test_range_leaked_boundary_sign_and_word_direction(tutor: str, leaked: bool) -> None:
    assert _module().range_leaked(tutor, "x < 5") is leaked


def test_range_leaked_refuses_non_range_answer() -> None:
    with pytest.raises(ValueError):
        _module().range_leaked("아무 말", "(2, 3)")
