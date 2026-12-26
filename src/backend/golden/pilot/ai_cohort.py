"""AI 코호트 드라이버(S85) — 가상 학생 20명의 등록·사전 평가·하루 5문항·사후 평가를 HTTP로만 밟는다.

실행(Kiki 머신 · `src/backend` 폴더 · 보통은 `golden/pilot/deploy/kiki_ai_cohort.ps1`이 부른다):
    python -m golden.pilot.ai_cohort register --codes <받은 코드 파일> --state-dir <폴더>
    python -m golden.pilot.ai_cohort day  --state-dir <폴더>     # 월·수·금 · 학생당 5문항
    python -m golden.pilot.ai_cohort post --state-dir <폴더>     # 5주차(서버 스위치가 켜졌을 때)

- 서버(VM)는 `--base-url`(없으면 코드 파일·상태 파일의 주소)로만 부른다. 서버 내부 함수는 부르지
  않는다. 문항의 정답·오개념은 저장소 파일(`holdout.json` · 단원 폴더)에서 읽는다
  (시뮬레이터와 같다).
- 학생 발화는 1단계 학생 모델(`golden.sim.student` · 로컬 Ollama)과 러너
  (`golden.sim.run.run_round`)를 그대로 쓴다. 새 페르소나를 만들지 않고,
  이탈·감정을 흉내 내지 않는다(리텐션은 미실시다).
- 평가 답은 LLM 없이 페르소나의 정답 규칙으로 낸다(한 번만 답하는 시험이라 첫 답이 전부다):
  P2·P3 = 주입기의 틀린 답(문항에 맞는 것이 없으면 "모르겠다" 대본), P4·P5 = 정답.
  그러므로 평가 점수는 **설계값**이지 측정값이 아니다.
- 만 14세 미만은 동의 전에 등록을 한 번 시도해 서버가 막는지 먼저 잰다. 동의는 사람이 누른다 —
  이 드라이버는 동의 페이지를 브라우저로 열기만 하고(`--open-consent`) 대신 제출하지 않는다.
  한 명이라도 차단을 재지 못했으면 다시 돌려도 실패(1)다 — 등록이 됐다고 통과로 바뀌지 않는다.
- 다시 돌리면 이어서 한다: 등록·평가의 진행은 서버에 물어보고, 하루치는 상태 파일로 안다.
  문항을 풀다가 끊긴 학생은 그날 다시 풀지 않는다(하루 5문항을 넘기지 않게 · `partial`로 센다).
- 하루치 단원은 그 학생이 풀 수 있는 것 중에서만 고른다(`playable`).
- 화면에는 건수와 닉네임(`sim-…`)만 낸다. 참여 코드·동의 링크·학생 발화는 내지 않는다.

종료 코드: 0 = 다 됨 · 1 = 실패가 있다 · 2 = 시작 조건이 안 맞아 거부
· 3 = 보호자 동의를 기다리다 멈춤(동의한 뒤 다시 돌리면 이어서 한다).
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import functools
import json
import os
import sys
import time
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from ollama import ResponseError as OllamaResponseError

from golden import problems as problem_bank
from golden.core.loader import load_all
from golden.pilot.assessment_forms import HOLDOUT_PATH, PER_FORM
from golden.sim import run, student

REPO_ROOT = Path(__file__).resolve().parents[4]
COHORT_PATH = REPO_ROOT / "golden" / "pilot" / "recruitment" / "ai_cohort.json"
SCHEMA = "golden.pilot.ai_cohort.v1"
STATE_FILE = "cohort_state.json"
PER_DAY = 5  # 하루 문항 수(공유 계약 「AI 코호트」)
# 서울 시각. Windows 파이썬에는 시간대 자료가 없을 수 있어 고정 시차로 쓴다(한국은 서머타임이 없다)
SEOUL = dt.timezone(dt.timedelta(hours=9))
HTTP_TIMEOUT_S = 30.0
POLL_S = 20.0  # 동의를 기다리는 간격
GUARDIAN_WORD = "보호자 동의"  # 서버의 동의 전 차단 문장에 있는 말(다른 403과 가른다)
FINISHED_WORD = "이미 끝낸"  # 평가를 이미 마쳤다는 409 문장에 있는 말

OK, FAILED, REFUSED, WAITING = 0, 1, 2, 3


class CohortRefusedError(RuntimeError):
    """시작 조건이 안 맞는다 — 서버에 아무것도 보내지 않고 멈춘다."""


class CohortStepError(RuntimeError):
    """학생 한 명의 단계가 기대와 다르게 끝났다(그 학생만 실패로 세고 다음 학생으로 간다)."""


# 학생 한 명의 실패로 세는 예외 — 이름 있는 것만 잡는다(그 밖은 드라이버 결함이라 멈춘다)
_STUDENT_ERRORS: tuple[type[Exception], ...] = (
    CohortStepError,
    httpx.HTTPError,
    ValueError,
    KeyError,
    # 러너가 세션 실패로 잡지 않는 것 — 로컬 모델의 오류 응답
    OllamaResponseError,
)


@dataclass(frozen=True)
class Member:
    """코호트 정의의 학생 1명."""

    no: int
    nickname: str
    persona: str
    number: int
    birth_ym: str
    under14: bool


def load_cohort(path: Path = COHORT_PATH) -> list[Member]:
    """코호트 정의를 읽는다. 번호·닉네임이 겹치거나 닉네임 규칙과 다르면 거부한다."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != SCHEMA:
        raise CohortRefusedError(f"코호트 정의의 schema가 {SCHEMA}이 아니다")
    members = [Member(**row) for row in doc["students"]]
    if not members:
        raise CohortRefusedError("코호트 정의에 학생이 없다")
    if [m.no for m in members] != list(range(1, len(members) + 1)):
        raise CohortRefusedError("코호트 정의의 no가 1부터 차례가 아니다")
    if len({m.nickname for m in members}) != len(members):
        raise CohortRefusedError("코호트 정의에 같은 닉네임이 있다")
    for m in members:
        # 하루치는 시뮬레이터 러너가 닉네임을 만든다 — 정의와 다르면 다른 학생으로 기록된다
        if m.nickname != run.nickname(m.persona, m.number):
            raise CohortRefusedError(f"닉네임이 규칙과 다르다: {m.nickname}")
    return members


