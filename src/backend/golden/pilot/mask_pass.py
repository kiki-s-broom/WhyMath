"""마스킹 통과 검사(S80 할 일 ② · Kiki 머신에서 돈다) — 세 묶음을 필터에 넣고 건수만 낸다.

묶음:
- ⓐ 사람 출처(본인·성인) — 로컬 골든 DB의 `golden.turns.student_text` 전부(`--human-db`) 그리고/또는
  사람이 쓴 기록 폴더의 `*.jsonl`(`--human-dir` · 반복 · ⓑ와 같은 읽기 규칙)
- ⓑ 1~3단계 AI 대체 로그 — 시뮬레이터 결과 폴더의 `*.jsonl` 전부(`--ai-dir`, 여러 번 줄 수 있다).
  줄마다 JSON을 끝까지 내려가 `student`·`student_text` 키의 글을 모은다
- ⓒ 합성 개인정보 주입 세트 — 저장소 `tests/golden/pilot/fixtures/pii_injection.json`(자동 판정)

**원문은 저장소에 두지 않는다**: 마스킹 전후 쌍은 `--pairs-dir`(저장소 **밖** 폴더 — 안이면
거부)에만 `pairs.jsonl`로 쓰고, 화면·요약 파일에는 **건수만** 낸다. 사람이 그 쌍 파일을 열어
누락 0건을 확인한다.

**검토 후보**: 필터가 아무것도 가리지 않았는데 개인정보처럼 보이는 글(`@`·숫자 7자리 이상·
"학교"·"님" 등)의 수. 사람이 쌍 파일에서 `"review": true` 줄만 먼저 보면 된다.

종료 코드: 0 = ⓒ 누락 0 · 검토 후보 0 · 1 = ⓒ 누락 또는 검토 후보 있음(사람 확인 필요) ·
2 = 입력 오류(묶음이 비었다 — 0건 스캔은 통과가 아니다).

명령줄(저장소의 src/backend 폴더에서):
`python -m golden.pilot.mask_pass --human-db <DB 주소> --ai-dir <폴더> --pairs-dir <저장소 밖 폴더>`
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from golden import store
from golden.pilot import mask

REPO_ROOT = Path(__file__).resolve().parents[4]
INJECTION = REPO_ROOT / "tests" / "golden" / "pilot" / "fixtures" / "pii_injection.json"
STUDENT_KEYS = frozenset({"student", "student_text"})

# 가린 것이 없는데 개인정보처럼 보이는 글 — 사람이 먼저 볼 줄(필터 규칙이 아니라 검토 순서다)
_REVIEW = re.compile(
    r"@|＠|골뱅이|\d[\d\-.\s]{6,}\d|학교|[가-힣]님|[가-힣](?:중|고|초)\s?[1-6]\s?학년|전화|번호|주민"
)


def _walk(value: object) -> Iterator[str]:
    """JSON 값 안의 학생 글(`student`·`student_text` 키의 문자열)을 전부 꺼낸다."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in STUDENT_KEYS and isinstance(inner, str):
                yield inner
            else:
                yield from _walk(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _walk(inner)


def ai_texts(dirs: Iterable[Path]) -> list[str]:
    """시뮬레이터 결과 폴더들의 `*.jsonl`에서 학생 글을 모은다(읽지 못한 줄은 오류로 멈춘다)."""
    texts: list[str] = []
    for root in dirs:
        for path in sorted(root.rglob("*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    texts.extend(_walk(json.loads(line)))
    return texts


async def human_texts(db_url: str) -> list[str]:
    """로컬 골든 DB의 학생 글 전부(`golden.turns.student_text`)."""
    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(select(store.turns.c.student_text))
            return [str(row[0]) for row in rows]
    finally:
        await engine.dispose()


def summarize(bundle: str, texts: list[str], pairs: list[dict[str, object]]) -> dict[str, object]:
    """묶음 하나 → 건수 요약(총 N · 마스킹 M · 종류별 · 검토 후보). 쌍은 `pairs`에 덧붙인다."""
    kinds: Counter[str] = Counter()
    masked = review = 0
    for text in texts:
        after, found = mask.mask_with_kinds(text)
        kinds.update(found)
        is_review = not found and bool(_REVIEW.search(text))
        masked += bool(found)
        review += is_review
        pairs.append(
            {
                "bundle": bundle,
                "masked": bool(found),
                "review": is_review,
                "before": text,
                "after": after,
            }
        )
    return {
        "bundle": bundle,
        "total": len(texts),
        "masked": masked,
        "kinds": dict(sorted(kinds.items())),
        "review_candidates": review,
    }


def synthetic_summary() -> dict[str, object]:
    """ⓒ 합성 주입 세트 — 주입 값이 남았거나 `[가림]`이 없으면 누락으로 센다(자동 판정)."""
    data = json.loads(INJECTION.read_text(encoding="utf-8"))
    items: list[dict[str, str]] = data["positive"]
    misses = 0
    by_kind: Counter[str] = Counter()
    for item in items:
        after = mask.mask(item["text"])
        by_kind[item["kind"]] += 1
        misses += item["must_hide"] in after or mask.MASK not in after
    return {
        "bundle": "합성주입",
        "total": len(items),
        "masked": len(items) - misses,
        "misses": misses,
        "per_kind": dict(sorted(by_kind.items())),
    }


def _inside_repo(path: Path) -> bool:
    resolved = path.resolve()
    return resolved == REPO_ROOT or REPO_ROOT in resolved.parents


def main(argv: list[str]) -> int:
    """명령줄 진입점 — 종료 코드는 모듈 설명 참고."""
    parser = argparse.ArgumentParser(prog="python -m golden.pilot.mask_pass")
    parser.add_argument("--human-db", help="ⓐ 사람 출처 로그가 든 로컬 골든 DB 주소(asyncpg)")
    parser.add_argument(
        "--human-dir", action="append", default=[], help="ⓐ 사람 출처 jsonl 폴더(반복)"
    )
    parser.add_argument("--ai-dir", action="append", default=[], help="ⓑ AI 대체 로그 폴더(반복)")
    parser.add_argument("--pairs-dir", required=True, help="전후 쌍을 쓸 저장소 밖 폴더")
    args = parser.parse_args(argv)

    pairs_dir = Path(args.pairs_dir)
    if _inside_repo(pairs_dir):
        print("거부: --pairs-dir가 저장소 안이다(원문을 저장소에 두지 않는다)", file=sys.stderr)
        return 2
    if not (args.human_db or args.human_dir) or not args.ai_dir:
        print(
            "거부: 사람 출처(--human-db 또는 --human-dir)와 --ai-dir가 다 있어야 한다",
            file=sys.stderr,
        )
        return 2
    dirs = [Path(d) for d in args.ai_dir]
    human_dirs = [Path(d) for d in args.human_dir]
    missing = [str(d) for d in [*dirs, *human_dirs] if not d.is_dir()]
    if missing:
        print(f"거부: 폴더가 없다: {missing}", file=sys.stderr)
        return 2

    human = asyncio.run(human_texts(args.human_db)) if args.human_db else []
    human += ai_texts(human_dirs)
    ai = ai_texts(dirs)
    if not human or not ai:
        # 0건 스캔은 통과가 아니다 — 어느 묶음이 비었는지만 말한다
        print(f"거부: 빈 묶음 — 사람 출처 {len(human)}건 · AI 대체 {len(ai)}건", file=sys.stderr)
        return 2

    pairs: list[dict[str, object]] = []
    result = {
        "human": summarize("사람출처", human, pairs),
        "ai": summarize("AI대체", ai, pairs),
        "synthetic": synthetic_summary(),
    }
    pairs_dir.mkdir(parents=True, exist_ok=True)
    with (pairs_dir / "pairs.jsonl").open("w", encoding="utf-8") as handle:
        for pair in pairs:
            handle.write(json.dumps(pair, ensure_ascii=False) + "\n")
    summary = json.dumps(result, ensure_ascii=False, indent=2)
    (pairs_dir / "summary.json").write_text(summary + "\n", encoding="utf-8")
    print(summary)
    synthetic_misses = int(str(result["synthetic"]["misses"]))
    reviews = sum(int(str(result[k]["review_candidates"])) for k in ("human", "ai"))
    return 0 if synthetic_misses == 0 and reviews == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
