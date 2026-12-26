"""S85 VM 도우미(ai_cohort.sh · ai_cohort.sql) — 관문 거부·이어서 초대·비밀 비노출·건수 쿼리·결과 메일.

VM의 docker·curl은 가짜로 바꾸고, 초대는 진짜 HTTP로 가짜 서버에 보내 본문을 본다. 결과 메일은
진짜 `golden.pilot.mail`로 가짜 수신기에 보낸다. 실제 VM은 S84 판정 go 뒤 Kiki 런북이 한다.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from golden.db import get_engine
from golden.pilot.tables import (
    assessment_result,
    guardian_consent,
    pilot_student,
    report_log,
)
from sqlalchemy import text

from golden import store

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "golden" / "pilot" / "deploy" / "ai_cohort.sh"
SQL = ROOT / "golden" / "pilot" / "analysis" / "ai_cohort.sql"
ORDER_SQL = SQL.with_name("ai_consent_order.sql")
COHORT = ROOT / "golden" / "pilot" / "recruitment" / "ai_cohort.json"
FROM = "ops@example.test"
ADMIN = "admin-token-for-test"
KEY_NAME = "WHYMATH_OPENROUTER_API_KEY"
GOOD_KEY = "sk-or-v1-" + "a1" * 32
KEPT = f"{FROM},ops+s84-1@example.test,ops+s84-2@example.test"
GO = "# S84 보고\n\n> **판정: go** — 리허설 통과\n"

# 가짜 docker — 초대가 성공할 때마다 n을 하나 올리고, 건수 쿼리에는 그 n을 초대 수로 낸다
FAKE_DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_DIR/calls.txt"
case "$*" in
  *"up -d"*) cp "$FAKE_DIR/golden/pilot/deploy/.env" "$FAKE_DIR/app.env"; exit "${FAKE_UP_EXIT:-0}" ;;
  *"whymath-pilot-db"*"https://"*) cat > /dev/null; cat "$FAKE_DIR/codes.json" ;;
  *whymath-pilot-db*) q="$(cat)"; [[ -z "${FAKE_DB_DOWN:-}" ]] || exit 1
    case "$q" in *s85-probe*) printf "${FAKE_ORDER:-5\\t1\\t1}\\n"; exit ;; esac
    if [[ -f "$FAKE_DIR/counts" ]]; then cat "$FAKE_DIR/counts"
      [[ -z "${FAKE_AFTER:-}" ]] || printf "$FAKE_AFTER\\n" > "$FAKE_DIR/counts"; exit; fi
    printf '%s\\t18\\t3\\t0\\t17\\t0\\t2\\n' "$(cat "$FAKE_DIR/n")" ;;
  *COHORT_TO*) "$FAKE_PY" - "${@: -1}" || exit 1; echo $(( $(cat "$FAKE_DIR/n") + 1 )) > "$FAKE_DIR/n" ;;
  *COHORT_BODY*) exec "$FAKE_PY" - ;;
  # 튜터 확인: 진짜 튜터 코드를 돌린다. -e로 넘기지 않으면 키는 마지막으로 띄운 앱의 환경에서 온다
  *whymath-pilot-app*) case "$*" in *WHYMATH_OPENROUTER_API_KEY*) ;; *)
      WHYMATH_OPENROUTER_API_KEY="$(grep ^WHYMATH_OPENROUTER "$FAKE_DIR/app.env" | cut -d= -f2)"
      export WHYMATH_OPENROUTER_API_KEY ;; esac
    exec "$FAKE_PY" - ;;
esac
"""


class _Invites(BaseHTTPRequestHandler):
    """초대 요청을 받아 적는 서버. `fail_at`번째 요청은 메일 실패로 답한다."""

    def do_POST(self) -> None:
        server: Any = self.server
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.path == "/v1/chat/completions":  # 가짜 OpenRouter — 맞는 키에만 답한다
            server.tutor.append(body)
            good = self.headers["Authorization"] == f"Bearer {GOOD_KEY}"
            self.send_response(200 if good else 401)
            self.end_headers()
            reply = {"choices": [{"message": {"content": "무엇을 구하는 문제일까?"}}]}
            self.wfile.write(json.dumps(reply if good else {"error": "no"}).encode())
            return
        server.got.append((self.path, self.headers["X-Pilot-Admin-Token"], body))
        if self.path == "/pilot/onboard":  # 확인용 초대의 등록 시도 — 서버는 막아야 한다
            status, detail = server.onboard
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps({"detail": detail}).encode())
            return
        ok = len(server.got) != server.fail_at
        if body["cohort"] == "s85-probe":  # 허용 목록 밖의 주소라 메일이 나가지 않는다
            ok = server.probe_mailed
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"student_code": "CODE-LEAK", "mail_sent": ok}).encode())

    def log_message(self, format: str, *args: Any) -> None:
        """테스트 출력에 접속 기록을 남기지 않는다."""


