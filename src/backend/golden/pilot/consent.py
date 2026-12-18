"""동의·온보딩·중단(S79) — 계정·로그인 없이 보호자 이메일 하나 + 링크 둘.

흐름
1. `POST /pilot/invite`(관리 토큰) — 보호자 이메일을 암호화해 저장하고 동의 링크 메일을 보낸다.
2. `GET /pilot/consent/{token}` 동의 페이지(체크 2개) → `POST` → `consented_at` → 학생 참여 코드
   메일(같은 주소). 동의 토큰은 1회용이다(두 번째 POST는 409).
3. `POST /pilot/onboard` — 학생이 참여 코드·닉네임·생년월을 낸다. **만 나이는 서버가 계산한다.**
   만 14세 미만이면 보호자 `consented_at`이 없을 때 403. 학생 본인 동의(다섯 줄)에 체크해야 한다.
4. `GET /pilot/withdraw/{token}` 확인 페이지 → `POST` → `withdrawn_at` · 학생 비활성화 →
   골든 세션 시작·문제·답변이 403(`require_active`).

생년월만 받으므로(일은 받지 않는다) 만 14세 판정은 **보수적으로** 한다 — 태어난 달의 마지막 날에
태어났다고 보고, 14년 뒤 그 달이 다 지난 다음 날(다음 달 1일)부터 만 14세로 본다. 날짜는 서울 기준.
법률 문구·연령 기준의 확정은 사람 트랙(H6)이다 — 이 코드는 지시서 기준(14세 미만 = 보호자 동의
필수)을 집행할 뿐이다.
"""

from __future__ import annotations

import hmac
import html
import os
import re
import secrets
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from golden.db import get_engine
from golden.pilot import mail
from golden.pilot.crypto import CipherNotConfiguredError, guardian_cipher
from golden.pilot.tables import ensure_pilot_schema, guardian_consent, pilot_student

router = APIRouter(prefix="/pilot")

SEOUL = ZoneInfo("Asia/Seoul")
GUARDIAN_AGE = 14  # 이 나이 미만이면 보호자 동의가 있어야 온보딩한다
STUDENT_TERMS = Path(__file__).resolve().parents[4] / "golden" / "pilot" / "LEGAL" / "학생동의.md"
CONSENT_ITEMS = ("privacy", "participate")  # 동의 페이지 체크 2개

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_BIRTH_YM = re.compile(r"^(\d{4})-(\d{2})$")
_TERMS_LINE = re.compile(r"^\d\.\s+(.+)$")


def today() -> date:
    """오늘(서울). 테스트는 이 함수를 바꿔 경계를 만든다."""
    return datetime.now(SEOUL).date()


def parse_birth_ym(raw: str) -> tuple[int, int]:
    """'YYYY-MM' → (연, 월). 모양·월 범위가 틀리면 ValueError."""
    match = _BIRTH_YM.match(raw)
    if not match:
        raise ValueError("생년월은 YYYY-MM 모양이어야 한다")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ValueError("월은 01~12")
    return year, month


def full_age(birth_ym: str, on: date) -> int:
    """보수적 만 나이 — 생일을 그 달 마지막 날로 본다(달이 다 지나야 한 살을 더한다).

    예: 2012-12생은 2026-12-31까지 만 13세, 2027-01-01부터 만 14세.
    """
    year, month = parse_birth_ym(birth_ym)
    age = on.year - year
    if on.month <= month:  # 태어난 달이 아직 다 지나지 않았다(그 달 안이면 지나지 않은 것으로 본다)
        age -= 1
    return age


def needs_guardian_consent(birth_ym: str, on: date) -> bool:
    """만 14세 미만이면 True."""
    return full_age(birth_ym, on) < GUARDIAN_AGE


def student_terms() -> list[str]:
    """학생 본인 동의 다섯 줄(LEGAL 초안의 번호 줄).

    다섯 줄이 아니면 ValueError — 조용히 줄이지 않는다.
    """
    lines = [
        m.group(1).strip()
        for line in STUDENT_TERMS.read_text(encoding="utf-8").splitlines()
        if (m := _TERMS_LINE.match(line.strip()))
    ]
    if len(lines) != 5:
        raise ValueError(f"학생 동의는 다섯 줄이어야 한다(읽은 줄 {len(lines)})")
    return lines


