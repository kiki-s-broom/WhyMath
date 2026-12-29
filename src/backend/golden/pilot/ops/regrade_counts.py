"""S87 — 하루치 기록을 지금 채점기로 다시 매겨 **건수만** 센다(학생 글·정답은 출력하지 않는다).

쓰는 법(`src/backend`에서): python -m golden.pilot.ops.regrade_counts <sessions.jsonl>
출력: 단원 × 페르소나마다 「서버가 오답으로 끝낸 문항 수」와 그중 「지금 채점기로는 맞는 입력이
하나라도 있던 문항 수」. 뒤의 수가 되묻는 말꼬리 때문에 오답이 된 문항의 최대치다.
종료 코드: 0 = 셈 · 2 = 읽을 문항이 없거나 파일 모양이 다름(0건을 통과로 보이지 않게).
"""

from __future__ import annotations

import json
import logging
import sys
from collections import Counter
from pathlib import Path

from golden.core import grade
from golden.core.contract import read_problems
from golden.core.loader import load_all


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("사용법: python -m golden.pilot.ops.regrade_counts <sessions.jsonl>")
        return 2
    logging.disable(logging.CRITICAL)
    print(f"GRADER={Path(grade.__file__).resolve()}")
    print(f"HAS_S87_RULE={hasattr(grade, '_without_confirm_tail')}")
    bank = {
        str(p["id"]): (spec, p) for spec in load_all().values() for p in read_problems(spec.root)
    }
    wrong: Counter[tuple[str, str]] = Counter()
    flipped: Counter[tuple[str, str]] = Counter()
    graded = broken = 0
    try:
        rows = [json.loads(x) for x in Path(argv[0]).read_text(encoding="utf-8").splitlines() if x]
        for row in rows:
            turns = row["turns"]
            if not turns or turns[-1]["kind"] != "graded":
                continue
            graded += 1
            spec, problem = bank[str(row["problem_id"])]
            now = [grade.is_correct(spec, problem, str(t["student"])) for t in turns]
            if turns[-1]["correct"]:
                broken += not now[-1]  # 맞았던 것이 틀리게 바뀌면 안 된다
                continue
            key = (spec.unit_id, str(row["persona"]))
            wrong[key] += 1
            flipped[key] += any(now)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"REGRADE_REFUSED=True {type(exc).__name__}")  # 원문이 섞일 수 있어 종류만 낸다
        return 2
    for unit, persona in sorted(wrong):
        print(
            f"unit={unit} persona={persona} wrong={wrong[unit, persona]} "
            f"now_right={flipped[unit, persona]}"
        )
    print(
        f"REGRADE graded={graded} wrong={sum(wrong.values())} "
        f"now_right={sum(flipped.values())} right_to_wrong={broken}"
    )
    return 0 if graded else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
