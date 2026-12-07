"""S65 러너 `--engine legacy|core`(`golden.sim.run`) — core면 서버·문항 은행·주입기가 전부 core를 탄다.

무엇을 고정하는가
1. 기본은 core다(S66 전환 · core 주입기만 · run_meta `engine=core`).
2. `--engine core`(ASGI 모드)는 ①서버가 core 엔진으로 돌고(core 채점기 호출 수 > 0 · 옛 채점기 0)
   ②틀린 답 주입이 `golden.core.sim.errors`를 탄다(옛 주입기 0회) ③run_meta·요약 줄에 엔진이 남는다
   ④실행이 끝나면 이 프로세스의 `GOLDEN_ENGINE`이 원래 값으로 돌아온다.
3. `--base-url` 모드는 서버 환경을 바꾸지 않고 `server_engine=unverified`로 남긴다.
4. core 주입기와 문항 은행은 옛 길과 같은 답을 낸다(세 단원 × P2·P3 × 회차) — 고르는 규칙이 같다.

가짜 모드(GOLDEN_FAKE_LLM=1 · conftest)로 골든 API를 HTTP로 밟는다. DB는 다른 골든 e2e와 같은 Postgres다.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from golden.core import grade as core_grade
from golden.core.sim import errors as core_errors

from golden import engine, grade
from golden.sim import errors, run

_UNITS = ("linear_fn", "sys_eq", "linear_ineq")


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
    """옛·core 주입기와 옛·core 채점기의 호출 수."""
    return {
        "core.inject": _count(monkeypatch, core_errors, "inject"),
        "old.inject": _count(monkeypatch, errors, "inject"),
        "core.grade": _count(monkeypatch, core_grade, "is_correct"),
        "old.grade": _count(monkeypatch, grade, "is_correct"),
    }


def _meta(tmp_path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((tmp_path / run.META_FILE).read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize("unit", _UNITS)
def test_core_engine_uses_core_server_and_core_injector(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: dict[str, dict[str, int]],
    capsys: pytest.CaptureFixture[str],
    unit: str,
) -> None:
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    assert _main(tmp_path, "--unit", unit, "--engine", "core") == 0
    assert calls["core.inject"]["n"] > 0 and calls["old.inject"]["n"] == 0
    # 서버 쪽 채점이 core였다 — 옛 채점기는 서버에서도 주입기에서도 한 번도 불리지 않았다
    assert calls["core.grade"]["n"] > 0 and calls["old.grade"]["n"] == 0
    meta = _meta(tmp_path)
    assert meta["engine"] == "core" and meta["server_engine"] == "core"
    assert "engine=core server_engine=core" in capsys.readouterr().out
    rows = [json.loads(line) for line in (tmp_path / run.SESSIONS_FILE).read_text().splitlines()]
    assert len(rows) == 4 and all(r["http_status"] == 200 for r in rows)
    assert all(r["forced_answer"] and r["injected_op"] for r in rows)  # P2·P3 모두 주입 답
    # 실행이 끝나면 프로세스 환경은 원래대로(변수 없음)
    assert engine.ENGINE_ENV not in os.environ


def test_default_engine_is_core(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, calls: dict[str, dict[str, int]]
) -> None:
    # S66 전환: --engine을 주지 않으면 core. 러너 플래그가 정한다 — 실행 동안만 core로
    monkeypatch.setenv(engine.ENGINE_ENV, "legacy")
    assert _main(tmp_path) == 0
    assert calls["core.inject"]["n"] > 0 and calls["old.inject"]["n"] == 0
    assert calls["core.grade"]["n"] > 0 and calls["old.grade"]["n"] == 0
    meta = _meta(tmp_path)
    assert meta["engine"] == "core" and meta["server_engine"] == "core"
    assert os.environ[engine.ENGINE_ENV] == "legacy"  # 되돌렸다


def test_cli_rejects_unknown_engine(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _main(tmp_path, "--engine", "new")


def test_base_url_mode_leaves_server_env_and_marks_unverified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    with run.server_engine("core", "http://127.0.0.1:9") as served:
        assert served == run.SERVER_ENGINE_UNVERIFIED
        assert engine.ENGINE_ENV not in os.environ  # 다른 프로세스 서버 — 건드리지 않는다
    with run.server_engine("core", None) as served:
        assert served == "core" and os.environ[engine.ENGINE_ENV] == "core"
    assert engine.ENGINE_ENV not in os.environ
    with pytest.raises(ValueError), run.server_engine("bogus", None):
        pass


def test_report_records_unverified_server_engine(tmp_path: Path) -> None:
    plan = run.make_plan(120, ["P5"], 1)
    code = run.report(
        run.RunState(),
        tmp_path,
        date="2026-12-05",
        fake=True,
        plan=plan,
        engine="core",
        server_engine=run.SERVER_ENGINE_UNVERIFIED,
    )
    assert code in (0, 1)
    meta = _meta(tmp_path)
    assert meta["engine"] == "core" and meta["server_engine"] == "unverified"
    # sim_report 모양(1단계 공유 계약)에는 엔진을 넣지 않는다
    report = json.loads((tmp_path / run.REPORT_FAKE).read_text(encoding="utf-8"))
    assert "engine" not in report


@pytest.mark.parametrize("unit", _UNITS)
def test_core_bank_matches_legacy_bank(unit: str) -> None:
    # S66 뒤 기본값이 core라 옛 쪽은 legacy를 명시한다(생략하면 core == core로 공허해진다)
    old = run.session_bank(unit, "legacy")
    new = run.session_bank(unit, "core")
    assert list(old) == list(new) and len(old) == 30
    for pid, problem in old.items():
        # core 문항은 옛 문항 칸을 전부 같은 값으로 가진다(일차함수 5문항은 misconception_ids 칸이 더 있다)
        assert problem.items() <= new[pid].items(), pid


@pytest.mark.parametrize("unit", _UNITS)
def test_core_injection_matches_legacy(unit: str) -> None:
    bank = run.session_bank(unit, "legacy")
    for problem in bank.values():
        for persona in ("P2", "P3"):
            for round_no in (1, 2, 3):
                old = run.pick_injection(problem, persona, round_no, "legacy")
                new = run.pick_injection(problem, persona, round_no, "core")
                assert (old is None) == (new is None), (problem["id"], persona, round_no)
                if old is not None and new is not None:
                    got = (new.text, new.op_code, new.misconception_id)
                    assert got == (old.text, old.op_code, old.misconception_id)


def test_core_source_unknown_problem_is_an_error() -> None:
    with pytest.raises(ValueError):
        run.core_source("XX-99")
