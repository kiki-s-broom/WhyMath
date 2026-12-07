"""골든 패스 저장소(GP-6) — PostgreSQL golden 스키마의 학생·세션·턴 기록과 숙련도 갱신.

S22: T1 평가기 기록용 표 `golden.eval_log`가 하나 더 있다(턴 표에는 열을 더하지 않는다).
S32: T3 숙련도 섀도 표 `golden.mastery_shadow`가 하나 더 있다(학생 표에는 열을 더하지 않는다).
S46: 숙련도를 단원별로 쌓는 표 `golden.student_units`(복합 키 nickname+unit · 분기 장부 B7).
     `golden.students`는 닉네임 대장으로 남고 그 `mastery` 열은 더 갱신하지 않는다(옛 값은
     시작 시 1회 `migrate_mastery_to_units`가 `unit='linear_fn'` 행으로 옮긴다).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    func,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID, insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from golden.core.contract import read_problems
from golden.core.loader import load_all

# 엔진은 골든 복사본을 쓴다(S20A 전이 의존 절단 · HARVEST.md) — 연결 주소는 WHYMATH_DATABASE_URL
from golden.db import get_engine

# 공유 계약의 표 3개 — Alembic 리비전 없이 앱 시작 시 create_all로 만든다
metadata = MetaData(schema="golden")

# 옛 숙련도(닉네임당 1행)를 옮겨 갈 단원 — 2단계 전에는 일차함수 단원만 있었다(S46 · B7)
LEGACY_MASTERY_UNIT = "linear_fn"

students = Table(
    "students",
    metadata,
    Column("nickname", Text, primary_key=True),
    Column("mastery", Numeric(3, 2), nullable=False, server_default=text("0")),
    Column("attempts", Integer, nullable=False, server_default=text("0")),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# S46(B7): 숙련도를 (닉네임, 단원)마다 1행. students와 열 모양이 같고 키에 unit만 더했다.
# 기존 표에 unit 열 + 복합 키를 거는 대신 새 표로 둔 이유: 옛 PK(nickname)를 바꾸는 ALTER가
# 필요 없고, 옛 코드로 되돌려도 students가 그대로 남아 있다(결정 기록 S46).
student_units = Table(
    "student_units",
    metadata,
    Column("nickname", Text, primary_key=True),
    Column("unit", Text, primary_key=True),
    Column("mastery", Numeric(3, 2), nullable=False, server_default=text("0")),
    Column("attempts", Integer, nullable=False, server_default=text("0")),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

sessions = Table(
    "sessions",
    metadata,
    Column("session_id", UUID(as_uuid=True), primary_key=True),
    Column("nickname", Text, nullable=False),
    Column("cursor", Integer, nullable=False, server_default=text("0")),
    # 세션의 단원(S41 · B1) — 옛 표에는 ensure_schema의 ALTER가 더한다
    Column("unit", Text, nullable=False, server_default=text("'linear_fn'")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

turns = Table(
    "turns",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("session_id", UUID(as_uuid=True), nullable=False),
    Column("problem_id", Text, nullable=False),
    Column("turn_no", Integer, nullable=False),
    Column("student_text", Text, nullable=False),
    Column("tutor_text", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("correct", Boolean, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# S22(1단계 T1): 튜터 되묻기 1건에 대한 평가기 판정 기록. GOLDEN_T1_RUBRIC=1일 때만 쓴다.
# turns에 열을 더하지 않으려고 표를 따로 둔다(공유 계약의 표 3개는 그대로). 턴 1개에 판정 1개.
# 응답 문장은 여기에 다시 적지 않는다 — 문장은 turns.tutor_text에 이미 있고 turn_id로 잇는다.
eval_log = Table(
    "eval_log",
    metadata,
    Column("turn_id", BigInteger, primary_key=True),
    Column("verdict_json", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# S32(1단계 T3): 판정 1건마다 두 엔진(simple·bkt)의 숙련도를 1행씩 쌓는다(append-only).
# students에 열을 더하지 않으려고 표를 따로 둔다. 플래그 GOLDEN_MASTERY_ENGINE과 무관하게 늘 쓴다.
# - simple 행의 값 = 그 판정 뒤 students.mastery(반올림된 값)와 같다.
# - bkt 행의 값 = 반올림하지 않은 확률(다음 판정의 prior로 그대로 쓴다).
# - id는 같은 학생·엔진의 "가장 최근 행"을 고르는 순서 키다
#   (updated_at만으로는 같은 시각이 겹칠 수 있다).
mastery_shadow = Table(
    "mastery_shadow",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("nickname", Text, nullable=False),
    Column("engine", Text, nullable=False),
    Column("mastery", Float, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("session_id", UUID(as_uuid=True), nullable=False),
    Column("problem_id", Text, nullable=False),
    # 이 판정 문항의 단원(S46 · B7) — bkt prior를 단원별로 잇는다. 옛 표에는 ensure_schema의 ALTER
    Column("unit", Text, nullable=False, server_default=text("'linear_fn'")),
)

_schema_ready = False


@dataclass(frozen=True)
class SessionRow:
    """golden.sessions 1행."""

    session_id: uuid.UUID
    nickname: str
    cursor: int
    unit: str = "linear_fn"


@dataclass(frozen=True)
class TurnRow:
    """golden.turns 1행 중 튜터가 대화 맥락으로 쓰는 부분."""

    turn_no: int
    student_text: str
    tutor_text: str
    kind: str


def _engine() -> AsyncEngine:
    """골든 엔진(연결 풀 없음 · NullPool)을 돌려준다.

    TestClient를 `with` 없이 쓰면 요청마다 새 이벤트 루프가 생긴다. 풀에 남은 asyncpg 연결은
    죽은 루프에 묶여 다음 요청에서 터지므로 풀을 쓰지 않는다(S4 실측 — `golden/db.py`).
    S20A 전에는 옛 `db.session.get_engine`을 `db_disable_pool=True`로 불렀다(같은 동작).
    """
    return get_engine()


async def ensure_schema() -> None:
    """`CREATE SCHEMA IF NOT EXISTS golden` + create_all. 앱 시작(lifespan)과 첫 사용 때 부른다.

    TestClient를 `with` 없이 쓰면 lifespan이 돌지 않으므로, 저장소 함수가 첫 호출에서 한 번 더
    부른다(이미 만들었으면 건너뛴다).
    """
    global _schema_ready
    if _schema_ready:
        return
    async with _engine().begin() as conn:
        await conn.execute(text("CREATE SCHEMA IF NOT EXISTS golden"))
        await conn.run_sync(metadata.create_all)
        # create_all은 이미 있는 표에 새 열을 더하지 않는다 — S41 unit 열(Alembic 없이 · 1단계 계약)
        await conn.execute(
            text(
                "ALTER TABLE golden.sessions "
                "ADD COLUMN IF NOT EXISTS unit TEXT NOT NULL DEFAULT 'linear_fn'"
            )
        )
        await migrate_mastery_to_units(conn)
    _schema_ready = True


async def migrate_mastery_to_units(conn: AsyncConnection) -> None:
    """S46(B7) 멱등 마이그레이션 — 앱 시작 시 ensure_schema가 1회 부른다(Alembic 없이).

    1. `golden.students`의 숙련도·시도 수·시각을 `golden.student_units`의 `unit='linear_fn'` 행으로
       복사한다. 이미 그 행이 있으면 건드리지 않는다(ON CONFLICT DO NOTHING) — 두 번 불러도 같고,
       옮긴 뒤 단원 표에서 바뀐 값을 옛 값으로 덮지 않는다.
    2. `golden.mastery_shadow`에 `unit` 열을 더한다(옛 행은 기본값 `linear_fn`).
    3. 섀도 행의 단원을 문항 ID로 다시 적는다 — 섀도는 문항 ID를 가지고 있어 정확히 알 수 있다
       (S40·S44처럼 S46 전에 연립 문항을 푼 행이 있다). 단원 → 문항 ID는 단원 폴더(`units/` · S68
       옛 경로 표 삭제)의 문항 파일에서 읽는다(단원 이름으로 갈라지지 않고 폴더를 그대로 쓴다).
       이미 맞는 행은 고치지 않는다.
    students 표에는 문항 ID가 없어 단원을 나눌 수 없다 — 지시문대로 전부 `linear_fn`이다.
    """
    await conn.execute(
        text(
            "INSERT INTO golden.student_units (nickname, unit, mastery, attempts, updated_at) "
            "SELECT nickname, :unit, mastery, attempts, updated_at FROM golden.students "
            "ON CONFLICT (nickname, unit) DO NOTHING"
        ),
        {"unit": LEGACY_MASTERY_UNIT},
    )
    await conn.execute(
        text(
            "ALTER TABLE golden.mastery_shadow "
            "ADD COLUMN IF NOT EXISTS unit TEXT NOT NULL DEFAULT 'linear_fn'"
        )
    )
    for unit, spec in load_all().items():
        ids = [str(problem["id"]) for problem in read_problems(spec.root)]
        await conn.execute(
            update(mastery_shadow)
            .where(mastery_shadow.c.problem_id.in_(ids), mastery_shadow.c.unit != unit)
            .values(unit=unit)
        )


def _to_float(value: Decimal | float | None) -> float:
    """numeric(3,2) 값을 float로 바꾼다(없으면 0.0)."""
    return float(value) if value is not None else 0.0


async def create_session(
    nickname: str, unit: str = "linear_fn", mastery_unit: str | None = None
) -> tuple[uuid.UUID, float]:
    """세션을 새로 발급한다. 같은 닉네임이 다시 오면 숙련도는 이어받고 session_id만 새로 만든다.

    `unit`은 세션의 단원이다(S41 · 혼합이면 `mixed` · S46). 돌려주는 숙련도는 `mastery_unit`
    단원의 값이다(S46 · B7 — 주지 않으면 `unit`). 혼합 세션은 api가 첫 문항의 단원을 넘긴다.
    `students`에는 닉네임 대장 행만 만든다(그 mastery 열은 더 쓰지 않는다).
    """
    await ensure_schema()
    session_id = uuid.uuid4()
    async with _engine().begin() as conn:
        await conn.execute(
            insert(students)
            .values(nickname=nickname)
            .on_conflict_do_nothing(index_elements=["nickname"])
        )
        await conn.execute(
            sessions.insert().values(session_id=session_id, nickname=nickname, unit=unit)
        )
        mastery = await _unit_mastery(conn, nickname, mastery_unit or unit)
    return session_id, _to_float(mastery)


async def _unit_mastery(conn: AsyncConnection, nickname: str, unit: str) -> Decimal | None:
    """단원 표에서 이 학생·단원의 숙련도(행이 없으면 None — 아직 그 단원을 푼 적 없음)."""
    value: Decimal | None = (
        await conn.execute(
            select(student_units.c.mastery).where(
                student_units.c.nickname == nickname, student_units.c.unit == unit
            )
        )
    ).scalar_one_or_none()
    return value


async def get_session(session_id: uuid.UUID) -> SessionRow | None:
    """세션 1행을 돌려준다. 없으면 None."""
    await ensure_schema()
    async with _engine().connect() as conn:
        row = (
            await conn.execute(
                select(
                    sessions.c.session_id, sessions.c.nickname, sessions.c.cursor, sessions.c.unit
                ).where(sessions.c.session_id == session_id)
            )
        ).first()
    if row is None:
        return None
    return SessionRow(
        session_id=row.session_id, nickname=row.nickname, cursor=row.cursor, unit=row.unit
    )


async def advance_cursor(session_id: uuid.UUID) -> int:
    """다음 문제로 넘어간다(cursor + 1). 새 cursor를 돌려준다. 순환은 호출자가 문항 수로 나눈다."""
    await ensure_schema()
    async with _engine().begin() as conn:
        new_cursor = (
            await conn.execute(
                update(sessions)
                .where(sessions.c.session_id == session_id)
                .values(cursor=sessions.c.cursor + 1)
                .returning(sessions.c.cursor)
            )
        ).scalar_one()
    return int(new_cursor)


async def record_turn(
    *,
    session_id: uuid.UUID,
    problem_id: str,
    turn_no: int,
    student_text: str,
    tutor_text: str,
    kind: str,
    correct: bool | None,
) -> int:
    """답변 1건(학생 입력 + 튜터 응답 또는 판정)을 golden.turns에 기록하고 그 행의 id를 돌려준다.

    id는 S22 평가 기록(`golden.eval_log.turn_id`)이 턴을 가리킬 때 쓴다. 쓰지 않는 호출자는 버린다.
    """
    await ensure_schema()
    async with _engine().begin() as conn:
        turn_id = (
            await conn.execute(
                turns.insert()
                .values(
                    session_id=session_id,
                    problem_id=problem_id,
                    turn_no=turn_no,
                    student_text=student_text,
                    tutor_text=tutor_text,
                    kind=kind,
                    correct=correct,
                )
                .returning(turns.c.id)
            )
        ).scalar_one()
    return int(turn_id)


async def record_eval(turn_id: int, verdict: dict[str, object]) -> None:
    """평가 기록 1건을 golden.eval_log의 그 턴 행에 합친다(플래그가 켜졌을 때만 api가 부른다).

    - S22 T1 판정(`evaluator`·`leak`…)과 S27 T2 매칭(`t2_misconception_id`…)이
      같은 턴에 둘 다 쓰일 수 있다.
    - 턴 1개에 행 1개(PK `turn_id`)를 지키려고, 행이 이미 있으면 JSON 객체를 합친다
      (뒤에 쓴 쪽이 같은 키를 덮음).
      두 평가의 키 이름은 겹치지 않는다(T2는 `t2_` 접두).
    """
    await ensure_schema()
    statement = insert(eval_log).values(turn_id=turn_id, verdict_json=verdict)
    statement = statement.on_conflict_do_update(
        index_elements=[eval_log.c.turn_id],
        set_={"verdict_json": eval_log.c.verdict_json.op("||")(statement.excluded.verdict_json)},
    )
    async with _engine().begin() as conn:
        await conn.execute(statement)


async def open_turns(session_id: uuid.UUID, problem_id: str) -> list[TurnRow]:
    """이 세션에서 이 문제를 지금 풀고 있는 동안의 튜터 턴 목록(마지막 판정 이후 것만).

    30문항을 돌고 같은 문제가 다시 나오면, 지난번 판정 이전의 턴은 세지 않는다.
    """
    await ensure_schema()
    async with _engine().connect() as conn:
        rows = (
            await conn.execute(
                select(turns.c.turn_no, turns.c.student_text, turns.c.tutor_text, turns.c.kind)
                .where(turns.c.session_id == session_id, turns.c.problem_id == problem_id)
                .order_by(turns.c.id)
            )
        ).all()
    current: list[TurnRow] = []
    for row in rows:
        if row.kind == "graded":
            current = []  # 지난 판정 이전 턴은 버린다
        else:
            current.append(
                TurnRow(
                    turn_no=row.turn_no,
                    student_text=row.student_text,
                    tutor_text=row.tutor_text,
                    kind=row.kind,
                )
            )
    return current


async def get_mastery(nickname: str, unit: str) -> float:
    """학생의 그 단원 숙련도(0.0~1.0 · S46 단원별). 그 단원 행이 없으면 0.0."""
    await ensure_schema()
    async with _engine().connect() as conn:
        value = await _unit_mastery(conn, nickname, unit)
    return _to_float(value)


async def set_mastery(nickname: str, unit: str, value: float) -> float:
    """그 단원 숙련도를 0.0~1.0으로 잘라내고 소수 둘째 자리로 반올림해 저장한다(행이 없으면 만든다).

    저장한 값을 돌려준다. 키는 (닉네임, 단원)이다(S46 · B7) — 단원 값은 키로만 쓴다.
    """
    await ensure_schema()
    clamped = round(min(1.0, max(0.0, value)), 2)
    statement = insert(student_units).values(
        nickname=nickname, unit=unit, mastery=Decimal(str(clamped))
    )
    statement = statement.on_conflict_do_update(
        index_elements=[student_units.c.nickname, student_units.c.unit],
        set_={"mastery": statement.excluded.mastery, "updated_at": func.now()},
    )
    async with _engine().begin() as conn:
        await conn.execute(statement)
    return clamped


async def get_shadow_mastery(nickname: str, engine: str, unit: str) -> float | None:
    """섀도 표에서 이 학생·엔진·단원의 가장 최근 숙련도. 없으면 None(호출자가 시작값을 정한다)."""
    await ensure_schema()
    async with _engine().connect() as conn:
        value = (
            await conn.execute(
                select(mastery_shadow.c.mastery)
                .where(
                    mastery_shadow.c.nickname == nickname,
                    mastery_shadow.c.engine == engine,
                    mastery_shadow.c.unit == unit,
                )
                .order_by(mastery_shadow.c.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    return None if value is None else float(value)


async def record_mastery_shadow(
    *,
    nickname: str,
    session_id: uuid.UUID,
    problem_id: str,
    unit: str,
    values: dict[str, float],
) -> None:
    """판정 1건의 엔진별 숙련도(엔진 이름 → 값)를 한 트랜잭션에 함께 쌓는다.

    엔진마다 1행이고 문항의 단원을 함께 적는다(S46).
    """
    await ensure_schema()
    async with _engine().begin() as conn:
        await conn.execute(
            mastery_shadow.insert(),
            [
                {
                    "nickname": nickname,
                    "engine": engine,
                    "mastery": value,
                    "session_id": session_id,
                    "problem_id": problem_id,
                    "unit": unit,
                }
                for engine, value in values.items()
            ],
        )
