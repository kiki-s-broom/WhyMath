"""골든 엔진(`golden.engine`) — S65 플래그 `GOLDEN_ENGINE` → S66 기본 core → S68 옛 길·플래그 삭제.

무엇을 고정하는가
1. 엔진은 core 하나다. 지운 플래그 `GOLDEN_ENGINE`이 **어떤 값으로든**(legacy·core·빈 문자열·오타)
   설정돼 있으면 `RemovedEngineFlagError`(ValueError) — 요청은 실패(HTTP 500)하고, 앱 시작(lifespan)도
   멈춘다(S68 결정 · `golden/DECISIONS_AUTO.md`).
2. 요청은 core 함수를 탄다 — 채점(`core.grade.is_correct`)·튜터 프롬프트(`core.tutor.build_user_prompt`)·
   bkt 섀도(`core.mastery`)의 호출 수를 센다(e2e 6케이스는 test_golden_path.py).
3. 문항 순서·혼합 번갈아·cursor 순환·받는 단원 값·bkt 값이 S68 직전 옛 길과 같다 — 옛 길을 지웠으므로
   지우기 직전에 뜬 스냅숏 `characterization/engine_legacy.json`·`tutor_prompt_legacy.json`과 견준다.
4. 튜터에 프롬프트 함수를 넘기면 LLM이 그 프롬프트를 받고, 만들다 실패하면 대체 문장이다.

S68에서 지운 테스트: 옛 길 요청이 옛 함수만 타는지(`test_legacy_request_uses_old_functions_only`) ·
옛 길 문항을 core 엔진에 넣으면 오류인지(`test_legacy_item_into_core_engine_is_an_error`) — 둘 다 지운
`LegacyEngine` 자체를 겨눴다. 후자는 「다른 단원 `UnitSpec`이 붙은 문항은 오류」로 바꿔 남겼다.

가짜 LLM(GOLDEN_FAKE_LLM=1 · conftest)이 기본이다. 4번만 가짜를 끄고 프로바이더를 바꿔 끼운다
(실제 LLM 호출 0).
"""

from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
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

from golden import engine, problems, store, tutor

client = TestClient(app)

_CHAR = Path(__file__).parent / "characterization"
# S68 직전 옛 길 출력 스냅숏 — pick·받는 단원·bkt(엔진) · 튜터 프롬프트
_ENGINE_SNAPSHOT = json.loads((_CHAR / "engine_legacy.json").read_text(encoding="utf-8"))
_TUTOR_SNAPSHOT = json.loads((_CHAR / "tutor_prompt_legacy.json").read_text(encoding="utf-8"))

# 세 단원 × 문항 수 3바퀴 + 혼합(순환이 한 바퀴 넘게 도는지 본다)
_SESSION_UNITS = ("linear_fn", "sys_eq", "linear_ineq", "mixed")
_CURSORS = range(0, 95)


# ── 1. 지운 플래그 ─────────────────────────────────────────────────────────────


def test_default_is_core(monkeypatch: pytest.MonkeyPatch) -> None:
    # 변수가 없으면(정상) core 엔진 하나
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    assert isinstance(engine.select(), engine.CoreEngine)
    assert engine.check() == engine.ENGINE_CORE == "core"


