"""S37 생성기 — `golden.content.generate`(인용 F-Q2).

무엇을 고정하는가(지시문 S37 할 일 5)
1. 가짜 모드: 좌석 하나가 후보 45개를 내고, 후보마다 계약 필드가 전부 있다.
2. `prompt_hash`는 스펙이 바뀌면 달라진다.
3. 프롬프트에 예시 문항 신호가 없다 — 예시를 넣은 프롬프트는 신호를 내고(RED), 보내기 전에 멈춘다.
4. 응답을 읽지 못하면 그 묶음을 버리고 사유를 남긴다(침묵 금지). 호출 실패도 같다.
그 밖: 제한 시간·재시도 1회 · 같은 좌석 두 번 덧붙이기 거부 · 오개념은 규칙 칸만 프롬프트에 들어간다.
테스트는 실제 LLM을 부르지 않는다(가짜 좌석이나 주입한 호출 함수만 쓴다).
"""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from typing import Any

import pytest
from golden.content.spec import SPEC_PATH, Spec, load_spec

from golden.content import generate as gen

# 후보 한 줄에 반드시 있는 칸(공유 계약 「후보·문항 JSON 모양」 + hint1 + 출처 기록)
CANDIDATE_KEYS = {
    "cand_id",
    "unit",
    "stem",
    "equations",
    "answer",
    "difficulty",
    "misconception_ids",
    "situation",
    "hint1",
    "gen_model",
    "spec_version",
    "prompt_hash",
    "generated_at",
}


def _spec() -> Spec:
    return load_spec(SPEC_PATH)


def _run(spec: Spec, seat: str, n: int, tmp_path: Path, **kw: Any) -> gen.RunSummary:
    return asyncio.run(
        gen.generate(
            spec,
            seat,
            n,
            out_path=tmp_path / "candidates.jsonl",
            rejects_path=tmp_path / "rejects.jsonl",
            **kw,
        )
    )


def _lines(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


# ── 1. 가짜 모드 45개 · 필드 전부 ───────────────────────────────────────────────


def test_fake_mode_writes_45_candidates_with_all_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    spec = _spec()
    summary = _run(spec, "A", 45, tmp_path)
    rows = _lines(tmp_path / "candidates.jsonl")
    assert summary.written == 45 and len(rows) == 45
    assert summary.generation_method == "fake" and summary.rejected_batches == 0
    for row in rows:
        assert CANDIDATE_KEYS <= set(row), CANDIDATE_KEYS - set(row)
        assert row["unit"] == "sys_eq" and row["spec_version"] == spec.version
        assert row["gen_model"] == "fake-A" and row["generation_method"] == "fake"
        assert len(row["prompt_hash"]) == 12 and row["generated_at"]
        assert len(row["equations"]) == 2 and len(row["answer"]) == 2
    assert [r["cand_id"] for r in rows] == [f"A-{i:03d}" for i in range(1, 46)]
    # 난이도 목표는 30문항 배분(8/14/8)의 1.5배 — 가짜 좌석은 목표를 그대로 라벨로 쓴다
    levels = [r["difficulty"] for r in rows]
    assert {k: levels.count(k) for k in (1, 2, 3)} == {1: 12, 2: 21, 3: 12}


def test_fake_mode_is_deterministic_and_two_seats_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    spec = _spec()
    _run(spec, "A", 10, tmp_path / "one")
    _run(spec, "A", 10, tmp_path / "two")
    _run(spec, "B", 10, tmp_path / "one")
    one = _lines(tmp_path / "one" / "candidates.jsonl")
    two = _lines(tmp_path / "two" / "candidates.jsonl")
    assert [r["equations"] for r in one[:10]] == [r["equations"] for r in two]
    assert {r["gen_model"] for r in one} == {"fake-A", "fake-B"}  # 두 좌석 = 두 모델
    assert [r["equations"] for r in one[:10]] != [r["equations"] for r in one[10:]]


# ── 2. 스펙이 바뀌면 prompt_hash가 바뀐다 ───────────────────────────────────────


def test_prompt_hash_changes_when_spec_changes() -> None:
    spec = _spec()
    mis = gen.usable_misconceptions(spec)
    base = gen.build_prompt(spec, mis, [1, 2, 3], 1)
    changed_raw = copy.deepcopy(spec.raw)
    changed_raw["style"]["max_chars"] = 179
    changed = Spec(raw=changed_raw, path=spec.path)
    assert changed.hash != spec.hash
    assert gen.build_prompt(changed, mis, [1, 2, 3], 1).hash != base.hash
    # 같은 스펙·같은 묶음이면 해시가 같다(결정론)
    assert gen.build_prompt(spec, mis, [1, 2, 3], 1).hash == base.hash


# ── 3. 예시 문항 0건 ───────────────────────────────────────────────────────────


def test_real_prompt_has_no_example_and_carries_spec_verbatim() -> None:
    spec = _spec()
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1, 2, 3, 1, 2], 1)
    text = prompt.system + "\n" + prompt.user
    assert gen.example_findings(text) == []
    for line in spec.forbidden:  # forbidden 5줄이 그대로 들어간다
        assert line in prompt.system
    assert "max_chars: 180" in prompt.system and "original_only" in prompt.system
    assert "디스트랙터 유효" in prompt.system  # 오개념 목록의 쓰임을 적었다


