"""S77 AI 판정자 — 불일치 후보를 「살림/탈락」으로 판정하고, Kiki의 지난 판정과 얼마나 맞는지 잰다.

실행(저장소 루트 기준 · OpenRouter 좌석 · 라우터 경유 `verify.cloud_review_call`):
  cd src/backend && python ../../tests/golden/pilot/adjudicate_s77.py measure
    (지난 판정 대조 · 2·3단계)
  cd src/backend && python ../../tests/golden/pilot/adjudicate_s77.py judge
    (S77 검토지 후보 판정)

- 판정자는 Kiki 라벨을 보지 않는다(프롬프트에 후보 칸만 들어간다 · 블라인드).
- 판정 결과는 호출마다 jsonl에 바로 쓴다(중간에 멈춰도 남는다 · 이미 있는 ID는 건너뜀).
- 입력은 생성 문항(학생 데이터 0)뿐이다.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src" / "backend"))

from golden.content.verify import Prompt, cloud_review_call  # noqa: E402

HERE = (
    ROOT / "golden" / "pilot" / "adjudicate"
)  # 기준·판정 결과 폴더(스크립트는 lint가 덮는 tests/golden/pilot에 둔다)
# 단원 → 답 유형별 식 칸
FORMULA = {
    "sys_eq": "equations",
    "linear_ineq": "inequality",
    "poly_muldiv": "expression",
    "counting_cases": "calculation",
    "rational_decimal": "calculation",
}
UNIT_KO = {
    "sys_eq": "연립일차방정식",
    "linear_ineq": "일차부등식",
    "poly_muldiv": "다항식의 곱셈과 나눗셈",
    "counting_cases": "경우의 수",
    "rational_decimal": "유리수와 순환소수",
}
# 지난 판정(2·3단계 · Kiki가 직접 고른 판정 글) — 단원 → 폴더
PAST = {
    u: ROOT / "golden" / "content" / u
    for u in ("sys_eq", "linear_ineq", "poly_muldiv", "counting_cases")
}
# S77 검토지 후보 — 단원 → 후보 폴더(일차부등식은 ID 재표기 사본)
NOW = {
    "rational_decimal": ROOT / "golden/pilot/content/rational_decimal",
    "counting_cases": ROOT / "golden/pilot/content/counting_cases",
    "linear_ineq": ROOT / "golden/pilot/content/linear_ineq/relabel_r4",
    "poly_muldiv": ROOT / "golden/pilot/content/poly_muldiv",
    "sys_eq": ROOT / "golden/pilot/content/sys_eq",
}
SHEETS = ROOT / "golden/reports_phase4/S77"

SYSTEM = (HERE / "rubric.md").read_text(encoding="utf-8")
_ID = re.compile(r"\b(?:R\d[AB]|[AB])-\d{3}\b")


def load(folder: Path) -> tuple[dict[str, dict], set[str]]:
    """후보 표와 불일치 ID 집합."""
    cands = {}
    for line in (folder / "candidates.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            c = json.loads(line)
            cands[c["cand_id"]] = c
    rep = json.loads((folder / "verify_report.json").read_text(encoding="utf-8"))["reviewed"]
    return cands, {k for k, v in rep.items() if v["bucket"] == "disagree"}


def kiki_saved(folder: Path) -> set[str]:
    """판정 글의 `살림:` 목록(다음 줄로 이어 적은 것 포함 · review.parse_decisions와 같은 읽기)."""
    saved: set[str] = set()
    current = None
    for raw in (folder / "review_decisions.txt").read_text(encoding="utf-8").splitlines():
        if raw.lstrip().startswith("#"):
            continue
        m = re.match(r"^\s*(살림|탈락|시작|종료)\s*:(.*)$", raw)
        if m:
            current, value = m.group(1), m.group(2)
        else:
            value = raw
        if current == "살림":
            saved |= set(_ID.findall(value))
    return saved


def user_prompt(unit: str, c: dict) -> str:
    """판정자에게 주는 후보 — Kiki 라벨·두 검토기 점수는 넣지 않는다."""
    item = {
        "단원": UNIT_KO[unit],
        "난이도(1 기본·2 표준·3 응용)": c.get("difficulty"),
        "본문": c.get("stem"),
        "상황문": c.get("situation") or "",
        "식": c.get(FORMULA[unit]),
        "정답": c.get("answer"),
        "힌트": c.get("hint1"),
    }
    return "다음 후보를 판정하라.\n" + json.dumps(item, ensure_ascii=False, indent=1)


def parse(text: str) -> dict:
    """응답 → {"save": bool, "confidence": "high|low", "reason": str}. 못 읽으면 ValueError."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("JSON 없음")
    d = json.loads(m.group(0))
    if not isinstance(d.get("save"), bool) or d.get("confidence") not in ("high", "low"):
        raise ValueError(f"칸 이상 {d}")
    reason = str(d.get("reason", ""))[:300]
    return {"save": d["save"], "confidence": d["confidence"], "reason": reason}


async def run(items: list[tuple[str, str, dict]], out: Path, conc: int = 6) -> None:
    """(unit, cid, cand) 목록을 판정해 out jsonl에 바로 쓴다. 이미 있는 (unit,cid)는 건너뜀."""
    done = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            if "save" in d:
                done.add((d["unit"], d["cand_id"]))
    call, model = cloud_review_call()
    sem = asyncio.Semaphore(conc)
    lock = asyncio.Lock()

    async def one(unit: str, cid: str, c: dict) -> None:
        async with sem:
            rec = {"unit": unit, "cand_id": cid, "model": model}
            for attempt in range(3):
                try:
                    r = await call(Prompt(system=SYSTEM, user=user_prompt(unit, c)))
                    rec |= parse(r.text) | {"served_model": r.served_model, "attempt": attempt + 1}
                    break
                except Exception as exc:  # noqa: BLE001 — 실패도 기록한다(타입명 포함)
                    rec["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            async with lock:
                with out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    await asyncio.gather(*(one(u, i, c) for u, i, c in items if (u, i) not in done))


def main() -> int:
    mode = sys.argv[1]
    items: list[tuple[str, str, dict]] = []
    if mode == "measure":
        for unit, folder in PAST.items():
            cands, dis = load(folder)
            items += [(unit, cid, cands[cid]) for cid in sorted(dis)]
        out = HERE / "measure_judgments.jsonl"
    elif mode == "judge":
        for unit, folder in NOW.items():
            cands, _ = load(folder)
            sheet = (SHEETS / f"검토지_{unit}.md").read_text(encoding="utf-8")
            ids = re.findall(r"^### (\S+)$", sheet, re.M)
            items += [(unit, cid, cands[cid]) for cid in ids]
        out = HERE / "s77_judgments.jsonl"
    else:
        raise SystemExit("measure 또는 judge")
    asyncio.run(run(items, out))
    n = sum(1 for _ in out.open(encoding="utf-8"))
    print(f"ADJUDICATE_DONE mode={mode} items={len(items)} lines={n} out={out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