def _base_url() -> str:
    """링크를 만들 주소(HTTPS 도메인). 없으면 503 — 링크 없는 메일을 보내지 않는다."""
    try:
        return mail.base_url()
    except mail.BaseUrlNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _check_admin(token: str | None) -> None:
    """관리 토큰 확인. 서버에 토큰이 없으면 초대 자체를 닫는다(503)."""
    expected = os.environ.get("PILOT_ADMIN_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="PILOT_ADMIN_TOKEN 미설정")
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="관리 토큰이 맞지 않는다")


def _page(title: str, body: str, status_code: int = 200) -> HTMLResponse:
    """외부 링크·스크립트 없는 아주 작은 HTML 한 장."""
    return HTMLResponse(
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title></head>"
        "<body style='font-family:sans-serif;max-width:32rem;margin:2rem auto;padding:0 1rem'>"
        f"<h1 style='font-size:1.3rem'>{html.escape(title)}</h1>{body}</body></html>",
        status_code=status_code,
    )


async def _row_by(column: Any, value: str) -> dict[str, Any] | None:
    """guardian_consent 1행을 열 값으로 찾는다."""
    await ensure_pilot_schema()
    async with get_engine().connect() as conn:
        row = (
            (await conn.execute(select(guardian_consent).where(column == value))).mappings().first()
        )
    return dict(row) if row is not None else None


def guardian_email(row: dict[str, Any]) -> str:
    """암호문에서 보호자 이메일을 꺼낸다(메일 보내기 직전에만)."""
    return guardian_cipher().decrypt(row["guardian_email_enc"], row["guardian_email_nonce"])


# ---------------------------------------------------------------- 1. 초대


class InviteIn(BaseModel):
    """POST /pilot/invite 본문 — 보호자 이메일과 코호트 이름뿐이다."""

    guardian_email: str = Field(min_length=3, max_length=254)
    cohort: str = Field(default="ai", min_length=1, max_length=20)


@router.post("/invite")
async def invite(
    body: InviteIn, x_pilot_admin_token: str | None = Header(default=None)
) -> dict[str, object]:
    """보호자 이메일 → 동의 링크 메일. 응답의 `student_code`는 관리자(Kiki)만 본다."""
    _check_admin(x_pilot_admin_token)
    email = body.guardian_email.strip()
    if not _EMAIL.match(email):
        raise HTTPException(status_code=422, detail="이메일 모양이 아니다")
    base = _base_url()
    try:
        enc, nonce = guardian_cipher().encrypt(email)
    except CipherNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    await ensure_pilot_schema()
    consent_id = uuid.uuid4()
    token = secrets.token_urlsafe(24)
    student_code = secrets.token_urlsafe(9)
    withdraw_token = secrets.token_urlsafe(24)
    async with get_engine().begin() as conn:
        await conn.execute(
            guardian_consent.insert().values(
                consent_id=consent_id,
                guardian_email_enc=enc,
                guardian_email_nonce=nonce,
                token=token,
                student_code=student_code,
                withdraw_token=withdraw_token,
                cohort=body.cohort,
            )
        )
    sent = await mail.send(
        email,
        "consent_mail",
        {
            "consent_link": f"{base}/pilot/consent/{token}",
            "withdraw_link": f"{base}/pilot/withdraw/{withdraw_token}",
        },
        kind="consent",
        consent_id=consent_id,
    )
    return {"consent_id": str(consent_id), "student_code": student_code, "mail_sent": sent}


# ---------------------------------------------------------------- 2. 보호자 동의


_CONSENT_FORM = (
    "<p>와이매스 파일럿(중2 수학 · 5주 · 주 3회 15분)에 자녀가 참여하는 것에 대한 동의입니다."
    " 아래 두 항목에 모두 체크해야 참여할 수 있어요.</p>"
    "<form method='post'>"
    "<p><label><input type='checkbox' name='privacy' value='yes'> "
    "개인정보(닉네임·생년월·보호자 이메일) 수집·이용에 동의합니다.</label></p>"
    "<p><label><input type='checkbox' name='participate' value='yes'> "
    "자녀의 파일럿 참여에 동의합니다.</label></p>"
    "<p><button type='submit'>동의합니다</button></p></form>"
    "<p style='color:#666;font-size:.9rem'>실명·전화번호·학교명은 받지 않습니다."
    " 언제든 메일의 '참여 중단' 링크로 그만둘 수 있습니다.</p>"
)


