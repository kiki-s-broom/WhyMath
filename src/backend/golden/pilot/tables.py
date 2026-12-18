"""파일럿 표 4개(S79 셋 + S82 하나).

guardian_consent · pilot_student · report_log · assessment_result.

골든 저장소(`golden/store.py`)와 같은 방식이다: Alembic 리비전 없이 첫 사용 때 create_all로
`golden` 스키마 안에 만든다. 표를 `store.metadata`에 섞지 않고 따로 둔 이유는 골든 패스
(GP-1~GP-6) 표 묶음을 파일럿 코드가 바꾸지 않게 하려는 것이다.

개인정보는 셋만(공통 규칙 9): 닉네임·생년월·보호자 이메일. 보호자 이메일은 **암호문만** 저장한다
(`guardian_email_enc`·`guardian_email_nonce` — 평문 열이 없다). 실명·전화번호·학교명 열은 없다.
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    LargeBinary,
    MetaData,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from golden import store
from golden.db import get_engine

metadata = MetaData(schema="golden")

# 보호자 1명 = 초대 1건 = 학생 1명. 토큰 셋은 용도가 달라 따로 뽑는다
# (하나가 새어도 다른 일을 못 한다).
guardian_consent = Table(
    "guardian_consent",
    metadata,
    Column("consent_id", UUID(as_uuid=True), primary_key=True),
    # 보호자 이메일 — AES-256-GCM 봉투 암호문과 nonce(평문 열 없음)
    Column("guardian_email_enc", LargeBinary, nullable=False),
    Column("guardian_email_nonce", LargeBinary, nullable=False),
    Column("token", Text, nullable=False, unique=True),  # 동의 링크(1회용)
    Column("student_code", Text, nullable=False, unique=True),  # 학생 참여 코드(1회용)
    Column("withdraw_token", Text, nullable=False, unique=True),  # 참여 중단 링크
    Column("cohort", Text, nullable=False, server_default=text("'ai'")),
    Column("consent_scope", JSONB, nullable=True),  # 체크한 항목 이름 목록
    Column("consented_at", DateTime(timezone=True), nullable=True),
    Column("withdrawn_at", DateTime(timezone=True), nullable=True),
    Column("student_id", UUID(as_uuid=True), nullable=True),  # 온보딩이 끝나면 채운다
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

pilot_student = Table(
    "pilot_student",
    metadata,
    Column("student_id", UUID(as_uuid=True), primary_key=True),
    Column("nickname", Text, nullable=False, unique=True),  # 골든 세션의 학생 식별자와 같다
    Column("birth_ym", Text, nullable=False),  # 'YYYY-MM' — 만 14세 판정용(일은 받지 않는다)
    Column("cohort", Text, nullable=False),
    Column("consent_id", UUID(as_uuid=True), nullable=False),
    Column("agreed_at", DateTime(timezone=True), nullable=False),  # 학생 본인 동의 다섯 줄
    Column("onboarded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("active", Boolean, nullable=False, server_default=text("true")),
)

# 보낸 메일 1통 = 1행(동의·초대·주간 리포트). 실패도 남긴다
# — 예외 타입명만(본문·주소는 남기지 않는다).
report_log = Table(
    "report_log",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("kind", Text, nullable=False),  # consent | invite | weekly | daily(S82)
    Column("consent_id", UUID(as_uuid=True), nullable=True),
    Column("student_id", UUID(as_uuid=True), nullable=True),
    Column("sent_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("status", Text, nullable=False),  # sent | failed
    Column("error_type", Text, nullable=True),
)

# S82 사전·사후 평가 1회 = 1행(학생 × 단계 pre/post 하나씩). 공유 계약 열(student_id · form ·
# started_at · finished_at · score · item_results)에 키 `assessment_id`와 단계 `phase`를 더했다
# — 한 학생이 두 번(사전·사후) 보므로 단계 없이는 행을 가를 수 없다.
# `item_results`는 푼 순서대로 [{"item_id", "correct", "answered_at"}]
# — 학생이 낸 글은 남기지 않는다(판정만 쓴다 · 자유 입력에 섞일 수 있는 개인정보를 표에 두지
# 않는다). 길이가 곧 다음 문항 위치다.
assessment_result = Table(
    "assessment_result",
    metadata,
    Column("assessment_id", UUID(as_uuid=True), primary_key=True),
    Column("student_id", UUID(as_uuid=True), nullable=False),
    Column("phase", Text, nullable=False),  # pre | post
    Column("form", Text, nullable=False),  # A | B
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("score", SmallInteger, nullable=True),  # 0~10 · 끝낼 때 채운다
    Column("item_results", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    UniqueConstraint("student_id", "phase", name="uq_assessment_student_phase"),
    CheckConstraint("phase in ('pre', 'post')", name="ck_assessment_phase"),
    CheckConstraint("form in ('A', 'B')", name="ck_assessment_form"),
    CheckConstraint("score is null or score between 0 and 10", name="ck_assessment_score"),
)

_ready = False


async def ensure_pilot_schema() -> None:
    """골든 스키마를 먼저 보장하고 파일럿 표 4개를 만든다(이미 있으면 건너뛴다)."""
    global _ready
    if _ready:
        return
    await store.ensure_schema()  # CREATE SCHEMA golden
    async with get_engine().begin() as conn:
        await conn.run_sync(metadata.create_all)
    _ready = True