@pytest.fixture
def vm(tmp_path: Path) -> Iterator[Any]:
    """임시 폴더에 만든 가짜 VM — S84 go · 리허설 통과 · 메일 설정까지 된 상태."""
    deploy = tmp_path / "golden" / "pilot" / "deploy"
    deploy.mkdir(parents=True)
    (tmp_path / "golden" / "pilot" / "analysis").mkdir()
    (tmp_path / "golden" / "pilot" / "analysis" / "ai_cohort.sql").write_text("select 1")
    (tmp_path / "golden" / "pilot" / "analysis" / "ai_consent_order.sql").write_text("s85-probe")
    report = tmp_path / "golden" / "reports_phase4" / "S84" / "보고.md"
    report.parent.mkdir(parents=True)
    report.write_text(GO, encoding="utf-8")
    (deploy / "rehearsal.sh").write_text('echo "REHEARSAL_PASS=${FAKE_PASS:-True}"\n')
    (deploy / ".env").write_text(
        f"PILOT_DB_PASSWORD=dbpw\nPILOT_DOMAIN=pilot.example.test\nPILOT_ADMIN_TOKEN={ADMIN}\n"
        f"PILOT_BASE_URL=https://pilot.example.test/\nPILOT_MAIL_FROM={FROM}\n"
        f"PILOT_MAIL_ALLOWLIST={KEPT}\nGOLDEN_IMAGE_TAG=abc1234\n"
    )
    (tmp_path / "report.env").write_text("PILOT_REPORT_MAIL_TO=x\n")
    (tmp_path / "n").write_text("0\n")
    (tmp_path / "codes.json").write_text('{"students": "CODE-LEAK"}\n')
    for name, body in (("docker", FAKE_DOCKER), ("curl", "#!/bin/sh\nprintf ${FAKE_HTTP:-200}\n")):
        (tmp_path / name).write_text(body)
        (tmp_path / name).chmod(0o755)
    server: Any = HTTPServer(("127.0.0.1", 0), _Invites)
    server.got, server.fail_at, server.tutor = [], 0, []
    server.probe_mailed = False
    server.onboard = (403, "만 14세 미만은 보호자 동의가 끝나야 시작할 수 있어요")
    threading.Thread(target=server.serve_forever, daemon=True).start()

    class Vm:
        root = tmp_path
        env_file = deploy / ".env"
        s84 = report
        web = server

        def run(
            self, *args: str, leak_ok: bool = False, stdin: str = "", **extra: str
        ) -> tuple[int, str]:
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
                    "FAKE_DIR": str(tmp_path),
                    "FAKE_PY": sys.executable,
                    "PYTHONPATH": str(ROOT / "src" / "backend"),
                    "HEALTH_TRIES": "1",
                    "PILOT_ADMIN_TOKEN": ADMIN,
                    "APP_URL": f"http://127.0.0.1:{server.server_port}",
                    "no_proxy": "127.0.0.1",
                    "GOLDEN_FAKE_LLM": "",
                    KEY_NAME: "",
                    "WHYMATH_OPENROUTER_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
                    **extra,
                },
            )
            out = r.stdout + r.stderr
            # 어느 명령·어느 결과에서도 비밀과 주소는 화면에 나오지 않는다(codes의 파일 출력만 예외)
            if not leak_ok:
                for leak in (ADMIN, "@example.test", "CODE-LEAK", "dbpw", "sk-or", "a1a1"):
                    assert leak not in out
            return r.returncode, out

        def calls(self) -> str:
            path = tmp_path / "calls.txt"
            return path.read_text() if path.exists() else ""

    try:
        yield Vm()
    finally:
        server.shutdown()
        server.server_close()


def _aliases(first: int = 1) -> list[str]:
    return [f"ops+s85-{n:02d}@example.test" for n in range(first, 21)]


def test_invite_sends_twenty_in_order_and_only_once(vm: Any) -> None:
    before = vm.env_file.read_text().splitlines()
    rc, out = vm.run("invite")
    assert rc == 0 and "INVITE_OK=True invited=20/20" in out, out
    assert vm.web.got == [
        ("/pilot/invite", ADMIN, {"guardian_email": to, "cohort": "ai"}) for to in _aliases()
    ]
    # 허용 목록 한 줄만 바뀌고, 있던 주소는 남는다
    after = vm.env_file.read_text().splitlines()
    key = "PILOT_MAIL_ALLOWLIST="
    assert [x for x in after if not x.startswith(key)] == [
        x for x in before if not x.startswith(key)
    ]
    assert [x for x in after if x.startswith(key)] == [key + ",".join([KEPT, *_aliases()])]
    assert oct(vm.env_file.stat().st_mode & 0o777) == "0o600"
    assert len(list(vm.env_file.parent.glob(".env*"))) == 1  # 임시 파일이 남지 않는다
    # 다시 돌려도 더 보내지 않고 설정도 그대로다
    assert vm.run("invite")[0] == 0
    assert len(vm.web.got) == 20 and vm.env_file.read_text().splitlines() == after


