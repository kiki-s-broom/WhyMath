"""S58 범위 답 단원(일차부등식) 확정 — `golden.content.review --spec spec_linear_ineq.yaml`(인용 F-Q2).

무엇을 고정하는가(지시문 S58 할 일 ① · S39 절차를 range 답 유형에)
1. 경로는 스펙의 단원에서 — 후보·보고·판정은 연립이 2단계 경로(`content/`) 그대로, 일차부등식은
   `content/linear_ineq/`. 확정 파일은 어느 단원이든 단원 폴더(`units/<unit>/problems.json`·
   `problems_provenance.json` · S68R1 — 옛 `data/problems_<unit>.json` 사본은 지웠다).
2. 문항 모양: `LI-01`부터 · `answer`는 `x <op> <정수>`(ASCII 부등호 · 공백 하나씩) ·
   `answer_kind=range` · `concept=[9수02-12]` · `inequality` 칸 · `source` `pipeline:`.
3. 고르기: 합의 통과 → 살린 불일치(각각 cand_id 순) · 같은 조합(`combo_key(cand, "range")`) 건너뜀 ·
   힌트가 경계값과 값이 같은 수(부호 포함)를 말하면 건너뜀 · 확정 직전 V2 재검산.
4. `validate_problems`의 range 검사 · 판정 파일 읽기는 S39 그대로 · CLI 덮어쓰기 거부 ·
   사이드카의 정답 부등호 분포 기록(강제하지 않음).
입력은 S57 실제 산출물(`golden/content/linear_ineq/`)과 합성 판정 파일이다. LLM을 부르지 않는다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from golden.content.spec import REPO_ROOT, SPEC_PATH, Spec, load_spec
from golden.content.verify import combo_key

from golden.content import review as rv

_LI_SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_linear_ineq.yaml"


def _spec() -> Spec:
    return load_spec(_LI_SPEC_PATH)


def _real() -> tuple[list[dict[str, Any]], set[str], set[str]]:
    """S57 실제 후보·검증 보고 — (후보, 합의 통과 ID, 불일치 ID)."""
    paths = rv.unit_paths(_spec())
    reviewed = json.loads(paths.report.read_text(encoding="utf-8"))["reviewed"]
    consensus = {cid for cid, v in reviewed.items() if v["bucket"] == "consensus"}
    disagree = {cid for cid, v in reviewed.items() if v["bucket"] == "disagree"}
    return rv.load_candidates(paths.candidates), consensus, disagree


def _by_id(cid: str) -> dict[str, Any]:
    cands, _, _ = _real()
    return dict(next(c for c in cands if c["cand_id"] == cid))


def _small_spec(targets: dict[int, int]) -> Spec:
    spec = _spec()
    raw = dict(spec.raw) | {"difficulty": targets, "count": sum(targets.values())}
    return Spec(raw=raw, path=spec.path)


# ── 경로 ────────────────────────────────────────────────────────────────────


def test_sys_eq_paths_stay_the_phase2_defaults() -> None:
    paths = rv.unit_paths(load_spec(SPEC_PATH))
    unit_dir = REPO_ROOT / "src" / "backend" / "golden" / "units" / "sys_eq"
    assert paths == rv.UnitPaths(
        rv.CANDIDATES_PATH,
        rv.REPORT_PATH,
        rv.DECISIONS_PATH,
        unit_dir / "problems.json",
        unit_dir / "problems_provenance.json",
    )
    assert not hasattr(rv, "PROBLEMS_PATH") and not hasattr(rv, "PROVENANCE_PATH")
    assert rv.id_prefix(load_spec(SPEC_PATH)) == "SE-"


def test_linear_ineq_paths_come_from_the_unit() -> None:
    paths = rv.unit_paths(_spec())
    unit_dir = REPO_ROOT / "golden" / "content" / "linear_ineq"
    assert paths.candidates == unit_dir / "candidates.jsonl"
    assert paths.report == unit_dir / "verify_report.json"
    assert paths.decisions == unit_dir / "review_decisions.txt"
    assert (
        paths.problems
        == REPO_ROOT / "src" / "backend" / "golden" / "units" / "linear_ineq" / "problems.json"
    )
    assert (
        paths.provenance
        == REPO_ROOT
        / "src"
        / "backend"
        / "golden"
        / "units"
        / "linear_ineq"
        / "problems_provenance.json"
    )
    assert rv.id_prefix(_spec()) == "LI-"


# ── 답 꼴 ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("x <= -5", "x <= -5"),
        ("x≤-5", "x <= -5"),
        ("x ≥ 4", "x >= 4"),
        ("x>  07", "x > 7"),
        ("x \\leq 3", "x <= 3"),
    ],
)
def test_canonical_range(text: str, expected: str) -> None:
    assert rv.canonical_range(text) == expected


@pytest.mark.parametrize("text", ["3 < x", "1 < x < 3", "y > 2", "x = 3", "x > 1.5"])
def test_canonical_range_rejects_other_shapes(text: str) -> None:
    with pytest.raises(ValueError, match="꼴이 아님"):
        rv.canonical_range(text)


# ── 힌트(경계값 · 부호 포함) ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("hint", "answer", "leaks"),
    [
        ("양변에서 $-5$를 보세요.", "x <= -5", True),
        ("양변에서 5를 빼 보세요.", "x <= -5", False),  # 5는 -5가 아니다
        ("$-5$를 옮겨 보세요.", "x > 5", False),
        ("$5$를 옮겨 보세요.", "x > 5", True),
        ("$10/2$을 보세요.", "x > 5", True),  # 값이 같으면 걸린다
        ("$15$를 보세요.", "x > 5", False),  # 15는 5가 아니다
    ],
)
def test_hint_leak_uses_the_boundary_with_sign(hint: str, answer: str, leaks: bool) -> None:
    cand = {"hint1": hint, "answer": answer}
    assert rv.hint_leaks_answer(cand, "range") is leaks


# ── 고르기(실제 S57 후보) ────────────────────────────────────────────────────


def test_consensus_only_skips_hint_leak_and_reports_shortfall() -> None:
    cands, consensus, _ = _real()
    sel = rv.select(cands, consensus, set(), _spec())
    assert sel.skipped == [("A-039", "힌트가 정답 성분을 말한다")]  # 힌트 6 = 경계 6
    assert sel.by_source == {"consensus": 15, "saved": 0}
    assert sel.shortfall == {1: 3, 2: 8, 3: 4}


def test_all_rescued_fills_30_and_skips_duplicate_a032() -> None:
    cands, consensus, disagree = _real()
    sel = rv.select(cands, consensus, disagree, _spec())
    assert len(sel.chosen) == 30 and sel.shortfall == {}
    assert ("A-032", "이미 고른 문항과 식이 같다") in sel.skipped  # A-004와 같은 조합
    ids = {c["cand_id"] for c in sel.chosen}
    assert "A-004" in ids and "A-032" not in ids
    problems = rv.to_problems(sel.chosen, _spec())
    assert rv.validate_problems(problems, _spec()) == []


def test_a008_a022_same_combo_keeps_consensus_across_levels() -> None:
    a008, a022 = _by_id("A-008"), _by_id("A-022")
    assert combo_key(a008, "range") == combo_key(a022, "range")
    assert a008["difficulty"] != a022["difficulty"]
    sel = rv.select([a022, a008], {"A-008"}, {"A-022"}, _small_spec({1: 1, 2: 1}))
    assert [c["cand_id"] for c in sel.chosen] == ["A-008"]
    assert ("A-022", "이미 고른 문항과 식이 같다") in sel.skipped


def test_unsaved_disagree_is_never_chosen() -> None:
    cands, consensus, _ = _real()
    sel = rv.select(cands, consensus, {"A-002"}, _spec())
    assert "A-002" in {c["cand_id"] for c in sel.chosen}
    assert not {"A-004", "A-007"} & {c["cand_id"] for c in sel.chosen}


# ── 문항 모양 · 재검산 ──────────────────────────────────────────────────────


def _full() -> list[dict[str, Any]]:
    cands, consensus, disagree = _real()
    return rv.to_problems(rv.select(cands, consensus, disagree, _spec()).chosen, _spec())


def test_problem_rows_have_the_range_shape() -> None:
    problems = _full()
    assert [p["id"] for p in problems] == [f"LI-{n:02d}" for n in range(1, 31)]
    first = problems[0]
    assert list(first) == [
        "id",
        "stem",
        "answer",
        "answer_kind",
        "hint1",
        "concept",
        "source",
        "unit",
        "inequality",
        "difficulty",
        "misconception_ids",
        "cand_id",
    ]
    assert first["cand_id"] == "A-001" and first["answer"] == "x <= -5"
    assert first["inequality"] == "x + 9 <= 4" and first["unit"] == "linear_ineq"
    assert first["source"] == "pipeline:deepseek/deepseek-v4.1-flash:A-001"
    for p in problems:
        assert p["answer_kind"] == "range" and p["concept"] == "[9수02-12]"
        assert rv.canonical_range(p["answer"]) == p["answer"]
    # 난이도 순 → cand_id 순
    assert [p["difficulty"] for p in problems] == sorted(p["difficulty"] for p in problems)


def test_answer_text_is_canonicalized_not_rewritten() -> None:
    cand = _by_id("A-001") | {"answer": "x≤-5"}
    row = rv.problem_row(cand, _spec(), "LI-01")
    assert row["answer"] == "x <= -5" and row["stem"] == _by_id("A-001")["stem"]


def test_v2_recheck_refuses_a_wrong_answer() -> None:
    bad = _by_id("A-001") | {"answer": "x <= -4"}
    with pytest.raises(ValueError, match="재검산 실패"):
        rv.to_problems([bad], _spec())


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda ps: ps.pop(), "문항 수"),
        (lambda ps: ps[1].update(id=ps[0]["id"]), "ID 중복"),
        (lambda ps: ps[0].update(id="SE-01"), "ID 접두가 LI-"),
        (lambda ps: ps[0].update(answer_kind="pair"), "range가 아님"),
        (lambda ps: ps[0].update(answer="x<=-5"), "'x 부등호 정수'가 아님"),
        (lambda ps: ps[0].update(answer="x ≤ -5"), "'x 부등호 정수'가 아님"),
        (lambda ps: ps[0].update(answer="x <= 5/2"), "'x 부등호 정수'가 아님"),
        (lambda ps: ps[0].pop("inequality"), "inequality가 없음"),
        (lambda ps: ps[0].update(source="hand:A-001"), "pipeline:"),
        (lambda ps: ps[0].update(hint1="답은 $-5$ 근처입니다."), "힌트에 정답 성분"),
        (lambda ps: ps[0].update(answer="x <= -4"), "재검산"),
        (lambda ps: ps[0].update(answer="x >= -5"), "재검산"),  # 방향만 반대
        (lambda ps: ps[0].update(inequality="1 < x < 3"), "재검산"),  # 두 겹
        (lambda ps: ps[0].update(inequality="x + y <= 4"), "재검산"),  # 다른 미지수
        (lambda ps: ps[0].update(difficulty=3), "난이도 분포"),
    ],
)
def test_validate_problems_catches(mutate: Any, needle: str) -> None:
    problems = _full()
    assert rv.validate_problems(problems, _spec()) == []
    mutate(problems)
    found = rv.validate_problems(problems, _spec())
    assert any(needle in f for f in found), found


# ── 판정 파일(S39 그대로) ───────────────────────────────────────────────────


def test_decisions_parsing_is_reused_with_the_unit_disagreements() -> None:
    _, _, disagree = _real()
    text = "시작: 2026-12-04T10:00:00+09:00\n종료: 2026-12-04T10:21:00+09:00\n살림: A-002 B-005\n"
    d = rv.parse_decisions(text, disagree)
    assert d.saved == {"A-002", "B-005"} and d.minutes == 21.0
    with pytest.raises(rv.DecisionError, match="불일치 묶음에 없는 ID"):
        rv.parse_decisions(text + "살림: A-001\n", disagree)  # A-001은 합의 통과


# ── CLI ─────────────────────────────────────────────────────────────────────


def _decisions(tmp_path: Path, saved: set[str]) -> Path:
    path = tmp_path / "review_decisions.txt"
    path.write_text(
        "시작: 2026-12-04T10:00:00+09:00\n종료: 2026-12-04T10:24:00+09:00\n"
        f"살림: {' '.join(sorted(saved))}\n",
        encoding="utf-8",
    )
    return path


def test_cli_writes_linear_ineq_and_records_sign_distribution(tmp_path: Path) -> None:
    _, _, disagree = _real()
    out, prov = tmp_path / "p.json", tmp_path / "prov.json"
    argv = ["--spec", str(_LI_SPEC_PATH), "--decisions", str(_decisions(tmp_path, disagree))]
    argv += ["--out", str(out), "--provenance", str(prov)]
    assert rv.main(argv) == 0
    problems = json.loads(out.read_text("utf-8"))
    assert rv.validate_problems(problems, _spec()) == []
    meta = json.loads(prov.read_text("utf-8"))
    assert meta["corpus_name"] == "problems_linear_ineq" and meta["record_count"] == 30
    assert (meta["license"], meta["source_type"], meta["generation_type"]) == (
        "WHYMATH_GENERATED",
        "자체생성",
        "FULLY_GENERATED",
    )
    status = meta["review_status"]
    assert status["kiki_review_minutes"] == 24.0 and status["kiki_review_cap_minutes"] == 30
    assert status["chosen_from_consensus"] == 15 and status["chosen_from_saved"] == 15
    assert status["saved_disagree"] == len(disagree) and status["shortfall_by_difficulty"] == {}
    assert meta["answer_signs_target"] == {"<": 8, ">": 7, "≤": 8, "≥": 7}
    assert meta["answer_signs"] == rv.answer_sign_counts(problems)
    assert sum(meta["answer_signs"].values()) == 30
    assert rv.main(argv) == 2  # 이미 있으면 덮어쓰지 않는다
    assert rv.main([*argv, "--force"]) == 0


def test_cli_consensus_only_writes_what_it_has(tmp_path: Path) -> None:
    out, prov = tmp_path / "p.json", tmp_path / "prov.json"
    argv = ["--spec", str(_LI_SPEC_PATH), "--decisions", str(_decisions(tmp_path, set()))]
    argv += ["--out", str(out), "--provenance", str(prov)]
    assert rv.main(argv) == 0
    assert len(json.loads(out.read_text("utf-8"))) == 15
    status = json.loads(prov.read_text("utf-8"))["review_status"]
    assert status["shortfall_by_difficulty"] == {"1": 3, "2": 8, "3": 4}


def test_cli_refuses_to_write_when_v2_fails(tmp_path: Path) -> None:
    cands, _, disagree = _real()
    broken = [c | {"answer": "x <= -4"} if c["cand_id"] == "A-001" else c for c in cands]
    src = tmp_path / "cands.jsonl"
    src.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in broken), "utf-8")
    out, prov = tmp_path / "p.json", tmp_path / "prov.json"
    argv = ["--spec", str(_LI_SPEC_PATH), "--decisions", str(_decisions(tmp_path, disagree))]
    argv += ["--candidates", str(src), "--out", str(out), "--provenance", str(prov)]
    with pytest.raises(ValueError, match="A-001 재검산 실패"):
        rv.main(argv)
    assert not out.exists() and not prov.exists()


def test_sys_eq_provenance_has_no_range_fields() -> None:
    meta = json.loads(rv.unit_paths(load_spec(SPEC_PATH)).provenance.read_text(encoding="utf-8"))
    assert meta["corpus_name"] == "problems_sys_eq"
    assert "answer_signs" not in meta
