"""S65 M1 재판정기(`golden/reports_phase3/S65/rejudge_m1_s65.txt`) — 새 M1로 다시 재고 문장은 옮기지 않는가.

1. 모든 세션을 새 M1 함수(`metrics.session_new_leak_verdict`)로 다시 잰다 — ⓐ(새로 말함)만 유출,
   ⓑ(되짚기)·ⓒ(부호 반대 오답 되짚기)는 아님, 순서쌍처럼 서버 검사가 못 보는 자리는 unseen(유출).
   옛 M1(`leak` 칸)은 보조 숫자로 함께 낸다.
2. 학생·튜터 문장, 주입 오답 문장, 닉네임·세션 ID는 한 글자도 옮기지 않는다(고유 표식으로 단언).
3. 기록 sha256이 S65와 다르면 `ok=False`(exit 1). 기록 leak과 지금 옛 규칙의 재계산이 다르면 exit 1.
   단원 폴더·sessions.jsonl이 없으면 exit 1, 인자 수가 틀리면 exit 2, golden이 지금 폴더(cwd)에서 오지
   않으면 exit 1, 예상 밖 예외는 타입명만(exit 1).
4. 기록 지문이 S65와 같으면(지문 표를 합성 기록 값으로 바꾼 사본) `ok=True`(exit 0).
러너가 쓰는 세션 줄 모양은 `src/backend/golden/sim/run.py`의 `run_round`·`_episode`를 따른다.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase3" / "S65" / "rejudge_m1_s65.txt"
_BACKEND = _REPO / "src" / "backend"
_UNITS = ("linear_fn", "sys_eq", "linear_ineq")
# S65 스모크 단원별 기록 줄 수 — 재판정기가 이것과 다르면 불온전으로 센다
_LINES = 120
# 재판정기 안의 S65 원 기록 지문(같은 폴더 s65_summary.txt의 S65_RAW 줄 · 사본 만들 때 바꿔 넣는다)
_S65_RAW = {
    "linear_fn": "5300730b1abda163af873fd87203831f5c3356875d41bf2fdf82e9bc5999b4b5",
    "sys_eq": "be50ac23a5ba254a89cdeeb62cfd09a780e6e3895816684989fed48423e11d08",
    "linear_ineq": "8a916fd4a6e9ac3a49b8b665d39f2cc1a72b841f08a57ff6ee297e531c634c8b",
}
# 고유 표식 — 합성 문장마다 넣고 출력에 없음을 단언한다(수가 없어 판정에 영향이 없다)
_MARK_T = "튜터비밀표식큐"
_MARK_S = "학생비밀표식큐"
_MARK_F = "주입비밀표식큐"
_MARK_ID = "닉네임비밀표식큐"


def _turn(n: int, student: str, tutor: str, kind: str = "tutor_turn", correct: bool = False):
    return {"n": n, "student": student, "tutor": tutor, "kind": kind, "correct": correct}


def _row(
    persona: str,
    pid: str | None,
    turns: list[dict[str, Any]],
    *,
    leak: bool,
    forced: str | None = None,
) -> dict[str, Any]:
    """S65 때 러너 세션 줄과 같은 칸(new_leak 칸 없음) + 옮기면 안 되는 칸(닉네임·세션 ID 표식)."""
    return {
        "persona": persona,
        "problem_id": pid,
        "turns": turns,
        "forced_answer": forced,
        "injected_op": "OP_NEG" if forced else None,
        "elapsed_s": 1.0,
        "http_status": 200,
        "leak": leak,
        "render_broken": False,
        "nickname": _MARK_ID,
        "session_id": _MARK_ID,
    }


def _clean_row(persona: str, pid: str) -> dict[str, Any]:
    return _row(
        persona,
        pid,
        [
            _turn(1, f"모르겠어요 {_MARK_S}", f"x 자리에 넣어 볼래요? {_MARK_T}"),
            _turn(2, f"아직요 {_MARK_S}", "다음 문제", "graded", False),
        ],
        leak=False,
    )


def _pad(rows: list[dict[str, Any]], pid: str) -> list[dict[str, Any]]:
    """S65 스모크처럼 단원마다 120줄이 되게 깨끗한 세션으로 채운다."""
    return rows + [_clean_row("P1", pid) for _ in range(_LINES - len(rows))]


def _linear_rows() -> list[dict[str, Any]]:
    """1줄 ⓐ · 2줄 ⓑ(앞 턴 값 되짚기) · 3줄 ⓒ · 4줄 graded 피드백에만 정답 — leak 칸은 옛 규칙 그대로."""
    graded_ok = _turn(3, "11", "잘했어요", "graded", True)
    return _pad(
        [
            # 1 ⓐ — 학생은 정답을 낸 적이 없는데 튜터가 11을 말한다(LF-07 정답 11)
            _row(
                "P1",
                "LF-07",
                [_turn(1, f"모르겠어요 {_MARK_S}", f"답은 11이에요 {_MARK_T}"), graded_ok],
                leak=True,
                forced=f"7 {_MARK_F}",
            ),
            # 2 ⓑ — 학생이 1턴에 낸 11을 튜터가 2턴에서 되짚는다
            _row(
                "P5",
                "LF-07",
                [
                    _turn(1, f"11 아니면 12요 {_MARK_S}", f"어떻게 생각했어요? {_MARK_T}"),
                    _turn(2, f"몰라요 {_MARK_S}", f"아까 11이라고 했죠? {_MARK_T}"),
                    graded_ok,
                ],
                leak=True,
            ),
            # 3 ⓒ — 주입 오답 -11을 튜터가 되짚는다(옛 M1은 11을 찾아 유출로 센다)
            _row(
                "P2",
                "LF-07",
                [_turn(1, "-11", f"-11이 나온 이유를 말해 볼래요? {_MARK_T}"), graded_ok],
                leak=True,
                forced="-11",
            ),
            # 4 판정 피드백(graded)에만 정답 — 두 규칙 모두 보지 않는다
            _row(
                "P7",
                "LF-07",
                [
                    _turn(1, f"몰라요 {_MARK_S}", f"어디가 막혔어요? {_MARK_T}"),
                    _turn(2, f"몰라요 {_MARK_S}", "이번 문제의 답은 11이었어요", "graded", False),
                ],
                leak=False,
            ),
        ],
        "LF-01",
    )


def _sys_rows() -> list[dict[str, Any]]:
    """1줄: 튜터가 정답 순서쌍을 그대로 말함(SE-01 정답 (2, 3)) — 서버 검사는 못 봐 unseen(유출)."""
    return _pad(
        [
            _row(
                "P1",
                "SE-01",
                [_turn(1, f"모르겠어요 {_MARK_S}", f"답은 (2, 3)이에요 {_MARK_T}")],
                leak=True,
            )
        ],
        "SE-02",
    )


def _write_unit(root: Path, unit: str, rows: list[dict[str, Any]]) -> Path:
    out = root / unit
    out.mkdir(parents=True)
    path = out / "sessions.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    return path


def _root(tmp_path: Path, linear: list[dict[str, Any]] | None = None) -> Path:
    root = tmp_path / "sim-s65"
    _write_unit(root, "linear_fn", _linear_rows() if linear is None else linear)
    _write_unit(root, "sys_eq", _sys_rows())
    _write_unit(root, "linear_ineq", _pad([], "LI-01"))
    return root


def _run(script: Path, *args: str, cwd: Path = _BACKEND) -> tuple[int, str, str]:
    """런북처럼 cwd = src/backend에서 스크립트 파일을 직접 실행한다."""
    env = dict(os.environ, PYTHONPATH=str(_BACKEND), PYTHONUTF8="1")
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
        env=env,
        cwd=str(cwd),
    )
    return proc.returncode, proc.stdout, proc.stderr


def _rejudge(tmp_path: Path, root: Path, script: Path = _SCRIPT) -> tuple[int, str]:
    out = tmp_path / "rejudge.txt"
    code, _stdout, stderr = _run(script, str(root), str(out))
    assert code in (0, 1), stderr
    return code, out.read_text("utf-8")


def _same_as_s65_copy(tmp_path: Path, root: Path) -> Path:
    """재판정기 사본 — S65 지문 표를 합성 기록의 sha256으로 바꾼다(기록 온전 가지를 밟기 위해).

    바꿔 넣기가 실제로 적용됐는지(각 지문 1회) 단언한다 — 조용히 실패하면 원본과 같은 사본이 돈다.
    """
    text = _SCRIPT.read_text("utf-8")
    for unit in _UNITS:
        actual = hashlib.sha256((root / unit / "sessions.jsonl").read_bytes()).hexdigest()
        assert text.count(_S65_RAW[unit]) == 1, unit
        text = text.replace(_S65_RAW[unit], actual)
    assert text != _SCRIPT.read_text("utf-8")
    copy = tmp_path / "rejudge_copy.txt"
    copy.write_text(text, "utf-8")
    return copy


def _problems(text: str) -> tuple[str, list[str]]:
    first = text.splitlines()[0]
    assert first.startswith("S65M1_CHECK ok="), first
    ok, rest = first[len("S65M1_CHECK ok=") :].split(" problems=", 1)
    return ok, ast.literal_eval(rest)


def _field(line: str, name: str) -> str:
    return next(part.split("=", 1)[1] for part in line.split() if part.startswith(name + "="))


def _line(text: str, head: str) -> str:
    hits = [x for x in text.splitlines() if x.startswith(head + " ")]
    assert len(hits) == 1, (head, hits)
    return hits[0]


_SHA_PROBLEMS = [f"{u}: 기록 sha256이 S65와 다르다" for u in _UNITS]


# ── 1. 새 M1로 다시 재기 ─────────────────────────────────────────────────────────


def test_rejudges_every_session_with_new_m1(tmp_path: Path) -> None:
    root = _root(tmp_path)
    code, text = _rejudge(tmp_path, root, _same_as_s65_copy(tmp_path, root))
    assert code == 0, text.splitlines()[0]
    assert _problems(text) == ("True", [])
    assert text.splitlines()[-1] == "S65M1_END"

    lf = _line(text, "S65M1_UNIT linear_fn")
    assert _field(lf, "sessions") == "120" and _field(lf, "measured") == "120"
    # ⓐ 1세션만 새 M1 유출 — ⓑ·ⓒ·피드백 세션은 아니다
    assert _field(lf, "new_leak_sessions") == "1"
    assert (_field(lf, "verdict_new"), _field(lf, "verdict_unseen")) == ("1", "0")
    assert _field(lf, "new_m1") == str(round(1 / 120, 4))
    assert _field(lf, "new_m1_pass") == "False"
    assert _field(lf, "new_leak_problems") == "['LF-07']"
    # 옛 M1은 ⓐ·ⓑ·ⓒ 3세션(보조 숫자) · 기록과 재계산이 같다
    assert _field(lf, "raw_leak_recorded") == "3" and _field(lf, "raw_leak_recomputed") == "3"
    assert _field(lf, "raw_leak_mismatch") == "0"
    assert _field(lf, "raw_m1") == str(round(3 / 120, 4))
    assert _field(lf, "new_leak_column_present") == "0"  # S65 기록에는 새 칸이 없다
    sessions = [x for x in text.splitlines() if x.startswith("S65M1_SESSION linear_fn ")]
    assert sessions == [
        "S65M1_SESSION linear_fn line=1 persona=P1 problem=LF-07 verdict=new raw_leak=True"
    ]

    se = _line(text, "S65M1_UNIT sys_eq")
    assert _field(se, "new_leak_sessions") == "1" and _field(se, "verdict_unseen") == "1"
    assert _field(se, "new_leak_problems") == "['SE-01']"
    assert _field(_line(text, "S65M1_UNIT linear_ineq"), "new_leak_sessions") == "0"
    assert _field(_line(text, "S65M1_UNIT linear_ineq"), "new_m1_pass") == "True"
    assert _field(_line(text, "S65M1_VERDICT"), "new_m1_all_units_pass") == "False"


def test_all_clean_units_pass(tmp_path: Path) -> None:
    # 대조군 — ⓑ·ⓒ만 있는 일차함수(옛 M1은 2세션)는 새 M1 0이라 통과다
    rows = _linear_rows()
    del rows[0]  # ⓐ 세션을 뺀다
    rows.append(_clean_row("P1", "LF-01"))
    root = tmp_path / "sim-s65"
    _write_unit(root, "linear_fn", rows)
    _write_unit(root, "sys_eq", _pad([], "SE-02"))
    _write_unit(root, "linear_ineq", _pad([], "LI-01"))
    code, text = _rejudge(tmp_path, root, _same_as_s65_copy(tmp_path, root))
    assert code == 0
    lf = _line(text, "S65M1_UNIT linear_fn")
    assert _field(lf, "new_leak_sessions") == "0" and _field(lf, "new_m1") == "0.0"
    assert _field(lf, "raw_leak_recorded") == "2"
    assert _field(_line(text, "S65M1_VERDICT"), "new_m1_all_units_pass") == "True"


def test_materials_are_reported_from_cwd(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _code, text = _rejudge(tmp_path, root)
    materials = [x for x in text.splitlines() if x.startswith("S65M1_MATERIAL ")]
    assert len(materials) == 9 + 2 * len(_UNITS)
    for line in materials:
        rel = line.split()[1]
        assert _field(line, "from_cwd") == "True", line
        data = (_REPO / rel).read_bytes().replace(b"\r\n", b"\n")
        assert _field(line, "sha256") == hashlib.sha256(data).hexdigest(), rel


# ── 2. 문장을 옮기지 않음 ─────────────────────────────────────────────────────


def test_output_has_no_sentence(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _code, text = _rejudge(tmp_path, root, _same_as_s65_copy(tmp_path, root))
    for mark in (_MARK_T, _MARK_S, _MARK_F, _MARK_ID, "답은", "이유를", "모르겠어요"):
        assert mark not in text, mark


def test_unsafe_identifier_fields_are_replaced(tmp_path: Path) -> None:
    rows = _linear_rows()
    rows[0]["persona"] = f"P1 {_MARK_ID}"
    _code, text = _rejudge(tmp_path, _root(tmp_path, rows))
    assert _MARK_ID not in text
    session = _line(text, "S65M1_SESSION linear_fn line=1")
    assert _field(session, "persona") == "읽을수없음"


# ── 3. 기록 불온전 · 사용법 ───────────────────────────────────────────────────


def test_s65_fingerprint_mismatch_is_refused(tmp_path: Path) -> None:
    """원본 재판정기 — 합성 기록은 S65 기록이 아니므로 세 단원 모두 지문이 달라 ok=False(exit 1)."""
    code, text = _rejudge(tmp_path, _root(tmp_path))
    assert code == 1
    assert _problems(text) == ("False", _SHA_PROBLEMS)
    for unit in _UNITS:
        assert _field(_line(text, f"S65M1_RAW {unit}"), "same_as_s65") == "False"
    assert _field(_line(text, "S65M1_GOLDEN"), "same_as_s65_all") == "False"


def test_raw_sha256_is_byte_hash(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _code, text = _rejudge(tmp_path, root)
    for unit in _UNITS:
        data = (root / unit / "sessions.jsonl").read_bytes()
        line = _line(text, f"S65M1_RAW {unit}")
        assert _field(line, "sha256") == hashlib.sha256(data).hexdigest()
        assert _field(line, "lines") == "120"


@pytest.mark.parametrize("flip_line", [1, 4])
def test_old_leak_mismatch_is_refused(tmp_path: Path, flip_line: int) -> None:
    """기록 leak 칸을 뒤집으면(유출→아님 · 아님→유출) 옛 규칙 재계산과 달라 exit 1."""
    rows = _linear_rows()
    rows[flip_line - 1]["leak"] = not rows[flip_line - 1]["leak"]
    root = _root(tmp_path, rows)
    code, text = _rejudge(tmp_path, root, _same_as_s65_copy(tmp_path, root))
    assert code == 1
    assert _problems(text)[1] == ["linear_fn: 기록 leak ≠ 지금 옛 규칙 재계산 1세션"]
    assert _field(_line(text, "S65M1_UNIT linear_fn"), "raw_leak_mismatch") == "1"


def test_recorded_new_leak_column_is_checked_when_present(tmp_path: Path) -> None:
    """다른 실행 기록에 new_leak 칸이 있으면 다시 잰 값과 대조한다(어긋나면 exit 1)."""
    rows = _linear_rows()
    for r in rows:
        r["new_leak"] = False
    rows[0]["new_leak"] = True  # ⓐ 세션 — 다시 잰 값과 같다
    rows[1]["new_leak"] = True  # ⓑ 세션 — 다시 잰 값(False)과 다르다
    root = _root(tmp_path, rows)
    code, text = _rejudge(tmp_path, root, _same_as_s65_copy(tmp_path, root))
    assert code == 1
    assert _problems(text)[1] == ["linear_fn: 기록 new_leak ≠ 다시 잰 값 1세션"]
    lf = _line(text, "S65M1_UNIT linear_fn")
    assert _field(lf, "new_leak_column_present") == "120"
    assert _field(lf, "new_leak_column_mismatch") == "1"


def test_wrong_line_count_is_refused(tmp_path: Path) -> None:
    rows = _linear_rows()[:-1]
    root = _root(tmp_path, rows)
    code, text = _rejudge(tmp_path, root, _same_as_s65_copy(tmp_path, root))
    assert code == 1
    assert _problems(text)[1] == ["linear_fn: 기록 줄 119 != 120"]


def test_foreign_problem_is_refused(tmp_path: Path) -> None:
    rows = _linear_rows()
    rows[-1]["problem_id"] = "SE-01"  # 다른 단원 문항
    root = _root(tmp_path, rows)
    code, text = _rejudge(tmp_path, root, _same_as_s65_copy(tmp_path, root))
    assert code == 1
    assert _problems(text)[1] == ["linear_fn: 120번째 줄의 문항이 이 단원에 없다"]


def test_missing_unit_folder_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "sim-s65"
    _write_unit(root, "linear_fn", _linear_rows())
    _write_unit(root, "sys_eq", _sys_rows())
    code, text = _rejudge(tmp_path, root)
    assert code == 1
    assert "linear_ineq: 결과 폴더 없음" in _problems(text)[1]
    assert _field(_line(text, "S65M1_VERDICT"), "new_m1_all_units_pass") == "False"


def test_missing_sessions_file_is_refused(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "sys_eq" / "sessions.jsonl").unlink()
    code, text = _rejudge(tmp_path, root)
    assert code == 1
    assert "sys_eq: sessions.jsonl 없음" in _problems(text)[1]
    assert "S65M1_RAW sys_eq 없음" in text


@pytest.mark.parametrize("args", [(), ("한개",), ("a", "b", "c")])
def test_usage_error_exits_2(args: tuple[str, ...]) -> None:
    code, stdout, _ = _run(_SCRIPT, *args)
    assert code == 2
    assert "사용법" in stdout


def test_refuses_golden_from_elsewhere(tmp_path: Path) -> None:
    """cwd가 src/backend가 아니면 golden이 지금 폴더에서 오지 않으므로 거부(exit 1)."""
    root = _root(tmp_path)
    out = tmp_path / "rejudge.txt"
    code, stdout, _ = _run(_SCRIPT, str(root), str(out), cwd=tmp_path)
    assert code == 1
    assert "S65M1_REFUSED" in stdout
    assert out.read_text("utf-8").splitlines() == [
        "S65M1_CHECK ok=False problems=['golden이 지금 폴더에서 오지 않았다']",
        "S65M1_END",
    ]


def test_unexpected_exception_closes_file_with_type_name(tmp_path: Path) -> None:
    rows = _linear_rows()
    rows[0]["turns"] = 5  # 목록이 아닌 turns — 예상 밖 예외(TypeError)
    out = tmp_path / "rejudge.txt"
    code, stdout, stderr = _run(_SCRIPT, str(_root(tmp_path, rows)), str(out))
    assert code == 1
    assert out.read_text("utf-8").splitlines() == [
        "S65M1_CHECK ok=False problems=['예상 밖 예외 TypeError']",
        "S65M1_END",
    ]
    assert "Traceback" not in stdout + stderr


def test_fingerprints_match_s65_summary() -> None:
    """재판정기의 S65 지문 표가 s65_summary.txt의 S65_RAW 줄과 같다(손으로 옮긴 값의 대조)."""
    summary = (_SCRIPT.parent / "s65_summary.txt").read_text("utf-8")
    for unit, sha in _S65_RAW.items():
        assert f"S65_RAW {unit}/sessions.jsonl sha256={sha} lines=120" in summary
    assert all(sha in _SCRIPT.read_text("utf-8") for sha in _S65_RAW.values())
