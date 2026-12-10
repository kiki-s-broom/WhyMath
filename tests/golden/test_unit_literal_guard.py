"""S68 완료 기준 ①·③ 동결(2026-12-08 Kiki 결정 · 반복 회차 2 · 인용 F-Q3).

옛 완료 기준 ①「`grep "unit ==\\|unit_id ==\\|if unit"` 0줄」은 단원을 *열쇠로 쓰는* 줄(표 조회·SQL 키·
단위 테스트 집합)과 단원마다 *다른 길로 가는* 줄을 가리지 못해 0줄에 도달할 수 없었다(S68 남은 11줄 전부가
앞쪽). Kiki 결정으로 ①을 아래 셋으로 바꾼다 — 셋 다 기계 검사다.

1. **단원 비교 0줄** — `src/backend/golden` 아래 .py에서 단원 변수(이름에 `unit`이 든 변수·속성)를 문자열
   상수와 `==`·`!=`·`in`·`not in`으로 비교하는 식(AST로 찾는다 — 표기 변형에 뚫리지 않게).
2. **core/ 단원 이름 0줄** — 기존 `test_core_no_unit_strings.py`가 이미 동결한다(여기서 다시 하지 않는다).
3. **단원 폴더 밖 단원 ID 문자열 = 허용 목록** — `units/` 밖 .py의 문자열 상수(독스트링 제외) 중 단원 ID를
   담은 것이 `golden/unit_literal_allowlist.json`과 (파일, 값, 개수)까지 정확히 같아야 한다. 늘어도 RED,
   줄었는데 목록을 안 줄여도 RED(목록이 낡지 않게). 「임시」 항목은 S74 보고가 「완료」가 되면 RED(만료 · 2026-12-09 Kiki 결정으로 S70→S74).

단원 ID는 손으로 적지 않고 `loader.load_all()`이 찾은 폴더 이름을 쓴다 — 네 번째 단원이 생기면 검사 대상도 는다.
각 검사는 주입 테스트로 RED를 확인한다(정상 입력에서 초록인 것만으로는 보호의 증거가 아니다).
"""

from __future__ import annotations

import ast
import json
import re
import shutil
from collections import Counter
from pathlib import Path

import pytest
from golden.core import loader
from golden.driver.next_task import DONE, read_status

_REPO = Path(__file__).resolve().parents[2]
_GOLDEN = _REPO / "src" / "backend" / "golden"
_ALLOWLIST = _REPO / "golden" / "unit_literal_allowlist.json"
_EXPIRY_REPORT = _REPO / "golden" / "reports_phase3" / "S74" / "보고.md"

_COMPARE_OPS = (ast.Eq, ast.NotEq, ast.In, ast.NotIn)


def _unit_ids() -> list[str]:
    """단원 ID 전부(단원 폴더 이름) — 3개 미만이면 스캔이 공허하다."""
    ids = sorted(loader.load_all())
    assert len(ids) >= 3
    return ids


def _sources(root: Path) -> list[Path]:
    """검사 대상 .py — 캐시·단원 폴더 제외. 0건이면 실패(공허한 통과 방지)."""
    paths = [
        p
        for p in sorted(root.rglob("*.py"))
        if "__pycache__" not in p.parts and p.relative_to(root).parts[0] != "units"
    ]
    assert len(paths) >= 20, f"스캔 대상이 {len(paths)}개뿐이다 — 경로가 틀렸다"
    return paths


def _docstring_ids(tree: ast.AST) -> set[int]:
    """모듈·클래스·함수 독스트링 상수의 id — 설명 글은 세지 않는다."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                if isinstance(body[0].value.value, str):
                    found.add(id(body[0].value))
    return found


def _is_unit_ref(node: ast.AST) -> bool:
    """단원 변수인가 — 이름·속성 이름에 `unit`이 든다(`unit`·`unit_id`·`spec.unit`)."""
    if isinstance(node, ast.Name):
        return "unit" in node.id.lower()
    if isinstance(node, ast.Attribute):
        return "unit" in node.attr.lower()
    return False


def _is_str_literal(node: ast.AST) -> bool:
    """문자열 상수, 또는 문자열 상수만 담은 튜플·리스트·집합."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return bool(node.elts) and all(_is_str_literal(e) for e in node.elts)
    return False