@pytest.mark.parametrize(
    "injected",
    [
        "예를 들어 이런 문항을 만든다.",
        "예시: 다음 연립방정식을 푸시오.",
        "다음 연립방정식을 푸시오. 2x+3y=12, x-y=1. 답은 (3, 2)이다.",
        "두 식 x+y=5 와 2x-y=4 를 쓴다. 해는 (3, 2)이다.",
        # 식 없이 수만 든 상황문 예시(검토 반려 R1) — 숫자 문장 + 질문 문장
        "사탕 12개와 과자 5개의 값은 3400원이다. 사탕 하나의 값을 구하시오.",
        # 숫자가 든 완성 문장 2개(질문 없이도)
        "연필 3자루와 공책 2권의 값은 2600원이다. 연필 2자루와 공책 3권의 값은 2900원이다.",
    ],
)
def test_injected_example_is_detected_and_blocks_sending(injected: str) -> None:
    """주입: 예시 문항을 넣은 프롬프트는 신호를 내고, build_prompt가 보내기 전에 멈춘다(RED)."""
    assert gen.example_findings(injected) != []
    spec = _spec()
    raw = copy.deepcopy(spec.raw)
    raw["forbidden"] = [*raw["forbidden"][:4], injected]
    with pytest.raises(gen.ExamplePromptError):
        gen.build_prompt(Spec(raw=raw, path=spec.path), gen.usable_misconceptions(spec), [1], 1)


def test_single_number_sentence_is_not_an_example() -> None:
    """숫자가 든 문장 하나(스펙 값·규칙)만으로는 예시로 보지 않는다 — 2개 이상이어야 신호다."""
    assert gen.example_findings("본문은 180자 이하. 첫째 식에서 y=0을 둔다.") == []
    assert gen.example_findings("한 식 x+y=5 만 쓴다.") == []
    # 정형 지시문이 문장 끝이 아닌 인용 안에 있으면 질문 문장이 아니다(스펙 forbidden 줄)
    assert (
        gen.example_findings('계수 3과 5를 고른다. "다음 연립방정식을 푸시오" 같은 말은 허용') == []
    )


def test_prompt_uses_rule_fields_not_db_distractor_text() -> None:
    """오개념은 mis_id·prompt_description·wrong_answer_rule만 — DB 원문 식은 들어가지 않는다."""
    spec = _spec()
    mis = gen.usable_misconceptions(spec)
    raw: Any = json.loads(spec.misconceptions_path.read_text(encoding="utf-8"))
    prompt = gen.build_prompt(spec, mis, [2], 1)
    for row in raw["misconceptions"]:
        for key in ("distractor_rule", "student_wrong_thinking"):
            value = row.get(key)
            if value and any(ch.isdigit() for ch in str(value)):
                assert str(value) not in prompt.system, (row["mis_id"], key)
    ids = {m["mis_id"] for m in mis}
    # 해가 하나뿐인 문항에서 디스트랙터가 될 수 없는 3건은 뺀다(S36)
    assert ids.isdisjoint({"M0228", "M0571", "M0023"}) and len(ids) == 6


