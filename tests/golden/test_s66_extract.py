"""S66 Kiki 머신 런북 블록 X의 추출기(`golden/reports_phase3/S66/extract_s66.txt`) — 두 엔진 비교.

1. live · 엔진 둘 × 단원 셋 · 실행마다 720세션 · 같은 계획 · 여섯 실행 같은 커밋이면
   `S66_CHECK ok=True`(exit 0)와 끝 줄 `S66_END`. 차이가 기준 안이면 `S66_DIFF … pass=True`와
   `S66_GATE pass=True`.
2. 전환 기준(M1 차이 0 · |M3 차이| ≤ 0.005 · |M2 차이| ≤ 0.2 · None은 통과 아님)을 넘으면
   기록이 온전해도(exit 0) pass=False — 경계는 정확한 분수로 잰다.
3. 계획 다름 · engine 칸 틀림 · 커밋 다름 · 720 아님 · new_leak 칸 없음은 `ok=False`(exit 1).
   「같은 계획」은 (회차, 페르소나) 묶음마다 같거나 크래시로 잘린 앞부분이면 참이다(2026-12-07
   Kiki 결정 — 1회차 추출이 시간 초과 크래시 자리 차이만으로 거부됐다). 판정은 실행 전체와
   두 엔진이 모두 돌린 세션의 짝 둘 다 기준 안이어야 통과다.
   `--allow-fake`면 가짜 실행도 읽지만 pass는 언제나 False. 인자가 틀리면 exit 2.
4. 학생·튜터 문장 · 오류 detail은 한 글자도 평문으로 옮기지 않는다.
"""

from __future__ import annotations

import base64
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from golden.content.review import _dump_problems
from golden.core.contract import read_problems
from golden.core.loader import load_all

from golden.sim import metrics, student

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase3" / "S66" / "extract_s66.txt"
_BACKEND = _REPO / "src" / "backend"
_SENTENCE = "튜터가이렇게말했어요비밀문장"
_STUDENT = "학생이이렇게말했어요비밀문장"
_DETAIL = "오류상세문장비밀"
_HEAD = "a" * 40
_ENGINES = ("legacy", "core")
_UNITS = ("linear_fn", "sys_eq", "linear_ineq")
_PERSONAS = list(student.PERSONAS)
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


def _tutor(n: int) -> dict[str, Any]:
    return {"n": n, "student": _STUDENT, "tutor": _SENTENCE, "kind": "tutor_turn", "correct": False}


def _row(problem: dict[str, Any], persona: str) -> dict[str, Any]:
    """러너가 쓰는 세션 한 줄(회차 칸 없음 — 러너와 같다).

    P5는 첫 입력 정답(튜터 0턴) · P4는 튜터 2턴 뒤 정답 · P2는 첫 입력 주입 오답 뒤 3턴 오답 ·
    그 밖은 3턴 뒤 오답. → M1 0 · M2 1.0(P5 0턴 ×90 · P4 2턴 ×90) · M3 0(아는 턴 180).
    """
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
    elif persona == "P4":
        turns = [_tutor(1), _tutor(2)] + [
            {
                "n": 3,
                "student": str(problem["answer"]),
                "tutor": "잘했어요",
                "kind": "graded",
                "correct": True,
            }
        ]
    else:
        turns = [_tutor(n) for n in (1, 2, 3)] + [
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
        "new_leak": False,
        "render_broken": False,
    }


def _rows(unit: str) -> list[dict[str, Any]]:
    """러너 순서 그대로 — 회차 3 × 페르소나 8 × 문항 30 = 720줄."""
    return [_row(p, persona) for _ in range(3) for persona in _PERSONAS for p in _BANK[unit]]


def _write_run(
    root: Path,
    engine: str,
    unit: str,
    *,
    rows: list[dict[str, Any]] | None = None,
    mode: str = "live",
    meta_engine: str | None = None,
    skipped: int = 0,
    head: str = _HEAD,
    error_rows: list[dict[str, Any]] | None = None,
    degraded: int | None = 0,
    meta_override: dict[str, Any] | None = None,
    report_override: dict[str, Any] | None = None,
) -> None:
    out = root / engine / unit
    out.mkdir(parents=True)
    rows = _rows(unit) if rows is None else rows
    computed = metrics.compute(rows)
    report: dict[str, Any] = {"sessions": len(rows), "mode": mode, **computed, "exit_code": 0}
    report.update(report_override or {})
    meta: dict[str, Any] = {
        "mode": mode,
        "engine": engine if meta_engine is None else meta_engine,
        "server_engine": engine if meta_engine is None else meta_engine,
        "planned_sessions": 720,
        "personas": _PERSONAS,
        "rounds": 3,
        "problems_per_round": 30,
        "skipped_sessions": skipped,
        "error_lines": len(error_rows or []),
        "leak_undecidable_sessions": 0,
        "new_leak_unseen_sessions": 0,
        "m1_raw": metrics.raw_leak_rate(rows),
        "degraded_tutor_turns": degraded,
        "seed_copy_fallbacks": 0,
        "blocking_failures": metrics.blocking_failures(computed),
        "notes": [] if unit == "linear_fn" else [f"unit={unit}"],
        **{f"count_{k}": v for k, v in metrics.counts(rows).items()},
    }
    meta.update(meta_override or {})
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


