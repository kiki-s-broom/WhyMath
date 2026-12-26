"""다음 지시문 계산기(`golden.driver.next_task`) — 합성 묶음으로 각 판정 분기를 밟고, 실제 저장소도 읽는다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from golden.driver import next_task as nt

_HEAD = (
    "| 번호 | 세션 이름 | 단계 | 방식 | 선행 작업 | 여유 |\n| --- | --- | --- | --- | --- | --- |\n"
)


def _pack(
    root: Path,
    prompts: str,
    rows: list[tuple[str, str, int, str]],
    texts: dict[str, str] | None = None,
) -> None:
    """합성 지시문 묶음 — README 표 + 단계 폴더 안 지시문 파일."""
    d = root / prompts
    d.mkdir(parents=True, exist_ok=True)
    body = "".join(f"| {i} | {n} | {s} | 순차 | {deps} | 없음 |\n" for i, n, s, deps in rows)
    (d / "README.md").write_text(
        f"# 묶음\n\n## 작업별 실행 정보\n\n{_HEAD}{body}\n끝\n", encoding="utf-8"
    )
    for task_id, name, stage, _ in rows:
        f = d / f"단계{stage:02d}_순차" / f"{name}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text((texts or {}).get(task_id, f"세션 이름: {name}\n할 일\n"), encoding="utf-8")


def _report(root: Path, reports: str, task_id: str, text: str) -> None:
    f = root / reports / task_id / "보고.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


P1 = ("1단계", "p1", "r1")
P2 = ("2단계", "p2", "r2")
ROWS1 = [
    ("H1", "X-단계01-H1-섭외-Kiki", 1, "없음"),
    ("S1", "X-단계01-S1-가", 1, "없음"),
    ("S2", "X-단계02-S2-나", 2, "S1"),
    ("S3", "X-단계03-S3-다", 3, "S2, H1"),
]
ROWS2 = [("S9", "X-단계01-S9-라", 1, "없음")]


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    _pack(tmp_path, "p1", ROWS1, {"S2": "세션 이름: X\n1. (Kiki) Kiki 머신에서 돌린다\n"})
    _pack(tmp_path, "p2", ROWS2)
    return tmp_path


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("결과: 완료\n", nt.DONE),
        ("> **결과: 완료 — 다시 판정**\n", nt.DONE),
        ("결과：완료\n", nt.DONE),  # 전각 쌍점
        ("결과: 일부 완료 — ④ 미측정\n", nt.PARTIAL),
        ("결과: 중단 (Kiki 결정)\n", nt.STOPPED),
        ("결과: 실패\n", nt.OTHER),
        ("# 보고\n> 진행 중 — Kiki 머신 대기\n", nt.IN_PROGRESS),
        ("결과: 일부 완료\n\n결과: 완료\n", nt.PARTIAL),  # 첫 결과 줄로 판정
    ],
)
def test_read_status_branches(tmp_path: Path, text: str, status: str) -> None:
    f = tmp_path / "보고.md"
    f.write_text(text, encoding="utf-8")
    assert nt.read_status(f)[0] == status


def test_read_status_missing_report_is_todo(tmp_path: Path) -> None:
    assert nt.read_status(tmp_path / "없음.md") == (nt.TODO, "")


def test_task_kind() -> None:
    assert nt.task_kind("H2", "X-H2-섭외", "") == nt.KIND_KIKI
    assert nt.task_kind("S9", "X-S9-일-Kiki", "") == nt.KIND_KIKI
    assert nt.task_kind("S9", "X-S9-일", "1. (Kiki) 돌린다") == nt.KIND_KIKI_MACHINE
    assert nt.task_kind("S9", "X-S9-일", "Kiki 결정을 기다린다") == nt.KIND_CLOUD


def test_fresh_pack_runs_first_cloud_task_and_lists_kiki_task(root: Path) -> None:
    result = nt.plan(root, (P1, P2))
    assert result["verdict"] == "RUN"
    assert result["phase"] == "1단계"
    assert [t["task_id"] for t in result["runnable"]] == ["H1", "S1"]


def test_dependency_needs_done_or_stopped(root: Path) -> None:
    # S3의 선행은 S2·H1 — H1이 '중단'(Kiki 결정으로 닫힘)이어도 선행을 채운다
    _report(root, "r1", "S1", "결과: 완료\n")
    _report(root, "r1", "S2", "결과: 완료\n")
    _report(root, "r1", "H1", "결과: 중단 (Kiki 결정)\n")
    result = nt.plan(root, (P1, P2))
    assert [(t["task_id"], t["kind"]) for t in result["runnable"]] == [("S3", nt.KIND_CLOUD)]
    _report(root, "r1", "S1", "결과: 완료\n")
    _report(root, "r1", "H1", "결과: 일부 완료\n")  # 대조군 — 일부 완료면 S3은 막힌다
    assert nt.plan(root, (P1, P2))["runnable"] == []


def test_partial_does_not_satisfy_dependency(root: Path) -> None:
    _report(root, "r1", "S1", "결과: 일부 완료\n")
    _report(root, "r1", "H1", "결과: 완료\n")
    result = nt.plan(root, (P1, P2))
    assert result["verdict"] == "ATTENTION"
    assert result["runnable"] == []
    assert [t["task_id"] for t in result["attention"]] == ["S1"]


def test_in_progress_is_not_reopened(root: Path) -> None:
    for task_id in ("S1", "H1"):
        _report(root, "r1", task_id, "결과: 완료\n")
    # 기다림 표시가 없으면(다른 세션이 하는 중) 뒤도 열지 않는다
    _report(root, "r1", "S2", "# S2\n> 진행 중 — 자동 실행\n")
    result = nt.plan(root, (P1, P2))
    assert result["verdict"] == "ATTENTION"
    assert result["attention"][0]["status"] == nt.IN_PROGRESS
    # Kiki 머신 대기면 S2는 그대로 두고 뒤의 S3만 미리 한다(2026-12-26부터)
    _report(root, "r1", "S2", "# S2\n> 진행 중 — Kiki 머신 대기\n")
    result = nt.plan(root, (P1, P2))
    assert (result["verdict"], result["runnable"]) == ("AHEAD", [])
    assert [t["task_id"] for t in result["ahead"]] == ["S3"]


def test_only_kiki_task_runnable_waits_for_kiki(root: Path) -> None:
    _report(root, "r1", "S1", "결과: 완료\n")
    _report(root, "r1", "S2", "결과: 완료\n")
    result = nt.plan(root, (P1, P2))
    assert result["verdict"] == "WAIT_KIKI"
    assert [t["task_id"] for t in result["runnable"]] == ["H1"]


def test_phase_boundary_stops_before_next_phase(root: Path) -> None:
    for task_id in ("H1", "S1", "S2", "S3"):
        _report(root, "r1", task_id, "결과: 완료\n")
    result = nt.plan(root, (P1, P2))
    assert result["verdict"] == "BOUNDARY"
    assert result["phase"] == "2단계"
    _report(root, "r2", "S9", "결과: 완료\n")
    assert nt.plan(root, (P1, P2))["verdict"] == "ALL_DONE"


def test_next_phase_runs_once_started(root: Path) -> None:
    for task_id in ("H1", "S1", "S2", "S3"):
        _report(root, "r1", task_id, "결과: 완료\n")
    _pack(root, "p2", [*ROWS2, ("S10", "X-단계02-S10-마", 2, "S9")])
    _report(root, "r2", "S9", "결과: 완료\n")  # Kiki가 2단계를 연 뒤
    result = nt.plan(root, (P1, P2))
    assert (result["verdict"], [t["task_id"] for t in result["runnable"]]) == ("RUN", ["S10"])


# ── 미리 하기 · 이어받기(Kiki 지시 2026-12-26) ─────────────────────────────

P4 = ("4단계", "p4", "r4")
KIKI_WAIT = "# 보고\n\n> **진행 중 — Kiki 머신 대기** · 런북 있음\n"
# S1 → S2 → S3 → S4 한 줄 + S5는 S2·S3 둘 다 + 사람 작업 H1
ROWS4 = [
    ("H1", "X-단계01-H1-모집-Kiki", 1, "없음"),
    ("S1", "X-단계01-S1-가", 1, "없음"),
    ("S2", "X-단계02-S2-나", 2, "S1"),
    ("S3", "X-단계03-S3-다", 3, "S2"),
    ("S4", "X-단계04-S4-라", 4, "S3"),
    ("S5", "X-단계05-S5-마", 5, "S2, S3"),
]


def _dep_wait(ids: str) -> str:
    return f"# 보고\n\n> **진행 중 — 선행 대기({ids})** · 남은 몫: 등록\n"


@pytest.fixture()
def pack4(tmp_path: Path) -> Path:
    """S1 완료 · 나머지 미착수."""
    _pack(tmp_path, "p4", ROWS4)
    _report(tmp_path, "r4", "S1", "결과: 완료\n")
    return tmp_path


def _ids(tasks: list[dict[str, object]]) -> list[object]:
    return [t["task_id"] for t in tasks]


def test_ahead_when_only_kiki_machine_blocks(pack4: Path) -> None:
    _report(pack4, "r4", "S2", KIKI_WAIT)
    result = nt.plan(pack4, (P4,))
    # 사람 작업 H1이 열려 있어도 쉬지 않고 미리 할 작업 하나를 낸다
    assert (result["verdict"], _ids(result["ahead"])) == ("AHEAD", ["S3"])
    assert "미리 하기 S3" in nt.render(result) and "S2은 Kiki 머신 대기" in nt.render(result)


@pytest.mark.parametrize(
    "s2",
    [
        "# 보고\n> **진행 중 — 자동 실행**\n",  # 다른 세션이 하고 있다
        "결과: 일부 완료 — Kiki 머신 대기\n",  # 일부 완료는 이어서 할 작업이지 기다림이 아니다
        "결과: 실패\n\n> 진행 중 — Kiki 머신 대기\n",  # 결과 줄이 있으면 표시를 읽지 않는다
        "# 보고\n> 이 작업은 「진행 중 — Kiki 머신 대기」가 될 수 있다\n",  # 줄 가운데 글
        _dep_wait("S1"),
        # 머리는 하는 중인데 본문에 옛 상태 줄이 남았다
        "# 보고\n> **진행 중 — 자동 실행**\n\n## 이력\n> 진행 중 — Kiki 머신 대기\n",
    ],
)
def test_no_ahead_unless_dependency_waits_for_kiki_machine(pack4: Path, s2: str) -> None:
    _report(pack4, "r4", "S2", s2)
    result = nt.plan(pack4, (P4,))
    assert result["ahead"] == [] and result["verdict"] != "AHEAD"


def test_ahead_needs_every_open_dependency_to_wait(pack4: Path) -> None:
    # S5의 선행은 S2(Kiki 머신 대기)·S3(미착수) — S3이 남아 있으니 S5는 미리 할 작업이 아니다
    _report(pack4, "r4", "S2", KIKI_WAIT)
    _report(pack4, "r4", "S4", KIKI_WAIT)
    _report(pack4, "r4", "S3", "결과: 일부 완료\n")
    assert nt.plan(pack4, (P4,))["ahead"] == []


def test_ahead_stops_one_step_ahead(pack4: Path) -> None:
    """미리 한 작업(선행 대기)의 뒤는 열지 않는다."""
    _report(pack4, "r4", "S2", KIKI_WAIT)
    _report(pack4, "r4", "S3", _dep_wait("S2"))
    result = nt.plan(pack4, (P4,))
    assert (result["verdict"], result["ahead"], result["resume"]) == ("WAIT_KIKI", [], [])
    _report(pack4, "r4", "H1", "결과: 중단\n")
    assert nt.plan(pack4, (P4,))["verdict"] == "ATTENTION"
    assert "주의 S3 (진행 중) — 선행 대기(S2)" in nt.render(nt.plan(pack4, (P4,)))


def test_ahead_is_one_task_and_never_a_runnable_one(pack4: Path) -> None:
    # S6은 S7보다 단계가 빠르다 — 후보가 둘이면 단계·번호 순서의 첫 하나만
    rows = [*ROWS4[:3], ("S7", "X-단계07-S7-사", 7, "S2"), ("S6", "X-단계06-S6-바", 6, "S2")]
    _pack(pack4, "p4", rows)
    result = nt.plan(pack4, (P4,))  # S2가 아직 열 수 있는 작업이다
    assert (result["verdict"], result["ahead"]) == ("RUN", [])
    _report(pack4, "r4", "S2", KIKI_WAIT)
    assert _ids(nt.plan(pack4, (P4,))["ahead"]) == ["S6"]


def test_ahead_never_picks_kiki_task(tmp_path: Path) -> None:
    rows = [("S1", "X-단계01-S1-가", 1, "없음"), ("H2", "X-단계02-H2-나-Kiki", 2, "S1")]
    _pack(tmp_path, "p4", rows)
    _report(tmp_path, "r4", "S1", KIKI_WAIT)
    result = nt.plan(tmp_path, (P4,))
    assert (result["verdict"], result["ahead"]) == ("ATTENTION", [])


def test_new_task_comes_before_ahead(pack4: Path) -> None:
    _pack(pack4, "p4", [*ROWS4, ("S9", "X-단계09-S9-바", 9, "S1")])
    _report(pack4, "r4", "S2", KIKI_WAIT)
    result = nt.plan(pack4, (P4,))
    assert (result["verdict"], _ids(result["ahead"])) == ("RUN", ["S3"])


def test_work_in_progress_comes_before_ahead(pack4: Path) -> None:
    """이어서 할 일부 완료 작업이 있으면 미리 하기보다 먼저다(판정이 AHEAD로 덮이지 않는다)."""
    _pack(pack4, "p4", [*ROWS4, ("S9", "X-단계09-S9-바", 9, "S1")])
    _report(pack4, "r4", "S2", KIKI_WAIT)
    _report(pack4, "r4", "H1", "결과: 중단\n")
    _report(pack4, "r4", "S9", "결과: 일부 완료\n")
    assert nt.plan(pack4, (P4,))["verdict"] == "ATTENTION"


@pytest.mark.parametrize("closed", ["결과: 완료\n", "결과: 중단 (Kiki 결정)\n"])
def test_resume_when_dependency_closed(pack4: Path, closed: str) -> None:
    _report(pack4, "r4", "S2", closed)
    _report(pack4, "r4", "S3", _dep_wait("S2"))
    result = nt.plan(pack4, (P4,))
    assert (result["verdict"], _ids(result["resume"])) == ("RUN", ["S3"])
    assert "판정 go를 먼저 확인" in nt.render(result)


@pytest.mark.parametrize("s2", [KIKI_WAIT, "결과: 일부 완료\n"])
def test_no_resume_while_dependency_open(pack4: Path, s2: str) -> None:
    _report(pack4, "r4", "S2", s2)
    _report(pack4, "r4", "S3", _dep_wait("S2"))
    assert nt.plan(pack4, (P4,))["resume"] == []


def test_resume_checks_both_report_and_table(pack4: Path) -> None:
    _report(pack4, "r4", "S2", "결과: 완료\n")
    _report(pack4, "r4", "S3", KIKI_WAIT)
    # 보고에는 S2만 적혔지만 표의 선행 S3이 남았다
    _report(pack4, "r4", "S5", _dep_wait("S2"))
    assert nt.plan(pack4, (P4,))["resume"] == []
    # 표의 선행은 끝났지만 보고에 적은 S4가 남았다
    _report(pack4, "r4", "S3", "결과: 완료\n")
    _report(pack4, "r4", "S5", _dep_wait("S2, S4"))
    assert nt.plan(pack4, (P4,))["resume"] == []
    _report(pack4, "r4", "S4", "결과: 완료\n")
    assert _ids(nt.plan(pack4, (P4,))["resume"]) == ["S5"]


@pytest.mark.parametrize("ids", ["S99", "", "S2, "])
def test_unknown_waiting_id_is_refused(pack4: Path, ids: str) -> None:
    _report(pack4, "r4", "S3", _dep_wait(ids))
    with pytest.raises(nt.NextTaskError, match="선행 대기"):
        nt.plan(pack4, (P4,))


@pytest.mark.parametrize(
    "readme",
    [
        "# 표 없음\n",
        _HEAD + "\n",  # 머리줄만 — 0줄
        _HEAD + "| 번호아님 | X | 1 | 순차 | 없음 | 없음 |\n",
        _HEAD + "| S1 | X | 첫째 | 순차 | 없음 | 없음 |\n",
    ],
)
def test_parse_table_refuses_bad_readme(tmp_path: Path, readme: str) -> None:
    f = tmp_path / "README.md"
    f.write_text(readme, encoding="utf-8")
    with pytest.raises(nt.NextTaskError):
        nt.parse_table(f)


def test_plan_refuses_missing_instruction_file_and_unknown_dep(tmp_path: Path) -> None:
    _pack(tmp_path, "p1", [("S1", "X-S1-가", 1, "없음")])
    (tmp_path / "p1" / "단계01_순차" / "X-S1-가.md").unlink()
    with pytest.raises(nt.NextTaskError, match="0개"):
        nt.plan(tmp_path, (P1,))
    _pack(tmp_path, "q1", [("S1", "X-S1-가", 1, "S99")])
    with pytest.raises(nt.NextTaskError, match="S99"):
        nt.plan(tmp_path, (("1단계", "q1", "r1"),))


def test_main_json_and_refusal(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # 성공 경로는 실제 저장소(기본 묶음 경로), 거부 경로는 묶음이 없는 빈 폴더
    assert nt.main(["--root", str(nt.REPO), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] in nt.VERDICTS
    assert nt.main(["--root", str(tmp_path)]) == 2
    assert "NEXT_TASK_REFUSED" in capsys.readouterr().err


def test_real_repository_packs_parse() -> None:
    """실제 저장소의 1~4단계 묶음(+1·3단계 반복 회차)을 전부 읽는다(표·파일·선행이 맞물리는지)."""
    total = 0
    for phase, prompts, reports in nt.PACKS:
        tasks = nt.load_pack(nt.REPO, phase, prompts, reports)
        # 반복 회차는 10개(1단계 · GOLD-42)·11개(3단계 · GOLD-48)다 — 나머지 단계는 20개 이상
        floor = 10 if phase.endswith("반복") else 20
        assert len(tasks) >= floor, f"{phase} 작업 {len(tasks)}개 — 스캔 실패"
        total += len(tasks)
    assert total >= 100
    assert [p for p, _, _ in nt.PACKS] == [
        "1단계",
        "1단계 반복",
        "2단계",
        "3단계",
        "3단계 반복",
        "4단계",
    ]
    assert nt.plan(nt.REPO)["verdict"] in nt.VERDICTS
