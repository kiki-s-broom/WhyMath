"""S77 홀드아웃 조립 — 사전·사후 평가용 단원당 8문항(난이도 1·2)을 학습 문항과 겹치지 않게 고른다.

실행: cd src/backend && python ../../tests/golden/pilot/build_holdout_s77.py [--write]
  (--write가 없으면 고르기만 하고 결과를 출력한다 · 있으면 golden/pilot/assessment/holdout.json에 쓴다)

규칙(확정 도구 `golden.content.review`와 같은 길):
- 후보 풀 = 검토를 통과했는데 학습 확정에 안 쓰인 문항 — V4 합의 통과 ∪ Kiki가 살린 불일치(판정 글).
- 고르기는 `review.select(prior=학습 문항)` 그대로 — 학습 문항과 같은 식(`combo_key`)·힌트 누설은 건너뛴다.
- 고른 문항은 `review.problem_row`가 V2를 다시 돌린다(걸리면 멈춤). 본문·식·답·힌트는 고치지 않는다.
- 겹침 검사(자동 · 하나라도 있으면 exit 1): 홀드아웃과 학습 문항(일차함수 포함 6단원 전부) 사이에
  후보 ID · 같은 식 · 같은 본문 글이 하나도 없어야 한다.
- 스펙 = `golden/pilot/content/holdout/spec_<단원>.yaml`(count 8 · 난이도 1: 4 · 2: 4).
- 입력은 생성 문항뿐이다(학생 데이터 0).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src" / "backend"))

from golden.content.spec import load_spec  # noqa: E402
from golden.content.verify import combo_key  # noqa: E402
from golden.core.contract import read_problems  # noqa: E402
from golden.core.loader import load_all  # noqa: E402

from golden.content import review as rv  # noqa: E402

PILOT = ROOT / "golden" / "pilot" / "content"
PHASE3 = ROOT / "golden" / "content"
OUT = ROOT / "golden" / "pilot" / "assessment" / "holdout.json"
UNITS = ("rational_decimal", "counting_cases", "linear_ineq", "poly_muldiv", "sys_eq")
# 단원 → 후보 풀 폴더(앞에서부터 차례로 · 앞 풀에서 다 차면 뒤 풀은 보지 않는다)
#  이미 검토를 통과한 여분(4단계 학습 회차 S76 → 3단계 회차)을 먼저 쓰고, 모자란 몫만 S77 홀드아웃 회차에서
POOLS: dict[str, list[Path]] = {
    "rational_decimal": [PILOT / "rational_decimal", PILOT / "holdout" / "rational_decimal"],
    "counting_cases": [
        PILOT / "counting_cases",
        PHASE3 / "counting_cases",
        PILOT / "holdout" / "counting_cases",
    ],
    "linear_ineq": [
        PILOT / "linear_ineq" / "relabel_r4",
        PHASE3 / "linear_ineq",
        PILOT / "holdout" / "linear_ineq",
    ],
    "poly_muldiv": [PILOT / "poly_muldiv", PHASE3 / "poly_muldiv"],
    "sys_eq": [PILOT / "sys_eq", PHASE3 / "sys_eq"],
}
TARGET = 8


def pool_sets(folder: Path) -> tuple[list[dict[str, Any]], set[str], set[str]]:
    """풀 폴더 → (후보, 합의 통과 ID, Kiki가 살린 불일치 ID). 판정 글이 없으면 살린 것 없음."""
    cands = rv.load_candidates(folder / "candidates.jsonl")
    reviewed = json.loads((folder / "verify_report.json").read_text(encoding="utf-8"))["reviewed"]
    consensus = {k for k, v in reviewed.items() if v["bucket"] == "consensus"}
    disagree = {k for k, v in reviewed.items() if v["bucket"] == "disagree"}
    decisions = folder / "review_decisions.txt"
    saved: set[str] = set()
    if decisions.is_file():
        saved = set(rv.parse_decisions(decisions.read_text(encoding="utf-8"), disagree).saved)
    return cands, consensus, saved


def select_holdout(
    cands: list[dict[str, Any]],
    consensus: set[str],
    saved: set[str],
    spec: Any,
    keys: set[Any],
    picked: dict[int, int],
    stems: set[str] | None = None,
) -> list[dict[str, Any]]:
    """`review.select`와 같은 규칙(합의 통과 → 살린 불일치 · 각각 cand_id 순 · 같은 식·힌트 누설 건너뜀).

    다른 점 하나: 할당량(`picked`)은 홀드아웃 몫만 센다 — `select(prior=학습)`은 학습 문항이 난이도
    할당량을 먼저 채워 홀드아웃을 하나도 못 고른다. 같은 식 검사(`keys`)는 학습 문항까지 본다.
    """
    by_id = {str(c["cand_id"]): c for c in cands}
    out: list[dict[str, Any]] = []
    for pool in (consensus, saved):
        for cid in sorted(pool):
            cand = by_id[cid]
            level = cand.get("difficulty")
            if level not in picked or picked[level] >= spec.difficulty[level]:
                continue
            key = combo_key(cand, spec.answer_type, spec.number_domain)
            if key in keys or rv.hint_leaks_answer(cand, spec.answer_type):
                continue
            stem = str(cand.get("stem", "")).strip()
            if stems is not None and stem in stems:
                continue  # 학습 문항과 본문 글이 같다 — 겹침 검사에서 떨어질 것을 고를 때 미리 건너뛴다
            out.append(cand)
            keys.add(key)
            if stems is not None:
                stems.add(stem)
            picked[level] += 1
    return out


def pick(unit: str) -> tuple[list[dict[str, Any]], dict[int, int], list[str]]:
    """단원 하나 → (홀드아웃 행, 부족 수, 쓴 풀 이름)."""
    spec = load_spec(PILOT / "holdout" / f"spec_{unit}.yaml")
    learning = read_problems(load_all()[unit].root)
    keys = {combo_key(p, spec.answer_type, spec.number_domain) for p in learning}
    used_cids = {str(p.get("cand_id")) for p in learning}
    stems = {str(p["stem"]).strip() for ps in load_all().values() for p in read_problems(ps.root)}
    picked = {lv: 0 for lv in spec.difficulty}
    chosen: list[dict[str, Any]] = []
    used: list[str] = []
    for folder in POOLS[unit]:
        if not (folder / "candidates.jsonl").is_file():
            continue  # 홀드아웃 회차가 아직 안 돌았다
        cands, consensus, saved = pool_sets(folder)
        cands = [c for c in cands if str(c["cand_id"]) not in used_cids]
        live = {str(c["cand_id"]) for c in cands}
        new = select_holdout(cands, consensus & live, saved & live, spec, keys, picked, stems)
        if new:
            used.append(str(folder.relative_to(ROOT)))
        chosen += new
        if all(picked[lv] >= need for lv, need in spec.difficulty.items()):
            break
    short = {lv: need - picked[lv] for lv, need in spec.difficulty.items() if picked[lv] < need}
    ordered = sorted(chosen, key=lambda c: (int(c["difficulty"]), str(c["cand_id"])))
    prefix = "H" + rv.id_prefix(spec)  # 학습 문항 ID와 섞이지 않게 H 접두(HSE-01 …)
    rows = [rv.problem_row(c, spec, f"{prefix}{i:02d}") for i, c in enumerate(ordered, start=1)]
    return rows, short, used


def overlaps(rows: list[dict[str, Any]]) -> list[str]:
    """홀드아웃 ↔ 학습(6단원 전부) 겹침 — 후보 ID · 같은 식 · 같은 본문 글."""
    out: list[str] = []
    learning = {u: read_problems(s.root) for u, s in load_all().items()}
    all_learn = [p for ps in learning.values() for p in ps]
    stems = {str(p["stem"]).strip() for p in all_learn}
    cids = {(p["unit"], p.get("cand_id")) for p in all_learn if p.get("cand_id")}
    for r in rows:
        unit = r["unit"]
        spec = load_spec(PILOT / "holdout" / f"spec_{unit}.yaml")
        keys = {combo_key(p, spec.answer_type, spec.number_domain) for p in learning[unit]}
        if (unit, r["cand_id"]) in cids:
            out.append(f"{r['id']}: 학습 문항과 후보 ID가 같다({r['cand_id']})")
        if combo_key(r, spec.answer_type, spec.number_domain) in keys:
            out.append(f"{r['id']}: 학습 문항과 식이 같다")
        if str(r["stem"]).strip() in stems:
            out.append(f"{r['id']}: 학습 문항과 본문이 같다")
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)):
        out.append("홀드아웃 ID 중복")
    return out


def main() -> int:
    rows: list[dict[str, Any]] = []
    shortfall: dict[str, dict[int, int]] = {}
    sources: dict[str, list[str]] = {}
    for unit in UNITS:
        got, short, used = pick(unit)
        rows += got
        sources[unit] = used
        if short:
            shortfall[unit] = short
        print(f"HOLDOUT_UNIT {unit} picked={len(got)} shortfall={short} pools={used}")
    bad = overlaps(rows)
    for line in bad:
        print(f"OVERLAP {line}")
    total = len(rows)
    print(
        f"HOLDOUT total={total} target={TARGET * len(UNITS)} overlap={len(bad)} shortfall={shortfall}"
    )
    if bad:
        return 1
    if "--write" in sys.argv:
        if shortfall:
            print(
                "HOLDOUT_REFUSED 부족이 남아 쓰지 않는다(채운 만큼만 쓰면 사전·사후 평행형이 깨진다)"
            )
            return 2
        OUT.parent.mkdir(parents=True, exist_ok=True)
        meta = {
            "schema": "golden.pilot.holdout.v1",
            "made_by": "S77(4단계 · 하네스 GOLD-49) — tests/golden/pilot/build_holdout_s77.py",
            "rule": "단원당 8문항 · 난이도 1: 4 · 2: 4 · 학습 문항(units/*/problems.json)과 겹침 0",
            "sources": sources,
            "count": total,
            "problems": rows,
        }
        OUT.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"HOLDOUT_WRITTEN {OUT.relative_to(ROOT)} count={total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
