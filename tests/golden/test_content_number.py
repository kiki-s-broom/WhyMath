"""S72R 문항 파이프라인 number 답 유형 — `golden.content.{spec,generate,verify,review,number_answer}`.

무엇을 고정하는가(1회차 S72의 expression 테스트와 같은 모양 · 인용 F-Q3)
1. 스펙 로더가 `answer_type: number`를 받고, 설명 키 `counting_rules`는 검사하지 않는다.
2. V2 number 긍정(합·곱·함께·괄호·공백) · 부정(사유마다 하나씩 — 답이 자연수 아님 · 상한 · 읽지 못함 ·
   문자 · 나눗셈 · 거듭제곱 · 소수 · 연산 없음 · 부호만 붙인 수 · 0 · 값이 자연수 아님 · 값 ≠ 답).
3. V1 number(계산·답 문자열 1개) · combo_key(같은 수·같은 규칙·같은 값 = 같은 문항) · V3 교차 모델.
4. 생성 프롬프트 모양(calculation 칸 · 예시 문항 없음 · 앞 세 유형 프롬프트는 그대로) · 가짜 후보 결정론.
5. 힌트 누설(답 수가 홀로 선 정수로 있으면) · 확정 행 · 문항 줄 검사(확정 때 계산 = 답을 다시 본다).
6. 드라이런 단원 스펙(`golden/content/spec_counting_cases.yaml`) 끝까지 — GOLDEN_FAKE_LLM=1로 생성 A·B →
   V1~V4 → 확정 도구(임시 폴더)까지(문항 후보가 아니다 · 시험용 대본).
테스트는 실제 LLM을 부르지 않는다(GOLDEN_FAKE_LLM=1 · conftest).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from golden.content.spec import REPO_ROOT, SPEC_PATH, Spec, SpecError, load_spec

from golden.content import generate as gen
from golden.content import number_answer as na
from golden.content import pipeline as pipe
from golden.content import review as rev
from golden.content import verify as ver

NUM_SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_counting_cases.yaml"
OTHER_SPECS = (
    SPEC_PATH,
    REPO_ROOT / "golden" / "content" / "spec_linear_ineq.yaml",
    REPO_ROOT / "golden" / "content" / "spec_poly_muldiv.yaml",
)


def _num_spec() -> Spec:
    return load_spec(NUM_SPEC_PATH)


def _ncand(cid: str = "A-001", **over: Any) -> dict[str, Any]:
    """V1~V3를 모두 통과하는 합성 number 후보(필드를 덮어써 결함을 만든다)."""
    spec = _num_spec()
    base: dict[str, Any] = {
        "cand_id": cid,
        "unit": spec.unit,
        "stem": "모자 4종류와 목도리 3종류 중에서 하나씩 골라 함께 착용하는 경우의 수를 구하시오.",
        "calculation": "4*3",
        "answer": "12",
        "difficulty": 1,
        "misconception_ids": ["M0599"],
        "situation": "",
        "hint1": "모자를 하나 고를 때마다 목도리를 고르는 방법은 몇 가지씩일까요?",
        "gen_model": "gen-model-a",
        "seat": cid[0],
    }
    base.update(over)
    return base


# ── 스펙 ────────────────────────────────────────────────────────────────────


def test_number_spec_loads() -> None:
    spec = _num_spec()
    assert spec.answer_type == "number"
    assert spec.id_prefix == "CC-" and spec.count == 30
    assert spec.difficulty == {1: 8, 2: 14, 3: 8}
    assert spec.operations is None  # counting_rules를 operations로 읽지 않는다
    assert spec.similarity_reference is not None and spec.similarity_reference.is_file()


def test_counting_rules_is_not_validated(tmp_path: Path) -> None:
    # 설명 키라 합이 count와 달라도 로더는 거부하지 않는다(operations와 다르다)
    raw = yaml.safe_load(NUM_SPEC_PATH.read_text(encoding="utf-8"))
    raw["counting_rules"] = {"아무 줄": 1}
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    assert load_spec(path).answer_type == "number"
    raw["answer_type"] = "numbr"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(SpecError, match="모르는 answer_type"):
        load_spec(path)


# ── V2 number ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "calculation,answer",
    [
        ("4*3", "12"),  # 곱의 법칙
        ("5+3", "8"),  # 합의 법칙
        ("6+4-2", "8"),  # 겹치는 경우를 뺀 합
        ("3*2+4", "10"),  # 두 법칙을 함께
        ("(2+3)*4", "20"),  # 괄호
        (" 4 * 3 ", " 12 "),  # 앞뒤·사이 공백
        ("2*3*4", "24"),
    ],
)
def test_v2_number_accepts(calculation: str, answer: str) -> None:
    assert na.number_reasons(calculation, answer) == []
    assert ver.v2_reasons(_ncand(calculation=calculation, answer=answer), _num_spec()) == []


@pytest.mark.parametrize(
    "calculation,answer,needle",
    [
        ("4*3", "0", "자연수가 아님"),
        ("4*3", "-12", "자연수가 아님"),
        ("4*3", "12.0", "자연수가 아님"),
        ("4*3", "열두", "자연수가 아님"),
        ("100*200", "20000", "상한"),
        ("", "12", "읽지 못함"),
        ("4*3=12", "12", "읽지 못함"),  # 허용되지 않는 글자
        ("4*(3", "12", "읽지 못함"),  # 파싱 실패
        ("x*3", "3", "문자"),
        ("12/3", "4", "나눗셈"),
        ("4÷2", "2", "나눗셈"),
        ("2^3", "8", "거듭제곱"),
        ("2**3", "8", "거듭제곱"),
        ("1.5*2", "3", "소수"),
        ("12", "12", "연산이 없음"),
        ("(12)", "12", "연산이 없음"),
        ("-3+15", "12", "부호만"),
        ("4*(-3)+24", "12", "부호만"),
        ("4*0+3", "3", "0이 있음"),
        ("3-5", "2", "값이 자연수가 아님"),
        ("4*3", "13", "calculation 값과 다름"),
        ("4+3", "12", "calculation 값과 다름"),  # 합·곱을 바꿔 쓴 오답 꼴(M0599)
    ],
)
def test_v2_number_rejects_with_reason(calculation: str, answer: str, needle: str) -> None:
    reasons = na.number_reasons(calculation, answer)
    assert reasons and needle in reasons[0], reasons
    cand = _ncand(calculation=calculation, answer=answer)
    assert ver.v2_reasons(cand, _num_spec()) == reasons


def test_op_label() -> None:
    assert na.op_label("5+3") == na.OP_SUM
    assert na.op_label("6+4-2") == na.OP_SUM
    assert na.op_label("4*3") == na.OP_PRODUCT
    assert na.op_label("3*2+4") == na.OP_BOTH


# ── V1 · V3 ─────────────────────────────────────────────────────────────────


def test_v1_number_accepts_well_formed() -> None:
    spec = _num_spec()
    assert ver.v1_reasons(_ncand(), spec, ver._spec_misconception_ids(spec)) == []


@pytest.mark.parametrize(
    "over,needle",
    [
        ({"calculation": None}, "calculation가 문자열 1개가 아님"),
        ({"calculation": ["4*3"]}, "calculation가 문자열 1개가 아님"),
        ({"answer": 12}, "answer가 문자열 1개가 아님"),
        ({"misconception_ids": ["M9999"]}, "스펙 목록에 없는 오개념"),
    ],
)
def test_v1_number_rejects_with_reason(over: dict[str, Any], needle: str) -> None:
    spec = _num_spec()
    reasons = ver.v1_reasons(_ncand(**over), spec, ver._spec_misconception_ids(spec))
    assert any(needle in r for r in reasons), reasons


def test_combo_key_number() -> None:
    a = ver.combo_key(_ncand(calculation="4*3"), "number")
    assert a == ver.combo_key(_ncand(calculation="3 * 4"), "number")  # 순서·공백은 같은 문항
    assert a != ver.combo_key(_ncand(calculation="2*6"), "number")  # 값이 같아도 수가 다르다
    assert a != ver.combo_key(_ncand(calculation="4+3"), "number")  # 수가 같아도 규칙이 다르다
    assert a == frozenset({(na.OP_PRODUCT, 12, 3, 4)})


def test_v3_number_cross_model_same_combo_rejects_both() -> None:
    spec = _num_spec()
    one = _ncand("A-001")
    two = _ncand("B-001", calculation="3*4", gen_model="gen-model-b")
    passed, rejects = ver.v3_copyright([one, two], spec)
    assert passed == []
    assert {r.cand_id for r in rejects} == {"A-001", "B-001"}
    passed_same, _ = ver.v3_copyright([one, {**two, "gen_model": "gen-model-a"}], spec)
    assert len(passed_same) == 2  # 같은 모델 안의 일치는 탈락 사유가 아니다


# ── 생성기 · 검토 프롬프트 ───────────────────────────────────────────────────


def test_number_generator_prompt_shape_has_no_examples() -> None:
    spec = _num_spec()
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3], 1)
    assert '"calculation"' in prompt.system
    for other in ('"equations"', '"inequality"', '"expression"'):
        assert other not in prompt.system
    assert gen.example_findings(prompt.system + "\n" + prompt.user) == []
    # 앞 세 유형의 출력 모양은 number 줄을 담지 않는다(기존 프롬프트 그대로)
    for kind in ("pair", "range", "expression"):
        assert "calculation" not in gen.system_head(kind)


def test_number_fake_candidates_are_deterministic_and_valid() -> None:
    spec = _num_spec()

    def batch(seat: str) -> list[dict[str, Any]]:
        call, _ = gen.fake_call(spec, seat)
        prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3, 2, 1, 3], 1)
        return gen.parse_response(asyncio.run(call(prompt)).text)

    first = batch("A")
    assert first == batch("A") and first != batch("B")
    for item in first:
        assert set(item) >= {"calculation", "answer"} and "equations" not in item
        assert na.number_reasons(item["calculation"], item["answer"]) == []
        assert not na.hint_mentions_answer(item["hint1"], item["answer"])
    assert {na.op_label(i["calculation"]) for i in first} == set(na.OP_LABELS)


def test_number_review_prompt_keeps_rubric_keys_and_shows_calculation() -> None:
    spec = _num_spec()
    prompt = ver.build_review_prompt(spec, _ncand())
    assert [k for k, _, _ in ver.rubric_for("number")] == list(ver.RUBRIC_KEYS)
    assert "calculation·answer" in prompt.system and "equations·answer" not in prompt.system
    assert '"calculation": "4*3"' in prompt.user
    assert spec.raw["unit_name_ko"] not in "\n".join(r for _, _, r in ver.rubric_for("number"))


# ── 힌트 누설 · 확정 행 ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "hint,leaks",
    [
        ("모자를 하나 고를 때마다 목도리를 고르는 방법은 몇 가지씩일까요?", False),
        ("모자 4종류마다 목도리 3종류를 붙여 보세요.", False),  # 문항의 수는 답이 아니다
        ("모두 12가지가 됩니다.", True),
        ("답은 $12$입니다.", True),  # LaTeX로 감싸도 홀로 선 정수
        ("120가지 가운데 일부만 셉니다.", False),  # 120 속의 12는 아니다
        ("1.2배로 늘어납니다.", False),  # 소수의 일부는 아니다
    ],
)
def test_hint_leak_for_number(hint: str, leaks: bool) -> None:
    assert rev.hint_leaks_answer(_ncand(hint1=hint), "number") is leaks


def test_problem_row_carries_calculation_and_rechecks() -> None:
    spec = _num_spec()
    row = rev.problem_row(_ncand(answer=" 12 "), spec, "CC-01")
    assert row["answer"] == "12" and row["answer_kind"] == "number"
    assert row["calculation"] == "4*3" and row["concept"] == "[9수04-05]"
    assert "equations" not in row and "expression" not in row
    with pytest.raises(ValueError, match="재검산 실패"):
        rev.problem_row(_ncand(answer="13"), spec, "CC-02")


def test_validate_problems_flags_number_row_defects() -> None:
    spec = _num_spec()
    good = rev.problem_row(_ncand(), spec, "CC-01")
    wrong_value = {**good, "id": "CC-02", "answer": "13"}
    no_calc = {**good, "id": "CC-03", "calculation": ""}
    leak = {**good, "id": "CC-04", "hint1": "모두 12가지예요"}
    bad_answer = {**good, "id": "CC-05", "answer": "12가지"}
    issues = rev.validate_problems([good, wrong_value, no_calc, leak, bad_answer], spec)
    assert any("CC-02: 재검산 answer가 calculation 값과 다름" in i for i in issues), issues
    assert any("CC-03: calculation이 없음" in i for i in issues)
    assert any("CC-04: 힌트에 정답 성분" in i for i in issues)
    assert any("CC-05: answer가 자연수 글이 아님" in i for i in issues)
    assert not any(i.startswith("CC-01") for i in issues)


# ── 드라이런 단원 스펙 끝까지(가짜 모드 · 생성 → 검증 → 확정) ─────────────────


def test_counting_spec_pipeline_and_review_dry_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _num_spec()
    out = tmp_path / spec.unit
    code = pipe.main(["--spec", "golden/content/spec_counting_cases.yaml", "--out-dir", str(out)])
    assert code == 0
    printed = capsys.readouterr().out
    assert "PIPELINE_DONE gen_A=0 gen_B=0 candidates=90 verify=0 exit=0" in printed
    assert "answer_type=number" in printed
    report = json.loads((out / "verify_report.json").read_text(encoding="utf-8"))
    assert report["candidates"] == 90 and report["v1_fail"] == 0 and report["v2_fail"] == 0
    assert report["inequality_bank_checked"] > 0  # 순열·조합 은행 대조군을 실제로 읽었다
    shapes = report["number_shapes"]
    assert shapes["rules_target"] == {na.OP_SUM: 12, na.OP_PRODUCT: 12, na.OP_BOTH: 6}
    assert sum(shapes["rules_passed_v2"].values()) == 90
    queue = (out / "review_queue.md").read_text(encoding="utf-8")
    disagree = sorted(c for c, v in report["reviewed"].items() if v["bucket"] == "disagree")
    calc_lines = [x for x in queue.splitlines() if x.startswith("- 식:")]
    assert disagree and len(calc_lines) == len(disagree)
    assert all("None" not in x for x in calc_lines)  # 식 칸에 계산 글이 보인다

    decisions = out / "review_decisions.txt"
    decisions.write_text(
        "시작: 2026-12-12T10:00+09:00\n종료: 2026-12-12T10:20+09:00\n살림: "
        + " ".join(disagree)
        + "\n",
        encoding="utf-8",
    )
    problems_path, prov_path = tmp_path / "problems.json", tmp_path / "provenance.json"
    code = rev.main(
        [
            "--spec",
            str(NUM_SPEC_PATH),
            "--candidates",
            str(out / "candidates.jsonl"),
            "--report",
            str(out / "verify_report.json"),
            "--decisions",
            str(decisions),
            "--out",
            str(problems_path),
            "--provenance",
            str(prov_path),
        ]
    )
    assert code == 0
    problems = json.loads(problems_path.read_text(encoding="utf-8"))
    assert problems, "확정 문항이 하나도 없다"
    by_id = {c["cand_id"]: c for c in ver.load_candidates(out / "candidates.jsonl")}
    for p in problems:
        assert p["id"].startswith("CC-")
        assert p["answer_kind"] == "number"
        assert p["concept"] == "[9수04-05]"
        assert p["answer"] == by_id[p["cand_id"]]["answer"].strip()
        assert p["calculation"] == by_id[p["cand_id"]]["calculation"]
        # core 계약의 문항 필수 칸을 모두 가진다(뒤 회차의 단원 폴더에 그대로 쓸 수 있다)
        for key in ("id", "stem", "answer", "answer_kind", "hint1", "concept", "source"):
            assert key in p
    issues = rev.validate_problems(problems, spec)
    assert [i for i in issues if not i.startswith(("문항 수", "난이도 분포"))] == []
    prov = json.loads(prov_path.read_text(encoding="utf-8"))
    assert prov["license"] == "WHYMATH_GENERATED" and prov["record_count"] == len(problems)


def test_other_specs_still_load() -> None:
    for path in OTHER_SPECS:
        assert load_spec(path).answer_type in ("pair", "range", "expression")
