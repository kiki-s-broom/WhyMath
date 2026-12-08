"""S68 반복 회차 1 — 옮기기 전 특성화 테스트(인용 F-Q3).

남은 단원 분기 세 자리(`eval/misconception.py` T2 매칭용 표 · `sim/metrics.py` 단원 혼동 용어 표 ·
`content/generate.py` 재생성 경로)를 core·단원 폴더로 옮기기 **전에** 지금 출력을 스냅숏으로 떠
두고, 옮긴 뒤에도 같은지 본다(지시문 「하지 말 것」 — 다음 세션은 특성화 테스트부터).

스냅숏(`characterization/`) — 만든 명령은 각 파일의 `made_by`:
- `t2_answers_legacy.json` — 단원별 매칭용 표 파일 글(행 전부)과, 문항마다 (정답 · 「모르겠어요」 ·
  표의 틀린 답 전부)를 `match_misconception`에 넣은 결과.
- `glossary_legacy.json` — 지표 단원 혼동이 읽는 단원 → 낱말 표, 단원별 남의 낱말, 고정 문장의 낱말
  찾기, 고정 합성 세션의 `unit_confusion` 결과.
- `content_paths_legacy.json` — 콘텐츠 파이프라인이 재생성 대상을 읽는 확정 문항 파일·검토 출력
  경로·회차 폴더와 그 파일들의 sha256, 문항마다 재생성 대상(난이도·오개념 슬롯).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from golden.content.spec import REPO_ROOT, load_spec
from golden.eval import misconception as mc
from golden.problems import load_problems

from golden.content import generate as gen
from golden.content import review as rv
from golden.sim import metrics

_CHAR = Path(__file__).resolve().parent / "characterization"
_T2 = json.loads((_CHAR / "t2_answers_legacy.json").read_text(encoding="utf-8"))
_GLOSSARY = json.loads((_CHAR / "glossary_legacy.json").read_text(encoding="utf-8"))
_CONTENT = json.loads((_CHAR / "content_paths_legacy.json").read_text(encoding="utf-8"))
_SPECS = {
    "sys_eq": REPO_ROOT / "golden" / "content" / "spec_sys_eq.yaml",
    "linear_ineq": REPO_ROOT / "golden" / "content" / "spec_linear_ineq.yaml",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rel(path: Path) -> str:
    return path.resolve().relative_to(REPO_ROOT).as_posix()


# ── ① T2 매칭 ────────────────────────────────────────────────────────────────


def test_t2_snapshot_is_not_empty() -> None:
    # 공허한 통과 금지 — 세 단원 · 행 253 · 매칭이 실제로 일어난 입력이 있다
    assert sorted(_T2["units"]) == ["linear_fn", "linear_ineq", "sys_eq"]
    assert sum(u["count"] for u in _T2["units"].values()) == 253
    hits = [r for u in _T2["units"].values() for p in u["match"].values() for r in p.values() if r]
    assert len(hits) > 200


def test_matcher_version_is_unchanged() -> None:
    # 표 내용이 같으면 판을 올리지 않는다(올리면 기록끼리 섞어 세지 않는 경계가 바뀐다)
    assert mc.T2_MATCHER_VERSION == _T2["matcher_version"]


@pytest.mark.parametrize("unit", sorted(_T2["units"]))
def test_answer_table_rows_match_snapshot(unit: str) -> None:
    want: dict[str, list[list[str]]] = {}
    for row in _T2["units"][unit]["answers"]:
        want.setdefault(row["problem_id"], []).append([row["mis_id"], row["wrong_answer"]])
    got = {pid: [list(pair) for pair in pairs] for pid, pairs in mc.answer_table(unit).items()}
    assert got == want


@pytest.mark.parametrize("unit", sorted(_T2["units"]))
def test_match_misconception_matches_snapshot(unit: str) -> None:
    snapshot: dict[str, dict[str, Any]] = _T2["units"][unit]["match"]
    problems = {p["id"]: p for p in load_problems(unit)}
    assert set(snapshot) == set(problems)
    for pid, cases in snapshot.items():
        for text, want in cases.items():
            assert mc.match_misconception(problems[pid], text) == want, (pid, text)
            assert mc.match_misconception(problems[pid], text, unit) == want, (pid, text)


# ── ② 지표 단원 혼동 ─────────────────────────────────────────────────────────


def test_glossary_values_match_snapshot() -> None:
    got = metrics.load_glossary()
    assert {u: list(t) for u, t in got.items()} == _GLOSSARY["glossary"]


def test_foreign_terms_match_snapshot() -> None:
    glossary = metrics.load_glossary()
    for unit, want in _GLOSSARY["foreign_terms"].items():
        # 순서는 설정 순서(단원 순서를 따른다) — 값(낱말 집합)과 개수를 본다
        got = metrics.foreign_terms(unit, glossary)
        assert sorted(got) == sorted(want) and len(got) == len(want), unit


def test_term_hits_match_snapshot() -> None:
    glossary = metrics.load_glossary()
    for unit, cases in _GLOSSARY["term_hits"].items():
        for text, want in cases.items():
            assert sorted(metrics.term_hits(text, unit, glossary)) == sorted(want), (unit, text)


def test_unit_confusion_matches_snapshot() -> None:
    want = _GLOSSARY["unit_confusion"]
    assert want["sessions"] > 0 and want["checked_sessions"] > want["sessions"]  # 공허한 통과 금지
    got = metrics.unit_confusion(
        _GLOSSARY["sessions"], _GLOSSARY["unit_by_problem"], metrics.load_glossary()
    )
    assert got == want


# ── ③ 콘텐츠 파이프라인 경로 ─────────────────────────────────────────────────


@pytest.mark.parametrize("unit", sorted(_SPECS))
def test_regen_inputs_match_snapshot(unit: str) -> None:
    snap = _CONTENT["units"][unit]
    spec = load_spec(_SPECS[unit])
    assert spec.hash == snap["spec_hash"]
    problems_path = gen.unit_problems_path(unit)
    assert _rel(problems_path) == snap["unit_problems_path"]
    assert _sha(problems_path) == snap["unit_problems_sha256"]
    targets = gen.load_regen_targets(problems_path, list(snap["regen_targets"]))
    assert {
        t.problem_id: {"difficulty": t.difficulty, "misconception_ids": list(t.misconception_ids)}
        for t in targets
    } == snap["regen_targets"]
    assert _rel(spec.misconceptions_path) == snap["misconceptions_path"]
    assert _sha(spec.misconceptions_path) == snap["misconceptions_sha256"]


@pytest.mark.parametrize("unit", sorted(_SPECS))
def test_regen_and_review_paths_match_snapshot(unit: str) -> None:
    snap = _CONTENT["units"][unit]
    for n, want in snap["regen_run_dir"].items():
        assert _rel(gen.regen_run_dir(int(n), unit)) == want
        assert gen.regen_run_dir(int(n), unit).is_dir() == snap["regen_run_dir_exists"][n]
    paths = rv.unit_paths(load_spec(_SPECS[unit]))
    for key, want in snap["review_paths"].items():
        assert _rel(getattr(paths, key)) == want, key
    assert _sha(paths.provenance) == snap["review_provenance_sha256"]


def test_committed_r1_record_files_match_snapshot() -> None:
    run = gen.regen_run_dir(1, "sys_eq")
    got = {p.name: _sha(p) for p in sorted(run.iterdir()) if p.is_file()}
    assert got == _CONTENT["regen_r1_files_sha256"] and len(got) == 8
