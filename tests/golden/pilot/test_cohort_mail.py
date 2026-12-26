"""S86 AI 코호트 건수 메일(cohort_mail.sh · ai_week.sql) — 내용·다른 코호트 섞임·실패 주입.

docker만 가짜다. 건수 쿼리는 실제 PostgreSQL에서 psql로, 메일은 진짜 `golden.pilot.mail`로 가짜
수신기에 보낸다. 07:00 리포트(daily_report.sh)의 종료 코드가 이 메일 때문에 바뀌지 않는지도 본다.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from golden.db import get_engine
from golden.pilot.tables import assessment_result, guardian_consent, pilot_student
from sqlalchemy import text
from sqlalchemy.engine import make_url

from golden import store

ROOT = Path(__file__).resolve().parents[3]
DEPLOY = ROOT / "golden" / "pilot" / "deploy"
SEOUL = ZoneInfo("Asia/Seoul")
TO = "ops@example.test"
DAY = "2027-01-13"  # 수요일 — 등록한 주(1/4)의 2주차 가운데

# 가짜 docker — DB 컨테이너면 테스트 DB의 psql, 앱 컨테이너면 이 파이썬. 실패는 환경변수로 넣는다
FAKE_DOCKER = """#!/usr/bin/env bash
case "$*" in
  *whymath-pilot-db*)
    sql="$(cat)"
    if [[ -n "${FAIL_SQL:-}" && "$sql" == *"$FAIL_SQL"* ]]; then echo "ERROR: 주입" >&2; exit 3; fi
    exec "$PSQL" "$FAKE_DSN" -v ON_ERROR_STOP=1 -v "day=${@: -1}" -qAt -F "$(printf '\\t')" <<< "$sql" ;;
  *COHORT_BODY*) exec "$FAKE_PY" - ;;
  *daily_report*) cat > /dev/null; echo MAIN_REPORT; exit "${MAIN_EXIT:-0}" ;;
