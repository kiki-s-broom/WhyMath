"""S41 단원 스위치 — 세션 단원 · 단원 로더 · GOLDEN_UNITS · 러너 --unit (인용 F-Q1).

무엇을 고정하는가(지시문 S41 할 일 1~3)
1. `POST /golden/session`이 `unit`을 받고 돌려준다 · 보내지 않으면 일차함수(옛 클라이언트 무변경).
2. `GOLDEN_UNITS` 밖의 단원은 422 · 표에 없는 이름은 목록에서 빠진다.
3. `GET /golden/next`가 `unit`·`answer_kind`를 돌려주고 세션 단원의 문항을 낸다.
4. 단원 → 문항 파일 매핑은 설정 딕셔너리(`UNIT_PROBLEM_FILES`) · 모르는 단원은 ValueError.
5. 세션 표의 `unit` 열 — `unit` 열이 없는 옛 표에 `ensure_schema`의 ALTER가 열을 더하고, 다시 불러도 안전하다.
6. 러너 `--unit sys_eq`가 연립 세션을 연다(가짜 모드).
`answer()`의 순서쌍 판정은 이 테스트가 보지 않는다(S42 · B2).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from golden.api import app
from golden.core.loader import load_all
from sqlalchemy import text

from golden import problems, store
from golden.sim import run

client = TestClient(app)


def test_session_defaults_to_linear_and_echoes_unit() -> None:
    r = client.post("/golden/session", json={"nickname": "단원기본"})
    assert r.status_code == 200 and r.json()["unit"] == "linear_fn"
    nxt = client.get(f"/golden/next?session_id={r.json()['session_id']}").json()
    assert nxt["id"].startswith("LF-")
    assert nxt["unit"] == "linear_fn" and nxt["answer_kind"] in ("number", "expression")


def test_sys_eq_session_serves_sys_eq_problems() -> None:
    r = client.post("/golden/session", json={"nickname": "단원연립", "unit": "sys_eq"})
    assert r.status_code == 200 and r.json()["unit"] == "sys_eq"
    nxt = client.get(f"/golden/next?session_id={r.json()['session_id']}").json()
    assert nxt["id"] == "SE-01" and nxt["unit"] == "sys_eq" and nxt["answer_kind"] == "pair"


def test_unknown_unit_is_422() -> None:
    r = client.post("/golden/session", json={"nickname": "단원없음", "unit": "geometry"})
    assert r.status_code == 422


def test_golden_units_env_restricts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOLDEN_UNITS", "linear_fn")
    assert problems.known_units() == ("linear_fn",)
    r = client.post("/golden/session", json={"nickname": "단원제한", "unit": "sys_eq"})
    assert r.status_code == 422
    monkeypatch.setenv("GOLDEN_UNITS", "linear_fn, sys_eq, nope")
    assert problems.known_units() == ("linear_fn", "sys_eq")


def test_unit_folders_are_the_mapping() -> None:
    # S68: 옛 경로 표(`UNIT_PROBLEM_FILES`·`problems_path`)를 지웠다 — 단원 = 단원 폴더(`load_all`)
    assert set(load_all()) >= {"linear_fn", "sys_eq", "linear_ineq"}  # S59 · S73: 폴더가 늘면 는다
    assert problems.unit_spec("linear_fn").root.name == "linear_fn"
    with pytest.raises(ValueError):
        problems.unit_spec("geometry")
    with pytest.raises(ValueError):
        problems.load_problems("geometry")


def test_answer_looks_up_the_sessions_unit() -> None:
    r = client.post("/golden/session", json={"nickname": "단원답", "unit": "sys_eq"})
    sid = r.json()["session_id"]
    body = {"session_id": sid, "problem_id": "SE-01", "text": "모르겠어요"}
    reply = client.post("/golden/answer", json=body)
    assert reply.status_code == 200 and reply.json()["kind"] == "tutor_turn"
    body["problem_id"] = "LF-01"  # 다른 단원 문항은 이 세션에 없다
    assert client.post("/golden/answer", json=body).status_code == 404


def test_ensure_schema_adds_unit_to_an_old_table() -> None:
    """옛 표(unit 열 없음)에 ALTER가 열을 더한다 — create_all은 있는 표에 열을 더하지 않는다."""
    store._schema_ready = False
    asyncio.run(store.ensure_schema())

    async def _drop_unit() -> None:
        async with store._engine().begin() as conn:
            await conn.execute(text("ALTER TABLE golden.sessions DROP COLUMN unit"))

    asyncio.run(_drop_unit())  # 1단계 때의 표 모양으로 되돌린다
    store._schema_ready = False
    asyncio.run(store.ensure_schema())  # ALTER … ADD COLUMN IF NOT EXISTS가 다시 더한다
    store._schema_ready = False
    asyncio.run(store.ensure_schema())  # 두 번째도 IF NOT EXISTS라 터지지 않는다
    sid, _ = asyncio.run(store.create_session("단원열", "sys_eq"))
    row = asyncio.run(store.get_session(sid))
    assert row is not None and row.unit == "sys_eq"


def test_runner_unit_option_opens_sys_eq_sessions(tmp_path: Path) -> None:
    argv = ["--out-dir", str(tmp_path), "--date", "2026-12-01", "--problems", "2"]
    argv += ["--personas", "P1", "--unit", "sys_eq"]
    run.main(argv, environ={"GOLDEN_FAKE_LLM": "1"})
    lines = (tmp_path / "sessions.jsonl").read_text(encoding="utf-8").splitlines()
    assert lines and all('"problem_id": "SE-' in line for line in lines)
    meta = (tmp_path / "run_meta.json").read_text(encoding="utf-8")
    assert "unit=sys_eq" in meta
