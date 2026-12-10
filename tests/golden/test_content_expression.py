"""S72 문항 파이프라인 expression 답 유형 — `golden.content.{spec,generate,verify,review,expression_answer}`.

무엇을 고정하는가(지시문 S72 할 일 「V2가 expression을 모르면 v2_expression 추가」 · 인용 F-Q3)
1. 스펙 로더가 `answer_type: expression`과 선택 키 `answer_form`·`operations`를 읽고, 틀린 값은 거부한다.
2. V2 expression 긍정(곱셈·나눗셈 · 항 순서 · `**` 표기) · 부정(답 다름 · 정리 안 됨 다섯 꼴 · 나누어떨어지지
   않음 · 계산할 것 없음 · `*` 없이 붙여 쓴 문자 · 소수 계수 · 모르는 답 형태) — 각각 탈락 사유.
3. V1 expression(식·답 문자열 1개) · V3 expression(같은 연산·같은 결과면 두 모델 사이 일치로 둘 다 탈락).
4. 생성 프롬프트 모양(expression 칸 · 예시 문항 없음) · 가짜 후보 결정론 · 검토 프롬프트 루브릭 키 그대로.
5. 네 번째 단원 스펙(`golden/content/spec_poly_muldiv.yaml`) 드라이런 — GOLDEN_FAKE_LLM=1로 생성 A·B →
   V1~V4 → 확정 도구까지 끝까지 돈다(문항 후보가 아니다 · 시험용 대본).
6. 확정 도구: 답 글 그대로 · 식 칸 · 성취기준(스펙 성취기준 하나) · 힌트 검사 · 문항 줄 검사.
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

from golden.content import expression_answer as ea
from golden.content import generate as gen
from golden.content import pipeline as pipe
from golden.content import review as rev
from golden.content import verify as ver

EXPR_SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_poly_muldiv.yaml"
RANGE_SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_linear_ineq.yaml"


def _expr_spec() -> Spec:
    return load_spec(EXPR_SPEC_PATH)


def _ecand(cid: str = "A-001", **over: Any) -> dict[str, Any]:
    """V1~V3를 모두 통과하는 합성 expression 후보(필드를 덮어써 결함을 만든다)."""
    spec = _expr_spec()
    base: dict[str, Any] = {
        "cand_id": cid,
        "unit": spec.unit,
        "stem": "다음 식을 계산하시오. $3x(2x - y)$",
        "expression": "3*x*(2*x - y)",
        "answer": "6*x^2 - 3*x*y",
        "difficulty": 1,
        "misconception_ids": ["M0017"],
        "situation": "",
        "hint1": "괄호 안의 각 항에 앞의 단항식을 곱해 보세요.",
        "gen_model": "gen-model-a",
        "seat": cid[0],
    }
    base.update(over)
    return base


# ── 스펙 ────────────────────────────────────────────────────────────────────


def test_expression_spec_loads_with_new_keys() -> None:
    spec = _expr_spec()
    assert spec.answer_type == "expression"
    assert spec.answer_form == "expanded_simplified"
    assert spec.operations is not None and sum(spec.operations.values()) == spec.count
    assert spec.id_prefix is not None and spec.similarity_reference is not None
    assert spec.similarity_reference.is_file()  # 대조군이 실제로 있다(0건 대조로 넘어가지 않게)


def test_other_specs_still_load_without_expression_keys() -> None:
    for path in (SPEC_PATH, RANGE_SPEC_PATH):
        spec = load_spec(path)
        assert spec.answer_form is None and spec.operations is None


@pytest.mark.parametrize(
    "patch,needle",
    [
        ({"answer_form": "factored"}, "모르는 answer_form"),
        ({"operations": {"곱": 10, "나눗셈 ÷": 10}}, "주 연산 배분 합"),
        ({"operations": []}, "operations는"),
        ({"answer_type": "matrix"}, "모르는 answer_type"),
    ],
)
def test_spec_rejects_bad_expression_keys(
    tmp_path: Path, patch: dict[str, Any], needle: str
) -> None:
    raw = yaml.safe_load(EXPR_SPEC_PATH.read_text(encoding="utf-8"))
    raw.update(patch)
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(SpecError, match=needle):
        load_spec(path)


# ── V2 expression ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "expression,answer",
    [
        ("3*x*(2*x - y)", "6*x^2 - 3*x*y"),
        ("3*x*(2*x - y)", "-3*x*y + 6*x^2"),  # 항 순서는 상관없다
        ("3*x*(2*x - y)", "6*x**2 - 3*x*y"),  # ** 표기도 같다
        ("(6*x^2 - 3*x*y)/(3*x)", "2*x - y"),  # 나눗셈(나누어떨어짐)
        ("-2*a*(a - 3*b)", "-2*a^2 + 6*a*b"),  # 문자가 x가 아니어도 읽는다
        ("-2*(x - 3*y)", "-2*x + 6*y"),  # 글에 괄호가 있으면 계산할 것이 있다
        ("(12*a^3*b - 8*a*b^2)/(-4*a*b)", "-3*a^2 + 2*b"),
    ],
)
def test_v2_expression_accepts_equivalent_tidy_answer(expression: str, answer: str) -> None:
    assert ea.expression_reasons(expression, answer, "expanded_simplified") == []
    cand = _ecand(expression=expression, answer=answer)
    assert ver.v2_reasons(cand, _expr_spec()) == []


@pytest.mark.parametrize(
    "expression,answer,needle",
    [
        ("3*x*(2*x - y)", "6*x^2 - 2*x*y", "계산 결과와 다름"),
        ("3*x*(2*x - y)", "6*x^5 - 3*x*y", "계산 결과와 다름"),  # 지수를 곱한 오답 꼴
        ("3*x*(2*x - y)", "3*x*(2*x - y)", "전개되지 않음"),  # 정리 안 됨 ① 괄호
        ("3*x*(2*x - y)", "4*x^2 + 2*x^2 - 3*x*y", "동류항이 남음"),  # ② 동류항
        ("3*x*(2*x - y)", "6*x*x - 3*x*y", "같은 문자가 둘"),  # ③ 같은 문자 두 번
        ("a*(b + 1)", "a*b + 1*a", "계수"),  # ④ 계수 1
        ("x*(x + y)", "x^2 + x^1*y", "지수 1"),  # ⑤ 지수 1
        ("(6*x^2 + 3)/(3*x)", "2*x + 1", "정수 계수 다항식이 아님"),  # 나누어떨어지지 않음
        ("6*x^2 - 3*x*y", "6*x^2 - 3*x*y", "계산할 것이 없음"),
        ("3x*(2x - y)", "6x^2 - 3xy", "식을 읽지 못함"),  # * 없이 붙여 씀(파서 거부)
        ("3*xy*(2 - y)", "6*xy - 3*xy*y", "붙여 썼다"),  # 두 글자 기호
        ("0.5*x*(2*x + 4)", "x^2 + 2*x", "정수 계수 다항식이 아님"),  # 소수 계수 → 결과는 정수여도
        ("3*x*(2*x - y)", "$6x^2 - 3xy$", "answer 형식"),  # LaTeX를 답 칸에 씀
    ],
)
def test_v2_expression_rejects_with_reason(expression: str, answer: str, needle: str) -> None:
    reasons = ea.expression_reasons(expression, answer, "expanded_simplified")
    assert reasons and needle in reasons[0], reasons


def test_v2_expression_tidy_check_follows_answer_form() -> None:
    # 답 형태를 적지 않은 스펙이면 정리 여부는 보지 않는다(동치만 본다)
    assert ea.expression_reasons("3*x*(2*x - y)", "4*x^2 + 2*x^2 - 3*x*y", None) == []
    assert "모르는 answer_form" in ea.expression_reasons("3*x*(2*x - y)", "6*x^2 - 3*x*y", "x")[0]


def test_v2_pair_and_range_paths_untouched() -> None:
    pair_spec = load_spec(SPEC_PATH)
    pair = {"equations": ["x + y - 3", "x - y - 1"], "answer": ["2", "1"]}
    assert ver.v2_reasons(pair, pair_spec) == []
    range_spec = load_spec(RANGE_SPEC_PATH)
    assert ver.v2_reasons({"inequality": "3*x - 2 < x + 4", "answer": "x < 3"}, range_spec) == []


# ── V1 · V3 ─────────────────────────────────────────────────────────────────


def test_v1_expression_accepts_well_formed() -> None:
    spec = _expr_spec()
    assert ver.v1_reasons(_ecand(), spec, ver._spec_misconception_ids(spec)) == []


@pytest.mark.parametrize(
    "over,needle",
    [
        ({"expression": None}, "expression가 문자열 1개가 아님"),
        ({"expression": ["3*x*(2*x - y)"]}, "expression가 문자열 1개가 아님"),
        ({"answer": ""}, "answer가 문자열 1개가 아님"),
        ({"misconception_ids": ["M9999"]}, "스펙 목록에 없는 오개념"),
    ],
)
def test_v1_expression_rejects_with_reason(over: dict[str, Any], needle: str) -> None:
    spec = _expr_spec()
    reasons = ver.v1_reasons(_ecand(**over), spec, ver._spec_misconception_ids(spec))
    assert any(needle in r for r in reasons), reasons


def test_combo_key_same_problem_in_other_order() -> None:
    a = ver.combo_key(_ecand(expression="3*x*(2*x - y)"), "expression")
    b = ver.combo_key(_ecand(expression="(2*x - y)*3*x"), "expression")
    c = ver.combo_key(_ecand(expression="(6*x^2 - 3*x*y)/(1*1)"), "expression")
    assert a == b
    assert a != c  # 결과가 같아도 연산이 다르면 다른 문항


def test_v3_expression_cross_model_same_combo_rejects_both() -> None:
    spec = _expr_spec()
    one = _ecand("A-001")
    two = _ecand("B-001", expression="(2*x - y)*3*x", gen_model="gen-model-b")
    passed, rejects = ver.v3_copyright([one, two], spec)
    assert passed == []
    assert {r.cand_id for r in rejects} == {"A-001", "B-001"}
    # 같은 모델 안의 일치는 탈락 사유가 아니다(정보로만 남는다)
    passed_same, _ = ver.v3_copyright([one, {**two, "gen_model": "gen-model-a"}], spec)
    assert len(passed_same) == 2


# ── 생성기 · 검토 프롬프트 ───────────────────────────────────────────────────


def test_expression_generator_prompt_shape_has_no_examples() -> None:
    spec = _expr_spec()
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3], 1)
    assert '"expression"' in prompt.system and '"equations"' not in prompt.system
    assert '"inequality"' not in prompt.system
    assert gen.example_findings(prompt.system + "\n" + prompt.user) == []


def test_expression_fake_candidates_are_deterministic_and_valid() -> None:
    spec = _expr_spec()

    def batch(seat: str) -> list[dict[str, Any]]:
        call, _ = gen.fake_call(spec, seat)
        prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3, 2], 1)
        return gen.parse_response(asyncio.run(call(prompt)).text)

    first = batch("A")
    assert first == batch("A") and first != batch("B")
    for item in first:
        assert "equations" not in item and "inequality" not in item
        assert ea.expression_reasons(item["expression"], item["answer"], spec.answer_form) == []
    assert {ea.op_label(i["expression"]) for i in first} == {ea.OP_MULTIPLY, ea.OP_DIVIDE}


def test_expression_review_prompt_keeps_rubric_keys_and_shows_expression() -> None:
    spec = _expr_spec()
    prompt = ver.build_review_prompt(spec, _ecand())
    assert [k for k, _, _ in ver.rubric_for("expression")] == list(ver.RUBRIC_KEYS)
    assert "expression·answer" in prompt.system and "equations·answer" not in prompt.system
    assert '"expression": "3*x*(2*x - y)"' in prompt.user
    # 단원 이름을 루브릭에 적지 않는다 — 성취기준 글이 범위를 정한다
    assert spec.raw["unit_name_ko"] not in "\n".join(r for _, _, r in ver.rubric_for("expression"))


# ── 네 번째 단원 스펙 드라이런(가짜 모드 · 생성 → 검증 → 확정) ────────────────


def test_poly_spec_pipeline_and_review_dry_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _expr_spec()
    out = tmp_path / spec.unit
    code = pipe.main(["--spec", "golden/content/spec_poly_muldiv.yaml", "--out-dir", str(out)])
    assert code == 0
    printed = capsys.readouterr().out
    assert "PIPELINE_DONE gen_A=0 gen_B=0 candidates=90 verify=0 exit=0" in printed
    assert "answer_type=expression" in printed
    report = json.loads((out / "verify_report.json").read_text(encoding="utf-8"))
    assert report["candidates"] == 90 and report["v1_fail"] == 0 and report["v2_fail"] == 0
    assert report["inequality_bank_checked"] > 0  # 스펙의 대조군(다항식 은행)을 실제로 읽었다
    shapes = report["expression_shapes"]
    assert shapes["operations_target"] == {ea.OP_MULTIPLY: 15, ea.OP_DIVIDE: 15}
    assert sum(shapes["operations_passed_v2"].values()) == 90
    assert sum(shapes["letters_passed_v2"].values()) == 90
    queue = (out / "review_queue.md").read_text(encoding="utf-8")
    disagree = sorted(c for c, v in report["reviewed"].items() if v["bucket"] == "disagree")
    expr_lines = [x for x in queue.splitlines() if x.startswith("- 식:")]
    assert disagree and len(expr_lines) == len(disagree)
    assert all("*x" in x and "None" not in x for x in expr_lines)  # 식 칸에 원래 식이 보인다

    # 확정 도구 — 불일치를 모두 살린 판정 글로 돌린다(가짜 대본이라 30개가 차는지는 보지 않는다)
    decisions = out / "review_decisions.txt"
    decisions.write_text(
        "시작: 2026-12-09T10:00+09:00\n종료: 2026-12-09T10:20+09:00\n살림: "
        + " ".join(disagree)
        + "\n",
        encoding="utf-8",
    )
    problems_path, prov_path = tmp_path / "problems.json", tmp_path / "provenance.json"
    code = rev.main(
        [
            "--spec",
            str(EXPR_SPEC_PATH),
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
    prefix = spec.id_prefix or ""
    by_id = {c["cand_id"]: c for c in ver.load_candidates(out / "candidates.jsonl")}
    for p in problems:
        assert p["id"].startswith(prefix)
        assert p["answer_kind"] == "expression"
        assert p["concept"] == spec.raw["standards"][0]["code"]
        assert p["answer"] == by_id[p["cand_id"]]["answer"].strip()  # 답 글을 고치지 않는다
        assert p["expression"] == by_id[p["cand_id"]]["expression"]
    # 개수 말고는 문항 줄 검사를 모두 통과한다(가짜 대본은 30개를 다 채우지 못할 수 있다)
    issues = rev.validate_problems(problems, spec)
    assert [i for i in issues if not i.startswith(("문항 수", "난이도 분포"))] == []
    prov = json.loads(prov_path.read_text(encoding="utf-8"))
    assert prov["license"] == "WHYMATH_GENERATED" and prov["record_count"] == len(problems)
    assert prov["review_status"]["kiki_review_minutes"] == 20.0


# ── 확정 도구 단위 ──────────────────────────────────────────────────────────


def test_concept_uses_single_spec_standard_without_unit_table() -> None:
    spec = _expr_spec()
    assert rev.concept_for(_ecand(stem="그래프 없이 계산하시오"), spec) == "[9수02-10]"
    # 연립(성취기준 둘)은 본문 규칙 그대로, 일차부등식은 확정 문항의 단일 코드 그대로
    pair_spec = load_spec(SPEC_PATH)
    assert rev.concept_for({"stem": "두 그래프의 교점"}, pair_spec) == "[9수02-18]"
    assert rev.concept_for({"stem": "연립방정식을 푸시오"}, pair_spec) == "[9수02-13]"
    assert rev.concept_for({"stem": "부등식"}, load_spec(RANGE_SPEC_PATH)) == "[9수02-12]"
    # S74: 단원 표가 없다 — 일차부등식의 [9수02-12]는 확정 문항 데이터에서 온다
    assert not hasattr(rev, "UNIT_FIXED_CONCEPTS") and not hasattr(rev, "UNIT_CONTENT_DIRS")


def _write_unit_problems(root: Path, unit: str, codes: list[str]) -> None:
    folder = root / unit
    folder.mkdir(parents=True)
    items = [{"id": f"X-{i:02d}", "concept": c} for i, c in enumerate(codes, 1)]
    (folder / rev.PROBLEMS_FILE).write_text(json.dumps(items), encoding="utf-8")


def test_concept_follows_confirmed_problems_when_spec_has_two_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 스펙 코드 둘([9수02-11]·[9수02-12]) · 본문 규칙 답([9수02-13])은 스펙 밖 → 확정 문항을 따른다
    spec = load_spec(RANGE_SPEC_PATH)
    monkeypatch.setattr(rev, "units_dir", lambda: tmp_path)
    _write_unit_problems(tmp_path, spec.unit, ["[9수02-11]"] * 3)
    assert rev.concept_for({"stem": "부등식"}, spec) == "[9수02-11]"


@pytest.mark.parametrize(
    "codes",
    [
        None,  # 확정 문항 파일 없음
        ["[9수02-11]", "[9수02-12]"],  # 하나로 같지 않다
        ["[9수02-99]"] * 2,  # 하나로 같지만 스펙 밖
    ],
)
def test_concept_refuses_to_guess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codes: list[str] | None
) -> None:
    spec = load_spec(RANGE_SPEC_PATH)
    monkeypatch.setattr(rev, "units_dir", lambda: tmp_path)
    if codes is not None:
        _write_unit_problems(tmp_path, spec.unit, codes)
    with pytest.raises(ValueError, match="성취기준을 정할 수 없다"):
        rev.concept_for({"stem": "부등식"}, spec)


@pytest.mark.parametrize(
    "hint,leaks",
    [
        ("괄호 안의 각 항에 앞의 단항식을 곱해 보세요.", False),
        ("$3x$를 각 항에 곱해 보세요.", False),  # 곱하는 단항식은 답의 항이 아니다
        ("첫째 항은 $6x^{2}$이 됩니다.", True),  # 답의 항을 말함(LaTeX 중괄호)
        ("답은 6*x^2 - 3*x*y 꼴입니다.", True),  # 답 전체
        ("둘째 항은 $3xy$예요.", True),  # 부호를 떼도 답의 항
    ],
)
def test_hint_leak_for_expression(hint: str, leaks: bool) -> None:
    assert rev.hint_leaks_answer(_ecand(hint1=hint), "expression") is leaks


def test_problem_row_keeps_answer_text_and_rejects_untidy() -> None:
    spec = _expr_spec()
    row = rev.problem_row(_ecand(answer=" 6*x^2 - 3*x*y "), spec, "PM-01")
    assert row["answer"] == "6*x^2 - 3*x*y" and row["expression"] == "3*x*(2*x - y)"
    assert "equations" not in row and "inequality" not in row
    with pytest.raises(ValueError, match="재검산 실패"):
        rev.problem_row(_ecand(answer="4*x^2 + 2*x^2 - 3*x*y"), spec, "PM-02")


def test_validate_problems_flags_expression_row_defects() -> None:
    spec = _expr_spec()
    good = rev.problem_row(_ecand(), spec, "PM-01")
    bad_answer = {**good, "id": "PM-02", "answer": "3*x*(2*x - y)"}
    no_expr = {**good, "id": "PM-03", "expression": ""}
    leak = {**good, "id": "PM-04", "hint1": "첫째 항은 6x^2"}
    issues = rev.validate_problems([good, bad_answer, no_expr, leak], spec)
    assert any("PM-02: answer가 정리된 식 꼴이 아님" in i for i in issues)
    assert any("PM-03: expression이 없음" in i for i in issues)
    assert any("PM-04: 힌트에 정답 성분" in i for i in issues)
    assert not any(i.startswith("PM-01") for i in issues)
