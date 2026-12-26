"""AI 코호트 드라이버(S85) — 가짜 모드로 전 흐름을 밟는다(초대 → 차단 → 동의 → 등록 → 평가 → 하루 5문항 → 사후).

서버는 진짜 골든 API(ASGI)와 테스트 DB, 메일은 가짜 수신기(`conftest.sink`), 발화는 고정 대본이다.
실제 VM 등록은 S84 판정 go 뒤 런북(`golden/reports_phase4/S85/런북.md`)이 한다.
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from golden.core import grade as core_grade
from golden.core.loader import load_all
from golden.db import get_engine
from ollama import ResponseError as OllamaResponseError
from sqlalchemy import text

from golden import store
from golden.pilot import ai_cohort as ac
from golden.pilot import consent
from golden.sim import run, student

ADMIN = "test-admin-token"  # conftest의 관리 토큰
MONDAY = dt.date(2027, 1, 4)


@pytest.fixture
def server(pilot_env: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """빈 파일럿 표 + 고정한 오늘(생년월 구분이 시간이 지나도 바뀌지 않게). 메일 수신기를 돌려준다."""
    monkeypatch.setattr(consent, "today", lambda: MONDAY)

    async def clean() -> None:
        await store.ensure_schema()
        async with get_engine().begin() as conn:
            await conn.execute(text("TRUNCATE golden.assessment_result"))

    asyncio.run(clean())
    return pilot_env


def _client() -> httpx.AsyncClient:
    from golden.api import app

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://golden", timeout=30)


async def _invite(client: httpx.AsyncClient, sink: Any, count: int) -> dict[int, ac.Code]:
    """초대 `count`건 — 참여 코드는 응답에서, 동의 링크는 보호자 메일에서 꺼낸다."""
    codes = {}
    for no in range(1, count + 1):
        response = await client.post(
            "/pilot/invite",
            json={"guardian_email": f"kiki+s85-{no:02d}@example.com", "cohort": "ai"},
            headers={"X-Pilot-Admin-Token": ADMIN},
        )
        body = sink.messages[-1].get_content()
        link = re.search(r"https://\S+/pilot/consent/\S+", body)
        assert link is not None
        codes[no] = ac.Code(response.json()["student_code"], False, link.group(0))
    return codes


async def _agree(client: httpx.AsyncClient, code: ac.Code) -> None:
    """보호자 역 — 동의 페이지에서 두 칸을 체크하고 낸다."""
    path = "/pilot/consent/" + code.consent_link.rsplit("/", 1)[1]
    response = await client.post(path, content="privacy=yes&participate=yes")
    assert response.status_code == 200


async def _query(sql: str) -> list[tuple[Any, ...]]:
    async with get_engine().connect() as conn:
        return [tuple(r) for r in (await conn.execute(text(sql))).all()]


def _state(tmp_path: Path) -> ac.State:
    return ac.State(tmp_path / ac.STATE_FILE, "http://golden")


# ---------------------------------------------------------------- 전 흐름


def test_full_cohort_flow(server: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    members = ac.load_cohort()
    said: list[str] = []

    async def flow() -> None:
        async with _client() as client:
            codes = await _invite(client, server, 20)
            state = _state(tmp_path)

            async def register() -> int:
                return await ac.register(
                    client, members, codes, state, wait_s=0, open_page=None, say=said.append
                )

            # ① 동의 전: 만 14세 이상 15명만 등록·평가까지, 5명은 막힌다
            assert await register() == ac.WAITING
            assert "registered=15/20 pre_done=15/20 blocked_before_consent=5/5" in said[-1]
            young = {m.nickname for m in members if m.under14}
            assert set(state.blocked) == young
            assert await _query("select count(*) from golden.pilot_student") == [(15,)]
            # ② 동의 뒤 다시 돌리면 이어서 20명
            for m in members:
                if m.under14:
                    await _agree(client, codes[m.no])
            assert await register() == ac.OK
            assert "registered=20/20 pre_done=20/20 blocked_before_consent=5/5" in said[-1]
            # ③ 세 번째는 아무것도 새로 만들지 않는다
            assert await register() == ac.OK
            assert await _query(
                "select count(*), count(*) filter (where finished_at is not null)"
                " from golden.assessment_result"
            ) == [(20, 20)]
            assert await _query(
                "select nickname, birth_ym, cohort from golden.pilot_student order by nickname"
            ) == sorted((m.nickname, m.birth_ym, "ai") for m in members)
            # ④ 평가 점수는 페르소나 규칙이 정한 설계값이다
            scores = await _query(
                "select substr(s.nickname, 5, 2) as p, min(a.score), max(a.score)"
                " from golden.assessment_result a join golden.pilot_student s using (student_id)"
                " group by 1 order by 1"
            )
            assert scores == [("P2", 0, 0), ("P3", 0, 0), ("P4", 10, 10), ("P5", 10, 10)]

            # ⑤ 하루치 — 20명 × 5문항, 다시 돌리면 0문항
            day = await ac.run_day(client, members, state, MONDAY, say=said.append)
            assert day == ac.OK, said
            assert "students_done=20/20 graded=100 partial=0 failed=0" in said[-1]
            again = await ac.run_day(
                client, members, ac.State.load(tmp_path), MONDAY, say=said.append
            )
            assert again == ac.OK and "graded=0" in said[-1]
            lines = (tmp_path / "days" / "2027-01-04" / run.SESSIONS_FILE).read_text("utf-8")
            assert len(lines.splitlines()) == 100
            # 세션은 단원의 첫 5문항을 차례로 낸다(`playable`이 보는 자리와 같다)
            ids = [json.loads(line)["problem_id"] for line in lines.splitlines()]
            firsts = {tuple(list(run.session_bank(u))[: ac.PER_DAY]) for u in load_all()}
            assert {tuple(ids[i : i + 5]) for i in range(0, 100, 5)} <= firsts

            # ⑥ 사후 평가 — 스위치가 꺼져 있으면 실패로 드러나고, 켜면 20명
            assert await ac.run_post(client, members, say=said.append) == ac.FAILED
            assert "post_done=0/20" in said[-1]
            monkeypatch.setenv("PILOT_POST_TEST_OPEN", "1")
            assert await ac.run_post(client, members, say=said.append) == ac.OK
            assert await ac.run_post(client, members, say=said.append) == ac.OK
            assert "post_done=20/20" in said[-1]
            # 화면에 낸 글에는 참여 코드·동의 링크가 없다
            shown = "\n".join(said)
            assert not any(c.code in shown or c.consent_link in shown for c in codes.values())

    asyncio.run(flow())


def _small(*nos: int) -> list[ac.Member]:
    return [m for m in ac.load_cohort() if m.no in nos]


def test_waits_for_consent_and_opens_each_page_once(
    server: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """기다리는 동안 보호자가 누르면 그 실행 안에서 끝난다. 드라이버는 페이지를 열기만 한다."""
    monkeypatch.setattr(ac, "POLL_S", 0.05)
    opened: list[str] = []

    async def flow() -> int:
        async with _client() as client:
            codes = await _invite(client, server, 20)
            tasks = []

            def open_page(link: str) -> None:
                opened.append(link)
                code = next(c for c in codes.values() if c.consent_link == link)
                tasks.append(asyncio.create_task(_agree(client, code)))

            return await ac.register(
                client, _small(1, 16, 17), codes, _state(tmp_path), wait_s=30, open_page=open_page
            )

    assert asyncio.run(flow()) == ac.OK
    assert len(opened) == len(set(opened)) == 2


def _register_small(
    server: Any,
    tmp_path: Path,
    members: list[ac.Member],
    edit: Callable[[dict[int, ac.Code]], None],
) -> tuple[int, list[str]]:
    said: list[str] = []

    async def flow() -> int:
        async with _client() as client:
            codes = await _invite(client, server, 20)
            edit(codes)
            return await ac.register(
                client, members, codes, _state(tmp_path), wait_s=0, open_page=None, say=said.append
            )

    return asyncio.run(flow()), said


def test_register_fails_when_server_does_not_block_minors(
    server: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """서버의 동의 확인이 사라지면 드라이버가 실패로 알린다(차단을 잰다는 주장의 반례)."""
    monkeypatch.setattr(consent, "GUARDIAN_AGE", 0)
    member = dataclasses.replace(_small(16)[0], under14=True)
    code, said = _register_small(server, tmp_path, [member], lambda codes: None)
    assert code == ac.FAILED and "나이 구분이" in said[0]

    monkeypatch.setattr(consent, "GUARDIAN_AGE", 14)

    async def no_block(client: Any, member: Any, code: Any) -> bool:
        return True

    monkeypatch.setattr(ac, "onboard", no_block)
    code, said = _register_small(server, tmp_path, _small(17), lambda codes: None)
    assert code == ac.FAILED and "막히지 않고 등록됐다" in said[0]


@pytest.mark.parametrize("why", ["no_block", "agreed_early"])
def test_unmeasured_block_stays_failed_on_rerun(
    server: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """차단을 재지 못한 채 등록된 학생이 있으면, 다시 돌려도 성공으로 바뀌지 않는다."""
    if why == "no_block":  # 서버가 동의를 보지 않는다
        monkeypatch.setattr(consent, "GUARDIAN_AGE", 0)
    codes_seen: list[tuple[int, str]] = []

    async def flow() -> None:
        async with _client() as client:
            codes = await _invite(client, server, 20)
            if why == "agreed_early":  # 드라이버보다 먼저 메일의 링크를 눌렀다
                await _agree(client, codes[17])
                codes[17] = dataclasses.replace(codes[17], consented=True)
            for _ in range(2):
                said: list[str] = []
                code = await ac.register(
                    client,
                    _small(17),
                    codes,
                    ac.State.load(tmp_path),
                    wait_s=0,
                    open_page=None,
                    say=said.append,
                )
                codes_seen.append((code, said[-1]))

    asyncio.run(flow())
    assert [c for c, _ in codes_seen] == [ac.FAILED, ac.FAILED]
    assert "blocked_before_consent=0/1" in codes_seen[1][1]


def test_one_failure_does_not_stop_the_others(server: Any, tmp_path: Path) -> None:
    def edit(codes: dict[int, ac.Code]) -> None:
        codes[1] = ac.Code("no-such-code", False, "")
        del codes[2]

    code, said = _register_small(server, tmp_path, _small(1, 2, 3), edit)
    assert code == ac.FAILED
    assert "HTTP 404" in said[0] and "초대가 없다" in said[1]
    assert "registered=1/3 pre_done=1/3" in said[-1] and "failed=2" in said[-1]
    assert "no-such-code" not in "\n".join(said)


def test_day_refuses_unregistered_students(server: Any, tmp_path: Path) -> None:
    """대장에 없는 닉네임도 서버는 세션을 열어 준다 — 드라이버가 먼저 막는다."""
    said: list[str] = []

    async def flow() -> int:
        async with _client() as client:
            return await ac.run_day(client, _small(1), _state(tmp_path), MONDAY, say=said.append)

    before = asyncio.run(_query("select count(*) from golden.sessions"))
    assert asyncio.run(flow()) == ac.FAILED
    assert "register 먼저" in said[0]
    assert asyncio.run(_query("select count(*) from golden.sessions")) == before


def test_interrupted_day_is_not_solved_twice(
    server: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """풀다가 끊긴 학생은 그날 다시 풀지 않는다. 한 문항도 못 푼 학생은 다시 푼다."""
    members = _small(1, 2)
    real = run.pick_injection
    said: list[str] = []
    broken = {"on": True}

    def flaky(problem: Any, persona: str, round_no: int) -> Any:
        order = list(run.session_bank(ac.unit_for(units, who[persona, round_no], MONDAY)))
        if broken["on"] and problem["id"] == order[stop[persona, round_no]]:
            if stop[persona, round_no] == 0:
                raise OllamaResponseError("시험용 모델 오류")  # 러너가 잡지 않고 올라온다
            raise student.StudentSimError("시험용 끊김")
        return real(problem, persona, round_no)

    who = {(m.persona, m.number): m for m in members}
    stop = dict(zip(who, (3, 0), strict=True))
    units: list[str] = []

    async def flow() -> None:
        async with _client() as client:
            codes = await _invite(client, server, 2)
            state = _state(tmp_path)
            await ac.register(client, members, codes, state, wait_s=0, open_page=None)
            units.extend(await ac.server_units(client))
            monkeypatch.setattr(ac, "playable", lambda unit, member: True)
            monkeypatch.setattr(run, "pick_injection", flaky)
            assert await ac.run_day(client, members, state, MONDAY, say=said.append) == ac.FAILED
            assert "students_done=0/2 graded=3 partial=1 failed=2" in said[-1]
            broken["on"] = False
            again = ac.State.load(tmp_path)
            assert await ac.run_day(client, members, again, MONDAY, say=said.append) == ac.FAILED
            assert "students_done=1/2 graded=5 partial=1 failed=0" in said[-1]

    asyncio.run(flow())


def test_interrupted_assessment_continues(server: Any, tmp_path: Path) -> None:
    """사전 평가가 3문항에서 끊겨도 다시 돌리면 남은 7문항부터 낸다."""

    async def flow() -> list[tuple[Any, ...]]:
        async with _client() as client:
            codes = await _invite(client, server, 1)
            member = _small(1)[0]
            assert await ac.onboard(client, member, codes[1])
            _, aid = await ac.start_assessment(client, member, "pre")
            for _ in range(3):
                item = (
                    await client.get("/golden/assessment/next", params={"assessment_id": aid})
                ).json()
                await client.post(
                    "/golden/assessment/answer",
                    json={"assessment_id": aid, "item_id": item["item_id"], "text": "0"},
                )
            state = _state(tmp_path)
            code = await ac.register(client, [member], codes, state, wait_s=0, open_page=None)
            assert code == ac.OK
        return await _query(
            "select jsonb_array_length(item_results), finished_at is not null"
            " from golden.assessment_result"
        )

    assert asyncio.run(flow()) == [(10, True)]


# ---------------------------------------------------------------- 정의·규칙


def test_cohort_definition() -> None:
    members = ac.load_cohort()
    assert len(members) == 20
    counts = {p: sum(m.persona == p for m in members) for p in student.PERSONAS}
    assert {p: n for p, n in counts.items() if n} == {"P2": 5, "P3": 5, "P4": 5, "P5": 5}
    # 만 14세 구분이 운영 기간(2027-01~02월) 내내 정의와 같다
    for day in (MONDAY, dt.date(2027, 2, 28)):
        assert [consent.needs_guardian_consent(m.birth_ym, day) for m in members] == [
            m.under14 for m in members
        ]
    assert sum(m.under14 for m in members) == 5


@pytest.mark.parametrize("broken", ["schema", "order", "duplicate", "nickname", "empty"])
def test_cohort_definition_is_checked(tmp_path: Path, broken: str) -> None:
    doc = json.loads(ac.COHORT_PATH.read_text(encoding="utf-8"))
    rows = doc["students"]
    if broken == "schema":
        doc["schema"] = "x"
    if broken == "order":
        rows[0], rows[1] = rows[1], rows[0]
    if broken == "duplicate":
        rows[1] = {**rows[0], "no": 2}
    if broken == "nickname":
        rows[0]["nickname"] = "sim-P2-9"
    if broken == "empty":
        rows.clear()
    path = tmp_path / "cohort.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ac.CohortRefusedError):
        ac.load_cohort(path)


def test_assessment_answers_follow_persona_on_every_item() -> None:
    """홀드아웃 40문항 전부에서 P4·P5는 맞고 P2·P3는 틀린다(부등식·순서쌍 표기 포함)."""
    items = ac.load_holdout()
    assert len(items) == 40
    specs = load_all()
    for member in _small(1, 2, 3, 4):
        for item in items.values():
            said = ac.assessment_answer(member, item)
            correct = core_grade.is_correct(specs[item["unit"]], item, said)
            assert correct is (member.persona in ("P4", "P5")), (member.persona, item["id"])


def test_unit_rotation_covers_all_units() -> None:
    units = sorted(load_all())
    days = [MONDAY + dt.timedelta(days=7 * w + d) for w in range(5) for d in (0, 2, 4)]
    for m in ac.load_cohort():
        # 운영 5주면 풀 수 있는 단원이 모두 나온다(같은 5문항만 되풀이하지 않는다)
        mine = {u for u in units if ac.playable(u, m)}
        assert len(mine) >= 4, m.nickname
        assert {ac.unit_for(units, m, d) for d in days} == mine, m.nickname
    assert {ac.unit_for(units, m, MONDAY) for m in ac.load_cohort()} == set(units)


def test_playable_skips_known_simulator_dead_ends() -> None:
    """S83에서 알려진 두 자리 — 다시 돌려도 같은 자리에서 멈추므로 고르지 않는다."""
    by_name = {m.nickname: m for m in ac.load_cohort()}
    for m in by_name.values():
        # P3에 줄 틀린 답이 하나도 없는 단원
        assert ac.playable("rational_decimal", m) is (m.persona != "P3")
    assert not ac.playable("linear_fn", by_name["sim-P3-3"])  # 틀린 답 안에 정답 글자
    assert ac.playable("linear_fn", by_name["sim-P3-1"])
    with pytest.raises(ac.CohortStepError, match="풀 수 있는 단원"):
        ac.unit_for(["rational_decimal"], by_name["sim-P3-1"], MONDAY)


# ---------------------------------------------------------------- 거부


def test_base_url_and_state_dir_are_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ac.CohortRefusedError, match="FAKE"):
        ac.check_base_url("https://pilot.example.com")
    monkeypatch.delenv("GOLDEN_FAKE_LLM")
    assert ac.check_base_url("https://pilot.example.com/") == "https://pilot.example.com"
    assert ac.check_base_url("http://127.0.0.1:8000") == "http://127.0.0.1:8000"
    for bad in ("http://pilot.example.com", "", "pilot.example.com", "ftp://localhost"):
        with pytest.raises(ac.CohortRefusedError):
            ac.check_base_url(bad)
    assert ac.check_state_dir(tmp_path) == tmp_path.resolve()
    for inside in (ac.REPO_ROOT, ac.REPO_ROOT / "golden" / "x"):
        with pytest.raises(ac.CohortRefusedError):
            ac.check_state_dir(inside)


def test_day_refuses_without_seeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """실제 모드에서 시드가 없으면 세션을 하나도 열지 않는다."""
    monkeypatch.delenv("GOLDEN_FAKE_LLM")
    monkeypatch.setenv(student.SEED_DIR_ENV, str(tmp_path))

    async def flow() -> None:
        async with _client() as client:
            await ac.run_day(client, _small(1), _state(tmp_path), MONDAY)

    with pytest.raises(ac.CohortRefusedError, match="시드"):
        asyncio.run(flow())


def test_main_refuses_bad_code_file_without_echo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    codes = tmp_path / "codes.json"
    codes.write_text('{"base_url": "https://x.example.com", "students": [{"code": "SECRET"}]}')
    argv = ["register", "--codes", str(codes), "--state-dir", str(tmp_path / "s")]
    assert ac.main(argv) == ac.REFUSED
    err = capsys.readouterr().err
    assert "COHORT_REFUSED=True" in err and "SECRET" not in err
    assert not (tmp_path / "s").exists()
