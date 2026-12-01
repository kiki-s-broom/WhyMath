"""골든 패스 e2e — 학생 한 명이 문제 하나를 끝까지 푼다.
이 테스트가 빨간불이면 어떤 PR도 머지하지 않는다."""

import pytest
from fastapi.testclient import TestClient

# golden/api.py에 app이 생기기 전까지는 import 자체가 실패한다 — 그것이 S2의 의도된 빨간불
from golden.api import app

client = TestClient(app)


# 두 단원(S41) — 일차함수는 1단계 그대로 · 연립방정식은 S41에서 GP-5 빨강(채점기가 순서쌍을 몰랐다 =
# 분기 B2의 증거)이었고 S42의 순서쌍 비교기로 초록이 됐다. 닉네임은 단원마다 따로(숙련도 섞임 방지 · B7 전)
UNITS = [("linear_fn", "LF-", "테스트학생"), ("sys_eq", "SE-", "테스트학생-연립")]


@pytest.mark.parametrize(("unit", "prefix", "nickname"), UNITS, ids=[u[0] for u in UNITS])
def test_student_solves_one_problem_end_to_end(unit, prefix, nickname):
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
