"""S84 리허설 도우미(rehearsal.sh · rehearsal.sql) — 조건 거부·비밀 비노출·진행 표.

VM의 docker·curl은 가짜로 바꾸고, 초대 요청은 진짜 HTTP로 가짜 서버에 보내 머리글·본문을 본다.
실제 VM·메일함 확인은 Kiki 런북(`golden/reports_phase4/S84/런북.md`)이 한다.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from golden.db import get_engine
from golden.pilot.consent import full_age, today
from golden.pilot.tables import (
    assessment_result,
    guardian_consent,
    pilot_student,
    report_log,
)
from sqlalchemy import text

from golden import store

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "golden" / "pilot" / "deploy" / "rehearsal.sh"
SQL = ROOT / "golden" / "pilot" / "analysis" / "rehearsal.sql"
SECRET = "smtp://ops%40example.test:s3cret@smtp.example.test:587"
FROM = "ops@example.test"
ADMIN = "admin-token-for-test"

# 가짜 docker — 부른 인자를 남기고, DB 조회면 rows.txt를, 초대 파이썬이면 그 파이썬을 진짜로 돌린다
FAKE_DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_DIR/calls.txt"
case "$*" in
  *"up -d"*) exit "${FAKE_UP_EXIT:-0}" ;;
  *whymath-pilot-db*) cat > /dev/null; [ ! -f "$FAKE_DIR/dbdown" ] && cat "$FAKE_DIR/rows.txt" ;;
  *"--env-file $FAKE_DIR/report.env"*FINISH_BODY*) set -a; . "$FAKE_DIR/report.env"; set +a; exec "$FAKE_PY" - "${@: -1}" ;;
  *"python - "*) exec python3 - "${@: -1}" ;;
  *weekly_report*)
    # 발송이 되면 진행 표가 「끝」으로 바뀐다
    [ -f "$FAKE_DIR/after.txt" ] && cp "$FAKE_DIR/after.txt" "$FAKE_DIR/rows.txt"
    [ -n "${FAKE_DB_DIES:-}" ] && touch "$FAKE_DIR/dbdown"
    exit "${FAKE_WEEKLY_EXIT:-0}" ;;
  *OPENROUTER*) exit 1 ;;
esac
"""

# 가짜 crontab — 예약표는 cron.txt 한 장
FAKE_CRONTAB = """#!/bin/sh
if [ "$1" = "-l" ]; then cat "$FAKE_DIR/cron.txt"; else cat > "$FAKE_DIR/cron.txt"; fi
"""
DAILY = "0 7 * * * bash /opt/whymath/golden/pilot/deploy/daily_report.sh\n"


class _Invites(BaseHTTPRequestHandler):
    """초대 요청을 받아 적는 서버. 주소에 fail이 있으면 mail_sent=false로 답한다."""

    def do_POST(self) -> None:
        server: Any = self.server
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        server.got.append((self.path, self.headers["X-Pilot-Admin-Token"], body))
        ok = "fail" not in body["guardian_email"]
        out = json.dumps({"student_code": "CODE-LEAK", "mail_sent": ok}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, format: str, *args: Any) -> None:
        """테스트 출력에 접속 기록을 남기지 않는다."""