def test_invite_continues_after_a_failure(vm: Any) -> None:
    """메일 실패로 멈추면 그 번호의 행은 남는다 — 다시 돌리면 다음 번호부터 이어진다."""
    vm.web.fail_at = 8
    rc, out = vm.run("invite")
    assert rc == 1 and "INVITE_8_OK=False" in out and "8번에서 멈췄다" in out
    assert len(vm.web.got) == 8
    (vm.root / "n").write_text("8\n")  # 서버는 메일이 실패해도 초대 행을 이미 적었다
    assert vm.run("invite")[0] == 0
    assert [g[2]["guardian_email"] for g in vm.web.got[8:]] == _aliases(9)


def test_invite_restarts_app_again_when_restart_failed(vm: Any) -> None:
    """설정 파일만 바뀌고 앱이 안 떴으면 초대를 보내지 않고, 다음 실행이 앱 띄우기부터 다시 한다."""
    rc, out = vm.run("invite", FAKE_UP_EXIT="1")
    assert rc == 1 and "앱을 다시 띄우지 못했다" in out and vm.web.got == []
    assert _aliases()[0] in vm.env_file.read_text()  # 파일은 이미 바뀌었다
    assert vm.run("invite")[0] == 0
    assert vm.calls().count("up -d") == 2 and len(vm.web.got) == 20


@pytest.mark.parametrize(
    "line",
    ["판정: go", "> **판정: go — 두 명 완료**", "**판정:go**", "판정: go+수정 1건"],
)
def test_gate_accepts_go_line(vm: Any, line: str) -> None:
    vm.s84.write_text(f"# 보고\n\n{line}\n", encoding="utf-8")
    assert vm.run("invite")[0] == 0


@pytest.mark.parametrize(
    "report",
    [
        "# 보고\n",
        "판정: no-go\n",
        "판정: go / no-go\n",  # 아직 고르지 않은 틀
        "판정: good\n",
        "S85는 `판정: go`가 적힌 뒤에 연다\n",  # 본문 속 글자
        None,
    ],
)
def test_gate_refuses_without_go(vm: Any, report: str | None) -> None:
    if report is None:
        vm.s84.unlink()
    else:
        vm.s84.write_text(report, encoding="utf-8")
    before = vm.env_file.read_text()
    rc, out = vm.run("invite")
    assert rc == 1 and "INVITE_REFUSED=True" in out
    assert vm.web.got == [] and vm.env_file.read_text() == before


@pytest.mark.parametrize(
    ("broken", "why"),
    [
        ("rehearsal", "리허설 표가 통과가 아니다"),
        ("db", "진행 건수를 읽지 못했다"),
        ("stranger", "이 스크립트가 보내지 않은"),
        ("toomany", "20건보다 많다"),
        ("allow", "허용 목록이 비어 있다"),
        ("health", "앱이 다시 뜨지 않았다"),
    ],
)
def test_invite_refuses_when_not_ready(vm: Any, broken: str, why: str) -> None:
    extra: dict[str, str] = {}
    if broken == "rehearsal":
        extra["FAKE_PASS"] = "False"
    if broken == "db":
        extra["FAKE_DB_DOWN"] = "1"
    if broken == "stranger":  # 이 스크립트가 만들지 않은 ai 초대 — 번호가 학생과 어긋난다
        (vm.root / "n").write_text("1\n")
    if broken == "toomany":
        (vm.root / "n").write_text("21\n")
        vm.env_file.write_text(vm.env_file.read_text().replace(KEPT, ",".join([KEPT, *_aliases()])))
    if broken == "allow":
        vm.env_file.write_text(vm.env_file.read_text().replace(KEPT, ""))
    if broken == "health":
        extra["FAKE_HTTP"] = "502"
    rc, out = vm.run("invite", **extra)
    assert rc == 1 and "INVITE_REFUSED=True" in out and why in out and vm.web.got == []


# ---------------------------------------------------------------- 튜터 AI 키


def test_key_is_tried_then_saved_and_reaches_the_app_with_invite(vm: Any) -> None:
    """키가 통하는 것을 본 뒤에만 넣고, 앱은 초대 때 한 번만 다시 띄운다."""
    before = vm.env_file.read_text().splitlines()
    assert "TUTOR_KEY_NEEDED=True" in vm.run("key", "check")[1]
    rc, out = vm.run("key", stdin=f"\ufeff{GOOD_KEY}\r\n")  # Windows가 보낸 줄 모양
    assert rc == 0 and "TUTOR_KEY_OK=True" in out, out
    assert vm.env_file.read_text().splitlines() == [*before, f"{KEY_NAME}={GOOD_KEY}"]
    assert oct(vm.env_file.stat().st_mode & 0o777) == "0o600"
    assert len(vm.web.tutor) == 1 and "up -d" not in vm.calls()
    assert "잘 모르겠어요" in json.dumps(vm.web.tutor, ensure_ascii=False)  # 정해 둔 글만 보낸다
    # 이미 있으면 묻지도, 부르지도, 바꾸지도 않는다
    assert "TUTOR_KEY_NEEDED=False" in vm.run("key", "check")[1]
    assert vm.run("key", stdin="sk-or-v1-" + "b" * 64)[0] == 0
    assert vm.env_file.read_text().count(GOOD_KEY) == 1 and len(vm.web.tutor) == 1
    # 초대가 허용 목록과 키를 한 번에 앱에 넣는다
    assert vm.run("invite")[0] == 0 and vm.calls().count("up -d") == 1
    assert GOOD_KEY in (vm.root / "app.env").read_text()
    assert GOOD_KEY not in vm.calls()  # 명령 인자에 남지 않는다


