"""S51 BKT 파라미터 단원별 설정(분기 장부 B6 · 설정 · 인용 F-Q1).

무엇을 고정하는가(지시문 S51 할 일 · 완료 기준 ①~③)
1. 파라미터는 설정 파일 `golden/mastery_params.yaml`에서 읽는다 — 단원 집합이 문항 로더의 단원 표와 같다
   (세 번째 단원을 로더에만 더하고 파라미터를 빠뜨리면 여기서 막힌다).
2. 특성화: 일차함수 값은 S51 전 코드 상수와 같다(0.2·0.3·0.1·0.2 · 파일 글자까지) — BKT 계산값과
   섀도 기록 값이 이전과 같다(숫자를 손으로 옮겨 고정 · 테스트 안에서 계산하지 않는다).
3. 연립 값은 지금 제안값(일차함수 값 그대로)이고 파일에 「제안값 · Kiki 확인 대기」가 적혀 있다.
4. 설정만 바꾸면 그 단원의 섀도·응답 숙련도가 바뀌고 다른 단원은 그대로다(코드는 그대로 — B6가 설정인 증거).
5. 혼합 세션에서 섀도 기록이 두 단원에 따로 쌓이고, bkt prior가 단원마다 이어진다(S46 단원 열).
6. 틀린 설정은 기본값으로 메우지 않고 멈춘다(7종) · 모르는 단원도 멈춘다.
7. 코드 분기 0 — 숙련도 코드에 단원 이름 문자열·`unit ==` 비교가 없다.

튜터는 GOLDEN_FAKE_LLM=1(conftest)이라 실제 LLM을 부르지 않는다.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from golden.api import app
from golden.mastery import ENGINE_BKT, ENGINE_SIMPLE, FLAG_ENV, bkt, bkt_initial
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

# 설정만 바꾼 연립 값(일차함수와 다르게 · 비퇴화 만족) — 4번·5번 테스트가 쓴다
_SYS_EQ_CHANGED = {"p_init": 0.5, "p_transit": 0.05, "p_guess": 0.3, "p_slip": 0.2}


@pytest.fixture(autouse=True)
def _fresh_params() -> Iterator[None]:
    """설정 읽기 캐시를 테스트마다 비운다(경로를 바꿔 끼우는 테스트가 있다)."""
    bkt._params_table.cache_clear()
    yield
    bkt._params_table.cache_clear()


def _write_setting(tmp_path: Path, units: dict[str, dict[str, object]]) -> Path:
    path = tmp_path / "mastery_params.yaml"
    path.write_text(yaml.safe_dump({"units": units}, allow_unicode=True), encoding="utf-8")
    return path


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


# ── 1. 설정 파일 ───────────────────────────────────────────────────────────────


def test_params_file_is_the_setting_and_units_match_loader() -> None:
    assert bkt.PARAMS_PATH == _REPO / "golden" / "mastery_params.yaml"
    raw = yaml.safe_load(bkt.PARAMS_PATH.read_text(encoding="utf-8"))
    assert set(raw["units"]) == set(problems.UNIT_PROBLEM_FILES)
    for unit, entry in raw["units"].items():
        assert set(entry) == {"p_init", "p_transit", "p_guess", "p_slip"}, unit


# ── 2. 특성화(일차함수 값 불변) ─────────────────────────────────────────────────


def test_linear_fn_params_equal_the_constant_before_s51() -> None:
    p = bkt.bkt_params("linear_fn")
    assert (p.p_init, p.p_transit, p.p_slip, p.p_guess) == _LF_BEFORE
    assert bkt_initial("linear_fn") == 0.2


def test_linear_fn_block_is_written_letter_for_letter() -> None:
    """ "지금 코드 값 그대로(글자까지)" — 파일의 일차함수 네 줄이 S51 전 상수의 글자와 같다."""
    text = bkt.PARAMS_PATH.read_text(encoding="utf-8")
    block = re.search(r"^  linear_fn:\n((?:    \w+: .+\n){4})", text, re.MULTILINE)
    assert block is not None
    assert block.group(1) == (
        "    p_init: 0.2\n    p_transit: 0.3\n    p_guess: 0.2\n    p_slip: 0.1\n"
    )


def test_linear_fn_update_values_unchanged() -> None:
    assert bkt.update(0.2, True, "linear_fn") == pytest.approx(_LF_FIRST_CORRECT, abs=1e-12)
    assert bkt.update(0.2, False, "linear_fn") == pytest.approx(_LF_FIRST_WRONG, abs=1e-12)
    assert bkt.update(_LF_FIRST_CORRECT, True, "linear_fn") == pytest.approx(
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


# ── 3. 연립 제안값 ──────────────────────────────────────────────────────────────


def test_sys_eq_starts_from_linear_fn_values_and_is_marked_proposed() -> None:
    lf, se = bkt.bkt_params("linear_fn"), bkt.bkt_params("sys_eq")
    assert se == lf
    text = bkt.PARAMS_PATH.read_text(encoding="utf-8")
    assert "제안값 · S44·S49 정답률로 Kiki 확인 대기" in text


# ── 4. 설정만 바꿔 동작이 바뀐다 ───────────────────────────────────────────────


def test_setting_change_reaches_the_unit_shadow_without_code_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B6가 설정인 증거 — 연립 값만 바꾸면 연립 섀도·응답이 바뀌고 일차함수는 그대로다."""
    lf_entry = dict(zip(("p_init", "p_transit", "p_slip", "p_guess"), _LF_BEFORE, strict=True))
    path = _write_setting(tmp_path, {"linear_fn": lf_entry, "sys_eq": _SYS_EQ_CHANGED})
    monkeypatch.setattr(bkt, "PARAMS_PATH", path)
    # S66: 옛 설정 파일(bkt.PARAMS_PATH)은 옛 길만 읽는다
    monkeypatch.setenv("GOLDEN_ENGINE", "legacy")
    monkeypatch.setenv(FLAG_ENV, "bkt")

    nickname = _nickname("chg")
    sid = client.post("/golden/session", json={"nickname": nickname, "unit": "mixed"}).json()
    lf = _answer_current(sid["session_id"], correct=True)  # 일차함수
    se = _answer_current(sid["session_id"], correct=True)  # 연립

    # 바꾼 연립 값으로 손 계산: prior 0.5 · 정답 → 0.5·0.8 / (0.4 + 0.5·0.3) = 0.4/0.55 → 전이 0.05
    expected_se = 0.4 / 0.55 + (1 - 0.4 / 0.55) * 0.05
    assert (lf["unit"], se["unit"]) == ("linear_fn", "sys_eq")
    assert lf["mastery"] == round(_LF_FIRST_CORRECT, 2)
    assert se["mastery"] == round(expected_se, 2)
    assert se["mastery"] != lf["mastery"]
    rows = asyncio.run(_shadow_rows(nickname))
    assert [(u, v) for e, u, v in rows if e == ENGINE_BKT] == [
        ("linear_fn", pytest.approx(_LF_FIRST_CORRECT, abs=1e-12)),
        ("sys_eq", pytest.approx(expected_se, abs=1e-12)),
    ]
    # 시작값도 설정에서 온다
    assert bkt_initial("sys_eq") == 0.5


