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
from golden.content.review import _dump_problems
from golden.content.spec import REPO_ROOT, load_spec
from golden.eval import misconception as mc
from golden.problems import is_correct, load_problems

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


def _before_append_sha(problems_path: Path, provenance_path: Path) -> tuple[str, str]:
    """S77: 이어 붙이기(`review --append`) 전 문항 파일·사이드카 글의 sha256.

    S77이 문항 31~60을 뒤에 이어 붙이고 사이드카에 `append_rounds`를 더했다(`record_count`도 늘었다).
    이어 붙이기는 앞 문항을 바이트 그대로 두므로, 회차 기록이 말하는 만큼 앞 문항만 CLI 직렬화기로 다시
    쓰고 사이드카에서 회차 기록을 걷어 내면 스냅숏을 뜰 때의 글이 된다. 이어 붙인 적이 없으면 지금 글.
    """
    rows = json.loads(problems_path.read_text(encoding="utf-8"))
    meta = json.loads(provenance_path.read_text(encoding="utf-8"))
    rounds = meta.pop("append_rounds", None)
    if not rounds:
        return _sha(problems_path), _sha(provenance_path)
    before = rounds[0]["record_count_before"]
    # 회차 기록이 실제 파일과 맞는다 — 뒤 문항이 회차마다 더한 ID 그대로이고 수도 맞다
    assert [p["id"] for p in rows[before:]] == [i for r in rounds for i in r["added_ids"]]
    assert meta["record_count"] == len(rows) == rounds[-1]["record_count_after"]
    meta["record_count"] = before
    prov_text = json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
    return (
        hashlib.sha256(_dump_problems(rows[:before]).encode("utf-8")).hexdigest(),
        hashlib.sha256(prov_text.encode("utf-8")).hexdigest(),
    )


def _legacy_ids(unit: str) -> list[str]:
    """S77: 스냅숏이 본 옛 30문항 ID(파일 순서) — 은행이 자라도 맨 앞에 같은 순서로 남는다."""
    ids = list(_T2["units"][unit]["match"])
    assert [p["id"] for p in load_problems(unit)][: len(ids)] == ids
    return ids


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
    table = mc.answer_table(unit)
    # S77: 스냅숏은 옛 30문항에서 떴다 — 옛 문항의 행은 전건 그대로 견준다
    legacy = set(_legacy_ids(unit))
    got = {pid: [list(pair) for pair in pairs] for pid, pairs in table.items() if pid in legacy}
    assert got == want
    # S77: 새 문항(31~)의 행도 표에 들어왔고, 그 틀린 답은 채점기가 실제로 오답이라 한다
    problems = {p["id"]: p for p in load_problems(unit)}
    fresh = set(problems) - legacy
    assert set(table) - legacy <= fresh
    for pid in set(table) - legacy:
        for _mis_id, wrong in table[pid]:
            assert not is_correct(problems[pid], wrong), (pid, wrong)
    assert not fresh or set(table) - legacy  # 새 문항이 있으면 새 행도 실제로 있다


@pytest.mark.parametrize("unit", sorted(_T2["units"]))
def test_match_misconception_matches_snapshot(unit: str) -> None:
    snapshot: dict[str, dict[str, Any]] = _T2["units"][unit]["match"]
    problems = {p["id"]: p for p in load_problems(unit)}
    # S77: 스냅숏 문항 = 옛 30문항(은행 맨 앞) — 그 문항은 전건 그대로 견준다
    assert list(snapshot) == _legacy_ids(unit)
    for pid, cases in snapshot.items():
        for text, want in cases.items():
            assert mc.match_misconception(problems[pid], text) == want, (pid, text)
            assert mc.match_misconception(problems[pid], text, unit) == want, (pid, text)
    # S77: 새 문항(31~) — 스냅숏과 같은 꼴의 입력(정답 · 「모르겠어요」 · 표의 틀린 답 전부)으로 같은 성질을
    # 본다: 정답·모르겠어요는 None, 표의 틀린 답은 그 문항 표에 있는 오개념 ID로 잡힌다
    table = mc.answer_table(unit)
    for pid in set(problems) - set(snapshot):
        problem = problems[pid]
        assert mc.match_misconception(problem, problem["answer"]) is None, pid
        assert mc.match_misconception(problem, "모르겠어요", unit) is None, pid
        listed = {mis_id for mis_id, _ in table.get(pid, ())}
        for _mis_id, wrong in table.get(pid, ()):
            assert mc.match_misconception(problem, wrong, unit) in listed, (pid, wrong)


# ── ② 지표 단원 혼동 ─────────────────────────────────────────────────────────


def test_glossary_values_match_snapshot() -> None:
    got = metrics.load_glossary()  # S73: 스냅숏을 뜬 단원만 본다(그 뒤 폴더는 옛 길에 없었다)
    want = _GLOSSARY["glossary"]
    assert {u: list(t) for u, t in got.items() if u in want} == want