@pytest.mark.parametrize(
    ("stdin", "extra", "why"),
    [
        ("sk-or-v1-" + "b" * 64 + "\n", {}, "튜터가 답하지 않는다"),
        (GOOD_KEY + "\n", {"GOLDEN_FAKE_LLM": "1"}, "가짜 모드라"),
        ("", {}, "키 모양이 아니다"),
        ("\n", {}, "키 모양이 아니다"),
        (GOOD_KEY + "$(id)\n", {}, "키 모양이 아니다"),
    ],
)
def test_bad_key_is_never_saved(vm: Any, stdin: str, extra: dict[str, str], why: str) -> None:
    before = vm.env_file.read_text()
    rc, out = vm.run("key", stdin=stdin, **extra)
    assert rc == 1 and "KEY_REFUSED=True" in out and why in out
    assert vm.env_file.read_text() == before
    assert "TUTOR_KEY_NEEDED=True" in vm.run("key", "check")[1]  # 다음에 다시 묻는다


def test_key_refuses_when_env_file_is_unreadable(vm: Any) -> None:
    """환경 파일이 비었으면 키 한 줄짜리 새 파일로 갈아 끼우지 않는다."""
    vm.env_file.write_text("")
    for args in (("key", "check"), ("key",)):
        rc, out = vm.run(*args, stdin=GOOD_KEY + "\n")
        assert rc == 1 and "환경 파일을 읽을 수 없다" in out
    assert vm.env_file.read_text() == "" and vm.web.tutor == []


def test_key_refuses_an_app_without_masking(vm: Any, tmp_path: Path) -> None:
    """개인정보 가리기가 없는 앱에는 키를 넣지 않는다(키가 있으면 학생 글이 클라우드로 간다)."""
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(
        "from golden.pilot import mask\nmask.mask = lambda text: text\n"
    )
    before = vm.env_file.read_text()
    path = f"{site}:{ROOT / 'src' / 'backend'}"
    rc, out = vm.run("key", stdin=GOOD_KEY + "\n", PYTHONPATH=path)
    assert rc == 1 and "개인정보 가리기가 없다" in out
    assert vm.env_file.read_text() == before and vm.web.tutor == []


def test_key_waits_for_s84(vm: Any) -> None:
    vm.s84.write_text("판정: go / no-go\n", encoding="utf-8")
    for args in (("key", "check"), ("key",)):
        rc, out = vm.run(*args, stdin=GOOD_KEY + "\n")
        assert rc == 1 and "KEY_REFUSED=True" in out and "NEEDED" not in out
    assert vm.web.tutor == []


def test_late_key_reaches_the_app_after_all_invites(vm: Any) -> None:
    """초대 20건이 끝난 뒤에 키를 넣어도, 다시 돌린 invite가 앱에 넣는다."""
    assert vm.run("invite")[0] == 0
    assert vm.run("key", stdin=GOOD_KEY + "\n")[0] == 0
    assert vm.run("invite")[0] == 0
    assert GOOD_KEY in (vm.root / "app.env").read_text() and len(vm.web.got) == 20


def test_report_tells_whether_tutor_answers(vm: Any, pilot_env: Any) -> None:
    """설정 파일이 아니라 돌고 있는 앱의 키로 확인한다."""
    to = {"PILOT_REPORT_MAIL_TO": "kiki@example.com"}
    assert vm.run("invite")[0] == 0
    assert vm.run("key", stdin=GOOD_KEY + "\n")[0] == 0  # 앱에는 아직 안 들어갔다
    rc, out = vm.run("report", "5", "0", **to)
    assert rc == 0 and "TUTOR_LIVE=False" in out, out
    assert vm.run("invite")[0] == 0
    assert "TUTOR_LIVE=True" in vm.run("report", "5", "0", **to)[1]
    first, second = (m.get_content() for m in pilot_env.messages)
    assert "TUTOR_KEY_SET=True\nTUTOR_LIVE=False" in first and "TUTOR_LIVE=True" in second
    assert "sk-or" not in first + second