def unit_compares(root: Path) -> list[str]:
    """기준 ① 위반 줄 — 단원 변수와 문자열 상수의 비교."""
    found: list[str] = []
    for path in _sources(root):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            operands = [node.left, *node.comparators]
            for op, left, right in zip(node.ops, operands, operands[1:], strict=False):
                if not isinstance(op, _COMPARE_OPS):
                    continue
                if (_is_unit_ref(left) and _is_str_literal(right)) or (
                    _is_unit_ref(right) and _is_str_literal(left)
                ):
                    found.append(f"{path.relative_to(root)}:{node.lineno}")
    return found


def unit_literals(root: Path, unit_ids: list[str]) -> Counter[tuple[str, str]]:
    """기준 ③ 실측 — (파일, 값) → 개수. 단원 ID가 낱말로 들어간 문자열 상수(독스트링 제외)."""
    word = re.compile(
        r"(?<![A-Za-z0-9_])(?:" + "|".join(map(re.escape, unit_ids)) + r")(?![A-Za-z0-9_])"
    )
    counts: Counter[tuple[str, str]] = Counter()
    for path in _sources(root):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = _docstring_ids(tree)
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docs
            ):
                if word.search(node.value):
                    counts[(rel, node.value)] += 1
    return counts


def _allowlist() -> dict:
    return json.loads(_ALLOWLIST.read_text(encoding="utf-8"))


def allowed(entries: list[dict]) -> Counter[tuple[str, str]]:
    """허용 목록 → (파일, 값) → 개수."""
    counts: Counter[tuple[str, str]] = Counter()
    for entry in entries:
        assert entry["kind"] in ("영구", "임시"), entry
        assert entry["reason"].strip(), entry  # 이유 없는 허용은 없다
        counts[(entry["path"], entry["value"])] += int(entry["count"])
    return counts


def expired_temporaries(entries: list[dict], expiry_report: Path) -> list[str]:
    """S74 보고가 「완료」인데 남은 「임시」 항목 — 만료 없는 유예를 막는다."""
    status, _ = read_status(expiry_report)
    if status != DONE:
        return []
    return [f"{e['path']}: {e['value']!r}" for e in entries if e["kind"] == "임시"]


def _diff(actual: Counter, expected: Counter) -> str:
    extra = actual - expected
    missing = expected - actual
    return f"목록에 없는 새 문자열: {dict(extra)} · 목록에 있는데 사라진 문자열(목록을 줄일 것): {dict(missing)}"


# ── 실제 저장소 ─────────────────────────────────────────────


def test_no_unit_compared_to_string_literal() -> None:
    assert unit_compares(_GOLDEN) == []


def test_unit_literals_outside_unit_folders_match_allowlist() -> None:
    actual = unit_literals(_GOLDEN, _unit_ids())
    expected = allowed(_allowlist()["항목"])
    assert sum(expected.values()) >= 1  # 목록을 실제로 읽었다
    assert actual == expected, _diff(actual, expected)


def test_temporary_allowlist_entries_not_expired() -> None:
    assert expired_temporaries(_allowlist()["항목"], _EXPIRY_REPORT) == []


# ── 주입: 검사가 실제로 RED를 낸다 ─────────────────────────────


@pytest.fixture()
def golden_copy(tmp_path: Path) -> Path:
    """golden 소스 사본(캐시 제외) — 주입은 사본에만 한다."""
    copy = tmp_path / "golden"
    shutil.copytree(_GOLDEN, copy, ignore=shutil.ignore_patterns("__pycache__"))
    return copy


def _inject(path: Path, line: str) -> None:
    original = path.read_text(encoding="utf-8")
    path.write_text(original + "\n" + line + "\n", encoding="utf-8")
    assert path.read_text(encoding="utf-8") != original  # 주입이 실제로 들어갔다


