"""AI 운영 보조(S82) — 어제 끊긴 세션의 마지막 튜터 발화(마스킹)를 **로컬 Ollama**로 분류해
세 줄을 만든다.

세 줄(리포트 끝에 붙는다 · 게이트가 아니라 보조):
1. 끊김 유형 1위(그 유형 건수 / 분류한 발화 수 · 모델 이름)
2. 예시 세션 ID 2개(1위 유형에서 앞의 둘)
3. 입력 규모(답을 내지 않은 세션 수 · 그중 튜터 발화가 있어 분류한 수 · 마스킹)

분류는 LLM이 발화마다 고정 목록(`DROP_TYPES`)에서 하나를 고르고, **1위 셈은 코드가 한다**
(자유 서술을 세지 않는다 — 같은 유형이 다른 말로 나와 셈이 흩어지지 않게). 목록 밖 답은 "기타".

LLM은 로컬 Ollama뿐이다(공통 규칙 8 · 클라우드 모델 금지). 라우터 결정이 LOCAL이 아니면 부르기 전에
멈춘다. `GOLDEN_FAKE_LLM=1`이면 네트워크를 쓰지 않는 가짜 분류기(발화 해시로 유형 결정)를 쓴다.
분류기는 함수 인자로 바꿔 끼울 수 있다(테스트 주입).

VM에는 Ollama가 없다 — Kiki 머신이 VM에서 마스킹된 발화 JSON(`daily_report dropoffs`)을 읽기 전용
SSH로 받아 `python -m golden.pilot.ops.ai_assist --in … --out …`으로 돌리고, 결과 JSON만 VM에
올린다(런북 `golden/reports_phase4/S82/런북.md`). 입력 JSON에는 마스킹된 튜터 발화와 세션 ID뿐이다.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 끊김 유형(튜터가 마지막에 한 말의 성격 기준 · 고정 목록 — 바꾸면 주간 비교가 끊긴다)
DROP_TYPES: tuple[str, ...] = (
    "개념·뜻을 되묻는 질문 뒤",
    "식 세우기·풀이 방향 안내 뒤",
    "계산 다시 해 보기 요청 뒤",
    "답 쓰는 형식 안내 뒤",
    "격려·쉬운 단계로 나눈 뒤",
    "기타",
)
OTHER = DROP_TYPES[-1]
MAX_ITEMS = 20  # 분류에 넣는 발화 상한(지시서)
MODEL_ENV = "PILOT_OPS_OLLAMA_MODEL"
DEFAULT_MODEL = "qwen2.5:7b"  # 로컬 GENERAL 좌석(CLAUDE.md 스택 표) — Kiki 머신에 받아 둔 모델
FAKE_ENV = "GOLDEN_FAKE_LLM"
LLM_TIMEOUT_S = 180.0
NUM_PREDICT = 512

# 분류기: 발화 목록 → 같은 길이의 유형 목록
Classifier = Callable[[Sequence[str]], Awaitable[list[str]]]

_SYSTEM = (
    "너는 수학 학습 앱의 운영 로그를 분류하는 도우미다. 학생 개인을 판단하지 않는다. "
    "각 문장은 학생이 더 답하지 않고 떠나기 직전에 튜터가 한 마지막 말이다"
    "(개인정보는 [가림]으로 가렸다). "
    "문장마다 아래 유형 중 정확히 하나를 고른다.\n유형: " + " | ".join(DROP_TYPES) + "\n"
    'JSON 한 줄로만 답한다: {"labels": ["유형", ...]} — 문장 수와 같은 길이, 순서 그대로.'
)


@dataclass(frozen=True)
class DropItem:
    """끊긴 세션 1개 — 세션 ID와 마지막 튜터 발화(마스킹된 글)."""

    session_id: str
    text: str


@dataclass(frozen=True)
class DropInput:
    """분류 입력 묶음(VM이 만든다 · JSON으로 오간다)."""

    day: str  # 'YYYY-MM-DD'(서울 날짜)
    unfinished: int  # 어제 답을 내지 않은 세션 수(튜터 발화가 없는 것 포함)
    items: tuple[DropItem, ...]  # 그중 튜터 발화가 있는 것(최대 20 · 마스킹)

    def to_json(self) -> dict[str, Any]:
        """JSON 모양."""
        return {
            "day": self.day,
            "unfinished": self.unfinished,
            "items": [{"session_id": i.session_id, "text": i.text} for i in self.items],
        }

    @staticmethod
    def from_json(data: dict[str, Any]) -> DropInput:
        """JSON 모양 → 묶음(모양이 틀리면 KeyError·TypeError)."""
        return DropInput(
            day=str(data["day"]),
            unfinished=int(data["unfinished"]),
            items=tuple(DropItem(str(i["session_id"]), str(i["text"])) for i in data["items"]),
        )


def fake_mode() -> bool:
    """`GOLDEN_FAKE_LLM=1`이면 가짜 분류기(네트워크 0)."""
    return os.environ.get(FAKE_ENV) == "1"


async def fake_classifier(texts: Sequence[str]) -> list[str]:
    """가짜 분류기 — 발화 sha256 첫 바이트로 유형을 고른다(결정론 · 네트워크 0)."""
    out: list[str] = []
    for text in texts:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        out.append(DROP_TYPES[digest[0] % len(DROP_TYPES)])
    return out


def build_prompt(texts: Sequence[str]) -> str:
    """사용자 프롬프트 — 번호 붙인 발화 목록."""
    lines = [f"{n}. {text.replace(chr(10), ' ')}" for n, text in enumerate(texts, start=1)]
    return f"문장 {len(texts)}개:\n" + "\n".join(lines)


_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def parse_labels(raw: str, expected: int) -> list[str]:
    """LLM 답 → 유형 목록. JSON이 없거나 길이가 다르면 ValueError(조용히 채우지 않는다).

    목록 밖 유형(오타·새 낱말)은 "기타"로 센다 — 그 수는 1위 줄의 분모에 그대로 들어간다.
    """
    match = _JSON_OBJECT.search(raw)
    if match is None:
        raise ValueError("분류 답에 JSON이 없다")
    labels = json.loads(match.group(0)).get("labels")
    if not isinstance(labels, list) or len(labels) != expected:
        raise ValueError(f"분류 답의 labels 길이가 {expected}가 아니다")
    return [str(label) if str(label) in DROP_TYPES else OTHER for label in labels]


def ollama_classifier(model: str) -> Classifier:
    """로컬 Ollama 분류기 — 라우터 결정이 LOCAL이 아니면 만들지 않는다(클라우드 금지)."""
    from golden.sim.ollama_client import FixedModelOllamaProvider
    from whymath_backend.l3.models import RoutingRequest
    from whymath_backend.l3.router import Router
    from whymath_backend.schema.enums import LicenseType

    decision = Router().route(
        RoutingRequest(
            task_type="match",
            difficulty="easy",
            requires_reasoning=False,
            student_subscription="free",
            budget_krw=0.0,  # 예산 0 = LOCAL 강제(03a §E.2)
            data_licenses=(LicenseType.WHYMATH_GENERATED,),
        )
    )
    tier = str(getattr(decision.cost_tier, "value", decision.cost_tier))
    if tier != "local":
        raise RuntimeError(f"라우터가 운영 보조 분류를 {tier}로 결정했다 — 로컬만 허용")
    provider = FixedModelOllamaProvider(model, timeout=LLM_TIMEOUT_S, num_predict=NUM_PREDICT)

    async def classify(texts: Sequence[str]) -> list[str]:
        import httpx
        from ollama import ResponseError

        try:
            result = await provider.generate(build_prompt(texts), _SYSTEM, decision, seed=0)
        except (httpx.HTTPError, ResponseError) as exc:
            # 접속 거부·타임아웃·모델 없음 — 타입명만 올린다(발화는 싣지 않는다)
            raise RuntimeError(f"로컬 Ollama 호출 실패: {type(exc).__name__}") from exc
        return parse_labels(result.text, len(texts))

    return classify


def default_classifier() -> tuple[Classifier, str]:
    """(분류기, 모델 이름) — 가짜 모드면 가짜, 아니면 로컬 Ollama(`PILOT_OPS_OLLAMA_MODEL`)."""
    if fake_mode():
        return fake_classifier, "fake"
    model = os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL
    return ollama_classifier(model), model


async def three_lines(
    data: DropInput, classifier: Classifier | None = None, model: str | None = None
) -> list[str]:
    """세 줄을 만든다. 발화가 0개면 LLM을 부르지 않는다."""
    if classifier is None:
        classifier, model = default_classifier()
    items = list(data.items)[:MAX_ITEMS]
    scale = (
        f"입력: {data.day} 답을 내지 않은 세션 {data.unfinished}개 중 튜터 발화가 있는 "
        f"{len(items)}개(최대 {MAX_ITEMS} · 마스킹) · 게이트 아님"
    )
    if not items:
        return ["끊김 유형 1위: 없음(분류할 튜터 발화 0개)", "예시 세션: 없음", scale]
    labels = await classifier([i.text for i in items])
    if len(labels) != len(items):
        raise ValueError(f"분류기가 {len(items)}개 대신 {len(labels)}개를 돌려줬다")
    counts = Counter(labels)
    # 1위 동률이면 DROP_TYPES 순서가 앞인 것(결정론)
    top = min(counts, key=lambda label: (-counts[label], DROP_TYPES.index(label)))
    examples = [item.session_id for item, label in zip(items, labels, strict=True) if label == top]
    return [
        f"끊김 유형 1위: {top} ({counts[top]}/{len(items)}개 · 로컬 Ollama {model})",
        "예시 세션: " + ", ".join(examples[:2]),
        scale,
    ]


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄(Kiki 머신) — 입력 JSON(마스킹 발화) → 세 줄 JSON. DB를 쓰지 않는다."""
    parser = argparse.ArgumentParser(description="AI 운영 보조 세 줄(로컬 Ollama)")
    parser.add_argument("--in", dest="src", type=Path, required=True, help="dropoffs JSON")
    parser.add_argument("--out", type=Path, required=True, help="세 줄 JSON을 쓸 곳")
    args = parser.parse_args(argv)
    data = DropInput.from_json(json.loads(args.src.read_text(encoding="utf-8-sig")))
    lines = asyncio.run(three_lines(data))
    args.out.write_text(
        json.dumps({"day": data.day, "lines": lines}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    # 세 줄에는 유형·세션 ID·건수뿐이라 화면에 내도 된다(발화 원문 없음)
    print(json.dumps({"day": data.day, "lines": lines}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
