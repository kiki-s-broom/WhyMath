"""07:00 일일 운영 리포트(S82) — 어제(서울 날짜 00:00~24:00) 숫자를 PostgreSQL에서 그대로 읽어
메일 1통.

시간대: **서울(Asia/Seoul · KST)**. 학생·운영자가 서울 날짜로 하루를 세고
(월·수·금 운영 · 07:00 발송), VM 시계도 S78 런북이 Asia/Seoul로 맞춘다.
창은 [어제 00:00 KST, 오늘 00:00 KST) — DB의 timestamptz와 그대로 비교한다
(서머타임이 없어 하루는 늘 24시간).

숫자(반올림 말고는 손대지 않는다 · 출처 표가 없으면 지어내지 않고 "측정 안 됨")
- 활성 학생 수 = 창 안에 세션을 연 서로 다른 닉네임 수(`golden.sessions`).
- 세션 수 = 창 안에 열린 세션 수(`golden.sessions`). 세션 = 문제 1개 이상을 연 것
  — 앱은 세션을 열자마자 첫 문제를 받으므로(`golden_state.start`) 세션 행 1개 = 문제를 연
  세션 1개로 센다(`/next`는 기록이 없다).
- 5xx 수 · 평균 응답 시간 = **측정 안 됨** — PostgreSQL에 HTTP 상태·응답 시간을 남기는 표가 없다
  (Caddy JSON 로그에는 있지만 DB가 아니다 · 요청 기록 표는 이 작업 범위 밖이라 만들지 않았다).
- 결함 신고 수 = **측정 안 됨** — 결함 신고를 받는 표가 없다(결함 목록은 WEEKLY.md에 사람이 적는다).
- 끝에 AI 운영 보조 세 줄(`ai_assist`) — VM에서는 Kiki 머신 야간 배치가 올린 결과 파일을 붙인다.

"답을 내지 않은 세션" = 창 안 세션 중 턴이 하나도 없거나(첫 문제를 열고 떠남)
마지막 턴이 튜터 되묻기인 것(되묻기를 받고 다시 답하지 않음). 분류에 넣는 것은
뒤쪽(튜터 발화가 있는 것)의 마지막 튜터 발화이고, 마스킹 필터(`pilot/mask.py`)를 거친 글만
VM 밖으로 나간다.

실행(VM cron 07:00 KST · 런북):
  python -m golden.pilot.ops.daily_report report [--date D] [--dry-run] [--assist-file 경로|-]
  python -m golden.pilot.ops.daily_report dropoffs [--date D]   # 마스킹 발화 JSON(표준 출력)
  python -m golden.pilot.ops.daily_report utterances [--date D]  # 마스킹 학생 글(Laya 섀도 배치)
  (D = YYYY-MM-DD · 기본 서울 어제)
종료 코드(report): 0 = 보냄(또는 dry-run 출력) · 1 = 발송 실패(report_log에 타입명)
· 2 = 수신 주소 미설정.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from golden import store
from golden.db import dispose_engine, get_engine
from golden.pilot import mail, mask
from golden.pilot.ops import ai_assist

logger = logging.getLogger(__name__)

SEOUL = ZoneInfo("Asia/Seoul")
# Laya 섀도 배치로 내보내는 학생 글 상한(하루 · AI 코호트 20명 × 문항 5 × 되묻기 3 ≈ 300의 여유)
UTTERANCE_LIMIT = 2000
MAIL_TO_ENV = "PILOT_REPORT_MAIL_TO"
NOT_MEASURED = "측정 안 됨"
_WEEKDAYS = "월화수목금토일"


@dataclass(frozen=True)
class Metric:
    """리포트 한 줄 — 값이 None이면 측정 안 됨(이유를 함께 적는다)."""

    label: str
    value: int | float | None
    note: str = ""

    def line(self) -> str:
        """메일 본문 한 줄."""
        if self.value is None:
            return f"{self.label}: {NOT_MEASURED} ({self.note})"
        return f"{self.label}: {self.value}"


@dataclass(frozen=True)
class Report:
    """하루치 리포트 — 숫자 줄과 운영 보조 세 줄."""

    day: date
    metrics: tuple[Metric, ...]
    assist: tuple[str, ...]

    def value(self, label: str) -> int | float | None:
        """이름으로 숫자 하나(테스트·대조용)."""
        return next(m.value for m in self.metrics if m.label == label)

    def body(self) -> str:
        """메일 본문(개인정보 없음 — 건수·세션 ID·유형 이름뿐)."""
        head = f"와이매스 파일럿 일일 리포트 — {day_label(self.day)} 00:00~24:00 (서울 시각)"
        lines = [head, "", *(m.line() for m in self.metrics), ""]
        lines.append("AI 운영 보조(로컬 Ollama · 게이트 아님)")
        lines.extend(self.assist)
        lines.append("")
        lines.append(
            "읽는 법: AI 코호트 기간의 활성 학생·세션 수는 드라이버 실행 일정이 정한 설계값이다"
            "(측정값 아님 · 실학생 대체 결정)."
        )
        return "\n".join(lines) + "\n"


def day_label(day: date) -> str:
    """'2027-03-22(월)'."""
    return f"{day.isoformat()}({_WEEKDAYS[day.weekday()]})"


def yesterday(now: datetime | None = None) -> date:
    """서울 날짜로 어제."""
    current = now.astimezone(SEOUL) if now is not None else datetime.now(SEOUL)
    return current.date() - timedelta(days=1)


def window(day: date) -> tuple[datetime, datetime]:
    """[그날 00:00 KST, 다음 날 00:00 KST) — 시간대가 붙은 시각."""
    start = datetime.combine(day, time(0, 0), tzinfo=SEOUL)
    return start, start + timedelta(days=1)


async def _sessions_and_last_turns(day: date) -> list[dict[str, Any]]:
    """창 안 세션마다 (세션 ID·닉네임·마지막 턴 종류·마지막 튜터 발화·마지막 턴 시각)."""
    start, end = window(day)
    async with get_engine().connect() as conn:
        sessions = (
            await conn.execute(
                select(
                    store.sessions.c.session_id,
                    store.sessions.c.nickname,
                    store.sessions.c.created_at,
                )
                .where(store.sessions.c.created_at >= start, store.sessions.c.created_at < end)
                .order_by(store.sessions.c.created_at, store.sessions.c.session_id)
            )
        ).all()
        ids = [row.session_id for row in sessions]
        turns = (
            (
                await conn.execute(
                    select(
                        store.turns.c.session_id,
                        store.turns.c.kind,
                        store.turns.c.tutor_text,
                        store.turns.c.created_at,
                    )
                    .where(store.turns.c.session_id.in_(ids))
                    .order_by(store.turns.c.session_id, store.turns.c.id)
                )
            ).all()
            if ids
            else []
        )
    last: dict[object, Any] = {}
    for turn in turns:
        last[turn.session_id] = turn  # id 순이라 마지막에 남는 것이 마지막 턴
    out: list[dict[str, Any]] = []
    for row in sessions:
        final = last.get(row.session_id)
        out.append(
            {
                "session_id": str(row.session_id),
                "nickname": row.nickname,
                "last_kind": final.kind if final is not None else None,
                "last_tutor_text": final.tutor_text if final is not None else None,
                "last_at": final.created_at if final is not None else row.created_at,
            }
        )
    return out


async def metrics(day: date) -> tuple[Metric, ...]:
    """숫자 다섯 줄 — DB에 있는 것은 그대로 세고, 없는 것은 측정 안 됨."""
    await store.ensure_schema()
    rows = await _sessions_and_last_turns(day)
    return (
        Metric("활성 학생 수", len({r["nickname"] for r in rows})),
        Metric("세션 수", len(rows)),
        Metric("5xx 수", None, "HTTP 상태를 남기는 DB 표가 없다"),
        Metric("평균 응답 시간(ms)", None, "응답 시간을 남기는 DB 표가 없다"),
        Metric("결함 신고 수", None, "결함 신고 표가 없다 — 결함 목록은 WEEKLY.md"),
    )


async def dropoffs(day: date) -> ai_assist.DropInput:
    """답을 내지 않은 세션 → 운영 보조 입력(마지막 튜터 발화 최대 20개 · **마스킹한 글**)."""
    await store.ensure_schema()
    rows = await _sessions_and_last_turns(day)
    unfinished = [r for r in rows if r["last_kind"] in (None, "tutor_turn")]
    with_text = [r for r in unfinished if r["last_kind"] == "tutor_turn"]
    # 최근에 끊긴 것부터 20개(같은 시각이면 세션 ID 순 · 결정론)
    with_text.sort(key=lambda r: (r["last_at"], r["session_id"]), reverse=True)
    items = tuple(
        ai_assist.DropItem(r["session_id"], mask.mask(str(r["last_tutor_text"])))
        for r in with_text[: ai_assist.MAX_ITEMS]
    )
    return ai_assist.DropInput(day=day.isoformat(), unfinished=len(unfinished), items=items)


def _parse_assist(raw: str) -> tuple[str, list[str]]:
    """배치 결과 JSON → (날짜, 세 줄). 모양이 틀리면 ValueError(JSON 오류 포함)."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("운영 보조 결과가 JSON 객체가 아니다")
    lines = data.get("lines")
    if not isinstance(lines, list) or len(lines) != 3 or not all(isinstance(x, str) for x in lines):
        raise ValueError("운영 보조 결과는 문자열 세 줄이어야 한다")
    return str(data.get("day")), lines


