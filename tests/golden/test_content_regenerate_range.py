"""S59 ⑫ — 결함 재생성(S48 경로)을 일차부등식(답 유형 range)에도 쓴다(인용 F-Q2).

무엇을 고정하는가(지시문 S59 할 일 ⑫ · S58 보고 6절 「`--regenerate`는 아직 연립 전용」)
1. 대상 ID 형식은 스펙의 확정 ID 접두를 따른다 — 일차부등식 스펙이면 `LI-24`를 받고 `SE-06`은
   거부한다. 접두를 주지 않으면 2단계 규칙(`SE-`) 그대로다.
2. 회차 폴더: 모든 단원이 단원 폴더(`golden/content/<unit>/regen/r<N>`) — 같은 회차 번호가 두 단원에서
   섞이지 않는다. S68R1: 연립만 2단계 경로(`golden/content/regen/`)를 쓰던 단원 비교 분기를 지우고
   연립 r1 기록을 `golden/content/sys_eq/regen/r1`로 옮겼다.
3. 생성기의 확정 문항 파일 기본값은 스펙 단원의 단원 폴더 `problems.json`이다(S68R1 · 옛 `golden/data`
   사본은 지웠다).
4. 결함 자리 `LI-24`(S59 ⑪)는 난이도 3과 오개념 슬롯 둘(`M0564`·`M0028`)을 부분집합 스펙에 싣는다 —
   교체 후보는 두 슬롯을 모두 가져야 한다(S48 규칙 그대로 · 실제 재생성의 실패 위험).
5. 가짜 모드 전체 경로(생성 A·B → V1~V4 → 교체)가 일차부등식에서 돈다 — 가짜 생성기는 후보 하나에
   오개념 하나만 붙이므로 슬롯이 하나인 같은 난이도 자리(`LI-28`)로 돌린다. 같은 ID ·
   새 `cand_id`(`R3`) · 보관 파일 · 사이드카 회차 기록 · 대상 밖 29문항 불변 · 확정 파일 검사 통과.
테스트는 실제 LLM을 부르지 않는다(가짜 좌석만). 실제 확정 파일은 사본만 바꾼다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from golden.content.spec import REPO_ROOT, load_spec

from golden.content import generate as gen
from golden.content import review as rv
from golden.content import verify as ver

_SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_linear_ineq.yaml"
_UNIT_DIR = REPO_ROOT / "src" / "backend" / "golden" / "units" / "linear_ineq"
_PROBLEMS = _UNIT_DIR / "problems.json"
_PROVENANCE = _UNIT_DIR / "problems_provenance.json"
_DEFECT = "LI-24"  # S59 ⑪ 결함 문항(실제 재생성 대상)
_TARGET = "LI-28"  # 가짜 끝-끝 경로용(난이도 3 · 슬롯 하나 — 가짜 생성기가 채울 수 있는 자리)
_ROUND = "3"  # 일차부등식 회차 번호는 S58 재실행(2) 다음부터 잇는다(DECISIONS_AUTO S58)


# ── 1. 대상 ID 형식 ─────────────────────────────────────────────────────────


def test_target_ids_follow_the_spec_prefix() -> None:
    assert gen.parse_target_ids("LI-24", "LI-") == ["LI-24"]
    assert gen.parse_target_ids("LI-24, LI-03", "LI-") == ["LI-24", "LI-03"]
    assert gen.parse_target_ids("SE-06") == ["SE-06"]  # 접두를 안 주면 2단계 규칙 그대로


@pytest.mark.parametrize(
    ("text", "prefix"),
    [
        ("SE-06", "LI-"),  # 다른 단원 ID
        ("LI-24", "SE-"),
        ("LI-24", None),  # 기본 접두는 SE-
        ("LI-4", "LI-"),
        ("LI-24,LI-24", "LI-"),
        ("A-009", "LI-"),  # 후보 ID는 대상이 아니다
        ("LI-24;rm", "LI-"),
    ],
)
def test_target_ids_reject_other_shapes(text: str, prefix: str | None) -> None:
    with pytest.raises(ValueError):
        if prefix is None:
            gen.parse_target_ids(text)
        else:
            gen.parse_target_ids(text, prefix)


# ── 2·3. 회차 폴더 · 확정 파일 기본값 ────────────────────────────────────────


def test_regen_run_dir_is_one_rule_for_every_unit() -> None:
    # S68R1: 연립도 단원 폴더 규칙 — 옛 2단계 경로 상수·단원 비교 분기는 없다
    assert (
        gen.regen_run_dir(1, "sys_eq")
        == REPO_ROOT / "golden" / "content" / "sys_eq" / "regen" / "r1"
    )
    assert gen.regen_run_dir(3, "linear_ineq") == (
        REPO_ROOT / "golden" / "content" / "linear_ineq" / "regen" / "r3"
    )
    assert not hasattr(gen, "REGEN_DIR") and not hasattr(gen, "_PHASE2_UNIT")
    assert not (REPO_ROOT / "golden" / "content" / "regen").exists()  # 2단계 r1 기록은 옮겼다


def test_default_problems_file_follows_the_spec_unit() -> None:
    assert (
        gen.unit_problems_path("sys_eq")
        == REPO_ROOT / "src" / "backend" / "golden" / "units" / "sys_eq" / "problems.json"
    )
    assert gen.unit_problems_path("linear_ineq") == _PROBLEMS
    assert not hasattr(gen, "SYS_EQ_PROBLEMS_PATH")


# ── 4. 결함 자리의 스펙 부분집합 ──────────────────────────────────────────────


def test_defect_slot_carries_both_misconceptions() -> None:
    (target,) = gen.load_regen_targets(_PROBLEMS, gen.parse_target_ids(_DEFECT, "LI-"))
    assert target.slot() == (3, ("M0564", "M0028"))
    sub = gen.regen_spec(load_spec(_SPEC_PATH), [target])
    assert sub.unit == "linear_ineq" and sub.difficulty == {3: 1}
    assert tuple(sub.misconception_slots or ()) == ("M0028", "M0564")
    assert gen.regen_n_per_seat(1) == 2


# ── 5. 가짜 모드 전체 경로 ────────────────────────────────────────────────────


def _setup(tmp_path: Path) -> tuple[Path, Path]:
    """실제 확정 파일·사이드카의 사본(회차 기록 칸은 뺀다 · 테스트는 사본만 바꾼다)."""
    (tmp_path / "regen").mkdir()
    problems = tmp_path / "problems_linear_ineq.json"
    provenance = tmp_path / "problems_linear_ineq_provenance.json"
    prov: dict[str, Any] = json.loads(_PROVENANCE.read_text(encoding="utf-8"))
    prov.pop("regeneration", None)
    # S77: 4단계가 31~60을 뒤에 이어 붙였다. 재생성은 30문항 확정 파일(3단계 스펙 count 30) 위의 일이라
    # 이어 붙이기 전 상태(앞 30문항 · 회차 기록 없음 · `record_count` 30)를 되살려 쓴다
    rounds = prov.pop("append_rounds", None) or []
    before = rounds[0]["record_count_before"] if rounds else prov["record_count"]
    rows = json.loads(_PROBLEMS.read_text(encoding="utf-8"))
    assert before == 30 and [p["id"] for p in rows[before:]] == [
        i for r in rounds for i in r["added_ids"]
    ]
    prov["record_count"] = before
    problems.write_text(rv._dump_problems(rows[:before]), encoding="utf-8")
    provenance.write_text(json.dumps(prov, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return problems, provenance


def _gen_cli(work: Path, seat: str, problems: Path) -> int:
    run = work / "regen"
    return gen.main(
        [
            "--spec",
            str(_SPEC_PATH),
            "--seat",
            seat,
            "--regenerate",
            _TARGET,
            "--round",
            _ROUND,
            "--problems",
            str(problems),
            "--out",
            str(run / "candidates.jsonl"),
            "--rejects",
            str(run / "generate_rejects.jsonl"),
            "--summary",
            str(run / f"summary_{seat}.json"),
        ]
    )


def _review_cli(work: Path, problems: Path, provenance: Path) -> int:
    return rv.main(
        [
            "--spec",
            str(_SPEC_PATH),
            "--regenerate",
            _TARGET,
            "--round",
            _ROUND,
            "--regen-dir",
            str(work / "regen"),
            "--out",
            str(problems),
            "--provenance",
            str(provenance),
            "--archive-dir",
            str(work / "replaced"),
        ]
    )


def test_fake_end_to_end_replaces_the_range_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    problems, provenance = _setup(tmp_path)
    before = json.loads(problems.read_text("utf-8"))
    for seat in ("A", "B"):
        assert _gen_cli(tmp_path, seat, problems) == 0
    run = tmp_path / "regen"
    cands = rv.load_candidates(run / "candidates.jsonl")
    assert cands and all(str(c["cand_id"]).startswith(("R3A-", "R3B-")) for c in cands)
    args = ["--spec", str(_SPEC_PATH), "--candidates", str(run / "candidates.jsonl")]
    assert ver.main([*args, "--out-dir", str(run), "--no-bank"]) == 0
    report: dict[str, Any] = json.loads((run / "verify_report.json").read_text("utf-8"))
    disagree = sorted(c for c, v in report["reviewed"].items() if v["bucket"] == "disagree")
    if disagree:  # Kiki 판정 흉내 — 불일치를 모두 살린다
        (run / "review_decisions.txt").write_text(
            "시작: 2026-12-05T10:00+09:00\n종료: 2026-12-05T10:03+09:00\n"
            f"살림: {' '.join(disagree)}\n",
            encoding="utf-8",
        )
    assert _review_cli(tmp_path, problems, provenance) == 0
    assert "REGEN_REPLACE_DONE" in capsys.readouterr().out

    after = json.loads(problems.read_text("utf-8"))
    assert [p["id"] for p in after] == [p["id"] for p in before]  # 30개 · 순서 그대로
    old = next(p for p in before if p["id"] == _TARGET)
    new = next(p for p in after if p["id"] == _TARGET)
    assert str(new["cand_id"]).startswith("R3") and new["cand_id"] != old["cand_id"]
    assert new["answer_kind"] == "range" and new["unit"] == "linear_ineq"
    assert new["difficulty"] == old["difficulty"]
    assert set(old["misconception_ids"]) <= set(new["misconception_ids"])
    for b, a in zip(before, after, strict=True):
        if b["id"] != _TARGET:
            assert json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)
    assert rv.validate_problems(after, load_spec(_SPEC_PATH)) == []

    kept = json.loads((tmp_path / "replaced" / f"{_TARGET}_{old['cand_id']}.json").read_text())
    assert kept["problem"] == old and kept["replaced_by"] == new["cand_id"] and kept["round"] == 3
    (entry,) = json.loads(provenance.read_text("utf-8"))["regeneration"]
    assert entry["round"] == 3 and entry["failed"] == []
    result = json.loads((run / "regen_result.json").read_text("utf-8"))
    assert result["success_rate"] == 1.0


def test_review_refuses_a_target_of_another_unit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """일차부등식 스펙에 연립 ID를 주면 아무것도 쓰지 않고 거부한다(exit 2)."""
    problems, provenance = _setup(tmp_path)
    snapshot = problems.read_bytes()
    code = rv.main(
        [
            "--spec",
            str(_SPEC_PATH),
            "--regenerate",
            "SE-06",
            "--regen-dir",
            str(tmp_path / "regen"),
            "--out",
            str(problems),
            "--provenance",
            str(provenance),
            "--archive-dir",
            str(tmp_path / "replaced"),
        ]
    )
    assert code == 2 and "REGEN_REFUSED" in capsys.readouterr().out
    assert problems.read_bytes() == snapshot


# ── 6. 기본값 배선(경로를 주지 않을 때 스펙 단원을 따른다) ────────────────────


def test_generate_reads_the_unit_problems_file_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--problems`를 안 주면 일차부등식 확정 파일에서 대상을 찾는다(연립 파일이면 없는 ID로 멈춘다)."""
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    out = tmp_path / "c.jsonl"
    args = ["--spec", str(_SPEC_PATH), "--seat", "A", "--regenerate", _TARGET, "--round", _ROUND]
    assert gen.main([*args, "--out", str(out), "--rejects", str(tmp_path / "r.jsonl")]) == 0
    assert out.is_file()


