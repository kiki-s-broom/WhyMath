"""S46 혼합 세션 · 숙련도 단원별 분리(분기 장부 B7 · 인용 F-Q1).

무엇을 고정하는가(지시문 S46 할 일 1~4 · 완료 기준 ②)
1. `pick` — 혼합 세션은 cursor 홀짝으로 두 단원을 번갈아 내고 단원마다 따로 순환한다.
   단원 하나짜리 세션은 S41까지와 같다(cursor % 문항 수).
2. `mixed`는 구성 단원이 모두 `GOLDEN_UNITS` 안에 있을 때만 받는다(아니면 422).
3. 같은 닉네임이 새 세션을 열면 **그 단원의** 숙련도를 이어받는다(공유 계약 「HTTP 계약 변경」).
4. 섀도 표(T3)도 단원을 적고, bkt prior를 단원별로 잇는다.
5. 마이그레이션(완료 기준 ②) — **옛 표 모양**(student_units 없음 · mastery_shadow에 unit 없음)에서
   시작해 옮긴 뒤 일차함수 숙련도 값이 옮기기 전과 같고, 두 번 불러도 같다.
   S42 리뷰 교훈: ALTER/마이그레이션 테스트는 옛 모양에서 시작해야 변별력이 있다.
   이 테스트는 그 모양을 **한 트랜잭션 안에서** 만들고 되돌린다(PostgreSQL DDL은 트랜잭션에 묶인다) —
   테스트 DB의 다른 행을 지우지 않는다.
6. 앱 결과 화면이 서버 `unit` 값을 그대로 보인다(Flutter가 없는 환경이라 Dart 소스 정적 검사 —
   S43 `test_app_pair_guide.py`와 같은 방식. 위젯 판정은 CI mobile 잡).

S68: 옛 `problems.pick`과 단원별 BKT(`bkt_initial(unit)` · `bkt.update(…, unit)`)를 지웠다. 1번은 서버가
부르는 core 엔진의 `pick`(`golden.engine.CoreEngine.pick` — 같은 순환 규칙)으로, 4번은 core 숙련도
(`golden.core.mastery` — 세 단원 같은 상수)로 본다.
"""

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from golden.api import app
from golden.core import mastery as core_mastery
from golden.mastery import ENGINE_BKT, FLAG_ENV
from sqlalchemy import select, text

from golden import engine, problems, store

client = TestClient(app)


def _pick(session_unit: str, cursor: int) -> tuple[problems.Problem, int, int]:
    """서버 엔진의 pick(core) → (옛 모양 문항, 그 단원 안의 위치, 그 단원 문항 수)."""
    item, position, total = engine.select({}).pick(session_unit, cursor)
    return item.problem, position, total


_LIB = Path(__file__).resolve().parents[2] / "src" / "mobile" / "lib" / "golden"


def _nickname(tag: str) -> str:
    """테스트마다 새 닉네임(20자 이하 · 이전 실행의 숙련도와 섞이지 않게)."""
    nickname = f"s46{tag[:5]}-{uuid.uuid4().hex[:8]}"
    assert len(nickname) <= 20
    return nickname


def _solve_current(session_id: str) -> dict[str, object]:
    """지금 문제에 정답을 내고 판정 응답(+ 문항 ID·단원)을 돌려준다."""
    problem = client.get(f"/golden/next?session_id={session_id}").json()
    body = client.post(
        "/golden/answer",
        json={
            "session_id": session_id,
            "problem_id": problem["id"],
            "text": problem["_test_answer"],
        },
    ).json()
    assert body["kind"] == "graded" and body["correct"] is True
    body["problem_id"] = problem["id"]
    body["unit"] = problem["unit"]
    return body


# ── 1. 번갈아 · 단원별 순환 ──────────────────────────────────────────────────────