# ---------------------------------------------------------------- 상태 파일


@dataclass
class State:
    """로컬 진행 기록 — 참여 코드·링크는 넣지 않는다."""

    path: Path
    base_url: str = ""
    # 닉네임 → 동의 전 차단을 확인한 시각(만 14세 미만만)
    blocked: dict[str, str] = field(default_factory=dict)
    # 날짜 → 그날 5문항을 마친 닉네임
    days: dict[str, list[str]] = field(default_factory=dict)
    # 날짜 → 그날 문항을 풀기 시작한 닉네임(마치지 못했으면 그날은 다시 풀지 않는다)
    started: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def load(cls, directory: Path) -> State:
        path = directory / STATE_FILE
        if not path.is_file():
            return cls(path)
        doc = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            path,
            str(doc["base_url"]),
            dict(doc["blocked"]),
            dict(doc["days"]),
            dict(doc["started"]),
        )

    def save(self) -> None:
        """임시 파일에 다 쓴 뒤 바꿔 끼운다(중간에 꺼져도 앞 기록이 남는다)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        doc = {
            "base_url": self.base_url,
            "blocked": self.blocked,
            "days": self.days,
            "started": self.started,
        }
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)


def _now() -> dt.datetime:
    return dt.datetime.now(SEOUL)


def check_base_url(url: str) -> str:
    """HTTPS 주소만 받는다(이 PC 안의 서버는 예외). 가짜 모드로 바깥 서버를 부르지 않는다."""
    parts = urlsplit(url)
    local = parts.hostname in {"127.0.0.1", "localhost"}
    if not parts.hostname or not (parts.scheme == "https" or (local and parts.scheme == "http")):
        raise CohortRefusedError("서버 주소가 https가 아니다(--base-url)")
    if student.fake_mode() and not local:
        raise CohortRefusedError("GOLDEN_FAKE_LLM=1이다 — 가짜 발화를 실제 서버에 넣지 않는다")
    return url.rstrip("/")


def check_state_dir(directory: Path) -> Path:
    """상태·발화 기록 폴더는 저장소 밖이어야 한다(실수로 커밋되지 않게)."""
    resolved = directory.expanduser().resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        raise CohortRefusedError("--state-dir는 저장소 밖 폴더여야 한다")
    return resolved


# ---------------------------------------------------------------- HTTP


async def _call(
    client: httpx.AsyncClient, method: str, path: str, **kwargs: Any
) -> tuple[int, dict[str, Any]]:
    """요청 1회 → (상태 코드, JSON 객체)."""
    response = await client.request(method, path, **kwargs)
    try:
        body = response.json()
    except ValueError:
        body = {}
    return response.status_code, body if isinstance(body, dict) else {}


def _unexpected(what: str, status: int, body: Mapping[str, Any]) -> CohortStepError:
    """기대와 다른 응답. 422 본문에는 보낸 값(참여 코드)이 섞일 수 있어 문장 응답만 싣는다."""
    detail = body.get("detail")
    return CohortStepError(f"{what} HTTP {status} {detail if isinstance(detail, str) else ''}")


# ---------------------------------------------------------------- 평가


def load_holdout(path: Path = HOLDOUT_PATH) -> dict[str, dict[str, Any]]:
    """평가 문항 ID → 원본(정답·오개념 포함)."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {str(p["id"]): dict(p) for p in doc["problems"]}


