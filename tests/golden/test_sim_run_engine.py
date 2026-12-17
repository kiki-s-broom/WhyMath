"""러너(`golden.sim.run`)는 core 하나로 돈다 — S65 `--engine legacy|core` → S66 기본 core → S68 플래그 삭제.

무엇을 고정하는가
1. 러너는 서버·문항 은행·주입기가 전부 core다(ASGI 모드) — ①서버 채점이 core 채점기를 탄다
   ②틀린 답 주입이 `golden.core.sim.errors`를 탄다 ③run_meta·요약 줄에 `engine=core`가 남는다
   ④러너는 이 프로세스의 `GOLDEN_ENGINE`을 만들지 않는다.
2. 지운 `--engine` 인자는 argparse 오류(exit 2)다(`test_sim_nightly_workflow.py`도 같은 것을 본다).
3. `--base-url` 모드는 서버 환경을 바꾸지 않고 `server_engine=unverified`로 남긴다.
4. 문항 은행과 주입기는 S68 직전 옛 길과 같은 답을 낸다(세 단원 × P2·P3 × 회차) — 옛 주입기를 지웠으므로
   지우기 직전에 뜬 스냅숏 `characterization/injector_legacy.json`(옛 `inputs_for`·`topic_misconception`·
   `inject` 출력)으로 옛 고르기 규칙을 다시 돌려 견준다.

S68에서 지운 테스트: `test_default_engine_is_core`(플래그 기본값)·`test_cli_rejects_unknown_engine`
(`--engine` 값 검사) — 둘 다 지운 `--engine`/`server_engine(engine, …)` 전환을 겨눴다. 앞쪽은 1번의
「`GOLDEN_ENGINE`을 만들지 않는다」로, 뒤쪽은 2번(인자 자체가 없다)으로 바꿨다.

가짜 모드(GOLDEN_FAKE_LLM=1 · conftest)로 골든 API를 HTTP로 밟는다. DB는 다른 골든 e2e와 같은 Postgres다.
"""

from __future__ import annotations

import json
import os
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from golden.core import grade as core_grade
from golden.core.loader import load_all
from golden.core.sim import errors as core_errors

from golden import engine, problems
from golden.sim import run

_UNITS = ("linear_fn", "sys_eq", "linear_ineq")
_SNAPSHOT = json.loads(
    (Path(__file__).parent / "characterization" / "injector_legacy.json").read_text(
        encoding="utf-8"
    )
)


def _main(tmp_path: Path, *extra: str) -> int:
    """CLI를 가짜 모드로 부른다(2문항 · P2·P3 — 둘 다 주입기 답을 쓴다)."""
    argv = [
        "--out-dir",
        str(tmp_path),
        "--date",
        "2026-12-05",
        "--problems",
        "2",
        "--personas",
        "P2,P3",
        *extra,
    ]
    return run.main(argv, environ={"GOLDEN_FAKE_LLM": "1"})


def _count(monkeypatch: pytest.MonkeyPatch, owner: Any, attr: str) -> dict[str, int]:
    """`owner.attr`를 감싸 호출 수를 센다(동작은 그대로)."""
    real: Callable[..., Any] = getattr(owner, attr)
    box = {"n": 0}

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        box["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, attr, wrapper)
    return box


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, dict[str, int]]:
    """core 주입기와 core 채점기의 호출 수."""
    return {
        "core.inject": _count(monkeypatch, core_errors, "inject"),
        "core.grade": _count(monkeypatch, core_grade, "is_correct"),
    }