# ── 4. 읽지 못한 응답 · 호출 실패는 사유와 함께 버린다 ───────────────────────────


def _scripted(*texts: str | BaseException) -> tuple[gen.CallFn, list[int]]:
    calls = [0]
    queue = list(texts)

    async def _call(prompt: gen.Prompt) -> gen.CallResult:
        calls[0] += 1
        item = queue.pop(0) if queue else "[]"
        if isinstance(item, BaseException):
            raise item
        return gen.CallResult(text=item, input_tokens=10, output_tokens=20, model_id="script")

    return _call, calls


def _items(k: int) -> str:
    return json.dumps(
        [
            {
                "stem": "s",
                "equations": ["x - 1", "y - 1"],
                "answer": ["1", "1"],
                "difficulty": 1,
                "misconception_ids": ["M0566"],
                "situation": "",
                "hint1": "h",
            }
        ]
        * k
    )


def test_unparseable_response_is_discarded_with_reason(tmp_path: Path) -> None:
    spec = _spec()
    call, _ = _scripted("이건 JSON이 아니다", _items(5))
    summary = _run(spec, "A", 5, tmp_path, call=call, gen_model="script")
    assert summary.written == 5 and summary.rejected_batches == 1
    rejects = _lines(tmp_path / "rejects.jsonl")
    assert len(rejects) == 1 and rejects[0]["reason"].startswith("파싱 실패")
    assert rejects[0]["raw_head"] == "이건 JSON이 아니다"  # 원인을 남긴다
    assert summary.reject_reasons == [rejects[0]["reason"]]


@pytest.mark.parametrize(
    "bad",
    ["", "[]", '{"x": 1}', "[1, 2]", "```json\n[oops]\n```", '["글만", 3]'],
)
def test_parse_response_rejects_non_candidate_shapes(bad: str) -> None:
    with pytest.raises(gen.ResponseParseError):
        gen.parse_response(bad)


def test_parse_response_accepts_fenced_and_wrapped_arrays() -> None:
    body = _items(2)
    assert len(gen.parse_response(f"```json\n{body}\n```")) == 2
    assert len(gen.parse_response(f"앞말 {body} 뒷말")) == 2
    assert len(gen.parse_response(json.dumps({"candidates": json.loads(body)}))) == 2


def test_object_with_missing_fields_is_kept_for_v1(tmp_path: Path) -> None:
    """JSON 객체면 필드가 빠져도 후보로 남긴다 — 고르는 것은 V1의 일이다(하지 말 것)."""
    spec = _spec()
    call, _ = _scripted(json.dumps([{"stem": "본문만"}]))
    _run(spec, "A", 1, tmp_path, call=call, gen_model="script")
    rows = _lines(tmp_path / "candidates.jsonl")
    assert len(rows) == 1 and rows[0]["stem"] == "본문만" and rows[0]["equations"] is None


def test_call_failure_retries_once_then_records_type_name(tmp_path: Path) -> None:
    spec = _spec()
    call, calls = _scripted(TimeoutError(), ConnectionError(), _items(1))
    summary = _run(spec, "A", 1, tmp_path, call=call, gen_model="script")
    assert calls[0] == 3  # 첫 묶음: 1회 + 재시도 1회 → 버림 · 둘째 묶음: 성공
    assert summary.rejected_batches == 1 and summary.written == 1
    assert summary.reject_reasons == ["호출 실패 — ConnectionError"]


def test_shortfall_is_recorded_not_filled(tmp_path: Path) -> None:
    """모델이 계속 못 내면 정한 호출 수까지만 부르고 낸 만큼만 적는다(막히면)."""
    spec = _spec()
    call, calls = _scripted(*(["읽을 수 없음"] * 20))
    summary = _run(spec, "A", 10, tmp_path, call=call, gen_model="script")
    assert summary.written == 0 and calls[0] == 2 + gen.MAX_EXTRA_CALLS  # ceil(10/5) + 2
    assert summary.rejected_batches == calls[0]