def test_pick_alternates_and_each_unit_cycles() -> None:
    # S59 · S64R: 단원 N개 순환 — 커서 % N으로 단원(폴더 이름 순), 커서 // N으로 그 단원 안의 위치.
    # 구성원은 단원 폴더 전부다(DESIGN 3절) — 폴더가 늘면 N이 는다(이름을 적지 않는다)
    members = problems.session_units("mixed")
    assert members == tuple(problems.load_all()) and len(members) >= 3
    n = len(members)
    banks = [problems.load_problems(u) for u in members]
    ids = [_pick("mixed", c)[0]["id"] for c in range(2 * n)]
    assert ids == [bank[0]["id"] for bank in banks] + [bank[1]["id"] for bank in banks]
    # 단원마다 따로 순환한다 — 커서 n·k-1은 마지막 단원의 k번째, n·len은 첫 단원 처음으로 돌아간다
    last = banks[-1]
    assert _pick("mixed", n * len(last) - 1)[0]["id"] == last[-1]["id"]
    assert _pick("mixed", n * len(banks[0]))[0]["id"] == banks[0][0]["id"]
    # 번호(index)는 그 단원 안의 위치다
    for k, bank in enumerate(banks):
        assert _pick("mixed", n + k)[1:] == (1, len(bank))


def test_single_unit_pick_is_unchanged() -> None:
    """단원 하나짜리 세션은 S41까지와 같다(cursor % 문항 수)."""
    for unit in ("linear_fn", "sys_eq", "linear_ineq"):
        items = problems.load_problems(unit)
        for cursor in (0, 1, len(items) - 1, len(items), len(items) + 5):
            assert _pick(unit, cursor) == (
                items[cursor % len(items)],
                cursor % len(items),
                len(items),
            )


def test_mixed_answer_accepts_both_units_problems_only() -> None:
    r = client.post("/golden/session", json={"nickname": _nickname("ids"), "unit": "mixed"})
    sid = r.json()["session_id"]
    for pid in ("LF-05", "SE-05"):  # 혼합 세션은 두 단원 문항을 다 안다
        body = {"session_id": sid, "problem_id": pid, "text": "모르겠어요"}
        assert client.post("/golden/answer", json=body).json()["kind"] == "tutor_turn"
    body = {"session_id": sid, "problem_id": "XX-01", "text": "3"}
    assert client.post("/golden/answer", json=body).status_code == 404


# ── 2. 받는 단원 값 ─────────────────────────────────────────────────────────────


def test_mixed_needs_both_units_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    # S68: 순서는 단원 폴더 순(`load_all` · 폴더 이름 순)이다 — S66부터 기본이던 core 엔진의 순서와 같다
    # (옛 `UNIT_PROBLEM_FILES` 표 순서 linear_fn·sys_eq·linear_ineq는 옛 길과 함께 지웠다)
    # S73: 단원 폴더가 늘면 는다
    assert problems.known_session_units() == (*problems.load_all(), "mixed")
    # S64R(DESIGN 3절): 켜 둔 단원이 둘 이상이면 그 전부가 혼합이다(세 단원이 다 켜질 필요 없음)
    monkeypatch.setenv("GOLDEN_UNITS", "sys_eq,linear_fn")
    assert problems.known_session_units() == ("sys_eq", "linear_fn", "mixed")
    assert problems.session_units("mixed") == ("linear_fn", "sys_eq")  # 폴더 이름 순
    # 한 단원만 켜 두면 혼합이 없다
    monkeypatch.setenv("GOLDEN_UNITS", "linear_fn")
    assert problems.known_session_units() == ("linear_fn",)
    r = client.post("/golden/session", json={"nickname": _nickname("off"), "unit": "mixed"})
    assert r.status_code == 422


# ── 3. 단원별 이어받기 ───────────────────────────────────────────────────────────


def test_new_session_inherits_the_units_own_mastery() -> None:
    nickname = _nickname("inh")
    sid = client.post("/golden/session", json={"nickname": nickname, "unit": "sys_eq"}).json()
    assert _solve_current(sid["session_id"])["mastery"] == 0.10
    by_unit = {
        unit: client.post("/golden/session", json={"nickname": nickname, "unit": unit}).json()
        for unit in ("linear_fn", "sys_eq", "mixed")
    }
    assert by_unit["linear_fn"]["mastery"] == 0.0  # 일차함수는 아직 안 풀었다
    assert by_unit["sys_eq"]["mastery"] == 0.10
    assert by_unit["mixed"]["mastery"] == 0.0  # 혼합은 첫 문항(일차함수)의 단원 값
    assert asyncio.run(store.get_mastery(nickname, "sys_eq")) == 0.10
    assert asyncio.run(store.get_mastery(nickname, "linear_fn")) == 0.0


