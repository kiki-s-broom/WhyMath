"""S82 retention.sql·usage.sql — 가짜 코호트 2개(온보딩 주가 다름)에서 용어 표 정의대로 나오는지.

정의(지시서 용어 표): 분모 = 사전 평가까지 마친 학생 · 분자 = 온보딩 주를 1주차로 세어 N주차(월~금 ·
서울 시각)에 세션을 1회 이상 시작한 학생 · 코호트 = 온보딩 주.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from golden.db import get_engine
from golden.pilot.tables import assessment_result, ensure_pilot_schema, pilot_student
from sqlalchemy import text

from golden import store

SEOUL = ZoneInfo("Asia/Seoul")
ANALYSIS = Path(__file__).resolve().parents[3] / "golden" / "pilot" / "analysis"


def _kst(y: int, m: int, d: int, hh: int = 10, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=SEOUL)


# 코호트 1 = 2001-01-01(월) 주에 온보딩 · 코호트 2 = 2001-01-08(월) 주에 온보딩
# 학생: (키, 온보딩 시각, 사전 평가 끝냄?, 세션 시각들)
STUDENTS: list[tuple[str, datetime, bool, list[datetime]]] = [
    # s1: 2주차 세션 + 4주차 첫날 00:10 KST(= 전날 15:10 UTC — 서울 날짜로 4주차)
    ("s1", _kst(2001, 1, 3), True, [_kst(2001, 1, 10), _kst(2001, 1, 22, 0, 10)]),
    # s2: 3주차 금 23:30 KST · 4주차 토요일(월~금 밖 → 4주차 아님)
    ("s2", _kst(2001, 1, 4), True, [_kst(2001, 1, 19, 23, 30), _kst(2001, 1, 27)]),
    # s3: 사전 평가를 끝내지 않음 → 분모 밖(4주차 세션이 있어도)
    ("s3", _kst(2001, 1, 2), False, [_kst(2001, 1, 23)]),
    # s4: 사전 완료 · 세션 없음 → 분모 안 · 분자 밖
    ("s4", _kst(2001, 1, 5), True, []),
    # s5(코호트 2): 코호트 1의 4주차(1/24) = 자기 3주차 · 자기 4주차 1/31
    ("s5", _kst(2001, 1, 9), True, [_kst(2001, 1, 24), _kst(2001, 1, 31)]),
    # s6(코호트 2): 5주차에만 세션 → 2·3·4주차 모두 아님
    ("s6", _kst(2001, 1, 12, 23, 50), True, [_kst(2001, 2, 6)]),
]

# 정의에서 손으로 셈한 기대값: (온보딩 주, 주차) → (분모, 분자)
EXPECTED = {
    ("2001-01-01", 2): (3, 1),  # s1
    ("2001-01-01", 3): (3, 1),  # s2(금 23:30)
    ("2001-01-01", 4): (3, 1),  # s1(월 00:10) — s2 토요일은 아님
    ("2001-01-08", 2): (2, 0),
    ("2001-01-08", 3): (2, 1),  # s5(1/24)
    ("2001-01-08", 4): (2, 1),  # s5(1/31)
}


async def _seed() -> dict[str, uuid.UUID]:
    await store.ensure_schema()
    await ensure_pilot_schema()
    tag = uuid.uuid4().hex[:6]
    ids: dict[str, uuid.UUID] = {}
    async with get_engine().begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE golden.guardian_consent, golden.pilot_student, golden.report_log, "
                "golden.assessment_result"
            )
        )
        for key, onboarded, pre_done, session_times in STUDENTS:
            sid = uuid.uuid4()
            ids[key] = sid
            nickname = f"ret-{key}-{tag}"
            await conn.execute(
                pilot_student.insert().values(
                    student_id=sid,
                    nickname=nickname,
                    birth_ym="2012-05",
                    cohort="ai",
                    consent_id=uuid.uuid4(),
                    agreed_at=onboarded,
                    onboarded_at=onboarded,
                )
            )
            await conn.execute(
                assessment_result.insert().values(
                    assessment_id=uuid.uuid4(),
                    student_id=sid,
                    phase="pre",
                    form="A",
                    started_at=onboarded + timedelta(minutes=5),
                    finished_at=onboarded + timedelta(minutes=20) if pre_done else None,
                    score=6 if pre_done else None,
                )
            )
            for n, at in enumerate(session_times):
                session_id = uuid.uuid4()
                await conn.execute(
                    store.sessions.insert().values(
                        session_id=session_id, nickname=nickname, unit="linear_fn", created_at=at
                    )
                )
                # 판정 1 + 되묻기 1(사용량 쿼리용) — 세션마다 문항 하나
                for kind in ("tutor_turn", "graded"):
                    await conn.execute(
                        store.turns.insert().values(
                            session_id=session_id,
                            problem_id=f"LF-{n:02d}",
                            turn_no=0,
                            student_text="x",
                            tutor_text="y",
                            kind=kind,
                            correct=True,
                            created_at=at,
                        )
                    )
    return ids


async def _run(name: str) -> list[dict[str, Any]]:
    sql = (ANALYSIS / name).read_text(encoding="utf-8")
    async with get_engine().connect() as conn:
        result = await conn.exec_driver_sql(sql)
        return [dict(r) for r in result.mappings().all()]


@pytest.fixture
def cohorts(pilot_env: Any) -> dict[str, uuid.UUID]:
    return asyncio.run(_seed())


def test_retention_matches_definition_on_two_cohorts(cohorts: dict[str, uuid.UUID]) -> None:
    rows = asyncio.run(_run("retention.sql"))
    got = {(r["onboarding_week"], r["week_no"]): (r["denominator"], r["retained"]) for r in rows}
    assert got == EXPECTED
    assert {r["cohort"] for r in rows} == {"ai"}
    pct = {(r["onboarding_week"], r["week_no"]): r["retention_pct"] for r in rows}
    assert pct[("2001-01-01", 4)] == Decimal("33.3")
    assert pct[("2001-01-08", 4)] == Decimal("50.0")


def test_kst_boundary_is_the_reason_s1_counts() -> None:
    """s1의 4주차 세션은 UTC로는 3주차 일요일이다 — 서울 시각으로 세야 4주차가 된다(정의 = 서울)."""
    at = STUDENTS[0][3][1]
    assert at.astimezone(UTC).weekday() == 6  # 일요일(UTC)
    assert at.weekday() == 0  # 월요일(서울)


def test_usage_counts_sessions_and_problems(cohorts: dict[str, uuid.UUID]) -> None:
    rows = asyncio.run(_run("usage.sql"))
    by_id = {r["student_id"]: r for r in rows}
    assert len(by_id) == len(STUDENTS)  # 사전 평가 여부와 무관하게 대장 전원
    for key, _, _, session_times in STUDENTS:
        row = by_id[cohorts[key]]
        assert row["sessions"] == len(session_times)
        assert row["problems_graded"] == len(session_times)
        assert row["problems_attempted"] == len(session_times)
    assert "nickname" not in rows[0]  # 닉네임은 내보내지 않는다
    assert by_id[cohorts["s5"]]["onboarding_week"] == "2001-01-08"