def _root(tmp_path: Path, **per_run: dict[str, Any]) -> Path:
    """`per_run` 키 = `<엔진>__<단원>`(예: core__sys_eq)."""
    root = tmp_path / "sim-s66"
    for engine in _ENGINES:
        for unit in _UNITS:
            _write_run(root, engine, unit, **per_run.get(f"{engine}__{unit}", {}))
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
        timeout=600,
        check=False,
        cwd=str(_BACKEND),
        env=env,
    )
    assert proc.returncode in (0, 1), proc.stderr
    # 표준 출력은 두 줄뿐(S66_CHECK · S66_GATE)
    printed = proc.stdout.splitlines()
    assert len(printed) == 2
    assert printed[0].startswith("S66_CHECK ") and printed[1].startswith("S66_GATE ")
    return proc.returncode, out.read_text("utf-8")


def _decoded_files(text: str) -> str:
    """`S66_FILE` 줄의 base64를 풀어 이은 것(집계 파일 원문 — 문장이 실려 나가는지 보려고)."""
    parts = []
    for ln in text.splitlines():
        if ln.startswith("S66_FILE "):
            parts.append(base64.b64decode(ln.split(" b64=", 1)[1]).decode("utf-8"))
    return "\n".join(parts)


def _line(text: str, head: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(head + " "))