# ── 4. 섀도(T3) 단원별 ──────────────────────────────────────────────────────────


def test_shadow_rows_carry_unit_and_bkt_prior_is_per_unit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(FLAG_ENV, "bkt")
    nickname = _nickname("bkt")
    sid = client.post("/golden/session", json={"nickname": nickname, "unit": "mixed"}).json()
    first = _solve_current(sid["session_id"])  # 혼합 첫 단원
    second = _solve_current(sid["session_id"])  # 둘째 단원 — prior는 첫 단원 값이 아니라 시작값
    one_step = core_mastery.update(core_mastery.initial(), True)
    sys_eq_step = core_mastery.update(core_mastery.initial(), True)  # 둘째 단원 prior = 시작값
    unit_1, unit_2 = problems.session_units("mixed")[:2]  # 폴더 이름 순(S64R)
    assert (first["unit"], second["unit"]) == (unit_1, unit_2)
    assert first["mastery"] == round(one_step, 2)
    assert second["mastery"] == round(sys_eq_step, 2)

    async def _rows() -> list[tuple[str, str, float]]:
        async with store._engine().connect() as conn:
            rows = (
                await conn.execute(
                    select(
                        store.mastery_shadow.c.engine,
                        store.mastery_shadow.c.unit,
                        store.mastery_shadow.c.mastery,
                    )
                    .where(store.mastery_shadow.c.nickname == nickname)
                    .order_by(store.mastery_shadow.c.id)
                )
            ).all()
        return [(str(r.engine), str(r.unit), float(r.mastery)) for r in rows]

    rows = asyncio.run(_rows())
    assert [(e, u) for e, u, _ in rows] == [
        ("simple", unit_1),
        (ENGINE_BKT, unit_1),
        ("simple", unit_2),
        (ENGINE_BKT, unit_2),
    ]
    assert rows[3][2] == pytest.approx(sys_eq_step, abs=1e-12)


# ── 5. 마이그레이션(완료 기준 ②) ─────────────────────────────────────────────────