# ── 5. 섀도 기록이 두 단원에 쌓인다 ─────────────────────────────────────────────


def test_shadow_accumulates_in_both_units_with_per_unit_prior(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """혼합 5판정(일차·연립·부등식·일차·연립 · S59 세 단원 순환) → 단원마다 simple·bkt 행 ·
    bkt prior는 같은 단원 값에서 잇는다(세 단원 모두 서로 다른 파라미터)."""
    lf_entry = dict(zip(("p_init", "p_transit", "p_slip", "p_guess"), _LF_BEFORE, strict=True))
    li_changed = {"p_init": 0.4, "p_transit": 0.1, "p_guess": 0.25, "p_slip": 0.15}
    units_setting = {"linear_fn": lf_entry, "sys_eq": _SYS_EQ_CHANGED, "linear_ineq": li_changed}
    path = _write_setting(tmp_path, units_setting)
    monkeypatch.setattr(bkt, "PARAMS_PATH", path)
    # S66: 옛 설정 파일(bkt.PARAMS_PATH)은 옛 길만 읽는다
    monkeypatch.setenv("GOLDEN_ENGINE", "legacy")
    monkeypatch.delenv(FLAG_ENV, raising=False)

    nickname = _nickname("both")
    sid = client.post("/golden/session", json={"nickname": nickname, "unit": "mixed"}).json()
    marks = (True, True, True, False, True)
    units = [_answer_current(sid["session_id"], correct=c)["unit"] for c in marks]
    assert units == ["linear_fn", "sys_eq", "linear_ineq", "linear_fn", "sys_eq"]

    rows = asyncio.run(_shadow_rows(nickname))
    assert [(e, u) for e, u, _ in rows] == [
        (engine, unit) for unit in units for engine in (ENGINE_SIMPLE, ENGINE_BKT)
    ]
    bkt_values = [v for e, _, v in rows if e == ENGINE_BKT]
    se_params = bkt.bkt_params("sys_eq")
    li_params = bkt.bkt_params("linear_ineq")
    lf1 = _LF_FIRST_CORRECT
    se1 = bkt.update_mastery(0.5, True, se_params)
    li1 = bkt.update_mastery(0.4, True, li_params)  # 부등식 prior는 부등식 p_init
    lf2 = bkt.update(lf1, False, "linear_fn")  # 일차 prior는 일차 값(다른 단원 값이 아니다)
    se2 = bkt.update_mastery(se1, True, se_params)  # 연립 prior는 연립 값
    assert bkt_values == [pytest.approx(v, abs=1e-12) for v in (lf1, se1, li1, lf2, se2)]
    # 단원별 숙련도 표(S46)도 세 단원에 따로 있다 — simple 0.10 → 0.05 / 0.10 → 0.20 / 0.10
    assert asyncio.run(store.get_mastery(nickname, "linear_fn")) == pytest.approx(0.05)
    assert asyncio.run(store.get_mastery(nickname, "sys_eq")) == pytest.approx(0.20)
    assert asyncio.run(store.get_mastery(nickname, "linear_ineq")) == pytest.approx(0.10)


# ── 6. 틀린 설정 · 모르는 단원 ──────────────────────────────────────────────────


_GOOD = {"p_init": 0.2, "p_transit": 0.3, "p_guess": 0.2, "p_slip": 0.1}


@pytest.mark.parametrize(
    "body",
    [
        "schema: x\n",
        "units: {}\n",
        yaml.safe_dump({"units": {"linear_fn": {k: v for k, v in _GOOD.items() if k != "p_slip"}}}),
        yaml.safe_dump({"units": {"linear_fn": {**_GOOD, "p_forget": 0.0}}}),
        yaml.safe_dump({"units": {"linear_fn": {**_GOOD, "p_init": "0.2"}}}),
        yaml.safe_dump({"units": {"linear_fn": {**_GOOD, "p_init": True}}}),
        yaml.safe_dump({"units": {"linear_fn": {**_GOOD, "p_transit": 1.5}}}),
        yaml.safe_dump({"units": {"linear_fn": {**_GOOD, "p_guess": 0.5, "p_slip": 0.5}}}),
        "units:\n  linear_fn: 0.2\n",
    ],
    ids=[
        "no-units",
        "empty-units",
        "missing-key",
        "extra-key",
        "string-value",
        "bool-value",
        "out-of-range",
        "degenerate",
        "entry-not-mapping",
    ],
)
def test_broken_setting_stops(body: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "mastery_params.yaml"
    path.write_text(body, encoding="utf-8")
    monkeypatch.setattr(bkt, "PARAMS_PATH", path)
    with pytest.raises(ValueError):
        bkt.bkt_params("linear_fn")


def test_unknown_unit_stops() -> None:
    with pytest.raises(ValueError):
        bkt.bkt_params("geometry")
    with pytest.raises(ValueError):
        bkt_initial("geometry")
    with pytest.raises(ValueError):
        bkt.update(0.2, True, "geometry")
    with pytest.raises(ValueError):
        bkt.update(0.2, True, "mixed")  # 세션 단원 값은 파라미터 단원이 아니다(문항 단원을 넘긴다)


# ── 7. 코드 분기 0 ──────────────────────────────────────────────────────────────


def test_mastery_code_has_no_unit_branch() -> None:
    """숙련도 코드(`mastery/`)에 단원 이름 문자열과 `unit ==`·`unit !=` 비교가 없다(B6 = 설정)."""
    for path in sorted((_GOLDEN_SRC / "mastery").glob("*.py")):
        source = path.read_text(encoding="utf-8")
        code = "\n".join(
            line.split("#", 1)[0]
            for line in source.splitlines()
            if not line.lstrip().startswith("#")
        )
        # 문서 문자열 안의 설명은 세지 않는다 — 실행되는 문자열 리터럴만 본다
        code = re.sub(r'"""[\s\S]*?"""', "", code)
        for unit in problems.UNIT_PROBLEM_FILES:
            assert f'"{unit}"' not in code and f"'{unit}'" not in code, (path.name, unit)
        assert not re.search(r"\bunit\s*[!=]=", code), path.name