@pytest.fixture
def vm(tmp_path: Path) -> Iterator[Any]:
    """임시 폴더에 만든 가짜 VM — `.env` · report.env · 가짜 docker/curl · 초대 서버."""
    deploy = tmp_path / "golden" / "pilot" / "deploy"
    deploy.mkdir(parents=True)
    (tmp_path / "golden" / "pilot" / "analysis").mkdir()
    (tmp_path / "golden" / "pilot" / "analysis" / "rehearsal.sql").write_text("select 1")
    (deploy / ".env").write_text(
        f"PILOT_DB_PASSWORD=dbpw\nPILOT_DOMAIN=pilot.example.test\nPILOT_ADMIN_TOKEN={ADMIN}\n"
        "PILOT_BASE_URL=https://pilot.example.test\nPILOT_GUARDIAN_EMAIL_KEY=a2V5==\n"
        "PILOT_SMTP_URL=\nPILOT_MAIL_FROM=\nPILOT_MAIL_ALLOWLIST=\nGOLDEN_IMAGE_TAG=abc1234\n"
    )
    (tmp_path / "report.env").write_text(f"PILOT_SMTP_URL={SECRET}\nPILOT_MAIL_FROM={FROM}\n")
    (tmp_path / "rows.txt").write_text("")
    (tmp_path / "cron.txt").write_text(DAILY)
    for name, body in (
        ("docker", FAKE_DOCKER),
        ("curl", "#!/bin/sh\nprintf ${FAKE_HTTP:-200}\n"),
        ("crontab", FAKE_CRONTAB),
    ):
        (tmp_path / name).write_text(body)
        (tmp_path / name).chmod(0o755)
    server: Any = HTTPServer(("127.0.0.1", 0), _Invites)
    server.got = []
    threading.Thread(target=server.serve_forever, daemon=True).start()

    class Vm:
        root = tmp_path
        env_file = deploy / ".env"
        got = server.got

        def run(self, *args: str, stdin: str = "", **extra: str) -> tuple[int, str]:
            r = subprocess.run(
                ["bash", str(SCRIPT), *args],
                input=stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                check=False,
                env={
                    **os.environ,
                    "PILOT_ROOT": str(tmp_path),
                    "REPORT_ENV_FILE": str(tmp_path / "report.env"),
                    "DOCKER_BIN": str(tmp_path / "docker"),
                    "CURL_BIN": str(tmp_path / "curl"),
                    "CRONTAB_BIN": str(tmp_path / "crontab"),
                    "FAKE_DIR": str(tmp_path),
                    "FAKE_PY": sys.executable,
                    "PYTHONPATH": str(ROOT / "src" / "backend"),
                    "TZ": "Asia/Seoul",
                    "FINISH_DIR": str(tmp_path),
                    "FINISH_POLL_S": "0.1",
                    "FINISH_MAX_S": "1",
                    "FINISH_MAIL_WAIT_S": "0",
                    "HEALTH_TRIES": "1",
                    "PILOT_ADMIN_TOKEN": ADMIN,
                    "APP_URL": f"http://127.0.0.1:{server.server_port}",
                    "no_proxy": "127.0.0.1",
                    **extra,
                },
            )
            out = r.stdout + r.stderr
            # 어느 명령·어느 결과에서도 비밀과 주소는 화면에 나오지 않는다
            for leak in (
                "s3cret",
                ADMIN,
                "@example.test",
                "@other.test",
                "CODE-LEAK",
                "dbpw",
            ):
                assert leak not in out
            return r.returncode, out

        def rows(self, *ready: bool, done: bool = False, young: tuple[int, ...] = (2,)) -> None:
            lines = [
                "\t".join([str(i), "t", "t", "true" if i in young else "false", "t", "5", "0"])
                + ("\tt" if ok else "\tf")
                + ("\tt" if done else "\tf")
                + "\t-\t2027-01-04/x"
                for i, ok in enumerate(ready, 1)
            ]
            (tmp_path / "rows.txt").write_text("".join(x + "\n" for x in lines))

        def calls(self) -> str:
            path = tmp_path / "calls.txt"
            return path.read_text() if path.exists() else ""

    try:
        yield Vm()
    finally:
        server.shutdown()
        server.server_close()


def test_mail_changes_only_three_lines_and_restarts_app(vm: Any) -> None:
    before = vm.env_file.read_text().splitlines()
    rc, out = vm.run("mail", stdin="mine@other.test\n")
    assert rc == 0, out
    assert "MAIL_ENV_OK=True" in out and "TUTOR_KEY_SET=False" in out
    after = vm.env_file.read_text().splitlines()
    mail_keys = ("PILOT_SMTP_URL=", "PILOT_MAIL_FROM=", "PILOT_MAIL_ALLOWLIST=")
    assert [x for x in after if not x.startswith(mail_keys)] == [
        x for x in before if not x.startswith(mail_keys)
    ]
    assert after[-3:] == [
        f"PILOT_SMTP_URL={SECRET}",
        f"PILOT_MAIL_FROM={FROM}",
        f"PILOT_MAIL_ALLOWLIST={FROM},ops+s84-1@example.test,mine@other.test",
    ]
    assert "up -d --no-build app" in vm.calls()
    assert oct(vm.env_file.stat().st_mode & 0o777) == "0o600"
    assert [p.name for p in vm.env_file.parent.iterdir()] == [".env"]  # 임시 파일이 남지 않는다