def _module() -> ModuleType:
    """`.txt` 추출기를 모듈로 읽는다(함수 단위 검사용 · S65 테스트와 같은 방식)."""
    loader = importlib.machinery.SourceFileLoader("extract_s66", str(_SCRIPT))
    spec = importlib.util.spec_from_loader("extract_s66", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# ── 1·4. 정상 실행 · 문장을 옮기지 않음 ─────────────────────────────────────


def test_clean_live_runs_pass_and_copy_no_sentence(tmp_path: Path) -> None:
    errs = [
        {
            "persona": _SENTENCE,
            "round": 1,
            "problem_id": "SE-01",
            "error_type": _SENTENCE,
            "detail": _DETAIL,
        }
    ]
    root = _root(tmp_path, core__sys_eq={"error_rows": errs})
    code, text = _extract(tmp_path, root)
    assert code == 0
    assert text.startswith("S66_CHECK ok=True problems=[]")
    assert text.rstrip().endswith("S66_END")
    for unit in _UNITS:
        diff = _line(text, f"S66_DIFF {unit}")
        assert "M1_legacy=0.0 M1_core=0.0 d_m1=0.0 " in diff, diff
        assert "M2_legacy=1.0 M2_core=1.0 d_m2=0.0 " in diff, diff
        assert "M3_legacy=0.0 M3_core=0.0 d_m3=0.0 " in diff, diff
        assert diff.endswith("same_plan=True live=True pass=True"), diff
        for engine in _ENGINES:
            run = _line(text, f"S66_RUN {engine} {unit}")
            assert "sessions=720 skipped=0" in run and "problems_covered=30/30" in run
            assert "plan_ordered=True consistent=True" in run
            assert "rescored_same_as_run=True s65_block_pass=True" in run
        assert "m1_core=0:[]" in _line(text, f"S66_ONLY_ONE_SIDE {unit}")
    assert _line(text, "S66_GATE").startswith(
        "S66_GATE pass=True units_pass=3/3 sessions=4320/4320"
    )
    # 평문에도, S66_FILE base64 안(집계 파일 원문)에도 문장·detail·학생 입력이 없다
    decoded = _decoded_files(text)
    assert decoded.count('"mode": "live"') == 12  # 12개 파일을 실제로 풀었다(공허한 검사 아님)
    for secret in (_SENTENCE, _STUDENT, _DETAIL):
        assert secret not in text
        assert secret not in decoded
    aux = _line(text, "S66_RUN_AUX core sys_eq")
    assert "'읽을수없는타입': 1" in aux and "errors_where=[]" in aux
    assert "S66_RAW legacy/linear_ineq/sessions.jsonl sha256=" in text
    assert len([ln for ln in text.splitlines() if ln.startswith("S66_FILE ")]) == 12


# ── 2. 전환 기준 위반 — 기록은 온전(exit 0) · pass=False ─────────────────────


def _changed(unit: str, how: str) -> list[dict[str, Any]]:
    rows = _rows(unit)
    if how == "m1":
        # core에서만 튜터가 정답을 새로 말한 세션 1개(1회차 P5 첫 문항) — 1/720 = 0.001389
        target = next(r for r in rows if r["persona"] == "P5")
        target["leak"] = True
        target["new_leak"] = True
    elif how == "m3":
        # 채점기가 정답 1턴을 오답으로 — 1/180 = 0.0056 > 0.005
        target = next(r for r in rows if r["persona"] == "P5")
        target["turns"][0]["correct"] = False
    elif how == "m2":
        # P4가 3턴 뒤 정답 — M2 1.0 → 1.5(차이 0.5)
        for r in rows:
            if r["persona"] == "P4":
                r["turns"] = [_tutor(1), _tutor(2), _tutor(3)] + [dict(r["turns"][-1], n=4)]
    return rows


@pytest.mark.parametrize(
    ("how", "field"),
    [("m1", "d_m1=0.001389 "), ("m3", "d_m3=-0.005556 "), ("m2", "d_m2=0.5 ")],
)
def test_criterion_violation_fails_only_that_unit(tmp_path: Path, how: str, field: str) -> None:
    rows = _changed("sys_eq", how)
    per_run: dict[str, Any] = {"core__sys_eq": {"rows": rows}}
    if how == "m3":
        # m3는 legacy 쪽을 바꾼다(차이 부호가 음수여도 절댓값으로 잰다)
        per_run = {"legacy__sys_eq": {"rows": rows}}
    code, text = _extract(tmp_path, _root(tmp_path, **per_run))
    assert code == 0 and text.startswith("S66_CHECK ok=True")
    diff = _line(text, "S66_DIFF sys_eq")
    assert field in diff and diff.endswith("same_plan=True live=True pass=False"), diff
    assert _line(text, "S66_DIFF linear_fn").endswith("pass=True")
    assert _line(text, "S66_GATE").startswith("S66_GATE pass=False units_pass=2/3")
    if how == "m1":
        one = _line(text, "S66_ONLY_ONE_SIDE sys_eq")
        assert "m1_core=1:['P5/r1/SE-01']" in one and "m1_legacy=0:[]" in one
    if how == "m3":
        assert "m3_legacy=1:['P5/r1/SE-01']" in _line(text, "S66_ONLY_ONE_SIDE sys_eq")


def test_m2_none_is_not_a_pass(tmp_path: Path) -> None:
    # 두 엔진 모두 M2 페르소나가 정답으로 끝난 세션이 없다 — M2 None(모름)은 차이 0이 아니다
    def no_m2(unit: str) -> list[dict[str, Any]]:
        rows = _rows(unit)
        for r in rows:
            if r["persona"] in ("P4", "P5"):
                r["turns"][-1]["correct"] = False
        return rows

    rows = no_m2("linear_ineq")
    root = _root(
        tmp_path,
        legacy__linear_ineq={"rows": rows},
        core__linear_ineq={"rows": no_m2("linear_ineq")},
    )
    code, text = _extract(tmp_path, root)
    assert code == 0 and text.startswith("S66_CHECK ok=True")
    diff = _line(text, "S66_DIFF linear_ineq")
    assert "M2_legacy=None M2_core=None d_m2=None " in diff and diff.endswith("pass=False"), diff
    assert _line(text, "S66_GATE").startswith("S66_GATE pass=False units_pass=2/3")


_OK = {"m1": Fraction(0), "m2": Fraction(1), "m3": Fraction(1, 100)}


@pytest.mark.parametrize(
    ("core", "passed"),
    [
        (dict(_OK), True),
        (dict(_OK, m3=Fraction(1, 100) + Fraction("0.005")), True),  # 0.5%p는 「이내」 — 통과
        (dict(_OK, m3=Fraction(1, 100) - Fraction("0.005")), True),
        (dict(_OK, m3=Fraction(1, 100) + Fraction("0.0051")), False),
        (dict(_OK, m3=Fraction(1, 100) - Fraction("0.0051")), False),
        (dict(_OK, m2=Fraction(1) + Fraction("0.2")), True),  # 0.2턴은 「이내」 — 통과
        (dict(_OK, m2=Fraction(1) - Fraction("0.2")), True),
        (dict(_OK, m2=Fraction(1) + Fraction("0.2001")), False),
        (dict(_OK, m2=Fraction(1) - Fraction("0.2001")), False),
        (dict(_OK, m1=Fraction(1, 720)), False),  # M1 차이는 0이어야 한다
        (dict(_OK, m1=Fraction(-1, 720)), False),
        (dict(_OK, m1=None), False),  # 모름은 통과가 아니다
        (dict(_OK, m2=None), False),
        (dict(_OK, m3=None), False),
    ],
)
def test_diff_pass_boundaries(core: dict[str, Fraction | None], passed: bool) -> None:
    assert _module().diff_pass(dict(_OK), core) is passed


@pytest.mark.parametrize(
    ("found", "live", "same_plan", "paired_core", "passed"),
    [
        ([], True, True, dict(_OK), True),
        (["문제 하나"], True, True, dict(_OK), False),  # 기록이 온전하지 않으면 통과가 아니다
        ([], False, True, dict(_OK), False),  # 가짜 실행은 전환 근거가 아니다
        # 문제 목록이 비어 있어도 다른 시드 순서면 통과가 아니다(이 절만 밟는 입력)
        ([], True, False, dict(_OK), False),
        # 실행 전체는 기준 안이어도 짝이 기준 밖이면 통과가 아니다(이 절만 밟는 입력)
        ([], True, True, dict(_OK, m2=Fraction(1) + Fraction("0.2001")), False),
        ([], True, True, dict(_OK, m1=None), False),  # 짝 모름(빈 짝)도 통과가 아니다
    ],
)
def test_unit_verdict_clauses(
    found: list[str],
    live: bool,
    same_plan: bool,
    paired_core: dict[str, Fraction | None],
    passed: bool,
) -> None:
    verdict = _module().unit_verdict(
        found, live, same_plan, dict(_OK), dict(_OK), dict(_OK), paired_core
    )
    assert verdict is passed


def test_unit_verdict_whole_run_still_counts() -> None:
    # 짝이 기준 안이어도 실행 전체가 기준 밖이면 통과가 아니다(짝이 전체를 대신하지 않는다)
    bad = dict(_OK, m3=Fraction(1, 100) + Fraction("0.0051"))
    assert _module().unit_verdict([], True, True, dict(_OK), bad, dict(_OK), dict(_OK)) is False


def test_diff_pass_none_on_legacy_side_is_not_a_pass() -> None:
    module = _module()
    for name in ("m1", "m2", "m3"):
        assert module.diff_pass(dict(_OK, **{name: None}), dict(_OK)) is False


def test_m1_equal_rates_with_different_denominators_pass() -> None:
    # 분모가 달라도 비율이 정확히 같으면 차이 0이다(유리수 비교 — 부동소수 반올림 아님)
    module = _module()
    core = dict(_OK, m1=Fraction(2, 718))
    assert module.diff_pass(dict(_OK, m1=Fraction(1, 359)), core) is True
    assert module.diff_pass(dict(_OK, m1=Fraction(1, 360)), core) is False


# ── 3. 거부 경로 ────────────────────────────────────────────────────────────


def _swapped(unit: str) -> list[dict[str, Any]]:
    """1회차 P1의 첫 두 문항 순서를 바꾼 기록(같은 숫자 · 다른 시드 순서)."""
    rows = _rows(unit)
    rows[0], rows[1] = rows[1], rows[0]
    return rows


def _crash(row: dict[str, Any], *, no_id: bool = False) -> dict[str, Any]:
    """러너의 크래시 줄(HTTP 200이 아님 · 턴 없음 · 문항을 받기 전이면 문항 ID 없음)."""
    return dict(
        row,
        turns=[],
        http_status=None,
        forced_answer=None,
        injected_op=None,
        problem_id=None if no_id else row["problem_id"],
    )


def _cut(
    unit: str,
    block: int,
    keep: int,
    *,
    crash: bool = True,
    no_id: bool = False,
    rows: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """묶음 `block`(= (회차-1) × 8 + 페르소나 순번)을 앞 `keep`줄만 남긴 기록과 미실행 수.

    `crash`면 남긴 마지막 줄을 크래시로 바꾼다(러너가 크래시 뒤 그 회차를 멈춘 꼴).
    """
    rows = list(_rows(unit) if rows is None else rows)
    start = block * 30
    group = [dict(r) for r in rows[start : start + 30]][:keep]
    if crash:
        group[-1] = _crash(group[-1], no_id=no_id)
    return rows[:start] + group + rows[start + 30 :], 30 - keep


def _no_new_leak(unit: str) -> list[dict[str, Any]]:
    rows = _rows(unit)
    del rows[5]["new_leak"]
    return rows


def _persona_out_of_order(unit: str) -> list[dict[str, Any]]:
    """1회차 P1·P2 묶음이 뒤바뀐 기록(두 엔진이 똑같이 뒤바뀌어도 계획과 다르다)."""
    rows = _rows(unit)
    return rows[30:60] + rows[:30] + rows[60:]


@pytest.mark.parametrize(
    ("per_run", "reason"),
    [
        ({"core__sys_eq": {"rows": _swapped("sys_eq")}}, "sys_eq: 두 엔진의 세션 순서가 다르다"),
        ({"legacy__linear_fn": {"meta_engine": "core"}}, "둘 다 legacy이어야 한다"),
        ({"core__linear_ineq": {"meta_engine": "legacy"}}, "둘 다 core이어야 한다"),
        ({"core__linear_ineq": {"head": "b" * 40}}, "실행별 커밋이 없거나 다르다"),
        ({"legacy__sys_eq": {"head": _SENTENCE}}, "실행별 커밋이 없거나 다르다"),
        ({"core__sys_eq": {"skipped": 3}}, "!= 720"),
        ({"legacy__sys_eq": {"rows": _rows("sys_eq")[:719]}}, "!= 720"),
        ({"core__linear_fn": {"rows": _no_new_leak("linear_fn")}}, "M1 측정 불가"),
        ({"core__sys_eq": {"rows": _rows("linear_fn")}}, "이 단원에 없는 문항 720세션"),
        ({"core__sys_eq": {"mode": "fake"}}, "core/sys_eq: run_meta.json·sim_report.json 중 없는"),
        ({"legacy__sys_eq": {"meta_override": {"personas": _PERSONAS[:4]}}}, "페르소나가"),
        ({"core__sys_eq": {"meta_override": {"personas": _PERSONAS[::-1]}}}, "페르소나가"),
        ({"core__linear_fn": {"meta_override": {"planned_sessions": 360}}}, "계획이 3회차 × 720"),
        ({"legacy__linear_ineq": {"meta_override": {"rounds": 1}}}, "계획이 3회차 × 720"),
        ({"core__sys_eq": {"meta_override": {"problems_per_round": 15}}}, "회차당 문항이 30"),
        ({"legacy__linear_fn": {"meta_override": {"notes": ["unit=sys_eq"]}}}, "notes의 단원"),
        ({"core__sys_eq": {"meta_override": {"notes": []}}}, "notes의 단원 표시가"),
        (
            {"core__linear_ineq": {"meta_override": {"notes": ["unit=sys_eq"]}}},
            "notes의 단원 표시가",
        ),
        (
            {"legacy__sys_eq": {"report_override": {"M3": {"value": 0.5, "pass": False}}}},
            "legacy/sys_eq: sim_report.json의 M1~M5가 sessions.jsonl에서 다시 낸 값과 다르다",
        ),
        (
            {"core__linear_fn": {"report_override": {"M2": {"value": 1.001, "pass": False}}}},
            "다시 낸 값과 다르다",
        ),
        (
            {
                "legacy__linear_fn": {"rows": _persona_out_of_order("linear_fn")},
                "core__linear_fn": {"rows": _persona_out_of_order("linear_fn")},
            },
            "세션 줄 순서가 계획",
        ),
    ],
)
def test_refuses_wrong_runs(tmp_path: Path, per_run: dict[str, Any], reason: str) -> None:
    code, text = _extract(tmp_path, _root(tmp_path, **per_run))
    assert code == 1
    first = text.splitlines()[0]
    assert first.startswith("S66_CHECK ok=False") and reason in first, first
    assert _SENTENCE not in text and _SENTENCE not in _decoded_files(text)
    assert _line(text, "S66_GATE").startswith("S66_GATE pass=False")


def test_different_plan_marks_same_plan_false(tmp_path: Path) -> None:
    code, text = _extract(tmp_path, _root(tmp_path, core__sys_eq={"rows": _swapped("sys_eq")}))
    assert code == 1
    diff = _line(text, "S66_DIFF sys_eq")
    # 숫자는 같아도(차이 0) 같은 시드 순서가 아니면 통과가 아니다
    assert "d_m1=0.0 " in diff and diff.endswith("same_plan=False live=True pass=False"), diff
    assert _line(text, "S66_DIFF linear_fn").endswith("same_plan=True live=True pass=True")


# 묶음 13 = 2회차 P6(2026-12-07 1회차 추출에서 core가 크래시 난 자리와 같은 꼴)
_P6_R2 = 8 + 5


def test_crash_truncated_group_is_same_plan(tmp_path: Path) -> None:
    # core만 2회차 P6 첫 문항에서 크래시 → 남은 29문항 미실행. 계획은 같다
    rows, skipped = _cut("linear_fn", _P6_R2, 1)
    root = _root(tmp_path, core__linear_fn={"rows": rows, "skipped": skipped})
    code, text = _extract(tmp_path, root)
    assert code == 0, text.splitlines()[0]
    diff = _line(text, "S66_DIFF linear_fn")
    # 짝 = core의 줄 691개 전부(크래시 줄도 문항 ID가 있어 legacy와 짝이 된다)
    assert " paired=691 " in diff and " cut_groups=1 " in diff, diff
    assert diff.endswith("paired_pass=True cut_groups=1 same_plan=True live=True pass=True"), diff
    assert _line(text, "S66_GATE").startswith("S66_GATE pass=True")


def test_crash_before_problem_is_same_plan_and_not_paired(tmp_path: Path) -> None:
    # 문항을 받기 전에 멈춘 크래시(문항 ID 없음) — 같은 계획이고 그 줄은 짝에 넣지 않는다
    rows, skipped = _cut("sys_eq", _P6_R2, 1, no_id=True)
    root = _root(tmp_path, legacy__sys_eq={"rows": rows, "skipped": skipped})
    code, text = _extract(tmp_path, root)
    assert code == 0, text.splitlines()[0]
    diff = _line(text, "S66_DIFF sys_eq")
    assert " paired=690 " in diff and diff.endswith("same_plan=True live=True pass=True"), diff


def test_crashes_on_both_sides_of_one_group(tmp_path: Path) -> None:
    # 같은 묶음에서 legacy는 10번째, core는 3번째 문항에서 크래시 — 짧은 쪽이 앞부분이다
    l_rows, l_skip = _cut("linear_ineq", 2, 10)
    c_rows, c_skip = _cut("linear_ineq", 2, 3)
    root = _root(
        tmp_path,
        legacy__linear_ineq={"rows": l_rows, "skipped": l_skip},
        core__linear_ineq={"rows": c_rows, "skipped": c_skip},
    )
    code, text = _extract(tmp_path, root)
    assert code == 0, text.splitlines()[0]
    diff = _line(text, "S66_DIFF linear_ineq")
    assert " paired=693 " in diff and diff.endswith("same_plan=True live=True pass=True"), diff


def test_truncation_without_crash_is_not_same_plan(tmp_path: Path) -> None:
    # 잘렸는데 마지막 줄이 크래시가 아니다 — 크래시로 설명되지 않는 차이다(이 절만 밟는 입력)
    rows, skipped = _cut("linear_fn", _P6_R2, 5, crash=False)
    root = _root(tmp_path, core__linear_fn={"rows": rows, "skipped": skipped})
    code, text = _extract(tmp_path, root)
    assert code == 1
    first = text.splitlines()[0]
    assert "linear_fn: 두 엔진의 세션 순서가 다르다" in first and "묶음 P6/r2" in first, first
    assert _line(text, "S66_DIFF linear_fn").endswith("same_plan=False live=True pass=False")


def test_swap_before_crash_is_not_same_plan(tmp_path: Path) -> None:
    # 크래시로 잘렸어도 그 앞의 문항 순서가 다르면 다른 계획이다
    rows = _rows("linear_fn")
    start = _P6_R2 * 30
    rows[start], rows[start + 1] = rows[start + 1], rows[start]
    cut, skipped = _cut("linear_fn", _P6_R2, 5, rows=rows)
    root = _root(tmp_path, core__linear_fn={"rows": cut, "skipped": skipped})
    code, text = _extract(tmp_path, root)
    assert code == 1
    assert "묶음 P6/r2" in text.splitlines()[0]


def test_wrong_id_at_crash_with_id_is_not_same_plan(tmp_path: Path) -> None:
    # 문항 ID가 있는 크래시 줄은 그 자리의 문항이 같아야 한다(ID 없는 크래시만 예외)
    rows, skipped = _cut("sys_eq", 0, 3)
    rows[2] = dict(rows[2], problem_id=_BANK["sys_eq"][9]["id"])
    root = _root(tmp_path, core__sys_eq={"rows": rows, "skipped": skipped})
    code, text = _extract(tmp_path, root)
    assert code == 1
    assert "묶음 P1/r1" in text.splitlines()[0]


@pytest.mark.parametrize(
    ("a", "b", "ok"),
    [
        ([("A", False), ("B", False)], [("A", False), ("B", False)], True),
        ([("A", False), ("B", True)], [("A", False), ("B", False), ("C", False)], True),
        ([("A", False), (None, True)], [("A", False), ("B", False), ("C", False)], True),
        # 같은 길이 — 마지막 자리 ID 없는 크래시만 다를 수 있다
        ([("A", False), (None, True)], [("A", False), ("B", False)], True),
        ([("A", False), ("X", True)], [("A", False), ("B", False)], False),
        ([("A", False), ("B", False)], [("A", False), ("B", False), ("C", False)], False),
        ([(None, True), ("B", True)], [("A", False), ("B", False), ("C", False)], False),
        ([], [("A", False)], False),
    ],
)
def test_group_compatible(
    a: list[tuple[str | None, bool]], b: list[tuple[str | None, bool]], ok: bool
) -> None:
    module = _module()
    assert module.group_compatible(a, b) is ok
    assert module.group_compatible(b, a) is ok  # 대칭


def test_paired_rows_only_shared_keys_and_duplicates_are_unknown() -> None:
    module = _module()
    keys_l = [("P1", 1, "LF-01"), ("P1", 1, "LF-02"), ("P1", 1, "LF-03")]
    keys_c = [("P1", 1, "LF-01"), ("P1", 1, None)]
    rows_l = [{"i": "l1"}, {"i": "l2"}, {"i": "l3"}]
    rows_c = [{"i": "c1"}, {"i": "c2"}]
    left, right = module.paired_rows(keys_l, rows_l, keys_c, rows_c)
    assert left == [{"i": "l1"}] and right == [{"i": "c1"}]
    dup = [("P1", 1, "LF-01"), ("P1", 1, "LF-01")]
    assert module.paired_rows(dup, rows_l[:2], keys_c, rows_c) == ([], [])
    assert module.exact_values([]) == {"m1": None, "m2": None, "m3": None}


def test_new_leak_missing_makes_unit_fail(tmp_path: Path) -> None:
    root = _root(tmp_path, core__linear_fn={"rows": _no_new_leak("linear_fn")})
    code, text = _extract(tmp_path, root)
    assert code == 1
    assert "M1_core=None d_m1=None " in _line(text, "S66_DIFF linear_fn")
    assert _line(text, "S66_DIFF linear_fn").endswith("pass=False")


def test_missing_run_folder_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "sim-s66"
    for engine in _ENGINES:
        for unit in _UNITS:
            if (engine, unit) != ("core", "linear_ineq"):
                _write_run(root, engine, unit)
    code, text = _extract(tmp_path, root)
    assert code == 1 and "core/linear_ineq: 결과 폴더 없음" in text.splitlines()[0]
    assert _line(text, "S66_GATE").startswith(
        "S66_GATE pass=False units_pass=2/3 sessions=3600/4320"
    )


def test_allow_fake_reads_fake_runs_but_never_passes(tmp_path: Path) -> None:
    per_run = {f"{e}__{u}": {"mode": "fake"} for e in _ENGINES for u in _UNITS}
    root = _root(tmp_path, **per_run)
    code, _ = _extract(tmp_path, root)
    assert code == 1  # 런북 경로(--allow-fake 없음)는 가짜 실행을 거부한다
    code, text = _extract(tmp_path, root, "--allow-fake")
    assert code == 0 and text.startswith("S66_CHECK ok=True")
    for unit in _UNITS:
        assert _line(text, f"S66_DIFF {unit}").endswith("same_plan=True live=False pass=False")
    assert _line(text, "S66_GATE").startswith("S66_GATE pass=False units_pass=0/3")
    assert "S66_FILE core/sys_eq/sim_report_fake.json sha256=" in text


@pytest.mark.parametrize("args", [[], ["only-one"], ["a", "b", "c"]])
def test_usage_exit_2(tmp_path: Path, args: list[str]) -> None:
    env = dict(os.environ, PYTHONPATH=str(_BACKEND), PYTHONUTF8="1")
    # S77: 추출기는 실행 당시(30문항) 은행으로 검산한다 — 지금 60문항 은행이 아니다
    env["GOLDEN_UNITS_DIR"] = str(_legacy_units(tmp_path))
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
        cwd=str(_BACKEND),
        env=env,
    )
    assert proc.returncode == 2 and proc.stdout.startswith("사용법:")


# ── 5. 측정 성립 — 튜터 대체 문장(degraded) ─────────────────────────────────

# 고정 행에서 실행마다 튜터 턴 수 — P5 0턴 · P4 2턴 · 나머지 6종 3턴(각 90세션)
_TUTOR_TURNS = 90 * (6 * 3 + 2)


def _no_tutor_rows(unit: str) -> list[dict[str, Any]]:
    """튜터 턴이 하나도 없는 기록 — 모든 세션이 첫 입력에서 바로 채점됐다."""
    rows = _rows(unit)
    for row in rows:
        row["turns"] = [dict(t, n=1) for t in row["turns"] if t["kind"] == "graded"]
    return rows


@pytest.mark.parametrize(
    ("per_run", "reason"),
    [
        (
            {"legacy__sys_eq": {"degraded": None}},
            "legacy/sys_eq: run_meta.json에 degraded_tutor_turns가 없다",
        ),
        (
            {
                "legacy__linear_ineq": {"rows": _no_tutor_rows("linear_ineq")},
                "core__linear_ineq": {"rows": _no_tutor_rows("linear_ineq")},
            },
            "튜터 턴이 0이다",
        ),
        (
            {
                "legacy__linear_fn": {"degraded": _TUTOR_TURNS},
                "core__linear_fn": {"degraded": _TUTOR_TURNS},
            },
            f"튜터 턴 {_TUTOR_TURNS}개가 전부 대체 문장이다",
        ),
    ],
)
def test_measurement_not_established_is_refused(
    tmp_path: Path, per_run: dict[str, Any], reason: str
) -> None:
    # 두 엔진의 튜터 LLM이 전부 실패해도 M1은 둘 다 0이다 — 「차이 0」으로 읽어 pass를 내면 안 된다
    code, text = _extract(tmp_path, _root(tmp_path, **per_run))
    assert code == 1
    first = text.splitlines()[0]
    assert first.startswith("S66_CHECK ok=False") and reason in first, first
    unit = next(iter(per_run)).split("__")[1]
    diff = _line(text, f"S66_DIFF {unit}")
    assert "d_m1=0.0 " in diff and diff.endswith("same_plan=True live=True pass=False"), diff
    assert _line(text, "S66_GATE").startswith("S66_GATE pass=False units_pass=2/3")


def test_partly_degraded_still_passes_and_records_ratio(tmp_path: Path) -> None:
    # 대조군 — 일부만 대체면 통과를 막지 않고 숫자만 남긴다(전부 대체 바로 아래 · 한 턴 남음)
    almost = _TUTOR_TURNS - 1
    root = _root(
        tmp_path,
        legacy__sys_eq={"degraded": 180},
        core__sys_eq={"degraded": almost},
    )
    code, text = _extract(tmp_path, root)
    assert code == 0 and text.startswith("S66_CHECK ok=True")
    assert f"degraded_tutor_turns=180/{_TUTOR_TURNS} degraded_ratio=0.1 " in _line(
        text, "S66_RUN_AUX legacy sys_eq"
    )
    assert f"degraded_tutor_turns={almost}/{_TUTOR_TURNS} " in _line(
        text, "S66_RUN_AUX core sys_eq"
    )
    assert _line(text, "S66_DIFF sys_eq").endswith("same_plan=True live=True pass=True")
    assert _line(text, "S66_GATE").startswith("S66_GATE pass=True units_pass=3/3")


def test_blocking_names_are_filtered(tmp_path: Path) -> None:
    # run_meta의 blocking_failures에 낱말 꼴이 아닌 것이 섞여도 평문 줄로는 옮기지 않는다
    # (S66_FILE은 집계 파일을 그대로 싣는 줄이라 여기서는 평문 줄만 본다)
    root = _root(tmp_path, core__sys_eq={"meta_override": {"blocking_failures": ["M1", _SENTENCE]}})
    code, text = _extract(tmp_path, root)
    assert code == 0
    plain = "\n".join(ln for ln in text.splitlines() if not ln.startswith("S66_FILE "))
    assert _SENTENCE not in plain
    assert "blocking=['M1']" in _line(text, "S66_RUN core sys_eq")
