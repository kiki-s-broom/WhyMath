"""다음 지시문 계산기 — 단계별 AI 지시문 묶음에서 "지금 열 수 있는 세션"을 고른다.

왜 있는가
- 지시문 묶음(`golden/prompts_phase1~4`)은 README의 「작업별 실행 정보」 표에 작업 번호와
  선행 작업을 적어 둔다. 작업이 끝났는지는
  `golden/reports_phaseN/<번호>/보고.md`의 `결과:` 줄이 말한다.
- 예약 실행(새 클라우드 세션)이 매번 같은 판단을 하도록, 그 둘을 읽어 다음 작업을 계산한다.
  사람이 추측해서 고르지 않는다.

판정 규칙(보수적으로 — 모르면 멈춘다)
- 보고 상태: 보고 없음 = 미착수 · `결과: 완료` = 완료 · `결과: 중단` = 중단(Kiki 결정으로 닫힘) ·
  `결과: 일부 완료` = 일부 완료 · 그 밖의 결과 = 기타 · 보고는 있는데 `결과:` 줄이 없음 = 진행 중.
- 선행을 채우는 것은 완료·중단뿐이다. 일부 완료는 선행을 채우지 않는다
  (공통 규칙 "완료 기준을 못 채우면 같은 번호를 반복").
- 열 수 있는 작업 = 미착수 + 선행 전부 완료·중단.
- 단계 경계: 앞 단계 작업이 전부 완료·중단이고 다음 단계가 하나도 시작되지 않았으면 멈춘다.
  2~4단계는 "시작 조건"(앞 단계 게이트 판정)이 있고, 그 판정을 이 계산기가 대신하지 않는다.
- 미리 하기(Kiki 지시 2026-12-26): 진행 중 보고의 머리 줄이 `진행 중 — Kiki 머신 대기`이면 그 작업은
  세션 몫이 끝났고 사람의 실행만 남은 것이다. 못 채운 선행이 전부 그런 작업인 첫 비-Kiki 미착수
  작업을 `ahead`에 싣는다. 새로 열 작업도 이어받을 작업도 없고, 막고 있는 것이 전부 이런 기다림일
  때만 판정이 `AHEAD`다. `선행 대기` 작업의 뒤는 열지 않는다(한 단계 앞까지만).
- 이어받기: 머리 줄이 `진행 중 — 선행 대기(<번호>)`이고 적힌 선행과 표의 선행이 모두 완료·중단이면
  `resume`에 싣고 판정은 `RUN`이다(새 작업보다 먼저 한다). 선행이 관문이면 그 판정(go)은 세션이
  보고에서 확인한다 — 이 계산기는 완료 여부만 안다.
- 작업 종류: `H` 번호이거나 이름이 `-Kiki`로 끝나면 Kiki 작업(사람만 한다). 지시문 할 일에
  `(Kiki)`가 있으면 Kiki 머신 단계가 있는 작업(세션은 런북까지 쓰고 멈춘다). 나머지는 클라우드 작업.

무엇을 하지 않는가
- 열린 PR은 보지 않는다(오프라인 계산). 같은 작업을 두 번 열지 않는 것은 예약 실행 지시문이
  GitHub에서 확인한다.
- 지시문·보고를 고치지 않는다. 읽기만 한다.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# 저장소 맨 위(src/backend/golden/driver/next_task.py → 네 단계 위)
REPO = Path(__file__).resolve().parents[4]

# (단계 이름, 지시문 폴더, 보고 폴더) — 실행 순서대로. 5단계는 아직 저장소 지시문 묶음이 아니다
# (golden/inbox에 보관 · 4단계 게이트 뒤 Kiki 결정으로 편입).
PACKS: tuple[tuple[str, str, str], ...] = (
    ("1단계", "golden/prompts_phase1", "golden/reports_phase1"),
    # 1단계 S35 판정 "반복"의 반복 회차(GOLD-42 · Kiki 지시 2026-11-26) — 2단계 앞에 끼운다
    ("1단계 반복", "golden/prompts_phase1r", "golden/reports_phase1r"),
    ("2단계", "golden/prompts_phase2", "golden/reports_phase2"),
    ("3단계", "golden/prompts_phase3", "golden/reports_phase3"),
    # 3단계 관문 ④·⑤ no-go의 반복 회차(GOLD-48 · Kiki 지시 2026-12-10) — 4단계 앞에 끼운다
    ("3단계 반복", "golden/prompts_phase3r", "golden/reports_phase3r"),
    ("4단계", "golden/prompts_phase4", "golden/reports_phase4"),
)

# 보고 상태
TODO = "미착수"
DONE = "완료"
STOPPED = "중단"
PARTIAL = "일부 완료"
OTHER = "기타"
IN_PROGRESS = "진행 중"
SATISFIED = frozenset({DONE, STOPPED})

# 작업 종류
KIND_KIKI = "kiki"  # 사람만 하는 작업
KIND_KIKI_MACHINE = "kiki_machine"  # Kiki 머신 실행 단계가 있다 — 세션은 런북까지
KIND_CLOUD = "cloud"  # 클라우드 세션이 끝까지 할 수 있다

# 진행 중인 작업이 기다리는 것(보고 머리 줄에서 읽는다)
WAIT_NONE = ""  # 기다림 표시 없음(세션이 하고 있다)
WAIT_KIKI_MACHINE = "kiki_machine"  # 진행 중 — Kiki 머신 대기
WAIT_DEPS = "deps"  # 진행 중 — 선행 대기(<번호>)

# 판정 — RUN 열거나 이어받을 작업 있음 · AHEAD 다음 작업에서 미리 할 몫이 있음 ·
# WAIT_KIKI 사람 작업뿐 · ATTENTION 진행 중·일부 완료가 막음 ·
# BOUNDARY 단계 경계(Kiki 확인) · ALL_DONE 전부 끝
VERDICTS = frozenset({"RUN", "AHEAD", "WAIT_KIKI", "ATTENTION", "BOUNDARY", "ALL_DONE"})

_HEADER = re.compile(r"^\|\s*번호\s*\|\s*세션 이름\s*\|")
_ID = re.compile(r"^[HS]\d+[A-Z]?$")
_RESULT = re.compile(r"^\s*(?:>\s*)?(?:\*\*)?결과\s*[:：]\s*(.*)$")
_WAITING = re.compile(
    r"^\s*(?:>\s*)?(?:\*\*)?진행 중\s*[—–-]\s*(?:(Kiki 머신 대기)|선행 대기\s*\(([^)]*)\))"
)
# 진행 상태를 말하는 줄(기다림이든 아니든) — 이 줄이 나오면 더 읽지 않는다
_IN_PROGRESS_LINE = re.compile(r"^\s*(?:>\s*)?(?:\*\*)?진행 중\s*[—–-]")


class NextTaskError(Exception):
    """지시문 묶음을 읽을 수 없다 — 추측하지 않고 거부한다."""


@dataclass
class Task:
    """지시문 하나 = 세션 하나."""

    phase: str
    task_id: str
    name: str
    stage: int
    deps: list[str]
    file: str
    kind: str
    status: str = TODO
    result: str = ""
    blocked_by: list[str] = field(default_factory=list)
    waiting: str = WAIT_NONE
    waiting_for: list[str] = field(default_factory=list)


def parse_table(readme: Path) -> list[tuple[str, str, int, list[str]]]:
    """README 「작업별 실행 정보」 표 → [(번호, 세션 이름, 단계, 선행)].

    표가 없거나 0줄이면 거부한다.
    """
    lines = readme.read_text(encoding="utf-8").splitlines()
    start = next((i for i, line in enumerate(lines) if _HEADER.match(line)), None)
    if start is None:
        raise NextTaskError(f"{readme}: 「작업별 실행 정보」 표 머리줄이 없다")
    rows: list[tuple[str, str, int, list[str]]] = []
    for line in lines[start + 2 :]:  # 머리줄 · 구분줄 다음부터
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5 or not _ID.match(cells[0]):
            raise NextTaskError(f"{readme}: 표 줄을 읽을 수 없다 — {line[:60]!r}")
        deps = [] if cells[4] == "없음" else [d.strip() for d in cells[4].split(",")]
        if not cells[2].isdigit():
            raise NextTaskError(f"{readme}: {cells[0]}의 단계 칸이 숫자가 아니다 — {cells[2]!r}")
        rows.append((cells[0], cells[1], int(cells[2]), deps))
    if not rows:
        raise NextTaskError(f"{readme}: 표에 작업이 0개다 — 스캔이 공허하다")
    return rows


def read_status(report: Path) -> tuple[str, str]:
    """보고 파일 → (상태, 결과 줄 원문). 첫 `결과:` 줄로 판정한다."""
    if not report.is_file():
        return TODO, ""
    for line in report.read_text(encoding="utf-8").splitlines():
        m = _RESULT.match(line)
        if not m:
            continue
        text = m.group(1).strip().lstrip("*").strip()
        if text.startswith("일부 완료"):
            return PARTIAL, text
        if text.startswith("완료"):
            return DONE, text
        if text.startswith("중단"):
            return STOPPED, text
        return OTHER, text
    return IN_PROGRESS, ""


def read_waiting(report: Path) -> tuple[str, list[str]]:
    """진행 중 보고 → (기다리는 것, 선행 번호들). 표시가 없으면 ("", []).

    머리의 첫 `진행 중` 줄 하나로 판정한다 — 본문에 남은 옛 상태 줄은 읽지 않는다.
    """
    for line in report.read_text(encoding="utf-8").splitlines():
        m = _WAITING.match(line)
        if m:
            if m.group(1):
                return WAIT_KIKI_MACHINE, []
            return WAIT_DEPS, [d.strip() for d in m.group(2).split(",")]
        if _IN_PROGRESS_LINE.match(line):
            break
    return WAIT_NONE, []


def task_kind(task_id: str, name: str, text: str) -> str:
    """작업 종류 — Kiki 작업 · Kiki 머신 단계 있음 · 클라우드."""
    if task_id.startswith("H") or name.endswith("-Kiki"):
        return KIND_KIKI
    if "(Kiki)" in text:
        return KIND_KIKI_MACHINE
    return KIND_CLOUD


def load_pack(root: Path, phase: str, prompts: str, reports: str) -> list[Task]:
    """한 단계 묶음의 작업 전부(상태 포함)."""
    prompts_dir = root / prompts
    tasks: list[Task] = []
    for task_id, name, stage, deps in parse_table(prompts_dir / "README.md"):
        found = sorted(prompts_dir.glob(f"단계*/{name}.md"))
        if len(found) != 1:
            raise NextTaskError(f"{prompts}: {name}.md가 {len(found)}개다(1개여야 한다)")
        path = found[0]
        report = root / reports / task_id / "보고.md"
        status, result = read_status(report)
        waiting, waiting_for = (
            read_waiting(report) if status == IN_PROGRESS else (WAIT_NONE, list[str]())
        )
        tasks.append(
            Task(
                phase=phase,
                task_id=task_id,
                name=name,
                stage=stage,
                deps=deps,
                file=path.relative_to(root).as_posix(),
                kind=task_kind(task_id, name, path.read_text(encoding="utf-8")),
                status=status,
                result=result,
                waiting=waiting,
                waiting_for=waiting_for,
            )
        )
    return tasks


# 결과에 싣는 작업 목록 — 앞의 것부터 한다(resume → runnable → ahead)
_LISTS = ("resume", "runnable", "ahead", "attention")


def plan(root: Path, packs: Sequence[tuple[str, str, str]] = PACKS) -> dict[str, Any]:
    """지금 단계와 열 수 있는 작업을 계산한다."""
    if not packs:
        raise NextTaskError("지시문 묶음 목록이 비었다")
    phases = [(phase, load_pack(root, phase, p, r)) for phase, p, r in packs]
    for phase, tasks in phases:
        ids = {t.task_id for t in tasks}
        for t in tasks:
            unknown = [d for d in t.deps if d not in ids]
            if unknown:
                raise NextTaskError(f"{phase} {t.task_id}: 선행 {unknown}이 같은 단계 표에 없다")
            unknown = [d for d in t.waiting_for if d not in ids]
            if unknown:
                raise NextTaskError(f"{phase} {t.task_id}: 「선행 대기」의 {unknown}이 표에 없다")

    # 지금 단계 = 끝나지 않은 작업이 있는 첫 단계
    current = next(
        ((ph, ts) for ph, ts in phases if any(t.status not in SATISFIED for t in ts)), None
    )
    if current is None:
        return {"verdict": "ALL_DONE", "phase": None, **{name: [] for name in _LISTS}}
    phase, tasks = current
    by_id = {t.task_id: t for t in tasks}
    for t in tasks:
        t.blocked_by = [d for d in t.deps if by_id[d].status not in SATISFIED]
    started = any(t.status != TODO for t in tasks)
    boundary = phase != phases[0][0] and not started
    runnable = sorted(
        (t for t in tasks if t.status == TODO and not t.blocked_by),
        key=lambda t: (t.stage, t.task_id),
    )
    attention = [t for t in tasks if t.status in (PARTIAL, OTHER, IN_PROGRESS)]
    # 이어받기 — 기다리던 선행(보고에 적힌 것 + 표의 것)이 모두 끝난 「선행 대기」 작업
    resume = [
        t
        for t in attention
        if t.waiting == WAIT_DEPS
        and not t.blocked_by
        and all(by_id[d].status in SATISFIED for d in t.waiting_for)
    ]
    # 미리 하기 — 못 채운 선행이 전부 「Kiki 머신 대기」인 첫 비-Kiki 미착수 작업 하나
    ahead = sorted(
        (
            t
            for t in tasks
            if t.status == TODO
            and t.kind != KIND_KIKI
            and t.blocked_by
            and all(by_id[d].waiting == WAIT_KIKI_MACHINE for d in t.blocked_by)
        ),
        key=lambda t: (t.stage, t.task_id),
    )[:1]
    if boundary:
        verdict = "BOUNDARY"
    elif resume or any(t.kind != KIND_KIKI for t in runnable):
        verdict = "RUN"
    elif ahead and all(t.waiting for t in attention):
        verdict = (
            "AHEAD"  # 막고 있는 것이 전부 기다림이다 — 다음 작업의 앞 결과가 필요 없는 몫을 한다
        )
    elif runnable:
        verdict = "WAIT_KIKI"  # 열 수 있는 것이 사람 작업뿐
    else:
        verdict = "ATTENTION"  # 진행 중·일부 완료가 길을 막고 있다
    return {
        "verdict": verdict,
        "phase": phase,
        "counts": {
            s: sum(t.status == s for t in tasks)
            for s in (TODO, DONE, STOPPED, PARTIAL, OTHER, IN_PROGRESS)
        },
        "resume": [asdict(t) for t in resume],
        "runnable": [asdict(t) for t in runnable],
        "ahead": [asdict(t) for t in ahead],
        "attention": [asdict(t) for t in attention],
    }


def render(result: dict[str, Any]) -> str:
    """사람이 읽는 요약(작업 번호·파일 경로·상태만)."""
    lines = [f"NEXT_TASK verdict={result['verdict']} phase={result['phase']}"]
    for t in result["resume"]:
        lines.append(
            f"  이어받기 {t['task_id']} [{t['kind']}] {t['file']}"
            f" — 선행 {', '.join(t['waiting_for'])} 끝남(관문이면 판정 go를 먼저 확인)"
        )
    for t in result["runnable"]:
        lines.append(f"  열 수 있음 {t['task_id']} [{t['kind']}] {t['file']}")
    for t in result["ahead"]:
        lines.append(
            f"  미리 하기 {t['task_id']} [{t['kind']}] {t['file']}"
            f" — 선행 {', '.join(t['blocked_by'])}은 Kiki 머신 대기"
        )
    for t in result["attention"]:
        note = t["result"][:60] or {
            WAIT_KIKI_MACHINE: "Kiki 머신 대기",
            WAIT_DEPS: f"선행 대기({', '.join(t['waiting_for'])})",
        }.get(t["waiting"], "")
        extra = f" — {note}" if note else ""
        lines.append(f"  주의 {t['task_id']} ({t['status']}){extra}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """`python -m golden.driver.next_task [--json]`. 거부는 exit 2."""
    parser = argparse.ArgumentParser(prog="python -m golden.driver.next_task")
    parser.add_argument("--root", default=str(REPO), help="저장소 맨 위(기본: 이 파일 기준)")
    parser.add_argument("--json", action="store_true", help="JSON으로 출력")
    args = parser.parse_args(argv)
    try:
        result = plan(Path(args.root))
    except (NextTaskError, OSError, UnicodeDecodeError) as exc:
        print(f"NEXT_TASK_REFUSED — {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=1) if args.json else render(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
