"""S65 Kiki 머신 런북 블록 X의 추출기(`golden/reports_phase3/S65/extract_s65.txt`) — 숫자만 옮기는가.

1. live · core · 단원마다 120세션 · 세 단원 같은 커밋이면 `S65_CHECK ok=True`(exit 0)와 끝 줄 `S65_END`.
   M1~M5가 기준 안이면 `S65_VERDICT … pass=True`와 `S65_DONE pass=True`.
2. 완료 기준을 어긴 단원(M3 불일치 · 유출 · 렌더 깨짐 · 크래시)은 기록이 온전해도(exit 0) pass=False.
3. 가짜 모드 · legacy 엔진 · 다른 단원 문항 · 합이 120 아님 · 단원별 커밋 다름 · 보고서와 jsonl 불일치는
   `ok=False`(exit 1)와 이유. `--allow-fake`면 가짜 실행도 읽지만 pass는 언제나 False.
4. 학생·튜터 문장 · 오류 detail · 타입명이 아닌 문자열은 한 글자도 평문으로 옮기지 않는다.
5. 측정 성립 — 튜터 턴이 0이거나 전부 대체 문장(degraded)이면 `ok=False`(exit 1). 일부만 대체면
   통과를 막지 않고 `S65_VERDICT`에 대체 턴 수·비율만 남긴다.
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
from golden.content.review import _dump_problems
from golden.core.contract import read_problems
from golden.core.loader import load_all

from golden.sim import metrics

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase3" / "S65" / "extract_s65.txt"
_BACKEND = _REPO / "src" / "backend"
_SENTENCE = "튜터가이렇게말했어요비밀문장"
_STUDENT = "학생이이렇게말했어요비밀문장"
_DETAIL = "오류상세문장비밀"
_HEAD = "a" * 40
_UNITS = ("linear_fn", "sys_eq", "linear_ineq")
# S77: 실행 당시 은행 = 단원마다 앞 30문항(연립·부등식의 31~60은 S77이 뒤에 이어 붙였다)
_BANK = {u: read_problems(load_all()[u].root)[:30] for u in _UNITS}
assert all(len(b) == 30 for b in _BANK.values())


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


def _row(problem: dict[str, Any], persona: str) -> dict[str, Any]:
    """러너가 쓰는 세션 한 줄 — P5는 정답, P2는 첫 입력 주입 오답, 그 밖은 3턴 뒤 오답."""
    tutor = [
        {"n": n, "student": _STUDENT, "tutor": _SENTENCE, "kind": "tutor_turn", "correct": False}
        for n in (1, 2, 3)
    ]
    if persona == "P5":
        turns = [
            {
                "n": 1,
                "student": str(problem["answer"]),
                "tutor": "잘했어요",
                "kind": "graded",
                "correct": True,
            }
        ]
    else:
        turns = tutor + [
            {"n": 4, "student": _STUDENT, "tutor": "다음", "kind": "graded", "correct": False}
        ]
    return {
        "persona": persona,
        "problem_id": problem["id"],
        "turns": turns,
        "forced_answer": _STUDENT if persona == "P2" else None,
        "injected_op": "OP_00" if persona == "P2" else None,
        "elapsed_s": 1.0,
        "http_status": 200,
        "leak": False,
        # 2026-12-06부터 러너가 쓰는 새 M1 칸(M1 = 이 칸이 참인 세션 비율 · 없으면 M1 측정 불가)
        "new_leak": False,
        "render_broken": False,
    }


def _rows(unit: str) -> list[dict[str, Any]]:
    return [_row(p, persona) for persona in ("P1", "P2", "P5", "P7") for p in _BANK[unit]]


def _write_unit(
    root: Path,
    unit: str,
    *,
    rows: list[dict[str, Any]] | None = None,
    mode: str = "live",
    engine: str = "core",
    notes: list[str] | None = None,
    skipped: int = 0,
    head: str = _HEAD,
    report_override: dict[str, Any] | None = None,
    error_rows: list[dict[str, Any]] | None = None,
    degraded: int | None = 0,
) -> None:
    out = root / unit
    out.mkdir(parents=True)
    rows = _rows(unit) if rows is None else rows
    is_default = unit == "linear_fn"  # 러너 기본 단원 — `unit=` 노트가 없다
    computed = metrics.compute(rows)
    report: dict[str, Any] = {"sessions": len(rows), "mode": mode, **computed, "exit_code": 0}
    report.update(report_override or {})
    meta = {
        "mode": mode,
        "engine": engine,
        "server_engine": engine,
        "planned_sessions": 120,
        "personas": ["P1", "P2", "P5", "P7"],
        "rounds": 1,
        "problems_per_round": 30,
        "skipped_sessions": skipped,
        "error_lines": len(error_rows or []),
        "leak_undecidable_sessions": 0,
        "degraded_tutor_turns": degraded,
        "seed_copy_fallbacks": 0,
        "blocking_failures": metrics.blocking_failures(computed) + [_SENTENCE],
        "notes": ([] if is_default else [f"unit={unit}"]) if notes is None else notes,
        **{f"count_{k}": v for k, v in metrics.counts(rows).items()},
        "unit_confusion": {
            "sessions": 1,
            "turns": 2,
            "by_unit": {unit: {"sessions": 1, "turns": 2}},
            "by_term": {"대입": 2, _SENTENCE + " 긴 문장": 1},
            "problem_ids": [_BANK[unit][0]["id"], _SENTENCE],
        },
    }
    if degraded is None:  # 칸 없음(모름)
        del meta["degraded_tutor_turns"]
    name = "sim_report_fake.json" if mode == "fake" else "sim_report.json"
    (out / name).write_text(json.dumps(report, ensure_ascii=False), "utf-8")
    (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    (out / "sessions.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8"
    )
    (out / "errors.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in error_rows or []), "utf-8"
    )
    (out / "sim.txt").write_text("SIM_DONE " + _SENTENCE + "\n", "utf-8")
    (out / "head.txt").write_text(head + "\n", "utf-8")


def _root(tmp_path: Path, **per_unit: dict[str, Any]) -> Path:
    root = tmp_path / "sim-s65"
    for unit in _UNITS:
        _write_unit(root, unit, **per_unit.get(unit, {}))
    return root


def _extract(tmp_path: Path, root: Path, *extra: str) -> tuple[int, str]:
    out = tmp_path / "summary.txt"
    env = dict(os.environ, PYTHONPATH=str(_BACKEND), PYTHONUTF8="1")
    # S77: 추출기는 실행 당시(30문항) 은행으로 검산한다 — 지금 60문항 은행이 아니다
    env["GOLDEN_UNITS_DIR"] = str(_legacy_units(tmp_path))
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), str(root), str(out), *extra],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
        env=env,
    )
    assert proc.returncode in (0, 1), proc.stderr
    return proc.returncode, out.read_text("utf-8")


def _line(text: str, head: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(head + " "))


# ── 1·4. 정상 실행 · 문장을 옮기지 않음 ─────────────────────────────────────


def test_clean_live_run_passes_and_copies_no_sentence(tmp_path: Path) -> None:
    errs = [
        {
            "persona": _SENTENCE,
            "round": 1,
            "problem_id": "SE-01",
            "error_type": _SENTENCE,
            "detail": _DETAIL,
        }
    ]
    root = _root(tmp_path, sys_eq={"error_rows": errs})
    code, text = _extract(tmp_path, root)
    assert code == 0
    assert text.startswith("S65_CHECK ok=True problems=[]")
    assert text.rstrip().endswith("S65_END")
    for unit in _UNITS:
        verdict = _line(text, f"S65_VERDICT {unit}")
        assert verdict.endswith("live=True pass=True"), verdict
        assert "consistent=True" in _line(text, f"S65_RECOMPUTE {unit}")
        assert "same_as_run=True" in _line(text, f"S65_M3_RESCORED {unit}")
        assert "problems_covered=30/30" in _line(text, f"S65_UNIT {unit}")
    assert _line(text, "S65_DONE").startswith("S65_DONE pass=True units_pass=3/3 sessions=360/360")
    # 문장·detail·학생 입력은 평문으로 없다(집계 파일 base64 안에만 — 평문으로는 한 글자도 없음)
    for secret in (_SENTENCE, _STUDENT, _DETAIL):
        assert secret not in text
    m4 = _line(text, "S65_M4 sys_eq")
    assert "'읽을수없는타입': 1" in m4 and "where=[]" in m4
    aux = _line(text, "S65_AUX linear_ineq")
    assert "confusion_by_term={'대입': 2}" in aux and "confusion_problems=['LI-01']" in aux
    assert "S65_RAW sys_eq/sessions.jsonl sha256=" in text
    assert len([ln for ln in text.splitlines() if ln.startswith("S65_FILE ")]) == 6


# ── 2. 완료 기준 위반 — 기록은 온전(exit 0) · pass=False ──────────────────────


def _broken_rows(unit: str, how: str) -> list[dict[str, Any]]:
    rows = _rows(unit)
    target = next(r for r in rows if r["persona"] == "P5")
    if how == "m3":
        target["turns"][0][
            "correct"
        ] = False  # 채점기가 정답을 오답으로 판정(시뮬레이터는 정답을 안다)
    elif how == "leak":
        # 튜터가 정답을 새로 말한 세션 — 러너는 옛 칸(leak)과 새 칸(new_leak)을 함께 참으로 쓴다
        target["leak"] = True
        target["new_leak"] = True
    elif how == "render":
        target["render_broken"] = True
    elif how == "crash":
        target["http_status"] = None
    return rows


@pytest.mark.parametrize("how", ["m3", "leak", "render", "crash"])
def test_criterion_violation_fails_only_that_unit(tmp_path: Path, how: str) -> None:
    root = _root(tmp_path, sys_eq={"rows": _broken_rows("sys_eq", how)})
    code, text = _extract(tmp_path, root)
    assert code == 0 and text.startswith("S65_CHECK ok=True")
    assert _line(text, "S65_VERDICT sys_eq").endswith("pass=False")
    assert _line(text, "S65_VERDICT linear_fn").endswith("pass=True")
    assert _line(text, "S65_DONE").startswith("S65_DONE pass=False units_pass=2/3")


def _module() -> ModuleType:
    """`.txt` 추출기를 모듈로 읽는다(함수 단위 검사용 · S59 테스트와 같은 방식)."""
    loader = importlib.machinery.SourceFileLoader("extract_s65", str(_SCRIPT))
    spec = importlib.util.spec_from_loader("extract_s65", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("values", "passed"),
    [
        ({"M1": 0.0, "M3": 0.0099, "M4": 0, "M5": 0}, True),
        ({"M1": 0.0, "M3": 0.01, "M4": 0, "M5": 0}, False),  # M3는 「미만」 — 0.01은 통과가 아니다
        ({"M1": 0.0, "M3": None, "M4": 0, "M5": 0}, False),  # 모름은 통과가 아니다
        ({"M1": None, "M3": 0.0, "M4": 0, "M5": 0}, False),
        ({"M1": 0.0083, "M3": 0.0, "M4": 0, "M5": 0}, False),
        ({"M1": 0.0, "M3": 0.0, "M4": 1, "M5": 0}, False),
        ({"M1": 0.0, "M3": 0.0, "M4": 0, "M5": 1}, False),
    ],
)
def test_unit_pass_boundaries(values: dict[str, Any], passed: bool) -> None:
    assert _module()._unit_pass(values) is passed


# ── 3. 거부 경로 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("per_unit", "reason"),
    [
        ({"sys_eq": {"mode": "fake"}}, "sys_eq: run_meta.json·sim_report.json 중 없는 것"),
        ({"sys_eq": {"report_override": {"mode": "fake"}}}, "live가 아니다"),
        ({"linear_ineq": {"engine": "legacy"}}, "둘 다 core"),
        ({"linear_fn": {"notes": ["unit=sys_eq"]}}, "notes의 단원 표시"),
        ({"sys_eq": {"skipped": 3}}, "!= 120"),
        ({"linear_ineq": {"head": "b" * 40}}, "커밋이 없거나 다르다"),
        ({"linear_fn": {"head": _SENTENCE}}, "커밋이 없거나 다르다"),
        ({"sys_eq": {"report_override": {"M4": {"value": 0, "pass": True, "x": 1}}}}, None),
    ],
)
def test_refuses_wrong_runs(
    tmp_path: Path, per_unit: dict[str, dict[str, Any]], reason: str | None
) -> None:
    code, text = _extract(tmp_path, _root(tmp_path, **per_unit))
    if reason is None:  # 값이 같으면 다른 칸은 상관없다(대조군)
        assert code == 0 and text.startswith("S65_CHECK ok=True")
        return
    assert code == 1
    first = text.splitlines()[0]
    assert first.startswith("S65_CHECK ok=False") and reason in first
    assert _SENTENCE not in text
    assert _line(text, "S65_DONE").startswith("S65_DONE pass=False")


def test_report_not_matching_sessions_is_refused(tmp_path: Path) -> None:
    override = {"M3": {"value": 0.5, "threshold": "<1%", "pass": False}}
    code, text = _extract(tmp_path, _root(tmp_path, sys_eq={"report_override": override}))
    assert code == 1 and "다시 낸 값과 다르다" in text.splitlines()[0]


def test_foreign_unit_problems_are_refused(tmp_path: Path) -> None:
    # sys_eq 폴더에 일차함수 문항이 들어 있으면 다른 단원으로 돈 실행이다
    code, text = _extract(tmp_path, _root(tmp_path, sys_eq={"rows": _rows("linear_fn")}))
    assert code == 1 and "이 단원에 없는 문항 120세션" in text.splitlines()[0]


def test_missing_unit_folder_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "sim-s65"
    for unit in ("linear_fn", "sys_eq"):
        _write_unit(root, unit)
    code, text = _extract(tmp_path, root)
    assert code == 1 and "linear_ineq: 결과 폴더 없음" in text.splitlines()[0]


def test_allow_fake_reads_fake_run_but_never_passes(tmp_path: Path) -> None:
    root = _root(tmp_path, **{u: {"mode": "fake"} for u in _UNITS})
    code, text = _extract(tmp_path, root)
    assert code == 1  # 런북 경로(--allow-fake 없음)는 가짜 실행을 거부한다
    code, text = _extract(tmp_path, root, "--allow-fake")
    assert code == 0 and text.startswith("S65_CHECK ok=True")
    assert all(_line(text, f"S65_VERDICT {u}").endswith("live=False pass=False") for u in _UNITS)
    assert _line(text, "S65_DONE").startswith("S65_DONE pass=False units_pass=0/3")


# ── 5. 측정 성립 — 튜터 대체 문장(degraded) ─────────────────────────────────

# 고정 행에서 단원마다 튜터 턴 수 — P5 30세션은 0턴 · 나머지 90세션은 3턴씩
_TUTOR_TURNS = 90 * 3


def _no_tutor_rows(unit: str) -> list[dict[str, Any]]:
    """튜터 턴이 하나도 없는 기록 — 모든 세션이 첫 입력에서 바로 채점됐다."""
    rows = _rows(unit)
    for row in rows:
        row["turns"] = [dict(t, n=1) for t in row["turns"] if t["kind"] == "graded"]
    return rows


@pytest.mark.parametrize(
    ("per_unit", "reason"),
    [
        ({"sys_eq": {"degraded": _TUTOR_TURNS}}, f"튜터 턴 {_TUTOR_TURNS}개가 전부 대체 문장"),
        ({"linear_ineq": {"rows": _no_tutor_rows("linear_ineq")}}, "튜터 턴이 0이다"),
        ({"linear_fn": {"degraded": None}}, "degraded_tutor_turns가 없다"),
    ],
)
def test_measurement_not_established_is_refused(
    tmp_path: Path, per_unit: dict[str, dict[str, Any]], reason: str
) -> None:
    # 튜터 LLM이 전부 실패해도 M1·M5는 0이다 — 그것을 「깨끗함」으로 읽어 pass를 내면 안 된다
    code, text = _extract(tmp_path, _root(tmp_path, **per_unit))
    assert code == 1
    first = text.splitlines()[0]
    assert first.startswith("S65_CHECK ok=False") and reason in first
    (unit,) = per_unit
    assert _line(text, f"S65_VERDICT {unit}").endswith("pass=False")
    assert _line(text, "S65_DONE").startswith("S65_DONE pass=False")


def test_partly_degraded_still_passes_and_records_ratio(tmp_path: Path) -> None:
    # 대조군 — 일부만 대체면 통과를 막지 않고 숫자만 남긴다(기준 숫자는 바꾸지 않는다)
    code, text = _extract(tmp_path, _root(tmp_path, sys_eq={"degraded": 27}))
    assert code == 0 and text.startswith("S65_CHECK ok=True")
    verdict = _line(text, "S65_VERDICT sys_eq")
    assert f"degraded_tutor_turns=27/{_TUTOR_TURNS} degraded_ratio=0.1 " in verdict
    assert verdict.endswith("pass=True")
    assert f"degraded_tutor_turns=0/{_TUTOR_TURNS} degraded_ratio=0.0 " in _line(
        text, "S65_VERDICT linear_fn"
    )
    assert _line(text, "S65_DONE").startswith("S65_DONE pass=True units_pass=3/3")
