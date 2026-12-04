"""문항 파이프라인 한 명령 — 생성(좌석 A·B) → 검증 4단을 순서대로 부른다(S57 · 인용 F-Q2).

    python -m golden.content.pipeline --spec golden/content/spec_linear_ineq.yaml [--out-dir <폴더>]

[무엇을 하나]
- 기존 CLI 두 개(`golden.content.generate`·`golden.content.verify`)의 `main`을 **그 인자 그대로**
  순서대로 부르는 얇은 진입점이다. 생성·검증의 규칙은 한 글자도 여기 없다(두 모듈이 정본).
- 산출물은 단원별 폴더(기본 `golden/content/<스펙 unit>/`)에 모은다 — 2단계가 `golden/content/`
  최상위에 남긴 `candidates.jsonl`·`verify_report.json`·`review_queue.md`를 덮어쓰지 않는다.
  폴더 안: `candidates.jsonl` · `generate_rejects.jsonl` · `gen_summary_A.json` ·
  `gen_summary_B.json` · `verify_report.json` · `review_queue.md` · `review_log.jsonl`.

[지키는 것]
- 출력 폴더에 `candidates.jsonl`이 이미 있으면 아무것도 하지 않고 멈춘다(exit 2). 지우지 않는다
  — 다시 돌리려면 새 `--out-dir`를 준다(지우기는 사람의 일 · `golden/AUTONOMY.md` 2절).
- 좌석 하나가 후보를 0개 내도(생성 exit 1) 다른 좌석의 후보로 검증은 돈다 — 대신 마지막 종료 코드가
  0이 아니고 요약 줄에 좌석별 종료 코드가 남는다(조용히 성공으로 끝내지 않는다).
- 후보가 하나도 없으면 검증을 부르지 않고 exit 1.
- `GOLDEN_FAKE_LLM=1`이면 생성기·검토기 모두 고정 대본이다(시험용 — 문항 후보가 아니다).

종료 코드: 0 = 생성 두 좌석·검증 모두 0 · 1 = 어느 단계든 실패 · 2 = 거부(이미 있음·검증 거부).
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from golden.content import generate as gen
from golden.content import verify as ver
from golden.content.spec import REPO_ROOT, load_spec

# 생성 좌석 순서(MODELS.md 생성 A·B)
SEATS: tuple[str, ...] = ("A", "B")
# 좌석당 후보 수 기본값(2단계와 같은 45 — 두 좌석 합 90)
DEFAULT_N_PER_SEAT = 45


def resolve_path(path: Path) -> Path:
    """부른 폴더 기준으로 없으면 저장소 뿌리 기준으로 찾는다(`src/backend`에서 불러도 된다)."""
    if path.is_absolute() or path.exists():
        return path
    rooted = REPO_ROOT / path
    return rooted if rooted.exists() else path


def default_out_dir(unit: str) -> Path:
    """단원별 산출물 폴더 — `golden/content/<unit>/`."""
    return REPO_ROOT / "golden" / "content" / unit


def main(argv: Sequence[str] | None = None) -> int:
    """생성 A → 생성 B → 검증. 끝에 PIPELINE_DONE 한 줄(좌석별 종료 코드 · 검증 종료 코드)."""
    parser = argparse.ArgumentParser(description="문항 파이프라인 한 명령(S57) — 생성 + 검증 4단")
    parser.add_argument("--spec", type=Path, required=True, help="스펙 yaml(저장소 뿌리 기준 가능)")
    parser.add_argument("--out-dir", type=Path, default=None, help="산출물 폴더(기본 단원 폴더)")
    parser.add_argument("--n", type=int, default=DEFAULT_N_PER_SEAT, help="좌석당 후보 수")
    parser.add_argument("--stop-after", choices=("v3", "v4"), default="v4")
    parser.add_argument("--no-bank", action="store_true", help="대조군 유사도 검사를 건너뛴다")
    parser.add_argument(
        "--round",
        type=int,
        default=1,
        help="회차 — 2 이상이면 후보 ID가 R<회차>A-·R<회차>B-(S58 재실행 · 스펙·프롬프트는 그대로)",
    )
    args = parser.parse_args(argv)
    if args.round < 1:
        parser.error(f"--round는 1 이상이다(받은 값 {args.round})")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    spec_path = resolve_path(args.spec)
    spec = load_spec(spec_path)  # 스펙 모양이 틀리면 여기서 멈춘다(아무것도 쓰지 않는다)
    out_dir: Path = default_out_dir(spec.unit) if args.out_dir is None else args.out_dir
    cand_path = out_dir / "candidates.jsonl"
    if cand_path.exists():
        print(f"PIPELINE_REFUSED 후보 파일이 이미 있다(덮어쓰지 않음 · 새 --out-dir): {cand_path}")
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    rej_path = out_dir / "generate_rejects.jsonl"
    print(
        f"PIPELINE_START spec={spec_path} unit={spec.unit} answer_type={spec.answer_type} "
        f"spec_hash={spec.hash} out_dir={out_dir} n_per_seat={args.n} round={args.round}"
    )

    gen_codes: dict[str, int] = {}
    for seat in SEATS:
        gen_codes[seat] = gen.main(
            [
                "--spec",
                str(spec_path),
                "--seat",
                seat,
                "--n",
                str(args.n),
                "--out",
                str(cand_path),
                "--rejects",
                str(rej_path),
                "--summary",
                str(out_dir / f"gen_summary_{seat}.json"),
                "--round",
                str(args.round),
            ]
        )
    written = (
        sum(1 for line in cand_path.read_text(encoding="utf-8").splitlines() if line.strip())
        if cand_path.exists()
        else 0
    )
    codes = " ".join(f"gen_{s}={c}" for s, c in gen_codes.items())
    if written == 0:
        print(f"PIPELINE_DONE {codes} candidates=0 verify=skipped exit=1")
        return 1

    verify_argv = [
        "--candidates",
        str(cand_path),
        "--spec",
        str(spec_path),
        "--out-dir",
        str(out_dir),
        "--stop-after",
        args.stop_after,
    ]
    if args.no_bank:
        verify_argv.append("--no-bank")
    verify_code = ver.main(verify_argv)
    exit_code = verify_code if verify_code != 0 else (1 if any(gen_codes.values()) else 0)
    print(f"PIPELINE_DONE {codes} candidates={written} verify={verify_code} exit={exit_code}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