def test_mail_without_second_address_uses_alias(vm: Any) -> None:
    assert vm.run("mail", stdin="\n")[0] == 0
    expected = f"{FROM},ops+s84-1@example.test,ops+s84-2@example.test\n"
    assert vm.env_file.read_text().endswith(expected)
    assert vm.run("mail", stdin="\n")[0] == 0  # 두 번 돌려도 줄이 늘지 않는다
    assert vm.env_file.read_text().count("PILOT_SMTP_URL=") == 1


@pytest.mark.parametrize("broken", ["address", "report", "from", "admin", "health"])
def test_mail_refuses_when_not_ready(vm: Any, broken: str) -> None:
    extra: dict[str, str] = {}
    if broken == "report":
        (vm.root / "report.env").write_text("PILOT_SMTP_URL=\n")
    if broken == "from":
        (vm.root / "report.env").write_text(f"PILOT_SMTP_URL={SECRET}\nPILOT_MAIL_FROM=ops\n")
    if broken == "admin":
        vm.env_file.write_text(vm.env_file.read_text().replace(ADMIN, ""))
    if broken == "health":
        extra["FAKE_HTTP"] = "502"
    before = vm.env_file.read_text()
    rc, out = vm.run("mail", stdin="주소아님\n" if broken == "address" else "\n", **extra)
    assert rc == 1 and "MAIL_ENV_OK=True" not in out
    if broken != "health":  # 서버가 뜨지 않은 경우만 파일이 이미 바뀌어 있다
        assert "MAIL_REFUSED=True" in out
        assert vm.env_file.read_text() == before and "up -d" not in vm.calls()


def test_mail_again_keeps_addresses_once_invited(vm: Any) -> None:
    """초대가 나간 뒤 다시 돌려도 주소가 바뀌지 않는다(바뀌면 참여 코드 메일이 막힌다)."""
    assert vm.run("mail", stdin="mine@other.test\n")[0] == 0
    before = vm.env_file.read_text()
    vm.rows(False, False)
    rc, out = vm.run("mail", stdin="\n")
    assert rc == 0 and "ADDRESSES_KEPT=True" in out
    assert vm.env_file.read_text() == before


def test_mail_says_settings_changed_when_restart_fails(vm: Any) -> None:
    rc, out = vm.run("mail", stdin="\n", FAKE_UP_EXIT="1")
    assert rc == 1 and "설정은 바꿨지만" in out and "MAIL_REFUSED" not in out


def test_status_passes_only_with_both_age_paths(vm: Any) -> None:
    for young, expected in (((2,), "True"), ((), "False"), ((1, 2), "False")):
        vm.rows(True, True, done=True, young=young)
        assert f"REHEARSAL_PASS={expected}" in vm.run("status")[1]
    vm.rows(True, True, done=False)
    assert "REHEARSAL_PASS=False" in vm.run("status")[1]


def test_invite_sends_two_rehearsal_invites_without_printing_code(vm: Any) -> None:
    assert vm.run("mail", stdin="mine@other.test\n")[0] == 0
    rc, out = vm.run("invite")
    assert rc == 0 and "INVITE_OK=True" in out
    assert vm.got == [
        ("/pilot/invite", ADMIN, {"guardian_email": to, "cohort": "rehearsal"})
        for to in ("ops+s84-1@example.test", "mine@other.test")
    ]


