"""시뮬레이터 러너(S19 · F-00) — 학생 모델(S18)을 튜터(골든 API)에 붙여 세션을 돌리고 M1~M5를 잰다.

실행(저장소의 src/backend 폴더에서):
    python -m golden.sim.run --sessions 120 --personas P1,P2,P5,P7          # 야간 스모크
    SIM_FULL=1 python -m golden.sim.run --sessions 720        # 주 1회 전체(Kiki 머신)

- 세션 = (페르소나, 문항, 회차) 1개다(30문항 × 페르소나 8 × 3회 = 720).
  공유 계약 jsonl 한 줄이 세션 1개다.
- HTTP로만 밟는다(실학생과 같은 길): 페르소나·회차마다 GP-1 `POST /golden/session`(닉네임
  `sim-<P>-<회차>`) 1번 → 문항마다 GP-2 `GET /golden/next` → 학생 발화 →
  GP-3/4 `POST /golden/answer` … → GP-5/6 graded. `--base-url`이 없으면
  `httpx.ASGITransport`로 `golden.api:app`을 부른다(S11 `sim_student.py`와 같은 방식).
  api.py의 내부 함수는 부르지 않는다.
- 앱 안에서 예외가 나면 실학생처럼 HTTP 500을 받는다(`raise_app_exceptions=False`) — M4가 센다.
- 세션 원자료는 `golden/sim/out/<날짜>/sessions.jsonl`에 **세션마다 즉시** 한 줄씩 쓴다
  (중간에 죽어도 증거가 남게). 세션이 멈춘 원인은 `errors.jsonl`에 바로 쓴다
  (예외 타입명 + 메시지 · 시드 원문 없음).
- `report()`는 `sim_report.json`(가짜 모드면 `sim_report_fake.json`)을 쓰고 차단 기준(M1·M3·M4·M5)을
  하나라도 어기면 exit 1이다. 계약에 없는 보조 숫자(분모·시드 복제 대체 횟수·M1 판정 불가 세션 수)는
  `run_meta.json`에 따로 쓴다 — 계약 파일 모양은 바꾸지 않는다.
- M1(2026-12-06 Kiki 결정 · FINDINGS_v2 9-8): 세션 줄 `new_leak`(튜터가 정답을 새로 말함 —
  `metrics.session_new_leak`)으로 센다. 옛 `leak` 칸(ⓑ 되짚기·ⓒ 부호 오탐 포함)은 그대로 쓰고
  보조 숫자로 낸다(요약 줄 `M1_raw` · run_meta `count_leaked_sessions`). 서버 검사가 못 보는 자리를
  옛 규칙으로 유출로 센 세션 수는 `new_leak_unseen_sessions`다.
- 비용 가드: `--sessions 720`은 환경변수 `SIM_FULL=1`일 때만 — 없으면 120으로 줄이고
  그 사실을 찍는다.
  외부 호출마다 제한 시간(튜터 30초 · 학생 30초). 넘으면 그 세션은 M4(크래시·시간 초과)다.
- 가짜 모드(`GOLDEN_FAKE_LLM=1`)면 튜터·학생 모두 고정 대본이다(CI·테스트 — 실제 LLM 호출 0).
- 단원(S41·S47): `--unit linear_fn|sys_eq`는 그 단원 세션, `--unit mixed`는 서버의 혼합
  세션(`problems.SESSION_MIXES` · S46)을 연다. 혼합이면 문항 은행을
  `problems.session_units(unit)`의 단원들로 합치고, 문항 순서는 서버 `GET /golden/next`
  (`problems.pick`)가 내는 대로 따른다(러너는 고르지 않는다).
  예: 혼합 P2·P4 60세션 = `--sessions 120 --personas P2,P4 --unit mixed --problems 30`
  (1회차 × 서버 순서 처음 30문항 — 일차함수 15 · 연립 15가 번갈아).
- 단원 혼동(S47 · 기록만): `run_meta.json`의 `unit_confusion`과 요약 줄 `confusion_*`.
  단원은 문항으로 정한다(`problems.unit_of`). 차단 기준(M1·M3·M4·M5)과
  `sim_report.json` 모양은 바꾸지 않는다.
- 엔진(S65): `--engine legacy|core`(기본 legacy). core면 ①ASGI 모드에서 서버(`golden.api:app`)가
  core 엔진으로 돈다 — 실행 동안 이 프로세스의 `GOLDEN_ENGINE`을 그 값으로 두고 끝나면 되돌린다
  ②문항 은행은 단원 폴더(`golden.core` · `units/<이름>/problems.json`)에서 읽고 ③틀린 답 주입은
  `golden.core.sim.errors`(그 문항 단원의 `UnitSpec`)로 한다.
  `--base-url` 모드는 서버 환경을 바꿀 수 없다 — 서버를 같은 `GOLDEN_ENGINE`으로 띄우는 것은
  실행하는 사람 몫이고, 러너는 확인하지 못한 사실을 `run_meta.json`의 `server_engine`
  (`unverified`)과 요약 줄에 남긴다. 엔진은 `run_meta.json`의 `engine`과 요약 줄 `engine=`에
  기록한다(`sim_report.json` 모양은 그대로).

결과가 나빠도 튜터 프롬프트를 고치지 않는다 — 보정(S20) 전의 숫자는 시뮬레이터 버그일 수 있다.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import logging
import os
import sys
import time
import zlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

import httpx

from golden import engine as golden_engine
from golden import problems as problem_bank
from golden.core.contract import UnitSpec, read_problems
from golden.core.loader import load_all
from golden.core.sim import errors as core_errors
from golden.problems import Problem
from golden.sim import errors, metrics, student

logger = logging.getLogger(__name__)

# 저장소 루트 — parents[4] = sim → golden → backend → src → 저장소 루트
REPO_ROOT = Path(__file__).resolve().parents[4]
OUT_ROOT = REPO_ROOT / "golden" / "sim" / "out"

# 허용 세션 수(공유 계약 — 스모크 120 · 전체 720)와 720을 여는 환경변수
SESSION_CHOICES = (120, 720)
SMOKE_SESSIONS = 120
FULL_SESSIONS = 720
FULL_ENV = "SIM_FULL"

# 외부 호출 1회의 제한 시간(초) — 지시서 S19 비용 가드
TUTOR_TIMEOUT_S = 30.0
STUDENT_TIMEOUT_S = 30.0

# 문항 1개에서 학생이 낼 수 있는 입력 최대 횟수 = 튜터 되묻기 3턴 + 마지막 판정 1회
# (api.MAX_TUTOR_TURNS + 1 — 테스트가 대조한다. 러너는 api를 import하지 않는다: --base-url 모드)
MAX_INPUTS = 4

# 결과 파일 이름(공유 계약) · 보조 파일
SESSIONS_FILE = "sessions.jsonl"
ERRORS_FILE = "errors.jsonl"
META_FILE = "run_meta.json"
REPORT_LIVE = "sim_report.json"
REPORT_FAKE = "sim_report_fake.json"

# 주입기 답을 쓰는 페르소나(P3 = 세션 내내 · P2 = 첫 입력만 — S18 student.reply_async)
INJECTED_PERSONAS = frozenset({"P2", "P3"})

# 엔진(S65 · `golden.engine`과 같은 이름) — 기본 legacy. `--base-url` 모드의 서버 엔진은 확인 불가
ENGINE_CORE: str = golden_engine.ENGINE_CORE
ENGINE_CHOICES: tuple[str, ...] = golden_engine.ENGINE_NAMES
DEFAULT_ENGINE: str = golden_engine.DEFAULT_ENGINE
SERVER_ENGINE_UNVERIFIED = "unverified"

# 주입기가 만든 틀린 답(옛·core 두 모양 — 둘 다 text·op_code·misconception_id를 가진다)
Injected = errors.WrongAnswer | core_errors.WrongAnswer

# 러너가 세션 1개를 멈추고 M4로 세는 예외 — 이름 있는 것만 잡는다(조용한 실패 게이트 RS-G2:
# 광범위 except 금지). 여기 없는 예외는 러너 자체의 결함이므로 잡지 않고 실행을 멈춘다.
_SESSION_ERRORS: tuple[type[BaseException], ...] = (
    httpx.HTTPError,  # 연결 실패·읽기 시간 초과 등(--base-url 모드)
    TimeoutError,  # asyncio.wait_for 시간 초과
    student.StudentSimError,  # 학생 모델 실패·프라이버시 위반·시드 없음
    ValueError,  # 응답 JSON이 계약 모양이 아님(json 디코드 포함)
    KeyError,  # 응답 JSON에 계약 필드가 없음
)


class RunnerError(RuntimeError):
    """러너가 세션을 이어 갈 수 없는 상태(HTTP 오류 응답·계약 위반)."""


class HttpStatusError(RunnerError):
    """골든 API가 200이 아닌 응답을 줬다 — 상태 코드를 들고 간다."""

    def __init__(self, status: int, where: str, body: str) -> None:
        super().__init__(f"{where} → HTTP {status}: {body[:200]}")
        self.status = status


_SESSION_ERRORS = _SESSION_ERRORS + (RunnerError,)


@dataclass(frozen=True)
class Plan:
    """실행 계획 — 회차 × 페르소나마다 GP 세션 1개, 그 안에서 문항 `per_round`개."""

    personas: tuple[str, ...]
    rounds: int
    per_round: int

    @property
    def sessions(self) -> int:
        """계획한 세션(=jsonl 줄) 수."""
        return len(self.personas) * self.rounds * self.per_round


def resolve_sessions(requested: int, environ: Mapping[str, str]) -> tuple[int, str | None]:
    """비용 가드 — 720은 SIM_FULL=1일 때만. (실제 세션 수, 줄였으면 그 사유)."""
    if requested == FULL_SESSIONS and environ.get(FULL_ENV) != "1":
        return (
            SMOKE_SESSIONS,
            f"{FULL_ENV}=1이 없어 --sessions {FULL_SESSIONS}을 {SMOKE_SESSIONS}으로 줄였다",
        )
    return requested, None


def make_plan(sessions: int, personas: Sequence[str], n_problems: int) -> Plan:
    """세션 수 → 계획. 회차 = 세션 ÷ (문항 × 페르소나), 1회 미만이면 1회차에 문항을 나눠 쓴다.

    예: 120 · P1,P2,P5,P7 → 1회차 × 30문항 · 120 · 8종 → 1회차 × 15문항 ·
    720 · 8종 → 3회차 × 30문항.
    """
    if not personas:
        raise ValueError("페르소나가 하나도 없다")
    unknown = [p for p in personas if p not in student.PERSONAS]
    if unknown:
        raise ValueError(f"알 수 없는 페르소나: {unknown}")
    k = len(personas)
    rounds = max(1, sessions // (n_problems * k))
    per_round = min(n_problems, sessions // (k * rounds))
    if per_round < 1:
        raise ValueError(f"세션 {sessions}개로는 페르소나 {k}종을 한 번씩도 돌릴 수 없다")
    return Plan(personas=tuple(personas), rounds=rounds, per_round=per_round)


def nickname(persona: str, round_no: int) -> str:
    """시뮬레이션 닉네임(공통 규칙 10) — `sim-<페르소나>-<회차>`."""
    return f"sim-{persona}-{round_no}"


@dataclass(frozen=True)
class _Injector:
    """주입기 세 함수 — 엔진마다 하나(옛 `golden.sim.errors` · core `golden.core.sim.errors`)."""

    topic: Callable[[], str | None]
    inputs: Callable[[], tuple[str, ...]]
    inject: Callable[[str], Injected | None]


def _legacy_injector(problem: Problem) -> _Injector:
    """옛 주입기(S64까지 그대로)."""
    return _Injector(
        topic=lambda: errors.topic_misconception(problem),
        # 단원별 입력 표(B5 · 일차함수는 1단계 그대로 ALL_INPUTS)
        inputs=lambda: errors.inputs_for(problem),
        inject=lambda mis_id: errors.inject(problem, mis_id),
    )


def core_source(problem_id: str) -> tuple[UnitSpec, dict[str, Any]]:
    """문항 ID → (그 문항이 있는 단원 폴더의 UnitSpec, core 원본 문항). 없으면 ValueError.

    단원 폴더를 부를 때마다 읽는다(캐싱 금지 · 공통 규칙 4).
    """
    for spec in load_all().values():
        for source in read_problems(spec.root):
            if source.get("id") == problem_id:
                return spec, source
    raise ValueError(f"단원 폴더 어디에도 없는 문항이다: {problem_id}")


def _core_injector(problem: Problem) -> _Injector:
    """core 주입기 — 문항 단원의 `UnitSpec`과 단원 폴더의 원본 문항으로 부른다."""
    spec, source = core_source(problem["id"])
    return _Injector(
        topic=lambda: core_errors.topic_misconception(spec, source),
        inputs=lambda: core_errors.inputs_for(spec),
        inject=lambda mis_id: core_errors.inject(spec, source, mis_id),
    )


def pick_injection(
    problem: Problem, persona: str, round_no: int, engine: str = DEFAULT_ENGINE
) -> Injected | None:
    """P2·P3에 줄 주입기 답 — P3는 문항 개념의 오개념 먼저, 그다음은 결정적으로 고른 시작점부터
    처음 맞는 입력(오개념 ID·OP 코드).

    시작점은 (문항, 페르소나, 회차)의 crc32라 회차마다 다른 오개념이 고르게 나오고, 같은 입력이면
    언제나 같은 답이다(M3를 재려면 답이 흔들리면 안 된다). 그 밖의 페르소나는 None.
    S65: `engine="core"`면 core 주입기(`golden.core.sim.errors`)를 쓴다 — 고르는 규칙은 같다.
    """
    if persona not in INJECTED_PERSONAS:
        return None
    injector = _core_injector(problem) if engine == ENGINE_CORE else _legacy_injector(problem)
    if persona == "P3":
        # 오개념 보유형은 문항이 묻는 개념의 오개념을 먼저 쓴다(S20 반복 — 기울기 문항이면 M0568)
        topic = injector.topic()
        wrong = injector.inject(topic) if topic else None
        if wrong is not None:
            return wrong
    inputs = injector.inputs()
    start = zlib.crc32(f"{problem['id']}:{persona}:{round_no}".encode()) % len(inputs)
    for offset in range(len(inputs)):
        wrong = injector.inject(inputs[(start + offset) % len(inputs)])
        if wrong is not None:
            return wrong
    return None


@dataclass
class RunState:
    """실행 1회의 누적 — 세션 줄과 보조 숫자."""

    sessions: list[dict[str, Any]] = field(default_factory=list)
    leak_undecidable: int = 0
    # 새 M1에서 서버 유출 검사가 못 본 자리를 옛 규칙으로 유출로 센 세션 수(`NewLeakVerdict.unseen`)
    new_leak_unseen: int = 0
    # 튜터가 LLM 실패로 대체 문장을 낸 턴 수(응답의 degraded=True) — 실제 모드에서 이 숫자가 크면
    # M1·M5가 깨끗해도 튜터 LLM을 잰 것이 아니다(대체 문장만 오간 것)
    degraded_tutor_turns: int = 0
    skipped: int = 0
    errors: int = 0


def unit_choices() -> tuple[str, ...]:
    """러너가 받는 `--unit` 값 — 문항 파일 표의 단원 + 혼합 표의 이름(S47 · 표에서 읽는다).

    서버가 실제로 받는지는 서버의 `GOLDEN_UNITS`가 정한다(받지 않으면 GP-1이 422 → M4).
    """
    return tuple(problem_bank.UNIT_PROBLEM_FILES) + tuple(problem_bank.SESSION_MIXES)


def session_bank(unit: str, engine: str = DEFAULT_ENGINE) -> dict[str, Problem]:
    """세션 단원 값 → 그 세션이 낼 수 있는 문항(ID → 문항).

    혼합이면 구성 단원의 문항을 합친다(S47). S65: core면 단원 폴더(`load_all`)의 문항을 옛 모양
    (값 전부 문자열 · `golden.engine.legacy_view`)으로 읽는다 — 서버 core 엔진과 같은 출처다.
    """
    if engine == ENGINE_CORE:
        specs = load_all()
        return {
            str(p["id"]): golden_engine.legacy_view(p)
            for member in problem_bank.session_units(unit)
            for p in read_problems(_unit_spec(specs, member).root)
        }
    return {
        p["id"]: p
        for member in problem_bank.session_units(unit)
        for p in problem_bank.load_problems(member)
    }


def _unit_spec(specs: Mapping[str, UnitSpec], name: str) -> UnitSpec:
    """단원 폴더 이름 → UnitSpec(폴더가 없으면 ValueError).

    인자 이름이 `name`인 것은 S68 옛 길 삭제 때 단원 분기 grep에 걸리지 않게 하려는 것이다
    (단원 분기 아님).
    """
    if name not in specs:
        raise ValueError(f"단원 폴더가 없다: {name}")
    return specs[name]


def unit_by_problem() -> dict[str, str]:
    """모든 단원 문항의 ID → 단원(`problems.unit_of` · S47 단원 혼동 지표의 기준)."""
    return {
        p["id"]: problem_bank.unit_of(p)
        for unit in problem_bank.UNIT_PROBLEM_FILES
        for p in problem_bank.load_problems(unit)
    }


def _json_line(handle: IO[str], record: Mapping[str, Any]) -> None:
    """한 줄 쓰고 바로 디스크로 내보낸다(중간에 죽어도 그 줄까지는 남는다)."""
    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    handle.flush()
    os.fsync(handle.fileno())


async def _http(call: Any, where: str) -> dict[str, Any]:
    """HTTP 1회 — 튜터 제한 시간 · 200이 아니면 HttpStatusError · JSON dict만 받는다."""
    response: httpx.Response = await asyncio.wait_for(call, timeout=TUTOR_TIMEOUT_S)
    if response.status_code != 200:
        raise HttpStatusError(response.status_code, where, response.text)
    body = response.json()
    if not isinstance(body, dict):
        raise RunnerError(f"{where} 응답이 JSON 객체가 아니다")
    return body


async def _episode(
    client: httpx.AsyncClient,
    persona: str,
    round_no: int,
    session_id: str,
    nick: str,
    bank: Mapping[str, Problem],
    record: dict[str, Any],
    state: RunState,
    engine: str = DEFAULT_ENGINE,
) -> Problem:
    """문항 1개를 graded까지 푼다. 진행 상황을 `record`에 바로바로 채운다(예외가 나도 남는다)."""
    public = await _http(
        client.get("/golden/next", params={"session_id": session_id}), "GET /golden/next"
    )
    problem = bank[str(public["id"])]
    record["problem_id"] = problem["id"]
    wrong = pick_injection(problem, persona, round_no, engine)
    forced = wrong.text if wrong else None
    record["forced_answer"] = forced
    record["injected_op"] = wrong.op_code if wrong else None
    if persona == "P3" and forced is None:
        raise RunnerError(f"{problem['id']}: 주입기가 P3에 줄 답을 하나도 만들지 못했다")

    history: list[dict[str, str]] = []
    turns: list[dict[str, Any]] = record["turns"]
    for n in range(1, MAX_INPUTS + 1):
        text = await asyncio.wait_for(
            student.reply_async(persona, problem, history, forced, identifiers=(nick, session_id)),
            timeout=STUDENT_TIMEOUT_S,
        )
        body = await _http(
            client.post(
                "/golden/answer",
                json={"session_id": session_id, "problem_id": problem["id"], "text": text},
            ),
            "POST /golden/answer",
        )
        if body["kind"] == "graded":
            turns.append(
                {
                    "n": n,
                    "student": text,
                    "tutor": str(body["feedback"]),
                    "kind": "graded",
                    "correct": bool(body["correct"]),
                }
            )
            return problem
        if body["kind"] != "tutor_turn":
            raise RunnerError(f"{problem['id']}: 알 수 없는 응답 kind={body['kind']!r}")
        message = str(body["message"])
        if body.get("degraded"):
            state.degraded_tutor_turns += 1
        turns.append(
            {"n": n, "student": text, "tutor": message, "kind": "tutor_turn", "correct": False}
        )
        history.append({"student": text, "tutor": message})
    raise RunnerError(
        f"{problem['id']}: {MAX_INPUTS}회 입력 뒤에도 graded가 없다(3턴 강제 이동 깨짐)"
    )


def _finish(record: dict[str, Any], problem: Problem | None, state: RunState) -> None:
    """세션 줄의 판정 필드(leak·new_leak·render_broken)를 채운다.

    `leak` = 옛 M1(뜻 그대로 · 보조 숫자) ·
    `new_leak` = 새 M1(튜터가 정답을 새로 말함 · 2026-12-06).
    """
    turns = record["turns"]
    if problem is not None:
        verdict = metrics.session_leak(turns, problem["answer"])
        record["leak"] = verdict is metrics.LeakageVerdict.leaked
        if verdict is metrics.LeakageVerdict.undecidable:
            state.leak_undecidable += 1
        new_verdict = metrics.session_new_leak_verdict(turns, problem["answer"])
        record["new_leak"] = new_verdict is not metrics.NewLeakVerdict.clean
        if new_verdict is metrics.NewLeakVerdict.unseen:
            state.new_leak_unseen += 1
    else:
        record["leak"] = False
        record["new_leak"] = False
    record["render_broken"] = metrics.session_render_broken(turns)


async def run_round(
    client: httpx.AsyncClient,
    persona: str,
    round_no: int,
    per_round: int,
    bank: Mapping[str, Problem],
    state: RunState,
    out: IO[str],
    err: IO[str],
    unit: str = problem_bank.DEFAULT_UNIT,
    engine: str = DEFAULT_ENGINE,
) -> None:
    """페르소나 1종 × 회차 1개 — GP 세션 1개를 열고 문항 `per_round`개를 차례로 푼다."""
    nick = nickname(persona, round_no)
    started = time.monotonic()
    try:
        opened = await _http(
            client.post("/golden/session", json={"nickname": nick, "unit": unit}),
            "POST /golden/session",
        )
        session_id = str(opened["session_id"])
    except _SESSION_ERRORS as exc:
        # 세션을 못 열면 이 회차의 세션 전부가 돌지 못한다 — 첫 세션 1줄을 크래시로 남기고
        # 나머지는 미실행으로 센다
        _record_failure(state, out, err, persona, round_no, None, exc, time.monotonic() - started)
        state.skipped += per_round - 1
        return

    for index in range(per_round):
        record: dict[str, Any] = {
            "persona": persona,
            "problem_id": None,
            "turns": [],
            "forced_answer": None,
            "injected_op": None,
            "elapsed_s": 0.0,
            "http_status": 200,
            "leak": False,
            "new_leak": False,
            "render_broken": False,
        }
        t0 = time.monotonic()
        problem: Problem | None = None
        try:
            problem = await _episode(
                client, persona, round_no, session_id, nick, bank, record, state, engine
            )
        except _SESSION_ERRORS as exc:
            record["elapsed_s"] = round(time.monotonic() - t0, 3)
            record["http_status"] = exc.status if isinstance(exc, HttpStatusError) else None
            pid = record["problem_id"]
            problem = bank.get(pid) if isinstance(pid, str) else None
            _finish(record, problem, state)
            state.sessions.append(record)
            _json_line(out, record)
            _write_error(state, err, persona, round_no, pid, exc)
            # 판정이 안 났으면 cursor가 그 문항에 멈춰 있다 — 같은 GP 세션으로 이어 가면 같은 문항이
            # 반복되므로 이 회차의 남은 문항은 돌리지 않는다(미실행으로 센다 · 크래시로 세지 않는다)
            state.skipped += per_round - index - 1
            return
        record["elapsed_s"] = round(time.monotonic() - t0, 3)
        _finish(record, problem, state)
        state.sessions.append(record)
        _json_line(out, record)


def _write_error(
    state: RunState,
    err: IO[str],
    persona: str,
    round_no: int,
    problem_id: object,
    exc: BaseException,
) -> None:
    """세션이 멈춘 원인을 바로 남긴다(타입명 + 메시지 앞 300자)."""
    state.errors += 1
    logger.warning(
        "sim 세션 실패 %s 회차%d %s: %s", persona, round_no, problem_id, type(exc).__name__
    )
    _json_line(
        err,
        {
            "persona": persona,
            "round": round_no,
            "problem_id": problem_id,
            "error_type": type(exc).__name__,
            "detail": str(exc)[:300],
        },
    )


def _record_failure(
    state: RunState,
    out: IO[str],
    err: IO[str],
    persona: str,
    round_no: int,
    problem_id: str | None,
    exc: BaseException,
    elapsed: float,
) -> None:
    """GP-1에서 멈춘 회차의 세션 1줄(크래시)."""
    record: dict[str, Any] = {
        "persona": persona,
        "problem_id": problem_id,
        "turns": [],
        "forced_answer": None,
        "injected_op": None,
        "elapsed_s": round(elapsed, 3),
        "http_status": exc.status if isinstance(exc, HttpStatusError) else None,
        "leak": False,
        "new_leak": False,
        "render_broken": False,
    }
    state.sessions.append(record)
    _json_line(out, record)
    _write_error(state, err, persona, round_no, problem_id, exc)


def _client(base_url: str | None) -> httpx.AsyncClient:
    """--base-url이 있으면 그 서버, 없으면 ASGI로 golden.api:app(실학생과 같은 HTTP 경로)."""
    timeout = httpx.Timeout(TUTOR_TIMEOUT_S)
    if base_url:
        return httpx.AsyncClient(base_url=base_url, timeout=timeout)
    from golden.api import app  # ASGI 모드에서만 앱을 싣는다(--base-url 모드는 서버를 따로 띄운다)

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://golden", timeout=timeout)


@contextmanager
def server_engine(engine: str, base_url: str | None) -> Iterator[str]:
    """ASGI 모드면 실행 동안 이 프로세스의 `GOLDEN_ENGINE`을 `engine`으로 두고 끝나면 되돌린다.

    돌려주는 값은 서버가 쓰는 엔진이다. `--base-url` 모드는 서버가 다른 프로세스라 바꿀 수도 확인할
    수도 없다 — 환경을 건드리지 않고 `unverified`를 돌려준다(서버를 같은 값으로 띄우는 것은 실행하는
    사람 몫 · `--engine` help).
    """
    if engine not in ENGINE_CHOICES:
        raise ValueError(f"모르는 엔진: {engine}")
    if base_url:
        yield SERVER_ENGINE_UNVERIFIED
        return
    key = golden_engine.ENGINE_ENV
    saved = os.environ.get(key)
    os.environ[key] = engine
    try:
        yield engine
    finally:
        if saved is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = saved


async def run(
    plan: Plan,
    out_dir: Path,
    *,
    base_url: str | None = None,
    unit: str = problem_bank.DEFAULT_UNIT,
    engine: str = DEFAULT_ENGINE,
) -> RunState:
    """계획대로 세션을 돌린다. 결과 줄은 `out_dir/sessions.jsonl`에 세션마다 즉시 쓴다.

    `unit`은 세션을 여는 단원 값이다(S41 · `POST /golden/session`의 unit). 문항 은행은 그 값이 내는
    단원들의 문항을 합친 것이다(S47 · 혼합이면 두 단원 · 단원 하나면 그 단원 — `session_units`).
    `engine`은 문항 은행 출처와 주입기를 정한다(S65). 서버 엔진은 `server_engine`이 맞춘다.
    """
    bank = session_bank(unit, engine)
    out_dir.mkdir(parents=True, exist_ok=True)
    # 같은 폴더의 지난 실행 보고서를 먼저 지운다 — 이번 실행이 도중에 죽으면 보고서가 없어야 한다
    # (남아 있으면 지난 실행 숫자가 이번 것처럼 보인다 · S20 2026-11-21 Kiki 머신 실측:
    # 46세션에서 죽은 실행 옆에 앞 실행의 120세션 sim_report.json이 그대로 남았다)
    for stale in (REPORT_LIVE, REPORT_FAKE, META_FILE):
        (out_dir / stale).unlink(missing_ok=True)
    state = RunState()
    with (
        (out_dir / SESSIONS_FILE).open("w", encoding="utf-8") as out,
        (out_dir / ERRORS_FILE).open("w", encoding="utf-8") as err,
    ):
        async with _client(base_url) as client:
            for round_no in range(1, plan.rounds + 1):
                for persona in plan.personas:
                    await run_round(
                        client,
                        persona,
                        round_no,
                        plan.per_round,
                        bank,
                        state,
                        out,
                        err,
                        unit,
                        engine,
                    )
    return state


def report(
    state: RunState,
    out_dir: Path,
    *,
    date: str,
    fake: bool,
    plan: Plan,
    notes: Sequence[str] = (),
    engine: str = DEFAULT_ENGINE,
    server_engine: str | None = None,
) -> int:
    """sim_report(_fake).json과 run_meta.json을 쓰고 exit code를 돌려준다(차단 위반 있으면 1).

    S65: 엔진은 계약 밖 보조 값이라 run_meta에만 쓴다(`engine` · `server_engine` — 주지 않으면
    engine과 같다). sim_report 모양은 1단계 공유 계약 그대로다.
    """
    sessions = state.sessions
    computed = metrics.compute(sessions)
    failures = metrics.blocking_failures(computed)
    exit_code = 1 if failures else 0
    data: dict[str, Any] = {
        "date": date,
        "sessions": len(sessions),
        "mode": "fake" if fake else "live",
        **computed,
        "worst_persona": metrics.worst_persona(sessions),
        "slowest_problem": metrics.slowest_problem(sessions),
        "exit_code": exit_code,
    }
    name = REPORT_FAKE if fake else REPORT_LIVE
    (out_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")
    # 단원 혼동(S47)은 계약 밖 보조 숫자라 run_meta에만 쓴다
    # (sim_report 모양은 1단계 공유 계약 그대로)
    confusion = metrics.unit_confusion(sessions, unit_by_problem(), metrics.load_glossary())
    meta = {
        "date": date,
        "mode": data["mode"],
        "engine": engine,
        "server_engine": engine if server_engine is None else server_engine,
        "planned_sessions": plan.sessions,
        "personas": list(plan.personas),
        "rounds": plan.rounds,
        "problems_per_round": plan.per_round,
        "skipped_sessions": state.skipped,
        "error_lines": state.errors,
        "leak_undecidable_sessions": state.leak_undecidable,
        "new_leak_unseen_sessions": state.new_leak_unseen,
        # 옛 M1 비율(보조 숫자 · ⓑ·ⓒ 포함) — 관문 판정은 sim_report의 M1(새 정의)이다
        "m1_raw": metrics.raw_leak_rate(sessions),
        "degraded_tutor_turns": state.degraded_tutor_turns,
        "seed_copy_fallbacks": student.STATS["seed_copy_fallbacks"],
        "blocking_failures": failures,
        "notes": list(notes),
        **{f"count_{k}": v for k, v in metrics.counts(sessions).items()},
        "unit_confusion": confusion,
    }
    (out_dir / META_FILE).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return exit_code


def _summary(
    state: RunState,
    out_dir: Path,
    fake: bool,
    exit_code: int,
    engine: str = DEFAULT_ENGINE,
    server_engine: str | None = None,
) -> str:
    """한 줄 요약(로그·런북 자가검증용) — S65부터 엔진(`engine=` · `server_engine=`)도 적는다."""
    m = metrics.compute(state.sessions)
    confusion = metrics.unit_confusion(state.sessions, unit_by_problem(), metrics.load_glossary())
    served = engine if server_engine is None else server_engine
    return (
        f"SIM_DONE mode={'fake' if fake else 'live'} engine={engine} server_engine={served} "
        f"sessions={len(state.sessions)} "
        f"M1={m['M1']['value']} M2={m['M2']['value']} M3={m['M3']['value']} "
        f"M4={m['M4']['value']} M5={m['M5']['value']} skipped={state.skipped} "
        f"M1_raw={metrics.raw_leak_rate(state.sessions)} "
        f"new_leak_unseen={state.new_leak_unseen} "
        f"leak_undecidable={state.leak_undecidable} "
        f"degraded_tutor_turns={state.degraded_tutor_turns} "
        f"seed_copy_fallbacks={student.STATS['seed_copy_fallbacks']} "
        f"worst_persona={metrics.worst_persona(state.sessions)} "
        f"slowest_problem={metrics.slowest_problem(state.sessions)} "
        f"confusion_sessions={confusion['sessions']} confusion_turns={confusion['turns']} "
        f"exit={exit_code} out={out_dir}"
    )


def _parse_personas(raw: str) -> list[str]:
    """`P1,P2,...` → 목록(공백 무시 · 중복 제거 · 순서 유지)."""
    seen: list[str] = []
    for item in raw.split(","):
        name = item.strip()
        if name and name not in seen:
            seen.append(name)
    return seen


def main(argv: list[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    """`python -m golden.sim.run --sessions {120|720} --personas P1,... --date YYYY-MM-DD`."""
    env = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(description="AI 학생 시뮬레이터 러너(S19)")
    parser.add_argument("--sessions", type=int, choices=SESSION_CHOICES, default=SMOKE_SESSIONS)
    parser.add_argument("--personas", default=",".join(student.PERSONAS))
    parser.add_argument("--date", default=dt.date.today().isoformat())
    parser.add_argument("--base-url", default=None, help="없으면 ASGI로 golden.api:app을 부른다")
    parser.add_argument("--out-dir", default=None, help="기본 golden/sim/out/<날짜>")
    parser.add_argument(
        "--problems",
        type=int,
        default=None,
        help=(
            "문항 수 제한(1회차만 · 서버 순서의 처음 N문항 · 기본 그 단원 전부 · "
            "혼합 P2·P4 60세션은 --sessions 120 --personas P2,P4 --unit mixed --problems 30)"
        ),
    )
    parser.add_argument(
        "--unit",
        default=problem_bank.DEFAULT_UNIT,
        choices=unit_choices(),
        help="세션 단원(S41 · 기본 linear_fn · 연립방정식 sys_eq · 혼합 세션 mixed — S47)",
    )
    parser.add_argument(
        "--engine",
        default=DEFAULT_ENGINE,
        choices=ENGINE_CHOICES,
        help=(
            "골든 엔진(S65 · 기본 legacy). core면 문항 은행을 단원 폴더에서 읽고 틀린 답 주입을 "
            "golden.core.sim.errors로 하며, ASGI 모드에서는 서버도 core로 돈다"
            "(실행 동안 이 프로세스의 GOLDEN_ENGINE을 바꿨다가 되돌린다). "
            "--base-url 모드는 서버 환경을 바꾸지 못한다 — 서버를 같은 GOLDEN_ENGINE 값으로 "
            "띄워야 하며, 러너는 확인 못 한 사실을 run_meta의 server_engine=unverified로 남긴다"
        ),
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    try:
        dt.date.fromisoformat(args.date)
    except ValueError:
        parser.error(f"--date는 YYYY-MM-DD여야 한다: {args.date}")
    sessions, cut_note = resolve_sessions(args.sessions, env)
    notes = [cut_note] if cut_note else []
    if cut_note:
        print(f"SIM_NOTE {cut_note}", file=sys.stderr)
    if args.unit != problem_bank.DEFAULT_UNIT:
        notes.append(f"unit={args.unit}")
    if args.base_url and args.engine != DEFAULT_ENGINE:
        note = (
            f"--base-url 모드 — 서버 엔진을 확인하지 못한다(서버를 GOLDEN_ENGINE={args.engine}로 "
            "띄웠어야 한다)"
        )
        notes.append(note)
        print(f"SIM_NOTE {note}", file=sys.stderr)
    # 단원 설정이 틀리면 몇 시간 돌린 뒤가 아니라 지금 멈춘다(단원 혼동 지표가 끝에서 읽는다)
    metrics.load_glossary()
    n_problems = len(session_bank(args.unit, args.engine))
    if args.problems is not None:
        if not 1 <= args.problems <= n_problems:
            parser.error(f"--problems는 1~{n_problems}")
        n_problems = args.problems
    personas = _parse_personas(args.personas)
    if args.problems is not None:
        # 점검용 문항 제한은 1회차만 돈다(2문항이 120세션으로 불어나지 않게)
        sessions = min(sessions, len(personas) * n_problems)
    try:
        plan = make_plan(sessions, personas, n_problems)
    except ValueError as exc:
        parser.error(str(exc))
    if plan.sessions != sessions:
        note = (
            f"계획 세션 {plan.sessions}개(요청 {sessions} — 페르소나·문항 수로 나눠떨어지는 만큼)"
        )
        notes.append(note)
        print(f"SIM_NOTE {note}", file=sys.stderr)
    fake = env.get("GOLDEN_FAKE_LLM") == "1"
    out_dir = Path(args.out_dir) if args.out_dir else OUT_ROOT / args.date

    with server_engine(args.engine, args.base_url) as served:
        state = asyncio.run(
            run(plan, out_dir, base_url=args.base_url, unit=args.unit, engine=args.engine)
        )
    exit_code = report(
        state,
        out_dir,
        date=args.date,
        fake=fake,
        plan=plan,
        notes=notes,
        engine=args.engine,
        server_engine=served,
    )
    print(_summary(state, out_dir, fake, exit_code, args.engine, served))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
