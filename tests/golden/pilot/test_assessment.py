"""S82 평가 세트 — forms.json 생성·겹침 검사(RED 주입) · A/B 배정 · 평가 API(되돌아가기 거부 · 점수 0~10)
· 사전 평가가 온보딩 끝에 자동으로 나오는지."""

from __future__ import annotations

import asyncio
import copy
import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from golden.api import app
from golden.db import get_engine
from sqlalchemy import text

from golden.pilot import assessment, assessment_forms

from .conftest import ADMIN

client = TestClient(app)


# ---------------------------------------------------------------- forms.json


def test_forms_file_matches_generator() -> None:
    """저장된 forms.json = 지금 holdout·학습 문항으로 다시 만든 것(손으로 고친 흔적이 없다)."""
    assert assessment_forms.main(["--check"]) == 0


def test_forms_shape_parallel_a_b() -> None:
    """A·B 각 10 · 5단원 × 2 · 단원마다 난이도 1·2 하나씩 · 두 폼이 겹치지 않는다."""
    content, found = assessment_forms.build()
    assert found == []
    holdout = {p["id"]: p for p in assessment_forms.load_holdout()["problems"]}
    forms = content["forms"]
    assert set(forms) == {"A", "B"}
    assert not set(forms["A"]) & set(forms["B"])
    for ids in forms.values():
        assert len(ids) == 10
        cells = sorted((holdout[i]["unit"], holdout[i]["difficulty"]) for i in ids)
        units = sorted({u for u, _ in cells})
        assert len(units) == 5
        assert cells == sorted((u, d) for u in units for d in (1, 2))
    assert content["overlap_check"]["overlaps"] == 0
    assert content["overlap_check"]["learning_checked"] >= 300


def _chosen() -> list[dict[str, Any]]:
    content, _ = assessment_forms.build()
    holdout = {p["id"]: p for p in assessment_forms.load_holdout()["problems"]}
    return [holdout[i] for ids in content["forms"].values() for i in ids]


@pytest.mark.parametrize("clause", ["cand_id", "stem", "formula", "whole"])
def test_overlap_check_red_injection(clause: str) -> None:
    """겹치는 학습 문항을 하나 넣으면 검사가 잡는다 — 절(후보 ID·본문·식)마다 따로 주입한다."""
    learning = assessment_forms.learning_problems()
    chosen = _chosen()
    assert assessment_forms.overlaps(chosen, learning) == []  # 주입 전 0
    target = next(p for p in chosen if p["unit"] == "linear_ineq")
    fake = copy.deepcopy(target)
    fake["id"] = "LI-INJECTED"
    # 주입할 절 하나만 같게 두고 나머지는 다르게 바꾼다(그 절이 없으면 통과하는 입력 · whole은 통째 복사)
    if clause not in ("cand_id", "whole"):
        fake["cand_id"] = "ZZ-999"
    if clause not in ("stem", "whole"):
        fake["stem"] = "주입한 다른 본문 " + uuid.uuid4().hex
    if clause not in ("formula", "whole"):
        fake["inequality"] = "x + 987654 <= 123456"
    found = assessment_forms.overlaps(chosen, [*learning, fake])
    assert found, f"{clause} 주입을 잡지 못했다"
    assert all(line.startswith(target["id"]) for line in found)


def _flipped(inequality: str) -> str:
    """양변을 바꾼 같은 부등식(`a >= b` → `b <= a`) — 글자는 다르고 뜻은 같다."""
    flip = {">=": "<=", "<=": ">=", ">": "<", "<": ">"}
    for op in (">=", "<=", ">", "<"):
        if op in inequality:
            left, right = inequality.split(op)
            return f"{right.strip()} {flip[op]} {left.strip()}"
    raise AssertionError(inequality)


def test_overlap_combo_key_red_injection() -> None:
    """글자는 달라도 계수 조합이 같으면(S77 combo_key) 잡는다 — 글자 검사가 못 보는 경우."""
    chosen = _chosen()
    target = next(p for p in chosen if p["unit"] == "linear_ineq")
    fake = {
        **copy.deepcopy(target),
        "id": "LI-INJ2",
        "cand_id": "ZZ-998",
        "stem": "다른 본문 " + uuid.uuid4().hex,
        "inequality": _flipped(str(target["inequality"])),
    }
    keys = assessment_forms._combo_keys()
    # 전제: 글자 검사만으로는 못 잡는다(주입이 계수 키 절에 닿는다)
    assert assessment_forms.overlaps([target], [fake]) == []
    assert keys["linear_ineq"](fake) == keys["linear_ineq"](dict(target))
    assert assessment_forms.overlaps([target], [fake], combo_keys=keys)