def test_invite_refuses_duplicates_but_allows_one_number(vm: Any) -> None:
    assert "INVITE_REFUSED=True" in vm.run("invite")[1]  # 메일 설정 전
    assert vm.run("mail", stdin="\n")[0] == 0
    vm.rows(False, False)
    rc, out = vm.run("invite")
    assert rc == 1 and "INVITE_REFUSED=True" in out and vm.got == []
    assert "INVITE_REFUSED=True" in vm.run("invite", "3")[1]
    assert vm.run("invite", "2")[0] == 0
    assert [g[2]["guardian_email"] for g in vm.got] == ["ops+s84-2@example.test"]


def test_invite_reports_mail_failure(vm: Any) -> None:
    assert vm.run("mail", stdin="fail@other.test\n")[0] == 0
    rc, out = vm.run("invite")
    assert rc == 1 and "INVITE_1_OK=True" in out and "INVITE_OK=False" in out


def test_weekly_runs_only_when_both_students_are_ready(vm: Any) -> None:
    for ready in ((), (True,), (True, False)):
        vm.rows(*ready)
        rc, out = vm.run("weekly")
        assert rc == 1 and "WEEKLY_REFUSED=True" in out
    assert "weekly_report" not in vm.calls()
    vm.rows(True, True)
    rc, out = vm.run("weekly", FAKE_WEEKLY_EXIT="1")
    # S81 시험 학생 때문에 전체가 1로 끝나도 그 값을 숨기지 않고 표를 이어서 보여 준다
    assert "WEEKLY_EXIT=1" in out and "REHEARSAL_DONE=0/2" in out
    vm.rows(True, True, done=True)  # 이미 보냈으면 두 번 보내지 않는다
    assert "WEEKLY_REFUSED=True" in vm.run("weekly")[1]
    assert vm.calls().count("weekly_report") == 1


@pytest.fixture
def finish_vm(vm: Any, sink: Any) -> Any:
    """결과 메일이 진짜 SMTP 대화로 가짜 수신기에 도착하는 VM. 두 학생이 준비된 상태로 시작한다."""
    host, port = sink.server_address[:2]
    (vm.root / "report.env").write_text(
        f"PILOT_SMTP_URL=smtp+plain://{host}:{port}\nPILOT_MAIL_FROM={FROM}\n"
        f"PILOT_REPORT_MAIL_TO={FROM}\nPILOT_MAIL_ALLOWLIST={FROM}\n"
    )
    vm.rows(True, True, done=True)
    (vm.root / "rows.txt").rename(vm.root / "after.txt")
    vm.rows(True, True)
    vm.mails = sink.messages
    vm.cron = vm.root / "cron.txt"
    return vm


def test_finish_run_sends_judges_schedules_and_mails(finish_vm: Any) -> None:
    rc, out = finish_vm.run("finish-run", FAKE_WEEKLY_EXIT="1")
    assert rc == 0, out
    assert "FINISH_RESULT=달성" in out and "FINISH_MAIL_SENT=True" in out
    cron = finish_vm.cron.read_text()
    assert cron.startswith(DAILY) and cron.count("golden.pilot.weekly_report") == 1
    assert "0 18 * * 5 docker exec whymath-pilot-app" in cron
    [message] = finish_vm.mails
    body = message.get_content()
    assert message["Subject"] == "[WhyMath] S84 리허설 서버 결과 — 달성" and message["To"] == FROM
    for line in (
        "REHEARSAL_PASS=True",
        "CRON_WEEKLY=1 CRON_DAILY=1",
        "WEEKLY_EXIT=1",
        "TUTOR_KEY_SET=False",
    ):
        assert line in body
    assert "@" not in body  # 본문에 주소가 없다
    # 다시 돌리면 이미 된 단계(발송·예약)를 되풀이하지 않는다
    assert finish_vm.run("finish-run")[0] == 0
    assert finish_vm.cron.read_text() == cron and finish_vm.calls().count("weekly_report") == 1


