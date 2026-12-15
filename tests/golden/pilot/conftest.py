"""파일럿(4단계) 테스트 공통 — 테스트 전용 SMTP 수신기와 파일럿 환경변수.

수신기는 받은 메일을 메모리에 쌓기만 한다(밖으로 보내지 않는다). 실제 메일함 수신 확인은
Kiki 런북(`golden/reports_phase4/S79/런북.md`)이 한다.
"""

from __future__ import annotations

import asyncio
import base64
import socketserver
import threading
from collections.abc import Iterator
from email import message_from_bytes, policy
from email.message import EmailMessage
from typing import Any

import pytest
from sqlalchemy import text

# 테스트 전용 고정 키(시크릿 아님 — 0x07 32바이트). 실행마다 같은 키라 남은 행도 복호된다.
TEST_KEY = base64.b64encode(bytes([7]) * 32).decode()
ADMIN = "test-admin-token"
BASE = "https://pilot.example.test"


class _Sink(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.messages: list[EmailMessage] = []


class _Handler(socketserver.StreamRequestHandler):
    """SMTP 최소 대화 — EHLO/MAIL/RCPT/DATA/QUIT만 안다."""

    def handle(self) -> None:
        server: Any = self.server

        def say(line: str) -> None:
            self.wfile.write((line + "\r\n").encode())

        say("220 sink")
        data: list[bytes] | None = None
        while line := self.rfile.readline():
            if data is not None:
                if line in (b".\r\n", b".\n"):
                    msg = message_from_bytes(b"".join(data), policy=policy.default)
                    server.messages.append(msg)
                    data = None
                    say("250 ok")
                else:
                    data.append(line[1:] if line.startswith(b"..") else line)
                continue
            cmd = line.decode("ascii", "replace").strip().upper()
            if cmd.startswith("EHLO"):
                say("250-sink")
                say("250 8BITMIME")
            elif cmd.startswith("DATA"):
                say("354 go")
                data = []
            elif cmd.startswith("QUIT"):
                say("221 bye")
                return
            else:
                say("250 ok")


@pytest.fixture
def sink() -> Iterator[_Sink]:
    """테스트마다 새 수신기(빈 포트)."""
    server = _Sink()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


async def _truncate() -> None:
    from golden.db import get_engine
    from golden.pilot.tables import ensure_pilot_schema

    await ensure_pilot_schema()
    async with get_engine().begin() as conn:
        await conn.execute(
            text("TRUNCATE golden.guardian_consent, golden.pilot_student, golden.report_log")
        )


@pytest.fixture
def pilot_env(monkeypatch: pytest.MonkeyPatch, sink: _Sink) -> _Sink:
    """파일럿 환경변수 + 빈 파일럿 표(테스트 DB). 수신기를 돌려준다."""
    host, port = sink.server_address[:2]
    monkeypatch.setenv("PILOT_GUARDIAN_EMAIL_KEY", TEST_KEY)
    monkeypatch.setenv("PILOT_ADMIN_TOKEN", ADMIN)
    monkeypatch.setenv("PILOT_BASE_URL", BASE)
    monkeypatch.setenv("PILOT_SMTP_URL", f"smtp+plain://{host}:{port}")
    monkeypatch.setenv("PILOT_MAIL_FROM", "pilot@example.test")
    monkeypatch.delenv("PILOT_MAIL_ALLOWLIST", raising=False)
    asyncio.run(_truncate())
    return sink
