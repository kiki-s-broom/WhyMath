"""평가 세트(S82) — 홀드아웃 40문항에서 평행형 A·B(각 10)를 만들고
학습 문항과의 겹침을 자동 검사한다.

입력: `golden/pilot/assessment/holdout.json`(S77 · 5단원 × 8 · 난이도 1·2 각 4).
출력: `golden/pilot/assessment/forms.json` — 문항 ID 목록만 적는다
(본문·정답은 holdout.json이 정본이다).

고르는 규칙(결정론 · 손으로 고르지 않는다)
- 단원 순서 = holdout.json `sources`의 키 순서. 단원마다 난이도 1 넷·2 넷을 ID 순으로 줄 세운다.
- 폼 A = 단원마다 난이도 1의 첫째 + 난이도 2의 첫째, 폼 B = 둘째 + 둘째 → 각 10(5단원 × 2).
  셋째·넷째(20문항)는 쓰지 않고 남긴다(문항 결함이 나오면 같은 칸의 다음 문항으로 바꿀 여유).
- 폼 안 순서 = 단원 순서 · 단원 안에서 난이도 1 → 2.

겹침 검사(생성할 때마다 · 하나라도 있으면 exit 1 · forms.json을 쓰지 않는다)
- 대상 = 학습 문항 전부(`units/*/problems.json` · 일차함수 포함 모든 단원).
- ①같은 단원·같은 후보 ID(`cand_id`) ②같은 본문(`stem` · 공백 정리 뒤 · 단원 무관)
  ③같은 식 — 식 칸(`calculation`·`inequality`·`expression`·`equations`)의 글자가 같거나(공백 무시),
  S77과 같은 계수 조합 키(`golden.content.verify.combo_key` · 홀드아웃 스펙의 답 유형·수 영역)가
  같다.

학생별 A/B 순서 배정: sha256(`SALT|student_id`) 첫 바이트가 짝수면 "AB"(사전 A · 사후 B),
홀수면 "BA".
학생 ID만으로 정해지므로 다시 계산해도 같고, 배정 결과는 `assessment_result.form`(사전 행)에 남는다.

실행: `cd src/backend && python -m golden.pilot.assessment_forms [--check]`
종료 코드: 0 = 겹침 0(쓰기 또는 일치) · 1 = 겹침 있음 또는 `--check`에서 파일이 다르다
· 2 = 입력 모양 오류.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
ASSESSMENT_DIR = REPO_ROOT / "golden" / "pilot" / "assessment"
HOLDOUT_PATH = ASSESSMENT_DIR / "holdout.json"
FORMS_PATH = ASSESSMENT_DIR / "forms.json"
HOLDOUT_SPEC_DIR = REPO_ROOT / "golden" / "pilot" / "content" / "holdout"

FORMS = ("A", "B")
DIFFICULTIES = (1, 2)
PER_FORM = 10
# A/B 순서 배정 해시의 앞 글자(바꾸면 모든 학생의 배정이 바뀐다 — 운영 중 변경 금지)
ASSIGN_SALT = "whymath-s82-ab-order-v1"
# 문항의 식 칸(답 유형마다 하나)
FORMULA_FIELDS = ("calculation", "inequality", "expression", "equations")

_SPACES = re.compile(r"\s+")


class FormsInputError(ValueError):
    """holdout.json 모양이 규칙(단원 × 난이도 1·2 각 2개 이상)과 다르다."""


def assign_order(student_id: str) -> str:
    """학생 ID → "AB"(사전 A · 사후 B) 또는 "BA". 같은 ID면 늘 같은 값(결정론)."""
    digest = hashlib.sha256(f"{ASSIGN_SALT}|{student_id}".encode()).digest()
    return "AB" if digest[0] % 2 == 0 else "BA"


def form_for(student_id: str, phase: str) -> str:
    """학생·단계(pre/post) → 폼 이름. 사전은 순서의 첫 글자, 사후는 둘째 글자."""
    order = assign_order(student_id)
    if phase == "pre":
        return order[0]
    if phase == "post":
        return order[1]
    raise ValueError(f"모르는 단계: {phase}")


def load_holdout(path: Path = HOLDOUT_PATH) -> dict[str, Any]:
    """holdout.json 전체(dict)."""
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _norm(text: object) -> str:
    """비교용 글 — 앞뒤 공백을 떼고 안쪽 공백을 하나로."""
    return _SPACES.sub(" ", str(text)).strip()


def _formula(problem: Mapping[str, Any]) -> tuple[str, str] | None:
    """(식 칸 이름, 공백을 지운 식 글자). 식 칸이 없으면 None(일차함수 옛 문항)."""
    for field in FORMULA_FIELDS:
        if field in problem:
            raw = problem[field]
            joined = "|".join(map(str, raw)) if isinstance(raw, list) else str(raw)
            return field, _SPACES.sub("", joined)
    return None


def _combo_keys() -> dict[str, Any]:
    """단원 → 계수 조합 키 함수(S77 겹침 검사와 같은 길).

    스펙이 없는 단원은 키 검사를 하지 않는다.
    """
    from golden.content.spec import load_spec  # 무거운 import는 검사 때만
    from golden.content.verify import combo_key

    out: dict[str, Any] = {}
    for spec_path in sorted(HOLDOUT_SPEC_DIR.glob("spec_*.yaml")):
        spec = load_spec(spec_path)
        unit = spec_path.stem.removeprefix("spec_")

        def key(problem: dict[str, Any], _spec: Any = spec) -> object:
            return combo_key(problem, _spec.answer_type, _spec.number_domain)

        out[unit] = key
    return out


def learning_problems() -> list[dict[str, Any]]:
    """학습 문항 전부 — 단원 폴더(`units/*/problems.json`)를 코어 로더로 읽는다.

    단원 이름을 채운다.
    """
    from golden.core.contract import read_problems
    from golden.core.loader import load_all

    out: list[dict[str, Any]] = []
    for unit, spec in load_all().items():
        for problem in read_problems(spec.root):
            out.append({**problem, "unit": problem.get("unit", unit)})
    return out


def overlaps(
    items: Sequence[Mapping[str, Any]],
    learning: Sequence[Mapping[str, Any]],
    *,
    combo_keys: Mapping[str, Any] | None = None,
) -> list[str]:
    """평가 문항 ↔ 학습 문항 겹침 목록(빈 목록 = 겹침 0). 한 줄 = 문항 ID와 이유.

    `combo_keys`를 주지 않으면 계수 조합 검사를 건너뛴다(단위 테스트에서 글자 검사만 볼 때).
    """
    cand_ids = {(str(p.get("unit")), str(p["cand_id"])) for p in learning if p.get("cand_id")}
    stems = {_norm(p["stem"]) for p in learning}
    formulas = {(str(p.get("unit")), f) for p in learning if (f := _formula(p)) is not None}
    keys: dict[str, set[object]] = {}
    if combo_keys:
        for p in learning:
            unit = str(p.get("unit"))
            if unit in combo_keys and _formula(p) is not None:
                keys.setdefault(unit, set()).add(combo_keys[unit](dict(p)))
    out: list[str] = []
    for item in items:
        unit = str(item["unit"])
        if item.get("cand_id") and (unit, str(item["cand_id"])) in cand_ids:
            out.append(f"{item['id']}: 학습 문항과 후보 ID가 같다({item['cand_id']})")
        if _norm(item["stem"]) in stems:
            out.append(f"{item['id']}: 학습 문항과 본문이 같다")
        formula = _formula(item)
        if formula is not None and (unit, formula) in formulas:
            out.append(f"{item['id']}: 학습 문항과 식이 같다({formula[0]})")
        elif combo_keys and unit in combo_keys and formula is not None:
            if combo_keys[unit](dict(item)) in keys.get(unit, set()):
                out.append(f"{item['id']}: 학습 문항과 계수 조합이 같다")
    ids = [str(i["id"]) for i in items]
    if len(ids) != len(set(ids)):
        out.append("평가 문항 ID 중복")
    return out


def pick_forms(holdout: Mapping[str, Any]) -> dict[str, list[str]]:
    """holdout → {"A": [ID 10], "B": [ID 10]}.

    칸(단원 × 난이도)마다 2개 미만이면 FormsInputError.
    """
    problems: list[dict[str, Any]] = list(holdout["problems"])
    units = list(holdout.get("sources") or dict.fromkeys(str(p["unit"]) for p in problems))
    forms: dict[str, list[str]] = {name: [] for name in FORMS}
    for unit in units:
        for difficulty in DIFFICULTIES:
            cell = sorted(
                (p for p in problems if p["unit"] == unit and int(p["difficulty"]) == difficulty),
                key=lambda p: str(p["id"]),
            )
            if len(cell) < len(FORMS):
                raise FormsInputError(
                    f"{unit} 난이도 {difficulty} 문항이 {len(cell)}개 — 2개 이상 필요"
                )
            for index, name in enumerate(FORMS):
                forms[name].append(str(cell[index]["id"]))
    for name, ids in forms.items():
        if len(ids) != PER_FORM:
            raise FormsInputError(f"폼 {name}이 {len(ids)}문항 — {PER_FORM}문항이어야 한다")
    return forms


def build(
    holdout_path: Path = HOLDOUT_PATH,
    learning: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """(forms.json 내용, 겹침 목록). 겹침이 있어도 내용은 돌려주지만 CLI는 쓰지 않는다."""
    raw = holdout_path.read_bytes()
    holdout: dict[str, Any] = json.loads(raw.decode("utf-8"))
    forms = pick_forms(holdout)
    by_id = {str(p["id"]): p for p in holdout["problems"]}
    chosen = [by_id[i] for name in FORMS for i in forms[name]]
    pool = list(learning) if learning is not None else learning_problems()
    found = overlaps(chosen, pool, combo_keys=_combo_keys())
    content: dict[str, Any] = {
        "schema": "golden.pilot.forms.v1",
        "made_by": "S82 — python -m golden.pilot.assessment_forms (손으로 고치지 않는다)",
        "holdout": "golden/pilot/assessment/holdout.json",
        "holdout_sha256": hashlib.sha256(raw).hexdigest(),
        "rule": (
            "단원(holdout sources 순서)마다 난이도 1·2를 ID 순으로 줄 세워 첫째 → A, 둘째 → B"
            " · 각 10문항(5단원 × 2) · 튜터 없음 · 판정만 · 되돌아가기 없음 · 점수 0~10"
        ),
        "overlap_check": {
            "against": "src/backend/golden/units/*/problems.json (전 단원)",
            "fields": [
                "cand_id(같은 단원)",
                "stem",
                "식 칸 글자(같은 단원)",
                "combo_key(같은 단원)",
            ],
            "learning_checked": len(pool),
            "overlaps": len(found),
        },
        "assignment": {
            "method": "sha256(salt|student_id) 첫 바이트 짝수 → AB(사전 A·사후 B), 홀수 → BA",
            "salt": ASSIGN_SALT,
            "recorded_in": "golden.assessment_result.form (phase=pre 행)",
        },
        "forms": forms,
    }
    return content, found


def render(content: Mapping[str, Any]) -> str:
    """forms.json 글(정렬 고정 · 끝 줄바꿈)."""
    return json.dumps(content, ensure_ascii=False, indent=2) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄 — 기본은 쓰기, `--check`는 저장된 파일과 같은지만 본다."""
    parser = argparse.ArgumentParser(description="평행형 A·B 평가 세트 생성(S82)")
    parser.add_argument("--check", action="store_true", help="쓰지 않고 저장본과 같은지만 확인")
    parser.add_argument("--holdout", type=Path, default=HOLDOUT_PATH)
    parser.add_argument("--out", type=Path, default=FORMS_PATH)
    args = parser.parse_args(argv)
    try:
        content, found = build(args.holdout)
    except (FormsInputError, KeyError) as exc:
        print(f"FORMS_INPUT_ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    for line in found:
        print(f"OVERLAP {line}", file=sys.stderr)
    print(
        f"FORMS A={len(content['forms']['A'])} B={len(content['forms']['B'])} "
        f"learning_checked={content['overlap_check']['learning_checked']} overlap={len(found)}"
    )
    if found:
        return 1  # 겹침이 있으면 쓰지 않는다
    text = render(content)
    if args.check:
        same = args.out.is_file() and args.out.read_text(encoding="utf-8") == text
        print(f"FORMS_FILE_MATCH={same}")
        return 0 if same else 1
    args.out.write_text(text, encoding="utf-8")
    print(f"WROTE {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
