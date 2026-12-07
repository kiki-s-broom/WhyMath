"""S65 엔진 플래그 `GOLDEN_ENGINE=core|legacy`(`golden.engine`) — 새 길이 실제로 core를 타는지 동결한다.

무엇을 고정하는가
1. 기본값은 core다(변수 없음 · S66 전환). 모르는 값(빈 문자열·대문자·공백·오타)은 기본값으로 조용히 넘어가지 않고
   `UnknownEngineError` — 요청은 실패(HTTP 500)하고, 앱 시작(lifespan)도 멈춘다.
2. core 엔진 요청은 core 함수를 탄다 — 채점(`core.grade.is_correct`)·튜터 프롬프트
   (`core.tutor.build_user_prompt`)·bkt 섀도(`core.mastery`)의 호출 수를 세고, 옛 함수
   (`golden.grade.is_correct`·`golden.problems.load_problems`·`golden.mastery.update`)는 0회다.
   "둘 다 초록"만으로는 core를 탔다는 증거가 안 된다(e2e 6케이스는 test_golden_path.py).
   legacy는 거꾸로 — 옛 함수만 타고, 튜터에는 키워드 인자를 넘기지 않는다(S64까지와 같은 호출).
3. 두 엔진의 문항 순서·혼합 번갈아·cursor 순환·학생 화면 모양·받는 단원 값이 같다.
4. 튜터에 프롬프트 함수를 넘기면 LLM이 그 프롬프트를 받고, 만들다 실패하면 옛 길처럼 대체 문장이다.

가짜 LLM(GOLDEN_FAKE_LLM=1 · conftest)이 기본이다. 4번만 가짜를 끄고 프로바이더를 바꿔 끼운다
(실제 LLM 호출 0).
"""

from __future__ import annotations

import asyncio
import shutil
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from golden.api import app
from golden.core import grade as core_grade
from golden.core import mastery as core_mastery
from golden.core import tutor as core_tutor
from golden.core.contract import read_problems
from golden.core.loader import DEFAULT_UNITS_DIR, load_all
from golden.problems import Problem
from golden.store import TurnRow

from golden import engine, grade, mastery, problems, store, tutor

client = TestClient(app)

# 세 단원 × 문항 수 3바퀴 + 혼합(순환이 한 바퀴 넘게 도는지 본다)
_SESSION_UNITS = ("linear_fn", "sys_eq", "linear_ineq", "mixed")
_CURSORS = range(0, 95)


# ── 1. 플래그 값 ───────────────────────────────────────────────────────────────


def test_default_is_core(monkeypatch: pytest.MonkeyPatch) -> None:
    # S66 전환(2,160세션 × 두 엔진 차이가 기준 안) — 변수가 없으면 새 길
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    assert engine.DEFAULT_ENGINE == "core"
    assert engine.engine_name() == "core"
    assert isinstance(engine.select(), engine.CoreEngine)
    assert engine.check() == "core"


@pytest.mark.parametrize("value", ["core", "legacy"])
def test_known_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(engine.ENGINE_ENV, value)
    assert engine.engine_name() == value
    assert engine.select().name == value
    assert engine.check() == value


