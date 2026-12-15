"""S78 — 파일럿 VM 운영용 엔드포인트 `GET /golden/health`와 "점검 중" 스위치.

- `GET /golden/health`: DB에 `select 1`을 보내 본다.
  되면 200 `{"ok": true, "db": true, "version": sha}`,
  안 되면 503 `{"ok": false, "db": false, ...}`.
  외부 가용성 체크(UptimeRobot 등)가 이 주소의 상태 코드를 본다. DB가 죽었는데 200을 내면
  체크가 다운을 잡지 못하므로 503이다.
  `version`은 이미지 빌드 때 넣은 `GOLDEN_GIT_SHA`(없으면 "unknown").
- 점검 중(`PILOT_MAINTENANCE=1`): health를 뺀 `/golden/*` 요청에 503 안내 JSON을 돌려준다.
  RUNBOOK의 세 절차 밖 장애일 때 켠다. 환경변수는 요청 시점에 읽는다(재시작 없이 못 바꾸지만
  테스트에서 끄고 켤 수 있게).
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from golden.db import get_engine

logger = logging.getLogger(__name__)

# 환경변수 이름(공유 계약 「HTTP·테이블·환경변수」 · 제안값 그대로)
MAINTENANCE_ENV = "PILOT_MAINTENANCE"
VERSION_ENV = "GOLDEN_GIT_SHA"

# health 경로 — 점검 중에도 열어 둔다(외부 체크가 서버 생존과 점검 상태를 구분할 수 있게)
HEALTH_PATH = "/golden/health"

# DB ping 제한 시간(초) — 외부 체크의 응답 대기보다 짧게
DB_PING_TIMEOUT_S = 3.0

# 점검 중 안내(앱이 그대로 보여 줄 한 줄 · 비난·추측 표현 없음)
MAINTENANCE_MESSAGE = "지금은 점검 중이에요. 잠시 뒤에 다시 열어 주세요."

router = APIRouter(prefix="/golden")


def maintenance_on() -> bool:
    """`PILOT_MAINTENANCE=1`이면 점검 중이다(다른 값·없음은 꺼짐)."""
    return os.environ.get(MAINTENANCE_ENV) == "1"


async def _db_ok() -> bool:
    """DB에 select 1을 보낸다. 실패하면 예외 타입명만 남기고 False(값·주소는 남기지 않는다)."""
    try:
        async with get_engine().connect() as conn:
            await asyncio.wait_for(conn.execute(text("select 1")), timeout=DB_PING_TIMEOUT_S)
    # 접속 거부·DNS(OSError) · 인증·쿼리(SQLAlchemyError) · 제한 시간(TimeoutError)만 다운으로 판정한다
    except (OSError, SQLAlchemyError, TimeoutError) as exc:
        logger.warning("golden health DB ping 실패: %s", type(exc).__name__)
        return False
    return True


@router.get("/health")
async def health() -> JSONResponse:
    """서버·DB 생존 확인 — DB가 되면 200, 안 되면 503."""
    db = await _db_ok()
    body = {
        "ok": db,
        "db": db,
        "version": os.environ.get(VERSION_ENV) or "unknown",
        "maintenance": maintenance_on(),
    }
    return JSONResponse(body, status_code=200 if db else 503)


async def maintenance_gate(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """점검 중이면 health 밖의 `/golden/*` 요청을 503 안내로 막는다(HTTP 미들웨어)."""
    path = request.url.path
    if maintenance_on() and path.startswith("/golden/") and path != HEALTH_PATH:
        return JSONResponse({"maintenance": True, "detail": MAINTENANCE_MESSAGE}, status_code=503)
    return await call_next(request)