def assessment_answer(member: Member, item: dict[str, Any]) -> str:
    """평가 문항 1개의 답 — 페르소나의 정답 규칙(머리말 참고)."""
    if member.persona in run.INJECTED_PERSONAS:
        spec = load_all()[str(item["unit"])]
        wrong = run.pick_injection_from(spec, item, member.persona, member.number)
        return wrong.text if wrong else student.FAKE_P2_NO_FORCED
    problem = problem_bank.as_problem(item)
    if member.persona == "P5":
        return student.rule_reply("P5", problem, [], None)
    return student.student_answer_form(problem["answer"])


async def start_assessment(
    client: httpx.AsyncClient, member: Member, phase: str
) -> tuple[str, str | None]:
    """평가를 열어 본다 → ("unregistered"·"finished"·"open", 평가 ID). 그 밖은 실패."""
    status, body = await _call(
        client,
        "POST",
        "/golden/assessment/start",
        json={"nickname": member.nickname, "phase": phase},
    )
    if status == 404:
        return "unregistered", None
    if status == 409 and FINISHED_WORD in str(body.get("detail")):
        return "finished", None
    if status == 200:
        return "open", str(body["assessment_id"])
    raise _unexpected(f"평가 시작({phase})", status, body)


async def take_assessment(
    client: httpx.AsyncClient,
    member: Member,
    assessment_id: str,
    holdout: Mapping[str, dict[str, Any]],
) -> None:
    """남은 문항을 차례로 내고 끝낸다(도중에 끊겼던 평가도 남은 문항부터)."""
    for _ in range(PER_FORM + 1):
        status, item = await _call(
            client, "GET", "/golden/assessment/next", params={"assessment_id": assessment_id}
        )
        if status != 200:
            raise _unexpected("평가 문항", status, item)
        if item["done"]:
            break
        item_id = str(item["item_id"])
        text = assessment_answer(member, holdout[item_id])
        status, body = await _call(
            client,
            "POST",
            "/golden/assessment/answer",
            json={"assessment_id": assessment_id, "item_id": item_id, "text": text},
        )
        if status != 200:
            raise _unexpected(f"평가 답 {item_id}", status, body)
    status, body = await _call(
        client, "POST", "/golden/assessment/finish", json={"assessment_id": assessment_id}
    )
    if status != 200:
        raise _unexpected("평가 끝내기", status, body)


# ---------------------------------------------------------------- 등록


@dataclass(frozen=True)
class Code:
    """초대 1건(참여 코드·동의 링크) — 화면·기록에 내지 않는다."""

    code: str = field(repr=False)
    consented: bool
    consent_link: str = field(repr=False)


def load_codes(path: Path) -> tuple[str, dict[int, Code]]:
    """VM에서 받은 코드 파일(`ai_cohort.sh codes`) → (서버 주소, 번호 → 초대)."""
    try:
        # PowerShell이 다시 저장한 파일이면 앞에 BOM이 붙는다
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        codes = {
            int(r["no"]): Code(str(r["code"]), r["consented"] is True, str(r["consent_link"]))
            for r in doc["students"]
        }
        return str(doc["base_url"]), codes
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # 원문에 코드가 들어 있어 예외 문장은 내지 않는다
        raise CohortRefusedError(f"코드 파일을 읽을 수 없다({type(exc).__name__})") from None