@pytest.mark.parametrize("value", ["legacy", "core", "", "Core", " core", "new", "corе"])
def test_removed_flag_with_any_value_is_an_error(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    # S68: `legacy`는 물론 `core`·빈 값도 — 없어진 설정을 조용히 받아 주지 않는다
    monkeypatch.setenv(engine.ENGINE_ENV, value)
    with pytest.raises(engine.RemovedEngineFlagError, match="S68"):
        engine.select()
    with pytest.raises(ValueError):  # RemovedEngineFlagError는 ValueError다
        engine.reject_removed_flag()
    with pytest.raises(engine.RemovedEngineFlagError):
        engine.check()


def test_removed_flag_checks_the_given_environ_not_the_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    engine.reject_removed_flag({})  # 없음 → 통과
    with pytest.raises(engine.RemovedEngineFlagError):
        engine.reject_removed_flag({engine.ENGINE_ENV: "legacy"})
    assert isinstance(engine.select({}), engine.CoreEngine)


def test_removed_flag_fails_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """플래그가 있으면 그 요청이 실패한다 — 앱 예외(TestClient)로 올라오고, 실서버라면 HTTP 500이다."""
    monkeypatch.setenv(engine.ENGINE_ENV, "legacy")
    with pytest.raises(engine.RemovedEngineFlagError):
        client.post("/golden/session", json={"nickname": "엔진오류"})
    quiet = TestClient(app, raise_server_exceptions=False)
    assert quiet.post("/golden/session", json={"nickname": "엔진오류"}).status_code == 500
    assert quiet.get(f"/golden/next?session_id={uuid.uuid4()}").status_code == 500
    r = quiet.post(
        "/golden/answer",
        json={"session_id": str(uuid.uuid4()), "problem_id": "LF-01", "text": "1"},
    )
    assert r.status_code == 500


def test_removed_flag_stops_app_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    """lifespan이 시작 시 한 번 검사한다 — 첫 요청을 기다리지 않고 멈춘다."""
    monkeypatch.setenv(engine.ENGINE_ENV, "legacy")
    with pytest.raises(engine.RemovedEngineFlagError), TestClient(app):
        pass


def test_core_startup_check_needs_unit_folders(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    monkeypatch.setenv("GOLDEN_UNITS_DIR", str(tmp_path))  # 빈 폴더 — 단원 0개
    with pytest.raises(FileNotFoundError):
        engine.check()


def test_old_engine_names_are_gone() -> None:
    # 옛 길의 이름이 남아 있으면 「옛 분기 삭제」가 거짓이다
    for name in ("LegacyEngine", "ENGINE_LEGACY", "ENGINE_NAMES", "DEFAULT_ENGINE", "legacy_view"):
        assert not hasattr(engine, name), name


# ── 2. 요청이 core 함수를 탔는가 ──────────────────────────────────────────────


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
    """core 함수의 호출 수를 센다(store 첫 사용 마이그레이션은 세기 전에 먼저 끝내 둔다)."""
    asyncio.run(store.ensure_schema())
    c = _Counts(calls={})
    _wrap(monkeypatch, c, core_grade, "is_correct", "core.grade")
    _wrap(monkeypatch, c, core_tutor, "build_user_prompt", "core.tutor")
    _wrap(monkeypatch, c, core_mastery, "update", "core.mastery.update")
    _wrap(monkeypatch, c, core_mastery, "initial", "core.mastery.initial")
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


@pytest.mark.parametrize("unit", _SESSION_UNITS)
def test_request_uses_core_functions(
    monkeypatch: pytest.MonkeyPatch, counts: _Counts, unit: str
) -> None:
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    seen = _ask_spy(monkeypatch)
    # 혼합 세션의 첫 문제(cursor 0)는 첫 구성 단원 문항이다 — 단원 하나면 그 단원
    first_unit = problems.session_units(unit)[0]
    shown, wrong, right = _one_problem(unit)
    assert shown["unit"] == first_unit
    assert wrong["kind"] == "tutor_turn" and right["kind"] == "graded" and right["correct"] is True

    c = counts.calls
    assert c["core.grade"] >= 2  # 오답 1 + 정답 1
    assert c["core.mastery.initial"] == 1 and c["core.mastery.update"] == 1  # 새 학생 bkt 섀도

    # 튜터에는 core 프롬프트 함수가 넘어갔다 — 가짜 LLM이라 튜터는 부르지 않았고, 부르면 core 프롬프트다
    assert len(seen) == 1 and set(seen[0]) == {"prompt_builder"}
    before = c["core.tutor"]
    prompt = seen[0]["prompt_builder"]()
    assert c["core.tutor"] == before + 1
    spec = load_all()[first_unit]
    source = next(p for p in read_problems(spec.root) if p["id"] == shown["id"])
    assert prompt == core_tutor.build_user_prompt(spec, source, [], "모르겠어요")


# ── 3. 문항 공급·받는 단원·bkt가 S68 직전 옛 길과 같다(스냅숏) ───────────────────


@pytest.mark.parametrize("session_unit", _SESSION_UNITS)
def test_pick_order_matches_legacy_snapshot(
    monkeypatch: pytest.MonkeyPatch, session_unit: str
) -> None:
    monkeypatch.setenv("GOLDEN_TEST_MODE", "1")
    frozen = _ENGINE_SNAPSHOT["pick_cursor_0_94"][session_unit]
    assert len(frozen) == len(_CURSORS)
    new = engine.CoreEngine()
    members = problems.session_units(session_unit)
    for cursor in _CURSORS:
        b, pb, tb = new.pick(session_unit, cursor)
        if len(members) == 1:
            # S77: 스냅숏은 옛 30문항 은행에서 떴다(문항 수 = 스냅숏 4번째 칸). 은행이 60문항으로 자란
            # 단원은 커서 30 이상에서 새 문항(31~)이 나오므로 행을 그대로 견줄 수 없다. 대신 ①스냅숏이
            # 「커서 % 옛 문항 수 자리의 옛 문항」 규칙 그대로임을 확인하고 ②지금 엔진이 같은 규칙을
            # 지금 은행 크기로 따르는지 본다 ③은행이 그대로인 단원(일차함수)은 행 전체가 스냅숏과 같다
            ids = [p["id"] for p in read_problems(load_all()[session_unit].root)]
            old_n, now_n = frozen[0][3], len(ids)
            assert old_n <= now_n
            assert frozen[cursor] == [ids[cursor % old_n], session_unit, cursor % old_n, old_n]
            assert [b.problem["id"], b.unit, pb, tb] == [
                ids[cursor % now_n],
                session_unit,
                cursor % now_n,
                now_n,
            ], cursor
            if cursor < old_n:
                assert [b.problem["id"], b.unit, pb] == frozen[cursor][:3], cursor
            if old_n == now_n:
                assert [b.problem["id"], b.unit, pb, tb] == frozen[cursor], cursor
        else:
            # S64R(DESIGN 3절): 혼합 구성원이 단원 폴더 전부(폴더 이름 순)가 되어 옛 표 순서 스냅숏과
            # 갈린다 — 규칙(커서 % N 단원 · 커서 // N 위치)을 단원 하나짜리 pick(위에서 스냅숏 대조)로 맞춘다
            one, p1, t1 = new.pick(members[cursor % len(members)], cursor // len(members))
            assert [b.problem["id"], b.unit, pb, tb] == [one.problem["id"], one.unit, p1, t1]
        view = problems.public_view(b.problem, index=pb + 1, total=tb)
        assert (view["id"], view["index"], view["total"]) == (b.problem["id"], pb + 1, tb)
        # 같은 문항을 찾으면 같은 문항이다 · 다른 단원 문항은 이 세션에 없다
        found = new.find(session_unit, b.problem["id"])
        assert found is not None and found.problem["id"] == b.problem["id"]
        assert new.is_correct(found, b.problem["answer"])
    assert new.find(session_unit, "XX-99") is None


def test_core_problem_unit_field_matches_its_folder() -> None:
    """core 문항의 옛 모양(`problems.as_problem` — api가 `_t2_match`·저장에 넘기는 것)의 단원 = 폴더 이름.

    T2 오개념 매칭(`golden/eval/misconception.py`의 `unit_of(problem)`)·단원 혼동·서버 채점 한 줄
    (`problems.is_correct`)이 문항의 `unit` 칸으로 단원을 정한다(칸이 없으면 기본 단원 — 일차함수 문항은
    칸이 없다). 이 칸을 지우면 연립·부등식 문항이 조용히 일차함수 표로 간다. S62가 넘긴 「문항 `unit` 칸
    제거」는 S68에서도 하지 않았다(T2 매칭표가 core로 옮겨 가지 않았다 · `golden/LATER.md`) — 이 테스트가
    동결한다.
    """
    specs = load_all()
    assert set(specs) >= {"linear_fn", "sys_eq", "linear_ineq"}
    for folder, spec in specs.items():
        sources = read_problems(spec.root)
        assert sources, folder
        for source in sources:
            assert problems.unit_of(problems.as_problem(source)) == folder, (folder, source["id"])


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
        assert item.spec.root.name == item.unit
        assert problems.unit_of(item.problem) == item.unit, (cursor, item.problem["id"])
        found = new.find(session_unit, item.problem["id"])
        assert found is not None and problems.unit_of(found.problem) == item.unit
        seen.add((item.unit, item.problem["id"]))
    assert seen == want  # 모든 단원·모든 문항을 덮었다


def test_find_other_unit_problem_is_none() -> None:
    new = engine.CoreEngine()
    assert new.find("linear_fn", "SE-01") is None and new.find("sys_eq", "LF-01") is None
    assert new.find("mixed", "SE-01") is not None


# GOLDEN_UNITS 값 → 옛 길이 받던 세션 단원(S67까지 `LegacyEngine`과 견주던 값 · 목록을 주면 그 순서)
_KNOWN_WITH_ENV = {
    "linear_fn": ("linear_fn",),
    "linear_fn,sys_eq,linear_ineq": ("linear_fn", "sys_eq", "linear_ineq", "mixed"),
    "sys_eq, bogus": ("sys_eq",),
    "nope": (),
}


@pytest.mark.parametrize("units_env", [None, *_KNOWN_WITH_ENV])
def test_known_session_units_match_legacy(
    monkeypatch: pytest.MonkeyPatch, units_env: str | None
) -> None:
    if units_env is None:
        monkeypatch.delenv(problems.UNITS_ENV, raising=False)
    else:
        monkeypatch.setenv(problems.UNITS_ENV, units_env)
    core = engine.CoreEngine().known_session_units()
    if units_env is None:
        # 주지 않으면 core는 폴더 이름 순(`load_all`), 옛 길은 옛 표 순이라 순서만 달랐다(S65부터) —
        # api는 들어 있는지만 본다(`body.unit not in …`)
        legacy = _ENGINE_SNAPSHOT["known_session_units"]
        # S73: 스냅숏 뒤에 생긴 단원 폴더만 더해진다
        assert set(legacy) <= set(core) and set(core) - set(legacy) <= set(load_all())
    else:
        assert core == _KNOWN_WITH_ENV[units_env]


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
    frozen = _ENGINE_SNAPSHOT["bkt"][unit]
    new = engine.CoreEngine()
    assert new.bkt_initial() == frozen["params"]["p_init"]
    value = new.bkt_initial()
    got = []
    for seen in (True, False, True, True, False, False, True):  # 스냅숏 열 이름 TFTTFFT
        value = new.bkt_update(value, seen)
        got.append(value)
    assert got == frozen["sequence_TFTTFFT"]


def test_item_with_another_units_spec_is_an_error() -> None:
    # 문항과 다른 단원의 UnitSpec(답 유형이 그 단원 것이 아님)이 붙으면 조용히 오답이 아니라 오류다
    item = engine.CoreEngine().pick("linear_fn", 0)[0]
    wrong_spec = replace(item, spec=load_all()["sys_eq"])
    with pytest.raises(ValueError):
        engine.CoreEngine().is_correct(wrong_spec, "1")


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


def test_ask_without_builder_sends_core_prompt(stub: _StubProvider) -> None:
    # 프롬프트 함수가 없으면 문항 단원의 core 프롬프트(`tutor.build_user_prompt` · S68)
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
    """core 엔진 프롬프트 함수가 만드는 글 = S68 직전 옛 build_user_prompt(스냅숏 · 대화 2턴)."""
    history = [
        TurnRow(i + 1, f"학생 입력 {i + 1}", f"튜터 되묻기 {i + 1}", "tutor") for i in range(2)
    ]
    text = _TUTOR_SNAPSHOT["student_text"]
    new = engine.CoreEngine()
    for unit in ("linear_fn", "sys_eq", "linear_ineq"):
        item = new.pick(unit, 0)[0]
        builder = new.prompt_builder(item, history, text)
        frozen = _TUTOR_SNAPSHOT["units"][unit]["prompts"][item.problem["id"]][2]
        assert builder() == frozen
        assert tutor.build_user_prompt(item.problem, history, text) == frozen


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
