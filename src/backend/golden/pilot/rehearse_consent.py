"""S79 리허설 — 가짜 학생 3명(만 13세 1 · 만 14세 2)으로 동의 흐름 ①~⑦을 실제 SMTP로 끝까지 돈다.

Kiki 머신에서 실제 메일함 수신(완료 기준 ①③)을 확인하려고 만든 도구다.
서버를 띄우지 않고 앱을 프로세스 안(TestClient)에서 부르므로 창 하나로 끝난다.
사람이 링크를 누르는 대신 이 도구가 DB에서 토큰을 꺼내 같은 요청을 보낸다 —
메일함에서는 동의 3 · 참여 코드 3 · 주간 리포트 3 = 9통이 보이면 된다.

보호자 주소는 실제 보호자가 아니라 **Kiki 소유 테스트 주소**의 + 별칭 세 개다(실학생 대체 결정).
이 도구는 그 세 주소만 허용 목록(`PILOT_MAIL_ALLOWLIST`)으로 걸고 보낸다.

실행: `python -m golden.pilot.rehearse_consent --guardian 본인주소@gmail.com`
필요한 환경변수: `WHYMATH_DATABASE_URL`(일회용 DB) · `PILOT_SMTP_URL` · `PILOT_GUARDIAN_EMAIL_KEY`
종료 코드: 0 = 검사 전부 통과 · 1 = 하나라도 실패(어느 검사인지 출력) · 2 = 입력·환경 오류.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import text

from golden.db import dispose_engine, get_engine
from golden.pilot import consent, weekly_report

_REQUIRED_ENV = ("WHYMATH_DATABASE_URL", "PILOT_SMTP_URL", "PILOT_GUARDIAN_EMAIL_KEY")


def birth_ym_for(age: int, on: date) -> str:
    """`full_age`가 정확히 `age`가 되는 생년월 하나(서버 판정 함수로 거꾸로 찾는다)."""
    for back in range(12 * age, 12 * (age + 2)):
        y, m = divmod(on.year * 12 + on.month - 1 - back, 12)
        ym = f"{y:04d}-{m + 1:02d}"
        if consent.full_age(ym, on) == age:
            return ym
    raise ValueError(f"만 {age}세 생년월을 찾지 못했다")


def aliases(guardian: str, run: str) -> list[str]:
    """`이름@도메인` → `이름+s79-<run>-<n>@도메인` 세 개(같은 메일함으로 온다)."""
    local, _, domain = guardian.partition("@")
    return [f"{local}+s79-{run}-{n}@{domain}" for n in ("g13", "g14a", "g14b")]


async def _one(sql: str, **params: object) -> object:
    """SQL 한 줄의 값 하나."""
    async with get_engine().connect() as conn:
        return (await conn.execute(text(sql), params)).scalar_one()


def run(guardian: str) -> list[tuple[str, bool]]:
    """흐름을 돌리고 (검사 이름, 통과) 목록을 돌려준다."""
    from golden.api import app

    client = TestClient(app)
    run_id = uuid.uuid4().hex[:6]
    emails = aliases(guardian, run_id)
    admin = secrets.token_urlsafe(16)
    os.environ["PILOT_ADMIN_TOKEN"] = admin  # 이 프로세스 안에서만
    os.environ["PILOT_MAIL_ALLOWLIST"] = ",".join(emails)  # 세 별칭 밖으로는 안 보낸다
    os.environ.setdefault("PILOT_BASE_URL", "http://localhost:8000")
    # 리허설은 동의 흐름만 본다 — 튜터 LLM은 부르지 않고(가짜 문장) 정답을 알아 판정까지 간다
    os.environ["GOLDEN_FAKE_LLM"] = "1"
    os.environ["GOLDEN_TEST_MODE"] = "1"
    today = consent.today()
    trio = [
        (emails[0], f"sim-p2-{run_id}", birth_ym_for(13, today), 13),
        (emails[1], f"sim-p3-{run_id}", birth_ym_for(14, today), 14),
        (emails[2], f"sim-p4-{run_id}", birth_ym_for(14, today), 14),
    ]
    checks: list[tuple[str, bool]] = []

    def check(name: str, ok: bool) -> None:
        checks.append((name, ok))
        print(f"{'PASS' if ok else 'FAIL'} {name}", flush=True)

    def token(column: str, consent_id: str) -> str:
        """DB에서 링크 토큰을 꺼낸다(사람이 메일의 링크를 누르는 대신)."""
        assert column in ("token", "withdraw_token")  # 열 이름은 고정 둘뿐(SQL에 끼워 넣는다)
        sql = f"SELECT {column} FROM golden.guardian_consent WHERE consent_id = :c"
        return str(asyncio.run(_one(sql, c=uuid.UUID(consent_id))))

    withdraw = ""
    for email, nickname, birth_ym, age in trio:
        tag = f"만{age}세 {nickname}"
        r = client.post(
            "/pilot/invite", json={"guardian_email": email}, headers={"X-Pilot-Admin-Token": admin}
        )
        check(f"{tag} 초대·동의 메일 발송", r.status_code == 200 and r.json()["mail_sent"] is True)
        if r.status_code != 200:
            return checks
        cid, code = r.json()["consent_id"], r.json()["student_code"]
        body = {
            "student_code": code,
            "nickname": nickname,
            "birth_ym": birth_ym,
            "agree_terms": True,
        }
        if age < 14:
            blocked = client.post("/pilot/onboard", json=body)
            check(f"{tag} 보호자 동의 전 온보딩 차단(403)", blocked.status_code == 403)
        path = f"/pilot/consent/{token("token", cid)}"
        ok = client.post(path, content="privacy=yes&participate=yes").status_code == 200
        check(f"{tag} 동의 → 참여 코드 메일", ok)
        check(
            f"{tag} 동의 링크 재사용 거부(409)",
            client.post(path, content="privacy=yes&participate=yes").status_code == 409,
        )
        r = client.post("/pilot/onboard", json=body)
        check(f"{tag} 온보딩", r.status_code == 200)
        s = client.post("/golden/session", json={"nickname": nickname})
        sid = s.json().get("session_id", "")
        p = client.get(f"/golden/next?session_id={sid}").json()
        a = client.post(
            "/golden/answer",
            json={
                "session_id": sid,
                "problem_id": p.get("id", ""),
                "text": p.get("_test_answer", ""),
            },
        )
        check(
            f"{tag} 문제 1개 풀이(판정)", a.status_code == 200 and a.json().get("kind") == "graded"
        )
        if age < 14:
            withdraw = f"/pilot/withdraw/{token("withdraw_token", cid)}"

    result = asyncio.run(weekly_report.send_all(datetime.now(UTC) + timedelta(minutes=1)))
    sent, targets = int(str(result["sent"])), int(str(result["targets"]))
    check(f"주간 리포트 발송 {sent}/{targets}", result["failed"] == 0 and sent >= 3)
    nickname = trio[0][1]
    check("중단 링크(POST)", client.post(withdraw).status_code == 200)
    check(
        "중단 뒤 세션 시작 거부(403)",
        client.post("/golden/session", json={"nickname": nickname}).status_code == 403,
    )
    leaked = asyncio.run(
        _one(
            "SELECT count(*) FROM golden.guardian_consent g WHERE g::text LIKE :p "
            "OR encode(g.guardian_email_enc, 'escape') LIKE :p",
            p=f"%{guardian.partition('@')[2]}%",
        )
    )
    check("이메일 평문 저장 0(guardian_consent 행 전체·암호문 열)", leaked == 0)
    return checks


async def _close() -> None:
    await dispose_engine()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="S79 동의 흐름 리허설(가짜 학생 3명 · 실제 SMTP)")
    parser.add_argument(
        "--guardian", required=True, help="Kiki 소유 테스트 주소(+ 별칭 셋을 만든다)"
    )
    args = parser.parse_args(argv)
    missing = [name for name in _REQUIRED_ENV if not os.environ.get(name)]
    if missing or "@" not in args.guardian or "+" in args.guardian.partition("@")[0]:
        print(json.dumps({"error": "입력·환경 오류", "missing_env": missing}, ensure_ascii=False))
        return 2
    try:
        checks = run(args.guardian.strip())
    finally:
        asyncio.run(_close())
    failed = [name for name, ok in checks if not ok]
    verdict = "PASS" if not failed else "FAIL"
    print(f"REHEARSE_S79={verdict} 통과 {len(checks) - len(failed)}/{len(checks)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
