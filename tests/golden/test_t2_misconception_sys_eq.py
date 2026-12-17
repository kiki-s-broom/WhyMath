"""S43 T2 오개념 매칭 단원 연결(분기 장부 B4 · 데이터 · 인용 F-Q1).

무엇을 고정하는가(지시문 S43 할 일 2)
1. 오개념 파일과 매칭용 표는 단원 폴더(`load_all`)에서 온다 · 모르는 단원은 ValueError.
   S68: 오개념 파일은 단원 폴더의 `misconceptions.json`이다(옛 `golden/data/misconceptions_*.json` 표 삭제).
   S68R1: 매칭용 표도 단원 → 표 파일 이름 표(`UNIT_ANSWER_FILES`)를 지우고 단원 폴더에서 core 주입기가
   만든다 — 단원 폴더가 있으면 표가 있다.
2. 연립 매칭용 표가 지운 커밋본(`golden/data/misconception_answers_sys_eq.json` · S68R1 스냅숏
   `characterization/t2_answers_legacy.json`)과 행까지 같다.
3. 연립 표의 오개념 ID는 전부 `misconceptions_sys_eq.json`의 ID다(오개념 DB 전체를 읽지 않는다).
4. 매칭 규칙은 단원이 달라도 같은 코드다 — 연립 틀린 답은 연립 표로 잡히고, 같은 답을 일차함수 표로
   찾으면 없다(단원을 무시하는 구현의 반례). 정답은 어느 오개념에도 걸리지 않는다.
5. api T2 경로는 문항을 넘기고 매칭기가 문항의 단원(`problems.unit_of`)으로 표를 고른다 — 연립 세션
   오답 턴의 eval_log에 연립 오개념 ID가 남는다.
"""

from __future__ import annotations

import ast
import asyncio
import json
import uuid
from collections import Counter
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from golden.api import app
from golden.core.loader import load_all
from golden.core.sim import errors as core_errors
from golden.eval import misconception as mc
from golden.eval.misconception import (
    FLAG_ENV,
    answer_table,
    description_table,
    match_misconception,
    misconceptions_path,
)
from golden.eval.rubric import FLAG_ENV as T1_FLAG_ENV
from sqlalchemy import select

from golden import problems, store

_REPO = Path(__file__).resolve().parents[2]
_T2_SNAPSHOT = json.loads(
    (Path(__file__).resolve().parent / "characterization" / "t2_answers_legacy.json").read_text(
        encoding="utf-8"
    )
)["units"]
SE = {p["id"]: p for p in problems.load_problems("sys_eq")}
client = TestClient(app)


def test_unit_table_matches_loader_and_paths_are_unit_files() -> None:
    specs = load_all()
    # S68R1: 단원 → 표 파일 이름 표는 없다 — 폴더가 있는 단원마다 매칭용 표가 비지 않게 만들어진다
    assert not hasattr(mc, "UNIT_ANSWER_FILES") and not hasattr(mc, "answers_path")
    # S77: 유리수와 순환소수(rational_decimal)는 규칙 표 두 행이 전부 「적용 대상 아님」(steps: [])이라
    # 주입기가 만들 행이 0이다 — 그 단원은 빈 표로 두지 않고 ValueError로 멈추고(측정 실패가 결과처럼
    # 보이지 않게), 규칙 행이 있는 단원은 전부 표가 비지 않는다
    no_steps = {
        unit
        for unit, spec in specs.items()
        if not any(rule.steps for rule in core_errors.rules(spec).values())
    }
    assert no_steps == {"rational_decimal"}
    assert all(answer_table(unit) for unit in specs if unit not in no_steps)
    for unit in no_steps:
        with pytest.raises(ValueError, match="매칭용 표가 비었다"):
            answer_table(unit)
    # S68: 오개념 파일은 단원 폴더가 정본(옛 `golden/data/misconceptions_lf.json` 사본은 지웠다)
    for unit, spec in specs.items():
        assert misconceptions_path(unit) == spec.root / "misconceptions.json"
        assert misconceptions_path(unit).is_file(), unit
    assert not hasattr(mc, "ANSWERS_PATH")  # S68R1 삭제(표 파일이 없다)
    assert not hasattr(mc, "MISCONCEPTIONS_PATH")  # S68 삭제(단원 폴더 경로로 바꿨다)


def test_unknown_unit_stops() -> None:
    for fn in (misconceptions_path, answer_table):
        with pytest.raises(ValueError):
            fn("geometry")
    with pytest.raises(ValueError):
        match_misconception(SE["SE-01"], "(1, 1)", "geometry")