def assist_from_file(raw: str, day: date) -> tuple[str, ...]:
    """Kiki 머신 배치 결과(JSON)를 세 줄로. 비었거나 날짜가 다르면 "입력 없음" 한 줄(장애 아님).

    모양이 틀려도 리포트를 막지 않는다 — "입력 형식 오류" 한 줄과 경고 로그(예외 타입명만 ·
    내용은 남기지 않는다). 07:00 리포트의 숫자 줄이 운영 보조 때문에 빠지지 않게.
    """
    if not raw.strip():
        return (
            "AI 운영 보조: 입력 없음 — Kiki 머신 야간 배치 결과가 없다(장애 아님 · WEEKLY 기록)",
        )
    try:
        result_day, lines = _parse_assist(raw)
    except ValueError as exc:  # JSONDecodeError도 ValueError다
        logger.warning("운영 보조 결과 형식 오류: %s", type(exc).__name__)
        return (f"AI 운영 보조: 입력 형식 오류 — {type(exc).__name__}",)
    if result_day != day.isoformat():
        return (f"AI 운영 보조: 입력 없음 — 결과 날짜 {result_day}가 리포트 날짜와 다르다",)
    return tuple(lines)


async def utterances(day: date) -> dict[str, Any]:
    """Laya 섀도 야간 배치 입력 — 그날(서울) 튜터 되묻기 턴의 학생 글, **마스킹한 글만**.

    실시간 섀도(`intent_shadow.spawn`)가 튜터 되묻기 턴마다 불리므로 같은 모집단
    (`kind='tutor_turn'`)을 고른다. 원문은 VM 밖으로 나가지 않는다 — `mask.mask`를 거친 글만
    싣는다. 세션·문항·학생 ID와 정밀 시각도 싣지 않는다(섀도 레코드에 없는 것은 입력에도 없다).
    순서는 턴 순서(id)다.
    """
    await store.ensure_schema()
    start, end = window(day)
    async with get_engine().connect() as conn:
        texts = (
            await conn.execute(
                select(store.turns.c.student_text)
                .where(
                    store.turns.c.kind == "tutor_turn",
                    store.turns.c.created_at >= start,
                    store.turns.c.created_at < end,
                )
                .order_by(store.turns.c.id)
                .limit(UTTERANCE_LIMIT)
            )
        ).scalars()
        masked = [mask.mask(str(t)) for t in texts if str(t).strip()]
    return {"day": day.isoformat(), "items": [{"text": t} for t in masked]}


