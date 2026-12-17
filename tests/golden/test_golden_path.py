"""골든 패스 e2e — 학생 한 명이 문제 하나를 끝까지 푼다.
이 테스트가 빨간불이면 어떤 PR도 머지하지 않는다."""

import uuid

import pytest
from fastapi.testclient import TestClient

# golden/api.py에 app이 생기기 전까지는 import 자체가 실패한다 — 그것이 S2의 의도된 빨간불
from golden.api import app
from golden.core.contract import read_problems
from golden.core.loader import load_all

from golden import problems

client = TestClient(app)


# 두 단원(S41) — 일차함수는 1단계 그대로 · 연립방정식은 S41에서 GP-5 빨강(채점기가 순서쌍을 몰랐다 =
# 분기 B2의 증거)이었고 S42의 순서쌍 비교기로 초록이 됐다. 닉네임은 단원마다 따로(숙련도 섞임 방지 · B7 전)
# S59: 세 번째 단원(일차부등식 · 답 유형 range)을 더해 e2e 3단원
# S73: 단원 = 폴더(`load_all`)에서 자동 발견 — 폴더가 늘면 e2e가 는다. 접두는 첫 문항 ID(`LF-01` → `LF-`)
UNITS = [
    # S77: 닉네임은 API 상한 20자(api.py `max_length=20`)에서 자른다 — 단원 이름이 긴 rational_decimal은
    # 22자라 세션 시작이 422였다(테스트 쪽 길이 · 기존 단원 닉네임은 20자 이하라 그대로)
    (u, read_problems(s.root)[0]["id"].split("-")[0] + "-", f"테스트학생-{u}"[:20])
    for u, s in load_all().items()
]


# S65: 엔진 두 개(옛 길 legacy · 새 길 core)마다 같은 e2e를 돌았다(3단원 × 2엔진 = 6).
# S68: 옛 길과 플래그 `GOLDEN_ENGINE`을 지웠다 — 엔진은 core 하나라 3단원 = 3(+혼합 1).
# 플래그가 남아 있으면 서버가 거부하므로(test_engine.py) 이 테스트는 변수가 없는 상태에서 돈다.
# core를 실제로 탔는지는 test_engine.py가 센다.


@pytest.fixture
def engine(monkeypatch):
    """엔진 — core 하나. 지운 환경변수 GOLDEN_ENGINE이 없는 상태를 보장한다."""
    monkeypatch.delenv("GOLDEN_ENGINE", raising=False)
    return "core"


@pytest.mark.parametrize(("unit", "prefix", "nickname"), UNITS, ids=[u[0] for u in UNITS])
def test_student_solves_one_problem_end_to_end(unit, prefix, nickname, engine):
    # GP-1 세션 시작: 닉네임만으로 익명 세션(단원 선택 — 기본 일차함수)
    r = client.post("/golden/session", json={"nickname": nickname, "unit": unit})
    assert r.status_code == 200
    assert r.json()["unit"] == unit
    session_id = r.json()["session_id"]

    # GP-2 문제 제시: 30문항 중 첫 문제
    r = client.get(f"/golden/next?session_id={session_id}")
    assert r.status_code == 200
    problem = r.json()
    assert problem["id"].startswith(prefix)  # LF- 일차함수 · SE- 연립방정식 문항 접두사
    assert problem["unit"] == unit

    # GP-3 + GP-4: 틀린 답을 내면 튜터가 되묻는다 (판정이 아니라 질문이 와야 함)
    r = client.post(
        "/golden/answer",
        json={
            "session_id": session_id,
            "problem_id": problem["id"],
            "text": "모르겠어요",
        },
    )
    assert r.status_code == 200
    assert r.json()["kind"] == "tutor_turn"  # 'graded'가 아니라 'tutor_turn'
    assert len(r.json()["message"]) > 0

    # GP-5 + GP-6: 정답을 내면 판정과 숙련도 갱신이 온다
    r = client.post(
        "/golden/answer",
        json={
            "session_id": session_id,
            "problem_id": problem["id"],
            "text": problem["_test_answer"],  # 테스트 모드에서만 노출되는 정답 필드
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["kind"] == "graded"
    assert body["correct"] is True
    assert 0.0 <= body["mastery"] <= 1.0
    assert body["mastery"] > 0.0  # 맞았으니 0에서 올라가야 한다

    # 다음 문제로 돌아간다 (GP-6 → GP-2 루프)
    r = client.get(f"/golden/next?session_id={session_id}")
    assert r.json()["id"] != problem["id"]


# S46 혼합 세션(B7) — 한 세션에서 두 단원이 번갈아 나오고 숙련도는 단원마다 따로 오른다.
# 숙련도를 한 줄로 쌓았다면 0.10·0.20·0.30·0.40이 되었을 것이다. 단원별이면 0.10·0.10·0.20·0.20.
def test_mixed_session_alternates_units_and_keeps_mastery_per_unit(engine):
    nickname = "혼합-" + uuid.uuid4().hex[:10]  # 새 학생(이전 실행의 숙련도와 섞이지 않게)
    r = client.post("/golden/session", json={"nickname": nickname, "unit": "mixed"})
    assert r.status_code == 200
    assert r.json()["unit"] == "mixed" and r.json()["mastery"] == 0.0
    session_id = r.json()["session_id"]

    # S64R: 혼합 구성원 = 단원 폴더 전부(폴더 이름 순 · DESIGN 3절) — 이름을 적지 않고 규칙으로 기대값을 낸다
    members = problems.session_units("mixed")
    assert members == tuple(load_all()) and len(members) >= 3
    seen = []
    for _ in range(2 * len(members)):
        problem = client.get(f"/golden/next?session_id={session_id}").json()
        r = client.post(
            "/golden/answer",
            json={
                "session_id": session_id,
                "problem_id": problem["id"],
                "text": problem["_test_answer"],
            },
        )
        body = r.json()
        assert body["kind"] == "graded" and body["correct"] is True
        seen.append((problem["id"], problem["unit"], problem["answer_kind"], body["mastery"]))

    banks = {u: problems.load_problems(u) for u in members}
    assert seen == [
        (banks[u][k]["id"], u, banks[u][k]["answer_kind"], round(0.10 * (k + 1), 2))
        for k in (0, 1)
        for u in members
    ]