@router.get("/consent/{token}")
async def consent_page(token: str) -> HTMLResponse:
    """동의 페이지(체크 2개). 이미 동의했거나 중단한 링크면 그렇다고만 보여 준다."""
    row = await _row_by(guardian_consent.c.token, token)
    if row is None:
        return _page("링크를 찾을 수 없어요", "<p>메일의 링크를 다시 확인해 주세요.</p>", 404)
    if row["withdrawn_at"] is not None:
        return _page("참여가 중단된 링크예요", "<p>이 링크로는 더 진행할 수 없어요.</p>", 410)
    if row["consented_at"] is not None:
        return _page("이미 동의했어요", "<p>학생 참여 코드는 메일로 보냈어요.</p>", 409)
    return _page("와이매스 파일럿 보호자 동의", _CONSENT_FORM)


@router.post("/consent/{token}")
async def consent_submit(token: str, request: Request) -> HTMLResponse:
    """체크 2개가 다 있으면 `consented_at`을 적고 학생 참여 코드 메일을 보낸다(토큰 1회용)."""
    form = parse_qs((await request.body()).decode("utf-8"))
    checked = [item for item in CONSENT_ITEMS if form.get(item, [""])[0] == "yes"]
    row = await _row_by(guardian_consent.c.token, token)
    if row is None:
        return _page("링크를 찾을 수 없어요", "<p>메일의 링크를 다시 확인해 주세요.</p>", 404)
    if row["withdrawn_at"] is not None:
        return _page("참여가 중단된 링크예요", "<p>이 링크로는 더 진행할 수 없어요.</p>", 410)
    if len(checked) != len(CONSENT_ITEMS):
        return _page(
            "두 항목 모두 체크해야 해요", "<p>뒤로 가서 두 칸을 모두 체크해 주세요.</p>", 422
        )
    async with get_engine().begin() as conn:
        # 아직 동의하지 않은 행만 바꾼다 — 두 번째 요청은 0행이라 409(재사용 거부 · 경쟁에도 안전)
        changed = (
            await conn.execute(
                update(guardian_consent)
                .where(
                    guardian_consent.c.token == token,
                    guardian_consent.c.consented_at.is_(None),
                    guardian_consent.c.withdrawn_at.is_(None),
                )
                .values(consented_at=datetime.now(UTC), consent_scope=list(CONSENT_ITEMS))
            )
        ).rowcount
    if changed != 1:
        return _page("이미 동의했어요", "<p>이 링크는 한 번만 쓸 수 있어요.</p>", 409)
    base = _base_url()
    await mail.send(
        guardian_email(row),
        "invite_mail",
        {
            "student_code": row["student_code"],
            "withdraw_link": f"{base}/pilot/withdraw/{row['withdraw_token']}",
        },
        kind="invite",
        consent_id=row["consent_id"],
    )
    return _page(
        "동의해 주셔서 고마워요",
        "<p>학생 참여 코드와 앱 설치 안내를 같은 메일 주소로 보냈어요.</p>",
    )


# ---------------------------------------------------------------- 3. 학생 온보딩


class OnboardIn(BaseModel):
    """POST /pilot/onboard 본문 — 개인정보는 닉네임·생년월뿐(실명·전화·학교 칸 없음)."""

    student_code: str = Field(min_length=1, max_length=64)
    nickname: str = Field(min_length=1, max_length=20)
    birth_ym: str = Field(min_length=7, max_length=7)
    agree_terms: bool


@router.get("/student-terms")
async def get_student_terms() -> dict[str, object]:
    """학생 본인 동의 다섯 줄(전문가 확인 전 초안)."""
    return {"lines": student_terms()}


