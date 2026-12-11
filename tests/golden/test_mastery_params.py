"""S51 BKT 파라미터(분기 장부 B6 · 인용 F-Q1) — S68부터 core 상수(`golden.core.mastery.BKT`).

S51~S67은 단원별 설정 파일 `golden/mastery_params.yaml`(`bkt.bkt_params(unit)` · `bkt.update(…, unit)`)이었다.
세 단원 값이 같아 S64가 core 상수로 옮겼고(설계 `core/DESIGN.md` 3절 · 두 단원 값이 갈리면 `unit.yaml`
필드로 돌아온다), S68이 옛 설정 파일과 그 읽기 코드를 지웠다. 그래서 설정 파일 자체를 겨누던 테스트
(파일 단원 집합 · 글자 동결 · 「제안값」 표시 · 설정만 바꿔 동작 바꾸기 · 틀린 설정 7종 · 모르는 단원)는
지웠고, 아래 것만 남아 core를 겨눈다.

무엇을 고정하는가
2. 특성화: 일차함수 값은 S51 전 코드 상수와 같다(0.2·0.3·0.1·0.2) — BKT 계산값과 섀도 기록 값이
   이전과 같다(숫자를 손으로 옮겨 고정 · 테스트 안에서 계산하지 않는다).
3. 연립·부등식 값이 「제안값」이라는 표시는 `core/DESIGN.md` 3절 표에 있다(옛 설정 파일 주석에서 옮겨 감).
5. 혼합 세션에서 섀도 기록이 세 단원에 따로 쌓이고, bkt prior가 단원마다 이어진다(S46 단원 열).
7. 코드 분기 0 — 숙련도 코드(`mastery/` · `core/mastery.py`)에 단원 이름 문자열·`unit ==` 비교가 없다.

튜터는 GOLDEN_FAKE_LLM=1(conftest)이라 실제 LLM을 부르지 않는다.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from golden.api import app
from golden.core import mastery as core_mastery
from golden.core.loader import load_all
from golden.mastery import ENGINE_BKT, ENGINE_SIMPLE, FLAG_ENV
from sqlalchemy import select

from golden import problems, store

client = TestClient(app)

_REPO = Path(__file__).resolve().parents[2]
_GOLDEN_SRC = _REPO / "src" / "backend" / "golden"

# S51 전 코드 상수(`GOLDEN_BKT_PARAMETERS` · S31 제안값)를 손으로 옮긴 값 — (p_init, p_transit, p_slip, p_guess)
_LF_BEFORE = (0.2, 0.3, 0.1, 0.2)
# S51 전 `update(0.2, …)` 출력(특성화 `test_t3_bkt.py`와 같은 숫자 · 손으로 옮김)
_LF_FIRST_CORRECT = 0.6705882352941176
_LF_FIRST_WRONG = 0.32121212121212117
# 일차함수 정답 → 정답 두 번째 값(옛 `whymath_backend.l2.bkt.update_mastery`를 S31 제안값으로 불러 얻은 값 · 손으로 옮김)
_LF_SECOND_CORRECT = 0.9311072056239016


def _nickname(tag: str) -> str:
    """테스트마다 새 닉네임(20자 이하 · 이전 실행의 섀도와 섞이지 않게)."""
    nickname = f"s51{tag[:5]}-{uuid.uuid4().hex[:8]}"
    assert len(nickname) <= 20
    return nickname


def _answer_current(session_id: str, *, correct: bool) -> dict[str, object]:
    """지금 문제에 정답(첫 시도) 또는 오답 4번(되묻기 3턴 + 마지막 오답 판정)을 내고 판정 응답을 돌려준다."""
    problem = client.get(f"/golden/next?session_id={session_id}").json()
    texts = [problem["_test_answer"]] if correct else ["999999"] * 4
    body: dict[str, object] = {}
    for text in texts:
        r = client.post(
            "/golden/answer",
            json={"session_id": session_id, "problem_id": problem["id"], "text": text},
        )
        assert r.status_code == 200
        body = r.json()
    assert body["kind"] == "graded" and body["correct"] is correct
    body["unit"] = problem["unit"]
    return body


async def _shadow_rows(nickname: str) -> list[tuple[str, str, float]]:
    """이 학생의 섀도 행(기록 순서) — (engine, unit, mastery)."""
    await store.ensure_schema()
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


# ── 2. 특성화(일차함수 값 불변) ─────────────────────────────────────────────────


def test_linear_fn_params_equal_the_constant_before_s51() -> None:
    p = core_mastery.BKT
    assert (p.p_init, p.p_transit, p.p_slip, p.p_guess) == _LF_BEFORE
    assert core_mastery.initial() == 0.2


def test_linear_fn_update_values_unchanged() -> None:
    assert core_mastery.update(0.2, True) == pytest.approx(_LF_FIRST_CORRECT, abs=1e-12)
    assert core_mastery.update(0.2, False) == pytest.approx(_LF_FIRST_WRONG, abs=1e-12)
    assert core_mastery.update(_LF_FIRST_CORRECT, True) == pytest.approx(
        _LF_SECOND_CORRECT, abs=1e-12
    )


def test_linear_fn_shadow_values_unchanged_through_the_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """골든 패스로 일차함수 두 번 정답 → 섀도 bkt 값이 S51 전 숫자와 같다(응답도 같은 값의 반올림)."""
    monkeypatch.setenv(FLAG_ENV, "bkt")
    nickname = _nickname("lf")
    sid = client.post("/golden/session", json={"nickname": nickname}).json()["session_id"]
    first = _answer_current(sid, correct=True)
    second = _answer_current(sid, correct=True)
    rows = asyncio.run(_shadow_rows(nickname))
    bkt_rows = [(u, v) for e, u, v in rows if e == ENGINE_BKT]
    assert bkt_rows == [
        ("linear_fn", pytest.approx(_LF_FIRST_CORRECT, abs=1e-12)),
        ("linear_fn", pytest.approx(_LF_SECOND_CORRECT, abs=1e-12)),
    ]
    assert [first["mastery"], second["mastery"]] == [0.67, 0.93]


# ── 3. 연립·부등식 제안값 ───────────────────────────────────────────────────────


def test_proposed_marker_moved_to_design() -> None:
    """옛 설정 파일의 「제안값 · Kiki 확인 대기」 표시는 core 설계 표의 BKT 줄에 남는다(S68)."""
    design = (_GOLDEN_SRC / "core" / "DESIGN.md").read_text(encoding="utf-8")
    row = next(line for line in design.splitlines() if line.startswith("| BKT 네 값"))
    assert "연립(제안값)" in row and "부등식(제안값)" in row


# ── 5. 섀도 기록이 두 단원에 쌓인다 ─────────────────────────────────────────────


def test_shadow_accumulates_in_both_units_with_per_unit_prior(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """혼합 N+2판정(단원 N개 순환 · 앞 두 단원을 한 번 더) → 단원마다 simple·bkt 행 ·
    bkt prior는 같은 단원 값에서 잇는다. 파라미터는 단원마다 같은 core 상수라, 셋째 이후 단원을
    오답으로 두어 단원 값이 서로 다르게 한다 — prior가 직전 다른 단원 값에서 이어지면 마지막 두
    값이 달라진다. S64R: 혼합 구성원 = 단원 폴더 전부(폴더 이름 순)라 단원 이름을 적지 않는다."""
    monkeypatch.delenv(FLAG_ENV, raising=False)

    members = problems.session_units("mixed")
    assert len(members) >= 3  # 셋째 단원(오답)이 있어야 「다른 단원 값에서 잇기」를 가른다
    first, second = members[0], members[1]
    nickname = _nickname("both")
    sid = client.post("/golden/session", json={"nickname": nickname, "unit": "mixed"}).json()
    marks = (True, True, *(False,) * (len(members) - 2), False, True)
    units = [_answer_current(sid["session_id"], correct=c)["unit"] for c in marks]
    assert units == [*members, first, second]

    rows = asyncio.run(_shadow_rows(nickname))
    assert [(e, u) for e, u, _ in rows] == [
        (engine, unit) for unit in units for engine in (ENGINE_SIMPLE, ENGINE_BKT)
    ]
    bkt_values = [v for e, _, v in rows if e == ENGINE_BKT]
    # 기대값: 단원마다 따로 잇는다(첫 단원 첫 정답은 기존 상수 · 나머지는 시작값에서)
    state: dict[str, float] = {}
    expected: list[float] = []
    for unit, mark in zip(units, marks, strict=True):
        if unit not in state:
            state[unit] = (
                _LF_FIRST_CORRECT
                if unit == first and mark
                else core_mastery.update(core_mastery.initial(), mark)
            )
        else:
            state[unit] = core_mastery.update(state[unit], mark)
        expected.append(state[unit])
    third_value = expected[2]
    # 단원을 섞으면(직전 행 값에서 이으면) 값이 달라진다 — 공허한 통과 방지
    assert expected[-2] != core_mastery.update(expected[-3], False)
    assert expected[-1] != core_mastery.update(expected[-2], True)
    assert third_value == core_mastery.update(core_mastery.initial(), False)
    assert bkt_values == [pytest.approx(v, abs=1e-12) for v in expected]
    # 단원별 숙련도 표(S46)도 단원마다 따로 있다 — simple 0.10 → 0.05 / 0.10 → 0.20 / 0.00(오답)
    assert asyncio.run(store.get_mastery(nickname, first)) == pytest.approx(0.05)
    assert asyncio.run(store.get_mastery(nickname, second)) == pytest.approx(0.20)
    for other in members[2:]:
        assert asyncio.run(store.get_mastery(nickname, other)) == pytest.approx(0.0)


# ── 7. 코드 분기 0 ──────────────────────────────────────────────────────────────


def test_mastery_code_has_no_unit_branch() -> None:
    """숙련도 코드(`mastery/` · `core/mastery.py`)에 단원 이름 문자열과 `unit ==`·`unit !=` 비교가 없다."""
    paths = [*sorted((_GOLDEN_SRC / "mastery").glob("*.py")), _GOLDEN_SRC / "core" / "mastery.py"]
    for path in paths:
        source = path.read_text(encoding="utf-8")
        code = "\n".join(
            line.split("#", 1)[0]
            for line in source.splitlines()
            if not line.lstrip().startswith("#")
        )
        # 문서 문자열 안의 설명은 세지 않는다 — 실행되는 문자열 리터럴만 본다
        code = re.sub(r'"""[\s\S]*?"""', "", code)
        for unit in load_all():
            assert f'"{unit}"' not in code and f"'{unit}'" not in code, (path.name, unit)
        assert not re.search(r"\bunit\s*[!=]=", code), path.name