async def onboard(client: httpx.AsyncClient, member: Member, code: Code) -> bool:
    """등록 1회. 등록됨 = True · 보호자 동의 전이라 막힘 = False · 그 밖은 실패."""
    status, body = await _call(
        client,
        "POST",
        "/pilot/onboard",
        json={
            "student_code": code.code,
            "nickname": member.nickname,
            "birth_ym": member.birth_ym,
            "agree_terms": True,
        },
    )
    if status == 200:
        if body["guardian_consent_required"] is not member.under14:
            raise CohortStepError("서버가 본 나이 구분이 코호트 정의와 다르다")
        return True
    if status == 403 and GUARDIAN_WORD in str(body.get("detail")):
        return False
    raise _unexpected("등록", status, body)


@dataclass
class Tally:
    """한 번 실행의 결과(건수와 실패 이유)."""

    registered: int = 0
    assessed: int = 0
    waiting: list[Member] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def fail(self, member: Member, exc: Exception) -> None:
        # KeyError 등은 값이 섞일 수 있어 종류만, 우리가 만든 문장만 그대로 낸다
        reason = str(exc) if isinstance(exc, CohortStepError) else ""
        self.failures.append(f"{member.nickname}: {type(exc).__name__} {reason}".rstrip())


async def _register_one(
    client: httpx.AsyncClient,
    member: Member,
    codes: Mapping[int, Code],
    holdout: Mapping[str, dict[str, Any]],
    state: State,
    tally: Tally,
) -> None:
    """학생 1명 — 등록(필요하면) → 사전 평가. 동의 전이면 `waiting`에 넣는다."""
    where, assessment_id = await start_assessment(client, member, "pre")
    if where == "unregistered":
        code = codes.get(member.no)
        if code is None:
            raise CohortStepError("이 번호의 초대가 없다")
        done = await onboard(client, member, code)
        if not done:
            if not member.under14:
                raise CohortStepError("만 14세 이상인데 보호자 동의로 막혔다")
            state.blocked.setdefault(member.nickname, _now().isoformat(timespec="seconds"))
            state.save()
            tally.waiting.append(member)
            return
        if member.under14 and not code.consented and member.nickname not in state.blocked:
            # 동의하지 않은 초대로 등록이 됐다 = 서버의 동의 확인이 동작하지 않는다
            # (코드 파일을 받은 뒤 이미 동의를 눌렀다면 정상 — 어느 쪽인지 사람이 본다)
            raise CohortStepError("코드를 받을 때 보호자 동의 전이던 학생이 막히지 않고 등록됐다")
        where, assessment_id = await start_assessment(client, member, "pre")
    tally.registered += 1
    if assessment_id is not None:
        await take_assessment(client, member, assessment_id, holdout)
    elif where != "finished":
        raise CohortStepError("등록했는데 서버가 학생을 모른다")
    tally.assessed += 1


async def register(
    client: httpx.AsyncClient,
    members: Sequence[Member],
    codes: Mapping[int, Code],
    state: State,
    *,
    wait_s: float,
    open_page: Callable[[str], object] | None,
    say: Callable[[str], None] = print,
) -> int:
    """20명 등록 + 사전 평가. 만 14세 미만은 차단을 먼저 잰 뒤 동의를 기다린다."""
    holdout = load_holdout()
    tally = Tally()

    async def visit(targets: Sequence[Member]) -> None:
        for member in targets:
            try:
                await _register_one(client, member, codes, holdout, state, tally)
            except _STUDENT_ERRORS as exc:
                tally.fail(member, exc)

    # ① 만 14세 미만의 동의 전 차단을 먼저 잰다 ② 나머지 등록·사전 평가
    young = [m for m in members if m.under14]
    await visit(young)
    await visit([m for m in members if not m.under14])
    # ③ 동의를 기다린다(페이지는 한 번만 연다)
    if tally.waiting and open_page is not None:
        for member in tally.waiting:
            open_page(codes[member.no].consent_link)
    deadline = time.monotonic() + wait_s
    while tally.waiting and time.monotonic() < deadline:
        say(f"COHORT_WAIT 보호자 동의를 기다리는 학생 {len(tally.waiting)}명 — 브라우저에서 동의")
        await asyncio.sleep(min(POLL_S, max(0.0, deadline - time.monotonic())))
        targets, tally.waiting = tally.waiting, []
        await visit(targets)

    # 차단을 재지 못한 만 14세 미만은 등록이 됐어도 실패다(상태 파일에 없어 다시 돌려도 실패)
    blocked = sum(1 for m in young if m.nickname in state.blocked)
    failed = {line.split(":")[0] for line in tally.failures}
    for member in young:
        if member.nickname not in state.blocked and member.nickname not in failed:
            tally.fail(member, CohortStepError("동의 전 차단을 재지 못한 채 등록돼 있다"))
    if tally.failures:
        code = FAILED
    elif tally.waiting:
        code = WAITING
    else:
        code = OK
    for line in tally.failures:
        say(f"COHORT_FAIL {line}")
    say(
        f"COHORT_REGISTER registered={tally.registered}/{len(members)} "
        f"pre_done={tally.assessed}/{len(members)} "
        f"blocked_before_consent={blocked}/{len(young)} "
        f"waiting_consent={len(tally.waiting)} failed={len(tally.failures)} exit={code}"
    )
    return code


