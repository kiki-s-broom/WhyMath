"""S79 동의·학부모 흐름 — 가짜 학생 3명(만 13세 1 · 만 14세 2)이 초대→동의→온보딩→세션→리포트→중단을
끝까지 밟는다. 메일은 테스트 전용 수신기로 받아 링크·코드를 꺼내 다음 단계에 쓴다(사람 클릭 대신)."""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from golden.api import app
from golden.db import get_engine
from sqlalchemy import text

from golden.pilot import consent, weekly_report

from .conftest import ADMIN, BASE

client = TestClient(app)
TODAY = date(2026, 12, 15)


def _invite(email: str) -> dict[str, Any]:
    r = client.post(
        "/pilot/invite", json={"guardian_email": email}, headers={"X-Pilot-Admin-Token": ADMIN}
    )
    assert r.status_code == 200, r.text
    return dict(r.json())


def _link(sink: Any, kind: str) -> str:
    """수신기의 마지막 메일에서 `{BASE}/pilot/<kind>/<토큰>` 경로를 꺼낸다."""
    body = sink.messages[-1].get_content()
    match = re.search(re.escape(BASE) + rf"(/pilot/{kind}/[\w-]+)", body)
    assert match, body
    return match.group(1)


def _code(sink: Any) -> str:
    match = re.search(r"참여 코드: ([\w-]+)", sink.messages[-1].get_content())
    assert match
    return match.group(1)


def _onboard(code: str, nickname: str, birth_ym: str, agree: bool = True) -> Any:
    return client.post(
        "/pilot/onboard",
        json={
            "student_code": code,
            "nickname": nickname,
            "birth_ym": birth_ym,
            "agree_terms": agree,
        },
    )


def _solve_one(nickname: str) -> str:
    r = client.post("/golden/session", json={"nickname": nickname})
    assert r.status_code == 200, r.text
    sid = r.json()["session_id"]
    p = client.get(f"/golden/next?session_id={sid}").json()
    r = client.post(
        "/golden/answer", json={"session_id": sid, "problem_id": p["id"], "text": p["_test_answer"]}
    )
    assert r.json()["kind"] == "graded"
    return str(sid)


async def _rows(sql: str) -> list[Any]:
    async with get_engine().connect() as conn:
        return list((await conn.execute(text(sql))).all())


# ---------------------------------------------------------------- 만 14세 경계


@pytest.mark.parametrize(
    ("birth_ym", "on", "age"),
    [
        ("2012-12", date(2026, 12, 31), 13),  # 14년째 생일 달의 마지막 날 = 아직 13(보수적)
        ("2012-12", date(2027, 1, 1), 14),  # 다음 달 1일 = 14
        ("2012-06", date(2026, 6, 30), 13),
        ("2012-06", date(2026, 7, 1), 14),
        ("2012-07", date(2026, 6, 30), 13),
    ],
)
def test_full_age_boundary(birth_ym: str, on: date, age: int) -> None:
    assert consent.full_age(birth_ym, on) == age
    assert consent.needs_guardian_consent(birth_ym, on) is (age < 14)


def test_age_is_computed_on_server_boundary(pilot_env: Any, monkeypatch: Any) -> None:
    """생일 달 마지막 날(전날)에는 동의 없이 403, 다음 날(당일)에는 동의 없이 통과."""
    monkeypatch.setattr(consent, "today", lambda: date(2026, 12, 31))
    code = _invite("edge@example.test")["student_code"]
    assert _onboard(code, f"전날-{uuid.uuid4().hex[:6]}", "2012-12").status_code == 403
    monkeypatch.setattr(consent, "today", lambda: date(2027, 1, 1))
    assert _onboard(code, f"당일-{uuid.uuid4().hex[:6]}", "2012-12").status_code == 200