def test_codes_go_to_pipe_but_never_to_terminal(vm: Any) -> None:
    rc, out = vm.run("codes", leak_ok=True)
    assert rc == 0 and "CODE-LEAK" in out
    # 주소 끝의 '/'는 떼고 넘긴다(링크에 //가 생기지 않게)
    assert "sh https://pilot.example.test\n" in vm.calls()
    (vm.root / "codes.json").write_text("")
    refused = subprocess.run(
        ["bash", str(SCRIPT), "codes"],
        capture_output=True,
        encoding="utf-8",
        env={
            **os.environ,
            "PILOT_ROOT": str(vm.root),
            "DOCKER_BIN": str(vm.root / "docker"),
            "FAKE_DIR": str(vm.root),
        },
        timeout=60,
        check=False,
    )
    # 이유는 표준 오류로 간다 — 표준 출력은 곧 지워지는 파일이라 이유가 사라진다
    assert (refused.returncode, refused.stdout) == (1, "")
    assert "CODES_REFUSED=True — 초대가 20건이 아니다" in refused.stderr
    # 터미널(pty)에 붙으면 거부한다
    (vm.root / "codes.json").write_text("CODE-LEAK\n")
    main, side = os.openpty()
    try:
        r = subprocess.run(
            ["bash", str(SCRIPT), "codes"],
            stdout=side,
            stderr=subprocess.PIPE,
            env={
                **os.environ,
                "PILOT_ROOT": str(vm.root),
                "DOCKER_BIN": str(vm.root / "docker"),
                "FAKE_DIR": str(vm.root),
            },
            timeout=60,
            check=False,
        )
        os.write(side, b"END")  # 화면에 아무것도 없어도 읽기가 멈추지 않게
        shown = os.read(main, 4096).decode("utf-8", "replace")
    finally:
        os.close(main)
        os.close(side)
    assert r.returncode == 1 and shown == "END"
    assert "화면에 내지 않는다" in r.stderr.decode("utf-8")


def test_status_shows_counts_in_sql_order(vm: Any) -> None:
    (vm.root / "n").write_text("20\n")
    rc, out = vm.run("status")
    assert rc == 0
    assert out.strip() == (
        "COHORT_INVITED=20/20 REGISTERED=18/20 PRE_DONE=17/20 UNDER14_REGISTERED=3 "
        "UNDER14_NO_CONSENT=0 POST_DONE=0/20 MAIL_FAILED=2"
    )
    assert "STATUS_REFUSED=True" in vm.run("status", FAKE_DB_DOWN="1")[1]


def test_report_mails_counts_only(vm: Any, pilot_env: Any) -> None:
    (vm.root / "n").write_text("20\n")
    (vm.root / "app.env").write_text("")
    rc, out = vm.run("report", "5", "0", PILOT_REPORT_MAIL_TO="kiki@example.com")
    assert rc == 0 and "REPORT_OK=True" in out, out
    (message,) = pilot_env.messages
    body = message.get_content()
    assert message["To"] == "kiki@example.com" and "AI 코호트 등록" in message["Subject"]
    for part in (
        "REGISTERED=18/20",
        "BLOCKED_BEFORE_CONSENT=5/5",
        "DRIVER_EXIT=0",
        "가상 학생",
        "TUTOR_KEY_SET=False",
    ):
        assert part in body
    # 받는 주소가 없거나 인자가 숫자가 아니면 보내지 않는다
    assert "REPORT_REFUSED=True" in vm.run("report", "5", "0", PILOT_REPORT_MAIL_TO="")[1]
    for args in (("5; id", "0"), ("5", "x"), ()):
        assert "쓰는 법" in vm.run("report", *args, PILOT_REPORT_MAIL_TO="kiki@example.com")[1]
    assert len(pilot_env.messages) == 1


# ---------------------------------------------------------------- 예약 전 마지막 확인(verify)

FULL = "20\t20\t5\t0\t20\t0\t0"
VERIFY_ENV = {"PILOT_MAIL_ALLOWLIST": KEPT}


def _ready(vm: Any) -> None:
    """20명이 등록·시작 평가를 마치고 앱에 튜터 키가 있는 상태."""
    (vm.root / "counts").write_text(FULL + "\n")
    (vm.root / "app.env").write_text(f"{KEY_NAME}={GOOD_KEY}\n")


def test_verify_measures_the_missing_block_with_a_probe(vm: Any) -> None:
    _ready(vm)
    rc, out = vm.run("verify", "4", **VERIFY_ENV)
    assert rc == 0, out
    last = "VERIFY_OK=True BLOCKED_OWN_INVITE=4/5 PROBE_BLOCKED=1/1 CONSENT_BEFORE_REGISTER=5/5"
    assert out.splitlines()[-1] == last
    invite, onboard = vm.web.got
    # 메일이 갈 수 없는 주소와 따로 붙인 라벨 — ai 건수·번호에 섞이지 않는다
    assert invite[2] == {"guardian_email": "s85-probe@example.com", "cohort": "s85-probe"}
    assert onboard[0] == "/pilot/onboard" and onboard[2]["student_code"] == "CODE-LEAK"
    # 재지 못한 학생(19번)과 같은 생년월
    students = json.loads(COHORT.read_text(encoding="utf-8"))["students"]
    assert onboard[2]["birth_ym"] == students[18]["birth_ym"] and students[18]["under14"]


