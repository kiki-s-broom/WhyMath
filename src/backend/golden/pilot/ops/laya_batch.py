"""Laya 의도 섀도 야간 배치(S82 · S80이 넘긴 일).

Kiki 머신에서 건마다 `intent_shadow.observe`를 부른다.

VM에서는 Laya를 끈다(laya-serve는 Kiki 머신 내부망). 그래서 Kiki 머신이 VM에서 그날 튜터 되묻기 턴의
학생 글을 가져와(`daily_report utterances` · 읽기 전용 키 · **VM에서 이미 마스킹한 글**)
이 CLI로 돌린다.
레코드 모양은 실시간 섀도와 같다(`IntentShadowRecord` — 원문·ID 없음 · 시 단위 시각).

마스킹한 글을 넣는 이유와 읽는 법: 원문은 VM 밖으로 나가지 않는다(공통 규칙 8). 그러므로 이 배치의
`rule_pii_kinds`는 늘 비고(규칙이 이미 가렸다), Laya의 `pii_prob`는
**규칙 마스킹 뒤에도 남은 개인정보** — S105의 "규칙이 놓친 것을 Laya가 잡은 건수"가
정확히 그 잔여다.

Laya 설정은 실시간 섀도와 같은 환경변수(`PILOT_LAYA_SHADOW_URL`·`_API_KEY`·`_TIMEOUT_S`).
- 둘 중 하나라도 없으면 Laya 호출 없이 규칙 레코드(`off`) · 내부망 URL이 아니면 `refused`(호출 0회).
- `GOLDEN_FAKE_LLM=1`이면 네트워크를 쓰지 않는다 — 규칙 레코드(`off`)만 남긴다.
- 건마다 차례로 기다린다(동시 호출 1 · Kiki 머신의 다른 일과 겹치지 않게).

출력: `<--out-dir>/laya_<날짜>.jsonl`(레코드 JSON 한 줄씩 · 같은 날을 다시 돌리면 덮어쓴다) +
표준 출력에 `laya_status`별 건수 JSON 한 줄.
출력 폴더는 저장소 밖(기본 `~/whymath-pilot-assist/laya`).
실행: `python -m golden.pilot.ops.laya_batch --in utt.json [--out-dir 폴더]`
종료 코드: 0 = 끝까지 돌았다(Laya 실패도 레코드로 남는다) · 2 = 입력 모양 오류.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from golden.pilot import intent_shadow

FAKE_ENV = "GOLDEN_FAKE_LLM"
DEFAULT_OUT_DIR = Path.home() / "whymath-pilot-assist" / "laya"
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class _Collect(logging.Handler):
    """레코드 로거의 JSON 한 줄을 모은다(이 실행 동안만 붙인다)."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


def read_input(data: Any) -> tuple[str, list[str]]:
    """입력 JSON → (날짜, 글 목록). 모양이 틀리면 ValueError."""
    if not isinstance(data, dict) or not _DAY.match(str(data.get("day", ""))):
        raise ValueError("입력에 day(YYYY-MM-DD)가 없다")
    items = data.get("items")
    if not isinstance(items, list) or not all(
        isinstance(i, dict) and isinstance(i.get("text"), str) for i in items
    ):
        raise ValueError("입력 items는 {text} 목록이어야 한다")
    return str(data["day"]), [str(i["text"]) for i in items]


def _laya_target() -> tuple[str | None, str | None, str]:
    """(내부망 URL 또는 None, 키 또는 None, 상태) — 상태: on · off · refused."""
    if os.environ.get(FAKE_ENV) == "1":
        return None, None, "off"
    raw_url = os.environ.get(intent_shadow.ENV_URL, "").strip()
    api_key = os.environ.get(intent_shadow.ENV_KEY, "").strip()
    if not raw_url or not api_key:
        return None, None, "off"
    url = intent_shadow.internal_url(raw_url)
    if url is None:
        return None, None, "refused"
    return url, api_key, "on"


async def run(texts: Sequence[str]) -> list[str]:
    """글마다 레코드 1건 — 레코드 JSON 줄 목록(원문 없음)."""
    collect = _Collect()
    rec_logger = intent_shadow.record_logger
    old_level = rec_logger.level
    rec_logger.addHandler(collect)
    rec_logger.setLevel(logging.INFO)
    try:
        url, api_key, state = _laya_target()
        timeout_s = intent_shadow._timeout_s()
        for text in texts:
            if not text.strip():
                continue  # 실시간 섀도와 같다 — 빈 글은 레코드 없음
            if state == "on" and url is not None and api_key is not None:
                await intent_shadow.observe(text, url=url, api_key=api_key, timeout_s=timeout_s)
                continue
            base = intent_shadow._rule_record(text)
            if state == "refused":
                base = base.model_copy(
                    update={
                        "laya_status": "refused",
                        "failure": intent_shadow.EXTERNAL_URL_REFUSED,
                    }
                )
            intent_shadow._emit(base)
    finally:
        rec_logger.removeHandler(collect)
        rec_logger.setLevel(old_level)
    return collect.lines


def summary(day: str, lines: Sequence[str]) -> dict[str, Any]:
    """`laya_status`별 건수(+ Laya가 답한 건 중 pii_prob ≥ 0.5 건수 · 참고값)."""
    records = [json.loads(line) for line in lines]
    by_status = Counter(str(r["laya_status"]) for r in records)
    residual = sum(1 for r in records if (r.get("pii_prob") or 0.0) >= 0.5)
    return {
        "day": day,
        "records": len(records),
        "by_status": dict(sorted(by_status.items())),
        "pii_prob_ge_0_5": residual,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄(Kiki 머신) — 마스킹 학생 글 JSON → 섀도 레코드 파일 + 상태별 건수."""
    parser = argparse.ArgumentParser(description="Laya 의도 섀도 야간 배치(S82)")
    parser.add_argument("--in", dest="src", type=Path, required=True, help="utterances JSON")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)
    try:
        day, texts = read_input(json.loads(args.src.read_text(encoding="utf-8-sig")))
    except ValueError as exc:
        print(f"LAYA_INPUT_ERROR {type(exc).__name__}", file=sys.stderr)
        return 2
    lines = asyncio.run(run(texts))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out = args.out_dir / f"laya_{day}.jsonl"
    out.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    print(json.dumps(summary(day, lines), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
