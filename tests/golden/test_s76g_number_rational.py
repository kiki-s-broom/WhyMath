"""S76G — 수 답(`answer_type: number`)의 해 영역 `solution_domain: rational`(인용 F-Q3 · S76 갭 1).

무엇을 고정하는가
1. 스펙 로더가 number의 `solution_domain`을 읽는다(`positive_integer`·`rational` · 모르는 값은 멈춤).
2. V2 유리수 긍정(분수 덧셈·순환소수를 분수로·음수 괄호·정수 답·0) · 부정(사유마다 하나씩 — 기약분수 아님 ·
   분모 1 · -0 · 상한 · 문자 · 소수 · 거듭제곱 · ÷ · 연산 없음 · 연산자 뒤 부호 · 0으로 나누기 · 값 ≠ 답).
3. 자연수 해 영역은 그대로다 — S76 실측 사유(`answer가 자연수가 아님('1/3')`)가 기본 영역에서 그대로 난다.
4. 생성 지시가 해 영역을 따른다(유리수 줄 · 자연수 줄은 바이트 그대로) · V4 루브릭 낱말 · 라벨 · 중복 키.
5. 힌트 누설이 분수 답을 값으로 본다(`a/b`·LaTeX 분수·「b분의 a」·약분 전 분수).
6. 확정 단계가 유리수 답을 받는다(문항 줄 · 답 꼴 재검사) — 유리수 스펙 가짜 파이프라인 → 확정까지.
LLM을 부르지 않는다(GOLDEN_FAKE_LLM=1 · conftest).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from golden.content.spec import NUMBER_DOMAINS, REPO_ROOT, Spec, SpecError, load_spec

from golden.content import generate as gen
from golden.content import number_answer as na
from golden.content import pipeline as pipe
from golden.content import review as rev
from golden.content import verify as ver

RD_SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_rational_decimal.yaml"
CC_SPEC_PATH = REPO_ROOT / "golden" / "content" / "spec_counting_cases.yaml"


def _rd_spec() -> Spec:
    return load_spec(RD_SPEC_PATH)


def _rcand(cid: str = "A-001", **over: Any) -> dict[str, Any]:
    """V1~V3를 통과하는 합성 유리수 후보(필드를 덮어써 결함을 만든다)."""
    spec = _rd_spec()
    base: dict[str, Any] = {
        "cand_id": cid,
        "unit": spec.unit,
        "stem": "다음을 계산하여 기약분수로 나타내시오. $\\frac{2}{3} + \\frac{1}{6}$",
        "calculation": "2/3+1/6",
        "answer": "5/6",
        "difficulty": 1,
        "misconception_ids": [ver._spec_misconception_ids(spec).pop()],
        "situation": "",
        "hint1": "두 분수의 분모를 같게 만든 뒤 분자끼리 더해 볼까요?",
        "gen_model": "gen-model-a",
        "seat": cid[0],
    }
    base.update(over)
    return base


# ── 1. 스펙 ──────────────────────────────────────────────────────────────────


def test_rational_spec_loads_with_domain() -> None:
    spec = _rd_spec()
    assert spec.answer_type == "number" and spec.number_domain == "rational"
    assert spec.count == 60 and spec.difficulty == {1: 16, 2: 28, 3: 16}
    assert load_spec(CC_SPEC_PATH).number_domain == "positive_integer"
    # 로더와 검사기의 해 영역 목록은 같다(두 곳에 적힌 값이 갈라지지 않게)
    assert tuple(NUMBER_DOMAINS) == na.NUMBER_DOMAINS


def test_unknown_number_domain_stops(tmp_path: Path) -> None:
    raw = yaml.safe_load(RD_SPEC_PATH.read_text(encoding="utf-8"))
    raw["solution_domain"] = "real"
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(SpecError, match="모르는 solution_domain"):
        load_spec(path)
    with pytest.raises(ValueError, match="모르는 solution_domain"):
        na.number_reasons("1+1", "2", "real")


# ── 2. V2 유리수 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "calculation,answer",
    [
        ("2/3+1/6", "5/6"),  # 분수 덧셈 → 기약분수
        ("3/9", "1/3"),  # 약분
        ("(12-1)/90", "11/90"),  # 순환소수를 분수로 고치는 계산
        ("(-2/3)*3/4", "-1/2"),  # 음수는 괄호로
        ("-1/3+1/2", "1/6"),  # 맨 앞 부호는 받는다
        ("1/2+1/2", "1"),  # 정수 답
        ("3-5", "-2"),  # 음의 정수 답
        ("1/3-1/3", "0"),  # 0
        (" 2/3 + 1/6 ", " 5/6 "),  # 앞뒤·사이 공백
        ("(1/2)/(3/4)", "2/3"),  # 나눗셈
    ],
)
def test_v2_rational_accepts(calculation: str, answer: str) -> None:
    assert na.number_reasons(calculation, answer, "rational") == []
    cand = _rcand(calculation=calculation, answer=answer)
    assert ver.v2_reasons(cand, _rd_spec()) == []


@pytest.mark.parametrize(
    "calculation,answer,needle",
    [
        ("2/3+1/6", "10/12", "기약분수가 아님"),
        ("1/2+1/2", "1/1", "분모가 1"),
        ("1/3-1/3", "-0", "-0"),
        ("1/3-1/3", "0/5", "분자가 0"),
        ("2/3+1/6", "0.83", "정수나 분수"),
        ("2/3+1/6", "5 / 6", "정수나 분수"),
        ("2/3+1/6", "05/6", "정수나 분수"),
        ("100*101", "10100", "answer의 크기가 상한"),  # 계산의 수는 상한 안 · 답만 크다
        ("1/20000+0", "1/20000", "분모가 상한"),
        ("", "1", "읽지 못함"),
        ("x/3+1", "1", "문자"),
        ("0.3*3", "9/10", "소수"),
        ("2^3/4", "2", "거듭제곱"),
        ("2**3/4", "2", "거듭제곱"),
        ("6÷3", "2", "÷"),
        ("1/3=1/3", "1/3", "허용되지 않는 글자"),
        ("12", "12", "연산이 없음"),
        ("(-5)", "-5", "연산이 없음"),
        ("3*-2", "-6", "연산자 바로 뒤 부호"),
        ("+3+1", "4", "연산자 바로 뒤 부호"),
        ("07/3+0", "7/3", "0으로 시작하는 수"),
        ("1/0+1", "1", "0으로 나누기"),
        ("1/(2-2)", "1", "0으로 나누기"),
        ("20001-1", "20000", "상한"),
        ("2/3+1/6", "1/2", "calculation 값과 다름"),
        ("(1/2", "1/2", "읽지 못함"),
    ],
)
def test_v2_rational_rejects_with_reason(calculation: str, answer: str, needle: str) -> None:
    reasons = na.number_reasons(calculation, answer, "rational")
    assert reasons and needle in reasons[0], reasons
    assert ver.v2_reasons(_rcand(calculation=calculation, answer=answer), _rd_spec()) == reasons


# ── 3. 자연수 해 영역은 그대로 ────────────────────────────────────────────────


def test_positive_integer_domain_unchanged() -> None:
    # S76 실측 사유가 기본 영역에서 그대로 난다(자연수 규칙은 한 글자도 바뀌지 않았다)
    assert na.number_reasons("1/3", "1/3") == ["answer가 자연수가 아님('1/3')"]
    assert na.number_reasons("2/3+1/6", "5/6", "positive_integer") == [
        "answer가 자연수가 아님('5/6')"
    ]
    assert na.number_reasons("12/3", "4") == ["calculation에 나눗셈이 있음(+·-·*만 쓴다)"]
    assert na.number_reasons("4*3", "12") == []
    assert na.coefficient_key("4*3") == frozenset({(na.OP_PRODUCT, 12, 3, 4)})
    assert na.op_label("3*2+4") == na.OP_BOTH and na.op_labels() == na.OP_LABELS
    # 경우의 수 스펙의 V2는 자연수 규칙이다(분수 후보는 떨어진다)
    cc = load_spec(CC_SPEC_PATH)
    reasons = ver.v2_reasons(_rcand(unit=cc.unit), cc)
    assert reasons == ["answer가 자연수가 아님('5/6')"]


def test_counting_prompt_and_rubric_bytes_unchanged() -> None:
    cc = load_spec(CC_SPEC_PATH)
    assert gen.system_head("number", cc.number_domain) == gen.system_head("number")
    assert ver.rubric_for("number", "positive_integer") == ver.rubric_for("number")
    # 자연수 줄은 S72R 글 그대로(세는 계산)
    assert "자연수와 +, -, *, 괄호만" in gen.system_head("number")


# ── 4. 생성 지시 · 루브릭 · 라벨 · 중복 키 ───────────────────────────────────


def test_rational_generator_prompt_describes_fractions() -> None:
    spec = _rd_spec()
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3], 1)
    assert '"calculation"' in prompt.system
    assert "정수와 +, -, *, /, 괄호만" in prompt.system
    assert "기약분수" in prompt.system
    # 세는 낱말(자연수 줄)이 유리수 프롬프트에 없다
    assert "자연수와 +, -, *, 괄호만" not in prompt.system
    assert "잇달아" not in prompt.system
    assert gen.example_findings(prompt.system + "\n" + prompt.user) == []


def test_rational_rubric_drops_counting_words() -> None:
    rubric = dict((k, r) for k, _, r in ver.rubric_for("number", "rational"))
    assert "세거나" not in rubric["standards"]
    assert "세거나" in dict((k, r) for k, _, r in ver.rubric_for("number"))["standards"]
    assert [k for k, _, _ in ver.rubric_for("number", "rational")] == list(ver.RUBRIC_KEYS)
    prompt = ver.build_review_prompt(_rd_spec(), _rcand())
    assert "세거나" not in prompt.system and "calculation·answer" in prompt.system
    assert _rd_spec().raw["unit_name_ko"] not in rubric["standards"]


@pytest.mark.parametrize(
    "calculation,label",
    [
        ("2/3+1/6", na.OP_RAT_ADD),
        ("-1/3+1/2", na.OP_RAT_ADD),
        ("(-2/3)*3/4", na.OP_RAT_MUL),
        ("(1/2)/(3/4)", na.OP_RAT_MUL),
        ("(12-1)/90", na.OP_RAT_MIXED),
        ("3/9", na.OP_RAT_FRACTION),
    ],
)
def test_rational_op_label(calculation: str, label: str) -> None:
    assert na.op_label(calculation, "rational") == label
    assert label in na.op_labels("rational")


def test_rational_combo_key_and_v3() -> None:
    spec = _rd_spec()
    a = ver.combo_key(_rcand(), "number", "rational")
    assert a == ver.combo_key(_rcand(calculation="1/6 + 2/3"), "number", "rational")
    assert a != ver.combo_key(_rcand(calculation="1/3+1/2"), "number", "rational")  # 값만 같다
    assert a == frozenset({(na.OP_RAT_ADD, "5/6", 1, 2, 3, 6)})
    one = _rcand("A-001")
    two = _rcand("B-001", calculation="1/6+2/3", gen_model="gen-model-b")
    passed, rejects = ver.v3_copyright([one, two], spec)
    assert passed == [] and {r.cand_id for r in rejects} == {"A-001", "B-001"}
    assert ver.duplicate_groups([one, two], "number", "rational") == [["A-001", "B-001"]]


def test_rational_fake_candidates_pass_v2() -> None:
    spec = _rd_spec()
    call, _ = gen.fake_call(spec, "A")
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3, 2, 1, 3], 1)
    items = gen.parse_response(asyncio.run(call(prompt)).text)
    assert len(items) == 6
    for item in items:
        assert na.number_reasons(item["calculation"], item["answer"], "rational") == []
        assert not na.hint_mentions_answer(item["hint1"], item["answer"])
    assert any("/" in i["answer"] for i in items)  # 분수 답이 실제로 나온다


# ── 5. 힌트 누설 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "hint,answer,leaks",
    [
        ("답은 1/3이에요.", "1/3", True),
        ("$\\frac{1}{3}$이 됩니다.", "1/3", True),
        ("$\\dfrac{1}{3}$이 됩니다.", "1/3", True),
        ("3분의 1이 됩니다.", "1/3", True),
        ("2/6과 같은 값이에요.", "1/3", True),  # 약분 전 분수도 값이 같다
        ("11/3을 떠올려 보세요.", "1/3", False),  # 11/3 속 1/3은 아니다
        ("1/3을 떠올려 보세요.", "-1/3", False),  # 부호가 다르면 다른 값
        ("-1/3이 됩니다.", "-1/3", True),
        ("모두 -2가 됩니다.", "-2", True),
        ("모두 2가 됩니다.", "-2", False),
        ("분모를 같게 만들어 볼까요?", "5/6", False),
        ("모두 12가지가 됩니다.", "12", True),  # 자연수 답은 S72R 규칙 그대로
        ("120가지 가운데 일부", "12", False),
    ],
)
def test_hint_leak_for_rational(hint: str, answer: str, leaks: bool) -> None:
    assert na.hint_mentions_answer(hint, answer) is leaks
    assert rev.hint_leaks_answer(_rcand(hint1=hint, answer=answer), "number") is leaks


# ── 6. 확정 단계 ─────────────────────────────────────────────────────────────


def test_problem_row_and_row_checks_accept_rational() -> None:
    spec = _rd_spec()
    row = rev.problem_row(_rcand(answer=" 5/6 "), spec, "RD-01")
    assert row["answer"] == "5/6" and row["answer_kind"] == "number"
    assert row["calculation"] == "2/3+1/6" and row["concept"] == "[9수01-06]"
    assert rev.canonical_number(" -1/2 ", "rational") == "-1/2"
    with pytest.raises(ValueError, match="기약분수"):
        rev.canonical_number("2/4", "rational")
    with pytest.raises(ValueError, match="자연수"):
        rev.canonical_number("1/2")
    with pytest.raises(ValueError, match="재검산 실패"):
        rev.problem_row(_rcand(answer="1/2"), spec, "RD-02")
    bad_form = {**row, "id": "RD-03", "answer": "10/12"}
    spaced = {**row, "id": "RD-04", "answer": " 5/6"}
    leak = {**row, "id": "RD-05", "hint1": "답은 5/6이에요"}
    issues = rev.validate_problems([row, bad_form, spaced, leak], spec)
    assert any("RD-03: answer가 정수·기약분수 글이 아님" in i for i in issues), issues
    assert any("RD-04: answer가 정수·기약분수 글이 아님" in i for i in issues), issues
    assert any("RD-05: 힌트에 정답 성분" in i for i in issues), issues
    assert not any(i.startswith("RD-01") for i in issues)


def test_rational_spec_pipeline_and_review_dry_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "rational_decimal"
    code = pipe.main(["--spec", "golden/content/spec_rational_decimal.yaml", "--out-dir", str(out)])
    assert code == 0
    printed = capsys.readouterr().out
    assert "PIPELINE_DONE gen_A=0 gen_B=0 candidates=90 verify=0 exit=0" in printed
    report = json.loads((out / "verify_report.json").read_text(encoding="utf-8"))
    # S76 갭 1의 증상(V2 전멸)이 사라졌다
    assert report["candidates"] == 90 and report["v1_fail"] == 0 and report["v2_fail"] == 0
    shapes = report["number_shapes"]
    assert set(shapes["rules_passed_v2"]) == set(na.RATIONAL_OP_LABELS)
    assert sum(shapes["rules_passed_v2"].values()) == 90 and shapes["rules_target"] is None
    disagree = sorted(c for c, v in report["reviewed"].items() if v["bucket"] == "disagree")
    decisions = out / "review_decisions.txt"
    decisions.write_text(
        "시작: 2026-12-15T10:00+09:00\n종료: 2026-12-15T10:20+09:00\n살림: "
        + " ".join(disagree)
        + "\n",
        encoding="utf-8",
    )
    problems_path, prov_path = tmp_path / "problems.json", tmp_path / "provenance.json"
    argv = ["--spec", str(RD_SPEC_PATH), "--candidates", str(out / "candidates.jsonl")]
    argv += ["--report", str(out / "verify_report.json"), "--decisions", str(decisions)]
    argv += ["--out", str(problems_path), "--provenance", str(prov_path)]
    assert rev.main(argv) == 0
    problems = json.loads(problems_path.read_text(encoding="utf-8"))
    assert problems and all(p["id"].startswith("RD-") for p in problems)
    assert any("/" in p["answer"] for p in problems)
    issues = rev.validate_problems(problems, _rd_spec())
    assert [i for i in issues if not i.startswith(("문항 수", "난이도 분포"))] == []