@pytest.mark.parametrize(
    ("own", "counts", "extra", "why"),
    [
        ("4", FULL.replace("\t20\t0\t0", "\t19\t0\t0"), {}, "시작 평가가 20명이 아니다"),
        ("4", "20\t19\t5\t0\t20\t0\t0", {}, "시작 평가가 20명이 아니다"),
        ("4", "20\t20\t5\t1\t20\t0\t0", {}, "모두 동의하고 등록한 상태가 아니다"),
        ("4", "20\t20\t4\t0\t20\t0\t0", {}, "모두 동의하고 등록한 상태가 아니다"),
        ("3", FULL, {}, "4명 이상이어야 한다"),
        ("x", FULL, {}, "쓰는 법"),
        ("4", FULL, {"PILOT_MAIL_ALLOWLIST": ""}, "허용 목록이 비어 있다"),
        ("4", FULL, {"FAKE_DB_DOWN": "1"}, "DB를 읽지 못했다"),
    ],
)
def test_verify_refuses_before_making_a_probe(
    vm: Any, own: str, counts: str, extra: dict[str, str], why: str
) -> None:
    _ready(vm)
    (vm.root / "counts").write_text(counts + "\n")
    rc, out = vm.run("verify", own, **{**VERIFY_ENV, **extra})
    assert rc == 1 and "VERIFY_REFUSED=True" in out and why in out and "VERIFY_OK" not in out
    assert re.search(r"^VERIFY_WHY=[A-Z0-9_]+$", out, re.M)  # 결과 메일에 싣는 이유의 이름
    assert vm.web.got == []


@pytest.mark.parametrize(
    ("onboard", "extra", "why"),
    [
        ((200, ""), {}, "등록 HTTP 200"),  # 동의 없이 등록됐다 = 서버 관문 고장
        ((422, "보호자 동의 문장이 든 다른 오류"), {}, "등록 HTTP 422"),
        ((403, "참여가 중단된 코드예요"), {}, "등록 HTTP 403"),  # 다른 이유의 403은 차단이 아니다
        (None, {"FAKE_ORDER": "4\\t1\\t1"}, "4/5명이다"),  # 동의보다 먼저 등록된 학생이 있다
        (None, {"FAKE_ORDER": "5\\t1\\t0"}, "미등록 상태가 아니다"),
        (None, {"FAKE_ORDER": "5\\t0\\t0"}, "미등록 상태가 아니다"),
        (None, {"FAKE_AFTER": "21\\t20\\t5\\t0\\t20\\t0\\t0"}, "ai 건수가 바뀌었다"),
        (None, {"GOLDEN_FAKE_LLM": "1"}, "튜터가 답하지 않는다"),
    ],
)
def test_verify_fails_when_any_fact_is_off(
    vm: Any, onboard: tuple[int, str] | None, extra: dict[str, str], why: str
) -> None:
    _ready(vm)
    if onboard is not None:
        vm.web.onboard = onboard
    rc, out = vm.run("verify", "4", **{**VERIFY_ENV, **extra})
    assert rc == 1 and "VERIFY_REFUSED=True" in out and why in out and "VERIFY_OK" not in out
    assert re.search(r"^VERIFY_WHY=[A-Z0-9_]+$", out, re.M)  # 결과 메일에 싣는 이유의 이름


def test_verify_names_each_reason_apart() -> None:
    """이유마다 이름이 다르다(DB를 못 읽는 두 자리만 같다) — 메일만 보고 원인을 가른다."""
    script = SCRIPT.read_text(encoding="utf-8").split("cmd_verify() {")[1].split("cmd_report()")[0]
    names = re.findall(r"refuse_verify (\w+)", script)
    assert len(names) == 11 and len(set(names)) == 10 and names.count("DB") == 2
    finish = SCRIPT.with_name("kiki_ai_cohort.ps1").read_text(encoding="utf-8-sig")
    assert '"^VERIFY_WHY=[A-Z0-9_]+") { $Facts += $Matches[0] }' in finish


def test_verify_refuses_when_the_probe_was_mailed(vm: Any) -> None:
    """메일이 나갔으면 누군가 동의할 수 있다 — 등록을 시도하지 않고 멈춘다."""
    _ready(vm)
    vm.web.probe_mailed = True
    rc, out = vm.run("verify", "4", **VERIFY_ENV)
    assert rc == 1 and "PROBE_BLOCKED=False" in out and len(vm.web.got) == 1


def test_report_carries_finish_facts(vm: Any, pilot_env: Any) -> None:
    (vm.root / "app.env").write_text("")
    to = {"PILOT_REPORT_MAIL_TO": "kiki@example.com"}
    facts = ("VERIFY_OK=True", "PROBE_BLOCKED=1/1", "FIRST_RUN=2026-12-28", "SCHEDULE_OK=True")
    assert vm.run("report", "4", "1", *facts, **to)[0] == 0
    body = pilot_env.messages[0].get_content()
    # 본인 초대로 잰 수는 4 그대로 — 확인용 초대와 합쳐 5로 적지 않는다
    assert "BLOCKED_BEFORE_CONSENT=4/5\nDRIVER_EXIT=1\n" + "\n".join(facts) in body
    # 거부 이유의 이름은 모두 메일에 실린다(밑줄이 든 이름도)
    why = re.findall(r"refuse_verify (\w+)", SCRIPT.read_text(encoding="utf-8"))
    names = [f"VERIFY_WHY={name}" for name in why]
    assert names and vm.run("report", "4", "1", *names, **to)[0] == 0
    for bad in ("X=a@b.c", "말=1", "X=$(id)", "X"):
        assert "쓰는 법" in vm.run("report", "4", "1", bad, **to)[1]
    assert len(pilot_env.messages) == 2