async def build_report(
    day: date,
    *,
    assist_raw: str | None = None,
    classifier: ai_assist.Classifier | None = None,
    model: str | None = None,
) -> Report:
    """하루치 리포트.

    `assist_raw`(배치 결과 JSON 글)가 있으면 그것을, 없으면 이 자리에서 분류한다.
    """
    numbers = await metrics(day)
    if assist_raw is not None:
        assist = assist_from_file(assist_raw, day)
    else:
        assist = tuple(await ai_assist.three_lines(await dropoffs(day), classifier, model))
    return Report(day=day, metrics=numbers, assist=assist)


async def send_report(report: Report) -> bool:
    """`PILOT_REPORT_MAIL_TO`로 1통 보낸다(결과는 report_log kind='daily').

    주소가 없으면 KeyError.
    """
    to = os.environ.get(MAIL_TO_ENV, "").strip()
    if not to:
        raise KeyError(MAIL_TO_ENV)
    return await mail.send(
        to,
        "daily_report",
        {"day": day_label(report.day), "body": report.body()},
        kind="daily",
    )


def _read_assist(path: str | None) -> str | None:
    """`--assist-file` 값 → 글(`-`면 표준 입력 · 없는 파일이면 빈 글 = 입력 없음)."""
    if path is None:
        return None
    if path == "-":
        return sys.stdin.read()
    file = Path(path)
    return file.read_text(encoding="utf-8-sig") if file.is_file() else ""


async def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="파일럿 07:00 일일 리포트(S82)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rep = sub.add_parser("report", help="리포트 1통 보내기")
    rep.add_argument("--date", type=date.fromisoformat, default=None, help="기본 = 서울 어제")
    rep.add_argument("--dry-run", action="store_true", help="보내지 않고 본문을 출력")
    rep.add_argument(
        "--assist-file",
        default=None,
        help="Kiki 머신 배치 결과 JSON(-면 표준 입력). 없으면 이 자리에서 분류(로컬 Ollama)",
    )
    drop = sub.add_parser("dropoffs", help="마스킹된 끊김 발화 JSON을 표준 출력으로")
    drop.add_argument("--date", type=date.fromisoformat, default=None, help="기본 = 서울 어제")
    utt = sub.add_parser(
        "utterances", help="마스킹된 학생 글 JSON(Laya 섀도 배치용)을 표준 출력으로"
    )
    utt.add_argument("--date", type=date.fromisoformat, default=None, help="기본 = 서울 어제")
    args = parser.parse_args(argv)
    day = args.date or yesterday()
    try:
        if args.cmd == "utterances":
            print(json.dumps(await utterances(day), ensure_ascii=False))
            return 0
        if args.cmd == "dropoffs":
            data = await dropoffs(day)
            print(json.dumps(data.to_json(), ensure_ascii=False))
            return 0
        if not args.dry_run and not os.environ.get(MAIL_TO_ENV, "").strip():
            print(f"FAIL {MAIL_TO_ENV} 미설정 — 보내지 않았다", file=sys.stderr)
            return 2
        report = await build_report(day, assist_raw=_read_assist(args.assist_file))
        if args.dry_run:
            print(report.body(), end="")
            return 0
        sent = await send_report(report)
    finally:
        await dispose_engine()
    print(f"DAILY_REPORT day={day.isoformat()} sent={sent}")
    return 0 if sent else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