def test_birth_ym_shape_and_range(pilot_env: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(consent, "today", lambda: TODAY)
    code = _invite("shape@example.test")["student_code"]
    for bad in ("2012-13", "201212", "2030-01", "1990-01"):
        assert _onboard(code, "모양", bad).status_code == 422, bad


def test_student_terms_are_five_lines() -> None:
    r = client.get("/pilot/student-terms")
    assert r.status_code == 200
    assert len(r.json()["lines"]) == 5


# ---------------------------------------------------------------- 가짜 학생 3명 전 흐름


def test_three_fake_students_full_flow(pilot_env: Any, monkeypatch: Any) -> None:
    sink = pilot_env
    monkeypatch.setattr(consent, "today", lambda: TODAY)
    run = uuid.uuid4().hex[:6]  # 골든 세션 표는 비우지 않으므로 실행마다 닉네임을 새로 만든다
    trio = [  # (보호자 주소 · 닉네임 · 생년월 · 만 나이)
        ("g13@example.test", f"sim-p2-13-{run}", "2013-03", 13),
        ("g14a@example.test", f"sim-p3-14-{run}", "2012-03", 14),
        ("g14b@example.test", f"sim-p4-14-{run}", "2011-12", 14),
    ]
    withdraw_paths = {}
    for email, nickname, birth_ym, age in trio:
        assert consent.full_age(birth_ym, TODAY) == age
        invited = _invite(email)
        assert invited["mail_sent"] is True
        assert sink.messages[-1]["To"] == email
        consent_path = _link(sink, "consent")
        withdraw_paths[nickname] = _link(sink, "withdraw")

        if age < 14:
            # ② 만 13세 — 보호자 동의 전에는 온보딩이 막힌다(서버 판정)
            r = _onboard(invited["student_code"], nickname, birth_ym)
            assert r.status_code == 403
            assert "보호자 동의" in r.json()["detail"]

        # 동의 페이지 — 체크 2개 · 하나만 체크하면 거부 · 두 번째 제출은 409(토큰 재사용 거부)
        assert client.get(consent_path).status_code == 200
        assert client.post(consent_path, content="privacy=yes").status_code == 422
        assert client.post(consent_path, content="privacy=yes&participate=yes").status_code == 200
        assert client.post(consent_path, content="privacy=yes&participate=yes").status_code == 409
        assert client.get(consent_path).status_code == 409

        # 동의 뒤 학생 참여 코드 메일(같은 주소) → 온보딩 · 학생 동의 미체크는 422
        assert sink.messages[-1]["To"] == email
        code = _code(sink)
        assert code == invited["student_code"]
        assert _onboard(code, nickname, birth_ym, agree=False).status_code == 422
        r = _onboard(code, nickname, birth_ym)
        assert r.status_code == 200, r.text
        assert r.json()["guardian_consent_required"] is (age < 14)
        assert _onboard(code, f"again-{run}", birth_ym).status_code == 409  # 코드 재사용

        _solve_one(nickname)

    # ⑦ 주간 리포트 — 활성 보호자 3명에게 한 통씩, 네 줄
    before = len(sink.messages)
    result = asyncio.run(weekly_report.send_all(datetime.now(UTC) + timedelta(minutes=1)))
    assert result == {"targets": 3, "sent": 3, "failed": 0, "dry_run": False}
    weekly = sink.messages[before:]
    assert sorted(m["To"] for m in weekly) == sorted(t[0] for t in trio)
    for msg in weekly:
        body = msg.get_content()
        assert "이번 주 학습: 1회" in body
        assert "푼 문항: 1개, 정답률 100%" in body
        assert "가장 오래 생각한 문제의 단원: 일차함수" in body
        assert "다음 주 권장: 주 3회, 한 번에 15분" in body
        assert not any(other in body for _, other, _, _ in trio if other not in msg["Subject"])

    # ⑥ 중단 — GET은 확인만(바꾸지 않음) · POST 뒤 세션 시작과 옛 세션 문제가 403
    nickname = trio[0][1]
    old_sid = client.post("/golden/session", json={"nickname": nickname}).json()["session_id"]
    assert client.get(withdraw_paths[nickname]).status_code == 200
    assert client.post("/golden/session", json={"nickname": nickname}).status_code == 200
    assert client.post(withdraw_paths[nickname]).status_code == 200
    assert client.post("/golden/session", json={"nickname": nickname}).status_code == 403
    assert client.get(f"/golden/next?session_id={old_sid}").status_code == 403
    # 중단한 보호자는 다음 리포트 대상이 아니다
    left = asyncio.run(weekly_report.send_all(datetime.now(UTC), dry_run=True))
    assert left["targets"] == 2

    # ④ 이메일 평문 0 — golden 스키마의 모든 표 모든 행을 글자로 펼쳐 주소를 찾는다
    tables = asyncio.run(
        _rows(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='golden' AND table_type='BASE TABLE'"
        )
    )
    assert {"guardian_consent", "pilot_student", "report_log"} <= {t[0] for t in tables}
    dump = "\n".join(
        str(row[0])
        for (table,) in tables
        for row in asyncio.run(_rows(f"SELECT t::text FROM golden.{table} t"))
    )
    for email, _, _, _ in trio:
        assert email not in dump
        assert email.split("@")[0] not in dump
        assert email.encode().hex() not in dump  # bytea 열은 글자로 펼치면 16진수다

    # report_log — 동의 3 + 초대 3 + 주간 3 = 9통, 전부 sent
    logs = asyncio.run(_rows("SELECT kind, status FROM golden.report_log"))
    assert sorted(logs) == sorted(
        [("consent", "sent")] * 3 + [("invite", "sent")] * 3 + [("weekly", "sent")] * 3
    )


# ---------------------------------------------------------------- 실패는 시끄럽게


def _log_errors() -> list[Any]:
    return asyncio.run(_rows("SELECT kind, status, error_type FROM golden.report_log"))


def test_send_failure_is_logged_with_type(pilot_env: Any, monkeypatch: Any) -> None:
    monkeypatch.setenv("PILOT_SMTP_URL", "smtp+plain://127.0.0.1:1")  # 닫힌 포트
    assert _invite("down@example.test")["mail_sent"] is False
    assert _log_errors() == [("consent", "failed", "ConnectionRefusedError")]


def test_missing_smtp_is_failure_not_silence(pilot_env: Any, monkeypatch: Any) -> None:
    monkeypatch.delenv("PILOT_SMTP_URL")
    assert _invite("nosmtp@example.test")["mail_sent"] is False
    assert _log_errors() == [("consent", "failed", "SmtpNotConfiguredError")]


def test_allowlist_blocks_other_addresses(pilot_env: Any, monkeypatch: Any) -> None:
    monkeypatch.setenv("PILOT_MAIL_ALLOWLIST", "kiki-test@example.test")
    assert _invite("someone@example.test")["mail_sent"] is False
    assert _invite("Kiki-Test@example.test")["mail_sent"] is True
    assert sorted(_log_errors(), key=str) == sorted(
        [("consent", "failed", "RecipientNotAllowedError"), ("consent", "sent", None)], key=str
    )
    assert len(pilot_env.messages) == 1


def test_missing_key_refuses_invite_and_stores_nothing(pilot_env: Any, monkeypatch: Any) -> None:
    monkeypatch.delenv("PILOT_GUARDIAN_EMAIL_KEY")
    r = client.post(
        "/pilot/invite",
        json={"guardian_email": "nokey@example.test"},
        headers={"X-Pilot-Admin-Token": ADMIN},
    )
    assert r.status_code == 503
    assert asyncio.run(_rows("SELECT count(*) FROM golden.guardian_consent"))[0][0] == 0


@pytest.mark.parametrize("token", [None, "wrong"])
def test_invite_needs_admin_token(pilot_env: Any, token: str | None) -> None:
    headers = {"X-Pilot-Admin-Token": token} if token else {}
    r = client.post("/pilot/invite", json={"guardian_email": "x@example.test"}, headers=headers)
    assert r.status_code == 401


def test_unknown_tokens_are_404(pilot_env: Any) -> None:
    assert client.get("/pilot/consent/nope").status_code == 404
    assert (
        client.post("/pilot/consent/nope", content="privacy=yes&participate=yes").status_code == 404
    )
    assert client.post("/pilot/withdraw/nope").status_code == 404
    assert _onboard("nope", "누구", "2012-01").status_code == 404


def test_withdrawn_before_onboarding_blocks_code(pilot_env: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(consent, "today", lambda: TODAY)
    code = _invite("early@example.test")["student_code"]
    assert client.post(_link(pilot_env, "withdraw")).status_code == 200
    assert _onboard(code, "중단-먼저", "2011-01").status_code == 403


# ---------------------------------------------------------------- Kiki 런북 도구


def test_rehearsal_tool_passes_with_local_sink(
    pilot_env: Any, monkeypatch: Any, capsys: Any
) -> None:
    """Kiki 머신 리허설 도구(`rehearse_consent`)가 테스트 수신기에서 9통을 보내고 전부 PASS."""
    from golden.pilot import rehearse_consent

    # 도구가 os.environ에 직접 쓰는 값 — monkeypatch로 먼저 잡아 두면 끝난 뒤 원래대로 돌아간다
    for name in (
        "PILOT_ADMIN_TOKEN",
        "PILOT_MAIL_ALLOWLIST",
        "GOLDEN_FAKE_LLM",
        "GOLDEN_TEST_MODE",
    ):
        monkeypatch.setenv(name, "placeholder-restored-after-test")
    checks = rehearse_consent.run("tester@example.test")
    assert checks and all(ok for _, ok in checks), checks
    assert len(pilot_env.messages) == 9
    assert all(m["To"].startswith("tester+s79-") for m in pilot_env.messages)


def test_rehearsal_tool_refuses_bad_input(monkeypatch: Any) -> None:
    from golden.pilot import rehearse_consent

    monkeypatch.delenv("PILOT_SMTP_URL", raising=False)
    assert rehearse_consent.main(["--guardian", "tester@example.test"]) == 2