def _meta(tmp_path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((tmp_path / run.META_FILE).read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize("unit", _UNITS)
def test_runner_uses_core_server_and_core_injector(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: dict[str, dict[str, int]],
    capsys: pytest.CaptureFixture[str],
    unit: str,
) -> None:
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    assert _main(tmp_path, "--unit", unit) == 0
    assert calls["core.inject"]["n"] > 0
    assert calls["core.grade"]["n"] > 0  # 서버 쪽 채점이 core였다
    meta = _meta(tmp_path)
    assert meta["engine"] == "core" and meta["server_engine"] == "core"
    assert "engine=core server_engine=core" in capsys.readouterr().out
    rows = [json.loads(line) for line in (tmp_path / run.SESSIONS_FILE).read_text().splitlines()]
    assert len(rows) == 4 and all(r["http_status"] == 200 for r in rows)
    assert all(r["forced_answer"] and r["injected_op"] for r in rows)  # P2·P3 모두 주입 답
    # 러너는 지운 변수를 만들지 않는다(만들면 서버가 기동을 거부한다)
    assert engine.ENGINE_ENV not in os.environ


def test_removed_engine_flag_is_an_argparse_error(tmp_path: Path) -> None:
    for value in ("core", "legacy"):
        with pytest.raises(SystemExit) as stop:
            _main(tmp_path, "--engine", value)
        assert stop.value.code == 2


def test_base_url_mode_leaves_server_env_and_marks_unverified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    assert run.server_engine("http://127.0.0.1:9") == run.SERVER_ENGINE_UNVERIFIED
    assert run.server_engine(None) == "core"
    assert engine.ENGINE_ENV not in os.environ  # 어느 쪽도 환경을 건드리지 않는다


def test_report_records_unverified_server_engine(tmp_path: Path) -> None:
    plan = run.make_plan(120, ["P5"], 1)
    code = run.report(
        run.RunState(),
        tmp_path,
        date="2026-12-05",
        fake=True,
        plan=plan,
        server_engine=run.SERVER_ENGINE_UNVERIFIED,
    )
    assert code in (0, 1)
    meta = _meta(tmp_path)
    assert meta["engine"] == "core" and meta["server_engine"] == "unverified"
    # sim_report 모양(1단계 공유 계약)에는 엔진을 넣지 않는다
    report = json.loads((tmp_path / run.REPORT_FAKE).read_text(encoding="utf-8"))
    assert "engine" not in report


@pytest.mark.parametrize("unit", _UNITS)
def test_bank_has_the_legacy_problem_ids(unit: str) -> None:
    # 옛 은행(golden/data 사본)의 문항 ID = 스냅숏의 문항 ID(옛 주입기가 본 문항 전부)
    new = run.session_bank(unit)
    legacy = list(_SNAPSHOT["units"][unit]["topic"])
    # S77: 연립·부등식 은행이 30 → 60문항으로 자랐다(31~60을 뒤에 이어 붙임 · 일차함수는 30 그대로).
    # 옛 문항 ID는 은행 맨 앞에 같은 순서로 전부 남아 있다
    assert len(legacy) == 30 and list(new)[: len(legacy)] == legacy
    assert len(new) == (30 if unit == "linear_fn" else 60)
    for pid, problem in new.items():
        assert problem["id"] == pid and problems.unit_of(problem) == unit


def _legacy_pick(unit: str, pid: str, persona: str, round_no: int) -> list[Any] | None:
    """S68 직전 옛 `pick_injection`의 고르기 규칙을 스냅숏 위에서 다시 돌린다(옛 출력 [글, OP, 오개념])."""
    frozen = _SNAPSHOT["units"][unit]
    if persona == "P3":
        topic = frozen["topic"][pid]
        got = frozen["inject"][pid][topic] if topic else None
        if got is not None:
            return list(got)
    inputs = frozen["inputs_for"]
    start = zlib.crc32(f"{pid}:{persona}:{round_no}".encode()) % len(inputs)
    for offset in range(len(inputs)):
        got = frozen["inject"][pid][inputs[(start + offset) % len(inputs)]]
        if got is not None:
            return list(got)
    return None


def _rule_pick(unit: str, problem: Any, persona: str, round_no: int) -> list[Any] | None:
    """S77: `_legacy_pick`와 같은 고르기 규칙을 스냅숏 대신 지금 core 주입기 출력 위에서 돌린다.

    스냅숏은 옛 30문항만 알므로 새 문항(31~)은 이 규칙 재현으로 견준다.
    """
    spec = load_all()[unit]
    pid = problem["id"]
    if persona == "P3":
        topic = core_errors.topic_misconception(spec, problem)
        got = core_errors.inject(spec, problem, topic) if topic else None
        if got is not None:
            return [got.text, got.op_code, got.misconception_id]
    inputs = core_errors.inputs_for(spec)
    start = zlib.crc32(f"{pid}:{persona}:{round_no}".encode()) % len(inputs)
    for offset in range(len(inputs)):
        got = core_errors.inject(spec, problem, inputs[(start + offset) % len(inputs)])
        if got is not None:
            return [got.text, got.op_code, got.misconception_id]
    return None


@pytest.mark.parametrize("unit", _UNITS)
def test_injection_matches_legacy_snapshot(unit: str) -> None:
    legacy = set(_SNAPSHOT["units"][unit]["topic"])
    bank = run.session_bank(unit)
    assert legacy <= set(bank)
    fresh_made = 0
    for pid, problem in bank.items():
        if pid not in legacy:
            # S77: 새 문항(31~) — 같은 고르기 규칙을 지금 core 출력으로 재현해 견주고, 고른 답은 실제 오답이다
            spec, core_problem = run.core_source(pid)
            assert spec.unit_id == unit
            for persona in ("P2", "P3"):
                for round_no in (1, 2, 3):
                    want = _rule_pick(unit, core_problem, persona, round_no)
                    new = run.pick_injection(problem, persona, round_no)
                    got = None if new is None else [new.text, new.op_code, new.misconception_id]
                    assert got == want, (pid, persona, round_no)
                    if new is not None:
                        assert not core_grade.is_correct(spec, core_problem, new.text), (
                            pid,
                            persona,
                            round_no,
                        )
                        fresh_made += 1
            continue
        for persona in ("P2", "P3"):
            for round_no in (1, 2, 3):
                old = _legacy_pick(unit, pid, persona, round_no)
                new = run.pick_injection(problem, persona, round_no)
                assert (old is None) == (new is None), (pid, persona, round_no)
                if old is not None and new is not None:
                    assert [new.text, new.op_code, new.misconception_id] == old
    assert fresh_made > 0 or set(bank) == legacy  # 새 문항이 있으면 실제로 주입했다


def test_core_source_unknown_problem_is_an_error() -> None:
    with pytest.raises(ValueError):
        run.core_source("XX-99")
