"""S39 불일치 검토 반영 · 30개 확정 — `golden.content.review`(인용 F-Q2).

무엇을 고정하는가(지시문 S39 할 일 2~3)
1. Kiki 판정 파일: 시작·종료 시각(시간대 포함) 필수 · 불일치 밖 ID·살림/탈락 겹침은 거부.
2. 고르는 순서: 합의 통과 → 살린 불일치, 각각 cand_id 순 · 난이도별 목표 수 · 같은 식 중복 건너뜀
   (합의 통과 쪽이 남는다) · 힌트가 정답 성분과 값이 같은 수를 말하면 건너뜀 · 모자라면 부족 수.
3. 문항 모양: SE-01부터 · answer "(a, b)" · answer_kind pair · source pipeline: · 확정 직전 재검산.
4. 확정 파일 검사 `validate_problems`(스키마 테스트가 쓴다) · CLI가 덮어쓰지 않음.
실제 LLM을 부르지 않는다(이 모듈은 LLM을 쓰지 않는다).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from golden.content.spec import SPEC_PATH, Spec, load_spec

from golden.content import review as rv


def _spec() -> Spec:
    return load_spec(SPEC_PATH)


def _cand(cid: str, level: int, x: int, y: int, **over: Any) -> dict[str, Any]:
    """해 (x, y)인 합성 후보 — x + y = s, x - y = d."""
    base: dict[str, Any] = {
        "cand_id": cid,
        "unit": "sys_eq",
        "stem": f"다음 연립방정식을 푸시오. $x+y={x + y}$, $x-y={x - y}$",
        "equations": [f"x + y - ({x + y})", f"x - y - ({x - y})"],
        "answer": [str(x), str(y)],
        "difficulty": level,
        "misconception_ids": ["M0029"],
        "situation": "",
        "hint1": "두 식을 더하면 한 미지수가 사라집니다.",
        "gen_model": "gen-a" if cid.startswith("A") else "gen-b",
    }
    base.update(over)
    return base


DECISION_TEXT = """# S39 Kiki 판정
시작: 2026-12-01T10:00:00+09:00
종료: 2026-12-01T10:27:30+09:00
살림: A-002 B-003
탈락: A-004
"""


# ── 판정 파일 ───────────────────────────────────────────────────────────────


def test_parse_decisions_reads_times_and_lists() -> None:
    d = rv.parse_decisions(DECISION_TEXT, {"A-002", "B-003", "A-004"})
    assert d.saved == {"A-002", "B-003"} and d.rejected == {"A-004"}
    assert d.minutes == 27.5


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("종료: 2026-12-01T10:20:00+09:00\n살림: A-002", "시작 시각이 없다"),
        ("시작: 2026-12-01T10:00:00\n종료: 2026-12-01T10:20:00\n", "시간대"),
        ("시작: 2026-12-01T10:30:00+09:00\n종료: 2026-12-01T10:00:00+09:00\n", "앞이다"),
        (DECISION_TEXT + "살림: A-099\n", "불일치 묶음에 없는 ID"),
        (DECISION_TEXT + "탈락: A-002\n", "함께 있는 ID"),
    ],
)
def test_parse_decisions_rejects_bad_files(text: str, needle: str) -> None:
    with pytest.raises(rv.DecisionError, match=needle):
        rv.parse_decisions(text, {"A-002", "B-003", "A-004"})


def test_ids_on_lines_after_label_belong_to_that_list() -> None:
    # S58 실측 모양 — "살림:" 뒤가 비고 ID가 다음 줄부터 한 줄에 하나씩
    text = (
        "시작: 2026-12-01T10:00+09:00\n종료: 2026-12-01T10:20+09:00\n"
        "살림: \nA-002\nB-003\n탈락:\nA-004"
    )
    d = rv.parse_decisions(text, {"A-002", "B-003", "A-004"})
    assert d.saved == {"A-002", "B-003"} and d.rejected == {"A-004"}


@pytest.mark.parametrize(
    "text",
    [
        # 목록 줄이 나오기 전의 ID
        "A-002\n시작: 2026-12-01T10:00+09:00\n종료: 2026-12-01T10:20+09:00\n",
        # 시각 줄 바로 뒤의 ID(살림:을 빠뜨림)
        "시작: 2026-12-01T10:00+09:00\n종료: 2026-12-01T10:20+09:00\nA-002\n",
    ],
)
def test_ids_outside_any_list_stop_instead_of_dropping(text: str) -> None:
    with pytest.raises(rv.DecisionError, match="줄 밖에 있는 ID"):
        rv.parse_decisions(text, {"A-002"})


def test_equal_start_and_end_is_measurement_failure_not_zero() -> None:
    text = "시작: 2026-12-01T20:08+09:00\n종료: 2026-12-01T20:08+09:00\n살림: A-002\n"
    d = rv.parse_decisions(text, {"A-002"})
    assert d.minutes is None  # 0분(=상한 안 통과)으로 읽히면 안 된다


# ── 힌트 ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("hint", "answer", "leaks"),
    [
        ("양변에 $6$을 곱해 보세요.", ["8", "6"], True),  # 우연히 같은 값도 걸린다(글자 그대로)
        ("괄호 앞의 $-3$을 곱해 보세요.", ["3", "-2"], False),  # -3은 3이 아니다
        ("괄호 앞의 $-2$를 곱해 보세요.", ["3", "-2"], True),
        ("$1/2$을 없애 보세요.", ["1/2", "4"], True),
        ("$12$와 $3$을 비교해 보세요.", ["1", "2"], False),  # 12는 1도 2도 아니다
    ],
)
def test_hint_leak_compares_values(hint: str, answer: list[str], leaks: bool) -> None:
    cand = _cand("A-001", 1, 1, 1, hint1=hint, answer=answer)
    assert rv.hint_leaks_answer(cand) is leaks


# ── 고르기 ──────────────────────────────────────────────────────────────────


def _small_spec(targets: dict[int, int]) -> Spec:
    spec = _spec()
    raw = dict(spec.raw) | {"difficulty": targets, "count": sum(targets.values())}
    return Spec(raw=raw, path=spec.path)


def test_select_consensus_first_then_saved_in_id_order() -> None:
    cands = [
        _cand("A-003", 1, 3, 1),
        _cand("B-001", 1, 4, 1),
        _cand("A-001", 1, 5, 1),
        _cand("A-002", 2, 6, 1),
    ]
    sel = rv.select(cands, {"A-003", "A-002"}, {"B-001", "A-001"}, _small_spec({1: 2, 2: 1}))
    assert [c["cand_id"] for c in sel.chosen] == ["A-002", "A-003", "A-001"]
    assert sel.shortfall == {} and sel.by_source == {"consensus": 2, "saved": 1}


def test_duplicate_keeps_consensus_even_across_levels() -> None:
    saved_dup = _cand("A-001", 1, 3, 1)  # 난이도 1 · 살린 불일치
    cons = _cand("A-009", 2, 3, 1)  # 같은 식 · 난이도 2 · 합의 통과
    sel = rv.select([saved_dup, cons], {"A-009"}, {"A-001"}, _small_spec({1: 1, 2: 1}))
    assert [c["cand_id"] for c in sel.chosen] == ["A-009"]
    assert ("A-001", "이미 고른 문항과 식이 같다") in sel.skipped
    assert sel.shortfall == {1: 1}


def test_hint_leak_is_skipped_and_shortfall_reported() -> None:
    leak = _cand("A-001", 1, 6, 2, hint1="양변에 $6$을 곱해 보세요.")
    sel = rv.select([leak], {"A-001"}, set(), _small_spec({1: 1, 2: 1}))
    assert sel.chosen == [] and sel.shortfall == {1: 1, 2: 1}
    assert sel.skipped == [("A-001", "힌트가 정답 성분을 말한다")]


def test_unsaved_disagree_is_never_chosen() -> None:
    cands = [_cand("A-001", 1, 3, 1), _cand("A-002", 1, 4, 1)]
    sel = rv.select(cands, set(), {"A-002"}, _small_spec({1: 2}))
    assert [c["cand_id"] for c in sel.chosen] == ["A-002"]


# ── 문항 모양 · 검사 ────────────────────────────────────────────────────────


def _full_set() -> tuple[list[dict[str, Any]], Spec]:
    spec = _spec()
    cands: list[dict[str, Any]] = []
    n = 0
    for level, need in spec.difficulty.items():
        for _ in range(need):
            n += 1
            cands.append(_cand(f"A-{n:03d}", level, n + 10, n))
    return cands, spec


def test_to_problems_shape_and_validate_clean() -> None:
    cands, spec = _full_set()
    problems = rv.to_problems(cands, spec)
    assert [p["id"] for p in problems][:2] == ["SE-01", "SE-02"]
    first = problems[0]
    assert first["answer"] == "(11, 1)" and first["answer_kind"] == "pair"
    assert first["source"] == "pipeline:gen-a:A-001" and first["unit"] == "sys_eq"
    assert first["concept"] == "[9수02-13]"
    assert rv.validate_problems(problems, spec) == []


def test_graph_stem_gets_graph_standard() -> None:
    cand = _cand("B-001", 1, 1, 5, stem="일차함수 $y=2x+3$의 그래프와 교점을 구하시오.")
    assert rv.concept_of(cand) == "[9수02-18]"


def test_to_problems_rechecks_math_before_writing() -> None:
    bad = _cand("A-001", 1, 3, 1, answer=["1", "3"])
    with pytest.raises(ValueError, match="재검산 실패"):
        rv.to_problems([bad], _spec())


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda ps: ps.pop(), "문항 수"),
        (lambda ps: ps[1].update(id=ps[0]["id"]), "ID 중복"),
        (lambda ps: ps[0].update(answer_kind="number"), "pair가 아님"),
        (lambda ps: ps[0].update(equations=ps[0]["equations"][:1]), "equations가 2개가 아님"),
        (lambda ps: ps[0].update(answer="11, 1"), "(a, b)가 아님"),
        (lambda ps: ps[0].update(source="hand:A-001"), "pipeline:"),
        (lambda ps: ps[0].update(hint1="$11$을 먼저 보세요."), "힌트에 정답 성분"),
        (lambda ps: ps[0].update(answer="(1, 11)"), "재검산"),
        (lambda ps: ps[0].update(difficulty=3), "난이도 분포"),
    ],
)
def test_validate_problems_catches(mutate: Any, needle: str) -> None:
    cands, spec = _full_set()
    problems = rv.to_problems(cands, spec)
    mutate(problems)
    found = rv.validate_problems(problems, spec)
    assert any(needle in f for f in found), found


# ── CLI ─────────────────────────────────────────────────────────────────────


def test_cli_writes_problems_and_provenance_and_refuses_overwrite(tmp_path: Path) -> None:
    cands, spec = _full_set()
    src = tmp_path / "cands.jsonl"
    src.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cands), "utf-8")
    reviewed = {c["cand_id"]: {"bucket": "consensus"} for c in cands[:20]}
    reviewed |= {c["cand_id"]: {"bucket": "disagree"} for c in cands[20:]}
    rep = tmp_path / "report.json"
    rep.write_text(json.dumps({"reviewed": reviewed}), "utf-8")
    saved = " ".join(c["cand_id"] for c in cands[20:])
    dec = tmp_path / "decisions.txt"
    dec.write_text(
        f"시작: 2026-12-01T10:00:00+09:00\n종료: 2026-12-01T10:25:00+09:00\n살림: {saved}\n",
        "utf-8",
    )
    out, prov = tmp_path / "p.json", tmp_path / "prov.json"
    argv = ["--decisions", str(dec), "--report", str(rep), "--candidates", str(src)]
    argv += ["--out", str(out), "--provenance", str(prov)]
    assert rv.main(argv) == 0
    problems = json.loads(out.read_text("utf-8"))
    assert rv.validate_problems(problems, spec) == []
    meta = json.loads(prov.read_text("utf-8"))
    assert meta["record_count"] == 30 and meta["license"] == "WHYMATH_GENERATED"
    assert meta["review_status"]["kiki_review_minutes"] == 25.0
    assert meta["review_status"]["kiki_review_minutes_note"] is None
    assert meta["review_status"]["chosen_from_saved"] == 10
    assert rv.main(argv) == 2  # 이미 있으면 덮어쓰지 않는다