def test_extra_items_beyond_request_are_counted(tmp_path: Path) -> None:
    spec = _spec()
    call, _ = _scripted(_items(8))
    summary = _run(spec, "A", 5, tmp_path, call=call, gen_model="script")
    assert summary.written == 5 and summary.extra_items_dropped == 3


def test_same_seat_is_not_appended_twice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    spec = _spec()
    _run(spec, "A", 3, tmp_path)
    with pytest.raises(FileExistsError):
        _run(spec, "A", 3, tmp_path)
    _run(spec, "B", 3, tmp_path)  # 다른 좌석은 덧붙는다
    assert len(_lines(tmp_path / "candidates.jsonl")) == 6


def test_seat_defaults_follow_models_md(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOLDEN_GEN_MODEL_A", raising=False)
    monkeypatch.delenv("GOLDEN_GEN_MODEL_B", raising=False)
    assert gen.resolve_seat("A") == "cloud_mid"
    assert gen.resolve_seat("B") == "qwen3-coder:30b"
    monkeypatch.setenv("GOLDEN_GEN_MODEL_B", "qwen2.5:7b")
    assert gen.resolve_seat("B") == "qwen2.5:7b"
    with pytest.raises(ValueError):
        gen.resolve_seat("C")


def test_cli_fake_mode_prints_summary_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    out = tmp_path / "c.jsonl"
    code = gen.main(
        ["--seat", "B", "--n", "6", "--out", str(out), "--rejects", str(tmp_path / "r")]
    )
    assert code == 0
    line = capsys.readouterr().out.strip().splitlines()[0]
    assert line.startswith("GEN_DONE seat=B model=fake-B method=fake") and "written=6" in line


def test_mixed_array_keeps_objects_and_records_non_objects(tmp_path: Path) -> None:
    """배열에 객체가 아닌 원소가 섞이면 그 원소만 버리고 객체는 후보로 적는다(검토 권고)."""
    spec = _spec()
    mixed = json.dumps([json.loads(_items(1))[0], "글만", 7, json.loads(_items(1))[0]])
    call, _ = _scripted(mixed)
    summary = _run(spec, "A", 2, tmp_path, call=call, gen_model="script")
    assert summary.written == 2 and summary.rejected_batches == 0
    assert summary.non_object_items == 2
    rejects = _lines(tmp_path / "rejects.jsonl")
    assert len(rejects) == 1 and rejects[0]["reason"].startswith("객체가 아닌 원소 2개")


def test_served_model_is_recorded(tmp_path: Path) -> None:
    """응답이 알린 실제 모델(served_model)을 후보마다 남긴다 — 설정값 gen_model과 따로."""
    spec = _spec()

    async def _call(prompt: gen.Prompt) -> gen.CallResult:
        return gen.CallResult(
            text=_items(1), input_tokens=1, output_tokens=1, model_id="seat", served_model="real-x"
        )

    _run(spec, "A", 1, tmp_path, call=_call, gen_model="seat")
    row = _lines(tmp_path / "candidates.jsonl")[0]
    assert row["gen_model"] == "seat" and row["served_model"] == "real-x"


# ── S37 1차 실행 뒤 보강(2026-11-30 · 좌석 B 13묶음 전부 60초 시간 초과) ─────────────


def test_consecutive_call_failures_stop_the_run_and_say_so(tmp_path: Path) -> None:
    """호출 실패가 3묶음 연달아 나면 남은 묶음을 부르지 않고 멈추고, 멈춘 사실을 남긴다."""
    spec = _spec()
    call, calls = _scripted(*([TimeoutError()] * 40))
    summary = _run(spec, "B", 45, tmp_path, call=call, gen_model="script")
    limit = gen.CONSECUTIVE_CALL_FAIL_LIMIT
    assert calls[0] == limit * (gen.LLM_RETRIES + 1)  # 묶음마다 1회 + 재시도
    assert summary.written == 0 and summary.rejected_batches == limit
    assert summary.stopped_early and "연속" in summary.stopped_early
    assert "stopped_early=yes" in summary.line()
    rejects = _lines(tmp_path / "rejects.jsonl")
    assert rejects[-1]["reason"] == summary.stopped_early  # 버림 기록에도 남는다
    assert summary.reject_reasons[-1] == summary.stopped_early


def test_success_between_failures_resets_the_streak(tmp_path: Path) -> None:
    """성공한 묶음이 끼면 연속 수를 처음부터 센다 — 띄엄띄엄 실패로는 멈추지 않는다."""
    spec = _spec()
    fail = [TimeoutError(), TimeoutError()]  # 묶음 하나가 버려지는 호출 2번(1회 + 재시도)
    call, _ = _scripted(*fail, *fail, _items(5), *fail, *fail, _items(5))
    # n=20 → 호출 상한 ceil(20/5)+2 = 6번 · 실패 2묶음 → 성공 → 실패 2묶음 → 성공
    summary = _run(spec, "A", 20, tmp_path, call=call, gen_model="script")
    assert summary.stopped_early == "" and summary.written == 10 and summary.calls == 6
    assert summary.rejected_batches == 4 and "stopped_early=no" in summary.line()


def test_parse_failures_do_not_count_toward_the_stop(tmp_path: Path) -> None:
    """읽지 못한 응답은 모델이 답한 것이라 멈춤 수에 넣지 않는다(정한 호출 수까지 부른다)."""
    spec = _spec()
    call, calls = _scripted(*(["읽을 수 없음"] * 20))
    summary = _run(spec, "A", 25, tmp_path, call=call, gen_model="script")
    assert calls[0] == 5 + gen.MAX_EXTRA_CALLS and summary.stopped_early == ""


def test_think_block_is_stripped_before_reading_the_array() -> None:
    """Qwen3 생각 글 안의 대괄호가 배열 찾기를 흐리지 않는다 · 잘린 생각 글만 남으면 실패다."""
    body = _items(2)
    assert len(gen.parse_response(f"<think>\n[먼저 생각] 계수 [2, 3]\n</think>\n{body}")) == 2
    assert len(gen.parse_response(f"<think>\n\n</think>\n\n{body}")) == 2
    with pytest.raises(gen.ResponseParseError):
        gen.parse_response("<think>\n[생각이 출력 상한에서 잘렸다 ...")


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("qwen3:30b-a3b", True),
        ("qwen3.5:27b", True),
        (" Qwen3-coder:30b", True),
        ("qwen2.5:7b", False),
        ("qwen2-math:7b", False),
        ("deepseek-r1:32b", False),
    ],
)
def test_thinking_is_disabled_only_for_qwen3_tags(tag: str, expected: bool) -> None:
    assert gen.disables_thinking(tag) is expected