@router.post("/onboard")
async def onboard(body: OnboardIn) -> dict[str, object]:
    """참여 코드 확인 → 서버가 만 나이 계산 → 14세 미만이면 보호자 동의 필수 → 학생 동의 → 등록."""
    try:
        age = full_age(body.birth_ym, today())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not 8 <= age <= 19:  # 중2 파일럿 — 미래 날짜·오타를 막는다
        raise HTTPException(status_code=422, detail="생년월을 다시 확인해 주세요")
    row = await _row_by(guardian_consent.c.student_code, body.student_code)
    if row is None:
        raise HTTPException(status_code=404, detail="참여 코드를 찾을 수 없어요")
    if row["withdrawn_at"] is not None:
        raise HTTPException(status_code=403, detail="참여가 중단된 코드예요")
    if row["student_id"] is not None:
        raise HTTPException(status_code=409, detail="이미 쓴 참여 코드예요")
    if age < GUARDIAN_AGE and row["consented_at"] is None:
        raise HTTPException(
            status_code=403,
            detail="만 14세 미만은 보호자 동의가 끝나야 시작할 수 있어요",
        )
    if not body.agree_terms:
        raise HTTPException(status_code=422, detail="학생 동의 다섯 줄에 체크해야 해요")
    student_id = uuid.uuid4()
    now = datetime.now(UTC)
    async with get_engine().begin() as conn:
        taken = (
            await conn.execute(
                select(pilot_student.c.student_id).where(pilot_student.c.nickname == body.nickname)
            )
        ).first()
        if taken is not None:
            raise HTTPException(status_code=409, detail="이미 있는 닉네임이에요")
        claimed = (
            await conn.execute(
                update(guardian_consent)
                .where(
                    guardian_consent.c.consent_id == row["consent_id"],
                    guardian_consent.c.student_id.is_(None),
                )
                .values(student_id=student_id)
            )
        ).rowcount
        if claimed != 1:
            raise HTTPException(status_code=409, detail="이미 쓴 참여 코드예요")
        await conn.execute(
            pilot_student.insert().values(
                student_id=student_id,
                nickname=body.nickname,
                birth_ym=body.birth_ym,
                cohort=row["cohort"],
                consent_id=row["consent_id"],
                agreed_at=now,
            )
        )
    return {
        "student_id": str(student_id),
        "nickname": body.nickname,
        "guardian_consent_required": age < GUARDIAN_AGE,
        # S82: 온보딩 다음 단계는 사전 평가 10문항(앱은 GET /golden/assessment/pending으로도 안다)
        "next_step": "assessment_pre",
    }


# ---------------------------------------------------------------- 4. 참여 중단


@router.get("/withdraw/{token}")
async def withdraw_page(token: str) -> HTMLResponse:
    """중단 확인 페이지.

    메일 앱의 링크 미리보기가 GET만으로 중단시키지 않게 버튼을 한 번 더 누른다.
    """
    row = await _row_by(guardian_consent.c.withdraw_token, token)
    if row is None:
        return _page("링크를 찾을 수 없어요", "<p>메일의 링크를 다시 확인해 주세요.</p>", 404)
    if row["withdrawn_at"] is not None:
        return _page("이미 중단했어요", "<p>더 할 일은 없어요.</p>")
    return _page(
        "파일럿 참여를 중단할까요?",
        "<p>중단하면 학생은 더 이상 앱에서 문제를 풀 수 없고, 주간 리포트도 오지 않아요.</p>"
        "<form method='post'><button type='submit'>참여 중단</button></form>",
    )


@router.post("/withdraw/{token}")
async def withdraw(token: str) -> HTMLResponse:
    """`withdrawn_at`을 적고 학생을 비활성화한다(두 번 눌러도 같다)."""
    row = await _row_by(guardian_consent.c.withdraw_token, token)
    if row is None:
        return _page("링크를 찾을 수 없어요", "<p>메일의 링크를 다시 확인해 주세요.</p>", 404)
    async with get_engine().begin() as conn:
        await conn.execute(
            update(guardian_consent)
            .where(
                guardian_consent.c.consent_id == row["consent_id"],
                guardian_consent.c.withdrawn_at.is_(None),
            )
            .values(withdrawn_at=datetime.now(UTC))
        )
        await conn.execute(
            update(pilot_student)
            .where(pilot_student.c.consent_id == row["consent_id"])
            .values(active=False)
        )
    return _page("참여를 중단했어요", "<p>그동안 함께해 주셔서 고마워요.</p>")


async def require_active(nickname: str) -> None:
    """파일럿에서 중단된 학생이면 403.

    파일럿 대장에 없는 닉네임(테스트·시뮬레이터)은 그대로 둔다.
    """
    await ensure_pilot_schema()
    async with get_engine().connect() as conn:
        active = (
            await conn.execute(
                select(pilot_student.c.active).where(pilot_student.c.nickname == nickname)
            )
        ).scalar_one_or_none()
    if active is False:
        raise HTTPException(status_code=403, detail="참여가 중단된 학생이에요")
