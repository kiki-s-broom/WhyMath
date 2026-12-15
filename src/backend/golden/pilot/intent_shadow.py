"""골든 튜터 턴의 학생 의도·개인정보 *섀도 관측*(S80 · 4단계 §6-1 Laya 트리거 계수).

**왜 있나**: 파일럿은 Laya를 *만들지 않고 센다*(계획서 §6-1). 규칙 분류기와 Laya(laya-ko-whymath)를
골든 튜터 턴마다 나란히 기록해 두면, S105가 ①의도 일치율(85% 이상?) ②불일치 중 Laya가 맞은 비율
(60% 이상?) ③규칙 마스킹이 놓친 개인정보를 Laya가 잡은 건수를 숫자로 낸다.

**옛 코드에서 가져온 것**(HARVEST.md S80): 옛 `whymath_backend/api/_intent_shadow.py`(PED-48)와
규칙 분류기 `whymath_backend/l4/turn_meta.classify_student_intent`(+ 토큰 집합 `l4/hint_deferral`·
`l4/socratic/select`)는 `LEGACY_MANIFEST.txt`에 있어 새 import가 금지다(GOLD-17). 그래서 **불변식과
질문지·응답 경계 스키마를 그대로 복사**했다:

- **비노출**: 공개 함수는 `None`을 돌려준다. 호출부(`golden/api.py`)는 결과를 받을 변수가 없어
  학생 응답·DB·교수 결정에 Laya 판단이 들어갈 경로가 구조적으로 없다(지시서 "하지 말 것").
- **비차단**: Laya 호출은 응답 경로에서 `create_task`로 띄우고 즉시 반환한다. 동시 판정은
  `MAX_IN_FLIGHT`로 막고, 넘치면 호출 없이 `Overloaded` 레코드만 남긴다.
- **침묵 실패 금지**: 실패·건너뜀도 레코드 1건(`laya_status`·`failure`=예외 타입명·HTTP 상태).
- **원문·식별자 비기록**: 레코드와 로그에 학생 원문·원문 해시·세션/학생/문항 ID를 넣지 않는다.
  관측 시각은 *시 단위로 절삭*한다(턴 시각과 조인해 학생을 되찾지 못하게).
- **내부망만**: Laya URL은 루프백·사설 IP·`localhost`·점 없는 이름만 받는다(아니면 호출 0회 +
  `ExternalUrlRefused` 레코드). 클라이언트는 `trust_env=False`(환경 프록시 무시).
- **보조 신호**: 개인정보 확률은 관측값이다 — 이것으로 무엇을 가리거나 막지 않는다. 가리는 것은
  규칙 필터(`golden.pilot.mask`) 하나다.

**골든에 맞춘 차이**(옛 모듈과 다른 점):

- 설정은 옛 `Settings`가 아니라 환경변수 세 개를 *부를 때* 읽는다 — `PILOT_LAYA_SHADOW_URL`·
  `PILOT_LAYA_SHADOW_API_KEY`·`PILOT_LAYA_SHADOW_TIMEOUT_S`(기본 2초). 둘 다 있어야 Laya를 부른다.
  **VM에서는 설정하지 않는다**(laya-serve는 Kiki 머신 내부망) — 그래도 규칙 쪽 레코드는
  턴마다 남는다.
- 규칙 개인정보 판정은 옛 PED-50 백스톱(주소·휴대전화·이메일) 대신 이 단계의 마스킹 필터
  (`mask.detect` — 이메일·주민번호·전화·학교·이름)를 쓴다. "규칙이 놓친 것을 Laya가 잡은 건수"의
  규칙은 실제로 LLM 앞에서 가리는 그 필터여야 하기 때문이다.
- `has_solution`: 골든 답변 칸은 답과 말이 한 칸이라 "숫자·`=`·x·y가 있으면 풀이 제출"로 본다.
- 레코드에 `masked`(필터가 무엇이든 가렸는가)를 더했다.

**야간 배치(S82에 넘김)**: VM에서는 Laya를 끄므로, S82가 발화를 Kiki 머신으로 가져와
`observe(...)`(이 모듈의 코루틴)를 건마다 불러 같은 모양의 레코드를 만든다. 레코드에 원문이 없으므로
배치도 원문을 레코드 밖에 두지 않는다.

**레코드 수집**: `golden.pilot.intent_shadow.record` 로거로 JSON 한 줄(INFO). 기본 로깅 설정에는
핸들러가 없어 버려지므로, 서버가 이 로거를 파일로 받게 하는 것은 배포(S78·S84)가 정한다.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from golden.pilot import mask

logger = logging.getLogger("golden.pilot.intent_shadow")
# 구조화 레코드 JSON 한 줄 — 평문 로그와 분리된 자식 로거(옛 `…intent_shadow.record` 동형)
record_logger = logging.getLogger("golden.pilot.intent_shadow.record")

# 레코드 형식 버전 — 필드가 바뀌면 올린다(옛 모듈 2의 골든판 · S80)
RECORD_SCHEMA_VERSION = 1

# 환경변수(부를 때 읽는다 — 테스트가 monkeypatch로 바꾼다)
ENV_URL = "PILOT_LAYA_SHADOW_URL"
ENV_KEY = "PILOT_LAYA_SHADOW_API_KEY"
ENV_TIMEOUT = "PILOT_LAYA_SHADOW_TIMEOUT_S"
DEFAULT_TIMEOUT_S = 2.0
MAX_TIMEOUT_S = 30.0

# ── 규칙 분류기(옛 l4/turn_meta.classify_student_intent 복사 · 토큰·순서 그대로) ──────────────
RuleIntent = Literal["답시도", "질문", "막힘표현", "포기", "이해확인"]

# 옛 l4/hint_deferral.DEMAND_ANSWER_TOKENS
DEMAND_ANSWER_TOKENS: frozenset[str] = frozenset(
    {"답 알려", "답 좀", "그냥 답", "답이 뭐", "정답 알려", "정답이 뭐", "풀이 좀", "풀어줘"}
)
# 옛 l4/hint_deferral.FRUSTRATION_TOKENS
FRUSTRATION_TOKENS: frozenset[str] = frozenset(
    {"모르겠", "막혔", "어려", "막막", "헷갈", "잘 안", "도무지"}
)
# 옛 l4/socratic/select.INPUT_SIGNAL_TOKENS의 토큰(가정 · 근거 — 둘 다 "질문")
QUESTION_TOKENS: frozenset[str] = frozenset(
    {"가정", "라고 치", "라고 하면", "라고 두", "왜", "이유", "근거", "증명", "보장"}
)


def classify_student_intent(*, student_input: str, has_solution: bool) -> RuleIntent | None:
    """학생 발화 → 규칙 의도 5종(결정론 · LLM 0회 · 옛 우선순위 그대로).

    1 답 요구 → 포기 · 2 좌절 → 막힘표현 · 3 왜·근거·가정 → 질문 · 4 풀이 제출 → 답시도 ·
    5 그 밖의 말 → 이해확인 · 6 빈 글 → 풀이가 있으면 답시도, 없으면 None.
    """
    text = student_input.strip()
    if not text:
        return "답시도" if has_solution else None
    if any(t in text for t in DEMAND_ANSWER_TOKENS):
        return "포기"
    if any(t in text for t in FRUSTRATION_TOKENS):
        return "막힘표현"
    if any(t in text for t in QUESTION_TOKENS):
        return "질문"
    if has_solution:
        return "답시도"
    return "이해확인"


# 골든 답변 칸에서 "풀이 제출"로 보는 흔적 — 숫자·등호·부등호·x·y
_SOLUTION_MARK = re.compile(r"[0-9=<>≤≥xyXY]")


def has_solution(student_input: str) -> bool:
    """골든 답변 칸의 글이 풀이(식·수)를 품었는가 — 규칙 분류기의 답시도 입력."""
    return bool(_SOLUTION_MARK.search(student_input))


# ── Laya 질문지(옛 모듈과 글자 하나까지 같아야 한다 — 학습 질문지) ─────────────────────────────
QUESTIONS_VERSION = "questions_v1"
LAYA_QUESTIONS: dict[str, object] = {
    "intent": {
        "type": "choice",
        "instructions": (
            "A student sent this message to an AI math tutor. "
            "What does the student want from the tutor right now?"
        ),
        "criteria": {
            "concept": "understand a concept",
            "stuck": "stuck at a step",
            "answer_only": "only the answer",
            "hint": "a hint",
            "check": "check my answer",
            "chitchat": "not about math",
        },
    },
    "pii": {
        "type": "noul",
        "instructions": (
            "Does the message reveal personal information such as a person's name, "
            "school name (e.g. ○○중, ○○고), phone number (010-), address, email or SNS ID? "
            "Grade or age alone is not personal information."
        ),
    },
}
_LAYA_MODEL = "multilingual"

LayaIntent = Literal["concept", "stuck", "answer_only", "hint", "check", "chitchat"]

# 6종 → 5종 대응표(일치율 측정용 · 옛 PED-50 Kiki 결정 2026-11-04 그대로)
LAYA_TO_RULE_INTENT: dict[str, RuleIntent] = {
    "answer_only": "포기",
    "stuck": "막힘표현",
    "concept": "질문",
    "check": "답시도",
    "hint": "막힘표현",
    "chitchat": "이해확인",
}

# 동시 판정 상한(옛 값 그대로)
MAX_IN_FLIGHT = 4
_in_flight = 0
_PENDING: set[asyncio.Task[None]] = set()

LayaStatus = Literal["off", "ok", "failed", "overloaded", "refused"]
OVERLOADED = "Overloaded"
EXTERNAL_URL_REFUSED = "ExternalUrlRefused"


class _IntentAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    choice: LayaIntent
    answer_confidence: float = Field(ge=0.0, le=1.0)


class _PiiAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    noul: float = Field(ge=0.0, le=1.0)


class _Answers(BaseModel):
    model_config = ConfigDict(extra="ignore")
    intent: _IntentAnswer
    pii: _PiiAnswer


class _Routing(BaseModel):
    model_config = ConfigDict(extra="ignore")
    model: str


class LayaResponse(BaseModel):
    """`POST /v1/systemone` 응답의 경계 스키마(옛 모듈 그대로) — 못 넘은 응답은 싣지 않는다."""

    model_config = ConfigDict(extra="ignore")
    answers: _Answers
    routing: _Routing


def _observed_hour() -> datetime:
    """관측 시각을 *시 단위*로 절삭 — 턴 시각과의 조인으로 학생을 특정하지 못하게 한다."""
    return datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)


class IntentShadowRecord(BaseModel):
    """골든 튜터 턴 1건의 섀도 레코드 — 원문·식별자·정밀 시각을 담지 않는다(extra 금지)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = RECORD_SCHEMA_VERSION
    route: Literal["golden_tutor_turn"] = "golden_tutor_turn"
    rule_intent: RuleIntent | None
    has_solution: bool
    rule_pii_kinds: list[mask.PiiKind] = Field(default_factory=list)
    """마스킹 필터가 이 턴에서 가린 종류 코드(이메일·주민번호·전화·학교·이름) — 문자열 없음."""
    masked: bool
    """필터가 무엇이든 가렸는가(= LLM으로 간 글이 원문과 다르다)."""
    laya_status: LayaStatus
    laya_intent: LayaIntent | None = None
    laya_confidence: float | None = None
    pii_prob: float | None = None
    routed_model: str | None = None
    questions_version: str = QUESTIONS_VERSION
    latency_ms: float = 0.0
    failure: str | None = None
    http_status: int | None = None
    observed_at: datetime = Field(default_factory=_observed_hour)