# ---------------------------------------------------------------- 쿼리


async def _seed(conn: Any, no: int, cohort: str, birth: str | None, **kw: Any) -> None:
    """초대 1건(+ birth가 있으면 등록 학생 · phases의 평가 완료)."""
    cid, sid, now = uuid.uuid4(), uuid.uuid4(), datetime(2027, 1, 4, 3, tzinfo=UTC)
    await conn.execute(
        guardian_consent.insert().values(
            consent_id=cid,
            guardian_email_enc=b"x",
            guardian_email_nonce=b"x",
            token=f"tok-{no}",
            student_code=f"code-{no}",
            withdraw_token=cid.hex,
            cohort=cohort,
            consented_at=now if kw.get("consented") else None,
            student_id=sid if birth else None,
            created_at=datetime(2027, 1, 4, 0, no, tzinfo=UTC),
        )
    )
    if kw.get("mail_failed"):
        await conn.execute(
            report_log.insert().values(kind="consent", consent_id=cid, status="failed")
        )
    if birth is None:
        return
    await conn.execute(
        pilot_student.insert().values(
            student_id=sid,
            nickname=f"c-{sid.hex[:10]}",
            birth_ym=birth,
            cohort=cohort,
            consent_id=cid,
            agreed_at=now,
        )
    )
    for phase in ("pre", "post"):
        if phase in kw:
            await conn.execute(
                assessment_result.insert().values(
                    assessment_id=uuid.uuid4(),
                    student_id=sid,
                    phase=phase,
                    form="A",
                    finished_at=now if kw[phase] else None,
                    score=5 if kw[phase] else None,
                )
            )


def test_count_query_reads_only_ai_cohort(pilot_env: object) -> None:
    async def go() -> dict[str, Any]:
        await store.ensure_schema()
        async with get_engine().begin() as conn:
            await _seed(conn, 1, "ai", "2012-06", pre=True, post=True)
            await _seed(conn, 2, "ai", "2012-06", pre=False)  # 평가를 열기만 함
            await _seed(conn, 3, "ai", "2013-06", consented=True, pre=True)
            await _seed(conn, 4, "ai", "2013-06")  # 있으면 안 되는 상태 — 세어서 드러낸다
            await _seed(conn, 5, "ai", None, mail_failed=True)
            await _seed(conn, 6, "rehearsal", "2013-06", pre=True, mail_failed=True)
        async with get_engine().connect() as conn:
            row = (await conn.execute(text(SQL.read_text(encoding="utf-8")))).mappings().one()
        return dict(row)

    # 열 순서는 ai_cohort.sh의 read 순서다
    assert list(asyncio.run(go()).items()) == [
        ("invited", 5),
        ("registered", 4),
        ("under14_registered", 2),
        ("under14_no_consent", 1),
        ("pre_done", 2),
        ("post_done", 1),
        ("mail_failed", 1),
    ]


def test_consent_order_query(pilot_env: object) -> None:
    """동의가 등록보다 먼저인 만 14세 미만만 센다 · 확인용 초대는 따로 센다."""
    query = ORDER_SQL.read_text(encoding="utf-8")

    async def go() -> list[dict[str, Any]]:
        await store.ensure_schema()
        got = []
        async with get_engine().begin() as conn:
            for no in (1, 2):
                await _seed(conn, no, "ai", "2013-11", consented=True)
            await _seed(conn, 3, "ai", "2012-06", consented=True)  # 만 14세 이상
            await _seed(conn, 4, "ai", "2013-11")  # 동의 없음
            await _seed(conn, 5, "rehearsal", "2013-11", consented=True)
            await _seed(conn, 6, "s85-probe", None)
            await _seed(conn, 7, "s85-probe", None, consented=True)
            # 1번은 동의 → 등록, 2번은 동의와 등록이 같은 시각(먼저라고 말할 수 없다)
            await conn.exec_driver_sql(
                "update golden.guardian_consent set consented_at = consented_at"
                " - interval '1 second' where token in ('tok-1', 'tok-3', 'tok-5')"
            )
            got.append(dict((await conn.execute(text(query))).mappings().one()))
            await conn.exec_driver_sql("delete from golden.guardian_consent")
            got.append(dict((await conn.execute(text(query))).mappings().one()))
        return got

    # 열 순서는 verify의 read 순서다
    first, empty = asyncio.run(go())
    assert list(first.items()) == [("consent_first", 1), ("probes", 2), ("probes_blocked", 1)]
    assert list(empty.values()) == [0, 0, 0]


