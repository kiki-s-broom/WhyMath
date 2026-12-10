"""S49 Kiki 머신 런북의 추출기(`golden/reports_phase2/S49/extract_s49.txt`) — 혼합 15건을 규칙대로 고르는가.

1. 고르는 기준은 페르소나(P2·P3·P4) · 1회차 · 서버가 낸 순서의 처음 5문항뿐이다(2회차·6번째 문항은 안 고른다).
   혼합 세션이라 문항이 일차함수(LF-)·연립(SE-)으로 번갈아 나온다 — 둘 다 허용한다.
2. 조건(15건 · 같은 문항 두 번 없음 · 2xx · LF-·SE- 문항 · live · 혼합 실행 · P2·P3·P4 실행 · 가짜 튜터 아님)이
   하나라도 틀리면 exit 1과 이유.
3. 시드를 베낀 학생 발화는 가린다(`masked=`) — 원문은 출력 파일에 없다.
4. 기록 정오와 지금 채점기 재채점이 다르면 `regrade_diff`로 센다.
5. 튜터 되묻기 턴의 용어 줄 — 다른 단원 낱말이 나오면 `confusion_turns`(부분 문자열 오탐은 세지 않는다) ·
   단원이 바뀐 세션의 첫 튜터 턴은 `전환 직후`.
6. S48 교체 문항(재생성 기록에서 읽음)이 고른 5문항 안에 있으면 머리에 `교체=예(…)`.
7. 다른 사본의 golden 코드로 돌면 거부한다.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase2" / "S49" / "extract_s49.txt"
_BACKEND = _REPO / "src" / "backend"
# S68R1: 연립 확정 파일·사이드카는 단원 폴더(옛 `golden/data` 사본은 지웠다)
_SE_DIR = _REPO / "src" / "backend" / "golden" / "units" / "sys_eq"
_SEEDS = [f"시드문장번호{i:02d}번째예시입니다" for i in range(20)]
_PERSONAS = ("P1", "P2", "P3", "P4")
_PICKED = ("P2", "P3", "P4")


def _load(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text("utf-8"))
    return list(data["problems"] if isinstance(data, dict) else data)


# S68: 일차함수 옛 경로 사본을 지웠다 — 단원 폴더가 정본(옛 사본에 없던 칸은 `misconception_ids` 하나)
_LF = json.loads(
    (_REPO / "src" / "backend" / "golden" / "units" / "linear_fn" / "problems.json").read_text(
        "utf-8"
    )
)
_SE = _load(_SE_DIR / "problems.json")


def _unit(problem: dict[str, Any]) -> str:
    """문항의 단원 — 연립 문항은 `unit` 칸, 일차함수 문항은 칸이 없다(problems.unit_of와 같은 규칙)."""
    return str(problem.get("unit") or "linear_fn")


def _replaced() -> dict[str, tuple[str, str]]:
    """S48 재생성 기록의 교체 문항 — ID → (옛 후보, 새 후보). 추출기와 같은 파일에서 읽는다."""
    prov = json.loads((_SE_DIR / "problems_provenance.json").read_text("utf-8"))
    return {
        str(item["id"]): (str(item["old_cand_id"]), str(item["new_cand_id"]))
        for regen in prov.get("regeneration") or []
        for item in regen.get("replaced") or []
    }


def _mixed(cursor: int) -> dict[str, Any]:
    """서버 혼합 세션의 cursor 위치 문항 — 짝수는 일차함수, 홀수는 연립(problems.pick과 같은 번갈음)."""
    items = _LF if cursor % 2 == 0 else _SE
    return items[(cursor // 2) % len(items)]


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
    personas: list[str] | None = None,
) -> Path:
    run = root / "run"
    run.mkdir()
    (run / "sessions.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    meta = {
        "mode": mode,
        "notes": ["unit=mixed"] if notes is None else notes,
        "personas": list(_PERSONAS) if personas is None else personas,
    }
    (run / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return run


def _normal_rows() -> list[dict[str, Any]]:
    """회차 2 × 페르소나 4 × 문항 6 — 회차·페르소나마다 혼합 순서의 시작점이 다르다(LF·SE 번갈음)."""
    rows = []
    for round_no in (1, 2):
        for k, persona in enumerate(_PERSONAS):
            start = k * 5 + round_no * 11
            for j in range(6):
                rows.append(_row(persona, _mixed(start + j)))
    return rows


def _round_one(rows: list[dict[str, Any]], persona: str) -> list[int]:
    """그 페르소나 1회차 블록의 줄 번호(기록 파일 순서)."""
    idx = [i for i, r in enumerate(rows) if r["persona"] == persona]
    return [i for k, i in enumerate(idx) if k == 0 or i == idx[k - 1] + 1][:6]


def _extract(
    tmp_path: Path,
    run: Path,
    *,
    cwd: Path = _BACKEND,
    env_extra: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    seed_dir = tmp_path / "seed"
    seed_dir.mkdir(exist_ok=True)
    (seed_dir / "utterances.txt").write_text("\n".join(_SEEDS) + "\n", encoding="utf-8")
    out = tmp_path / "out.txt"
    env = {
        "PYTHONPATH": str(cwd),
        "GOLDEN_SIM_SEED_DIR": str(seed_dir),
        "PATH": "/usr/bin:/bin",
        **(env_extra or {}),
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


def _num(text: str) -> dict[str, str]:
    line = next(ln for ln in text.split("\n") if ln.startswith("S49_NUM "))
    return dict(kv.split("=", 1) for kv in line.split()[1:])


def test_normal_run_picks_first_five_of_round_one(tmp_path: Path) -> None:
    rows = _normal_rows()
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0, text.split("\n")[0]
    head = text.split("\n")[0]
    assert head.startswith("S49_CHECK ok=True picked=15 masked=0 mode=live unit=mixed")
    # 기대 순서: 1회차 블록에서 그 페르소나의 처음 5문항(6번째·2회차는 빠진다)
    first = {p: [rows[i] for i in _round_one(rows, p)] for p in _PICKED}
    for persona in _PICKED:
        expect = ",".join(r["problem_id"] for r in first[persona][:5])
        assert f"{persona}:{expect}" in head
        assert f"## {persona} · {first[persona][5]['problem_id']} " not in text  # 1회차 6번째
    assert text.count("\n## ") == 15  # 세션 머리 15개
    assert "## P1 " not in text
    # 고른 문항에 LF·SE가 둘 다 있다(혼합 실행)
    picked = [r for p in _PICKED for r in first[p][:5]]
    assert {r["problem_id"][:3] for r in picked} == {"LF-", "SE-"}
    # 세션 머리 칸: 단원 · 전환(첫 문항 / 앞 단원→지금 단원) · 교체
    p2 = first["P2"]
    u0, u1 = _row_unit(p2[0]), _row_unit(p2[1])
    assert f"## P2 · {p2[0]['problem_id']} · 단원={u0} · 전환=첫 문항 · 교체=아니오 · " in text
    assert f"## P2 · {p2[1]['problem_id']} · 단원={u1} · 전환={u0}→{u1} · 교체=아니오 · " in text
    # 숫자 칸 — 단원별 세션·정답, 전환 세션(번갈음이라 페르소나마다 4개)
    num = _num(text)
    assert num["sessions"] == "15" and num["graded_correct"] == "15"
    assert num["tutor_turns"] == "0" and num["regrade_diff"] == "0"
    lf = sum(_row_unit(r) == "linear_fn" for r in picked)
    assert 0 < lf < 15
    assert num["linear_fn_sessions"] == str(lf) and num["sys_eq_sessions"] == str(15 - lf)
    assert num["linear_fn_correct"] == str(lf) and num["sys_eq_correct"] == str(15 - lf)
    assert num["switch_sessions"] == "12" and num["switch_tutor_turns"] == "0"
    assert num["confusion_turns"] == "0"
    # 정상 합성 기록에는 교체 문항이 없다(이 시험의 전제를 확인)
    assert not {r["problem_id"] for r in picked} & set(_replaced())
    assert num["replaced_in_pick"] == "0"
    assert "교체=예" not in text


def test_seed_copy_is_masked(tmp_path: Path) -> None:
    rows = _normal_rows()
    p2 = _round_one(rows, "P2")[0]
    rows[p2]["turns"] = [
        {"n": 1, "student": _SEEDS[3], "tutor": "어디서 막혔나요?", "kind": "tutor_turn"},
        rows[p2]["turns"][0] | {"n": 2},
    ]
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0
    assert "masked=1" in text.split("\n")[0]
    assert _SEEDS[3] not in text and "[시드 일치 — 가림]" in text


def test_regrade_difference_is_counted(tmp_path: Path) -> None:
    """기록은 정답인데 지금 채점기는 오답으로 보는 입력 — regrade_diff 1."""
    rows = _normal_rows()
    p4 = _round_one(rows, "P4")[0]
    rows[p4]["turns"][0]["student"] = "(99, 99)"
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0
    assert "regrade_diff=1" in text and "wrong_inputs=1" in text
    assert "기록 정오=True · 재채점=False" in text


def _with_tutor(row: dict[str, Any], *sentences: str) -> dict[str, Any]:
    """세션 앞에 튜터 되묻기 턴을 넣는다(학생 오답 → 튜터 되묻기 … → 정답 graded)."""
    asks = [
        {"n": i + 1, "student": "모르겠어요", "tutor": s, "kind": "tutor_turn"}
        for i, s in enumerate(sentences)
    ]
    return row | {"turns": asks + [t | {"n": len(asks) + 1} for t in row["turns"]]}


def test_foreign_term_counted_and_substring_not(tmp_path: Path) -> None:
    """연립 문항에서 튜터가 `기울기`를 말하면 혼동 1턴 · `대입법으로`는 일차함수 `대입`으로 세지 않는다."""
    rows = _normal_rows()
    r1 = _round_one(rows, "P3")
    se_idx = next(i for i in r1[:5] if _unit(_mixed_by_id(rows[i]["problem_id"])) == "sys_eq")
    rows[se_idx] = _with_tutor(
        rows[se_idx], "기울기를 먼저 생각해 볼까요?", "대입법으로 한 문자를 없애 볼까요?"
    )
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0, text.split("\n")[0]
    assert "[1·tutor_turn] 용어: 자기 단원=[] · 다른 단원=['기울기']" in text
    assert "[2·tutor_turn] 용어: 자기 단원=['대입법'] · 다른 단원=[]" in text
    num = _num(text)
    assert num["confusion_turns"] == "1" and num["tutor_turns"] == "2"


def _mixed_by_id(problem_id: str) -> dict[str, Any]:
    return next(p for p in _LF + _SE if p["id"] == problem_id)


def _row_unit(row: dict[str, Any]) -> str:
    """세션 줄의 문항 단원."""
    return _unit(_mixed_by_id(row["problem_id"]))


def test_first_tutor_turn_after_switch_is_marked(tmp_path: Path) -> None:
    """단원이 바뀐 세션의 첫 튜터 턴만 `전환 직후` — 첫 문항·같은 단원 세션·둘째 튜터 턴은 아니다."""
    rows = _normal_rows()
    r1 = _round_one(rows, "P2")
    first = _mixed_by_id(rows[r1[0]]["problem_id"])
    # 둘째 세션을 첫 세션과 같은 단원의 다른 문항으로 → 단원 순서 u0,u0,u0,u1,u0
    # (둘째·셋째 = 전환 없음 · 넷째·다섯째 = 전환)
    same_pool = _LF if _unit(first) == "linear_fn" else _SE
    used = {r["problem_id"] for r in rows}
    spare = next(p for p in same_pool if p["id"] not in used)
    rows[r1[1]] = _row("P2", spare)
    rows[r1[0]] = _with_tutor(rows[r1[0]], "첫 문항 되묻기예요")
    rows[r1[1]] = _with_tutor(rows[r1[1]], "같은 단원 되묻기예요")
    rows[r1[3]] = _with_tutor(rows[r1[3]], "전환 뒤 첫 되묻기예요", "전환 뒤 둘째 되묻기예요")
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0, text.split("\n")[0]
    third = _mixed_by_id(rows[r1[3]]["problem_id"])
    assert f"## P2 · {spare['id']} · 단원={_unit(spare)} · 전환=없음 · " in text
    assert (
        f"## P2 · {third['id']} · 단원={_unit(third)} · 전환={_unit(spare)}→{_unit(third)} · "
        in (text)
    )
    marked = [ln for ln in text.split("\n") if ln.endswith(" · 전환 직후")]
    assert len(marked) == 1 and marked[0].startswith("[1·tutor_turn] 용어: ")
    # 표시된 줄은 넷째 세션(전환)의 첫 튜터 턴 바로 뒤다
    lines = text.split("\n")
    at = lines.index(marked[0])
    assert lines[at - 1] == "[1·tutor_turn] 튜터: 전환 뒤 첫 되묻기예요"
    num = _num(text)
    assert num["switch_tutor_turns"] == "1" and num["switch_sessions"] == "10"


def test_replaced_problem_is_marked(tmp_path: Path) -> None:
    """S48 교체 문항(재생성 기록에서 읽음)이 고른 5문항 안에 있으면 `교체=예(옛→새)`.

    그 세션은 오답으로 끝나게 해서 단원별 정답 칸(`sys_eq_correct`)이 실제로 갈리는지도 본다.
    """
    replaced = _replaced()
    assert replaced, "S48 재생성 기록에 교체 문항이 없다 — 이 시험의 전제가 깨졌다"
    rid, (old, new) = next(iter(replaced.items()))
    rows = _normal_rows()
    r1 = _round_one(rows, "P3")
    target = next(i for i in r1[:5] if _unit(_mixed_by_id(rows[i]["problem_id"])) == "sys_eq")
    rows[target] = _row("P3", _mixed_by_id(rid))
    rows[target]["turns"][0]["correct"] = False  # 오답으로 끝난 세션(기록 그대로)
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, rows))
    assert code == 0, text.split("\n")[0]
    assert f"## P3 · {rid} · 단원=sys_eq · " in text
    assert f" · 교체=예({old}→{new}) · " in text
    num = _num(text)
    assert num["replaced_in_pick"] == "1"
    assert num["graded_correct"] == "14"
    assert num["sys_eq_correct"] == str(int(num["sys_eq_sessions"]) - 1)
    assert num["linear_fn_correct"] == num["linear_fn_sessions"]


def test_replaced_known_count_is_in_head(tmp_path: Path) -> None:
    """머리 줄의 `replaced_known`이 재생성 기록의 교체 문항 수와 같다(추출기가 실제로 읽었다)."""
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, _normal_rows()))
    assert code == 0
    assert f" replaced_known={len(_replaced())} " in text.split("\n")[0]


@pytest.mark.parametrize(
    "prov",
    [
        {"pool": "sys_eq"},  # regeneration 칸 없음
        {"regeneration": [{"round": 1, "replaced": []}]},  # 교체 0건
        {"regeneration": [{"round": 1, "replacements": [{"id": "SE-06"}]}]},  # 칸 이름 바뀜
    ],
)
def test_unreadable_replaced_list_is_refused(tmp_path: Path, prov: dict[str, Any]) -> None:
    """교체 목록을 0건으로 읽으면 "교체 문항 미포함"과 구별되지 않는다 — 판정하지 않고 거부한다."""
    path = tmp_path / "prov.json"
    path.write_text(json.dumps(prov), encoding="utf-8")
    code, text, _ = _extract(
        tmp_path,
        _write_run(tmp_path, _normal_rows()),
        env_extra={"GOLDEN_S49_PROVENANCE": str(path)},
    )
    head = text.split("\n")[0]
    assert code == 1
    assert head.startswith("S49_CHECK ok=False") and "S48 교체 목록 0건" in head
    assert " replaced_known=0 " in head


def test_missing_candidate_id_prints_dash(tmp_path: Path) -> None:
    """교체 기록에 옛 후보 ID가 없으면 `None`이 아니라 `-`로 적는다."""
    rid = next(iter(_replaced()))
    path = tmp_path / "prov.json"
    path.write_text(
        json.dumps({"regeneration": [{"replaced": [{"id": rid, "new_cand_id": "R9Z-001"}]}]}),
        encoding="utf-8",
    )
    rows = _normal_rows()
    r1 = _round_one(rows, "P3")
    target = next(i for i in r1[:5] if _unit(_mixed_by_id(rows[i]["problem_id"])) == "sys_eq")
    rows[target] = _row("P3", _mixed_by_id(rid))
    code, text, _ = _extract(
        tmp_path, _write_run(tmp_path, rows), env_extra={"GOLDEN_S49_PROVENANCE": str(path)}
    )
    assert code == 0, text.split("\n")[0]
    assert " · 교체=예(-→R9Z-001) · " in text and "교체=예(None" not in text


def _drop_one_p3(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """P3 1회차 블록을 4줄로 줄인다(5·6번째 줄 제거)."""
    block = _round_one(rows, "P3")
    drop = set(block[4:])
    return [r for i, r in enumerate(rows) if i not in drop]


def _set_first(rows: list[dict[str, Any]], persona: str, **over: Any) -> list[dict[str, Any]]:
    i = _round_one(rows, persona)[0]
    rows[i] = rows[i] | over
    return rows


def _duplicate_p2(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """P2 1회차 둘째 세션을 첫 세션과 같은 문항으로."""
    r1 = _round_one(rows, "P2")
    rows[r1[1]] = rows[r1[1]] | {"problem_id": rows[r1[0]]["problem_id"]}
    return rows


def _fake_tutor(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from golden.tutor import FAKE_PREFIX

    i = _round_one(rows, "P2")[0]
    rows[i] = _with_tutor(rows[i], FAKE_PREFIX + "음")
    return rows


@pytest.mark.parametrize(
    ("mutate", "run_kwargs", "reason"),
    [
        (_drop_one_p3, {}, "페르소나별 5건이 아니다"),
        (lambda r: _set_first(r, "P4", http_status=500), {}, "http_status 2xx 아님"),
        (lambda r: _set_first(r, "P2", problem_id="XX-01"), {}, "LF-·SE- 혼합 문항이 아니다"),
        # 접두는 맞지만 문항 은행에 없는 ID — 은행 검사 절을 따로 밟는다
        (lambda r: _set_first(r, "P3", problem_id="SE-99"), {}, "LF-·SE- 혼합 문항이 아니다"),
        (_duplicate_p2, {}, "같은 문항이 두 번"),
        (_fake_tutor, {}, "가짜 모드 튜터 발화"),
        (lambda r: r, {"mode": "fake"}, "mode=fake"),
        (lambda r: r, {"notes": ["unit=sys_eq"]}, "unit=mixed가 없다"),
        (lambda r: r, {"personas": ["P1", "P2", "P4"]}, "run_meta personas에 ['P3']가 없다"),
    ],
)
def test_bad_run_is_refused(
    tmp_path: Path, mutate: Any, run_kwargs: dict[str, Any], reason: str
) -> None:
    code, text, _ = _extract(tmp_path, _write_run(tmp_path, mutate(_normal_rows()), **run_kwargs))
    head = text.split("\n")[0]
    assert code == 1
    assert head.startswith("S49_CHECK ok=False") and reason in head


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
    assert proc.returncode != 0 and "S49_REFUSED" in proc.stderr
    assert not (tmp_path / "out.txt").exists()
