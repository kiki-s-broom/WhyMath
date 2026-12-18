"""사전·사후 평가 API(S82) — 평행형 A·B 10문항 · 튜터 없음 · 판정만 · 되돌아가기 없음 · 점수 0~10.

엔드포인트(접두 `/golden/assessment` — VM의 Caddy가 `/golden/*`만 내보내므로 앱이 닿는 접두에 둔다)
- `GET  /pending?nickname=` — 지금 보여 줄 평가(`pre`·`post`·null). 앱은 세션을 연 뒤 이 값이 있으면
  문제 화면 대신 평가 화면을 띄운다. 온보딩(`/pilot/onboard`)을 마친 학생은 사전을 끝낼 때까지
  `pre`가 나온다 = **사전 평가는 온보딩 끝에 자동**.
- `POST /start` — {nickname, phase} → 평가 1건(이미 있으면 그 건을 이어서 · 끝났으면 409).
- `GET  /next?assessment_id=` — 다음 문항 1개(정답·힌트 없음). 다 풀었으면 `done: true`.
- `POST /answer` — {assessment_id, item_id, text}. **지금 차례 문항만** 받는다 — 앞 문항·이미 푼
  문항·건너뛴 문항은 409(되돌아가기·건너뛰기 없음). 판정은 core 비교기 그대로(튜터 호출 0).
  응답에 맞음/틀림을 싣지 않는다(시험 중 피드백이 다음 문항·사후 평가에 섞이지 않게)
  — 표에는 남는다.
- `POST /finish` — 10문항을 다 냈으면 점수(맞은 수 0~10)를 적고 끝낸다. 덜 냈으면 409.

사후 평가 스위치: 환경변수 `PILOT_POST_TEST_OPEN=1`일 때만 `post`를 낸다(사전을 끝낸 학생만).
날짜를 코드에 박지 않은 이유: AI 코호트는 운영 기간을 줄일 수 있어(공유 계약 「달력」) S98의 날짜가
정해져 있지 않다 — S98 세션이 VM `.env`에서 켠다(런북 · 되돌리기 = 0으로).

학생 식별: 골든 패스와 같이 닉네임(파일럿 대장 `pilot_student`에 있는 닉네임만 — 없으면 pending은
null, start는 404). 중단한 학생은 403(`consent.require_active`).
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert

from golden import problems
from golden.core import grade as core_grade
from golden.core.loader import load_all
from golden.db import get_engine
from golden.pilot import consent
from golden.pilot.assessment_forms import FORMS_PATH, HOLDOUT_PATH, PER_FORM, form_for
from golden.pilot.tables import assessment_result, ensure_pilot_schema, pilot_student

router = APIRouter(prefix="/golden/assessment")

POST_OPEN_ENV = "PILOT_POST_TEST_OPEN"
PHASES = ("pre", "post")


class FormsDriftError(RuntimeError):
    """forms.json이 지금 holdout.json으로 만든 것이 아니다.

    다시 생성해야 한다(조용히 쓰지 않는다).
    """


@lru_cache(maxsize=1)
def _bank() -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
    """(폼 → 문항 ID 10개, 문항 ID → 홀드아웃 문항). holdout 지문이 forms.json과 다르면 멈춘다."""
    raw = HOLDOUT_PATH.read_bytes()
    forms_doc = json.loads(FORMS_PATH.read_text(encoding="utf-8"))
    if forms_doc.get("holdout_sha256") != hashlib.sha256(raw).hexdigest():
        raise FormsDriftError("holdout.json이 바뀌었다 — python -m golden.pilot.assessment_forms")
    holdout = json.loads(raw.decode("utf-8"))
    by_id = {str(p["id"]): dict(p) for p in holdout["problems"]}
    forms = {name: [str(i) for i in ids] for name, ids in forms_doc["forms"].items()}
    for name, ids in forms.items():
        if len(ids) != PER_FORM or any(i not in by_id for i in ids):
            raise FormsDriftError(f"폼 {name}의 문항 목록이 홀드아웃과 맞지 않는다")
    return forms, by_id


def post_open() -> bool:
    """사후 평가 스위치(`PILOT_POST_TEST_OPEN=1`) — 요청 시점에 읽는다."""
    return os.environ.get(POST_OPEN_ENV) == "1"


def is_correct(item: dict[str, Any], text: str) -> bool:
    """홀드아웃 문항 판정 — 그 단원 폴더의 스펙으로 core 비교기를 부른다(튜터·LLM 0회)."""
    spec = load_all()[str(item["unit"])]
    return core_grade.is_correct(spec, item, text)


async def _student(nickname: str) -> dict[str, Any] | None:
    """파일럿 대장의 학생 1명(없으면 None)."""
    await ensure_pilot_schema()
    async with get_engine().connect() as conn:
        row = (
            (await conn.execute(select(pilot_student).where(pilot_student.c.nickname == nickname)))
            .mappings()
            .first()
        )
    return dict(row) if row is not None else None


async def _rows_of(student_id: uuid.UUID) -> dict[str, dict[str, Any]]:
    """학생의 평가 행(단계 → 행)."""
    async with get_engine().connect() as conn:
        rows = (
            (
                await conn.execute(
                    select(assessment_result).where(assessment_result.c.student_id == student_id)
                )
            )
            .mappings()
            .all()
        )
    return {str(r["phase"]): dict(r) for r in rows}


def _pending_phase(rows: dict[str, dict[str, Any]]) -> str | None:
    """보여 줄 단계 — 사전 미완이면 pre, (스위치 켜짐 + 사전 완료 + 사후 미완)이면 post."""
    pre = rows.get("pre")
    if pre is None or pre["finished_at"] is None:
        return "pre"
    post = rows.get("post")
    if post_open() and (post is None or post["finished_at"] is None):
        return "post"
    return None


async def _assessment(raw_id: str) -> dict[str, Any]:
    """평가 1건(없으면 404 · 학생이 중단했으면 403)."""
    try:
        assessment_id = uuid.UUID(raw_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="알 수 없는 assessment_id") from None
    await ensure_pilot_schema()
    async with get_engine().connect() as conn:
        row = (
            (
                await conn.execute(
                    select(assessment_result, pilot_student.c.nickname)
                    .join(
                        pilot_student,
                        pilot_student.c.student_id == assessment_result.c.student_id,
                    )
                    .where(assessment_result.c.assessment_id == assessment_id)
                )
            )
            .mappings()
            .first()
        )
    if row is None:
        raise HTTPException(status_code=404, detail="알 수 없는 assessment_id")
    await consent.require_active(str(row["nickname"]))
    return dict(row)


def _summary(row: dict[str, Any]) -> dict[str, object]:
    """평가 1건의 공개 모양(점수·문항별 정오는 싣지 않는다)."""
    return {
        "assessment_id": str(row["assessment_id"]),
        "phase": row["phase"],
        "form": row["form"],
        "total": PER_FORM,
        "answered": len(row["item_results"]),
        "finished": row["finished_at"] is not None,
    }


@router.get("/pending")
async def pending(nickname: str) -> dict[str, object]:
    """지금 보여 줄 평가 단계 — 파일럿 대장에 없는 닉네임(시험·시뮬레이터)은 늘 null."""
    student = await _student(nickname)
    if student is None or not student["active"]:
        return {"phase": None}
    return {"phase": _pending_phase(await _rows_of(student["student_id"]))}


class StartIn(BaseModel):
    """POST /golden/assessment/start 본문."""

    nickname: str = Field(min_length=1, max_length=20)
    phase: str = Field(pattern="^(pre|post)$")


@router.post("/start")
async def start(body: StartIn) -> dict[str, object]:
    """평가를 연다(이미 열려 있으면 그 건을 이어서 — 푼 문항은 그대로 · 되돌아가지 않는다)."""
    student = await _student(body.nickname)
    if student is None:
        raise HTTPException(status_code=404, detail="파일럿 학생이 아니에요")
    await consent.require_active(body.nickname)
    rows = await _rows_of(student["student_id"])
    existing = rows.get(body.phase)
    if existing is not None and existing["finished_at"] is not None:
        raise HTTPException(status_code=409, detail="이미 끝낸 평가예요")
    if body.phase == "post":
        pre = rows.get("pre")
        if pre is None or pre["finished_at"] is None:
            raise HTTPException(status_code=409, detail="사전 평가를 먼저 끝내야 해요")
        if not post_open():
            raise HTTPException(status_code=403, detail="사후 평가는 아직 열리지 않았어요")
    form = form_for(str(student["student_id"]), body.phase)
    async with get_engine().begin() as conn:
        # 같은 학생·단계는 1행(유일 제약) — 두 번 눌러도 새 행을 만들지 않는다
        await conn.execute(
            insert(assessment_result)
            .values(
                assessment_id=uuid.uuid4(),
                student_id=student["student_id"],
                phase=body.phase,
                form=form,
            )
            .on_conflict_do_nothing(constraint="uq_assessment_student_phase")
        )
        row = (
            (
                await conn.execute(
                    select(assessment_result).where(
                        assessment_result.c.student_id == student["student_id"],
                        assessment_result.c.phase == body.phase,
                    )
                )
            )
            .mappings()
            .one()
        )
    return _summary(dict(row))


@router.get("/next")
async def next_item(assessment_id: str) -> dict[str, object]:
    """다음 문항(정답·힌트 없음). 다 풀었으면 `done: true`."""
    row = await _assessment(assessment_id)
    forms, by_id = _bank()
    ids = forms[str(row["form"])]
    answered = len(row["item_results"])
    if row["finished_at"] is not None or answered >= len(ids):
        return {"done": True, **_summary(row)}
    item = by_id[ids[answered]]
    view = problems.public_view(problems.as_problem(item), index=answered + 1, total=len(ids))
    view["item_id"] = item["id"]
    view["answer_kind"] = item["answer_kind"]
    view["unit"] = item["unit"]
    view["done"] = False
    return view


class AnswerIn(BaseModel):
    """POST /golden/assessment/answer 본문."""

    assessment_id: str
    item_id: str
    text: str = Field(max_length=200)


@router.post("/answer")
async def answer(body: AnswerIn) -> dict[str, object]:
    """지금 차례 문항의 답을 판정해 남긴다. 다른 문항(앞·이미 푼·건너뛴)은 409."""
    row = await _assessment(body.assessment_id)
    if row["finished_at"] is not None:
        raise HTTPException(status_code=409, detail="이미 끝낸 평가예요")
    forms, by_id = _bank()
    ids = forms[str(row["form"])]
    index = len(row["item_results"])
    if index >= len(ids):
        raise HTTPException(status_code=409, detail="모든 문항을 이미 냈어요 — 끝내기를 눌러요")
    if body.item_id != ids[index]:
        # 되돌아가기(앞 문항)·다시 내기(이미 푼 문항)·건너뛰기(뒤 문항) 모두 거부
        raise HTTPException(
            status_code=409, detail="지금 차례 문항만 낼 수 있어요(되돌아가기 없음)"
        )
    correct = is_correct(by_id[body.item_id], body.text)
    entry = {
        "item_id": body.item_id,
        "correct": correct,
        "answered_at": datetime.now(UTC).isoformat(),
    }
    async with get_engine().begin() as conn:
        # 읽은 뒤 다른 요청이 먼저 냈으면 0행 → 409(같은 문항이 두 번 들어가지 않는다)
        changed = (
            await conn.execute(
                update(assessment_result)
                .where(
                    assessment_result.c.assessment_id == row["assessment_id"],
                    assessment_result.c.finished_at.is_(None),
                    func.jsonb_array_length(assessment_result.c.item_results) == index,
                )
                .values(
                    item_results=assessment_result.c.item_results.op("||")(literal([entry], JSONB))
                )
            )
        ).rowcount
    if changed != 1:
        raise HTTPException(
            status_code=409, detail="지금 차례 문항만 낼 수 있어요(되돌아가기 없음)"
        )
    return {"recorded": True, "index": index + 1, "remaining": len(ids) - index - 1}


class FinishIn(BaseModel):
    """POST /golden/assessment/finish 본문."""

    assessment_id: str


@router.post("/finish")
async def finish(body: FinishIn) -> dict[str, object]:
    """10문항을 다 냈으면 점수(0~10)를 적고 끝낸다."""
    row = await _assessment(body.assessment_id)
    if row["finished_at"] is not None:
        raise HTTPException(status_code=409, detail="이미 끝낸 평가예요")
    results: list[dict[str, Any]] = list(row["item_results"])
    if len(results) != PER_FORM:
        raise HTTPException(status_code=409, detail=f"{PER_FORM}문항을 모두 내야 끝낼 수 있어요")
    score = sum(1 for r in results if r["correct"] is True)
    async with get_engine().begin() as conn:
        changed = (
            await conn.execute(
                update(assessment_result)
                .where(
                    assessment_result.c.assessment_id == row["assessment_id"],
                    assessment_result.c.finished_at.is_(None),
                )
                .values(finished_at=datetime.now(UTC), score=score)
            )
        ).rowcount
    if changed != 1:
        raise HTTPException(status_code=409, detail="이미 끝낸 평가예요")
    return {**_summary({**row, "finished_at": True}), "score": score}
