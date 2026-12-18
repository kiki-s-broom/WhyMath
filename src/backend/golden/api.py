"""골든 패스 HTTP 엔드포인트 3개(session · next · answer, 접두 /golden) — S4가 채운다.

서버: `uvicorn golden.api:app`. 옛 `create_app`에는 등록하지 않는다(파사드 분리 — 옛 앱은 그대로).

S65: 문항 고르기·채점·튜터 프롬프트·bkt 섀도 계산은 엔진(`golden.engine`)이 한다. S68: 엔진은 core
하나다 — 옛 길과 `GOLDEN_ENGINE` 플래그를 지웠고, 그 변수가 설정돼 있으면 요청·앱 시작이 실패한다.
LLM 호출·유출 검사·T1 루브릭·T2 오개념 매칭·simple 숙련도·저장은 엔진 밖(옛 것 그대로)이다.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from golden import engine, mastery, problems, store, tutor
from golden.core.loader import load_all
from golden.eval import (
    T2_MATCHER_VERSION,
    evaluate_tutor_reply,
    match_misconception,
    misconception_enabled,
    rubric_enabled,
)

# 4단계 파일럿 — S79 동의 흐름(중단된 학생은 세션·문제·답변 403) · S78 health·점검 중
from golden.pilot import consent as pilot_consent
from golden.pilot import health as pilot_health
from golden.pilot import intent_shadow, mask

# S82 사전·사후 평가(접두 /golden/assessment — 튜터 없음 · 판정만 · 되돌아가기 없음)
from golden.pilot.assessment import router as pilot_assessment_router

logger = logging.getLogger(__name__)

# 한 문제에서 쓸 수 있는 튜터 되묻기 최대 횟수(공유 계약). 튜터도 "몇 번째 되묻기인지"를
# 알아야 해서(S10) 값은 tutor 모듈 한 곳에 두고 여기서 가져다 쓴다.
MAX_TUTOR_TURNS = tutor.MAX_TUTOR_TURNS

# 숙련도 갱신 폭(공유 계약 — 맞으면 +0.10, 틀리면 −0.05. 잘라내기·반올림은 store.set_mastery가 한다)
MASTERY_GAIN = 0.10
MASTERY_LOSS = 0.05

# graded 응답의 한 줄 피드백(지시서 S5 — 비난 표현 금지)
FEEDBACK_CORRECT = "맞았어요. 다음 문제로 가 볼까요?"
FEEDBACK_WRONG = "이번 문제의 답은 {answer}{copula}. 다음 문제에서 다시 해 봐요."

# 소리 내어 읽을 때 끝소리에 받침이 있는 숫자: 영·일·삼·육·칠·팔
# (끝자리 0은 10·20·100도 십·백으로 끝나 받침이 있다). 2·4·5·9(이·사·오·구)는 받침이 없다.
_BATCHIM_DIGITS = frozenset("013678")

# 분수 `a/b`는 "b분의 a"로 읽어 분자로 끝난다(`-3/2` → "이분의 삼")
_FRACTION_TAIL = re.compile(r"([0-9x]+)/[0-9]+$")


def _copula(answer: str) -> str:
    """정답 뒤에 붙일 말 — 끝소리에 받침이 있으면 "이었어요", 없으면 "였어요".

    S10: "답은 8였어요"(S9 17행 · S11 sim_no-setup 21행 등) 조사 오류를 고친다.
    정답은 수(`-12`·`3/2`) 또는 x만 쓰는 식(`2*x + 1`)이다. `x`(엑스)는 받침이 없다.
    """
    s = answer.strip()
    fraction = _FRACTION_TAIL.search(s)
    last = fraction.group(1)[-1] if fraction else s[-1:]
    return "이었어요" if last in _BATCHIM_DIGITS else "였어요"


def wrong_feedback(answer: str) -> str:
    """3턴을 다 쓰고도 틀렸을 때의 한 줄 — 정답은 알려 주되 비난 표현은 쓰지 않는다."""
    return FEEDBACK_WRONG.format(answer=answer, copula=_copula(answer))


router = APIRouter(prefix="/golden")


class SessionIn(BaseModel):
    """POST /golden/session 본문 — 학생 식별자는 닉네임 문자열뿐이다."""

    nickname: str = Field(min_length=1, max_length=20)
    # 세션의 단원(S41 · 선택 · 기본 일차함수 — 옛 클라이언트는 무변경). GOLDEN_UNITS 밖이면 422
    # S46: 혼합 `mixed`도 받는다(두 단원을 번갈아 낸다 · problems.session_mixes)
    unit: str = problems.DEFAULT_UNIT


class AnswerIn(BaseModel):
    """POST /golden/answer 본문."""

    session_id: str
    problem_id: str
    text: str


def _parse_session_id(raw: str) -> uuid.UUID:
    """UUID 모양이 아니면 '알 수 없는 세션'과 같게 404로 답한다."""
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise HTTPException(status_code=404, detail="알 수 없는 session_id") from None


async def _require_session(raw: str) -> store.SessionRow:
    """세션을 찾고, 없으면 404."""
    row = await store.get_session(_parse_session_id(raw))
    if row is None:
        raise HTTPException(status_code=404, detail="알 수 없는 session_id")
    await pilot_consent.require_active(row.nickname)
    return row


@router.post("/session")
async def start_session(body: SessionIn) -> dict[str, object]:
    """GP-1 세션 시작 — 같은 닉네임이면 숙련도를 이어받고 session_id만 새로 발급한다.

    응답 `mastery`는 첫 문항(cursor 0)의 단원 숙련도다(S46 · B7 — 혼합이면 첫 단원).
    """
    eng = engine.select()
    if body.unit not in eng.known_session_units():
        raise HTTPException(status_code=422, detail=f"모르는 단원: {body.unit}")
    first_unit = eng.pick(body.unit, 0)[0].unit
    await pilot_consent.require_active(body.nickname)
    session_id, mastery = await store.create_session(body.nickname, body.unit, first_unit)
    return {
        "session_id": str(session_id),
        "nickname": body.nickname,
        "mastery": mastery,
        "unit": body.unit,
    }


@router.get("/next")
async def next_problem(session_id: str) -> dict[str, object]:
    """GP-2 문제 제시 — 세션 cursor 위치의 문제. 30개를 다 풀면 처음부터 순환한다.

    조회만 하고 cursor를 옮기지 않는다(판정이 나야 다음 문제로 넘어간다).
    S46: 혼합 세션은 cursor 홀짝으로 두 단원을 번갈아 내고 단원마다 따로 순환한다(`problems.pick`).
    `index`·`total`은 그 단원 안의 번호다.
    """
    eng = engine.select()
    row = await _require_session(session_id)
    item, position, total = eng.pick(row.unit, row.cursor)
    view = problems.public_view(item.problem, index=position + 1, total=total)
    # S41 — 앱이 입력 안내를 바꾸는 데만 쓴다(판정은 서버) · S46 — `unit`은 이 문항의 단원
    view["unit"] = item.unit
    view["answer_kind"] = item.problem["answer_kind"]
    return view


@router.get("/units")
async def list_units() -> list[dict[str, object]]:
    """단원 목록(S69 · 네 번째 엔드포인트) — 앱이 이 목록으로 단원 선택을 그린다.

    `load_all()`이 찾은 단원 폴더 그대로다. `units/`에 폴더를 더하면 코드 변경 없이 목록이 는다.
    세션을 열 때 받지 않는 단원(`GOLDEN_UNITS`로 뺀 단원)은 목록에도 넣지 않는다 —
    앱이 고를 수 있는 단원과 `POST /golden/session`이 받는 단원이 늘 같게.
    DB를 읽지 않는다(세션 없이 부른다).
    """
    accepted = set(engine.select().known_session_units())
    return [
        {
            "unit_id": unit_id,
            "name_ko": spec.name_ko,
            # UnitSpec 그대로 — 답 유형은 문항에서 셈한 목록이다(core/DESIGN.md 2절)
            "answer_types": list(spec.answer_types),
        }
        for unit_id, spec in load_all().items()
        if unit_id in accepted
    ]


@router.post("/answer")
async def answer(body: AnswerIn) -> dict[str, object]:
    """GP-3 답변 → (오답) GP-4 튜터 되묻기 / (정답 또는 3턴 소진) GP-5 판정.

    판정 순서는 고정: ①먼저 채점 ②정답이면 graded ③오답이고 튜터 턴 3회 미만이면 tutor_turn
    ④오답이고 3회를 이미 썼으면 graded(정답 공개, 비난 표현 금지).
    """
    eng = engine.select()
    row = await _require_session(body.session_id)
    # 이 세션이 내는 단원(혼합이면 둘)의 문항에서만 찾는다 — 다른 단원 문항은 404(S41·S46)
    item = eng.find(row.unit, body.problem_id)
    if item is None:
        raise HTTPException(status_code=404, detail="알 수 없는 problem_id")
    problem = item.problem

    history = await store.open_turns(row.session_id, problem["id"])
    turns_used = len(history)  # 이 문제에서 이미 쓴 튜터 턴 수(0~3)

    # ① 채점 먼저 (GP-5 — SymPy 비교 · 엔진의 채점기)
    correct = eng.is_correct(item, body.text)

    if correct:
        # ② 정답 — 몇 턴째든 판정. 숙련도 +0.10(GP-6)
        return await _graded(row, eng, item, body.text, True, turns_used, FEEDBACK_CORRECT)

    if turns_used < MAX_TUTOR_TURNS:
        # ③ 오답 + 튜터 턴 남음 → 되묻기
        # T2(GOLDEN_T2_MISCONCEPTION=1일 때만): 매칭은 S27처럼 기록만 한다.
        # 꺼져 있으면 매칭도 하지 않는다. S28이 넣었던 "튜터 사용자 프롬프트에 오개념 한 줄"은
        # S30 판정(효과 없음 · 잠정 · AI 대체)으로 되돌렸다(지시서 S30 할 일 ④).
        # 튜터는 S28 이전과 같은 프롬프트를 받는다.
        t2 = _t2_match(problem, body.text) if misconception_enabled() else None
        # S65·S68: 사용자 프롬프트는 core로 만든다(LLM 호출·유출 검사는 tutor.ask 그대로)
        # S80: 클라우드 LLM으로 가는 학생 글(이번 글 + 지난 3턴)은 마스킹 필터를 거친 사본뿐이다.
        # DB에는 원래 글을 그대로 남긴다(아래 record_turn) — 가린 글은 프롬프트에만 쓴다.
        masked_history = mask.mask_turns(history)
        masked_text = mask.mask(body.text)
        builder = eng.prompt_builder(item, masked_history, masked_text)
        reply = await tutor.ask(problem, masked_history, masked_text, prompt_builder=builder)
        turn_no = turns_used + 1
        turn_id = await store.record_turn(
            session_id=row.session_id,
            problem_id=problem["id"],
            turn_no=turn_no,
            student_text=body.text,
            tutor_text=reply.message,
            kind="tutor_turn",
            correct=False,
        )
        # S80 Laya 섀도(관측만 · 반환 None · 응답·DB·판정에 영향 없음 · 원문·식별자 비기록)
        intent_shadow.spawn(body.text)
        if rubric_enabled():
            # S22 T1(GOLDEN_T1_RUBRIC=1일 때만): 평가는 기록만 한다
            # — 아래 응답은 한 글자도 바꾸지 않는다
            await _record_t1_eval(turn_id, problem, body.text, reply.message)
        if t2 is not None:
            # S27 T2 기록 — 응답은 튜터 문장 그대로
            await _record_t2(turn_id, problem, t2)
        if reply.guard is not None:
            # S32R T3R 기록(기본 켬 · =0이면 없음 · GOLD-44) — 바꾼 사실을 eval_log에 남긴다
            await _record_t3r(turn_id, problem, reply.guard)
        response: dict[str, object] = {
            "kind": "tutor_turn",
            "message": reply.message,
            "turn": turn_no,
        }
        if reply.degraded:
            response["degraded"] = True
        return response

    # ④ 오답 + 튜터 턴 3회 소진 → 정답을 알려 주며 판정. 숙련도 −0.05(GP-6)
    feedback = wrong_feedback(problem["answer"])
    return await _graded(row, eng, item, body.text, False, turns_used, feedback)


async def _record_t1_eval(
    turn_id: int, problem: problems.Problem, student_text: str, message: str
) -> None:
    """T1 평가기로 튜터 되묻기를 재고 golden.eval_log에 남긴다(S22 · 다섯 걸음 ④ · 기록 전용).

    - 유출(leak) 판정이면 경고 로그를 남긴다. 로그에는 문제 ID·턴 id·유출 출처만 적고
      튜터·학생 문장은 적지 않는다(미성년자 대화 원문을 로그로 흘리지 않는다).
    - 평가나 기록이 **어떤 이유로든** 실패해도 학생 응답은 그대로 나간다(평가는 부가 기록이다).
      이 함수 앞에서 튜터 턴이 이미 기록됐으므로, 여기서 오류가 올라가면 학생은 응답 없이
      되묻기 기회(3번 중 1번)를 잃는다. 그래서 넓게 잡되 예외 타입명을 경고 로그에 남긴다
      (CLAUDE.md 침묵 실패 금지 · Kiki 결정 2026-11-20 · RS-G2 허용 목록 1줄).
      빠진 건수는 eval_log 행 수와 tutor_turn 수를 대조하면 숫자로 보인다.
    """
    try:
        verdict = evaluate_tutor_reply(
            message, problem["answer"], student_text=student_text, problem_text=problem["stem"]
        )
        if verdict.leak:
            logger.warning(
                "golden T1 평가: 정답 유출 판정 — problem=%s turn_id=%s origin=%s",
                problem["id"],
                turn_id,
                verdict.leak_origin,
            )
        await store.record_eval(turn_id, verdict.model_dump(mode="json"))
    except Exception as exc:  # noqa: BLE001 — Kiki 승인 2026-11-20(평가가 응답을 막지 않게)
        logger.warning(
            "golden T1 평가 실패 — 응답은 그대로 보냄: problem=%s turn_id=%s %s",
            problem["id"],
            turn_id,
            type(exc).__name__,
        )


@dataclass(frozen=True)
class _T2Match:
    """T2 매칭 1회 결과 — 오개념 ID(매칭 없음이면 None). 기록 전용(S27)."""

    mis_id: str | None


def _t2_match(problem: problems.Problem, student_text: str) -> _T2Match | None:
    """틀린 답 → 오개념 ID(S27 매칭). 실패하면 None.

    - 매칭 결과가 None이어도 `_T2Match(None)`을 돌려준다 — "매칭 없음"도 기록한다.
    - 실패(None 반환)면 기록하지 않는다. 학생 응답은 그대로 나간다.
      잡는 예외는 표 파일 오류(`OSError`·`ValueError`·`KeyError`)로 좁힌다 — 넓은 `except`는
      허용 목록과 Kiki 승인이 필요해 쓰지 않았다(S27과 같은 처리). 그 밖의 예외는 올라간다.
      경고 로그에는 문제 ID·예외 타입명만 적고 학생 문장은 적지 않는다.
    """
    try:
        mis_id = match_misconception(problem, student_text)
    except (OSError, ValueError, KeyError) as exc:
        logger.warning(
            "golden T2 매칭 실패 — 응답은 그대로 보냄: 단계=매칭 problem=%s %s",
            problem["id"],
            type(exc).__name__,
        )
        return None
    return _T2Match(mis_id=mis_id)


async def _record_t2(turn_id: int, problem: problems.Problem, match: _T2Match) -> None:
    """T2 매칭 결과를 golden.eval_log의 그 턴 행에 남긴다(S27 · 기록 전용).

    `t2_prompt_hint`는 이 턴의 튜터 프롬프트에 오개념 한 줄을 넣었는지다. S28이 더한 키다.
    S30 판정으로 주입을 되돌린 뒤에는 늘 False다 — 키를 지우지 않은 것은 S28 실행 기록과
    같은 모양으로 비교하기 위해서다.
    기록이 DB·연결 오류(`SQLAlchemyError`·`OSError`)로 실패해도 응답은 그대로 나가고,
    경고 로그에 문제 ID·턴 id·예외 타입명만 남긴다.
    """
    try:
        await store.record_eval(
            turn_id,
            {
                "t2_matcher": T2_MATCHER_VERSION,
                "t2_misconception_id": match.mis_id,
                "t2_prompt_hint": False,
            },
        )
    except (SQLAlchemyError, OSError) as exc:
        logger.warning(
            "golden T2 매칭 실패 — 응답은 그대로 보냄: 단계=기록 problem=%s turn_id=%s %s",
            problem["id"],
            turn_id,
            type(exc).__name__,
        )


async def _record_t3r(turn_id: int, problem: problems.Problem, guard: dict[str, object]) -> None:
    """T3R 유출 검사 결과를 golden.eval_log의 그 턴 행에 남긴다(S32R · 축·처리만 · 문장 없음).

    기록이 DB·연결 오류(`SQLAlchemyError`·`OSError`)로 실패해도 응답은 그대로 나가고(튜터 턴은 이미
    기록됐다), 경고 로그에 문제 ID·턴 id·예외 타입명만 남긴다(S27 T2 기록과 같은 처리).
    """
    try:
        await store.record_eval(turn_id, guard)
    except (SQLAlchemyError, OSError) as exc:
        logger.warning(
            "golden T3R 기록 실패 — 응답은 그대로 보냄: problem=%s turn_id=%s %s",
            problem["id"],
            turn_id,
            type(exc).__name__,
        )


async def _shadow_mastery(
    row: store.SessionRow,
    eng: engine.CoreEngine,
    problem_id: str,
    unit: str,
    correct: bool,
    simple_mastery: float,
) -> float:
    """T3 섀도(S32 · 다섯 걸음 ④): 두 엔진을 모두 계산해 golden.mastery_shadow에 1행씩 쌓는다.

    - 플래그 `GOLDEN_MASTERY_ENGINE`과 무관하게 늘 두 행(simple·bkt)을 쓴다.
    - 돌려주는 값(응답 `mastery`)만 플래그를 따른다 — 기본 simple, 정확히 `bkt`일 때만 bkt.
    - bkt의 prior는 이 학생의 직전 bkt 섀도 값이다. 없으면 core P(L0)에서 시작한다.
    - 응답의 bkt 값은 simple과 같은 모양(둘째 자리 반올림)이다. 표에는 반올림 전 값을 둔다.
    - 섀도 기록 실패를 삼키지 않는다 — 다른 저장소 호출처럼 오류가 올라간다
      (bkt 플래그일 때 응답 값이 이 기록에 기대므로, 조용히 simple로 바꿔 내지 않는다).
    - S46(B7): prior와 기록은 문항의 단원(`unit`)별이다 — 단원 값은 키로만 쓴다.
    - S65·S68: 시작값·갱신은 엔진이 계산한다(`golden.core.mastery` 상수 · 옛 단원 설정 파일은
      S68에서 지웠다). 섀도 표의 엔진 이름(simple·bkt)과 응답 플래그는 그대로다.
    """
    prior = await store.get_shadow_mastery(row.nickname, mastery.ENGINE_BKT, unit)
    start = eng.bkt_initial() if prior is None else prior
    bkt_mastery = eng.bkt_update(start, correct)
    await store.record_mastery_shadow(
        nickname=row.nickname,
        session_id=row.session_id,
        problem_id=problem_id,
        unit=unit,
        values={mastery.ENGINE_SIMPLE: simple_mastery, mastery.ENGINE_BKT: bkt_mastery},
    )
    if mastery.response_engine() == mastery.ENGINE_BKT:
        return round(bkt_mastery, 2)
    return simple_mastery


async def _graded(
    row: store.SessionRow,
    eng: engine.CoreEngine,
    item: engine.Item,
    student_text: str,
    correct: bool,
    turns_used: int,
    feedback: str,
) -> dict[str, object]:
    """판정 응답 — 턴 기록 → 숙련도 갱신 → 지금 보던 문제라면 cursor를 다음 문제로 옮긴다."""
    problem = item.problem
    turn_id = await store.record_turn(
        session_id=row.session_id,
        problem_id=problem["id"],
        turn_no=turns_used,
        student_text=student_text,
        tutor_text=feedback,
        kind="graded",
        correct=correct,
    )
    if eng.pick(row.unit, row.cursor)[0].problem["id"] == problem["id"]:
        await store.advance_cursor(row.session_id)
    # GP-6 숙련도 갱신: 맞으면 +0.10, 틀리면 −0.05 → set_mastery가 0.0~1.0 잘라내기·둘째 자리 반올림
    # S46(B7): 문항의 단원 행을 갱신하고 응답 `mastery`도 그 단원 값이다(단원 값은 키로만 쓴다)
    unit = item.unit
    current = await store.get_mastery(row.nickname, unit)
    delta = MASTERY_GAIN if correct else -MASTERY_LOSS
    simple_mastery = await store.set_mastery(row.nickname, unit, current + delta)
    mastery_value = await _shadow_mastery(row, eng, problem["id"], unit, correct, simple_mastery)
    if not correct and misconception_enabled():
        # S27 T2(플래그 켜짐 · 3턴을 다 쓴 마지막 오답): 기록만 한다 — 응답 불변.
        # cursor·숙련도 갱신 뒤에 부른다 — 좁은 except 밖의 예외가 나도 판정 상태가 반쯤 남지 않게.
        t2 = _t2_match(problem, student_text)
        if t2 is not None:
            await _record_t2(turn_id, problem, t2)
    return {
        "kind": "graded",
        "correct": correct,
        "mastery": mastery_value,
        "turns_used": turns_used,
        "feedback": feedback,
    }


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """앱 시작 시 엔진을 검사하고(S68 · 지운 플래그가 있거나 단원 폴더가 없으면 시작하지 않는다)
    golden 스키마와 표를 만든다."""
    engine.check()
    await store.ensure_schema()
    yield


app = FastAPI(title="WhyMath Golden Path", lifespan=lifespan)
app.include_router(pilot_consent.router)  # S79: /pilot/invite · consent · onboard · withdraw
app.include_router(router)
app.include_router(pilot_assessment_router)  # S82: /golden/assessment/* 평가 화면 API
# S78: 파일럿 VM 운영 — GET /golden/health(외부 체크 대상) · 점검 중 스위치(PILOT_MAINTENANCE)
app.include_router(pilot_health.router)
app.middleware("http")(pilot_health.maintenance_gate)