def internal_url(raw: str) -> str | None:
    """Laya 기준 URL이 내부망이면 정리한 URL, 아니면 None(옛 `config.py` 검사 그대로).

    허용: http/https + 루프백·사설 IP 리터럴 · `localhost` · 점 없는 단일 이름(Docker 서비스명).
    경로·쿼리가 붙어도 거부한다(기준 URL만).
    """
    url = raw.strip()
    if not url:
        return None
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    host = parts.hostname
    try:
        ip = ipaddress.ip_address(host)
        internal = ip.is_loopback or ip.is_private
    except ValueError:
        internal = host == "localhost" or "." not in host
    return url.rstrip("/") if internal else None


def _timeout_s() -> float:
    """제한 시간(초) — 숫자가 아니거나 범위 밖이면 기본값(2초)."""
    raw = os.environ.get(ENV_TIMEOUT, "")
    try:
        value = float(raw) if raw else DEFAULT_TIMEOUT_S
    except ValueError:
        return DEFAULT_TIMEOUT_S
    return value if 0 < value <= MAX_TIMEOUT_S else DEFAULT_TIMEOUT_S


# 테스트 주입 좌석 — 기본은 실제 httpx 클라이언트(테스트는 MockTransport 클라이언트로 바꾼다)
ClientFactory = Callable[[float], httpx.AsyncClient]


