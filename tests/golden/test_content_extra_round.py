"""S58 재실행 회차로 부족분 채우기 — `pipeline --round` · `review --extra-round`(인용 F-Q2).

무엇을 고정하는가(S39 절차 「30개가 안 차면 생성 1회를 다시 한다 · 프롬프트 수정 없이」)
1. `pipeline --round 2`는 같은 스펙으로 돌고 후보 ID만 `R2A-`·`R2B-`로 바꾼다(1회차 `A-001`과 안 겹침).
2. `review --extra-round <폴더>`는 1회차에서 고른 문항을 그대로 두고 **모자란 자리만** 채운다 —
   2회차의 합의 통과가 1회차의 다른 난이도(이미 찬 자리)를 밀어내지 않는다.
3. 같은 식 검사는 1회차에서 고른 문항까지 본다.
4. 합의 통과로 못 채우고 모자란 난이도에 판정 안 된 불일치가 남으면 아무것도 쓰지 않고 exit 3
   (`REVIEW_WAIT_KIKI`) · 2회차 판정 파일이 있으면 살린 불일치로 채운다(검토 시간 기록).
5. 거부(exit 2): 1회차로 이미 다 참 · 후보 ID가 1회차와 겹침 · 회차 머리가 아닌 ID ·
   검증 보고가 후보와 안 맞음(개수·V4 미완·없는 ID) · 2회차 판정 파일이 불일치가 아닌 ID를 살림.
6. 검토 시간 상한은 두 회차 합으로 본다(`kiki_review_minutes_total`·`within_cap`).
입력은 S57 실제 1회차 산출물 + Kiki 실제 판정(S58) + 1회차 후보를 복사해 ID만 바꾼 합성 2회차다.
LLM을 부르지 않는다(파이프라인은 가짜 모드).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from golden.content.spec import REPO_ROOT

from golden.content import pipeline as pipe
from golden.content import review as rv

_LI_SPEC = REPO_ROOT / "golden" / "content" / "spec_linear_ineq.yaml"
_UNIT = REPO_ROOT / "golden" / "content" / "linear_ineq"
_SCORES = {k: 1 for k in ("standards", "unambiguous", "difficulty_fit", "distractor_valid")}


def _first_round() -> dict[str, dict[str, Any]]:
    return {str(c["cand_id"]): c for c in rv.load_candidates(_UNIT / "candidates.jsonl")}


def _round2(
    tmp_path: Path,
    rows: list[tuple[str, str, str]],
    decisions: str | None = None,
    report_patch: dict[str, Any] | None = None,
) -> Path:
    """합성 2회차 폴더 — rows = (새 ID, 복사할 1회차 ID, bucket)."""
    first = _first_round()
    folder = tmp_path / "round2"
    folder.mkdir()
    cands = [first[src] | {"cand_id": new} for new, src, _ in rows]
    (folder / "candidates.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cands), encoding="utf-8"
    )
    reviewed = {
        new: {
            "A": _SCORES | {"style_natural": 1},
            "B": _SCORES | {"style_natural": 1 if bucket == "consensus" else 0},
            "bucket": bucket,
        }
        for new, _, bucket in rows
    }
    # 실제 검증 보고와 같은 칸 — 후보 수·멈춘 단계(V4)·판정. report_patch로 한 칸씩 깨뜨린다
    report = {"candidates": len(cands), "stopped_after": "v4", "reviewed": reviewed}
    report |= report_patch or {}
    (folder / "verify_report.json").write_text(
        json.dumps(report, ensure_ascii=False), encoding="utf-8"
    )
    if decisions is not None:
        (folder / "review_decisions.txt").write_text(decisions, encoding="utf-8")
    return folder


def _run(tmp_path: Path, round_dir: Path) -> tuple[int, Path, Path]:
    out, prov = tmp_path / "p.json", tmp_path / "prov.json"
    argv = ["--spec", str(_LI_SPEC), "--out", str(out), "--provenance", str(prov)]
    return rv.main([*argv, "--extra-round", str(round_dir)]), out, prov


def _first_round_only(tmp_path: Path) -> list[str]:
    out, prov = tmp_path / "first.json", tmp_path / "first_prov.json"
    assert rv.main(["--spec", str(_LI_SPEC), "--out", str(out), "--provenance", str(prov)]) == 0
    return [str(p["source"]).rsplit(":", 1)[-1] for p in json.loads(out.read_text("utf-8"))]


# ── 생성 회차 ─────────────────────────────────────────────────────────────────


def test_pipeline_round2_prefixes_ids_and_keeps_the_spec(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "round2"
    argv = ["--spec", str(_LI_SPEC), "--out-dir", str(out), "--n", "6", "--round", "2"]
    assert pipe.main(argv) == 0
    ids = [
        json.loads(x)["cand_id"]
        for x in (out / "candidates.jsonl").read_text("utf-8").split("\n")
        if x
    ]
    assert ids and all(i.startswith(("R2A-", "R2B-")) for i in ids)
    assert {i[:4] for i in ids} == {"R2A-", "R2B-"}
    printed = capsys.readouterr().out
    assert "round=2" in printed
    # 스펙은 그대로 — 1회차와 같은 스펙 지문
    assert f"spec_hash={rv.load_spec(_LI_SPEC).hash}" in printed


def test_pipeline_round_must_be_positive(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        pipe.main(["--spec", str(_LI_SPEC), "--out-dir", str(tmp_path / "x"), "--round", "0"])


# ── 부족분 채우기 ─────────────────────────────────────────────────────────────


def test_round1_alone_is_29_short_one_at_level_2(tmp_path: Path) -> None:
    # 전제 확인 — Kiki 실제 판정(S58)으로 1회차만 쓰면 난이도 2가 1개 모자란다
    assert len(_first_round_only(tmp_path)) == 29


def test_extra_round_consensus_fills_only_the_short_slot(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first_ids = _first_round_only(tmp_path)
    # R2A-001 = 난이도 2(A-017 복사) · R2A-002 = 난이도 1(A-028 복사 — 이미 찬 자리)
    folder = _round2(
        tmp_path, [("R2A-001", "A-017", "consensus"), ("R2A-002", "A-028", "consensus")]
    )
    code, out, prov = _run(tmp_path, folder)
    assert code == 0
    problems = json.loads(out.read_text("utf-8"))
    assert rv.validate_problems(problems, rv.load_spec(_LI_SPEC)) == []
    sources = [str(p["source"]).rsplit(":", 1)[-1] for p in problems]
    assert len(sources) == 30 and set(first_ids) <= set(sources)  # 1회차 29개는 그대로
    assert set(sources) - set(first_ids) == {"R2A-001"}  # 이미 찬 난이도 1은 밀어내지 않는다
    status = json.loads(prov.read_text("utf-8"))["review_status"]
    assert status["shortfall_by_difficulty"] == {}
    assert status["chosen_from_consensus"] + status["chosen_from_saved"] == 30
    extra = status["extra_round"]
    assert extra["shortfall_before"] == {"2": 1} and extra["chosen_ids"] == ["R2A-001"]
    assert extra["chosen_from_consensus"] == 1 and extra["kiki_review_minutes"] is None
    assert status["kiki_review_minutes"] == 30.0  # 1회차 검토 시간은 그대로
    # 2회차 판정이 없으면 2회차 검토는 0분 — 합은 1회차 30.0분, 상한(30분) 안
    assert extra["kiki_review_minutes_total"] == 30.0 and extra["within_cap"] is True
    assert "EXTRA_ROUND" in capsys.readouterr().out


def test_extra_round_skips_a_combo_already_chosen_in_round1(tmp_path: Path) -> None:
    # R2A-001 = 1회차에서 고른 A-002의 복사(같은 식) → 건너뛰고, R2A-002(A-017)로 채운다
    folder = _round2(
        tmp_path, [("R2A-001", "A-002", "consensus"), ("R2A-002", "A-017", "consensus")]
    )
    code, out, _ = _run(tmp_path, folder)
    assert code == 0
    sources = {str(p["source"]).rsplit(":", 1)[-1] for p in json.loads(out.read_text("utf-8"))}
    assert "R2A-002" in sources and "R2A-001" not in sources


def test_unreviewed_disagree_at_the_short_level_waits_for_kiki(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _round2(tmp_path, [("R2A-001", "A-017", "disagree")])
    code, out, prov = _run(tmp_path, folder)
    assert code == 3 and not out.exists() and not prov.exists()  # 아무것도 쓰지 않는다
    printed = capsys.readouterr().out
    assert "REVIEW_WAIT_KIKI" in printed and "R2A-001" in printed


def test_round2_decisions_rescue_fills_and_records_minutes(tmp_path: Path) -> None:
    text = "시작: 2026-12-05T10:00+09:00\n종료: 2026-12-05T10:05+09:00\n살림: R2A-001\n"
    folder = _round2(tmp_path, [("R2A-001", "A-017", "disagree")], decisions=text)
    code, out, prov = _run(tmp_path, folder)
    assert code == 0 and len(json.loads(out.read_text("utf-8"))) == 30
    extra = json.loads(prov.read_text("utf-8"))["review_status"]["extra_round"]
    assert extra["chosen_from_saved"] == 1 and extra["kiki_review_minutes"] == 5.0
    assert extra["saved_total"] == 1
    # 상한은 두 회차 합으로 본다 — 30.0 + 5.0 = 35.0분 → 상한 밖(회차를 나눠 상한을 피하지 않는다)
    assert extra["kiki_review_minutes_total"] == 35.0 and extra["within_cap"] is False


def test_round2_unmeasured_minutes_make_the_total_unmeasured(tmp_path: Path) -> None:
    # 2회차 시작=종료(측정 실패)면 합도 측정 실패 — 0분으로 읽어 「상한 안」이 되면 안 된다
    text = "시작: 2026-12-05T10:00+09:00\n종료: 2026-12-05T10:00+09:00\n살림: R2A-001\n"
    folder = _round2(tmp_path, [("R2A-001", "A-017", "disagree")], decisions=text)
    code, _, prov = _run(tmp_path, folder)
    assert code == 0
    extra = json.loads(prov.read_text("utf-8"))["review_status"]["extra_round"]
    assert extra["kiki_review_minutes"] is None
    assert extra["kiki_review_minutes_total"] is None and extra["within_cap"] is None


def test_round2_decisions_without_rescue_writes_what_it_has(tmp_path: Path) -> None:
    # 판정이 있으면 그것이 끝이다 — 그래도 모자라면 채운 수로 확정(스펙 완화 금지)
    text = "시작: 2026-12-05T10:00+09:00\n종료: 2026-12-05T10:05+09:00\n살림:\n"
    folder = _round2(tmp_path, [("R2A-001", "A-017", "disagree")], decisions=text)
    code, out, prov = _run(tmp_path, folder)
    assert code == 0 and len(json.loads(out.read_text("utf-8"))) == 29
    status = json.loads(prov.read_text("utf-8"))["review_status"]
    assert status["shortfall_by_difficulty"] == {"2": 1}
    assert status["extra_round"]["chosen"] == 0


def test_round2_ids_that_clash_with_round1_are_refused(tmp_path: Path) -> None:
    folder = _round2(tmp_path, [("A-017", "A-017", "consensus")])  # 회차 머리 없이 돌린 폴더
    code, out, _ = _run(tmp_path, folder)
    assert code == 2 and not out.exists()


def test_extra_round_is_refused_when_round1_is_already_full(tmp_path: Path) -> None:
    # 1회차 판정에서 불일치 28개를 모두 살렸다고 바꾼 사본 — 이미 30개가 찬다
    unit = tmp_path / "unit"
    shutil.copytree(_UNIT, unit)
    reviewed = json.loads((unit / "verify_report.json").read_text("utf-8"))["reviewed"]
    every = sorted(cid for cid, v in reviewed.items() if v["bucket"] == "disagree")
    (unit / "review_decisions.txt").write_text(
        "시작: 2026-12-04T19:00+09:00\n종료: 2026-12-04T19:30+09:00\n" f"살림: {' '.join(every)}\n",
        encoding="utf-8",
    )
    folder = _round2(tmp_path, [("R2A-001", "A-017", "consensus")])
    argv = ["--spec", str(_LI_SPEC), "--out", str(tmp_path / "p.json")]
    argv += ["--provenance", str(tmp_path / "prov.json")]
    argv += [
        "--candidates",
        str(unit / "candidates.jsonl"),
        "--report",
        str(unit / "verify_report.json"),
    ]
    argv += ["--decisions", str(unit / "review_decisions.txt"), "--extra-round", str(folder)]
    assert rv.main(argv) == 2 and not (tmp_path / "p.json").exists()


# ── 보고·판정 무결성(거부 exit 2) ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "patch",
    [
        {"stopped_after": "v3"},  # V4까지 안 돌았다
        {"candidates": 5},  # 후보 파일과 개수가 다르다
    ],
    ids=["stopped_at_v3", "count_mismatch"],
)
def test_report_that_does_not_match_candidates_is_refused(
    tmp_path: Path, patch: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _round2(tmp_path, [("R2A-001", "A-017", "consensus")], report_patch=patch)
    code, out, prov = _run(tmp_path, folder)
    assert code == 2 and not out.exists() and not prov.exists()
    assert "REVIEW_REFUSED" in capsys.readouterr().out


@pytest.mark.parametrize("gone", ["verify_report.json", "candidates.jsonl"])
def test_missing_round2_file_is_refused_not_crashed(
    tmp_path: Path, gone: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # 두 좌석 0개·검증 미실행이면 파일이 없다 — 예외가 아니라 거부(exit 2) · 아무것도 쓰지 않는다
    folder = _round2(tmp_path, [("R2A-001", "A-017", "consensus")])
    (folder / gone).unlink()
    code, out, prov = _run(tmp_path, folder)
    assert code == 2 and not out.exists() and not prov.exists()
    assert "REVIEW_REFUSED" in capsys.readouterr().out


def test_report_id_missing_from_candidates_is_refused(tmp_path: Path) -> None:
    folder = _round2(tmp_path, [("R2A-001", "A-017", "consensus")])
    report = json.loads((folder / "verify_report.json").read_text("utf-8"))
    report["reviewed"]["R2A-099"] = report["reviewed"]["R2A-001"]  # 후보 파일에 없는 ID
    (folder / "verify_report.json").write_text(json.dumps(report), encoding="utf-8")
    code, out, _ = _run(tmp_path, folder)
    assert code == 2 and not out.exists()


@pytest.mark.parametrize("bad_id", ["X-001", "R1A-001", "R2C-001"])
def test_ids_without_an_extra_round_prefix_are_refused(tmp_path: Path, bad_id: str) -> None:
    # 회차 머리(R2 이상 · A/B 좌석)가 아니면 받지 않는다 — 1회차 겹침 검사만으로는 못 잡는 모양
    folder = _round2(tmp_path, [(bad_id, "A-017", "consensus")])
    code, out, _ = _run(tmp_path, folder)
    assert code == 2 and not out.exists()


def test_round2_decisions_naming_a_round1_id_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 2회차 판정 파일이 1회차 ID를 살리면(2회차 불일치가 아니다) 예외로 터지지 않고 거부한다
    text = "시작: 2026-12-05T10:00+09:00\n종료: 2026-12-05T10:05+09:00\n살림: A-001\n"
    folder = _round2(tmp_path, [("R2A-001", "A-017", "disagree")], decisions=text)
    code, out, _ = _run(tmp_path, folder)
    assert code == 2 and not out.exists()
    assert "REVIEW_REFUSED" in capsys.readouterr().out


def test_generate_round2_without_out_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 기본 --out은 2단계 연립 후보 파일이다 — 다른 단원 회차 후보를 거기 덧붙이지 않는다.
    # 기본 경로를 임시 폴더로 돌려 두어, 가드가 빠져도 저장소 파일은 오염되지 않는다
    from golden.content import generate as gen

    default = tmp_path / "default_candidates.jsonl"
    monkeypatch.setattr(gen, "CANDIDATES_PATH", default)
    monkeypatch.setattr(gen, "REJECTS_PATH", tmp_path / "default_rejects.jsonl")
    with pytest.raises(SystemExit):
        gen.main(["--spec", str(_LI_SPEC), "--seat", "A", "--n", "2", "--round", "2"])
    assert not default.exists()