def test_codes_query_numbers_by_invite_order(pilot_env: object) -> None:
    """스크립트 안의 쿼리를 꺼내 그대로 돌린다 — 20건일 때만 내고, 번호는 초대 순서다."""
    found = re.search(r"<<'SQL'\n(.*?)\nSQL\n", SCRIPT.read_text(encoding="utf-8"), re.S)
    assert found is not None
    query = found.group(1).replace(":'base'", "'https://pilot.example.test'")

    async def go(extra: int) -> Any:
        async with get_engine().begin() as conn:
            if extra == 0:
                for no in reversed(range(1, 20)):  # 넣은 차례가 아니라 만든 시각으로 센다
                    await _seed(conn, no, "ai", None, consented=no == 3)
                await _seed(conn, 30, "rehearsal", None)
            else:
                await _seed(conn, 20, "ai", None)
        async with get_engine().connect() as conn:
            return (await conn.exec_driver_sql(query)).scalar_one_or_none()

    assert asyncio.run(go(0)) is None
    doc = asyncio.run(go(1))
    doc = json.loads(doc) if isinstance(doc, str) else doc
    assert doc["base_url"] == "https://pilot.example.test"
    assert [(s["no"], s["code"]) for s in doc["students"]] == [
        (n, f"code-{n}") for n in range(1, 21)
    ]
    assert [s["no"] for s in doc["students"] if s["consented"]] == [3]
    assert doc["students"][0]["consent_link"] == "https://pilot.example.test/pilot/consent/tok-1"


def test_kiki_script_static_checks() -> None:
    """Kiki PC 실행기 — PowerShell 5.1이 읽을 수 있는 모양(BOM·괄호)과 지켜야 할 줄."""
    path = SCRIPT.with_name("kiki_ai_cohort.ps1")
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")  # 없으면 5.1이 한글을 cp949로 읽는다
    checked = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ops" / "check_ps_scripts.py"), str(path)],
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    script = path.read_text(encoding="utf-8-sig")
    (codes,) = [x.strip() for x in script.splitlines() if x.strip().startswith("cmd /c ")]
    assert codes.startswith('cmd /c "ssh ') and '> `"$Codes`"" 2>&1 |' in codes
    # 참여 코드 파일은 어떤 끝맺음에서도 지운다(첫머리 + finally)
    assert script.count("Remove-Item -Force $Codes") == 3  # 셋째는 마무리(finish)의 빈 파일
    assert "Remove-Item -Force $Codes" in script.split("finally {")[1].split("}")[0]
    assert "Remove-Item Env:GOLDEN_FAKE_LLM" in script  # 가짜 글이 파일럿 서버로 가지 않는다
    # 튜터 키는 표준 입력으로만 나간다 — 기록 함수·화면·명령 글에 넣지 않는다
    uses = [x.strip() for x in script.splitlines() if re.search(r"\$(Pc)?Key\b", x)]
    assert sum(x.startswith("$Key | ssh ") for x in uses) == 1
    # 사람이 치는 값은 가려서 받고, 그 변수는 키로 바꾸는 한 줄에만 쓴다
    assert script.count("Read-Host") == script.count("Read-Host -AsSecureString") == 1
    assert sum("$Typed" in x for x in script.splitlines()) == 2
    assert 'if ([string]$_ -match "TUTOR_KEY_NEEDED=True") { $NeedKey = $true }' in script
    assert 'foreach ($Name in "WHYMATH_OPENROUTER_API_KEY", "OPENROUTER_API_KEY")' in script
    # 튜터가 답하지 않으면 성공(0)으로 끝나지 않는다 → 런북 블록이 예약하지 않는다
    assert script.rstrip().endswith("if (-not $TutorLive) { exit 1 }\nexit 0")
    for line in uses:
        assert "Write-Host" not in line and not re.search(r"\$Key\b", line.partition("|")[2])
        assert "Write-CohortLog" not in line.split("|")[0] or "[bool]$PcKey" in line


def test_finish_schedules_only_after_verify() -> None:
    """마무리는 초대·동의·참여 코드를 건드리지 않고, 확인이 맞을 때만 예약한다."""
    script = SCRIPT.with_name("kiki_ai_cohort.ps1").read_text(encoding="utf-8-sig")
    finish = script.split('if ($Mode -eq "finish") {')[1].split("# ---- 등록 ----")[0]
    for word in ("$Remote invite", "$Remote codes", "--open-consent", "$Remote key"):
        assert word not in finish
    gate = 'if ($VerifyExit -eq 0 -and $Facts[0] -eq "VERIFY_OK=True") {'
    assert finish.index("$Remote verify") < finish.index(gate) < finish.index("-Mode schedule 2>&1")
    assert finish.count("-Mode schedule") == 1
    assert finish.index("-Mode schedule") < finish.index("$Remote report")  # 예약 결과도 메일에


def test_sizes_match_cohort_definition() -> None:
    students = json.loads(COHORT.read_text(encoding="utf-8"))["students"]
    script = SCRIPT.read_text(encoding="utf-8")
    assert f"SIZE={len(students)}\n" in script and f"having count(*) = {len(students)};" in script
    assert f"BLOCKED_BEFORE_CONSENT=$blocked/{sum(s['under14'] for s in students)} " in script