def _default_client_factory(timeout_s: float) -> httpx.AsyncClient:
    # trust_env=False — 환경 프록시를 무시한다(내부망 전송 약속 · 옛 모듈 그대로)
    return httpx.AsyncClient(timeout=timeout_s, trust_env=False)


_client_factory: ClientFactory = _default_client_factory


def set_client_factory(factory: ClientFactory | None) -> None:
    """테스트용 — None이면 기본 팩토리로 되돌린다."""
    global _client_factory
    _client_factory = factory if factory is not None else _default_client_factory


def _rule_record(student_input: str) -> IntentShadowRecord:
    """규칙 쪽 칸만 채운 레코드(Laya 칸은 `off`) — 순수 계산."""
    solution = has_solution(student_input)
    kinds = mask.detect(student_input)
    return IntentShadowRecord(
        rule_intent=classify_student_intent(student_input=student_input, has_solution=solution),
        has_solution=solution,
        rule_pii_kinds=list(kinds),
        masked=bool(kinds),
        laya_status="off",
    )


def _emit(record: IntentShadowRecord) -> None:
    """레코드 1건 기록. 실패는 평문 경고에 타입명만(학생 글은 레코드에 애초에 없다)."""
    if record.failure is not None:
        logger.warning(
            "의도 섀도 Laya 실패(비노출): %s http_status=%s", record.failure, record.http_status
        )
    record_logger.info(record.model_dump_json())