def test_matcher_does_not_read_the_whole_misconception_db() -> None:
    """오개념 DB 전체(`data/corpus/misconceptions_v1/`) 로딩 금지(지시문 「하지 말 것」)."""
    tree = ast.parse(Path(mc.__file__).read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    literals = [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
    ]
    assert literals, "문자열 상수를 하나도 못 찾았다(검사 대상 없음)"
    assert not any("misconceptions_v1" in s or "corpus" in s for s in literals)
    for unit, spec in load_all().items():
        assert misconceptions_path(unit).parent == spec.root


def test_sys_eq_answer_file_matches_injector_now() -> None:
    # S68R1: 표 파일은 지웠다 — 지우기 직전 글(스냅숏)과 core 주입기가 지금 만드는 표의 행이 같다
    snapshot = _T2_SNAPSHOT["sys_eq"]
    assert snapshot["schema"] == "golden.misconception_answers_sys_eq.v1"
    assert snapshot["count"] == len(snapshot["answers"]) == 102
    assert not (_REPO / snapshot["file"]).exists()
    rows = [[pid, m, w] for pid, pairs in answer_table("sys_eq").items() for m, w in pairs]
    # S77: 스냅숏은 옛 30문항(SE-01~SE-30)의 표다 — 그 문항의 행은 전건 그대로이고 표 맨 앞에 있다.
    # 새 문항(SE-31~)의 행은 그 뒤에 이어지며 test_every_sys_eq_wrong_answer_…이 매칭을 본다
    legacy = {f"SE-{n:02d}" for n in range(1, 31)}
    want = [[r["problem_id"], r["mis_id"], r["wrong_answer"]] for r in snapshot["answers"]]
    assert [r for r in rows if r[0] in legacy] == want
    assert rows[: len(want)] == want


def test_sys_eq_table_ids_come_from_the_unit_file() -> None:
    rows = [{"mis_id": m} for pairs in answer_table("sys_eq").values() for m, _w in pairs]
    used = Counter(r["mis_id"] for r in rows)
    file_ids = set(description_table("sys_eq"))
    assert set(used) <= file_ids
    assert len(file_ids) == 9
    # 지금 표(S43 생성 · 102행 · 오개념 6종 — 적용 대상 아님 3종은 행이 없다). 바뀌면 보고도 다시 쓴다
    # S77: 31~60을 이어 붙여 표가 192행이 됐다(옛 30문항 몫 102행은 그대로 · 오개념 종류는 같다)
    assert sum(used.values()) == 192
    legacy_rows = sum(
        len(pairs) for pid, pairs in answer_table("sys_eq").items() if int(pid[3:]) <= 30
    )
    assert legacy_rows == 102
    assert set(used) == {"M0029", "M0021", "M0566", "M0017", "M0018", "M0022"}
    assert {"M0228", "M0571", "M0023"}.isdisjoint(used)
    # 일차함수 오개념 ID는 연립 표에 없다
    assert set(used).isdisjoint(description_table("linear_fn"))


def test_every_sys_eq_wrong_answer_matches_its_first_id() -> None:
    """표의 모든 행 — 그 답은 같은 문항에서 같은 답을 내는 첫 오개념 ID로 잡힌다(답만으로 못 가르는 쌍)."""
    table = answer_table("sys_eq")
    checked = 0
    for problem_id, pairs in table.items():
        problem = SE[problem_id]
        for mis_id, wrong in pairs:
            first = next(
                m for m, w in pairs if problems.is_correct({**problem, "answer": w}, wrong)
            )
            assert match_misconception(problem, wrong) == first, (problem_id, mis_id)
            assert match_misconception(problem, wrong, "sys_eq") == first
            checked += 1
    assert checked == 192  # S77: 60문항 표 전체(옛 30문항 몫 102행 + 새 문항 몫 90행)


def test_unit_matters_counterexample() -> None:
    """같은 연립 틀린 답을 일차함수 표로 찾으면 없다 — 매칭이 단원 파일을 읽는다는 증거."""
    problem = SE["SE-01"]
    mis_id, wrong = answer_table("sys_eq")["SE-01"][0]
    assert match_misconception(problem, wrong, "sys_eq") == mis_id
    assert match_misconception(problem, wrong, "linear_fn") is None


def test_correct_and_unrelated_answers_do_not_match() -> None:
    for problem in SE.values():
        assert match_misconception(problem, problem["answer"]) is None, problem["id"]
        assert match_misconception(problem, "(999, -999)") is None


# ── api 경로 ──────────────────────────────────────────────────────────────────


async def _t2_ids(session_id: str) -> list[object]:
    """세션 턴(기록 순서)마다 eval_log의 t2_misconception_id(행이 없으면 '-')."""
    await store.ensure_schema()
    async with store._engine().connect() as conn:
        rows = (
            await conn.execute(
                select(store.eval_log.c.verdict_json)
                .select_from(
                    store.turns.outerjoin(
                        store.eval_log, store.eval_log.c.turn_id == store.turns.c.id
                    )
                )
                .where(store.turns.c.session_id == uuid.UUID(session_id))
                .order_by(store.turns.c.id)
            )
        ).all()
    return [r.verdict_json.get("t2_misconception_id") if r.verdict_json else "-" for r in rows]


def test_api_t2_records_sys_eq_misconception(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(FLAG_ENV, "1")
    monkeypatch.delenv(T1_FLAG_ENV, raising=False)
    monkeypatch.setenv("GOLDEN_T3R_LEAK_GUARD", "0")
    r = client.post(
        "/golden/session", json={"nickname": f"t2se-{uuid.uuid4().hex[:6]}", "unit": "sys_eq"}
    )
    assert r.status_code == 200
    session_id = r.json()["session_id"]
    nxt = client.get(f"/golden/next?session_id={session_id}").json()
    problem_id = nxt["id"]
    pairs = answer_table("sys_eq")[problem_id]
    mis_id, wrong = pairs[0]
    inputs = (wrong, "(999, -999)", wrong, "모르겠어요")
    kinds = []
    for text in inputs:
        body = client.post(
            "/golden/answer",
            json={"session_id": session_id, "problem_id": problem_id, "text": text},
        ).json()
        kinds.append(body["kind"])
    assert kinds == ["tutor_turn"] * 3 + ["graded"]
    assert asyncio.run(_t2_ids(session_id)) == [mis_id, None, mis_id, None]