def test_finish_run_waits_until_both_are_ready(finish_vm: Any) -> None:
    finish_vm.rows(True, False)
    ready = "".join(
        x.replace("\tf\tf\t", "\tt\tf\t")
        for x in (finish_vm.root / "rows.txt").read_text().splitlines(keepends=True)
    )
    threading.Timer(1.0, (finish_vm.root / "rows.txt").write_text, [ready]).start()
    rc, out = finish_vm.run("finish-run", FINISH_MAX_S="30")
    assert rc == 0 and "FINISH_RESULT=달성" in out


@pytest.mark.parametrize(
    "case", ["timeout", "same_age", "not_sent", "one_sent", "db_dies", "no_daily"]
)
def test_finish_run_reports_failure_with_reason(finish_vm: Any, case: str) -> None:
    reason = {
        "timeout": "준비된 학생 1/2",
        "same_age": "한 명씩이 아니다",
        "not_sent": "두 명 모두에게 나가지 않았다",
        "one_sent": "한 명에게만 나가 있다",
        "db_dies": "판정하지 못했다",
        "no_daily": "CRON_REFUSED=True",
    }[case]
    if case == "timeout":
        finish_vm.rows(True, False)
    if case == "same_age":
        finish_vm.rows(True, True, young=(1, 2))
    if case == "not_sent":
        (finish_vm.root / "after.txt").unlink()
    if case == "one_sent":  # 이미 받은 학생에게 또 보내지 않는다
        rows = (finish_vm.root / "after.txt").read_text().splitlines(keepends=True)
        rows[1] = rows[1].replace("\tt\tt\t-", "\tt\tf\t-")
        (finish_vm.root / "rows.txt").write_text("".join(rows))
    if case == "no_daily":
        finish_vm.cron.write_text("")
    before = finish_vm.cron.read_text()
    extra = {"FAKE_DB_DIES": "1"} if case == "db_dies" else {}
    out = finish_vm.run("finish-run", **extra)[1]
    assert "FINISH_RESULT=미달" in out and reason in out
    assert reason in finish_vm.mails[0].get_content()
    assert finish_vm.cron.read_text() == before  # 미달이면 예약표를 바꾸지 않는다
    if case in ("timeout", "same_age", "one_sent"):
        assert "weekly_report" not in finish_vm.calls()


def test_finish_run_says_when_mail_failed(finish_vm: Any) -> None:
    env = finish_vm.root / "report.env"
    env.write_text(
        env.read_text().replace(f"PILOT_MAIL_ALLOWLIST={FROM}", "PILOT_MAIL_ALLOWLIST=x")
    )
    rc, out = finish_vm.run("finish-run")
    assert rc == 1 and "FINISH_MAIL_SENT=False" in out
    assert out.count("FINISH_MAIL_ERROR=RecipientNotAllowedError") == 3


@pytest.mark.parametrize("broken", ["zone", "to", "daily", "invites", "lock"])
def test_finish_refuses_before_waiting(finish_vm: Any, broken: str) -> None:
    extra = {"TZ": "UTC"} if broken == "zone" else {}
    if broken == "to":
        (finish_vm.root / "report.env").write_text("PILOT_SMTP_URL=x\n")
    if broken == "daily":
        finish_vm.cron.write_text("")
    if broken == "invites":
        finish_vm.rows(True)
    if broken == "lock":  # 잠금 자리에 못 쓰는 것이 있으면 「이미 돌고 있다」가 아니다
        extra["FINISH_DIR"] = str(finish_vm.root / "없는폴더")
    rc, out = finish_vm.run("finish", **extra)
    assert rc == 1 and "FINISH_REFUSED=True" in out and "FINISH_STARTED" not in out
    assert not (finish_vm.root / "whymath-rehearsal-finish.log").exists()