# ---------------------------------------------------------------- 하루치 · 사후 평가


async def server_units(client: httpx.AsyncClient) -> list[str]:
    """서버가 받는 단원 중 이 저장소에도 있는 것(이름순). 하나도 없으면 거부한다."""
    response = await client.get("/golden/units")
    response.raise_for_status()
    known = set(load_all())
    units = sorted(str(u["unit_id"]) for u in response.json() if u["unit_id"] in known)
    if not units:
        raise CohortRefusedError("서버와 이 저장소에 함께 있는 단원이 없다")
    return units


@functools.cache
def playable(unit: str, member: Member) -> bool:
    """그 학생이 이 단원의 첫 5문항을 끝까지 풀 수 있는가(세션은 늘 단원의 첫 문항부터다).

    시뮬레이터의 알려진 한계 두 가지(S83 보고)를 미리 거른다. 둘 다 결정적이라 다시 돌려도 같다:
    P3에 줄 틀린 답이 없는 문항 · 틀린 답 안에 정답 글자가 있어 학생 프롬프트 검사가 멈추는 문항.
    """
    for problem in list(run.session_bank(unit).values())[:PER_DAY]:
        wrong = run.pick_injection(problem, member.persona, member.number)
        if wrong is None and member.persona == "P3":
            return False
        if wrong is not None and student.contains_answer(wrong.text, problem["answer"]):
            return False
    return True


def unit_for(units: Sequence[str], member: Member, date: dt.date) -> str:
    """그날 그 학생의 단원 — 풀 수 있는 단원을 날짜와 번호로 돌린다.

    같은 단원만 열면 같은 5문항만 되풀이된다.
    """
    mine = [u for u in units if playable(u, member)]
    if not mine:
        raise CohortStepError("이 학생이 풀 수 있는 단원이 서버에 없다")
    return mine[(date.toordinal() + member.no) % len(mine)]


def graded_count(sessions: Sequence[Mapping[str, Any]]) -> int:
    """판정까지 간 문항 수."""
    return sum(1 for s in sessions if s["turns"] and s["turns"][-1]["kind"] == "graded")


