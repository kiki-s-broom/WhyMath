"""S38 검증기 — `golden.content.verify`(인용 F-Q2).

무엇을 고정하는가(지시문 S38 할 일 5)
1. V1: 긍정 3 · 부정 3(필드 누락 · LaTeX 짝 · 본문 길이 · 소문항 · 오개념 ID).
2. V2: 해가 무수히 많음 · 해 분모 6 · answer 불일치 → 각각 탈락 사유.
3. V3: 비슷한 상황문 쌍을 넣으면 둘 다 탈락(사유에 상대 ID) · 두 모델 사이 계수 일치 · forbidden.
4. V4: 세 묶음 경계(5/5 · 4/5 · 3/3) · 앞 단계에서 탈락한 후보는 검토기 호출 0회(호출 카운터).
그 밖: 검토 프롬프트 예시 문항 0건(주입 RED) · 응답 읽기 실패는 사유와 함께 불일치로 · 생성기 모델을
검토기로 쓰면 멈춤 · 가짜 모드 끝까지 · CLI가 이미 있는 보고를 덮어쓰지 않음.
테스트는 실제 LLM을 부르지 않는다(가짜 검토기나 주입한 호출 함수만 쓴다).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from golden.content.generate import CallResult, ExamplePromptError, Prompt
from golden.content.spec import SPEC_PATH, Spec, load_spec

from golden.content import verify as ver

# 공유 계약 verify_report.json 키
REPORT_KEYS = {
    "spec_version",
    "candidates",
    "v1_fail",
    "v2_fail",
    "v3_fail",
    "v4",
    "yield",
    "auto_pass_rate",
    "disagree_rate",
    "tokens",
    "cost_usd",
    "by_difficulty",
}


def _spec() -> Spec:
    return load_spec(SPEC_PATH)


def _cand(cid: str = "A-001", **over: Any) -> dict[str, Any]:
    """V1~V3를 모두 통과하는 합성 후보(필드를 덮어써 결함을 만든다)."""
    base: dict[str, Any] = {
        "cand_id": cid,
        "unit": "sys_eq",
        "stem": "다음 연립방정식을 푸시오. $2x+y=7$, $x-y=2$",
        "equations": ["2*x + y - 7", "x - y - 2"],
        "answer": ["3", "1"],
        "difficulty": 1,
        "misconception_ids": ["M0029"],
        "situation": "",
        "hint1": "두 식을 더하면 한 미지수가 사라집니다.",
        "gen_model": "gen-model-a",
        "seat": cid[0],
    }
    base.update(over)
    return base


# ── V1 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "over",
    [
        {},
        {"situation": "어느 가게에서 공책과 연필을 샀다.", "difficulty": 2},
        {"stem": "$\\frac{1}{2}x+y=4$, $x-y=2$를 만족하는 $x$, $y$를 구하시오.", "difficulty": 3},
    ],
)
def test_v1_accepts_well_formed(over: dict[str, Any]) -> None:
    passed, rejects = ver.v1_schema([_cand(**over)], _spec())
    assert len(passed) == 1 and rejects == []


@pytest.mark.parametrize(
    ("over", "needle"),
    [
        ({"answer": ["2", "5", "-1"]}, "answer가 문자열 2개가 아님"),
        ({"stem": "$x+y=7, $x-y=3$"}, "LaTeX stem"),
        ({"stem": "가" * 181}, "본문 길이 181자"),
        ({"stem": "(1) $x$를 구하시오. (2) $y$를 구하시오."}, "소문항이 둘 이상"),
        ({"misconception_ids": []}, "연계 오개념이 없음"),
        ({"misconception_ids": ["M9999"]}, "스펙 목록에 없는 오개념 ID"),
    ],
)
def test_v1_rejects_with_reason(over: dict[str, Any], needle: str) -> None:
    passed, rejects = ver.v1_schema([_cand(**over)], _spec())
    assert passed == []
    assert any(needle in r for r in rejects[0].reasons), rejects[0].reasons
    assert rejects[0].stage == "v1"


# ── V2 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("over", "needle"),
    [
        ({"equations": ["x + y - 2", "2*x + 2*y - 4"]}, "해가 하나가 아님"),
        ({"equations": ["x + y - 2", "x + y - 3"]}, "해가 없음"),
        ({"equations": ["6*x - 1", "y - 1"], "answer": ["1/6", "1"]}, "분모 6 > 5"),
        ({"answer": ["1", "3"]}, "answer가 해와 다름"),
        ({"equations": ["x*y - 3", "x - y - 2"]}, "일차가 아님"),
        ({"equations": ["1/x - 2", "x - y - 2"]}, "일차가 아님(분모·지수에 미지수)"),
        ({"equations": ["a + y - 7", "x - y - 2"]}, "x·y 밖의 미지수"),
        ({"answer": ["\\frac{6}{5}", "1"]}, "answer 형식"),
    ],
)
def test_v2_rejects_with_reason(over: dict[str, Any], needle: str) -> None:
    passed, rejects = ver.v2_math([_cand(**over)], _spec())
    assert passed == []
    assert needle in rejects[0].reasons[0], rejects[0].reasons


def test_v2_accepts_simple_fraction_answer() -> None:
    cand = _cand(equations=["5*x - 1", "x + y - 1"], answer=["1/5", "4/5"])
    passed, rejects = ver.v2_math([cand], _spec())
    assert len(passed) == 1 and rejects == []


# ── V3 ──────────────────────────────────────────────────────────────────────


def test_v3_similar_situations_reject_both_with_partner_id() -> None:
    sit = "어느 문구점에서 볼펜과 공책을 함께 사면 값이 정해져 있다."
    a = _cand("A-001", situation=sit)
    b = _cand("B-002", situation=sit + " 오늘", equations=["3*x + y - 10", "x - y - 2"])
    c = _cand(
        "A-003", situation="강당에 의자와 책상을 옮겼다.", equations=["x + 2*y - 5", "x - y - 2"]
    )
    passed, rejects = ver.v3_copyright([a, b, c], _spec())
    assert [p["cand_id"] for p in passed] == ["A-003"]
    by = {r.cand_id: r.reasons for r in rejects}
    assert any("B-002" in r for r in by["A-001"]) and any("A-001" in r for r in by["B-002"])


_BASE_SIT = "어느 문구점에서 볼펜과 공책을 함께 사면 값이 정해져 있다"


@pytest.mark.parametrize(
    ("other", "rejected"),
    [
        # 자카드 0.656 — 임계 0.6 바로 위(0.7로 올리면 통과해 버리는 쌍)
        (_BASE_SIT + " 오늘 새로 들어온 볼펜이다", True),
        # 자카드 0.516 — 임계 바로 아래
        ("어느 문구점에서 볼펜과 공책을 함께 사면 값이 모두 얼마인지 알려 준다", False),
    ],
)
def test_v3_similarity_threshold_boundary(other: str, rejected: bool) -> None:
    a = _cand("A-001", situation=_BASE_SIT)
    b = _cand("B-002", situation=other, equations=["3*x + y - 10", "x - y - 2"])
    passed, _ = ver.v3_copyright([a, b], _spec())
    assert (len(passed) == 0) is rejected


def test_v3_cross_model_same_coefficients_reject_both() -> None:
    a = _cand("A-001", gen_model="m-a")
    b = _cand("B-001", gen_model="m-b", equations=["7 - 2*x - y", "x - y - 2"])  # 부호만 다름
    same_model = _cand("A-002", gen_model="m-a")
    passed, rejects = ver.v3_copyright([a, b], _spec())
    assert passed == [] and {r.cand_id for r in rejects} == {"A-001", "B-001"}
    passed2, rejects2 = ver.v3_copyright([a, same_model], _spec())
    assert len(passed2) == 2 and rejects2 == []  # 같은 모델 안 중복은 V3 사유가 아니다(정보로만)
    assert ver.duplicate_groups([a, same_model]) == [["A-001", "A-002"]]


@pytest.mark.parametrize(
    "stem",
    ["교과서 예제처럼 다음을 푸시오. $x+y=2$, $x-y=0$", "아래 그래프를 보고 교점을 구하시오."],
)
def test_v3_forbidden_patterns(stem: str) -> None:
    passed, rejects = ver.v3_copyright([_cand(stem=stem)], _spec())
    assert passed == [] and "forbidden" in rejects[0].reasons[0]


def test_v3_bank_similarity() -> None:
    text = "어느 가게에서 사과와 배를 사는 데 든 돈을 구하려고 한다"
    passed, rejects = ver.v3_copyright([_cand(situation=text)], _spec(), [("LIS-001", text)])
    assert passed == [] and "LIS-001" in rejects[0].reasons[0]


# ── V4 ──────────────────────────────────────────────────────────────────────


def _scores(total: int) -> dict[str, int]:
    return {k: (1 if i < total else 0) for i, k in enumerate(ver.RUBRIC_KEYS)}


@pytest.mark.parametrize(
    ("a", "b", "bucket"),
    [
        (5, 5, "consensus"),
        (5, 4, "disagree"),
        (4, 4, "disagree"),
        (3, 3, "reject"),
        (4, 3, "disagree"),
    ],
)
def test_classify_boundaries(a: int, b: int, bucket: str) -> None:
    assert ver.classify(_scores(a), _scores(b)) == bucket


def test_missing_review_goes_to_disagree() -> None:
    assert ver.classify(None, _scores(5)) == "disagree"


def _counting_reviewer(seat: str, model: str, total: int, counter: list[str]) -> ver.Reviewer:
    async def _call(prompt: Prompt) -> CallResult:
        counter.append(seat)
        return CallResult(
            text=json.dumps({**_scores(total), "note": ""}),
            input_tokens=10,
            output_tokens=5,
            model_id=model,
        )

    return ver.Reviewer(seat=seat, model=model, call=_call, stats=ver.SeatStats(seat, model))


def test_v4_is_not_called_for_candidates_rejected_earlier() -> None:
    calls: list[str] = []
    reviewers = [
        _counting_reviewer("A", "rev-a", 5, calls),
        _counting_reviewer("B", "rev-b", 5, calls),
    ]
    good = _cand("A-001")
    bad_v1 = _cand("A-002", answer=["3"])
    bad_v2 = _cand("A-003", equations=["x + y - 5", "x - y - 2"])  # 해 (7/2, 3/2)라 answer와 다름
    bad_v3 = _cand("A-004", stem="교과서 예제처럼 다음을 푸시오. $2x+y=7$, $x-y=2$")  # forbidden
    res = asyncio.run(ver.run_verify([good, bad_v1, bad_v2, bad_v3], _spec(), reviewers=reviewers))
    assert calls.count("A") == 1 and calls.count("B") == 1  # 통과한 후보 하나만 검토
    assert set(res.reviewed) == {"A-001"} and res.reviewed["A-001"]["bucket"] == "consensus"
    report = ver.build_report(res, _spec())
    assert REPORT_KEYS <= set(report)
    assert (report["v1_fail"], report["v2_fail"], report["v3_fail"]) == (1, 1, 1)
    assert report["tokens"]["A"]["input_tokens"] == 10


def test_stop_after_v3_calls_no_reviewer() -> None:
    calls: list[str] = []
    reviewers = [_counting_reviewer("A", "rev-a", 5, calls)]
    res = asyncio.run(ver.run_verify([_cand()], _spec(), reviewers=reviewers, stop_after="v3"))
    assert calls == [] and res.reviewed == {}
    assert ver.build_report(res, _spec())["v4"] is None


def test_reviewer_parse_failure_is_recorded_and_disagree() -> None:
    async def _bad(prompt: Prompt) -> CallResult:
        return CallResult(text="잘 모르겠습니다", input_tokens=1, output_tokens=1, model_id="rev-b")

    calls: list[str] = []
    a = _counting_reviewer("A", "rev-a", 5, calls)
    b = ver.Reviewer(seat="B", model="rev-b", call=_bad, stats=ver.SeatStats("B", "rev-b"))
    logged: list[dict[str, Any]] = []
    res = asyncio.run(ver.run_verify([_cand()], _spec(), reviewers=[a, b], log=logged.append))
    v = res.reviewed["A-001"]
    assert v["bucket"] == "disagree" and v["B"] is None and "응답 읽기 실패" in v["B_error"]
    assert b.stats.errors == 1 and any(e.get("error") for e in logged)
    assert "검토 B 실패" in ver.build_review_queue(res)


def test_reviewer_must_not_be_a_generator_model() -> None:
    calls: list[str] = []
    reviewers = [
        _counting_reviewer("A", "gen-model-a", 5, calls),
        _counting_reviewer("B", "rev-b", 5, calls),
    ]
    with pytest.raises(ValueError, match="생성기 모델"):
        asyncio.run(ver.run_verify([_cand()], _spec(), reviewers=reviewers))


def test_review_prompt_has_no_example_and_candidate_comes_after() -> None:
    prompt = ver.build_review_prompt(_spec(), _cand())
    assert "[검토할 후보]" in prompt.user and "2*x + y - 7" in prompt.user
    for key in ver.RUBRIC_KEYS:
        assert key in prompt.system
    assert "2*x" not in prompt.system  # 후보는 고정 부분에 섞이지 않는다


def test_example_injected_into_review_rubric_blocks_sending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    injected = ver.RUBRIC + (
        ("extra", "예시", "예를 들어 $2x+y=7$, $x-y=2$처럼 쉬운 문항이면 1을 준다"),
    )
    monkeypatch.setattr(ver, "RUBRIC", injected)
    with pytest.raises(ExamplePromptError):
        ver.build_review_prompt(_spec(), _cand())


@pytest.mark.parametrize(
    "text",
    ["", "{}", '{"standards": 1}', '{"standards": 2, "unambiguous": 1}', "[1, 2]"],
)
def test_parse_review_rejects_bad_shapes(text: str) -> None:
    with pytest.raises(ver.ReviewError):
        ver.parse_review(text)


def test_parse_review_reads_fenced_object_with_bools() -> None:
    body = {k: True for k in ver.RUBRIC_KEYS} | {"note": ""}
    scores, note = ver.parse_review("```json\n" + json.dumps(body) + "\n```")
    assert sum(scores.values()) == 5 and note == ""


def test_fake_scores_are_deterministic_and_use_three_patterns() -> None:
    totals = {sum(ver.fake_scores(f"A-{i:03d}", "A").values()) for i in range(1, 40)}
    assert totals == {5, 3, 2}
    assert ver.fake_scores("A-001", "A") == ver.fake_scores("A-001", "A")


# ── CLI ─────────────────────────────────────────────────────────────────────


def test_cli_fake_mode_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    cands = [
        _cand(
            f"A-{i:03d}",
            equations=[f"x + y - {i + 2}", "x - y - 2"],
            answer=[
                str((i + 4) // 2 if (i + 4) % 2 == 0 else f"{i + 4}/2"),
                str(i // 2 if i % 2 == 0 else f"{i}/2"),
            ],
        )
        for i in range(1, 13)
    ]
    src = tmp_path / "cands.jsonl"
    src.write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cands), encoding="utf-8"
    )
    out = tmp_path / "out"
    assert ver.main(["--candidates", str(src), "--out-dir", str(out), "--no-bank"]) == 0
    report = json.loads((out / "verify_report.json").read_text(encoding="utf-8"))
    assert REPORT_KEYS <= set(report) and report["candidates"] == 12
    v4 = report["v4"]
    assert v4["consensus"] + v4["disagree"] + v4["reject"] == report["reached_v4"]
    queue = (out / "review_queue.md").read_text(encoding="utf-8")
    disagree_ids = {cid for cid, v in report["reviewed"].items() if v["bucket"] == "disagree"}
    other_ids = set(report["reviewed"]) - disagree_ids
    assert all(f"## {cid}" in queue for cid in disagree_ids)
    assert not any(f"## {cid}\n" in queue for cid in other_ids)  # 불일치 문항만
    log_lines = (out / "review_log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(log_lines) == 2 * report["reached_v4"]
    # 이미 있으면 덮어쓰지 않는다
    assert ver.main(["--candidates", str(src), "--out-dir", str(out), "--no-bank"]) == 2