@pytest.mark.parametrize(
    "injected",
    [
        'BRANCH = unit == "sys_eq"',
        "BRANCH = spec.unit != 'linear_fn'",
        'BRANCH = unit_id in ("sys_eq", "linear_ineq")',
        'BRANCH = "linear_ineq" == unit',
        'BRANCH = unit not in ["linear_fn"]',
    ],
)
def test_injected_unit_compare_turns_red(golden_copy: Path, injected: str) -> None:
    _inject(golden_copy / "api.py", injected)
    found = unit_compares(golden_copy)
    assert len(found) == 1 and found[0].startswith("api.py:")


@pytest.mark.parametrize(
    "injected",
    [
        "OK = unit is None",  # 열쇠 검사 — 단원 분기 아님(대조군)
        "OK = unit not in table",
        "OK = unit == other_unit",
        'OK = kind == "range"',  # 단원 변수가 아닌 비교
    ],
)
def test_non_branch_compare_stays_green(golden_copy: Path, injected: str) -> None:
    _inject(golden_copy / "api.py", injected)
    assert unit_compares(golden_copy) == []


def test_new_unit_literal_turns_red(golden_copy: Path) -> None:
    _inject(golden_copy / "api.py", 'TABLE = {"sys_eq": 1}')
    actual = unit_literals(golden_copy, _unit_ids())
    expected = allowed(_allowlist()["항목"])
    assert actual != expected
    assert (actual - expected) == Counter({("api.py", "sys_eq"): 1})


def test_extra_copy_of_allowed_literal_turns_red(golden_copy: Path) -> None:
    # 허용된 (파일, 값)이라도 개수가 늘면 RED — 몰래 늘어나는 것을 막는다
    _inject(golden_copy / "problems.py", 'ANOTHER = "linear_fn"')
    actual = unit_literals(golden_copy, _unit_ids())
    assert (actual - allowed(_allowlist()["항목"])) == Counter({("problems.py", "linear_fn"): 1})


def test_removed_literal_with_stale_allowlist_turns_red(golden_copy: Path) -> None:
    # 문자열을 지웠는데 목록을 그대로 두면 RED — 목록이 낡지 않게
    # (S74에 content/review.py의 단원 표가 없어져 대상을 problems.py의 기본 단원 상수로 바꿨다)
    target = golden_copy / "problems.py"
    original = target.read_text(encoding="utf-8")
    changed = original.replace('DEFAULT_UNIT = "linear_fn"', 'DEFAULT_UNIT = "x"', 1)
    assert changed != original  # 치환 대상이 실재했다
    target.write_text(changed, encoding="utf-8")
    actual = unit_literals(golden_copy, _unit_ids())
    assert (allowed(_allowlist()["항목"]) - actual) == Counter({("problems.py", "linear_fn"): 1})


def test_docstring_mention_is_not_counted(golden_copy: Path) -> None:
    # 독스트링 속 설명 글은 세지 않는다(대조군)
    _inject(golden_copy / "api.py", 'def _doc():\n    """기본 단원은 linear_fn이다."""')
    assert unit_literals(golden_copy, _unit_ids()) == allowed(_allowlist()["항목"])


@pytest.mark.parametrize(
    ("report", "expired"),
    [
        (None, False),  # 보고 없음 = 미착수
        ("결과: 일부 완료", False),
        ("결과: 완료", True),
        ("> **결과: 완료 · 판정: go**", True),
    ],
)
def test_temporary_entries_expire_when_s74_done(
    tmp_path: Path, report: str | None, expired: bool
) -> None:
    path = tmp_path / "보고.md"
    if report is not None:
        path.write_text(f"# S74 보고\n\n{report}\n", encoding="utf-8")
    # S74에 실제 「임시」 항목이 0이 되어 만료 장치는 합성 항목 하나로 대조한다(장치는 그대로 둔다 —
    # 다음에 「임시」가 생기면 같은 만료가 걸린다)
    entries = [
        *_allowlist()["항목"],
        {"path": "x.py", "value": "sys_eq", "count": 1, "kind": "임시", "reason": "합성"},
    ]
    assert bool(expired_temporaries(entries, path)) is expired