def test_finish_keeps_running_after_the_window_closes(finish_vm: Any) -> None:
    finish_vm.rows(True, False)
    log = finish_vm.root / "whymath-rehearsal-finish.log"
    assert "FINISH_STARTED=True" in finish_vm.run("finish", FINISH_MAX_S="6")[1]
    # 부른 셸은 끝났다. 다시 불러도 하나 더 띄우지 않는다
    assert "이미 돌고 있다" in finish_vm.run("finish", FINISH_MAX_S="6")[1]
    for _ in range(100):
        if "FINISH_MAIL_SENT" in log.read_text(encoding="utf-8"):
            break
        time.sleep(0.2)
    text_log = log.read_text(encoding="utf-8")
    assert text_log.count("FINISH_WAITING=True") == 1 and "FINISH_RESULT=미달" in text_log
    assert len(finish_vm.mails) == 1


async def _seed_and_query() -> list[dict[str, Any]]:
    """리허설 3명(끝남 · 문항 4개 · 리포트 못 받음) + 다른 코호트 1명."""
    await store.ensure_schema()
    now = datetime.now(UTC)
    async with get_engine().begin() as conn:
        for no, (cohort, birth, problems, weekly) in enumerate(
            [
                ("rehearsal", "2012-06", 5, True),
                ("rehearsal", "2013-06", 4, True),
                ("rehearsal", "2013-06", 5, False),
                ("S81-test", "2012-06", 5, True),
            ]
        ):
            cid, sid, session = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            nick = f"rh-{sid.hex[:10]}"
            await conn.execute(
                guardian_consent.insert().values(
                    consent_id=cid,
                    guardian_email_enc=b"x",
                    guardian_email_nonce=b"x",
                    token=cid.hex,
                    student_code=cid.hex,
                    withdraw_token=cid.hex,
                    cohort=cohort,
                    consented_at=now,
                    student_id=sid,
                    created_at=datetime(2027, 1, 4, no, tzinfo=UTC),
                )
            )
            await conn.execute(
                pilot_student.insert().values(
                    student_id=sid,
                    nickname=nick,
                    birth_ym=birth,
                    cohort=cohort,
                    consent_id=cid,
                    agreed_at=now,
                )
            )
            await conn.execute(
                assessment_result.insert().values(
                    assessment_id=uuid.uuid4(),
                    student_id=sid,
                    phase="pre",
                    form="A",
                    finished_at=now,
                    score=5,
                )
            )
            await conn.execute(
                store.sessions.insert().values(
                    session_id=session, nickname=nick, unit="linear_fn", created_at=now
                )
            )
            # 같은 문항을 두 번 판정해도 한 문항으로 센다(마지막 하나는 되풀이)
            for turn, n in enumerate([*range(problems), 0]):
                await conn.execute(
                    store.turns.insert().values(
                        session_id=session,
                        problem_id=f"LF-{n:02d}",
                        turn_no=turn,
                        student_text="x",
                        tutor_text="y",
                        kind="graded",
                        correct=True,
                    )
                )
            if weekly:
                await conn.execute(
                    report_log.insert().values(kind="weekly", consent_id=cid, status="sent")
                )
        await conn.execute(
            report_log.insert().values(
                kind="weekly", consent_id=cid, status="failed", error_type="다른코호트"
            )
        )
    async with get_engine().connect() as conn:
        rows = (await conn.execute(text(SQL.read_text(encoding="utf-8")))).mappings().all()
    return [dict(r) for r in rows]


def test_rehearsal_sql_counts_only_rehearsal_cohort(pilot_env: object) -> None:
    rows = asyncio.run(_seed_and_query())
    assert [(r["no"], r["graded"], r["ready"], r["done"]) for r in rows] == [
        (1, 5, True, True),
        (2, 4, False, False),
        (3, 5, True, False),
    ]
    expected = [str(full_age(b, today()) < 14).lower() for b in ("2012-06", "2013-06", "2013-06")]
    assert [r["under14"] for r in rows] == expected
    assert all(r["mail_errors"] == "-" for r in rows)
    # 개인정보 열이 없다 — 열 이름 전체를 못 박는다(rehearsal.sh의 awk 열 번호도 이 순서다)
    assert (
        list(rows[0])
        == (
            "no consented onboarded under14 pre_done graded weekly_sent ready done "
            "mail_errors session_ids"
        ).split()
    )
    assert "rh-" not in str(rows)
