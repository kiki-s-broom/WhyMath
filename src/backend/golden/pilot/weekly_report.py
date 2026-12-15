"""보호자 주간 리포트(S79) — 매주 금 18:00(서울) 보호자별 메일 1통 네 줄.

네 줄: ①세션 수·시간 ②푼 문항 수·정답률 ③가장 오래 걸린 문제의 단원 ④다음 주 권장.
점수 비교·순위·다른 학생 언급은 없다(학생 자신의 지난 7일만 본다).

보내는 대상 = 활성 학생(`pilot_student.active`)이 있고 중단하지 않은 보호자 전부. 결과는
`report_log`(kind='weekly')에 1통 1행 — 발송 수 = 활성 보호자 수인지가 금요일 점검 항목이다.

실행(VM cron · 금 18:00 KST): `cd /app/src/backend && python -m golden.pilot.weekly_report`
종료 코드: 0 = 전부 보냄 · 1 = 한 통이라도 실패(표에 실패 타입이 남는다) · 2 = 보낼 대상이 0명.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from golden import store
from golden.core.contract import read_problems
from golden.core.loader import load_all
from golden.db import dispose_engine, get_engine
from golden.pilot import mail
from golden.pilot.consent import guardian_email
from golden.pilot.tables import ensure_pilot_schema, guardian_consent, pilot_student

WINDOW = timedelta(days=7)
RECOMMEND = "다음 주 권장: 주 3회, 한 번에 15분"


@dataclass(frozen=True)
class Week:
    """한 학생의 지난 7일 숫자(리포트 네 줄의 재료)."""

    sessions: int
    minutes: int
    solved: int
    correct: int
    slowest_unit: str | None


def _unit_names() -> dict[str, str]:
    """문항 ID → 단원 이름(한국어). 단원 폴더에서 읽는다(코어 Contract)."""
    names: dict[str, str] = {}
    for spec in load_all().values():
        for problem in read_problems(spec.root):
            names[str(problem["id"])] = spec.name_ko or spec.unit_id
    return names


async def week_of(nickname: str, until: datetime) -> Week:
    """`until` 앞 7일 동안 이 닉네임의 세션·턴으로 네 줄 숫자를 만든다.

    - 세션 시간 = 세션 시작부터 그 세션 마지막 턴까지(턴이 없으면 0분).
    - 푼 문항 = 판정(graded) 턴 수 · 정답률 = 그중 맞은 비율.
    - 문항별 걸린 시간 = 앞 문항의 판정(없으면 세션 시작)부터 이 문항 판정까지. 가장 긴 문항의 단원.
    """
    since = until - WINDOW
    async with get_engine().connect() as conn:
        session_rows = (
            await conn.execute(
                select(store.sessions.c.session_id, store.sessions.c.created_at).where(
                    store.sessions.c.nickname == nickname,
                    store.sessions.c.created_at >= since,
                    store.sessions.c.created_at < until,
                )
            )
        ).all()
        ids = [row.session_id for row in session_rows]
        turn_rows = (
            (
                await conn.execute(
                    select(
                        store.turns.c.session_id,
                        store.turns.c.problem_id,
                        store.turns.c.kind,
                        store.turns.c.correct,
                        store.turns.c.created_at,
                    )
                    .where(store.turns.c.session_id.in_(ids))
                    .order_by(store.turns.c.session_id, store.turns.c.created_at, store.turns.c.id)
                )
            ).all()
            if ids
            else []
        )
    starts = {row.session_id: row.created_at for row in session_rows}
    last_turn: dict[object, datetime] = {}
    mark: dict[object, datetime] = dict(starts)  # 다음 문항의 시작 시각(앞 판정 또는 세션 시작)
    solved = correct = 0
    slowest: tuple[timedelta, str] | None = None
    for turn in turn_rows:
        last_turn[turn.session_id] = turn.created_at
        if turn.kind != "graded":
            continue
        solved += 1
        correct += 1 if turn.correct else 0
        spent = turn.created_at - mark[turn.session_id]
        if slowest is None or spent > slowest[0]:
            slowest = (spent, turn.problem_id)
        mark[turn.session_id] = turn.created_at
    total = sum(
        ((last_turn[sid] - start) for sid, start in starts.items() if sid in last_turn),
        timedelta(),
    )
    unit = _unit_names().get(slowest[1]) if slowest else None
    return Week(
        sessions=len(session_rows),
        minutes=round(total.total_seconds() / 60),
        solved=solved,
        correct=correct,
        slowest_unit=unit,
    )


def four_lines(week: Week) -> list[str]:
    """리포트 네 줄. 숫자는 이 학생 자신의 것뿐이다(비교·순위 없음)."""
    rate = f"{round(100 * week.correct / week.solved)}%" if week.solved else "-"
    return [
        f"이번 주 학습: {week.sessions}회, 약 {week.minutes}분",
        f"푼 문항: {week.solved}개, 정답률 {rate}",
        f"가장 오래 생각한 문제의 단원: {week.slowest_unit or '이번 주에는 없음'}",
        RECOMMEND,
    ]


async def send_all(until: datetime, *, dry_run: bool = False) -> dict[str, object]:
    """활성 학생의 보호자마다 한 통씩 보낸다. dry_run이면 보내지 않고 네 줄만 돌려준다."""
    await ensure_pilot_schema()
    await store.ensure_schema()
    async with get_engine().connect() as conn:
        rows = (
            (
                await conn.execute(
                    select(
                        pilot_student.c.student_id,
                        pilot_student.c.nickname,
                        guardian_consent,
                    )
                    .join(
                        guardian_consent,
                        guardian_consent.c.consent_id == pilot_student.c.consent_id,
                    )
                    .where(
                        pilot_student.c.active.is_(True), guardian_consent.c.withdrawn_at.is_(None)
                    )
                    .order_by(pilot_student.c.onboarded_at)
                )
            )
            .mappings()
            .all()
        )
    sent = failed = 0
    previews: list[list[str]] = []
    base = "" if dry_run else mail.base_url()
    for row in rows:
        lines = four_lines(await week_of(row["nickname"], until))
        previews.append(lines)
        if dry_run:
            continue
        ok = await mail.send(
            guardian_email(dict(row)),
            "weekly_report",
            {
                "nickname": row["nickname"],
                "line1": lines[0],
                "line2": lines[1],
                "line3": lines[2],
                "line4": lines[3],
                "withdraw_link": f"{base}/pilot/withdraw/{row['withdraw_token']}",
            },
            kind="weekly",
            consent_id=row["consent_id"],
            student_id=row["student_id"],
        )
        sent += 1 if ok else 0
        failed += 0 if ok else 1
    return {"targets": len(rows), "sent": sent, "failed": failed, "dry_run": dry_run}


async def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="보호자 주간 리포트 발송(금 18:00 KST)")
    parser.add_argument("--dry-run", action="store_true", help="보내지 않고 대상 수만 센다")
    args = parser.parse_args(argv)
    try:
        result = await send_all(datetime.now(UTC), dry_run=args.dry_run)
    finally:
        await dispose_engine()
    # 네 줄 미리보기는 출력하지 않는다(닉네임·학습 기록이 로그에 남지 않게) — 건수만
    print(json.dumps(result, ensure_ascii=False))
    if result["targets"] == 0:
        return 2
    return 1 if result["failed"] else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
