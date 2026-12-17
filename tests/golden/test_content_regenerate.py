"""S48 결함 재생성 — `generate --regenerate` · `review --regenerate`(인용 F-Q2).

무엇을 고정하는가(지시문 S48 할 일 1~4 · 공통 규칙 6·11)
1. 스펙 부분집합: 대상 자리의 난이도·오개념 슬롯만 바뀐다(나머지 스펙 칸은 그대로).
2. 프롬프트(생성·검토 모두)에 대상 문항 ID·교체 전 문항의 글·결함 사유·학생 닉네임이 없다
   — 문자열 검사. 연계 오개념도 그 자리 슬롯만 실린다.
3. 가짜 모드(`GOLDEN_FAKE_LLM=1`) 재생성 전체: 생성 A·B → V1~V4 → 교체. 교체 문항은 같은 ID ·
   새 `cand_id`·`source` · 보관 폴더에 교체 전 문항 · 사이드카에 회차 기록 · 대상 밖 29문항 불변.
4. 교체 실패는 실패로 기록한다 — 문항 수는 30 그대로(빼지 않는다) · 원 문항 그대로.
5. 불일치만 있고 Kiki 판정이 없으면 아무것도 쓰지 않고 거부 · 판정이 있으면 살린 후보로 교체.
6. 남은 문항과 식이 같은 후보는 건너뛴다 · 가짜 후보는 가짜 모드에서만 받는다 · 두 번 돌리면 거부.
테스트는 실제 LLM을 부르지 않는다(가짜 좌석만).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from golden.content.spec import SPEC_PATH, Spec, SpecError, load_spec, subset_spec

from golden.content import generate as gen
from golden.content import review as rv
from golden.content import verify as ver

_REPO = Path(__file__).resolve().parents[2]
# S68R1: 확정 파일은 단원 폴더(옛 `golden/data/problems_sys_eq*.json` 사본은 지웠다)
_UNIT_DIR = _REPO / "src" / "backend" / "golden" / "units" / "sys_eq"
_PROBLEMS = _UNIT_DIR / "problems.json"
_PROVENANCE = _UNIT_DIR / "problems_provenance.json"
_REGEN_LIST = _REPO / "golden" / "reports_phase2" / "S45" / "재생성_목록.md"
_TARGET = "SE-06"


def _spec() -> Spec:
    return load_spec(SPEC_PATH)


# S48 r1 교체(2026-12-02) 뒤에는 실제 확정 파일의 SE-06이 이미 새 후보다. 이 테스트들은 교체 **전** 모양을
# 재현해야 하므로, 보관 파일이 있으면 그 자리만 교체 전 문항으로 되돌린 사본을 쓴다(실제 파일은 건드리지 않음).
_ARCHIVE = _REPO / "golden" / "content" / "replaced" / "SE-06_A-022.json"


def _before_append_count() -> int:
    """S77: 이어 붙이기 전 문항 수 — 사이드카 첫 이어 붙이기 회차의 `record_count_before`(없으면 전부)."""
    meta = json.loads(_PROVENANCE.read_text(encoding="utf-8"))
    rounds = meta.get("append_rounds") or []
    return int(rounds[0]["record_count_before"]) if rounds else int(meta["record_count"])


def _problems() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = json.loads(_PROBLEMS.read_text(encoding="utf-8"))
    # S77: 4단계가 31~60을 뒤에 이어 붙였다. 재생성은 30문항 확정 파일(3단계 스펙 count 30) 위의 일이라
    # 이어 붙이기 전 앞 30문항만 쓴다
    data = data[: _before_append_count()]
    assert len(data) == 30
    if _ARCHIVE.is_file():
        before = json.loads(_ARCHIVE.read_text(encoding="utf-8"))["problem"]
        data = [before if p["id"] == before["id"] else p for p in data]
    return data


def _provenance_before() -> dict[str, Any]:
    """교체 전 사이드카 — 회차 기록(`regeneration`) 칸을 뺀 사본."""
    data: dict[str, Any] = json.loads(_PROVENANCE.read_text(encoding="utf-8"))
    data.pop("regeneration", None)
    # S77: 이어 붙이기 회차 기록도 뺀다(그 전 30문항 상태 · `record_count`도 그때 값)
    data["record_count"] = _before_append_count()
    data.pop("append_rounds", None)
    return data


def _target_row() -> dict[str, Any]:
    return next(p for p in _problems() if p["id"] == _TARGET)


# 결함 사유를 가리키는 일반 낱말 — 생성 프롬프트에만 건다. 검토 프롬프트의 루브릭에는 1회차부터
# "중의성 없음" 항목이 있다(모든 후보에 같은 루브릭 · S38) — 그쪽은 1회차와 같은 글인지로 본다
_GENERIC_NEEDLES = ("중의성", "유일하지", "결함", "재생성", "교체", "x>y", "x > y", "probe3")


def _forbidden_needles() -> list[str]:
    """프롬프트에 있으면 안 되는 문자열 — 대상 ID·교체 전 문항의 글·S45 기록의 결함 사유 칸."""
    row = _target_row()
    needles = [
        _TARGET,
        str(row["cand_id"]),
        str(row["stem"]),
        str(row["hint1"]),
        str(row["source"]),
        *[str(e) for e in row["equations"]],
    ]
    # S45 재생성 목록 표의 「결함 종류」·「근거」 칸(사람이 보는 기록 — 프롬프트에 넣지 않는다)
    rows = [
        line
        for line in _REGEN_LIST.read_text(encoding="utf-8").splitlines()
        if line.startswith(f"| {_TARGET} ")
    ]
    assert len(rows) == 1, "S45 재생성 목록에서 대상 줄을 찾지 못했다(검사가 공허해진다)"
    cells = [c.strip() for c in rows[0].strip("|").split("|")]
    needles += [cells[5], cells[6][:40]]
    return needles


_NICKNAME = re.compile(r"\b(?:sim|stu)-[A-Za-z0-9]+-\d+")


def _assert_clean(text: str, *, generic: bool = True) -> None:
    needles = _forbidden_needles() + (list(_GENERIC_NEEDLES) if generic else [])
    for needle in needles:
        assert needle not in text, f"프롬프트에 {needle!r}"
    assert not _NICKNAME.search(text), "프롬프트에 학생 닉네임"


# ── 1. 스펙 부분집합 ─────────────────────────────────────────────────────────


def test_subset_spec_changes_only_count_difficulty_and_slots() -> None:
    spec = _spec()
    sub = subset_spec(spec, [(1, ("M0029",))])
    changed = {k for k in set(spec.raw) | set(sub.raw) if spec.raw.get(k) != sub.raw.get(k)}
    assert changed == {"count", "difficulty", "misconception_slots"}
    assert sub.count == 1 and sub.difficulty == {1: 1}
    assert sub.misconception_slots == ("M0029",)
    assert sub.version == spec.version and sub.hash != spec.hash
    assert sub.difficulty_plan(2) == [1, 1]
    assert spec.misconception_slots is None  # 원 스펙은 그대로


@pytest.mark.parametrize(
    ("slots", "needle"),
    [([], "비었다"), ([(4, ("M0029",))], "난이도"), ([(1, ())], "슬롯이 빈")],
)
def test_subset_spec_rejects_bad_slots(slots: Any, needle: str) -> None:
    with pytest.raises(SpecError, match=needle):
        subset_spec(_spec(), slots)


def test_targets_read_difficulty_and_slot_from_confirmed_file() -> None:
    row = _target_row()
    (target,) = gen.load_regen_targets(_PROBLEMS, [_TARGET])
    assert target.slot() == (row["difficulty"], tuple(row["misconception_ids"]))
    with pytest.raises(ValueError, match="없는 ID"):
        gen.load_regen_targets(_PROBLEMS, ["SE-99"])


@pytest.mark.parametrize("text", ["", "SE-6", "A-022", "SE-06,SE-06", "SE-06;rm"])
def test_parse_target_ids_rejects_bad_text(text: str) -> None:
    with pytest.raises(ValueError):
        gen.parse_target_ids(text)


def test_unusable_slot_stops_instead_of_dropping() -> None:
    # M0228은 S36이 "적용 대상 아님"으로 적은 오개념 — 조용히 빼지 않고 멈춘다
    sub = subset_spec(_spec(), [(2, ("M0228",))])
    with pytest.raises(ValueError, match="오개념 슬롯을 쓸 수 없다"):
        gen.usable_misconceptions(sub)


def test_regen_n_and_prefix_follow_first_round_ratio() -> None:
    assert [gen.regen_n_per_seat(k) for k in (1, 2, 3, 30)] == [2, 3, 5, 45]
    assert gen.regen_id_prefix(1, "A") == "R1A"
    with pytest.raises(ValueError):
        gen.regen_id_prefix(0, "A")


# ── 2. 프롬프트에 대상·결함·학생이 없다 ───────────────────────────────────────


def _capture_fake_generate(
    monkeypatch: pytest.MonkeyPatch,
) -> list[gen.Prompt]:
    """가짜 생성 좌석을 감싸 보낸 프롬프트를 모은다(응답은 원래 가짜 그대로)."""
    sent: list[gen.Prompt] = []
    original = gen.fake_call

    def _wrapped(spec: Spec, seat: str) -> tuple[gen.CallFn, str]:
        call, model = original(spec, seat)

        async def _call(prompt: gen.Prompt) -> gen.CallResult:
            sent.append(prompt)
            return await call(prompt)

        return _call, model

    monkeypatch.setattr(gen, "fake_call", _wrapped)
    return sent


def _capture_fake_review(monkeypatch: pytest.MonkeyPatch) -> list[gen.Prompt]:
    sent: list[gen.Prompt] = []
    original = ver.fake_review_call

    def _wrapped(seat: str) -> tuple[gen.CallFn, str]:
        call, model = original(seat)

        async def _call(prompt: gen.Prompt) -> gen.CallResult:
            sent.append(prompt)
            return await call(prompt)

        return _call, model

    monkeypatch.setattr(ver, "fake_review_call", _wrapped)
    return sent


def _gen_cli(work: Path, seat: str, problems: Path) -> int:
    run = work / "regen"
    return gen.main(
        [
            "--seat",
            seat,
            "--regenerate",
            _TARGET,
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


def _setup(tmp_path: Path) -> tuple[Path, Path]:
    """실제 확정 파일·사이드카의 사본(테스트는 사본만 바꾼다)."""
    (tmp_path / "regen").mkdir()
    problems = tmp_path / "problems_sys_eq.json"
    provenance = tmp_path / "problems_sys_eq_provenance.json"
    problems.write_text(rv._dump_problems(_problems()), encoding="utf-8")
    provenance.write_text(
        json.dumps(_provenance_before(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return problems, provenance


def test_generation_prompts_carry_only_the_spec_subset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    sent = _capture_fake_generate(monkeypatch)
    problems, _ = _setup(tmp_path)
    assert _gen_cli(tmp_path, "A", problems) == 0
    assert _gen_cli(tmp_path, "B", problems) == 0
    assert len(sent) == 2  # 좌석마다 한 묶음(후보 2개)
    other_ids = {m["mis_id"] for m in gen.usable_misconceptions(_spec())} - {"M0029"}
    assert other_ids  # 원 스펙에는 다른 오개념이 있다(아래 검사가 공허하지 않게)
    for prompt in sent:
        text = prompt.system + "\n" + prompt.user
        _assert_clean(text)
        assert "M0029" in text
        assert not any(mid in text for mid in other_ids), "그 자리 슬롯 밖 오개념이 실렸다"
        assert "difficulty_targets: [1, 1]" in prompt.user


def test_review_prompts_carry_no_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    sent = _capture_fake_review(monkeypatch)
    problems, _ = _setup(tmp_path)
    for seat in ("A", "B"):
        assert _gen_cli(tmp_path, seat, problems) == 0
    run = tmp_path / "regen"
    args = ["--candidates", str(run / "candidates.jsonl"), "--out-dir", str(run), "--no-bank"]
    assert ver.main(args) == 0
    assert sent
    # 검토 고정 부분은 1회차(원 스펙)와 글자까지 같다 — 재생성용으로 더한 것이 없다
    first_round_system = ver.build_review_prompt(_spec(), {}).system
    for prompt in sent:
        assert prompt.system == first_round_system
        _assert_clean(prompt.system + "\n" + prompt.user, generic=False)


def test_prompt_check_is_not_vacuous() -> None:
    # 검사 자체의 변별력 — 대상 ID나 교체 전 본문을 넣으면 잡힌다
    with pytest.raises(AssertionError):
        _assert_clean(f"이 문항({_TARGET})을 다시 만든다")
    with pytest.raises(AssertionError):
        _assert_clean(str(_target_row()["stem"]))
    with pytest.raises(AssertionError):
        _assert_clean("학생 sim-P3-01 의 답")


# ── 3. 가짜 모드 전체 경로 ────────────────────────────────────────────────────


def _run_verify(run: Path) -> dict[str, Any]:
    args = ["--candidates", str(run / "candidates.jsonl"), "--out-dir", str(run), "--no-bank"]
    assert ver.main(args) == 0
    report: dict[str, Any] = json.loads((run / "verify_report.json").read_text("utf-8"))
    return report


def _review_cli(work: Path, problems: Path, provenance: Path, *extra: str) -> int:
    return rv.main(
        [
            "--regenerate",
            _TARGET,
            "--regen-dir",
            str(work / "regen"),
            "--out",
            str(problems),
            "--provenance",
            str(provenance),
            "--archive-dir",
            str(work / "replaced"),
            *extra,
        ]
    )


def _save_all_disagree(run: Path, report: dict[str, Any]) -> None:
    """Kiki 판정 흉내 — 불일치를 모두 살린 판정 파일(불일치가 없으면 쓰지 않는다)."""
    disagree = sorted(c for c, v in report["reviewed"].items() if v["bucket"] == "disagree")
    if disagree:
        (run / "review_decisions.txt").write_text(
            "시작: 2026-12-03T10:00+09:00\n종료: 2026-12-03T10:06+09:00\n"
            f"살림: {' '.join(disagree)}\n",
            encoding="utf-8",
        )


def test_fake_end_to_end_replaces_keeping_id_and_archives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    problems, provenance = _setup(tmp_path)
    before = json.loads(problems.read_text("utf-8"))
    prov_before = json.loads(provenance.read_text("utf-8"))
    for seat in ("A", "B"):
        assert _gen_cli(tmp_path, seat, problems) == 0
    run = tmp_path / "regen"
    cands = rv.load_candidates(run / "candidates.jsonl")
    assert len(cands) == 4 and all(str(c["cand_id"]).startswith(("R1A-", "R1B-")) for c in cands)
    _save_all_disagree(run, _run_verify(run))
    assert _review_cli(tmp_path, problems, provenance) == 0
    assert "REGEN_REPLACE_DONE" in capsys.readouterr().out

    after = json.loads(problems.read_text("utf-8"))
    assert [p["id"] for p in after] == [p["id"] for p in before]  # 30개 · 순서 그대로
    old = next(p for p in before if p["id"] == _TARGET)
    new = next(p for p in after if p["id"] == _TARGET)
    assert new["cand_id"] != old["cand_id"] and str(new["cand_id"]).startswith("R1")
    assert new["source"] == f"pipeline:{new['source'].split(':')[1]}:{new['cand_id']}"
    assert new["source"] != old["source"]
    assert new["difficulty"] == old["difficulty"]
    assert set(old["misconception_ids"]) <= set(new["misconception_ids"])
    # 대상 밖 29문항은 한 글자도 바뀌지 않는다
    for b, a in zip(before, after, strict=True):
        if b["id"] != _TARGET:
            assert json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)
    assert rv.validate_problems(after, _spec()) == []

    archive = tmp_path / "replaced" / f"{_TARGET}_{old['cand_id']}.json"
    kept = json.loads(archive.read_text("utf-8"))
    assert kept["problem"] == old and kept["replaced_by"] == new["cand_id"]

    prov = json.loads(provenance.read_text("utf-8"))
    assert {k: v for k, v in prov.items() if k != "regeneration"} == prov_before
    (entry,) = prov["regeneration"]
    assert entry["replaced"][0]["new_cand_id"] == new["cand_id"]
    assert entry["replaced"][0]["old_cand_id"] == old["cand_id"] and entry["failed"] == []

    result = json.loads((run / "regen_result.json").read_text("utf-8"))
    assert result["success_rate"] == 1.0 and result["candidates"] == 4
    assert result["regen_yield"] == 0.25

    # 두 번 돌리면 거부하고 아무것도 바꾸지 않는다
    snapshot = problems.read_bytes()
    assert _review_cli(tmp_path, problems, provenance) == 2
    assert problems.read_bytes() == snapshot


# ── 4~6. 손으로 만든 회차 폴더 ───────────────────────────────────────────────


def _cand(cid: str, x: int, y: int, *, level: int = 1, **over: Any) -> dict[str, Any]:
    """해 (x, y)인 재생성 후보 — 2x + y = s, x - 3y = d(확정 30문항과 식이 겹치지 않는 꼴)."""
    base: dict[str, Any] = {
        "cand_id": cid,
        "unit": "sys_eq",
        "stem": f"다음 연립방정식을 푸시오. $2x+y={2 * x + y}$, $x-3y={x - 3 * y}$",
        "equations": [f"2*x + y - ({2 * x + y})", f"x - 3*y - ({x - 3 * y})"],
        "answer": [str(x), str(y)],
        "difficulty": level,
        "misconception_ids": ["M0029"],
        "situation": "",
        "hint1": "한 식을 정리해 다른 식에 넣어 보세요.",
        "gen_model": "gen-a" if "A-" in cid else "gen-b",
        "seat": "A" if "A-" in cid else "B",
        "generation_method": "llm",
    }
    base.update(over)
    return base


def _write_run(
    run: Path, cands: list[dict[str, Any]], buckets: dict[str, str], decisions: str | None = None
) -> None:
    run.mkdir(parents=True, exist_ok=True)
    (run / "candidates.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cands), encoding="utf-8"
    )
    report = {
        "candidates": len(cands),
        "stopped_after": "v4",
        "v1_fail": 0,
        "v2_fail": 0,
        "v3_fail": 0,
        "v4": {b: sum(1 for v in buckets.values() if v == b) for b in ("consensus", "disagree")},
        "tokens": {},
        "reviewed": {cid: {"bucket": b} for cid, b in buckets.items()},
    }
    (run / "verify_report.json").write_text(json.dumps(report), encoding="utf-8")
    if decisions is not None:
        (run / "review_decisions.txt").write_text(decisions, encoding="utf-8")


def test_failure_is_recorded_and_the_file_keeps_30(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    problems, provenance = _setup(tmp_path)
    snapshot = problems.read_bytes()
    # 맞는 후보가 없다 — 난이도가 다르거나 슬롯이 다르다
    cands = [_cand("R1A-001", 7, -3, level=2), _cand("R1B-001", 5, 1, misconception_ids=["M0021"])]
    _write_run(tmp_path / "regen", cands, {"R1A-001": "consensus", "R1B-001": "consensus"})
    assert _review_cli(tmp_path, problems, provenance) == 0
    out = capsys.readouterr().out
    assert "failed=1" in out and f"REGEN_FAILED {_TARGET}" in out
    assert problems.read_bytes() == snapshot  # 29개로 줄이지 않고 원 문항 그대로
    assert len(json.loads(problems.read_text("utf-8"))) == 30
    assert not (tmp_path / "replaced").exists()
    (entry,) = json.loads(provenance.read_text("utf-8"))["regeneration"]
    assert entry["replaced"] == [] and entry["failed"][0]["id"] == _TARGET
    assert "맞는 후보 없음" in entry["failed"][0]["reason"]
    result = json.loads((tmp_path / "regen" / "regen_result.json").read_text("utf-8"))
    assert result["success_rate"] == 0.0


def test_zero_candidates_are_recorded_as_failure_and_the_file_keeps_30(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 두 좌석이 모두 0개 — 런북이 검증을 건너뛰어 후보 파일은 비고 검증 보고가 없다
    problems, provenance = _setup(tmp_path)
    snapshot = problems.read_bytes()
    (tmp_path / "regen" / "candidates.jsonl").write_text("", encoding="utf-8")
    assert _review_cli(tmp_path, problems, provenance) == 0
    out = capsys.readouterr().out
    assert "failed=1" in out and f"REGEN_FAILED {_TARGET}" in out
    assert problems.read_bytes() == snapshot
    assert len(json.loads(problems.read_text("utf-8"))) == 30
    assert not (tmp_path / "replaced").exists()
    (entry,) = json.loads(provenance.read_text("utf-8"))["regeneration"]
    assert entry["replaced"] == [] and entry["candidates"] == 0
    assert entry["failed"] == [{"id": _TARGET, "reason": rv.ZERO_CANDIDATES_REASON}]
    result = json.loads((tmp_path / "regen" / "regen_result.json").read_text("utf-8"))
    assert result["success_rate"] == 0.0 and result["regen_yield"] is None
    assert result["verified"] is False
    assert result["failed"][0]["reason"] == rv.ZERO_CANDIDATES_REASON


def test_candidates_without_verify_report_are_refused(tmp_path: Path) -> None:
    # 대조 — 후보는 있는데 검증 보고만 없으면 검증을 안 돌린 것이라 거부(실패로 기록하지 않는다)
    problems, provenance = _setup(tmp_path)
    snap = (problems.read_bytes(), provenance.read_bytes())
    (tmp_path / "regen" / "candidates.jsonl").write_text(
        json.dumps(_cand("R1A-001", 7, -3), ensure_ascii=False) + "\n", encoding="utf-8"
    )
    assert _review_cli(tmp_path, problems, provenance) == 2
    assert (problems.read_bytes(), provenance.read_bytes()) == snap
    assert not (tmp_path / "regen" / "regen_result.json").exists()


def test_disagreement_without_decisions_refuses_and_writes_nothing(tmp_path: Path) -> None:
    problems, provenance = _setup(tmp_path)
    snap = (problems.read_bytes(), provenance.read_bytes())
    _write_run(tmp_path / "regen", [_cand("R1A-001", 7, -3)], {"R1A-001": "disagree"})
    assert _review_cli(tmp_path, problems, provenance) == 2
    assert (problems.read_bytes(), provenance.read_bytes()) == snap
    assert not (tmp_path / "regen" / "regen_result.json").exists()


def test_disagreement_that_cannot_fill_any_slot_is_failure_not_kiki_review(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """S59 ⑫ — 불일치를 모두 살려도 자리를 못 채우면(슬롯·난이도가 다름) Kiki 판정을 요구하지 않는다.

    결과를 바꿀 수 없는 검토는 검토 시간을 쓰게만 한다. 교체 실패로 기록하고 문항 파일은 그대로다.
    """
    problems, provenance = _setup(tmp_path)
    snapshot = problems.read_bytes()
    cands = [
        _cand("R1A-001", 7, -3, misconception_ids=["M0021"]),  # 슬롯이 다르다
        _cand("R1B-001", 5, 1, level=2),  # 난이도가 다르다
    ]
    _write_run(tmp_path / "regen", cands, {"R1A-001": "disagree", "R1B-001": "disagree"})
    assert _review_cli(tmp_path, problems, provenance) == 0
    out = capsys.readouterr().out
    assert f"REGEN_FAILED {_TARGET}" in out and "REGEN_REFUSED" not in out
    assert problems.read_bytes() == snapshot
    assert not (tmp_path / "replaced").exists()
    result = json.loads((tmp_path / "regen" / "regen_result.json").read_text("utf-8"))
    assert result["success_rate"] == 0.0 and result["kiki_review_minutes"] is None
    assert "결과를 바꿀 수 없다" in result["kiki_review_minutes_note"]
    assert "맞는 후보 없음" in result["failed"][0]["reason"]


def test_one_usable_disagreement_still_needs_kiki(tmp_path: Path) -> None:
    """대조 — 불일치 가운데 하나라도 살리면 자리를 채울 수 있으면 지금처럼 판정을 요구한다(exit 2)."""
    problems, provenance = _setup(tmp_path)
    snap = (problems.read_bytes(), provenance.read_bytes())
    cands = [_cand("R1A-001", 7, -3, misconception_ids=["M0021"]), _cand("R1B-001", 5, 1)]
    _write_run(tmp_path / "regen", cands, {"R1A-001": "disagree", "R1B-001": "disagree"})
    assert _review_cli(tmp_path, problems, provenance) == 2
    assert (problems.read_bytes(), provenance.read_bytes()) == snap
    assert not (tmp_path / "regen" / "regen_result.json").exists()


def test_two_targets_where_partial_saving_fills_more_still_need_kiki(tmp_path: Path) -> None:
    """대상 둘 반례(golden-reviewer) — 불일치를 「모두」 살려 차례로 고르면 채우는 자리 수가 같지만,
    일부만 살리면 더 채울 수 있다. 이때 판정 생략은 결과를 바꿀 수 있는 검토를 숨기므로 거부해야 한다.

    SE-06(난이도 1 · M0029) · SE-07(난이도 1 · M0021).
    - 합의 C(`R1A-001`)는 SE-07에만 맞고 식 K.
    - 불일치 D1(`R1A-002`)은 SE-06에 맞고 식이 C와 같은 K, D2(`R1B-001`)도 SE-06에 맞고 식이 다르다.
    - 모두 살리면 SE-06←D1 뒤 SE-07의 C가 식 중복으로 빠져 1자리(살리지 않아도 SE-07←C로 1자리).
    - D2만 살리면 2자리 — 판정이 결과를 바꾼다.
    """
    problems, provenance = _setup(tmp_path)
    snap = (problems.read_bytes(), provenance.read_bytes())
    slots = {p["id"]: p["misconception_ids"] for p in _problems()}
    assert slots["SE-06"] == ["M0029"] and slots["SE-07"] == ["M0021"]  # 픽스처 전제
    cands = [
        _cand("R1A-001", 7, -3, misconception_ids=["M0021"]),
        _cand("R1A-002", 7, -3),
        _cand("R1B-001", 5, 1),
    ]
    buckets = {"R1A-001": "consensus", "R1A-002": "disagree", "R1B-001": "disagree"}
    _write_run(tmp_path / "regen", cands, buckets)
    code = rv.main(
        [
            "--regenerate",
            "SE-06,SE-07",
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
    assert code == 2
    assert (problems.read_bytes(), provenance.read_bytes()) == snap
    assert not (tmp_path / "regen" / "regen_result.json").exists()


def test_saved_disagreement_replaces_and_review_minutes_are_kept(tmp_path: Path) -> None:
    problems, provenance = _setup(tmp_path)
    decisions = "시작: 2026-12-03T10:00+09:00\n종료: 2026-12-03T10:04+09:00\n살림: R1B-001\n"
    cands = [_cand("R1A-001", 7, -3), _cand("R1B-001", 5, 1)]
    _write_run(tmp_path / "regen", cands, {"R1A-001": "reject", "R1B-001": "disagree"}, decisions)
    assert _review_cli(tmp_path, problems, provenance) == 0
    new = next(p for p in json.loads(problems.read_text("utf-8")) if p["id"] == _TARGET)
    assert new["cand_id"] == "R1B-001"
    result = json.loads((tmp_path / "regen" / "regen_result.json").read_text("utf-8"))
    assert result["kiki_review_minutes"] == 4.0 and result["replaced"][0]["bucket"] == "saved"


def test_candidate_equal_to_a_kept_problem_is_skipped(tmp_path: Path) -> None:
    problems, provenance = _setup(tmp_path)
    kept = next(p for p in _problems() if p["id"] != _TARGET and p["difficulty"] == 1)
    x, y = (int(v) for v in kept["answer"].strip("()").split(", "))
    dup = _cand("R1A-001", x, y, equations=list(kept["equations"]), hint1="식을 정리해 보세요.")
    cands = [dup, _cand("R1A-002", 7, -3)]
    _write_run(tmp_path / "regen", cands, {"R1A-001": "consensus", "R1A-002": "consensus"})
    assert _review_cli(tmp_path, problems, provenance) == 0
    new = next(p for p in json.loads(problems.read_text("utf-8")) if p["id"] == _TARGET)
    assert new["cand_id"] == "R1A-002"
    result = json.loads((tmp_path / "regen" / "regen_result.json").read_text("utf-8"))
    assert result["skipped"][_TARGET][0][0] == "R1A-001"


def test_fake_candidates_are_refused_outside_fake_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GOLDEN_FAKE_LLM", raising=False)
    problems, provenance = _setup(tmp_path)
    snapshot = problems.read_bytes()
    cand = _cand("R1A-001", 7, -3, generation_method="fake")
    _write_run(tmp_path / "regen", [cand], {"R1A-001": "consensus"})
    assert _review_cli(tmp_path, problems, provenance) == 2
    assert problems.read_bytes() == snapshot


def test_decisions_read_regen_ids() -> None:
    text = "시작: 2026-12-03T10:00+09:00\n종료: 2026-12-03T10:05+09:00\n살림: R1A-001 R1B-002\n"
    d = rv.parse_decisions(text, {"R1A-001", "R1B-002", "R1B-003"})
    assert d.saved == {"R1A-001", "R1B-002"}


def test_committed_r1_replacement_agrees_with_the_live_file() -> None:
    """S48 r1 실제 교체 기록(결과 파일 · 보관 파일 · 사이드카)이 확정 파일과 서로 맞는다."""
    # S68R1: r1 기록 폴더를 `golden/content/regen/r1`에서 단원 규칙 자리로 옮겼다(내용 그대로).
    # 기록은 커밋돼 있으므로 없으면 건너뛰지 않고 실패한다(옮기다 잃은 것을 skip으로 숨기지 않는다).
    result_path = gen.regen_run_dir(1, "sys_eq") / "regen_result.json"
    assert (
        result_path
        == _REPO / "golden" / "content" / "sys_eq" / "regen" / "r1" / "regen_result.json"
    )
    result = json.loads(result_path.read_text(encoding="utf-8"))
    # 기록 안의 `regen_dir`은 쓸 때의 경로(옮기기 전) 그대로다 — 기록은 고치지 않는다
    assert result["regen_dir"] == "golden/content/regen/r1"
    live = {p["id"]: p for p in json.loads(_PROBLEMS.read_text(encoding="utf-8"))}
    # S77: 4단계가 31~60을 이어 붙여 60문항이다 — r1 교체 자리는 그 전 30문항 안에 있다
    assert len(live) == 60 and _before_append_count() == 30
    for item in result["replaced"]:
        assert int(item["id"][3:]) <= 30
        assert live[item["id"]]["cand_id"] == item["new_cand_id"]
        archived = json.loads((_REPO / item["archive"]).read_text(encoding="utf-8"))
        assert archived["problem"]["id"] == item["id"]
        assert archived["problem"]["cand_id"] == item["old_cand_id"]
    meta = json.loads(_PROVENANCE.read_text(encoding="utf-8"))
    assert meta["record_count"] == len(live) and "regeneration" in meta  # S77: 60
