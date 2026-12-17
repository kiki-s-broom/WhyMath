"""S52 Kiki 머신 런북의 추출기(`golden/reports_phase2/S52/extract_s52.txt`) — 20건·궤적을 규칙대로 만드는가.

1. 문항 고르기 규칙은 ID·난이도·재생성 기록만 본다(S44가 읽은 SE-01~05 제외 · 교체 문항 먼저 ·
   난이도 칸 {1:1, 2:2, 3:2}를 첫 ID → 끝 ID로). 지금 파일이면 SE-06·SE-09·SE-22·SE-23·SE-30.
2. 페르소나(P2·P3·P4·P5) · 1회차만 고른다(2회차·P1은 안 고른다).
3. 조건(20건 · 2xx · 연립 은행 문항 · live · 연립 실행 · 실행 페르소나)이 하나라도 틀리면 exit 1과 이유.
4. 궤적 검산 — 1회차 판정 순서대로 simple·bkt를 다시 계산해 섀도 값과 맞춘다(한 칸이라도 다르면 거부).
5. 튜터 대체 문장(FAKE_PREFIX 접두)은 run_meta의 degraded_tutor_turns 이하면 표시하고 통과, 넘으면 거부.
6. 시드를 베낀 학생 발화는 가린다 · 다른 사본의 golden 코드로 돌면 거부한다.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

# S68: 단원별 bkt_initial(unit)·update(…, unit)를 지웠다 — 세 단원 값이 같아 core 상수가 정본
from golden.content.review import _dump_problems
from golden.core import mastery as core_mastery
from golden.tutor import FAKE_PREFIX

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase2" / "S52" / "extract_s52.txt"
_BACKEND = _REPO / "src" / "backend"
_SEEDS = [f"시드문장번호{i:02d}번째예시입니다" for i in range(20)]
_PERSONAS = ("P1", "P2", "P3", "P4", "P5")
_EXPECT_PICK = "SE-06,SE-09,SE-22,SE-23,SE-30"
# 손으로 옮긴 값 — 옛 whymath_backend.l2.bkt를 S31 제안값(0.2·0.3·0.2·0.1)으로 불러 얻은 첫 정답 갱신
# (S51 보고 특성화 줄). 연립 설정은 지금 일차함수 값 그대로라 같은 숫자다.
_FIRST_CORRECT_BKT = 0.6705882352941176


_UNITS_DIR = _REPO / "src" / "backend" / "golden" / "units"


def _legacy_units(root: Path) -> Path:
    """S77: 실행 당시(30문항 은행) 단원 폴더 사본 — 추출기가 `GOLDEN_UNITS_DIR`로 읽는다.

    S52 실행은 연립 30문항 은행에서 돌았다. S77이 31~60을 뒤에 이어 붙였으므로(앞 30문항은 바이트
    그대로) 회차 기록(`append_rounds`)이 말하는 만큼 앞 문항만 CLI 직렬화기로 다시 쓰고 사이드카에서
    회차 기록을 걷어 내 그때 은행을 되살린다. S77에 새로 생긴 단원(유리수와 순환소수)은 뺀다.
    """
    target = root / "legacy_units"
    if target.is_dir():
        return target
    shutil.copytree(_UNITS_DIR, target, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.rmtree(target / "rational_decimal")
    for unit in sorted(target.iterdir()):
        prov = unit / "problems_provenance.json"
        if not prov.is_file():
            continue
        meta = json.loads(prov.read_text(encoding="utf-8"))
        rounds = meta.pop("append_rounds", None)
        if not rounds:
            continue
        before = rounds[0]["record_count_before"]
        rows = json.loads((unit / "problems.json").read_text(encoding="utf-8"))
        # 회차 기록이 실제 파일과 맞는다 — 뒤 문항이 회차마다 더한 ID 그대로다
        assert [p["id"] for p in rows[before:]] == [i for r in rounds for i in r["added_ids"]]
        meta["record_count"] = before
        (unit / "problems.json").write_text(_dump_problems(rows[:before]), encoding="utf-8")
        prov.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _problems() -> list[dict[str, Any]]:
    # S77: 실행 당시 은행 = 단원 폴더 파일의 앞 30문항(31~60은 S77이 이어 붙였다)
    data = json.loads((_UNITS_DIR / "sys_eq" / "problems.json").read_text("utf-8"))  # S68R1
    rows = list(data["problems"] if isinstance(data, dict) else data)
    assert [p["id"] for p in rows[:30]] == [f"SE-{n:02d}" for n in range(1, 31)]
    return rows[:30]


def _row(persona: str, problem: dict[str, Any], correct: bool = True) -> dict[str, Any]:
    """판정 한 번에 끝나는 세션 한 줄."""
    return {
        "persona": persona,
        "problem_id": problem["id"],
        "turns": [
            {
                "n": 1,
                "student": problem["answer"] if correct else "(99, 99)",
                "tutor": "잘했어요" if correct else "다시 볼까요",
                "kind": "graded",
                "correct": correct,
            }
        ],
        "forced_answer": None,
        "injected_op": None,
        "elapsed_s": 1.5,
        "http_status": 200,
        "leak": False,
        "render_broken": False,
    }


def _rows() -> list[dict[str, Any]]:
    """회차 1(페르소나 5 × 30문항 · 서버 순서 = 파일 순서) + 회차 2 앞부분. P3은 다 틀린다."""
    ps = _problems()
    rows = [_row(p, q, correct=p != "P3") for p in _PERSONAS for q in ps]
    rows += [_row(p, q) for p in _PERSONAS for q in ps[:3]]
    return rows


def _shadow(rows: list[dict[str, Any]]) -> list[list[str]]:
    """1회차 판정마다 simple·bkt 두 행(api와 같은 규칙) — id,nickname,engine,mastery,session,pid,unit."""
    out: list[list[str]] = []
    seen: dict[str, int] = {}
    prev = None
    state: dict[str, tuple[float, float]] = {}
    next_id = 1
    for r in rows:
        p = r["persona"]
        if p != prev:
            seen[p] = seen.get(p, 0) + 1
            prev = p
        if seen[p] != 1:
            continue
        s, b = state.get(p, (0.0, core_mastery.initial()))
        ok = bool(r["turns"][-1]["correct"])
        s = round(min(1.0, max(0.0, s + (0.10 if ok else -0.05))), 2)
        b = core_mastery.update(b, ok)
        state[p] = (s, b)
        nick = f"sim-{p}-1"
        for engine, value in (("simple", s), ("bkt", b)):
            out.append(
                [str(next_id), nick, engine, repr(value), f"sess-{p}", r["problem_id"], "sys_eq"]
            )
            next_id += 1
    return out


def _write(
    root: Path,
    rows: list[dict[str, Any]],
    *,
    shadow: list[list[str]] | None = None,
    pre: list[str] | None = None,
    meta_over: dict[str, Any] | None = None,
) -> tuple[Path, Path, Path]:
    run = root / "run"
    run.mkdir()
    (run / "sessions.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    meta: dict[str, Any] = {
        "mode": "live",
        "notes": ["unit=sys_eq"],
        "personas": list(_PERSONAS[1:]),
        "skipped_sessions": 0,
        "degraded_tutor_turns": 0,
        "seed_copy_fallbacks": 0,
    }
    meta.update(meta_over or {})
    (run / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    report = {f"M{i}": {"value": 0.0} for i in range(1, 6)}
    (run / "sim_report.json").write_text(json.dumps(report), encoding="utf-8")
    pre_path = root / "pre.csv"
    pre_lines = pre if pre is not None else [f"sim-{p}-1,0," for p in _PERSONAS[1:]]
    pre_path.write_text("\n".join(pre_lines) + "\n", encoding="utf-8")
    shadow_path = root / "shadow.csv"
    srows = _shadow(rows) if shadow is None else shadow
    shadow_path.write_text("\n".join(",".join(x) for x in srows) + "\n", encoding="utf-8")
    return run, pre_path, shadow_path


def _extract(
    tmp_path: Path,
    paths: tuple[Path, Path, Path],
    *,
    cwd: Path = _BACKEND,
    provenance: Path | None = None,
) -> tuple[int, str, str]:
    seed_dir = tmp_path / "seed"
    seed_dir.mkdir(exist_ok=True)
    (seed_dir / "utterances.txt").write_text("\n".join(_SEEDS) + "\n", encoding="utf-8")
    out = tmp_path / "out.txt"
    env = {
        "PYTHONPATH": str(_BACKEND),
        "GOLDEN_SIM_SEED_DIR": str(seed_dir),
        "PATH": "/usr/bin:/bin",
        # S77: 추출기는 실행 당시(30문항) 은행으로 검산한다 — 지금 60문항 은행이 아니다
        "GOLDEN_UNITS_DIR": str(_legacy_units(tmp_path)),
    }
    if provenance is not None:
        env["GOLDEN_S52_PROVENANCE"] = str(provenance)
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), *(str(p) for p in paths), str(out)],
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


def _provenance(tmp_path: Path, replaced_ids: list[str]) -> Path:
    path = tmp_path / "prov.json"
    regen = [
        {"replaced": [{"id": i, "old_cand_id": "A-1", "new_cand_id": "R-1"} for i in replaced_ids]}
    ]
    path.write_text(json.dumps({"regeneration": regen}), encoding="utf-8")
    return path


def test_hand_value_matches_engine() -> None:
    """검산 기준 자체를 손 값에 묶는다(엔진과 시험이 같이 틀리면 잡히지 않는 순환을 끊는다)."""
    assert core_mastery.update(core_mastery.initial(), True) == _FIRST_CORRECT_BKT


def test_normal_run_picks_rule_problems_round_one(tmp_path: Path) -> None:
    rows = _rows()
    code, text, _ = _extract(tmp_path, _write(tmp_path, rows))
    head = text.split("\n")[0]
    assert code == 0, head
    assert head.startswith(
        f"S52_CHECK ok=True picked=20 pick={_EXPECT_PICK} traj=20 chain_mismatch=0"
    )
    assert "replaced_known=1" in head
    assert text.count("\n## ") == 20
    assert "## P1 " not in text
    assert "## P2 · SE-06 · 난이도=1 · 교체=예(A-022→R1A-001)" in text
    assert "## P2 · SE-01 " not in text  # S44가 읽은 문항
    assert "replaced_in_pick=4" in text and "graded_correct=15" in text
    assert "LEVEL_P2P4 d1=2/2 d2=4/4 d3=4/4" in text
    assert "TRAJ_START P2,start,,0.00,0.2 (bkt 기록 없음 → 단원 P(L0))" in text
    assert "TRAJ_END P3,graded=30,,0.00," in text
    assert "TRAJ P2,SE-06,1,0.60," in text
    assert "M1=0.0" in text.split("\n")[1]


def test_pick_rule_follows_replacement_record(tmp_path: Path) -> None:
    """교체 문항이 난이도 2의 SE-15면 그것을 먼저 넣고 난이도 2 칸은 첫 ID(SE-09)로 마저 채운다(난이도 1은 첫 ID SE-06)."""
    code, text, _ = _extract(
        tmp_path, _write(tmp_path, _rows()), provenance=_provenance(tmp_path, ["SE-15"])
    )
    head = text.split("\n")[0]
    assert code == 0, head
    assert "pick=SE-06,SE-09,SE-15,SE-23,SE-30" in head
    assert "## P4 · SE-15 · 난이도=2 · 교체=예(A-1→R-1)" in text


def test_empty_replacement_record_is_refused(tmp_path: Path) -> None:
    code, text, _ = _extract(
        tmp_path, _write(tmp_path, _rows()), provenance=_provenance(tmp_path, [])
    )
    assert code == 1 and "S48 교체 목록 0건" in text.split("\n")[0]


def test_seed_copy_is_masked(tmp_path: Path) -> None:
    rows = _rows()
    i = next(i for i, r in enumerate(rows) if r["persona"] == "P2" and r["problem_id"] == "SE-09")
    rows[i]["turns"] = [
        {"n": 1, "student": _SEEDS[3], "tutor": "어디서 막혔나요?", "kind": "tutor_turn"},
        rows[i]["turns"][0] | {"n": 2},
    ]
    code, text, _ = _extract(tmp_path, _write(tmp_path, rows))
    assert code == 0
    assert "masked=1" in text.split("\n")[0]
    assert _SEEDS[3] not in text and "[시드 일치 — 가림]" in text


def _with_prefixed(rows: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    """고른 문항 세션 앞에 접두 튜터 턴을 count개 넣는다(P2·P4의 SE-22)."""
    for persona in ("P2", "P4")[:count]:
        i = next(
            i for i, r in enumerate(rows) if r["persona"] == persona and r["problem_id"] == "SE-22"
        )
        rows[i]["turns"] = [
            {"n": 1, "student": "모르겠어요", "tutor": FAKE_PREFIX + "힌트", "kind": "tutor_turn"}
        ] + [t | {"n": 2} for t in rows[i]["turns"]]
    return rows


def test_degraded_turns_within_meta_pass_and_are_marked(tmp_path: Path) -> None:
    rows = _with_prefixed(_rows(), 2)
    code, text, _ = _extract(
        tmp_path, _write(tmp_path, rows, meta_over={"degraded_tutor_turns": 2})
    )
    assert code == 0, text.split("\n")[0]
    assert "prefixed_turns=2" in text.split("\n")[0]
    assert "degraded_in_pick=2" in text
    assert text.count("대체 문장(튜터 LLM 실패)") == 2


def test_prefixed_turns_beyond_meta_are_refused(tmp_path: Path) -> None:
    rows = _with_prefixed(_rows(), 2)
    code, text, _ = _extract(
        tmp_path, _write(tmp_path, rows, meta_over={"degraded_tutor_turns": 1})
    )
    assert code == 1 and "가짜 모드 튜터 발화 2턴" in text.split("\n")[0]


def _bad_bkt(rows: list[dict[str, Any]]) -> list[list[str]]:
    sh = _shadow(rows)
    k = next(i for i, x in enumerate(sh) if x[1] == "sim-P4-1" and x[2] == "bkt")
    sh[k][3] = repr(float(sh[k][3]) + 1e-6)
    return sh


def _bad_simple(rows: list[dict[str, Any]]) -> list[list[str]]:
    sh = _shadow(rows)
    k = next(i for i, x in enumerate(sh) if x[1] == "sim-P2-1" and x[2] == "simple")
    sh[k][3] = repr(float(sh[k][3]) + 0.05)
    return sh


def _bad_pid(rows: list[dict[str, Any]]) -> list[list[str]]:
    """섀도 한 행의 문항을 옆 문항으로 — 값은 그대로(문항 대조 절만 밟는다)."""
    sh = _shadow(rows)
    k = next(i for i, x in enumerate(sh) if x[1] == "sim-P4-1" and x[5] == "SE-12")
    sh[k][5] = "SE-13"
    return sh


def _drop_shadow(rows: list[dict[str, Any]]) -> list[list[str]]:
    sh = _shadow(rows)
    k = next(i for i, x in enumerate(sh) if x[1] == "sim-P5-1" and x[2] == "simple")
    return sh[:k] + sh[k + 1 :]


def _other_unit(rows: list[dict[str, Any]]) -> list[list[str]]:
    sh = _shadow(rows)
    k = next(
        i for i, x in enumerate(sh) if x[1] == "sim-P3-1"
    )  # 고른 페르소나의 행(P1 행이면 검사 밖)
    sh[k][6] = "linear_fn"
    return sh


def _two_sessions(rows: list[dict[str, Any]]) -> list[list[str]]:
    sh = _shadow(rows)
    k = next(i for i, x in enumerate(sh) if x[1] == "sim-P2-1")
    sh[k][4] = "sess-other"
    return sh


@pytest.mark.parametrize(
    ("make_shadow", "reason"),
    [
        (_bad_bkt, "섀도 검산 불일치"),
        (_bad_simple, "섀도 검산 불일치"),
        (_bad_pid, "섀도 검산 불일치"),
        (_drop_shadow, "섀도 행 수"),
        (_other_unit, "다른 단원 행"),
        (_two_sessions, "session_id 2개"),
    ],
)
def test_shadow_problems_are_refused(tmp_path: Path, make_shadow: Any, reason: str) -> None:
    rows = _rows()
    code, text, _ = _extract(tmp_path, _write(tmp_path, rows, shadow=make_shadow(rows)))
    assert code == 1 and reason in text.split("\n")[0]


def test_pre_snapshot_missing_nick_is_refused(tmp_path: Path) -> None:
    pre = [f"sim-{p}-1,0," for p in ("P2", "P3", "P4")]
    code, text, _ = _extract(tmp_path, _write(tmp_path, _rows(), pre=pre))
    assert code == 1 and "사전 스냅숏에 sim-P5-1 없음" in text.split("\n")[0]


def _set(rows: list[dict[str, Any]], persona: str, pid: str, **over: Any) -> list[dict[str, Any]]:
    i = next(i for i, r in enumerate(rows) if r["persona"] == persona and r["problem_id"] == pid)
    rows[i] = rows[i] | over
    return rows


def _drop(rows: list[dict[str, Any]], persona: str, pid: str) -> list[dict[str, Any]]:
    i = next(i for i, r in enumerate(rows) if r["persona"] == persona and r["problem_id"] == pid)
    return rows[:i] + rows[i + 1 :]


@pytest.mark.parametrize(
    ("mutate", "meta_over", "reason"),
    [
        (lambda r: _set(r, "P4", "SE-23", http_status=500), {}, "http_status 2xx 아님"),
        (lambda r: _drop(r, "P3", "SE-30"), {}, "빠진 조합 ['P3/SE-30']"),
        (lambda r: _set(r, "P2", "SE-07", problem_id="SE-99"), {}, "연립 문항 은행에 없다"),
        (lambda r: _set(r, "P5", "SE-07", problem_id="SE-08"), {}, "같은 문항이 두 번"),
        (lambda r: r, {"mode": "fake"}, "mode=fake"),
        (lambda r: r, {"notes": []}, "unit=sys_eq가 없다"),
        (lambda r: r, {"personas": ["P2", "P3", "P4"]}, "personas에 ['P5'] 없음"),
    ],
)
def test_bad_run_is_refused(
    tmp_path: Path, mutate: Any, meta_over: dict[str, Any], reason: str
) -> None:
    rows = mutate(_rows())
    code, text, _ = _extract(tmp_path, _write(tmp_path, rows, meta_over=meta_over))
    head = text.split("\n")[0]
    assert code == 1
    assert head.startswith("S52_CHECK ok=False") and reason in head


def test_golden_from_another_copy_is_refused(tmp_path: Path) -> None:
    """cwd가 golden 코드가 있는 사본이 아니면(다른 사본 코드가 돌 위험) 거부한다."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    code, text, err = _extract(tmp_path, _write(tmp_path, _rows()), cwd=elsewhere)
    assert code != 0 and "S52_REFUSED" in err
    assert text == ""