esac
"""


async def _seed(cohort: str, nick: str, sessions: list[tuple[datetime, str, bool | None]]) -> None:
    """시작 평가까지 마친 학생 1명 + 세션(연 시각 · 단원 · 판정 결과, None이면 되묻기에서 멈춤)."""
    cid, sid = uuid.uuid4(), uuid.uuid4()
    at = datetime(2027, 1, 4, 12, tzinfo=SEOUL)
    async with get_engine().begin() as conn:
        await conn.execute(
            guardian_consent.insert().values(
                consent_id=cid,
                guardian_email_enc=b"x",
                guardian_email_nonce=b"x",
                token=cid.hex,
                student_code=f"code-{cid.hex}",
                withdraw_token=sid.hex,
                cohort=cohort,
                consented_at=at,
                student_id=sid,
            )
        )
        await conn.execute(
            pilot_student.insert().values(
                student_id=sid,
                nickname=nick,
                birth_ym="2013-06",
                cohort=cohort,
                consent_id=cid,
                agreed_at=at,
                onboarded_at=at,
            )
        )
        await conn.execute(
            assessment_result.insert().values(
                assessment_id=uuid.uuid4(),
                student_id=sid,
                phase="pre",
                form="A",
                started_at=at,
                finished_at=at,
                score=5,
            )
        )
        for when, unit, correct in sessions:
            session_id = uuid.uuid4()
            await conn.execute(
                store.sessions.insert().values(
                    session_id=session_id, nickname=nick, unit=unit, created_at=when
                )
            )
            # 되묻기 1턴 뒤 판정 — 문항 수를 턴 수로 세면 틀리게 만든다
            for kind in ("tutor_turn",) if correct is None else ("tutor_turn", "graded"):
                await conn.execute(
                    store.turns.insert().values(
                        session_id=session_id,
                        problem_id="P-01",
                        turn_no=0,
                        student_text="학생글비밀",
                        tutor_text="튜터글비밀",
                        kind=kind,
                        correct=correct,
                        created_at=when,
                    )
                )


def _at(day: int, hour: int = 20, minute: int = 10) -> datetime:
    return datetime(2027, 1, day, hour, minute, tzinfo=SEOUL)


async def _reset() -> None:
    await store.ensure_schema()
    async with get_engine().begin() as conn:
        await conn.execute(text("TRUNCATE golden.sessions, golden.turns CASCADE"))


async def _ai_students() -> None:
    # 월요일 00:05(서울)은 이번 주, 일요일 23:55는 지난주다(UTC로 세면 둘 다 일요일)
    await _seed(
        "ai",
        "sim-ai-1",
        [
            (_at(10, 23, 55), "sys_eq", True),
            (_at(11, 0, 5), "linear_fn", True),
            (_at(13), "linear_fn", False),
        ],
    )
    await _seed("ai", "sim-ai-2", [(_at(11), "sys_eq", None)])


async def _other_cohorts() -> None:
    for n, cohort in enumerate(("rehearsal", "S81-test")):
        await _seed(cohort, f"other-{n}", [(_at(11), "linear_fn", True), (_at(12), "etc", True)])


@pytest.fixture
def run(tmp_path: Path, pilot_env: Any) -> Callable[..., tuple[int, str]]:
    """`run(스크립트, *인자, **환경)` → (종료 코드, 출력)."""
    psql = shutil.which("psql")
    if psql is None:
        # 건너뛰면 안 돌린 검사가 통과로 보인다
        pytest.fail("psql이 없다 — 이 테스트는 실제 psql로 쿼리를 돌린다")
    asyncio.run(_reset())
    docker = tmp_path / "docker"
    docker.write_text(FAKE_DOCKER, encoding="utf-8")
    docker.chmod(0o755)
    (tmp_path / "report.env").write_text("x=\n")
    url = make_url(os.environ["WHYMATH_DATABASE_URL"]).set(drivername="postgresql")

    def call(script: str, *args: str, **extra: str) -> tuple[int, str]:
        r = subprocess.run(
            ["bash", str(DEPLOY / script), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
            env={
                **os.environ,
                "PILOT_ROOT": str(ROOT),
                "REPORT_ENV_FILE": str(tmp_path / "report.env"),
                "ASSIST_DIR": str(tmp_path),
                "DOCKER_BIN": str(docker),
                "PSQL": psql,
                "FAKE_DSN": url.render_as_string(hide_password=False),
                "FAKE_PY": sys.executable,
                "PYTHONPATH": str(ROOT / "src" / "backend"),
                "PILOT_REPORT_MAIL_TO": TO,
                **extra,
            },
        )
        return r.returncode, r.stdout + r.stderr

    return call


def test_mail_has_ai_counts_only(run: Any, pilot_env: Any) -> None:
    asyncio.run(_ai_students())
    rc, out = run("cohort_mail.sh", DAY)
    assert rc == 0 and "COHORT_MAIL_OK=True" in out, out
    (message,) = pilot_env.messages
    body = message.get_content()
    assert message["To"] == TO
    assert message["Subject"] == f"[와이매스 운영] 일일 리포트 AI 코호트 건수 {DAY}"
    lines = body.splitlines()
    for line in (
        "초대: 2",
        "등록: 2",
        "시작 평가를 마침: 2",
        "[이번 주 · 2027-01-11(월)부터]",
        "활성 AI 학생: 2",
        "세션 수: 3",
        "완료율(판정까지 간 문항 ÷ 답을 낸 문항): 2/3 (66.7%)",
        "정답률 전체: 1/2 (50.0%)",
        "정답률 linear_fn: 1/2 (50.0%)",
        "정답률 sys_eq: 측정 안 됨(0건)",
        "등록한 주 2027-01-04 · 2주차(2027-01-11~2027-01-15): 2/2 (100.0%) · 진행 중",
        "등록한 주 2027-01-04 · 3주차(2027-01-18~2027-01-22): 아직 아님",
        "등록한 주 2027-01-04 · 4주차(2027-01-25~2027-01-29): 아직 아님",
    ):
        assert line in lines, body
    for leak in ("sim-ai", "비밀", "code-", "@", "http"):
        assert leak not in body and leak not in out

    # 다른 코호트가 들어와도 본문은 한 글자도 달라지지 않는다
    asyncio.run(_other_cohorts())
    assert run("cohort_mail.sh", DAY)[0] == 0
    assert pilot_env.messages[1].get_content() == body


def test_no_mail_before_registration(run: Any, pilot_env: Any) -> None:
    asyncio.run(_other_cohorts())  # 다른 코호트만 있다 = ai 0명
    rc, out = run("cohort_mail.sh", DAY)
    assert rc == 0 and "COHORT_MAIL_SKIPPED=True" in out
    assert pilot_env.messages == []


@pytest.mark.parametrize("marker", ["under14_no_consent", "grouping sets", "retention_pct"])
def test_any_query_failure_sends_nothing(run: Any, pilot_env: Any, marker: str) -> None:
    asyncio.run(_ai_students())
    rc, out = run("cohort_mail.sh", DAY, FAIL_SQL=marker)
    assert rc == 1 and "COHORT_MAIL_OK=False" in out
    assert pilot_env.messages == []


def test_bad_day_and_missing_settings_are_refused(run: Any, pilot_env: Any) -> None:
    asyncio.run(_ai_students())
    for args, extra in (
        ((), {}),
        (("2027-01-13'; x",), {}),
        ((DAY,), {"REPORT_ENV_FILE": "/none"}),
        ((DAY,), {"PILOT_REPORT_MAIL_TO": ""}),
        ((DAY,), {"PILOT_SMTP_URL": "smtp+plain://127.0.0.1:1"}),
    ):
        rc, out = run("cohort_mail.sh", *args, **extra)
        assert rc == 1 and "COHORT_MAIL_OK=False" in out, out
    assert pilot_env.messages == []


ALL_DAYS = "1 2 3 4 5 6 7"


@pytest.mark.parametrize("main_exit", ["0", "1", "2"])
@pytest.mark.parametrize(
    "broken",
    [{}, {"FAIL_SQL": "grouping sets"}, {"PILOT_SMTP_URL": "smtp+plain://127.0.0.1:1"}],
)
def test_daily_report_exit_code_never_changes(
    run: Any, pilot_env: Any, main_exit: str, broken: dict[str, str]
) -> None:
    asyncio.run(_ai_students())
    rc, out = run("daily_report.sh", MAIN_EXIT=main_exit, COHORT_MAIL_DAYS=ALL_DAYS, **broken)
    assert rc == int(main_exit), out
    # 기존 리포트가 먼저 돌고, 덧붙인 메일의 결과는 따로 적힌다
    assert out.index("MAIN_REPORT") < out.index("COHORT_MAIL_EXIT="), out
    assert f"DAILY_REPORT_EXIT={main_exit}" in out
    assert f"COHORT_MAIL_EXIT={1 if broken else 0}" in out
    assert len(pilot_env.messages) == (0 if broken else 1)


def test_daily_report_survives_a_hang(run: Any, pilot_env: Any, tmp_path: Path) -> None:
    asyncio.run(_ai_students())
    slow = tmp_path / "slow"  # 답하지 않는 DB
    slow.write_text("#!/bin/sh\nexec sleep 20\n")
    slow.chmod(0o755)
    rc, out = run(
        "daily_report.sh", COHORT_MAIL_DAYS=ALL_DAYS, COHORT_MAIL_MAX_S="1", PSQL=str(slow)
    )
    assert rc == 0 and "COHORT_MAIL_EXIT=124" in out, out
    assert pilot_env.messages == []


def test_only_the_morning_after_a_run_day(run: Any, pilot_env: Any) -> None:
    script = (DEPLOY / "daily_report.sh").read_text(encoding="utf-8")
    assert "${COHORT_MAIL_DAYS-1 3 5}" in script  # 월·수·금 리포트 = 화·목·토 아침
    asyncio.run(_ai_students())
    rc, out = run("daily_report.sh", COHORT_MAIL_DAYS="8")
    assert rc == 0 and "COHORT_MAIL" not in out
    assert pilot_env.messages == []
