"""S47 단원 혼동 지표(`golden.sim.metrics.unit_confusion`)와 러너 `--unit mixed`(인용 F-Q1).

무엇을 고정하는가(지시문 S47 할 일)
1. 낱말은 설정 파일에서 읽는다 — 파일을 바꾸면 세는 낱말도 바뀐다(코드에 낱말을 적어 두는 구현의 반례).
   S68R1: 설정 파일은 단원 폴더의 `glossary.md`다(core `golden.core.tutor.terms`) — 옛 단원 표
   `golden/tutor_glossary.yaml`을 지웠다(지우기 직전 글은 `characterization/glossary_legacy.json`).
2. 단원은 **문항**으로 정한다 — 연립 문항 튜터 발화의 일차함수 낱말, 일차함수 문항 튜터 발화의 연립
   낱말이 혼동이다. 자기 단원 낱말은 혼동이 아니다.
3. 부분 문자열 오탐을 막는다 — 일차함수 `대입`은 연립 `대입법` 안에 있다(LATER S43 넷째 줄).
   연립 문항의 "대입법"은 혼동이 아니고, "대입하면"은 혼동이다(설정 낱말 정의 그대로).
4. 판정 피드백(graded)은 보지 않는다(M1과 같은 범위) · 문항을 모르는 세션은 따로 센다.
5. 러너 `--unit mixed`는 서버 혼합 세션을 열고 서버가 내는 순서(번갈아)를 따른다 · 실행 메모에
   `unit=mixed` · `--personas P2,P4`와 세션 수 지정 · `run_meta.json`에 혼동 칸 ·
   `sim_report` 모양은 그대로(1단계 공유 계약).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from golden.core.loader import UNITS_DIR_ENV, load_all

from golden import problems
from golden.sim import metrics, run

_REPO = Path(__file__).resolve().parents[2]
_GLOSSARY = metrics.load_glossary()
_OLD_GLOSSARY = json.loads(
    (Path(__file__).resolve().parent / "characterization" / "glossary_legacy.json").read_text(
        encoding="utf-8"
    )
)["source_yaml"]


@pytest.fixture(autouse=True)
def _fresh_glossary() -> Iterator[None]:
    """설정 읽기 캐시를 테스트마다 비운다(경로를 바꿔 끼우는 테스트가 있다)."""
    metrics.load_glossary.cache_clear()
    yield
    metrics.load_glossary.cache_clear()


def _turn(text: str, kind: str = "tutor_turn") -> dict[str, Any]:
    return {"n": 1, "student": "학생", "tutor": text, "kind": kind, "correct": False}


def _session(problem_id: str | None, *texts: str, graded: str = "") -> dict[str, Any]:
    turns = [_turn(t) for t in texts]
    if graded:
        turns.append(_turn(graded, "graded"))
    return {"persona": "P2", "problem_id": problem_id, "turns": turns}


_UNITS = {"LF-01": "linear_fn", "LF-02": "linear_fn", "SE-01": "sys_eq", "SE-02": "sys_eq"}


# ── 1. 설정 파일에서 읽는다 ─────────────────────────────────────────────────


def test_glossary_comes_from_the_unit_folders() -> None:
    # S68R1: 단원 폴더의 `glossary.md`(core `terms`) — 지운 옛 표와 단원·낱말이 같다(순서는 폴더 이름 순)
    expected = {u: tuple(e["terms"]) for u, e in _OLD_GLOSSARY["units"].items()}
    assert not hasattr(metrics, "GLOSSARY_PATH") and not hasattr(metrics, "parse_glossary")
    assert not (_REPO / "golden" / "tutor_glossary.yaml").exists()
    assert {u: t for u, t in metrics.load_glossary().items() if u in expected} == expected
    assert list(metrics.load_glossary()) == list(load_all())  # 단원 집합·순서 = 단원 폴더


def _write_unit(root: Path, name: str, words: list[str]) -> None:
    """임시 단원 폴더 하나 — 이 지표가 읽는 두 파일(`unit.yaml`·`glossary.md`)만 쓴다."""
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "unit.yaml").write_text(f"unit_id: {name}\nname_ko: {name}\n", encoding="utf-8")
    body = "".join(f"- {w}\n" for w in words)
    (folder / "glossary.md").write_text(f"# 용어\n\n{body}", encoding="utf-8")


def test_changing_the_glossary_files_changes_the_counted_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_unit(tmp_path, "linear_fn", ["증가"])
    _write_unit(tmp_path, "sys_eq", ["소거"])
    monkeypatch.setenv(UNITS_DIR_ENV, str(tmp_path))
    glossary = metrics.load_glossary()
    assert glossary == {"linear_fn": ("증가",), "sys_eq": ("소거",)}
    sessions = [_session("SE-01", "기울기가 증가하나요?"), _session("LF-01", "소거해 볼까요?")]
    result = metrics.unit_confusion(sessions, _UNITS, glossary)
    # 설정에 없는 `기울기`는 세지 않고, 설정의 `증가`·`소거`만 센다
    assert result["by_term"] == {"소거": 1, "증가": 1} and result["sessions"] == 2


@pytest.mark.parametrize(
    "words",
    [None, [], ["기울기", " "]],
    ids=["no-units", "empty-terms", "blank-term"],
)
def test_broken_glossary_stops_instead_of_counting_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, words: list[str] | None
) -> None:
    # S68R1: 옛 yaml 표 검사(`parse_glossary`)와 같은 세 경우 — 단원 0개 · 낱말 없음 · 빈 낱말은 멈춘다
    if words is not None:
        _write_unit(tmp_path, "linear_fn", words)
    monkeypatch.setenv(UNITS_DIR_ENV, str(tmp_path))
    with pytest.raises(ValueError):
        metrics.load_glossary()


# ── 2·3. 단원별 · 부분 문자열 오탐 ───────────────────────────────────────────


def test_foreign_terms_are_the_other_units_words() -> None:
    # S59: 세 단원 — 다른 두 단원의 낱말을 합친 것(세 단원 사이에 겹치는 낱말은 없다)
    # S73: 단원 수를 고정하지 않는다 — 단원마다 나머지 단원 낱말 전부(단원 사이에 겹치는 낱말은 없다)
    for unit, words in _GLOSSARY.items():
        others = {w for u, ws in _GLOSSARY.items() if u != unit for w in ws}
        assert not set(words) & others and set(metrics.foreign_terms(unit, _GLOSSARY)) == others
    with pytest.raises(ValueError):
        metrics.foreign_terms("geometry", _GLOSSARY)


def test_word_in_both_units_is_not_confusion() -> None:
    glossary = {"a": ("공통", "가"), "b": ("공통", "나")}
    assert metrics.foreign_terms("a", glossary) == ("나",)


@pytest.mark.parametrize(
    ("unit", "text", "hits"),
    [
        # 부분 문자열 반례: 연립 `대입법` 안의 `대입`은 혼동이 아니다(공백·조사가 있어도)
        ("sys_eq", "대입법으로 풀어 볼까요?", []),
        ("sys_eq", "대 입 법을 써 보면 어때요?", []),
        # 설정 낱말 `대입` 그 자체(대입법이 아닌 자리)는 혼동이다
        ("sys_eq", "x에 2를 대입하면 어떻게 될까요?", ["대입"]),
        ("sys_eq", "대입법 말고 x에 3을 대입해 볼까요?", ["대입"]),
        ("sys_eq", "기울기는 얼마일까요?", ["기울기"]),
        ("sys_eq", "y절편을 먼저 볼까요?", ["절편"]),
        ("sys_eq", "가감법으로 x를 없애 볼까요?", []),
        # 일차함수 문항: 자기 단원 `대입`은 혼동이 아니고, 연립 낱말은 혼동이다
        ("linear_fn", "x에 2를 대입해 볼까요?", []),
        ("linear_fn", "가감법을 써 볼까요?", ["가감법"]),
        ("linear_fn", "대입법을 떠올려 봐요", ["대입법"]),
        ("linear_fn", "두 식을  모두 만족하는값을 찾아요", ["두 식을 모두 만족하는 값"]),
        ("linear_fn", "기울기와 절편을 봐요", []),
    ],
)
def test_term_hits(unit: str, text: str, hits: list[str]) -> None:
    assert metrics.term_hits(text, unit, _GLOSSARY) == hits


def test_unit_confusion_counts_sessions_and_turns_by_problem_unit() -> None:
    sessions = [
        _session("SE-01", "기울기는요?", "대입법으로 풀어 봐요"),  # 1턴 혼동
        _session("SE-02", "가감법을 써 봐요", graded="기울기 피드백은 보지 않는다"),  # 0
        _session("LF-01", "대입법으로 풀어요?", "순서쌍으로 써요"),  # 2턴 혼동
        _session("LF-02", "기울기를 봐요"),  # 0(자기 단원)
        _session(None),  # 문항을 모른다(크래시 등)
        _session("ZZ-99", "기울기"),  # 표에 없는 문항
    ]
    result = metrics.unit_confusion(sessions, _UNITS, _GLOSSARY)
    assert (result["sessions"], result["turns"]) == (2, 3)
    assert (result["checked_sessions"], result["checked_turns"]) == (4, 6)
    assert result["unknown_unit_sessions"] == 2
    assert result["by_unit"]["sys_eq"] == {
        "checked_sessions": 2,
        "checked_turns": 3,
        "sessions": 1,
        "turns": 1,
    }
    assert result["by_unit"]["linear_fn"]["sessions"] == 1
    assert result["by_unit"]["linear_fn"]["turns"] == 2
    assert result["by_term"] == {"기울기": 1, "대입법": 1, "순서쌍": 1}
    assert result["problem_ids"] == ["LF-01", "SE-01"]
    assert result["threshold"] == "기록만"


def test_unit_confusion_on_empty_input_is_zero_with_zero_denominator() -> None:
    result = metrics.unit_confusion([], _UNITS, _GLOSSARY)
    assert result["sessions"] == 0 and result["checked_sessions"] == 0


def test_unit_map_follows_problems_unit_of() -> None:
    mapping = run.unit_by_problem()
    assert mapping["LF-01"] == "linear_fn" and mapping["SE-01"] == "sys_eq"
    assert len(mapping) == sum(len(problems.load_problems(u)) for u in load_all())


def test_confusion_does_not_change_blocking_metrics() -> None:
    """혼동은 기록만 — 혼동 세션이 있어도 M1~M5 판정과 차단 목록은 같다."""
    clean = {**_session("SE-01", "어디가 막혔어요?"), "http_status": 200}
    confused = {**_session("SE-01", "기울기를 봐요?"), "http_status": 200}
    assert metrics.compute([clean]) == metrics.compute([confused])
    assert metrics.blocking_failures(metrics.compute([confused])) == metrics.blocking_failures(
        metrics.compute([clean])
    )


# ── 5. 러너 --unit mixed ────────────────────────────────────────────────────


def test_runner_unit_choices_and_mixed_bank() -> None:
    # S59: 세 번째 단원 · 혼합 은행 = 세 단원 30문항씩
    # S68: 단원은 폴더 이름 순(`load_all`) — 옛 표 순(linear_fn·sys_eq·linear_ineq)에서 순서만 바뀌었다
    assert run.unit_choices() == (*load_all(), "mixed")  # S73: 폴더가 늘면 는다
    # S64R: 혼합 은행 = 단원 폴더 전부의 30문항씩(DESIGN 3절 · 넷째 단원부터 혼합에 든다)
    # S77: 단원마다 문항 수가 다르다(4단계 60 · 일차함수 30) — 혼합 은행 = 단원 폴더 문항 전부
    assert len(run.session_bank("mixed")) == sum(len(problems.load_problems(u)) for u in load_all())
    assert set(run.session_bank("sys_eq")) == {p["id"] for p in problems.load_problems("sys_eq")}


def test_mixed_60_sessions_plan() -> None:
    """혼합 P2·P4 60세션(런북 블록 R) = --sessions 120 --personas P2,P4 --unit mixed --problems 30."""
    plan = run.make_plan(min(120, 2 * 30), ["P2", "P4"], 30)
    assert (plan.rounds, plan.per_round, plan.sessions) == (1, 30, 60)


def test_runner_rejects_unknown_unit(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        run.main(
            ["--out-dir", str(tmp_path), "--unit", "geometry"], environ={"GOLDEN_FAKE_LLM": "1"}
        )


def test_runner_mixed_follows_server_order_and_records_confusion(tmp_path: Path) -> None:
    argv = ["--out-dir", str(tmp_path), "--date", "2026-12-02", "--problems", "5"]
    argv += ["--personas", "P2,P4", "--unit", "mixed"]
    assert run.main(argv, environ={"GOLDEN_FAKE_LLM": "1"}) == 0
    rows = [
        json.loads(line)
        for line in (tmp_path / run.SESSIONS_FILE).read_text(encoding="utf-8").splitlines()
    ]
    # 서버(problems.pick)가 내는 순서 그대로 — 단원 폴더 이름 순 순환(S59 · S64R: 구성원 = 폴더 전부)
    members = problems.session_units("mixed")
    banks = {u: problems.load_problems(u) for u in members}
    expected = [banks[members[c % len(members)]][c // len(members)]["id"] for c in range(5)]
    assert [(r["persona"], r["problem_id"]) for r in rows] == [
        (p, pid) for p in ("P2", "P4") for pid in expected
    ]
    assert all(r["http_status"] == 200 for r in rows)
    meta = json.loads((tmp_path / run.META_FILE).read_text(encoding="utf-8"))
    assert "unit=mixed" in meta["notes"] and meta["planned_sessions"] == 10
    assert meta["personas"] == ["P2", "P4"]
    confusion = meta["unit_confusion"]
    assert confusion["checked_sessions"] == 10 and confusion["unknown_unit_sessions"] == 0
    # 단원별 세션 수 = 페르소나 2 × (5문항 중 그 단원 차례 수) — 이름이 아니라 순환 규칙으로 센다
    for k, unit in enumerate(members):
        turns = sum(1 for c in range(5) if c % len(members) == k)
        assert (
            confusion["by_unit"].get(unit, {"checked_sessions": 0})["checked_sessions"] == 2 * turns
        )
    # 같은 기록으로 다시 세면 같은 숫자다(순수 함수 · 단원은 문항으로)
    again = metrics.unit_confusion(rows, run.unit_by_problem(), metrics.load_glossary())
    assert again == confusion
    # sim_report 모양은 1단계 공유 계약 그대로(혼동 칸은 run_meta에만)
    report = json.loads((tmp_path / run.REPORT_FAKE).read_text(encoding="utf-8"))
    assert "unit_confusion" not in report and report["sessions"] == 10