def test_migration_from_old_shape_keeps_linear_mastery_and_is_idempotent() -> None:
    """옛 표 모양 → 마이그레이션 → 일차함수 값 동일 · 2회 멱등. 한 트랜잭션 안에서 하고 되돌린다."""
    nickname = _nickname("mig")
    sid = uuid.uuid4()

    async def _run() -> None:
        await store.ensure_schema()
        async with store._engine().connect() as conn:
            trans = await conn.begin()
            try:
                # (가) S46 전 모양으로 되돌린다 — 단원 표 없음 · 섀도에 unit 열 없음
                await conn.execute(text("DROP TABLE golden.student_units"))
                await conn.execute(text("ALTER TABLE golden.mastery_shadow DROP COLUMN unit"))
                # (나) 옛 코드가 쓰던 모양 그대로 값을 넣는다(닉네임당 1행 · 섀도는 단원 없음)
                await conn.execute(
                    text(
                        "INSERT INTO golden.students (nickname, mastery, attempts) "
                        "VALUES (:n, 0.70, 3)"
                    ),
                    {"n": nickname},
                )
                for pid in ("LF-03", "SE-02"):
                    await conn.execute(
                        text(
                            "INSERT INTO golden.mastery_shadow "
                            "(nickname, engine, mastery, session_id, problem_id) "
                            "VALUES (:n, 'bkt', 0.5, :s, :p)"
                        ),
                        {"n": nickname, "s": sid, "p": pid},
                    )
                before = (
                    await conn.execute(
                        text("SELECT mastery FROM golden.students WHERE nickname = :n"),
                        {"n": nickname},
                    )
                ).scalar_one()

                # (다) 시작 시 하는 일과 같은 순서 — create_all(새 표) → 마이그레이션, 두 번
                for _ in range(2):
                    await conn.run_sync(store.metadata.create_all)
                    await store.migrate_mastery_to_units(conn)
                    units = (
                        await conn.execute(
                            text(
                                "SELECT unit, mastery, attempts FROM golden.student_units "
                                "WHERE nickname = :n ORDER BY unit"
                            ),
                            {"n": nickname},
                        )
                    ).all()
                    assert [(r.unit, r.mastery, r.attempts) for r in units] == [
                        ("linear_fn", before, 3)
                    ]
                    assert before == Decimal("0.70")
                    shadow = (
                        await conn.execute(
                            text(
                                "SELECT problem_id, unit FROM golden.mastery_shadow "
                                "WHERE nickname = :n ORDER BY problem_id"
                            ),
                            {"n": nickname},
                        )
                    ).all()
                    # 섀도는 문항 ID로 단원을 정확히 다시 적는다(S46 전 연립 행 포함)
                    assert [(r.problem_id, r.unit) for r in shadow] == [
                        ("LF-03", "linear_fn"),
                        ("SE-02", "sys_eq"),
                    ]

                # (라) 옮긴 뒤 바뀐 값을 옛 값으로 덮지 않는다
                await conn.execute(
                    text(
                        "UPDATE golden.student_units SET mastery = 0.80 "
                        "WHERE nickname = :n AND unit = 'linear_fn'"
                    ),
                    {"n": nickname},
                )
                await store.migrate_mastery_to_units(conn)
                after = (
                    await conn.execute(
                        text(
                            "SELECT mastery FROM golden.student_units "
                            "WHERE nickname = :n AND unit = 'linear_fn'"
                        ),
                        {"n": nickname},
                    )
                ).scalar_one()
                assert after == Decimal("0.80")
            finally:
                await trans.rollback()  # 테스트 DB를 원래 모양으로(다른 행·표는 그대로)

    asyncio.run(_run())


def test_ensure_schema_runs_the_migration_at_start() -> None:
    """옛 코드가 students에 남긴 값(단원 행 없음)이 시작 시 ensure_schema로 일차함수 행이 된다."""
    nickname = _nickname("ens")

    async def _old_write() -> None:
        await store.ensure_schema()
        async with store._engine().begin() as conn:
            await conn.execute(
                text("INSERT INTO golden.students (nickname, mastery) VALUES (:n, 0.40)"),
                {"n": nickname},
            )

    asyncio.run(_old_write())
    assert asyncio.run(store.get_mastery(nickname, "linear_fn")) == 0.0  # 아직 안 옮김
    store._schema_ready = False  # 새로 시작한 서버처럼
    asyncio.run(store.ensure_schema())
    assert asyncio.run(store.get_mastery(nickname, "linear_fn")) == 0.40
    r = client.post("/golden/session", json={"nickname": nickname})
    assert r.json()["mastery"] == 0.40  # 기존 닉네임이 일차함수 숙련도를 이어받는다


# ── 6. 앱 결과 화면(정적 검사) ───────────────────────────────────────────────────


def test_app_reads_unit_from_server_and_result_screen_shows_it() -> None:
    api = (_LIB / "golden_api.dart").read_text(encoding="utf-8")
    screen = (_LIB / "result_screen.dart").read_text(encoding="utf-8")
    assert "unit: json['unit'] as String? ?? ''," in api
    # S69: 목록(`GET /golden/units`)에 같은 ID가 있으면 이름을, 없으면 서버 값(ID) 그대로를 보인다
    assert "final String unitId = s.problem?.unit ?? '';" in screen
    assert "String unit = unitId;" in screen and "unit = u.nameKo;" in screen
    assert "'단원 $unit'" in screen and "Key('golden_result_unit')" in screen
    # 앱은 단원 값을 해석하지 않는다 — 단원 이름으로 갈라지는 조건이 없다
    for path in _LIB.glob("*.dart"):
        body = path.read_text(encoding="utf-8")
        assert "'linear_fn'" not in body and "'sys_eq'" not in body and "'mixed'" not in body