def test_review_default_regen_dir_is_the_unit_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--regen-dir`를 안 주면 단원 폴더의 회차를 본다 — 없는 회차라 거부하고 그 경로를 말한다."""
    problems, provenance = _setup(tmp_path)
    code = rv.main(
        [
            "--spec",
            str(_SPEC_PATH),
            "--regenerate",
            _TARGET,
            "--round",
            "99",
            "--out",
            str(problems),
            "--provenance",
            str(provenance),
            "--archive-dir",
            str(tmp_path / "replaced"),
        ]
    )
    out = capsys.readouterr().out
    assert code == 2 and "회차 폴더가 없다" in out
    assert "golden/content/linear_ineq/regen/r99" in out.replace("\\", "/")


def test_generate_default_out_is_the_unit_regen_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--out`을 안 주면 후보가 단원 회차 폴더에 쌓인다(연립 회차 폴더가 아니다 · 뿌리는 임시 폴더)."""
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    monkeypatch.setattr(gen, "REPO_ROOT", tmp_path)
    args = ["--spec", str(_SPEC_PATH), "--seat", "A", "--regenerate", _TARGET, "--round", _ROUND]
    assert gen.main([*args, "--problems", str(_PROBLEMS)]) == 0
    unit_run = tmp_path / "golden" / "content" / "linear_ineq" / "regen" / f"r{_ROUND}"
    assert (unit_run / "candidates.jsonl").is_file()
    assert not (tmp_path / "golden" / "content" / "sys_eq").exists()  # 연립 회차 폴더가 아니다


# ── 5. 실제 3회차 기록(S59 ⑫ · Kiki 머신 2026-12-05) ─────────────────────────


def test_committed_r3_failure_agrees_with_the_live_file() -> None:
    """3회차 실제 기록: `LI-24` 교체 실패 · 문항 파일은 그대로(`A-009`) · 사이드카와 결과 파일이 맞는다."""
    run = gen.regen_run_dir(3, "linear_ineq")
    result = json.loads((run / "regen_result.json").read_text(encoding="utf-8"))
    assert result["targets"] == [_DEFECT] and result["replaced"] == []
    assert result["success_rate"] == 0.0 and result["candidates"] == 4
    assert result["failed"][0]["id"] == _DEFECT
    assert "결과를 바꿀 수 없다" in result["kiki_review_minutes_note"]
    live = {p["id"]: p for p in json.loads(_PROBLEMS.read_text(encoding="utf-8"))}
    # S77: 4단계가 31~60을 이어 붙여 60문항이다(결함 자리 LI-24는 그 전 30문항 안에 그대로)
    assert len(live) == 60 and live[_DEFECT]["cand_id"] == "A-009"
    # 교체되지 않은 까닭이 기록과 같다 — 후보 넷 모두 자리의 슬롯 둘을 함께 갖지 않는다
    slots = set(live[_DEFECT]["misconception_ids"])
    cands = rv.load_candidates(run / "candidates.jsonl")
    assert len(cands) == 4 and not any(slots <= set(c["misconception_ids"]) for c in cands)
    entries = json.loads(_PROVENANCE.read_text(encoding="utf-8"))["regeneration"]
    assert [e["round"] for e in entries] == [3]
    assert entries[0]["failed"] == result["failed"] and entries[0]["replaced"] == []