@pytest.mark.parametrize("value", ["", "Core", "LEGACY", " core", "core ", "new", "bkt"])
def test_unknown_value_is_an_error_not_a_silent_legacy(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(engine.ENGINE_ENV, value)
    with pytest.raises(engine.UnknownEngineError):
        engine.engine_name()
    with pytest.raises(ValueError):  # UnknownEngineError는 ValueError다
        engine.select()
    with pytest.raises(engine.UnknownEngineError):
        engine.check()


def test_unknown_value_fails_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """모르는 값이면 그 요청이 실패한다 — 앱 예외(TestClient)로 올라오고, 실서버라면 HTTP 500이다."""
    monkeypatch.setenv(engine.ENGINE_ENV, "bogus")
    with pytest.raises(engine.UnknownEngineError):
        client.post("/golden/session", json={"nickname": "엔진오류"})
    quiet = TestClient(app, raise_server_exceptions=False)
    assert quiet.post("/golden/session", json={"nickname": "엔진오류"}).status_code == 500
    assert quiet.get(f"/golden/next?session_id={uuid.uuid4()}").status_code == 500
    r = quiet.post(
        "/golden/answer",
        json={"session_id": str(uuid.uuid4()), "problem_id": "LF-01", "text": "1"},
    )
    assert r.status_code == 500


def test_unknown_value_stops_app_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    """lifespan이 시작 시 한 번 검사한다 — 첫 요청을 기다리지 않고 멈춘다."""
    monkeypatch.setenv(engine.ENGINE_ENV, "corе")  # 끝 글자가 키릴 문자 — 눈으로는 같아 보인다
    with pytest.raises(engine.UnknownEngineError), TestClient(app):
        pass


def test_core_startup_check_needs_unit_folders(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setenv(engine.ENGINE_ENV, "core")
    monkeypatch.setenv("GOLDEN_UNITS_DIR", str(tmp_path))  # 빈 폴더 — 단원 0개
    with pytest.raises(FileNotFoundError):
        engine.check()


# ── 2. core 요청이 core 함수를 탔는가 ─────────────────────────────────────────


@dataclass
class _Counts:
    """호출 수 — 이름 → 횟수."""

    calls: dict[str, int]


def _wrap(
    monkeypatch: pytest.MonkeyPatch, counts: _Counts, owner: Any, attr: str, key: str
) -> None:
    """`owner.attr`를 감싸 부를 때마다 `counts[key]`를 1 올린다(동작은 그대로)."""
    real: Callable[..., Any] = getattr(owner, attr)
    counts.calls.setdefault(key, 0)

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        counts.calls[key] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, attr, wrapper)


@pytest.fixture
def counts(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Counts]:
    """옛 함수·core 함수의 호출 수를 센다.

    store의 첫 사용 마이그레이션(`ensure_schema` → `migrate_mastery_to_units`)은 옛 문항 파일을 읽는다 —
    엔진과 무관한 1회 스키마 작업이라 세기 전에 먼저 끝내 둔다(S65 범위 밖 · 보고에 적음).
    """
    asyncio.run(store.ensure_schema())
    c = _Counts(calls={})
    _wrap(monkeypatch, c, core_grade, "is_correct", "core.grade")
    _wrap(monkeypatch, c, core_tutor, "build_user_prompt", "core.tutor")
    _wrap(monkeypatch, c, core_mastery, "update", "core.mastery.update")
    _wrap(monkeypatch, c, core_mastery, "initial", "core.mastery.initial")
    _wrap(monkeypatch, c, grade, "is_correct", "old.grade")
    _wrap(monkeypatch, c, problems, "load_problems", "old.load_problems")
    _wrap(monkeypatch, c, mastery, "update", "old.mastery.update")
    _wrap(monkeypatch, c, mastery, "bkt_initial", "old.mastery.bkt_initial")
    yield c


def _ask_spy(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """tutor.ask를 가로채 키워드 인자를 모은다(응답은 진짜 ask 그대로 — 가짜 LLM)."""
    seen: list[dict[str, Any]] = []
    real = tutor.ask

    async def spy(
        problem: Problem, history: list[TurnRow], student_text: str, **kwargs: Any
    ) -> tutor.TutorReply:
        seen.append(kwargs)
        return await real(problem, history, student_text, **kwargs)

    monkeypatch.setattr(tutor, "ask", spy)
    return seen


def _one_problem(unit: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """새 학생이 그 단원 첫 문제를 오답 1회 → 정답으로 푼다. (/next, 오답 응답, 정답 응답)."""
    nickname = f"엔진-{uuid.uuid4().hex[:10]}"  # 새 학생 — bkt 시작값 경로를 탄다
    r = client.post("/golden/session", json={"nickname": nickname, "unit": unit})
    assert r.status_code == 200, r.text
    session_id = r.json()["session_id"]
    shown = client.get(f"/golden/next?session_id={session_id}").json()
    wrong = client.post(
        "/golden/answer",
        json={"session_id": session_id, "problem_id": shown["id"], "text": "모르겠어요"},
    ).json()
    right = client.post(
        "/golden/answer",
        json={"session_id": session_id, "problem_id": shown["id"], "text": shown["_test_answer"]},
    ).json()
    return shown, wrong, right


@pytest.mark.parametrize("flag", ["core", None])
@pytest.mark.parametrize("unit", _SESSION_UNITS)
def test_core_request_uses_core_functions(
    monkeypatch: pytest.MonkeyPatch, counts: _Counts, unit: str, flag: str | None
) -> None:
    # S66: 변수가 없을 때(기본값)도 요청이 실제로 core 함수를 탄다 — 「기본 core」의 집행 증거
    if flag is None:
        monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    else:
        monkeypatch.setenv(engine.ENGINE_ENV, flag)
    seen = _ask_spy(monkeypatch)
    # 혼합 세션의 첫 문제(cursor 0)는 첫 구성 단원 문항이다 — 단원 하나면 그 단원
    first_unit = problems.session_units(unit)[0]
    shown, wrong, right = _one_problem(unit)
    assert shown["unit"] == first_unit
    assert wrong["kind"] == "tutor_turn" and right["kind"] == "graded" and right["correct"] is True

    c = counts.calls
    assert c["core.grade"] >= 2  # 오답 1 + 정답 1
    assert c["core.mastery.initial"] == 1 and c["core.mastery.update"] == 1  # 새 학생 bkt 섀도
    # 옛 길은 한 번도 타지 않았다(문항 공급·채점·bkt 전부)
    assert c["old.grade"] == 0 and c["old.load_problems"] == 0
    assert c["old.mastery.update"] == 0 and c["old.mastery.bkt_initial"] == 0

    # 튜터에는 core 프롬프트 함수가 넘어갔다 — 가짜 LLM이라 튜터는 부르지 않았고, 부르면 core 프롬프트다
    assert len(seen) == 1 and set(seen[0]) == {"prompt_builder"}
    before = c["core.tutor"]
    prompt = seen[0]["prompt_builder"]()
    assert c["core.tutor"] == before + 1
    spec = load_all()[first_unit]
    source = next(p for p in read_problems(spec.root) if p["id"] == shown["id"])
    assert prompt == core_tutor.build_user_prompt(spec, source, [], "모르겠어요")


@pytest.mark.parametrize("unit", ["linear_fn", "sys_eq", "linear_ineq"])
def test_legacy_request_uses_old_functions_only(
    monkeypatch: pytest.MonkeyPatch, counts: _Counts, unit: str
) -> None:
    monkeypatch.setenv(engine.ENGINE_ENV, "legacy")  # S66 뒤 옛 길은 명시해야 탄다
    seen = _ask_spy(monkeypatch)
    _, wrong, right = _one_problem(unit)
    assert wrong["kind"] == "tutor_turn" and right["correct"] is True
    c = counts.calls
    assert c["old.grade"] >= 2 and c["old.load_problems"] >= 1
    assert c["old.mastery.update"] == 1 and c["old.mastery.bkt_initial"] == 1
    assert c["core.grade"] == 0 and c["core.tutor"] == 0
    assert c["core.mastery.update"] == 0 and c["core.mastery.initial"] == 0
    assert seen == [{}]  # 튜터는 S64까지와 같은 인자(키워드 없음)로 불렸다


# ── 3. 두 엔진의 문항 공급이 같은 모양이다 ─────────────────────────────────────


@pytest.mark.parametrize("session_unit", _SESSION_UNITS)
def test_pick_order_and_view_match_legacy(
    monkeypatch: pytest.MonkeyPatch, session_unit: str
) -> None:
    monkeypatch.setenv("GOLDEN_TEST_MODE", "1")
    old, new = engine.LegacyEngine(), engine.CoreEngine()
    for cursor in _CURSORS:
        a, pa, ta = old.pick(session_unit, cursor)
        b, pb, tb = new.pick(session_unit, cursor)
        assert (a.problem["id"], a.unit, pa, ta) == (b.problem["id"], b.unit, pb, tb), cursor
        view_a = problems.public_view(a.problem, index=pa + 1, total=ta)
        view_b = problems.public_view(b.problem, index=pb + 1, total=tb)
        assert view_a == view_b
        assert a.problem["answer_kind"] == b.problem["answer_kind"]
        # 같은 문항을 찾으면 같은 문항이다 · 다른 단원 문항은 이 세션에 없다
        found = new.find(session_unit, a.problem["id"])
        assert found is not None and found.problem["id"] == a.problem["id"]
        assert new.is_correct(found, a.problem["answer"])
    assert new.find(session_unit, "XX-99") is None


def test_core_problem_unit_field_matches_its_folder() -> None:
    """core 문항의 옛 모양(`legacy_view` — api가 `_t2_match`·저장에 넘기는 것)의 단원 = 단원 폴더 이름.

    core 엔진도 T2 오개념 매칭(`golden/eval/misconception.py`의 `unit_of(problem)`)과 단원 혼동이
    문항의 `unit` 칸으로 단원을 정한다(칸이 없으면 기본 단원 — 일차함수 문항은 칸이 없다).
    이 칸을 지우면 연립·부등식 문항이 조용히 일차함수 오개념 표로 매칭된다. S62가 S65로 넘긴
    「문항 `unit` 칸 제거」는 하지 않고 S68(옛 길 삭제 · T2 core 이전)로 미뤘다 — 이 테스트가 동결한다.
    """
    specs = load_all()
    assert set(specs) >= {"linear_fn", "sys_eq", "linear_ineq"}
    for folder, spec in specs.items():
        sources = read_problems(spec.root)
        assert sources, folder
        for source in sources:
            assert problems.unit_of(engine.legacy_view(source)) == folder, (folder, source["id"])


@pytest.mark.parametrize("session_unit", _SESSION_UNITS)
def test_core_picked_items_carry_their_folder_unit(session_unit: str) -> None:
    """core 엔진이 실제로 내는 문항(혼합 포함 · 모든 문항을 한 바퀴)의 `unit_of` = 나온 단원 폴더 이름."""
    new = engine.CoreEngine()
    specs = load_all()
    members = problems.session_units(session_unit)
    want = {(u, str(p["id"])) for u in members for p in read_problems(specs[u].root)}
    seen: set[tuple[str, str]] = set()
    longest = max(len(read_problems(specs[u].root)) for u in members)
    for cursor in range(len(members) * longest):
        item = new.pick(session_unit, cursor)[0]
        assert item.spec is not None and item.spec.root.name == item.unit
        assert problems.unit_of(item.problem) == item.unit, (cursor, item.problem["id"])
        found = new.find(session_unit, item.problem["id"])
        assert found is not None and problems.unit_of(found.problem) == item.unit
        seen.add((item.unit, item.problem["id"]))
    assert seen == want  # 모든 단원·모든 문항을 덮었다


def test_find_other_unit_problem_is_none() -> None:
    new = engine.CoreEngine()
    assert new.find("linear_fn", "SE-01") is None and new.find("sys_eq", "LF-01") is None
    assert new.find("mixed", "SE-01") is not None


@pytest.mark.parametrize(
    "units_env", [None, "linear_fn", "linear_fn,sys_eq,linear_ineq", "sys_eq, bogus", "nope"]
)
def test_known_session_units_match_legacy(
    monkeypatch: pytest.MonkeyPatch, units_env: str | None
) -> None:
    if units_env is None:
        monkeypatch.delenv(problems.UNITS_ENV, raising=False)
    else:
        monkeypatch.setenv(problems.UNITS_ENV, units_env)
    core = engine.CoreEngine().known_session_units()
    legacy = engine.LegacyEngine().known_session_units()
    assert set(core) == set(legacy) and len(core) == len(legacy)
    if units_env is not None:
        # 목록을 주면 순서도 그 목록 그대로다. 주지 않으면 core는 폴더 이름 순(`load_all`), 옛 길은
        # 옛 표 순이라 순서만 다르다 — api는 들어 있는지만 본다(`body.unit not in …`).
        assert core == legacy


def test_core_known_units_come_from_unit_folders(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """core가 받는 단원은 `load_all()`이 찾은 폴더다 — 폴더가 하나면 그 하나뿐이고 혼합도 받지 않는다."""
    shutil.copytree(DEFAULT_UNITS_DIR / "sys_eq", tmp_path / "sys_eq")
    monkeypatch.setenv("GOLDEN_UNITS_DIR", str(tmp_path))
    monkeypatch.delenv(problems.UNITS_ENV, raising=False)
    assert engine.CoreEngine().known_session_units() == ("sys_eq",)


@pytest.mark.parametrize("unit", ["linear_fn", "sys_eq", "linear_ineq"])
def test_bkt_values_match_legacy(unit: str) -> None:
    old, new = engine.LegacyEngine(), engine.CoreEngine()
    assert new.bkt_initial(unit) == old.bkt_initial(unit)
    for prior in (0.0, 0.2, 0.55, 0.99):
        for correct in (True, False):
            assert new.bkt_update(prior, correct, unit) == old.bkt_update(prior, correct, unit)


def test_legacy_item_into_core_engine_is_an_error() -> None:
    item = engine.LegacyEngine().pick("linear_fn", 0)[0]
    with pytest.raises(ValueError):
        engine.CoreEngine().is_correct(item, "1")


# ── 4. 튜터 프롬프트 함수(가짜 LLM 끔 · 프로바이더 바꿔 끼움 — 실제 호출 0) ────────────


@dataclass
class _Result:
    text: str


class _StubProvider:
    """받은 사용자 프롬프트를 모으고 고정 문장을 돌려주는 가짜 프로바이더."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate(self, prompt: str, system: str, decision: object) -> _Result:
        self.prompts.append(prompt)
        return _Result("어디까지 해 봤는지 말해 줄래요?")


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> _StubProvider:
    provider = _StubProvider()
    monkeypatch.delenv("GOLDEN_FAKE_LLM", raising=False)
    monkeypatch.setattr(tutor, "build_cloud_provider", lambda: provider)
    monkeypatch.setattr(tutor, "guard_cloud_jurisdiction", lambda *_: None)
    return provider


def _first(unit: str) -> Problem:
    return problems.load_problems(unit)[0]


def test_ask_without_builder_sends_old_prompt(stub: _StubProvider) -> None:
    problem = _first("linear_fn")
    reply = asyncio.run(tutor.ask(problem, [], "모르겠어요"))
    assert not reply.degraded
    assert stub.prompts == [tutor.build_user_prompt(problem, [], "모르겠어요")]


def test_ask_with_builder_sends_builder_prompt(stub: _StubProvider) -> None:
    problem = _first("sys_eq")
    reply = asyncio.run(
        tutor.ask(problem, [], "모르겠어요", prompt_builder=lambda: "core 프롬프트")
    )
    assert not reply.degraded
    assert stub.prompts == ["core 프롬프트"]


def test_core_builder_prompt_equals_old_prompt(stub: _StubProvider) -> None:
    """core 엔진 프롬프트 함수가 만드는 글 = 옛 build_user_prompt(S64 동치 · 대화 3턴 포함)."""
    history = [
        TurnRow(turn_no=n, student_text=f"학생{n}", tutor_text=f"튜터{n}", kind="tutor_turn")
        for n in (1, 2)
    ]
    new = engine.CoreEngine()
    for unit in ("linear_fn", "sys_eq", "linear_ineq"):
        item = new.pick(unit, 0)[0]
        builder = new.prompt_builder(item, history, "음")
        assert builder is not None
        old_problem = engine.LegacyEngine().pick(unit, 0)[0].problem
        assert builder() == tutor.build_user_prompt(old_problem, history, "음")


def test_builder_failure_degrades_like_old_path(
    stub: _StubProvider, caplog: pytest.LogCaptureFixture
) -> None:
    def broken() -> str:
        raise ValueError("용어 파일이 비었다")

    problem = _first("linear_fn")
    reply = asyncio.run(tutor.ask(problem, [], "모르겠어요", prompt_builder=broken))
    assert reply.degraded and reply.message == tutor.FAKE_PREFIX + problem["hint1"]
    assert stub.prompts == []
    assert "ValueError" in caplog.text  # 침묵 실패 금지 — 예외 타입명이 남는다