def test_cli_exits_1_on_overlap(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """CLI는 겹침이 있으면 exit 1이고 파일을 쓰지 않는다."""
    chosen = _chosen()
    real = assessment_forms.learning_problems()
    monkeypatch.setattr(assessment_forms, "learning_problems", lambda: [*real, chosen[0]])
    out = tmp_path / "forms.json"
    assert assessment_forms.main(["--out", str(out)]) == 1
    assert not out.exists()


def test_ab_assignment_is_deterministic_and_balanced() -> None:
    """같은 학생 ID면 같은 순서 · 사전·사후가 서로 다른 폼 · 학생 200명이면 양쪽이 다 나온다."""
    ids = [str(uuid.UUID(int=n)) for n in range(200)]
    orders = [assessment_forms.assign_order(i) for i in ids]
    assert orders == [assessment_forms.assign_order(i) for i in ids]
    assert set(orders) == {"AB", "BA"}
    assert 60 <= orders.count("AB") <= 140
    for i in ids[:20]:
        pre, post = assessment_forms.form_for(i, "pre"), assessment_forms.form_for(i, "post")
        assert {pre, post} == {"A", "B"}


# ---------------------------------------------------------------- 평가 API


async def _truncate_assessment() -> None:
    async with get_engine().begin() as conn:
        await conn.execute(text("TRUNCATE golden.assessment_result"))


async def _row(student_id: str) -> list[Any]:
    async with get_engine().connect() as conn:
        return list(
            (
                await conn.execute(
                    text(
                        "select phase, form, score, finished_at, item_results "
                        "from golden.assessment_result where student_id = :s order by phase"
                    ),
                    {"s": student_id},
                )
            ).all()
        )


def _onboarded(nickname: str) -> dict[str, Any]:
    """초대 → 온보딩(만 14세 이상이라 보호자 동의 없이 통과) → 학생 1명."""
    r = client.post(
        "/pilot/invite",
        json={"guardian_email": f"{nickname}@example.test"},
        headers={"X-Pilot-Admin-Token": ADMIN},
    )
    assert r.status_code == 200, r.text
    code = r.json()["student_code"]
    r = client.post(
        "/pilot/onboard",
        json={
            "student_code": code,
            "nickname": nickname,
            "birth_ym": "2010-01",
            "agree_terms": True,
        },
    )
    assert r.status_code == 200, r.text
    return dict(r.json())


@pytest.fixture
def student(pilot_env: Any, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.delenv(assessment.POST_OPEN_ENV, raising=False)
    asyncio.run(_truncate_assessment())
    return _onboarded(f"평가-{uuid.uuid4().hex[:6]}")


def _answer(aid: str, item_id: str, text_: str) -> Any:
    return client.post(
        "/golden/assessment/answer",
        json={"assessment_id": aid, "item_id": item_id, "text": text_},
    )


def test_pre_test_is_automatic_after_onboarding(student: dict[str, Any]) -> None:
    """온보딩 응답의 다음 단계 = 사전 평가 · 앱이 묻는 pending도 pre(사전 평가를 끝낼 때까지)."""
    assert student["next_step"] == "assessment_pre"
    r = client.get("/golden/assessment/pending", params={"nickname": student["nickname"]})
    assert r.json() == {"phase": "pre"}
    # 파일럿 대장에 없는 닉네임(시험·시뮬레이터)은 평가가 끼어들지 않는다
    r = client.get("/golden/assessment/pending", params={"nickname": "대장에없음"})
    assert r.json() == {"phase": None}


def test_assessment_full_run_scores_and_refuses_going_back(student: dict[str, Any]) -> None:
    nick, sid = student["nickname"], student["student_id"]
    r = client.post("/golden/assessment/start", json={"nickname": nick, "phase": "pre"})
    assert r.status_code == 200, r.text
    started = r.json()
    aid = started["assessment_id"]
    assert started["form"] == assessment_forms.form_for(sid, "pre")
    assert started["total"] == 10 and started["answered"] == 0
    # 두 번 눌러도 같은 건(새 행 없음)
    again = client.post("/golden/assessment/start", json={"nickname": nick, "phase": "pre"})
    assert again.json()["assessment_id"] == aid

    # 끝내기 전에는 finish 409
    assert client.post("/golden/assessment/finish", json={"assessment_id": aid}).status_code == 409

    seen: list[str] = []
    for n in range(10):
        item = client.get("/golden/assessment/next", params={"assessment_id": aid}).json()
        assert item["done"] is False and item["index"] == n + 1
        assert "answer" not in item and "hint1" not in item  # 정답·힌트는 내보내지 않는다
        if seen:
            # 되돌아가기(앞 문항)·다시 내기 거부 — 표는 그대로
            back = _answer(aid, seen[-1], "1")
            assert back.status_code == 409, back.text
            first = _answer(aid, seen[0], "1")
            assert first.status_code == 409
        if n < 9:
            # 건너뛰기(뒤 문항) 거부
            forms, _ = assessment._bank()
            ahead = forms[started["form"]][n + 1]
            assert _answer(aid, ahead, "1").status_code == 409
        # 앞 7문항은 정답, 뒤 3문항은 오답
        reply = item["_test_answer"] if n < 7 else "정답아님"
        r = _answer(aid, item["item_id"], reply)
        assert r.status_code == 200, r.text
        assert r.json() == {"recorded": True, "index": n + 1, "remaining": 9 - n}
        assert "correct" not in r.json()  # 시험 중 맞음/틀림을 앱에 주지 않는다
        seen.append(item["item_id"])

    done = client.get("/golden/assessment/next", params={"assessment_id": aid}).json()
    assert done["done"] is True and done["answered"] == 10
    assert _answer(aid, seen[-1], "1").status_code == 409  # 다 낸 뒤 다시 내기 거부
    r = client.post("/golden/assessment/finish", json={"assessment_id": aid})
    assert r.status_code == 200, r.text
    assert r.json()["score"] == 7
    assert client.post("/golden/assessment/finish", json={"assessment_id": aid}).status_code == 409
    assert _answer(aid, seen[0], "1").status_code == 409
    restart = client.post("/golden/assessment/start", json={"nickname": nick, "phase": "pre"})
    assert restart.status_code == 409

    rows = asyncio.run(_row(sid))
    assert len(rows) == 1
    phase, form, score, finished_at, items = rows[0]
    assert (phase, form, score) == ("pre", started["form"], 7)
    assert finished_at is not None
    assert [i["item_id"] for i in items] == seen  # 순서대로 · 중복 없음
    assert [i["correct"] for i in items] == [True] * 7 + [False] * 3
    assert all(set(i) == {"item_id", "correct", "answered_at"} for i in items)  # 학생 글 없음

    # 사전을 끝내면 pending은 없다(사후 스위치 꺼짐)
    pend = client.get("/golden/assessment/pending", params={"nickname": nick}).json()
    assert pend == {"phase": None}


def _finish_pre(nickname: str) -> str:
    aid = client.post(
        "/golden/assessment/start", json={"nickname": nickname, "phase": "pre"}
    ).json()["assessment_id"]
    for _ in range(10):
        item = client.get("/golden/assessment/next", params={"assessment_id": aid}).json()
        assert _answer(aid, item["item_id"], item["_test_answer"]).status_code == 200
    r = client.post("/golden/assessment/finish", json={"assessment_id": aid})
    assert r.json()["score"] == 10
    return str(aid)


def test_post_test_needs_switch_and_finished_pre(
    student: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    nick, sid = student["nickname"], student["student_id"]
    monkeypatch.setenv(assessment.POST_OPEN_ENV, "1")
    # 사전을 끝내기 전에는 스위치가 켜져 있어도 사후를 열 수 없다
    early = client.post("/golden/assessment/start", json={"nickname": nick, "phase": "post"})
    assert early.status_code == 409
    monkeypatch.delenv(assessment.POST_OPEN_ENV)
    _finish_pre(nick)
    closed = client.post("/golden/assessment/start", json={"nickname": nick, "phase": "post"})
    assert closed.status_code == 403  # 스위치 꺼짐
    monkeypatch.setenv(assessment.POST_OPEN_ENV, "1")
    pend = client.get("/golden/assessment/pending", params={"nickname": nick}).json()
    assert pend == {"phase": "post"}
    post = client.post("/golden/assessment/start", json={"nickname": nick, "phase": "post"}).json()
    assert post["form"] == assessment_forms.form_for(sid, "post")
    assert post["form"] != assessment_forms.form_for(sid, "pre")  # 사전과 다른 폼


def test_withdrawn_student_cannot_continue(student: dict[str, Any]) -> None:
    nick = student["nickname"]
    aid = client.post("/golden/assessment/start", json={"nickname": nick, "phase": "pre"}).json()[
        "assessment_id"
    ]

    async def _withdraw() -> None:
        async with get_engine().begin() as conn:
            await conn.execute(
                text("update golden.pilot_student set active = false where nickname = :n"),
                {"n": nick},
            )

    asyncio.run(_withdraw())
    assert client.get("/golden/assessment/next", params={"assessment_id": aid}).status_code == 403
    pend = client.get("/golden/assessment/pending", params={"nickname": nick}).json()
    assert pend == {"phase": None}


def test_unknown_assessment_and_non_pilot_start(pilot_env: Any) -> None:
    bad = client.get("/golden/assessment/next", params={"assessment_id": "nope"})
    assert bad.status_code == 404
    missing = client.get("/golden/assessment/next", params={"assessment_id": str(uuid.uuid4())})
    assert missing.status_code == 404
    r = client.post("/golden/assessment/start", json={"nickname": "대장에없음", "phase": "pre"})
    assert r.status_code == 404


def test_forms_drift_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """holdout.json이 바뀌었는데 forms.json을 다시 만들지 않았으면 API가 조용히 쓰지 않는다."""
    doc = json.loads(assessment_forms.FORMS_PATH.read_text(encoding="utf-8"))
    doc["holdout_sha256"] = "0" * 64
    fake = tmp_path / "forms.json"
    fake.write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(assessment, "FORMS_PATH", fake)
    assessment._bank.cache_clear()
    try:
        with pytest.raises(assessment.FormsDriftError):
            assessment._bank()
    finally:
        assessment._bank.cache_clear()
