"""S82 Laya 의도 섀도 야간 배치 — VM 내보내기(utterances)는 마스킹·하루 범위 · Kiki 머신 CLI는 원문 없는
레코드를 남긴다(가짜 클라이언트) · 가짜 모드는 네트워크를 건드리지 않는다 · 받기 키 허용 목록."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import uuid
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from golden.db import get_engine
from golden.pilot.ops import daily_report, laya_batch
from sqlalchemy import text

from golden import store
from golden.pilot import intent_shadow

SEOUL = ZoneInfo("Asia/Seoul")
DAY = date(2001, 3, 12)  # 이 파일 전용 과거 날짜(월요일)
RAW_PII = "민수야 010-2468-1357 이거 모르겠어요"
_FIXTURE = Path(__file__).with_name("fixtures") / "laya_systemone_responses.json"
_LAYA = json.loads(_FIXTURE.read_text(encoding="utf-8"))
_DEPLOY = Path(__file__).resolve().parents[3] / "golden" / "pilot" / "deploy"


def _kst(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2001, 3, day, hour, minute, tzinfo=SEOUL)


async def _seed() -> None:
    """3/12 하루: 되묻기 턴 2개(하나는 개인정보) + 판정 턴 1개 · 전날·다음 날 되묻기 턴 각 1개."""
    await store.ensure_schema()
    async with get_engine().begin() as conn:
        span = {"a": _kst(10, 0), "b": _kst(15, 0)}
        await conn.execute(
            text(
                "delete from golden.turns where created_at >= :a and created_at < :b "
                "or session_id in (select session_id from golden.sessions "
                "where created_at >= :a and created_at < :b)"
            ),
            span,
        )
        await conn.execute(
            text("delete from golden.sessions where created_at >= :a and created_at < :b"), span
        )
        sid = uuid.uuid4()
        await conn.execute(
            store.sessions.insert().values(
                session_id=sid, nickname=f"laya-{sid.hex[:6]}", created_at=_kst(12, 0, 1)
            )
        )
        rows = [
            ("tutor_turn", RAW_PII, _kst(12, 0, 2)),  # 00:02 KST = 전날 UTC — 서울로는 그날
            ("tutor_turn", "x = 3 인가요?", _kst(12, 23, 59)),
            ("graded", "판정 턴 글", _kst(12, 9)),  # 판정 턴은 섀도 모집단 밖
            ("tutor_turn", "전날 글", _kst(11, 23, 59)),
            ("tutor_turn", "다음 날 글", _kst(13, 0, 0)),
        ]
        for n, (kind, student, at) in enumerate(rows):
            await conn.execute(
                store.turns.insert().values(
                    session_id=sid,
                    problem_id="LF-01",
                    turn_no=n,
                    student_text=student,
                    tutor_text="t",
                    kind=kind,
                    correct=False,
                    created_at=at,
                )
            )


def test_utterances_export_is_masked_and_scoped_to_the_day() -> None:
    asyncio.run(_seed())
    data = asyncio.run(daily_report.utterances(DAY))
    assert data["day"] == "2001-03-12"
    texts = [i["text"] for i in data["items"]]
    assert len(texts) == 2  # 그날 되묻기 턴 둘(판정 턴·전날·다음 날 제외)
    dumped = json.dumps(data, ensure_ascii=False)
    for raw in ("민수", "010", "2468", "판정 턴 글", "전날 글", "다음 날 글"):
        assert raw not in dumped
    assert "[가림]" in texts[0] and "모르겠어요" in texts[0]  # 가린 뒤의 글만
    assert texts[1] == "x = 3 인가요?"
    assert set(data["items"][0]) == {"text"}  # 세션·문항 ID·시각 없음


@pytest.fixture
def laya_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in (intent_shadow.ENV_URL, intent_shadow.ENV_KEY, intent_shadow.ENV_TIMEOUT):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(intent_shadow, "_in_flight", 0)
    yield
    intent_shadow.set_client_factory(None)


def _write_input(tmp_path: Path, texts: list[str]) -> Path:
    src = tmp_path / "utt.json"
    payload = {"day": "2001-03-12", "items": [{"text": t} for t in texts]}
    src.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return src


def _assert_no_raw(lines: list[str], raws: list[str]) -> None:
    flat = "\n".join(lines)
    for raw in raws:
        assert raw not in flat
    for line in lines:
        record = json.loads(line)
        intent_shadow.IntentShadowRecord.model_validate(record)  # 실시간 섀도와 같은 모양
        assert str(record["observed_at"]).endswith(("00:00Z", "00:00+00:00"))  # 시 단위


def test_cli_with_fake_client_writes_records_without_raw_text(
    laya_env: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("GOLDEN_FAKE_LLM", raising=False)  # 실제 경로(가짜 클라이언트 주입)
    monkeypatch.setenv(intent_shadow.ENV_URL, "http://127.0.0.1:9")
    monkeypatch.setenv(intent_shadow.ENV_KEY, "test-key")
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_LAYA["responses"]["pii"])

    intent_shadow.set_client_factory(
        lambda t: httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=t)
    )
    masked = ["[가림] 이거 모르겠어요", "x = 3 인가요?", "  "]
    out_dir = tmp_path / "laya"
    assert (
        laya_batch.main(["--in", str(_write_input(tmp_path, masked)), "--out-dir", str(out_dir)])
        == 0
    )
    lines = (out_dir / "laya_2001-03-12.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2 and len(calls) == 2  # 빈 글은 레코드·호출 없음
    _assert_no_raw(lines, ["이거 모르겠어요", "x = 3 인가요?"])
    records = [json.loads(line) for line in lines]
    assert {r["laya_status"] for r in records} == {"ok"}
    assert records[0]["pii_prob"] == 1.0
    summary = json.loads(capsys.readouterr().out)
    assert summary == {
        "day": "2001-03-12",
        "records": 2,
        "by_status": {"ok": 2},
        "pii_prob_ge_0_5": 2,
    }
    # Laya에 간 것은 VM이 이미 가린 글이다(배치 입력 그대로)
    assert json.loads(calls[0].content)["state"] == masked[0]


def test_fake_mode_never_touches_network(
    laya_env: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    monkeypatch.setenv(intent_shadow.ENV_URL, "http://127.0.0.1:9")
    monkeypatch.setenv(intent_shadow.ENV_KEY, "test-key")

    def boom(timeout_s: float) -> httpx.AsyncClient:
        raise AssertionError("가짜 모드에서 Laya 클라이언트를 만들었다")

    intent_shadow.set_client_factory(boom)
    lines = asyncio.run(laya_batch.run(["[가림] 모르겠어요"]))
    assert [json.loads(line)["laya_status"] for line in lines] == ["off"]
    _assert_no_raw(lines, ["모르겠어요"])


def test_external_url_is_refused_without_call(
    laya_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GOLDEN_FAKE_LLM", raising=False)
    monkeypatch.setenv(intent_shadow.ENV_URL, "https://laya.example.com")
    monkeypatch.setenv(intent_shadow.ENV_KEY, "k")

    def boom(timeout_s: float) -> httpx.AsyncClient:
        raise AssertionError("외부 URL로 호출했다")

    intent_shadow.set_client_factory(boom)
    lines = asyncio.run(laya_batch.run(["x = 1"]))
    assert [json.loads(line)["laya_status"] for line in lines] == ["refused"]


def test_bad_input_shape_exits_2(tmp_path: Path) -> None:
    src = tmp_path / "bad.json"
    src.write_text(json.dumps({"items": [{"text": "a"}]}), encoding="utf-8")
    assert laya_batch.main(["--in", str(src), "--out-dir", str(tmp_path)]) == 2


# ---------------------------------------------------------------- 받기 키 강제 명령(허용 목록)


def _fake_docker(tmp_path: Path) -> Path:
    fake = tmp_path / "docker"
    fake.write_text(
        f'#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "{tmp_path}/args.txt"\n', encoding="utf-8"
    )
    fake.chmod(0o755)
    return fake


@pytest.mark.parametrize("request_", ["dropoffs", "utterances"])
def test_ops_pull_allows_only_two_commands(tmp_path: Path, request_: str) -> None:
    env = {
        **os.environ,
        "DOCKER_BIN": str(_fake_docker(tmp_path)),
        "SSH_ORIGINAL_COMMAND": request_,
    }
    r = subprocess.run(
        ["bash", str(_DEPLOY / "ops_pull.sh")],
        env=env,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert r.returncode == 0, r.stderr
    args = (tmp_path / "args.txt").read_text(encoding="utf-8").split("\n")
    assert args[:-1] == [
        "exec",
        "whymath-pilot-app",
        "python",
        "-m",
        "golden.pilot.ops.daily_report",
        request_,
    ]


@pytest.mark.parametrize(
    "request_", ["", "whoami", "dropoffs; rm -rf /", "utterances --date 2001-01-01", "report"]
)
def test_ops_pull_refuses_everything_else(tmp_path: Path, request_: str) -> None:
    env: dict[str, Any] = {**os.environ, "DOCKER_BIN": str(_fake_docker(tmp_path))}
    env["SSH_ORIGINAL_COMMAND"] = request_
    r = subprocess.run(
        ["bash", str(_DEPLOY / "ops_pull.sh")],
        env=env,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert r.returncode == 1
    assert b"OPS_PULL_REFUSED" in r.stderr
    assert not (tmp_path / "args.txt").exists()  # docker를 부르지 않았다
