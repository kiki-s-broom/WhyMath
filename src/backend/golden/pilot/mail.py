"""파일럿 메일 발송(S79) — SMTP 하나 · 템플릿 렌더 · 보낸 결과를 `report_log`에 1행.

백엔드에 메일 발송 코드가 없었다(사전 실측 — 알림은 웹훅뿐). 그래서 표준 `smtplib` 하나로 쓴다.

환경변수
- `PILOT_SMTP_URL`: `smtp://사용자:비밀번호@호스트:587`(STARTTLS) · `smtps://…:465`(TLS) ·
  `smtp+plain://호스트:포트`(암호화 없음 — 로컬 시험용 수신기만). 사용자·비밀번호는 URL 인코딩.
- `PILOT_MAIL_FROM`: 보내는 주소(없으면 SMTP 사용자 이름).
- `PILOT_MAIL_ALLOWLIST`: 쉼표 구분 주소. 값이 있으면 **그 밖의 주소로는 보내지 않는다**
  (AI 코호트 기간에는 Kiki 소유 테스트 주소만 — 실학생 대체 결정).

실패는 삼키지 않고 기록한다: `report_log.status='failed'` + 예외 타입명, warning 로그에도 타입명.
주소·본문은 로그와 표 어디에도 남기지 않는다.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import unquote, urlsplit

from golden.db import get_engine
from golden.pilot.tables import ensure_pilot_schema, report_log

logger = logging.getLogger(__name__)

# 템플릿 폴더 — 저장소 `golden/pilot/templates/`(이미지 안에서는 /app/golden/pilot/templates)
TEMPLATE_DIR = Path(__file__).resolve().parents[4] / "golden" / "pilot" / "templates"

_PLACEHOLDER = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")
_SMTP_TIMEOUT_S = 20.0


class SmtpNotConfiguredError(RuntimeError):
    """`PILOT_SMTP_URL`이 비어 있다 — 보낸 척하지 않는다."""


class RecipientNotAllowedError(RuntimeError):
    """`PILOT_MAIL_ALLOWLIST` 밖의 주소다 — 보내지 않는다."""


@dataclass(frozen=True)
class Rendered:
    """렌더한 메일 한 통(제목·본문)."""

    subject: str
    body: str


def render(name: str, values: dict[str, str]) -> Rendered:
    """`templates/<name>.md`를 읽어 `{{이름}}` 자리를 채운다.

    파일 첫 줄은 `제목: …`이고 빈 줄 뒤가 본문이다. 모르는 자리(값이 없는 `{{…}}`)는 KeyError —
    링크가 빠진 메일을 조용히 보내지 않는다.
    """
    raw = (TEMPLATE_DIR / f"{name}.md").read_text(encoding="utf-8")
    first, _, rest = raw.partition("\n")
    if not first.startswith("제목:"):
        raise ValueError(f"템플릿 {name}의 첫 줄이 '제목:'이 아니다")

    def fill(match: re.Match[str]) -> str:
        return values[match.group(1)]

    rendered = Rendered(
        subject=_PLACEHOLDER.sub(fill, first.removeprefix("제목:").strip()),
        body=_PLACEHOLDER.sub(fill, rest.lstrip("\n")),
    )
    if "{{" in rendered.subject + rendered.body:  # 이름 모양이 틀린 자리가 남았다
        raise ValueError(f"템플릿 {name}에 채우지 못한 자리가 있다")
    return rendered


class BaseUrlNotConfiguredError(RuntimeError):
    """`PILOT_BASE_URL`이 비어 있다 — 링크 없는 메일을 보내지 않는다."""


def base_url() -> str:
    """메일 속 링크의 앞부분(HTTPS 도메인 · 끝 '/' 없음). 없으면 BaseUrlNotConfiguredError."""
    base = os.environ.get("PILOT_BASE_URL", "").strip().rstrip("/")
    if not base:
        raise BaseUrlNotConfiguredError("PILOT_BASE_URL 미설정")
    return base


def _allowed(to: str) -> bool:
    """허용 목록이 비어 있으면 모두 허용, 있으면 그 주소만(대소문자 무시)."""
    raw = os.environ.get("PILOT_MAIL_ALLOWLIST", "")
    allow = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return not allow or to.strip().lower() in allow


def _send_blocking(to: str, rendered: Rendered) -> None:
    """SMTP로 한 통 보낸다(스레드에서 부른다). 실패는 예외로 올린다."""
    url = os.environ.get("PILOT_SMTP_URL", "").strip()
    if not url:
        raise SmtpNotConfiguredError("PILOT_SMTP_URL 미설정")
    if not _allowed(to):
        raise RecipientNotAllowedError("PILOT_MAIL_ALLOWLIST 밖의 주소")
    parts = urlsplit(url)
    user = unquote(parts.username or "")
    password = unquote(parts.password or "")
    host = parts.hostname or ""
    message = EmailMessage()
    message["Subject"] = rendered.subject
    message["From"] = os.environ.get("PILOT_MAIL_FROM", "").strip() or user
    message["To"] = to
    message.set_content(rendered.body)
    context = ssl.create_default_context()
    smtp: smtplib.SMTP
    if parts.scheme == "smtps":
        smtp = smtplib.SMTP_SSL(host, parts.port or 465, timeout=_SMTP_TIMEOUT_S, context=context)
    elif parts.scheme in ("smtp", "smtp+plain"):
        smtp = smtplib.SMTP(host, parts.port or 587, timeout=_SMTP_TIMEOUT_S)
    else:
        raise ValueError(f"모르는 SMTP 방식: {parts.scheme}")
    with smtp:
        if parts.scheme == "smtp":
            smtp.starttls(context=context)  # smtp:// 는 STARTTLS 필수(평문 전송 금지)
        if user:
            smtp.login(user, password)
        smtp.send_message(message)


async def send(
    to: str,
    template: str,
    values: dict[str, str],
    *,
    kind: str,
    consent_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
) -> bool:
    """메일 한 통을 보내고 결과를 `report_log`에 남긴다. 보냈으면 True.

    실패를 삼키는 범위는 발송 실패(SMTP·네트워크·설정·허용 목록)뿐이다 — 그 경우에도 표에
    `failed`와 예외 타입명이 남아 발송률(리포트 95% 게이트)에 그대로 보인다.
    """
    await ensure_pilot_schema()
    rendered = render(template, values)
    error_type: str | None = None
    try:
        await asyncio.to_thread(_send_blocking, to, rendered)
    except (smtplib.SMTPException, OSError, ValueError, RuntimeError) as exc:
        error_type = type(exc).__name__
        logger.warning("파일럿 메일 발송 실패 kind=%s error_type=%s", kind, error_type)
    async with get_engine().begin() as conn:
        await conn.execute(
            report_log.insert().values(
                kind=kind,
                consent_id=consent_id,
                student_id=student_id,
                status="failed" if error_type else "sent",
                error_type=error_type,
            )
        )
    return error_type is None
