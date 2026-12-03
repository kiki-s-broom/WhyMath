"""S57 문항 파이프라인 range·한 명령·검토 B 좌석 — `golden.content.{range_answer,pipeline}`(인용 F-Q2).

무엇을 고정하는가(지시문 S57 할 일 ④ · 세션 지시 4)
1. range 가짜 후보가 결정론으로 만들어진다(같은 스펙 → 같은 후보 · 모양 inequality 1개·answer 1개).
2. V2 range 긍정(정답 구간 일치 · 표기 통일 ≥·>=·=>) · 부정(방향 반대 · 경계 다름 · 경계 비정수 ·
   이차 · 해 없음 · 해 모든 실수 · x 밖 미지수 · 부등호 둘 · 답 꼴) — 각각 탈락 사유.
3. V1 range(inequality·answer 문자열 1개) · V3 range(두 모델 사이 부등식 조합 일치).
4. 파이프라인 한 명령 가짜 모드 스모크(단원 폴더 · 이미 있으면 거부 · 부등호 분포 보고).
5. 검토 B 기본 좌석이 qwen3:32b이고 합의 규칙·임계값은 그대로.
6. 2단계(pair) 생성·검토 프롬프트가 바이트까지 그대로(해시 동결 — S57 하지 말 것 "프롬프트를 손보지 않는다").
테스트는 실제 LLM을 부르지 않는다(GOLDEN_FAKE_LLM=1 · conftest).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from golden.content.spec import REPO_ROOT, SPEC_PATH, Spec, SpecError, load_spec

from golden.content import generate as gen
from golden.content import pipeline as pipe
from golden.content import range_answer as ra
from golden.content import verify as ver

RANGE_SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_linear_ineq.yaml"


def _range_spec() -> Spec:
    return load_spec(RANGE_SPEC_PATH)


def _rcand(cid: str = "A-001", **over: Any) -> dict[str, Any]:
    """V1~V3를 모두 통과하는 합성 range 후보(필드를 덮어써 결함을 만든다)."""
    base: dict[str, Any] = {
        "cand_id": cid,
        "unit": "linear_ineq",
        "stem": "다음 부등식을 푸시오. $3x - 2 < x + 4$",
        "inequality": "3*x - 2 < x + 4",
        "answer": "x < 3",
        "difficulty": 1,
        "misconception_ids": ["M0021"],
        "situation": "",
        "hint1": "x가 있는 항을 한쪽으로 모아 보세요.",
        "gen_model": "gen-model-a",
        "seat": cid[0],
    }
    base.update(over)
    return base


# ── 스펙 ────────────────────────────────────────────────────────────────────


def test_range_spec_new_keys_are_read() -> None:
    spec = _range_spec()
    assert spec.answer_type == "range"
    assert spec.id_prefix == "LI-"
    assert spec.boundary_domain == "integer"
    assert spec.inequality_signs == {"<": 8, ">": 7, "≤": 8, "≥": 7}
    ref = spec.similarity_reference
    assert ref is not None and ref.name == "problems.jsonl" and ref.is_file()


def test_sys_eq_spec_still_loads_without_new_keys() -> None:
    spec = load_spec(SPEC_PATH)
    assert spec.answer_type == "pair"
    assert (spec.id_prefix, spec.boundary_domain, spec.inequality_signs) == (None, None, None)
    assert spec.similarity_reference is None


@pytest.mark.parametrize(
    ("patch", "needle"),
    [
        ({"answer_type": "matrix"}, "모르는 answer_type"),
        ({"inequality_signs": {"<": 30, "≠": 0}}, "모르는 부등호"),
        ({"inequality_signs": {"<": 8, ">": 7}}, "부등호 배분 합"),
    ],
)
def test_spec_rejects_bad_range_keys(tmp_path: Path, patch: dict[str, Any], needle: str) -> None:
    import yaml

    raw = yaml.safe_load(RANGE_SPEC_PATH.read_text(encoding="utf-8"))
    raw.update(patch)
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(SpecError, match=needle):
        load_spec(path)


# ── 생성기(range) ───────────────────────────────────────────────────────────


def _fake_batch(spec: Spec, seat: str, levels: list[int]) -> list[dict[str, Any]]:
    call, _model = gen.fake_call(spec, seat)
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), levels, 1)
    result = asyncio.run(call(prompt))
    return gen.parse_response(result.text)


def test_range_fake_candidates_are_deterministic_and_well_formed() -> None:
    spec = _range_spec()
    first = _fake_batch(spec, "A", [1, 2, 3, 2])
    again = _fake_batch(spec, "A", [1, 2, 3, 2])
    assert first == again  # 같은 스펙·좌석 → 같은 후보
    assert first != _fake_batch(spec, "B", [1, 2, 3, 2])  # 좌석이 다르면 다른 후보
    for item in first:
        assert isinstance(item["inequality"], str) and isinstance(item["answer"], str)
        assert "equations" not in item
        assert ra.range_reasons(item["inequality"], item["answer"], "integer") == []
    # 정답 부등호 네 종류를 차례로 돈다
    assert {ra.answer_sign(i["inequality"]) for i in first} == set(ra.SIGN_LABELS)


def test_range_generate_writes_inequality_field(tmp_path: Path) -> None:
    spec = _range_spec()
    out, rej = tmp_path / "c.jsonl", tmp_path / "r.jsonl"
    summary = asyncio.run(gen.generate(spec, "A", 7, out_path=out, rejects_path=rej))
    rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert summary.written == 7 and summary.generation_method == "fake"
    assert all("inequality" in r and "equations" not in r for r in rows)
    assert [r["cand_id"] for r in rows][:2] == ["A-001", "A-002"]
    assert all(r["unit"] == "linear_ineq" for r in rows)


def test_range_generator_prompt_shape_has_no_examples() -> None:
    spec = _range_spec()
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3], 1)
    assert '"inequality"' in prompt.system and '"equations"' not in prompt.system
    assert "연립방정식의 두 식" not in prompt.system
    assert gen.example_findings(prompt.system + "\n" + prompt.user) == []


def test_unknown_answer_type_stops_before_prompt() -> None:
    with pytest.raises(ValueError, match="모르는 answer_type"):
        gen.system_head("matrix")


# ── 2단계(pair) 프롬프트 동결 ─────────────────────────────────────────────────

# 2단계 S37·S38 프롬프트 해시(S57 착수 전 main 9d9cb18b에서 잰 값 — 프롬프트를 손보지 않는다)
_PAIR_GEN_PROMPT_HASH = "eeb9426045c5"
_PAIR_REVIEW_SYSTEM_SHA12 = "62de558fdb86"


def test_pair_generator_prompt_is_byte_identical_to_phase2() -> None:
    spec = load_spec(SPEC_PATH)
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3], 1)
    assert prompt.hash == _PAIR_GEN_PROMPT_HASH


def test_pair_review_prompt_is_byte_identical_to_phase2() -> None:
    spec = load_spec(SPEC_PATH)
    cand = {
        "cand_id": "A-001",
        "unit": "sys_eq",
        "stem": "s",
        "equations": ["x - 1", "y - 2"],
        "answer": ["1", "2"],
        "difficulty": 1,
        "misconception_ids": ["M0029"],
        "situation": "",
        "hint1": "h",
    }
    system = ver.build_review_prompt(spec, cand).system
    assert hashlib.sha256(system.encode("utf-8")).hexdigest()[:12] == _PAIR_REVIEW_SYSTEM_SHA12


def test_range_review_prompt_keeps_rubric_keys_and_shows_inequality() -> None:
    prompt = ver.build_review_prompt(_range_spec(), _rcand())
    for key in ver.RUBRIC_KEYS:
        assert key in prompt.system
    assert "일차부등식" in prompt.system and "연립일차방정식" not in prompt.system
    assert '"inequality"' in prompt.user and '"equations"' not in prompt.user
    assert "3*x" not in prompt.system  # 후보는 고정 부분에 섞이지 않는다
    # 루브릭 다섯 항목의 키·이름은 pair와 같다(채점·합의 규칙이 같은 칸을 본다)
    assert [(k, n) for k, n, _ in ver.rubric_for("range")] == [(k, n) for k, n, _ in ver.RUBRIC]


# ── V1(range) ───────────────────────────────────────────────────────────────


def test_v1_range_accepts_well_formed() -> None:
    passed, rejects = ver.v1_schema([_rcand()], _range_spec())
    assert len(passed) == 1 and rejects == []


@pytest.mark.parametrize(
    ("over", "needle"),
    [
        ({"inequality": ["3*x - 2 < x + 4"]}, "inequality가 문자열 1개가 아님"),
        ({"inequality": None}, "inequality가 문자열 1개가 아님"),
        ({"answer": ["x < 3"]}, "answer가 문자열 1개가 아님"),
        ({"answer": "  "}, "answer가 문자열 1개가 아님"),
        ({"unit": "sys_eq"}, "unit이 linear_ineq이 아님"),
        ({"misconception_ids": ["M0029"]}, "스펙 목록에 없는 오개념 ID"),
    ],
)
def test_v1_range_rejects_with_reason(over: dict[str, Any], needle: str) -> None:
    passed, rejects = ver.v1_schema([_rcand(**over)], _range_spec())
    assert passed == []
    assert any(needle in r for r in rejects[0].reasons), rejects[0].reasons


# ── V2(range) ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("inequality", "answer"),
    [
        ("3*x - 2 < x + 4", "x < 3"),
        ("-2*x + 1 >= 5", "x <= -2"),
        ("-2*x + 1 >= 5", "x ≤ -2"),  # 표기 통일 ≤
        ("-2*x + 1 >= 5", "x =< -2"),
        ("4*x - 3 ≥ 2*x + 5", "x ≥ 4"),  # 부등식 쪽 ≥
        ("4*x - 3 => 2*x + 5", "x >= 4"),
        ("5 - x > 2", "x<3"),
        ("x/2 + 1 > 3", "x > 4"),  # 분수 계수 · 정수 경계
        ("2*(x - 1) <= 3*x", "x >= -2"),
    ],
)
def test_v2_range_accepts_equivalent_answer(inequality: str, answer: str) -> None:
    cand = _rcand(inequality=inequality, answer=answer)
    passed, rejects = ver.v2_math([cand], _range_spec())
    assert len(passed) == 1 and rejects == [], [r.reasons for r in rejects]


@pytest.mark.parametrize(
    ("inequality", "answer", "needle"),
    [
        ("-2*x + 1 >= 5", "x >= -2", "answer가 해와 다름(해 x ≤ -2)"),  # 방향 반대
        ("3*x - 2 < x + 4", "x < 4", "answer가 해와 다름"),  # 경계 다름
        ("3*x - 2 < x + 4", "x <= 3", "answer가 해와 다름"),  # 포함 여부 다름
        ("2*x - 1 > 0", "x > 1/2", "경계 1/2가 정수가 아님"),  # 경계 비정수
        ("x**2 - 4 < 0", "x < 2", "일차가 아님(차수 2)"),  # 이차
        ("x*x + x > 2", "x > 1", "일차가 아님(차수 2)"),
        ("1/x > 2", "x > 0", "일차가 아님(분모·지수에 미지수)"),
        ("2*x + 5 < 2*x + 3", "x < 0", "해가 없음"),  # 해 없음
        ("2*x + 1 < 2*x + 3", "x < 0", "해가 모든 실수"),
        ("x + y < 3", "x < 3", "x 밖의 미지수"),
        ("1 < x < 3", "x < 3", "부등호가 하나가 아님"),
        ("x = 3", "x < 3", "부등호가 하나가 아님"),
        ("4 < 7", "x < 3", "부등식에 x가 없음"),
        ("3*x - 2 < x + 4", "3 > x", "answer 형식"),  # x가 왼쪽이 아님
        ("3*x - 2 < x + 4", "x < 3.0", "answer 형식"),
    ],
)
def test_v2_range_rejects_with_reason(inequality: str, answer: str, needle: str) -> None:
    cand = _rcand(inequality=inequality, answer=answer)
    passed, rejects = ver.v2_math([cand], _range_spec())
    assert passed == []
    assert needle in rejects[0].reasons[0], rejects[0].reasons
    assert rejects[0].stage == "v2"


def test_v2_range_boundary_domain_is_read_from_spec() -> None:
    # boundary_domain이 없으면 경계 비정수를 탈락시키지 않는다(검사 축은 스펙이 정한다)
    assert ra.range_reasons("2*x - 1 > 0", "x > 1/2", None) == []
    assert ra.range_reasons("2*x - 1 > 0", "x > 1/2", "integer") == ["경계 1/2가 정수가 아님"]


@pytest.mark.parametrize(
    ("inequality", "label"),
    [
        ("3*x - 2 < x + 4", "<"),
        ("-2*x + 1 >= 5", "≤"),
        ("5 - x < 2", ">"),
        ("4*x - 3 >= 2*x + 5", "≥"),
        ("x**2 < 4", None),  # 반직선이 아니면 라벨 없음
    ],
)
def test_answer_sign_label(inequality: str, label: str | None) -> None:
    assert ra.answer_sign(inequality) == label


def test_v2_pair_path_untouched_by_range_branch() -> None:
    # pair 스펙에서는 inequality 칸을 보지 않는다(기존 V2 그대로)
    cand = {
        "cand_id": "A-001",
        "equations": ["2*x + y - 7", "x - y - 2"],
        "answer": ["3", "1"],
    }
    assert ver.v2_reasons(cand, load_spec(SPEC_PATH)) == []


# ── V3(range) ───────────────────────────────────────────────────────────────


def test_v3_range_cross_model_same_combo_rejects_both() -> None:
    a = _rcand("A-001", gen_model="m-a")
    # 양변을 바꾸고 부호를 뒤집었을 뿐 같은 조합(2x - 6 < 0)
    b = _rcand("B-001", gen_model="m-b", inequality="x + 4 > 3*x - 2")
    other = _rcand("B-002", gen_model="m-b", inequality="3*x - 2 < x + 6", answer="x < 4")
    passed, rejects = ver.v3_copyright([a, b, other], _range_spec())
    assert [p["cand_id"] for p in passed] == ["B-002"]
    assert {r.cand_id for r in rejects} == {"A-001", "B-001"}
    assert ver.duplicate_groups([a, b, other], "range") == [["A-001", "B-001"]]


def test_v3_range_bank_similarity_uses_reference() -> None:
    text = "어느 전시관 입장권을 몇 장 사면 예산 안에 들어오는지 알아보려고 한다"
    passed, rejects = ver.v3_copyright([_rcand(situation=text)], _range_spec(), [("LIS-9", text)])
    assert passed == [] and "LIS-9" in rejects[0].reasons[0]


# ── 검토 B 좌석 · 합의 규칙 ───────────────────────────────────────────────────


def test_review_seat_b_default_is_qwen3_32b(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOLDEN_REVIEW_MODEL_B", raising=False)
    monkeypatch.delenv("GOLDEN_REVIEW_MODEL_A", raising=False)
    assert ver.resolve_review_seat("B") == "qwen3:32b"
    assert ver.resolve_review_seat("A") == "cloud_high"  # 검토 A는 그대로
    # 학생 모델·생성기 기본 좌석과 겹치지 않는다
    assert ver.resolve_review_seat("B") not in set(gen.DEFAULT_SEATS.values()) | {"qwen2.5:7b"}
    # 되돌리는 법(MODELS.md): 환경변수
    monkeypatch.setenv("GOLDEN_REVIEW_MODEL_B", "qwen2.5:7b")
    assert ver.resolve_review_seat("B") == "qwen2.5:7b"


def test_consensus_rule_and_thresholds_unchanged() -> None:
    assert (ver.CONSENSUS_SCORE, ver.REJECT_MAX_SCORE, ver.SIMILARITY_THRESHOLD) == (5, 3, 0.6)


def test_qwen3_review_seat_turns_thinking_off() -> None:
    # qwen3:32b는 Qwen3 계열이라 검토 호출도 think=False로 부른다(S37 2차 실행 교훈)
    assert gen.disables_thinking(ver.DEFAULT_REVIEW_SEATS["B"]) is True


# ── 파이프라인 한 명령 ────────────────────────────────────────────────────────


def test_pipeline_fake_mode_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "linear_ineq"
    code = pipe.main(
        ["--spec", "golden/content/spec_linear_ineq.yaml", "--out-dir", str(out), "--n", "12"]
    )
    assert code == 0
    for name in (
        "candidates.jsonl",
        "generate_rejects.jsonl",
        "gen_summary_A.json",
        "gen_summary_B.json",
        "verify_report.json",
        "review_queue.md",
        "review_log.jsonl",
    ):
        assert (out / name).exists(), name
    report = json.loads((out / "verify_report.json").read_text(encoding="utf-8"))
    assert report["candidates"] == 24 and report["v1_fail"] == 0 and report["v2_fail"] == 0
    v4 = report["v4"]
    assert v4["consensus"] + v4["disagree"] + v4["reject"] == report["reached_v4"]
    signs = report["answer_signs"]
    assert signs["target"] == {"<": 8, ">": 7, "≤": 8, "≥": 7}
    assert sum(signs["passed_v2"].values()) == 24
    assert report["inequality_bank_checked"] > 0  # 스펙의 대조군을 실제로 읽었다
    queue = (out / "review_queue.md").read_text(encoding="utf-8")
    disagree = [cid for cid, v in report["reviewed"].items() if v["bucket"] == "disagree"]
    assert disagree  # 가짜 검토 대본(5/5·3/5·2/5)이면 24개 중 불일치가 반드시 생긴다
    expr_lines = [x for x in queue.splitlines() if x.startswith("- 식:")]
    assert len(expr_lines) == len(disagree)
    assert all("*x" in x and "None" not in x for x in expr_lines)  # 식 칸에 부등식이 보인다
    printed = capsys.readouterr().out
    assert "PIPELINE_DONE gen_A=0 gen_B=0 candidates=24 verify=0 exit=0" in printed
    # 같은 폴더로 다시 부르면 아무것도 하지 않고 거부한다(지우지 않는다)
    before = (out / "candidates.jsonl").read_bytes()
    assert pipe.main(["--spec", str(RANGE_SPEC_PATH), "--out-dir", str(out), "--n", "12"]) == 2
    assert (out / "candidates.jsonl").read_bytes() == before


def test_pipeline_default_out_dir_is_unit_folder() -> None:
    folder = pipe.default_out_dir(_range_spec().unit)
    assert folder == REPO_ROOT / "golden" / "content" / "linear_ineq"
    assert folder != ver.OUT_DIR  # 2단계 최상위 산출물을 덮어쓰지 않는다


def test_pipeline_refuses_missing_declared_reference(tmp_path: Path) -> None:
    import yaml

    raw = yaml.safe_load(RANGE_SPEC_PATH.read_text(encoding="utf-8"))
    raw["similarity_reference"] = "data/corpus/no_such_bank_v0"
    spec_path = tmp_path / "spec.yaml"
    spec_path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    out = tmp_path / "out"
    # 생성은 돌지만 검증이 0건 대조로 넘어가지 않고 거부한다
    assert pipe.main(["--spec", str(spec_path), "--out-dir", str(out), "--n", "3"]) == 2
    assert not (out / "verify_report.json").exists()