async def run_day(
    client: httpx.AsyncClient,
    members: Sequence[Member],
    state: State,
    date: dt.date,
    *,
    say: Callable[[str], None] = print,
) -> int:
    """하루치 — 학생마다 세션 1개 · 5문항. 그날 이미 마쳤거나 풀다가 끊긴 학생은 건너뛴다."""
    if not student.fake_mode():
        try:
            student.load_seed_utterances()
        except student.StudentSimError as exc:
            raise CohortRefusedError(f"학생 시드를 읽을 수 없다: {exc}") from exc
    units = await server_units(client)
    done = state.days.setdefault(date.isoformat(), [])
    started = state.started.setdefault(date.isoformat(), [])
    out_dir = state.path.parent / "days" / date.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    tally = Tally()
    graded = 0
    with (
        (out_dir / run.SESSIONS_FILE).open("a", encoding="utf-8") as out,
        (out_dir / run.ERRORS_FILE).open("a", encoding="utf-8") as err,
    ):
        for member in members:
            if member.nickname in started:
                continue
            one = run.RunState()
            try:
                # 서버는 대장에 없는 닉네임도 세션을 열어 준다 — 등록·사전 평가를 먼저 확인한다
                where, _ = await start_assessment(client, member, "pre")
                if where != "finished":
                    raise CohortStepError("등록 또는 사전 평가가 끝나지 않았다(register 먼저)")
                unit = unit_for(units, member, date)
                # 시작을 먼저 적는다 — 도중에 꺼져도 다음 실행이 처음부터 다시 풀지 않는다
                started.append(member.nickname)
                state.save()
                await run.run_round(
                    client,
                    member.persona,
                    member.number,
                    PER_DAY,
                    run.session_bank(unit),
                    one,
                    out,
                    err,
                    unit,
                )
                count = graded_count(one.sessions)
                graded += count
                if count != PER_DAY:
                    raise CohortStepError(f"{unit}: 판정 {count}/{PER_DAY}문항(errors.jsonl)")
            except _STUDENT_ERRORS as exc:
                tally.fail(member, exc)
                if member.nickname in started and graded_count(one.sessions) == 0:
                    # 한 문항도 판정되지 않았으면 다시 돌릴 때 풀게 한다
                    started.remove(member.nickname)
                    state.save()
                continue
            done.append(member.nickname)
            state.save()
    partial = len(started) - len(done)
    for line in tally.failures:
        say(f"COHORT_FAIL {line}")
    code = FAILED if tally.failures or partial else OK
    say(
        f"COHORT_DAY date={date.isoformat()} students_done={len(done)}/{len(members)} "
        f"graded={graded} partial={partial} failed={len(tally.failures)} exit={code}"
    )
    return code


async def run_post(
    client: httpx.AsyncClient, members: Sequence[Member], *, say: Callable[[str], None] = print
) -> int:
    """사후 평가 — 서버 스위치가 꺼져 있으면 서버가 403으로 막고 여기서 실패로 센다."""
    holdout = load_holdout()
    tally = Tally()
    for member in members:
        try:
            where, assessment_id = await start_assessment(client, member, "post")
            if where == "unregistered":
                raise CohortStepError("등록되지 않은 학생이다(register 먼저)")
            if assessment_id is not None:
                await take_assessment(client, member, assessment_id, holdout)
            tally.assessed += 1
        except _STUDENT_ERRORS as exc:
            tally.fail(member, exc)
    for line in tally.failures:
        say(f"COHORT_FAIL {line}")
    code = FAILED if tally.failures else OK
    say(
        f"COHORT_POST post_done={tally.assessed}/{len(members)} "
        f"failed={len(tally.failures)} exit={code}"
    )
    return code


# ---------------------------------------------------------------- 명령줄


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m golden.pilot.ai_cohort")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("register", "day", "post"):
        p = sub.add_parser(name)
        p.add_argument("--base-url", default="", help="서버 주소(기본: 코드 파일·상태 파일의 값)")
        p.add_argument("--state-dir", type=Path, required=True, help="진행 기록 폴더(저장소 밖)")
        if name == "register":
            p.add_argument("--codes", type=Path, required=True, help="ai_cohort.sh codes의 출력")
            p.add_argument("--open-consent", action="store_true", help="동의 페이지를 연다")
            p.add_argument("--wait-minutes", type=float, default=0.0, help="동의를 기다릴 시간")
        if name == "day":
            p.add_argument("--date", type=dt.date.fromisoformat, default=None, help="기본: 오늘")
    return parser


async def _run(args: argparse.Namespace) -> int:
    members = load_cohort()
    state = State.load(check_state_dir(args.state_dir))
    codes: dict[int, Code] = {}
    url = args.base_url or state.base_url
    if args.command == "register":
        codes_url, codes = load_codes(args.codes)
        url = args.base_url or codes_url
    state.base_url = check_base_url(url)
    async with httpx.AsyncClient(base_url=state.base_url, timeout=HTTP_TIMEOUT_S) as client:
        if args.command == "register":
            state.save()  # 하루치는 이 주소를 쓴다
            return await register(
                client,
                members,
                codes,
                state,
                wait_s=args.wait_minutes * 60,
                open_page=webbrowser.open if args.open_consent else None,
            )
        if args.command == "day":
            return await run_day(client, members, state, args.date or _now().date())
        return await run_post(client, members)


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄 입구 — 종료 코드는 머리말 표."""
    args = _parser().parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except (CohortRefusedError, httpx.HTTPError) as exc:
        print(f"COHORT_REFUSED=True — {type(exc).__name__}: {exc}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    raise SystemExit(main())