def test_foreign_terms_match_snapshot() -> None:
    glossary = {u: t for u, t in metrics.load_glossary().items() if u in _GLOSSARY["glossary"]}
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
        _GLOSSARY["sessions"],
        _GLOSSARY["unit_by_problem"],
        {u: t for u, t in metrics.load_glossary().items() if u in _GLOSSARY["glossary"]},
    )
    assert got == want


# ── ③ 콘텐츠 파이프라인 경로 ─────────────────────────────────────────────────
# S68R1 옮긴 뒤: 경로 규칙은 하나가 됐다(확정 파일 = 단원 폴더 · 회차 폴더 = content/<단원>/regen).
# 스냅숏의 옛 경로 → 새 경로 대응을 적어 두고, 읽는 **내용**(sha256 · 재생성 대상)은 그대로인지 본다.

_UNITS_REL = "src/backend/golden/units"


def _new_regen_dir(unit: str, n: str) -> str:
    """새 규칙의 회차 폴더(저장소 뿌리 기준) — 모든 단원 같은 꼴."""
    return f"golden/content/{unit}/regen/r{n}"


@pytest.mark.parametrize("unit", sorted(_SPECS))
def test_regen_inputs_match_snapshot(unit: str) -> None:
    snap = _CONTENT["units"][unit]
    spec = load_spec(_SPECS[unit])
    assert spec.hash == snap["spec_hash"]  # 스펙(프롬프트에 그대로 들어간다)은 손대지 않았다
    problems_path = gen.unit_problems_path(unit)
    # 옛 경로(golden/data/problems_<unit>.json) → 단원 폴더 · 내용은 바이트까지 같다
    assert snap["unit_problems_path"] == f"golden/data/problems_{unit}.json"
    assert _rel(problems_path) == f"{_UNITS_REL}/{unit}/problems.json"
    assert not (REPO_ROOT / snap["unit_problems_path"]).exists()
    # S77: 31~60을 이어 붙였다 — 이어 붙이기 전 글(옛 30문항)이 바이트까지 스냅숏과 같다
    provenance_path = rv.unit_paths(spec).provenance
    assert _before_append_sha(problems_path, provenance_path)[0] == snap["unit_problems_sha256"]
    targets = gen.load_regen_targets(problems_path, list(snap["regen_targets"]))
    assert {
        t.problem_id: {"difficulty": t.difficulty, "misconception_ids": list(t.misconception_ids)}
        for t in targets
    } == snap["regen_targets"]
    assert len(targets) == 30
    # 오개념 파일 경로는 스펙 글(프롬프트 해시 동결)이 적고 있어 그대로다(golden/LATER.md S68R1 줄)
    assert _rel(spec.misconceptions_path) == snap["misconceptions_path"]
    assert _sha(spec.misconceptions_path) == snap["misconceptions_sha256"]


@pytest.mark.parametrize("unit", sorted(_SPECS))
def test_regen_and_review_paths_match_snapshot(unit: str) -> None:
    snap = _CONTENT["units"][unit]
    for n, old in snap["regen_run_dir"].items():
        assert _rel(gen.regen_run_dir(int(n), unit)) == _new_regen_dir(unit, n)
        # 기록이 있던 회차는 새 자리에도 있고, 없던 회차는 새 자리에도 없다
        assert gen.regen_run_dir(int(n), unit).is_dir() == snap["regen_run_dir_exists"][n], old
    paths = rv.unit_paths(load_spec(_SPECS[unit]))
    moved = {
        "problems": f"{_UNITS_REL}/{unit}/problems.json",
        "provenance": f"{_UNITS_REL}/{unit}/problems_provenance.json",
        # S74: 연립의 후보·검증 보고·판정도 content/ 바로 아래 → 단원 폴더(내용 그대로 · git mv)
        "candidates": f"golden/content/{unit}/candidates.jsonl",
        "report": f"golden/content/{unit}/verify_report.json",
        "decisions": f"golden/content/{unit}/review_decisions.txt",
    }
    for key, old in snap["review_paths"].items():
        # 확정 파일 둘은 S68R1에, 후보·검증 보고·판정은 S74에 단원 폴더로 — 옛 자리에는 없다
        assert _rel(getattr(paths, key)) == moved[key], key
        if moved[key] != old:
            assert not (REPO_ROOT / old).exists(), old
    # S77: 이어 붙이기가 사이드카에 회차 기록만 더했다 — 걷어 낸 글이 스냅숏과 같다
    assert (
        _before_append_sha(paths.problems, paths.provenance)[1] == snap["review_provenance_sha256"]
    )


def test_committed_r1_record_files_match_snapshot() -> None:
    # 2단계 r1 기록 폴더는 golden/content/regen/r1 → golden/content/sys_eq/regen/r1(내용 그대로)
    assert _CONTENT["regen_run_dir_default"] == "golden/content/regen/r1"
    assert not (REPO_ROOT / _CONTENT["regen_run_dir_default"]).exists()
    run = gen.regen_run_dir(1, "sys_eq")
    got = {p.name: _sha(p) for p in sorted(run.iterdir()) if p.is_file()}
    assert got == _CONTENT["regen_r1_files_sha256"] and len(got) == 8
