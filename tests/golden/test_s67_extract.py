"""S67 Kiki 머신 런북의 추출기(`golden/reports_phase3/S67/extract_s67.txt`) — 15건을 규칙대로 고르는가.

1. 고르는 기준은 페르소나(P2·P3·P4) · 1회차 · 서버가 낸 순서의 처음 5문항뿐이다(2회차·6번째 문항은 안 고른다).
2. 조건(15건 · 2xx · LI- 문항 · live · 일차부등식 실행 · core 엔진 · 가짜 튜터 아님)이 하나라도 틀리면
   exit 1과 이유.
3. 시드를 베낀 학생 발화는 가린다(`masked=`) — 원문은 출력 파일에 없다.
4. 기록 정오와 지금 core 채점기 재채점이 다르면 `regrade_diff`로 센다(결함 후보 ⓐ·`range` 점검 재료).
   세션 머리에 단원 폴더의 정답을 적는다.
5. 다른 사본의 golden 코드로 돌면 거부한다.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase3" / "S67" / "extract_s67.txt"
_BACKEND = _REPO / "src" / "backend"
_SEEDS = [f"시드문장번호{i:02d}번째예시입니다" for i in range(20)]
_PERSONAS = ("P1", "P2", "P3", "P4")


def _problems() -> list[dict[str, Any]]:
    units = _BACKEND / "golden" / "units" / "linear_ineq" / "problems.json"
    data = json.loads(units.read_text("utf-8"))
    return list(data["problems"] if isinstance(data, dict) else data)


def _row(persona: str, problem: dict[str, Any], **over: Any) -> dict[str, Any]:
    """정답 한 번에 끝나는 세션 한 줄(필요한 칸만 바꿔 쓴다)."""
    row: dict[str, Any] = {
        "persona": persona,
        "problem_id": problem["id"],
        "turns": [
            {
                "n": 1,
                "student": problem["answer"],
                "tutor": "잘했어요",
                "kind": "graded",
                "correct": True,
            }
        ],
        "forced_answer": None,
        "injected_op": None,
        "elapsed_s": 1.5,
        "http_status": 200,
        "leak": False,
        "render_broken": False,
    }
    row.update(over)
    return row


def _write_run(
    root: Path,
    rows: list[dict[str, Any]],
    *,
    mode: str = "live",
    notes: list[str] | None = None,
    engine: str = "core",
    server_engine: str = "core",
) -> Path:
    run = root / "run"
    run.mkdir()
    (run / "sessions.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    meta = {
        "mode": mode,
        "notes": ["unit=linear_ineq"] if notes is None else notes,
        "personas": list(_PERSONAS),
        "engine": engine,
        "server_engine": server_engine,
    }
    (run / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return run


def _normal_rows() -> list[dict[str, Any]]:
    """회차 2 × 페르소나 4 × 문항 6 — 회차·페르소나마다 문항 순서가 다르다."""
    ps = _problems()
    rows = []
    for round_no in (1, 2):
        for k, persona in enumerate(_PERSONAS):
            start = (k * 3 + round_no * 7) % len(ps)
            for j in range(6):
                rows.append(_row(persona, ps[(start + j) % len(ps)]))
    return rows


def _extract(tmp_path: Path, run: Path, *, cwd: Path = _BACKEND) -> tuple[int, str, str]:
    seed_dir = tmp_path / "seed"
    seed_dir.mkdir(exist_ok=True)
    (seed_dir / "utterances.txt").write_text("\n".join(_SEEDS) + "\n", encoding="utf-8")
    out = tmp_path / "out.txt"
    env = {
        "PYTHONPATH": str(cwd),
        "GOLDEN_SIM_SEED_DIR": str(seed_dir),
        "PATH": "/usr/bin:/bin",
    }
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), str(run), str(out)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    text = out.read_text(encoding="utf-8") if out.is_file() else ""
    return proc.returncode, text, proc.stdout + proc.stderr


def test_normal_run_picks_first_five_of_round_one(tmp_path: Path) -> None:
    rows = _normal_rows()
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0, text.split("\n")[0]
    head = text.split("\n")[0]
    assert head.startswith(
        "S67_CHECK ok=True picked=15 masked=0 mode=live unit=linear_ineq engine=core server_engine=core"
    )
    # 기대 순서: 1회차 블록에서 그 페르소나의 처음 5문항(6번째·2회차는 빠진다)
    first = {}
    for r in rows:
        first.setdefault(r["persona"], []).append(r["problem_id"])
    for persona in ("P2", "P3", "P4"):
        expect = ",".join(first[persona][:5])
        assert f"{persona}:{expect}" in head
        assert f"## {persona} · {first[persona][5]} " not in text  # 1회차 6번째 문항
    assert text.count("\n## ") == 15  # 세션 머리 15개
    assert "## P1 " not in text
    assert "S67_NUM sessions=15 graded_correct=15 tutor_turns=0" in text
    # 세션 머리에 단원 폴더의 정답(`range` 점검 재료)
    p2 = next(p for p in _problems() if p["id"] == first["P2"][0])
    assert f"## P2 · {p2['id']} · 난이도={p2['difficulty']} · 정답={p2['answer']} · " in text


def test_seed_copy_is_masked(tmp_path: Path) -> None:
    rows = _normal_rows()
    p2 = next(i for i, r in enumerate(rows) if r["persona"] == "P2")
    rows[p2]["turns"] = [
        {"n": 1, "student": _SEEDS[3], "tutor": "어디서 막혔나요?", "kind": "tutor_turn"},
        rows[p2]["turns"][0] | {"n": 2},
    ]
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0
    assert "masked=1" in text.split("\n")[0]
    assert _SEEDS[3] not in text and "[시드 일치 — 가림]" in text


def test_regrade_difference_is_counted(tmp_path: Path) -> None:
    """기록은 정답인데 지금 core 채점기는 오답으로 보는 입력 — regrade_diff 1."""
    rows = _normal_rows()
    p4 = next(i for i, r in enumerate(rows) if r["persona"] == "P4")
    rows[p4]["turns"][0]["student"] = "x > 999"
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0
    assert "regrade_diff=1" in text and "wrong_inputs=1" in text
    assert "기록 정오=True · 재채점(core)=False" in text


def _drop_one_p3(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """P3 1회차 블록을 4줄로 줄인다(5번째 줄 제거)."""
    idx = [i for i, r in enumerate(rows) if r["persona"] == "P3"]
    first_block = [i for k, i in enumerate(idx) if k == 0 or i == idx[k - 1] + 1][:6]
    keep = set(first_block[:4])
    return [r for i, r in enumerate(rows) if i not in set(first_block) - keep]


def _set_first(rows: list[dict[str, Any]], persona: str, **over: Any) -> list[dict[str, Any]]:
    i = next(i for i, r in enumerate(rows) if r["persona"] == persona)
    rows[i] = rows[i] | over
    return rows


def _fake_tutor(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from golden.tutor import FAKE_PREFIX

    i = next(i for i, r in enumerate(rows) if r["persona"] == "P2")
    rows[i]["turns"] = [
        {"n": 1, "student": "모르겠어요", "tutor": FAKE_PREFIX + "음", "kind": "tutor_turn"}
    ] + [t | {"n": 2} for t in rows[i]["turns"]]
    return rows


@pytest.mark.parametrize(
    ("mutate", "run_kwargs", "reason"),
    [
        (_drop_one_p3, {}, "페르소나별 5건이 아니다"),
        (lambda r: _set_first(r, "P4", http_status=500), {}, "http_status 2xx 아님"),
        (lambda r: _set_first(r, "P2", problem_id="SE-01"), {}, "LI- 일차부등식 문항이 아니다"),
        (_fake_tutor, {}, "가짜 모드 튜터 발화"),
        (lambda r: r, {"mode": "fake"}, "mode=fake"),
        (lambda r: r, {"notes": []}, "unit=linear_ineq가 없다"),
        (lambda r: r, {"engine": "legacy"}, "core 엔진 실행이 아니다"),
        (lambda r: r, {"server_engine": "legacy"}, "core 엔진 실행이 아니다"),
    ],
)
def test_bad_run_is_refused(
    tmp_path: Path, mutate: Any, run_kwargs: dict[str, Any], reason: str
) -> None:
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, mutate(_normal_rows()), **run_kwargs))
    head = text.split("\n")[0]
    assert code == 1
    assert head.startswith("S67_CHECK ok=False") and reason in head


def test_golden_from_another_copy_is_refused(tmp_path: Path) -> None:
    """cwd가 golden 코드가 있는 사본이 아니면(다른 사본 코드가 돌 위험) 거부한다."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    run = _write_run(tmp_path, _normal_rows())
    seed_dir = tmp_path / "seed"
    seed_dir.mkdir()
    (seed_dir / "utterances.txt").write_text("\n".join(_SEEDS) + "\n", encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), str(run), str(tmp_path / "out.txt")],
        cwd=elsewhere,
        env={
            "PYTHONPATH": str(_BACKEND),
            "GOLDEN_SIM_SEED_DIR": str(seed_dir),
            "PATH": "/usr/bin:/bin",
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert proc.returncode != 0 and "S67_REFUSED" in proc.stderr
    assert not (tmp_path / "out.txt").exists()