class _CapturingProvider:
    """local_call이 만드는 제공자 대역 — 생성자 인자와 보낸 프롬프트를 붙잡는다."""

    made: list[dict[str, Any]] = []
    sent: list[str] = []

    def __init__(self, model_id: str, **kwargs: Any) -> None:
        self.model_id = model_id
        _CapturingProvider.made.append(kwargs)

    async def generate(self, prompt: str, system: str, decision: Any) -> Any:
        _CapturingProvider.sent.append(prompt)

        class _R:
            text = _items(1)
            usage = None

        return _R()


@pytest.mark.parametrize(("tag", "think"), [("qwen3:30b-a3b", False), ("qwen2.5:7b", None)])
def test_local_call_turns_thinking_off_for_qwen3_and_sends_prompt_as_is(
    tag: str, think: bool | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Qwen3 태그면 제공자에 think=False를 준다 · 프롬프트는 본문 그대로 보낸다(해시와 같다).

    S37 2차 실행: 프롬프트 앞 `/no_think`로는 꺼지지 않아 17묶음 모두 출력 상한을 생각 글로 썼다.
    """
    _CapturingProvider.made.clear()
    _CapturingProvider.sent.clear()
    monkeypatch.setattr(gen, "FixedModelOllamaProvider", _CapturingProvider)
    call, model = gen.local_call(tag)
    spec = _spec()
    prompt = gen.build_prompt(spec, gen.usable_misconceptions(spec), [1], 1)
    result = asyncio.run(call(prompt))
    assert model == tag and result.model_id == tag
    assert _CapturingProvider.made[0]["think"] is think
    assert _CapturingProvider.sent == [prompt.user]  # 접두 없음 — 보낸 본문 = 해시 대상


def test_local_call_stops_before_calling_when_client_cannot_turn_thinking_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """클라이언트가 think 인자를 모르면 부르기 전에 멈춘다(끄지 못한 채 17번 부르지 않는다)."""
    _CapturingProvider.made.clear()
    monkeypatch.setattr(gen, "FixedModelOllamaProvider", _CapturingProvider)
    monkeypatch.setattr(gen, "client_supports_think", lambda: False)
    with pytest.raises(RuntimeError, match="think"):
        gen.local_call("qwen3:30b-a3b")
    assert _CapturingProvider.made == []
    gen.local_call("qwen2.5:7b")  # Qwen3가 아니면 인자가 필요 없어 그대로 만든다


def test_installed_client_supports_think() -> None:
    """저장소 고정판(ollama 0.6.3)의 AsyncClient.generate는 think 인자를 받는다."""
    assert gen.client_supports_think() is True


def test_local_output_cap_finishes_inside_the_time_limit() -> None:
    """출력 상한은 Phaiakes9 실측 최저 속도(58토큰/초)에서도 60초 제한 안에 끝나야 한다.

    4096이던 상한은 58~70초라 시간 초과가 먼저 났다 — 상한에서 잘리면 응답이 남아 원인이 보인다.
    """
    measured_min_tokens_per_s = 58.0  # docs/ops/amd395_local_llm_performance.md baseline 30b-a3b
    assert gen.LOCAL_NUM_PREDICT / measured_min_tokens_per_s < gen.LLM_TIMEOUT_S


@pytest.mark.parametrize(("think", "expected_key"), [(None, False), (False, True)])
def test_ollama_provider_passes_think_only_when_set(think: bool | None, expected_key: bool) -> None:
    """골든 Ollama 제공자는 think를 줬을 때만 호출 인자에 싣는다(기본은 옛 호출 그대로)."""
    from golden.sim.ollama_client import FixedModelOllamaProvider

    from whymath_backend.l3.models import CostTier

    calls: list[dict[str, Any]] = []

    class _Client:
        async def generate(self, **kwargs: Any) -> Any:
            calls.append(kwargs)
            return {"response": "[]", "prompt_eval_count": 1, "eval_count": 1}

        async def list(self) -> Any:
            return {"models": []}

    decision = gen.Router().route(gen._routing_request(local=True))
    assert str(getattr(decision.cost_tier, "value", decision.cost_tier)) == CostTier.LOCAL.value
    provider = FixedModelOllamaProvider("qwen3:30b-a3b", client=_Client(), think=think)
    asyncio.run(provider.generate("u", "s", decision))
    assert ("think" in calls[0]) is expected_key
    if expected_key:
        assert calls[0]["think"] is False


# ── 로컬 좌석 진단(--probe) · S37 3차 실행 뒤 ─────────────────────────────────────


class _ProbeClient:
    """진단용 가짜 ollama 클라이언트 — show·generate 호출을 붙잡고 정한 응답을 낸다."""

    def __init__(
        self,
        *,
        response: str = "",
        thinking: str = "",
        template: str = "",
        caps: tuple[str, ...] = ("completion",),
        show_error: BaseException | None = None,
        gen_error: BaseException | None = None,
    ) -> None:
        self.calls: list[dict[str, Any]] = []
        self.response, self.thinking = response, thinking
        self.template, self.caps = template, caps
        self.show_error, self.gen_error = show_error, gen_error

    async def show(self, model: str) -> Any:
        if self.show_error is not None:
            raise self.show_error

        class _S:
            template = self.template
            capabilities = list(self.caps)

        return _S()

    async def generate(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.gen_error is not None and kwargs.get("prompt") != "ok":
            raise self.gen_error

        class _R:
            response = self.response
            thinking = self.thinking
            eval_count = 2048
            done_reason = "length"

        return _R()


def _probe(client: _ProbeClient, tag: str = "qwen3:30b-a3b") -> dict[str, Any]:
    return asyncio.run(gen.probe_local(_spec(), tag, client=client))


def test_probe_reports_thinking_only_model() -> None:
    """생각 전용 판: 답 칸이 영어 생각 글로 시작 · 템플릿에 <think> · 읽힌 후보 0."""
    client = _ProbeClient(
        response="Okay, let's tackle this problem. [1, 2, 3] ...",
        template="{{ .Prompt }}<|im_start|>assistant\n<think>\n",
        caps=("completion", "thinking"),
    )
    info = _probe(client)
    assert info["template_has_think"] is True and info["capabilities"] == ["completion", "thinking"]
    assert info["response_starts_like_thinking"] is True and info["parsed_objects"] == 0
    assert info["done_reason"] == "length" and info["eval_count"] == 2048
    assert info["response_head"].startswith("Okay")


def test_probe_reports_working_model_and_sends_think_only_for_qwen3() -> None:
    """정상 판: 후보 객체가 읽힌다 · think=False는 Qwen3 태그에만 보낸다(적재 호출 포함)."""
    client = _ProbeClient(response=_items(1))
    info = _probe(client, "qwen3-coder:30b")
    assert info["parsed_objects"] == 1 and info["error"] == "" and info["think_sent"] is False
    assert all(c.get("think") is False for c in client.calls) and len(client.calls) == 2
    other = _ProbeClient(response=_items(1))
    info2 = _probe(other, "qwen2.5:14b")
    assert info2["think_sent"] is None and all("think" not in c for c in other.calls)
    # 적재 호출은 출력 1토큰 · 본 호출은 실제 프롬프트(예시 문항 검사를 거친 build_prompt 결과)
    assert other.calls[0]["options"] == {"num_predict": 1}
    assert other.calls[1]["options"] == {"num_predict": gen.LOCAL_NUM_PREDICT}
    spec = _spec()
    expected = gen.build_prompt(spec, gen.usable_misconceptions(spec), [2], 1)
    assert other.calls[1]["prompt"] == expected.user  # 예시 문항 검사를 거친 실제 프롬프트
    assert other.calls[1]["system"] == expected.system
    assert other.calls[1]["model"] == "qwen2.5:14b"


def test_probe_stops_before_calling_when_router_is_not_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """진단도 라우터의 local 결정을 확인한다 — 아니면 모델을 부르기 전에 멈춘다(공통 규칙 9)."""

    class _CloudRouter:
        def route(self, request: Any) -> Any:
            class _D:
                cost_tier = "cloud_mid"

            return _D()

    monkeypatch.setattr(gen, "Router", _CloudRouter)
    client = _ProbeClient(response=_items(1))
    with pytest.raises(RuntimeError, match="로컬 진단"):
        _probe(client)
    assert client.calls == []


def test_probe_records_show_failure_and_timeout_without_raising() -> None:
    """show 실패·생성 시간 초과는 멈추지 않고 사유를 남긴다(진단이 진단을 막지 않는다)."""
    info = _probe(_ProbeClient(response=_items(1), show_error=ConnectionError()))
    assert info["capabilities"] is None and info["error"] == "show 실패 — ConnectionError"
    assert info["parsed_objects"] == 1
    info2 = _probe(_ProbeClient(gen_error=TimeoutError()))
    assert info2["error"] == "generate 실패 — TimeoutError" and info2["parsed_objects"] == 0


def test_cli_probe_refuses_cloud_seat_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--probe는 로컬 좌석만 · PROBE 한 줄 · 후보·버림 파일을 만들지 않는다."""
    monkeypatch.delenv("GOLDEN_GEN_MODEL_A", raising=False)
    with pytest.raises(SystemExit):
        gen.main(["--seat", "A", "--probe"])  # 기본 좌석 A = cloud_mid

    async def _fake_probe(spec: Any, tag: str, *, client: Any = None) -> dict[str, Any]:
        return {"model": tag, "parsed_objects": 0}

    monkeypatch.setattr(gen, "probe_local", _fake_probe)
    monkeypatch.setenv("GOLDEN_GEN_MODEL_B", "qwen3:30b-a3b")
    out, rej = tmp_path / "c.jsonl", tmp_path / "r.jsonl"
    code = gen.main(["--seat", "B", "--probe", "--out", str(out), "--rejects", str(rej)])
    assert code == 1 and not out.exists() and not rej.exists()
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith("PROBE ")]
    assert len(line) == 1 and json.loads(line[0][6:])["model"] == "qwen3:30b-a3b"
