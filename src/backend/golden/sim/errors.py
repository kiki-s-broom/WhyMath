"""오개념 주입기 보고 표(S17 · S27 · S43 · S59) — core 주입기(`golden.core.sim.errors`)로 만든다.

S68(옛 분기 삭제): 옛 주입기 본체(단원마다 딕셔너리 하나와 그것을 고르는 단원 비교 `if` ·
장부 B5)를 지웠다. 틀린 답은 이제 단원 폴더의 `error_rules.yaml`(데이터)과 core 연산 모음만
만든다.
core가 옛 주입기와 전건 같다는 것은 `tests/golden/test_core_errors.py`가 S68 직전 옛 출력 스냅숏
(`tests/golden/characterization/injector_legacy.json`)으로 본다.

이 모듈에 남은 것 — core에 같은 역할이 없는 **보고 표 쓰기**뿐이다(`golden/LATER.md` S68 줄):
- `--csv`: 30문항 × 입력 전부 표(S17 `golden/reports_phase1/S17/injection_table.csv` — 열에
  S16 분류기 `classify_error`의 재분류가 있다. core에는 이 표가 없다).
- `--answers-json`: T2 매칭용 표 파일(`golden/data/misconception_answers_*.json` — 머리
  schema·made_by·count. core에는 행을 만드는 `answer_rows`만 있다).
표 내용(틀린 답·OP·오개념 ID)은 전부 core 주입기가 만든다. 단원으로 갈라지는 줄은 없다 — 단원은 폴더
이름으로 `UnitSpec`을 찾는 열쇠다.

실행(저장소의 src/backend 폴더에서):
    python -m golden.sim.errors --csv ../../golden/reports_phase1/S17/injection_table.csv
    python -m golden.sim.errors --answers-json <경로> --unit sys_eq
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from golden.core.contract import UnitSpec
from golden.core.sim import errors as core
from golden.eval.misconception import answers_path
from golden.problems import DEFAULT_UNIT, Problem, load_problems, unit_spec
from golden.sim.seed_extract import classify_error

TABLE_COLUMNS = ("입력", "오개념ID", "문항", "유형", "정답", "틀린답", "OP", "분류기재분류")


def injection_table(spec: UnitSpec, problems: list[Problem]) -> list[dict[str, str]]:
    """문항 × 입력 전부(그 단원 규칙 표의 행 ID · 파일 순서)의 주입 결과. 맞지 않는 조합은 빈칸이다.

    `오개념ID`는 그 행이 오개념 ID를 남기는 행일 때만 채운다(OP 코드 행은 빈칸 · 옛 표 그대로).
    `분류기재분류`는 S16 분류기(`classify_error`)가 그 틀린 답을 어느 OP로 보는지다 — 주입한 OP와
    다르면 두 표의 규칙 순서가 다른 곳이다(S20 보정이 참고한다). 판정 기준이 아니다.
    """
    table = core.rules(spec)
    rows: list[dict[str, str]] = []
    for problem in problems:
        kind = core.problem_type(problem)
        for item in core.inputs_for(spec):
            result = core.inject(spec, problem, item)
            rows.append(
                {
                    "입력": item,
                    "오개념ID": item if table[item].records_misconception else "",
                    "문항": problem["id"],
                    "유형": kind,
                    "정답": problem["answer"],
                    "틀린답": result.text if result else "",
                    "OP": result.op_code if result else "",
                    "분류기재분류": (classify_error(problem, result.text) or "") if result else "",
                }
            )
    return rows


def write_table(path: Path, spec: UnitSpec, problems: list[Problem]) -> list[dict[str, str]]:
    """주입 표를 CSV(UTF-8, BOM 없음, 줄바꿈 LF)로 쓴다."""
    rows = injection_table(spec, problems)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TABLE_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return rows


# 매칭용 표 파일의 출처 줄(단원 → made_by 문자열 · 데이터) — 커밋본 머리 글 그대로(테스트가 대조)
ANSWERS_MADE_BY: dict[str, str] = {
    "linear_fn": "python -m golden.sim.errors --answers-json (S27)",
    "sys_eq": "python -m golden.sim.errors --answers-json --unit sys_eq (S43)",
    "linear_ineq": "python -m golden.sim.errors --answers-json --unit linear_ineq (S59)",
}


def misconception_answers_document(unit: str = DEFAULT_UNIT) -> str:
    """매칭용 표 파일의 글 전체(UTF-8 · 들여쓰기 2 · 끝 줄바꿈 1개) — 테스트가 커밋본과 대조한다.

    행은 core `answer_rows`(그 단원 폴더 문항 × 규칙 표 입력 중 오개념 ID가 붙은 틀린 답)다.
    schema는 매칭용 표 파일 이름에서 온다(S43 · B4).
    """
    spec = unit_spec(unit)
    rows = core.answer_rows(spec, list(load_problems(unit)))
    document = {
        "schema": f"golden.{answers_path(unit).stem}.v1",
        "made_by": ANSWERS_MADE_BY[unit],
        "count": len(rows),
        "answers": rows,
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    """표를 CSV로 쓰고 입력별 적용 가능 문항 수를 찍는다(또는 매칭용 표 JSON을 쓴다)."""
    parser = argparse.ArgumentParser(description="오개념 주입기 표(문항 × 입력 전부 · core 주입기)")
    parser.add_argument("--csv", type=Path, help="쓸 CSV 경로")
    parser.add_argument(
        "--answers-json", type=Path, help="S27 매칭용 오개념별 틀린 답 표(JSON)를 쓸 경로"
    )
    parser.add_argument(
        "--unit",
        default=DEFAULT_UNIT,
        help="단원 폴더 이름(기본 linear_fn · --csv·--answers-json 둘 다 이 단원)",
    )
    args = parser.parse_args(argv)
    if args.csv is None and args.answers_json is None:
        parser.error("--csv 또는 --answers-json 중 하나는 있어야 한다")
    if args.answers_json is not None:
        args.answers_json.parent.mkdir(parents=True, exist_ok=True)
        text = misconception_answers_document(args.unit)
        args.answers_json.write_text(text, encoding="utf-8")
        print(f"매칭용 표 {json.loads(text)['count']}행 · 파일 {args.answers_json}")
        if args.csv is None:
            return 0
    spec = unit_spec(args.unit)
    problems = load_problems(args.unit)
    rows = write_table(args.csv, spec, problems)
    for item in core.inputs_for(spec):
        hits = [row for row in rows if row["입력"] == item and row["틀린답"]]
        print(f"{item}\t적용 문항 {len(hits)}/{len(problems)}")
    print(f"행 {len(rows)} · 파일 {args.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