async def observe(student_input: str, *, url: str, api_key: str, timeout_s: float) -> None:
    """Laya에 1회 묻고 성공·실패 모두 레코드 1건을 남긴다. 반환 None(야간 배치도 이것을 부른다).

    `timeout_s`는 총 시간 상한이다(`asyncio.timeout`). 예상된 실패 부류(연결·시간 초과·HTTP 상태·
    JSON·경계 스키마)는 타입명으로 남긴다. 그 밖의 예외는 띄운 쪽의 완료 콜백이 타입명을 남긴다.
    """
    global _in_flight
    failure: str | None = None
    http_status: int | None = None
    parsed: LayaResponse | None = None
    started = time.perf_counter()
    try:
        async with _client_factory(timeout_s) as client:
            started = time.perf_counter()  # 클라이언트 생성 비용은 지연에서 뺀다
            async with asyncio.timeout(timeout_s):
                response = await client.post(
                    url + "/v1/systemone",
                    json={
                        "state": student_input,
                        "questions": LAYA_QUESTIONS,
                        "model": _LAYA_MODEL,
                    },
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            http_status = response.status_code
            response.raise_for_status()
            parsed = LayaResponse.model_validate(response.json())
    except (httpx.HTTPError, ValidationError, ValueError, TimeoutError, OSError) as exc:
        failure = type(exc).__name__
    finally:
        _in_flight = max(0, _in_flight - 1)
    base = _rule_record(student_input)
    record = base.model_copy(
        update={
            "laya_status": "ok" if parsed is not None else "failed",
            "laya_intent": parsed.answers.intent.choice if parsed else None,
            "laya_confidence": parsed.answers.intent.answer_confidence if parsed else None,
            "pii_prob": parsed.answers.pii.noul if parsed else None,
            "routed_model": parsed.routing.model if parsed else None,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "failure": failure,
            "http_status": http_status,
        }
    )
    _emit(record)


def _task_done(task: asyncio.Task[None]) -> None:
    """띄운 판정이 예상 밖 예외로 끝났으면 타입명을 남긴다(조용히 사라지지 않게)."""
    _PENDING.discard(task)
    if task.cancelled():
        logger.warning("의도 섀도 판정 취소됨(비노출)")
        return
    exc = task.exception()
    if exc is not None:
        logger.warning("의도 섀도 판정 실패(비노출): %s", type(exc).__name__)


def spawn(student_input: str) -> None:
    """골든 튜터 턴 1건의 섀도를 남긴다. 반환 None(비노출 · 응답 경로는 기다리지 않는다).

    - 발화가 비면 아무것도 하지 않는다.
    - Laya 미설정(VM 기본): 규칙 레코드 1건(`laya_status="off"`)을 바로 남긴다.
    - URL이 내부망이 아니면 호출 0회 · `refused` 레코드.
    - 동시 판정이 차 있으면 호출 0회 · `overloaded` 레코드.
    - 그 밖에는 `observe`를 백그라운드로 띄우고 즉시 반환한다.
    실패해도 학생 응답을 깨지 않는다(예상 실패 부류는 타입명 경고 후 계속).
    """
    global _in_flight
    if not student_input.strip():
        return
    try:
        raw_url = os.environ.get(ENV_URL, "").strip()
        api_key = os.environ.get(ENV_KEY, "").strip()
        if not raw_url or not api_key:
            _emit(_rule_record(student_input))
            return
        url = internal_url(raw_url)
        if url is None:
            _emit(
                _rule_record(student_input).model_copy(
                    update={"laya_status": "refused", "failure": EXTERNAL_URL_REFUSED}
                )
            )
            return
        if _in_flight >= MAX_IN_FLIGHT:
            _emit(
                _rule_record(student_input).model_copy(
                    update={"laya_status": "overloaded", "failure": OVERLOADED}
                )
            )
            return
        coro = observe(student_input, url=url, api_key=api_key, timeout_s=_timeout_s())
        _in_flight += 1
        try:
            task = asyncio.get_running_loop().create_task(coro)
        except RuntimeError:
            _in_flight -= 1  # 띄우지 못했으면 자리를 돌려준다
            coro.close()
            raise
        _PENDING.add(task)
        task.add_done_callback(_task_done)
    except (ValueError, TypeError, RuntimeError, OSError) as exc:
        logger.warning("의도 섀도 기록 실패(응답은 그대로): %s", type(exc).__name__)
