"""S76G — 확정 단계 이어 붙이기 `review --append`(인용 F-Q3 · S76 갭 2).

무엇을 고정하는가
1. 기존 30문항(경우의 수 단원 실제 확정 파일 사본)을 **바이트 그대로** 두고 스펙 count 60까지 모자란 30개만
   새 후보에서 고른다. ID는 `CC-31`부터 이어지고, 합친 난이도 분포가 스펙(16/28/16)과 같다.
2. 같은 식 검사는 기존 문항까지 본다 · 힌트 누설 후보는 건너뛴다(1회차와 같은 고르기 규칙).
3. 출처 사이드카는 기존 칸을 그대로 두고(`record_count`만 합친 수) `append_rounds`에 회차를 덧붙인다 —
   두 번째 이어 붙이기는 2회차로 쌓인다.
4. 플래그가 없으면 앞 동작 그대로(결과 파일이 있으면 거부 · 파일 바이트 그대로).
5. 거부(exit 2 · 아무것도 쓰지 않음): 기존이 어느 난이도에서 이미 목표를 넘음 · 기존에 난이도가 없음 ·
   회차 머리가 아닌 후보 ID · 기존 문항과 겹친 후보 ID · 기존 파일 서식이 CLI 출력과 다름 ·
   `--force`와 함께 씀 · 기존 파일이 없음 · 새로 고른 문항 0개.
LLM을 부르지 않는다(합성 후보 · 합성 검증 보고).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from golden.content.spec import REPO_ROOT
from golden.core.loader import units_dir

from golden.content import review as rv

CC_SPEC = REPO_ROOT / "golden" / "content" / "spec_counting_cases.yaml"
EXISTING = units_dir() / "counting_cases" / "problems.json"
EXISTING_PROV = units_dir() / "counting_cases" / "problems_provenance.json"
_SCORES = {k: 1 for k in ("standards", "unambiguous", "difficulty_fit", "distractor_valid")}
_TARGET_60 = {1: 16, 2: 28, 3: 16}


def _existing_before_append() -> tuple[str, dict[str, Any]]:
    """S77: 이어 붙이기 전(30문항) 경우의 수 확정 파일 글과 사이드카 — 이 테스트들의 「기존」 사본.

    S77이 실제 단원 파일에 31~60을 이어 붙였으므로 지금 파일은 이미 60문항이다. 테스트는 30문항
    상태에서 출발해야 하므로, 회차 기록(`append_rounds`)이 말하는 앞 30문항만 CLI 직렬화기
    (`_dump_problems`)로 다시 쓰고 사이드카에서 회차 기록을 걷어 낸다(`record_count` 30). 실제 파일이
    그 30문항 글로 바이트 그대로 시작하는지도 본다 — 실제 이어 붙이기가 기존 바이트를 지켰다는 증거다.
    """
    live_text = EXISTING.read_text(encoding="utf-8")
    rows = json.loads(live_text)
    meta = json.loads(EXISTING_PROV.read_text(encoding="utf-8"))
    rounds = meta.pop("append_rounds", None) or []
    before = rounds[0]["record_count_before"] if rounds else len(rows)
    assert before == 30
    assert [p["id"] for p in rows[before:]] == [i for r in rounds for i in r["added_ids"]]
    meta["record_count"] = before
    text = rv._dump_problems(rows[:before])
    assert live_text.startswith(text[: -len("\n]\n")])
    return text, meta


def _spec60(tmp_path: Path, difficulty: dict[int, int] | None = None) -> Path:
    """경우의 수 스펙의 count 60 판(난이도 16/28/16 · 세기 규칙 설명 키는 뺀다)."""
    raw = yaml.safe_load(CC_SPEC.read_text(encoding="utf-8"))
    dist = difficulty or _TARGET_60
    raw["spec_version"] = 2
    raw["count"] = sum(dist.values())
    raw["difficulty"] = dict(dist)
    raw.pop("counting_rules", None)
    path = tmp_path / "spec_counting_cases_60.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def _cand(cid: str, level: int, a: int, b: int, **over: Any) -> dict[str, Any]:
    """곱의 법칙 합성 후보 — 기존 문항과 겹치지 않는 큰 수(a ≥ 20)를 쓴다."""
    base: dict[str, Any] = {
        "cand_id": cid,
        "unit": "counting_cases",
        "stem": f"상자 {a}종류와 리본 {b}종류 중에서 하나씩 골라 포장하는 경우의 수를 구하시오.",
        "calculation": f"{a}*{b}",
        "answer": str(a * b),
        "difficulty": level,
        "misconception_ids": ["M0599"],
        "situation": "",
        "hint1": "상자를 하나 고를 때마다 리본을 고르는 방법은 몇 가지씩일까요?",
        "gen_model": "gen-model-a",
        "seat": "A",
    }
    base.update(over)
    return base


def _round_dir(
    tmp_path: Path,
    cands: list[dict[str, Any]],
    buckets: dict[str, str] | None = None,
    name: str = "append_r3",
) -> Path:
    """합성 회차 폴더 — 후보 · 검증 보고(기본은 모두 합의 통과) · 판정 파일(불일치 모두 살림)."""
    folder = tmp_path / name
    folder.mkdir()
    (folder / "candidates.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cands), encoding="utf-8"
    )
    buckets = buckets or {}
    reviewed = {
        str(c["cand_id"]): {
            "A": _SCORES | {"style_natural": 1},
            "B": _SCORES | {"style_natural": 1},
            "bucket": buckets.get(str(c["cand_id"]), "consensus"),
        }
        for c in cands
    }
    report = {"candidates": len(cands), "stopped_after": "v4", "reviewed": reviewed}
    (folder / "verify_report.json").write_text(json.dumps(report), encoding="utf-8")
    saved = " ".join(cid for cid, b in buckets.items() if b == "disagree")
    (folder / "review_decisions.txt").write_text(
        f"시작: 2026-12-15T10:00+09:00\n종료: 2026-12-15T10:10+09:00\n살림: {saved}\n",
        encoding="utf-8",
    )
    return folder


def _full_round(prefix: str = "R3A", extra: list[dict[str, Any]] | None = None) -> list[Any]:
    """난이도 1·2·3을 8·14·8개 — 기존 30에 더하면 16/28/16."""
    cands: list[dict[str, Any]] = []
    n = 0
    for level, need in ((1, 8), (2, 14), (3, 8)):
        for i in range(need):
            n += 1
            cands.append(_cand(f"{prefix}-{n:03d}", level, 20 + n, 2 + level + i % 3))
    return [*(extra or []), *cands]


def _copy_existing(tmp_path: Path) -> tuple[Path, Path]:
    out, prov = tmp_path / "problems.json", tmp_path / "problems_provenance.json"
    # S77: 실제 파일은 이미 60문항이다 — 이어 붙이기 전(30문항) 상태를 되살려 쓴다
    text, meta = _existing_before_append()
    out.write_text(text, encoding="utf-8")
    prov.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out, prov


def _argv(spec: Path, folder: Path, out: Path, prov: Path, *flags: str) -> list[str]:
    return [
        "--spec",
        str(spec),
        "--candidates",
        str(folder / "candidates.jsonl"),
        "--report",
        str(folder / "verify_report.json"),
        "--decisions",
        str(folder / "review_decisions.txt"),
        "--out",
        str(out),
        "--provenance",
        str(prov),
        *flags,
    ]


# ── 1. 이어 붙이기 ────────────────────────────────────────────────────────────


def test_append_keeps_existing_bytes_and_continues_ids(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    before_text = out.read_text(encoding="utf-8")
    before = json.loads(before_text)
    folder = _round_dir(tmp_path, _full_round())
    assert rv.main(_argv(spec, folder, out, prov, "--append")) == 0
    assert "REVIEW_APPEND_DONE existing=30 added=30 total=60" in capsys.readouterr().out
    after_text = out.read_text(encoding="utf-8")
    after = json.loads(after_text)
    # 기존 30줄은 바이트 그대로 앞에 있다(닫는 `\n]\n` 앞까지가 새 파일의 앞부분과 같다)
    assert after_text.startswith(before_text[: -len("\n]\n")])
    assert after[:30] == before
    assert [p["id"] for p in after[30:]] == [f"CC-{i:02d}" for i in range(31, 61)]
    counts = {level: sum(1 for p in after if p["difficulty"] == level) for level in (1, 2, 3)}
    assert counts == _TARGET_60
    # 합친 60문항이 스펙(count 60) 확정 검사를 모두 통과한다
    assert rv.validate_problems(after, rv.load_spec(spec)) == []
    # 새 문항은 난이도·cand_id 순으로 번호가 붙는다
    assert [p["difficulty"] for p in after[30:]] == sorted(p["difficulty"] for p in after[30:])


def test_append_provenance_keeps_old_fields_and_records_round(tmp_path: Path) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    old = json.loads(prov.read_text(encoding="utf-8"))
    assert rv.main(_argv(spec, _round_dir(tmp_path, _full_round()), out, prov, "--append")) == 0
    new = json.loads(prov.read_text(encoding="utf-8"))
    for key, value in old.items():
        if key != "record_count":
            assert new[key] == value, key  # 기존 칸은 그대로
    assert new["record_count"] == 60
    (entry,) = new["append_rounds"]
    assert entry["round"] == 1 and entry["record_count_before"] == old["record_count"] == 30
    assert entry["existing_problems"] == 30 and entry["added"] == 30
    assert entry["record_count_after"] == 60
    assert entry["added_ids"][0] == "CC-31" and entry["added_ids"][-1] == "CC-60"
    assert entry["difficulty_after"] == {"1": 16, "2": 28, "3": 16}
    assert entry["shortfall_by_difficulty"] == {}
    assert entry["spec_version"] == 2 and entry["kiki_review_minutes"] == 10.0


def test_append_skips_duplicate_of_existing_and_hint_leak(tmp_path: Path) -> None:
    spec = rv.load_spec(_spec60(tmp_path))
    existing_text, existing_prov = _existing_before_append()  # S77: 30문항 상태
    first = json.loads(existing_text)[0]  # CC-01 · 9+4 · 난이도 1
    # cand_id 순으로 먼저 보이도록 R2 머리(R3보다 앞)를 쓴다
    dup = _cand("R2A-001", 1, 9, 4, calculation="4+9", answer="13")  # 기존 CC-01과 같은 식
    leak = _cand("R2A-002", 1, 30, 3, hint1="모두 90가지예요.")
    cands = _full_round(extra=[dup, leak])
    result = rv.run_append(
        existing_text,
        existing_prov,
        cands,
        {str(c["cand_id"]) for c in cands},
        rv.Decisions(
            rv.datetime.fromisoformat("2026-12-15T10:00+09:00"),
            rv.datetime.fromisoformat("2026-12-15T10:05+09:00"),
            frozenset(),
            frozenset(),
        ),
        spec,
        "2026-12-15",
        candidates_path=tmp_path / "c.jsonl",
    )
    skipped = dict(result.selection.skipped)
    assert skipped == {
        "R2A-001": "이미 고른 문항과 식이 같다",
        "R2A-002": "힌트가 정답 성분을 말한다",
    }
    assert first["calculation"] == "9+4"
    assert {p["cand_id"] for p in result.added}.isdisjoint({"R2A-001", "R2A-002"})
    assert len(result.problems) == 60


def test_partial_append_then_second_round_completes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    full = _full_round()
    first, second = full[:20], [c | {"cand_id": "R4A" + c["cand_id"][3:]} for c in full[20:]]
    assert rv.main(_argv(spec, _round_dir(tmp_path, first), out, prov, "--append")) == 0
    mid = json.loads(out.read_text(encoding="utf-8"))
    assert len(mid) == 50 and mid[-1]["id"] == "CC-50"
    entry = json.loads(prov.read_text(encoding="utf-8"))["append_rounds"][0]
    assert entry["shortfall_by_difficulty"] == {"2": 2, "3": 8}
    folder2 = _round_dir(tmp_path, second, name="append_r4")
    assert rv.main(_argv(spec, folder2, out, prov, "--append")) == 0
    done = json.loads(out.read_text(encoding="utf-8"))
    assert done[:50] == mid and len(done) == 60
    assert [p["id"] for p in done[50:]] == [f"CC-{i}" for i in range(51, 61)]
    rounds = json.loads(prov.read_text(encoding="utf-8"))["append_rounds"]
    assert [r["round"] for r in rounds] == [1, 2] and rounds[1]["record_count_before"] == 50
    assert rv.validate_problems(done, rv.load_spec(spec)) == []


def test_append_uses_saved_disagree(tmp_path: Path) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    cands = _full_round()
    buckets = {str(c["cand_id"]): "disagree" for c in cands[:5]}
    assert rv.main(_argv(spec, _round_dir(tmp_path, cands, buckets), out, prov, "--append")) == 0
    entry = json.loads(prov.read_text(encoding="utf-8"))["append_rounds"][0]
    assert entry["chosen_from_saved"] == 5 and entry["chosen_from_consensus"] == 25


# ── 2. 플래그 없이는 앞 동작 그대로 ───────────────────────────────────────────


def test_without_flag_refuses_existing_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    before = (out.read_bytes(), prov.read_bytes())
    assert rv.main(_argv(spec, _round_dir(tmp_path, _full_round()), out, prov)) == 2
    assert "REVIEW_REFUSED 이미 있다" in capsys.readouterr().out
    assert (out.read_bytes(), prov.read_bytes()) == before


# ── 3. 거부(아무것도 쓰지 않음) ───────────────────────────────────────────────


def _refused(
    tmp_path: Path, argv: list[str], out: Path, prov: Path, needle: str, capsys: Any
) -> None:
    before = (
        out.read_bytes() if out.exists() else None,
        prov.read_bytes() if prov.exists() else None,
    )
    assert rv.main(argv) == 2
    printed = capsys.readouterr().out
    assert "REVIEW_REFUSED" in printed and needle in printed, printed
    after = (
        out.read_bytes() if out.exists() else None,
        prov.read_bytes() if prov.exists() else None,
    )
    assert after == before


def test_refuses_when_existing_exceeds_a_level(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 기존 난이도 1이 8개인데 스펙 목표가 6개 — 합친 분포를 맞출 수 없다
    spec = _spec60(tmp_path, {1: 6, 2: 30, 3: 24})
    out, prov = _copy_existing(tmp_path)
    folder = _round_dir(tmp_path, _full_round())
    argv = _argv(spec, folder, out, prov, "--append")
    _refused(tmp_path, argv, out, prov, "기존 8개가 스펙 목표 6개보다 많다", capsys)


def test_refuses_existing_without_difficulty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 일차함수 확정 문항처럼 난이도 칸이 없으면 합친 분포를 잴 수 없다
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    rows = json.loads(out.read_text(encoding="utf-8"))
    del rows[0]["difficulty"]
    out.write_text(rv._dump_problems(rows), encoding="utf-8")
    folder = _round_dir(tmp_path, _full_round())
    argv = _argv(spec, folder, out, prov, "--append")
    _refused(tmp_path, argv, out, prov, "CC-01: 난이도 None", capsys)


def test_refuses_first_round_ids(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    cands = [c | {"cand_id": "A-9" + c["cand_id"][-2:]} for c in _full_round()]
    folder = _round_dir(tmp_path, cands)
    _refused(tmp_path, _argv(spec, folder, out, prov, "--append"), out, prov, "회차 ID", capsys)


def test_refuses_candidate_id_clash_with_existing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    rows = json.loads(out.read_text(encoding="utf-8"))
    rows[0]["cand_id"] = "R3A-001"  # 기존 문항이 이 회차 ID를 이미 쓴다
    out.write_text(rv._dump_problems(rows), encoding="utf-8")
    folder = _round_dir(tmp_path, _full_round())
    argv = _argv(spec, folder, out, prov, "--append")
    _refused(tmp_path, argv, out, prov, "기존 문항의 후보 ID와 겹친다", capsys)


def test_refuses_existing_file_not_in_cli_format(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    out.write_text(json.dumps(json.loads(out.read_text("utf-8")), indent=4) + "\n", "utf-8")
    folder = _round_dir(tmp_path, _full_round())
    argv = _argv(spec, folder, out, prov, "--append")
    _refused(tmp_path, argv, out, prov, "서식이 CLI 출력과 다르다", capsys)


def test_refuses_append_with_force(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    folder = _round_dir(tmp_path, _full_round())
    argv = _argv(spec, folder, out, prov, "--append", "--force")
    _refused(tmp_path, argv, out, prov, "--force", capsys)


def test_refuses_when_output_missing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spec = _spec60(tmp_path)
    out, prov = tmp_path / "none.json", tmp_path / "none_prov.json"
    folder = _round_dir(tmp_path, _full_round())
    argv = _argv(spec, folder, out, prov, "--append")
    _refused(tmp_path, argv, out, prov, "있어야 한다", capsys)


def test_refuses_when_nothing_new_is_chosen(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _spec60(tmp_path)
    out, prov = _copy_existing(tmp_path)
    # 기존 CC-01과 같은 식 하나뿐 — 고를 것이 없다
    folder = _round_dir(tmp_path, [_cand("R3A-001", 1, 9, 4, calculation="9+4", answer="13")])
    argv = _argv(spec, folder, out, prov, "--append")
    _refused(tmp_path, argv, out, prov, "새로 고른 문항이 0개", capsys)


def test_refuses_when_existing_already_full(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 원래 스펙(count 30)으로 이어 붙이면 기존이 이미 다 찼다
    out, prov = _copy_existing(tmp_path)
    folder = _round_dir(tmp_path, _full_round())
    argv = _argv(CC_SPEC, folder, out, prov, "--append")
    _refused(tmp_path, argv, out, prov, "이미 스펙 count 30 이상", capsys)


def test_combined_distribution_check_flags_overflow() -> None:
    # validate_append — 새 문항 때문에 한 난이도가 목표를 넘으면 걸린다(합친 분포 검사)
    spec = rv.load_spec(CC_SPEC)
    existing = json.loads(_existing_before_append()[0])[:29]  # S77: 30문항 상태의 앞 29개
    extra = {**existing[0], "id": "CC-31", "cand_id": "R3A-001"}
    issues = rv.validate_append(existing, [extra], spec)
    assert any("난이도 1: 합친 9개 > 스펙 8개" in i for i in issues), issues
    assert any("합친 난이도 분포" in i for i in issues), issues


def test_validate_append_rechecks_new_rows() -> None:
    # 새 줄은 답 유형별 문항 줄 검사(재검산 · 힌트 · source)를 다시 받는다 — 기존 줄은 다시 보지 않는다
    spec = rv.load_spec(CC_SPEC)
    existing = json.loads(_existing_before_append()[0])[:29]  # S77: 30문항 상태의 앞 29개
    good = {**existing[1], "id": "CC-31", "cand_id": "R3A-001"}
    wrong = {**good, "answer": str(int(good["answer"]) + 1)}
    issues = rv.validate_append(existing, [wrong], spec)
    assert any("CC-31: 재검산 answer가 calculation 값과 다름" in i for i in issues), issues
