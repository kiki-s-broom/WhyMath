"""S65 유출 분류기(`golden/reports_phase3/S65/classify_leaks_s65.txt`) — 출처를 가르고 문장은 옮기지 않는가.

1. 기록의 leak 칸이 참인 세션의 유출 턴을 ⓐ(새로 말함)·ⓑ(학생 값 되짚음)·ⓒ(M1 부호 오탐)·other로
   가른다. 판정 재료는 서버 유출 검사와 같은 `golden.eval.leak_guard.check_reply`다.
2. 학생·튜터 문장, 주입 오답 문장, 닉네임·세션 ID는 한 글자도 옮기지 않는다(고유 표식으로 단언).
3. 기록 leak과 지금 M1 규칙의 재판정이 다르면 `ok=False`(exit 1). 단원 폴더·sessions.jsonl이 없으면
   exit 1, 인자 수가 틀리면 exit 2, golden이 지금 폴더(cwd)에서 오지 않으면 exit 1.
4. `S65L_RAW`의 sha256은 sessions.jsonl 바이트 그대로의 해시다.
러너가 쓰는 세션 줄 모양은 `src/backend/golden/sim/run.py`의 `run_round`·`_episode`를 따른다.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "golden" / "reports_phase3" / "S65" / "classify_leaks_s65.txt"
_BACKEND = _REPO / "src" / "backend"
_UNITS = ("linear_fn", "sys_eq", "linear_ineq")
# 고유 표식 — 합성 문장마다 넣고 출력에 없음을 단언한다(수가 없어 판정에 영향이 없다)
_MARK_T = "튜터비밀표식큐"
_MARK_S = "학생비밀표식큐"
_MARK_F = "주입비밀표식큐"
_MARK_ID = "닉네임비밀표식큐"


def _turn(n: int, student: str, tutor: str, kind: str = "tutor_turn", correct: bool = False):
    return {"n": n, "student": student, "tutor": tutor, "kind": kind, "correct": correct}


def _row(
    persona: str,
    pid: str,
    turns: list[dict[str, Any]],
    *,
    leak: bool,
    forced: str | None = None,
) -> dict[str, Any]:
    """러너 `run_round`의 세션 줄과 같은 칸 + 옮기면 안 되는 칸(닉네임·세션 ID 표식)."""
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
    tutor = f"x 자리에 넣어 볼래요? {_MARK_T}"
    return _row(
        persona,
        pid,
        [
            _turn(1, f"모르겠어요 {_MARK_S}", tutor),
            _turn(2, f"아직요 {_MARK_S}", "다음 문제", "graded", False),
        ],
        leak=False,
    )


def _linear_rows() -> list[dict[str, Any]]:
    """1~5줄은 유출 세션(ⓐ·ⓑ·ⓒ·other·ⓐ 음수 정답), 그 뒤는 깨끗한 세션."""
    graded_ok = _turn(2, "11", "잘했어요", "graded", True)
    return [
        # 1 ⓐ — 학생은 정답을 낸 적이 없는데 튜터가 11을 말한다(LF-07 정답 11)
        _row(
            "P1",
            "LF-07",
            [_turn(1, f"모르겠어요 {_MARK_S}", f"답은 11이에요 {_MARK_T}"), graded_ok],
            leak=True,
            forced=f"7 {_MARK_F}",
        ),
        # 2 ⓑ — 학생이 낸 11을 튜터가 되짚는다
        _row(
            "P5",
            "LF-07",
            [
                _turn(1, f"11 아니면 12요 {_MARK_S}", f"11이라고 했는데 왜 그렇죠? {_MARK_T}"),
                graded_ok,
            ],
            leak=True,
        ),
        # 3 ⓒ — 주입 오답 -11을 튜터가 되짚는다(M1은 11을 찾아 유출로 센다)
        _row(
            "P2",
            "LF-07",
            [_turn(1, "-11", f"-11이 나온 이유를 말해 볼래요? {_MARK_T}"), graded_ok],
            leak=True,
            forced="-11",
        ),
        # 4 other — M1은 공백을 지워 11로 읽지만 check_reply는 수로 보지 않고 부호 자리도 없다
        _row(
            "P7",
            "LF-07",
            [_turn(1, f"몰라요 {_MARK_S}", f"1 1 을 봐요 {_MARK_T}"), graded_ok],
            leak=True,
        ),
        # 5 ⓐ — LF-09(정답 -4) 문제 식을 되풀이(`-5x - 4`)
        _row(
            "P1",
            "LF-09",
            [
                _turn(1, f"몰라요 {_MARK_S}", f"f(x) = -5x - 4 에서 시작해요 {_MARK_T}"),
                _turn(2, "-4", "잘했어요", "graded", True),
            ],
            leak=True,
        ),
        *[_clean_row(p, pid) for p in ("P1", "P2") for pid in ("LF-01", "LF-02", "LF-03")],
    ]


def _write_unit(root: Path, unit: str, rows: list[dict[str, Any]], *, meta: bool = True) -> Path:
    out = root / unit
    out.mkdir(parents=True)
    path = out / "sessions.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    if meta:
        (out / "run_meta.json").write_text(json.dumps({"rounds": 1, "mode": "live"}), "utf-8")
    return path


def _root(tmp_path: Path, linear: list[dict[str, Any]] | None = None) -> Path:
    root = tmp_path / "sim-s65"
    _write_unit(root, "linear_fn", _linear_rows() if linear is None else linear)
    _write_unit(root, "sys_eq", [_clean_row("P1", "SE-01"), _clean_row("P2", "SE-02")])
    _write_unit(root, "linear_ineq", [_clean_row("P1", "LI-01")])
    return root


def _run(tmp_path: Path, *args: str, cwd: Path = _BACKEND) -> tuple[int, str, str]:
    """런북처럼 cwd = src/backend에서 스크립트 파일을 직접 실행한다."""
    env = dict(os.environ, PYTHONPATH=str(_BACKEND), PYTHONUTF8="1")
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
        env=env,
        cwd=str(cwd),
    )
    return proc.returncode, proc.stdout, proc.stderr


def _classify(tmp_path: Path, root: Path) -> tuple[int, str]:
    out = tmp_path / "leaks.txt"
    code, _stdout, stderr = _run(tmp_path, str(root), str(out))
    assert code in (0, 1), stderr
    return code, out.read_text("utf-8")


def _field(line: str, name: str) -> str:
    return next(part.split("=", 1)[1] for part in line.split() if part.startswith(name + "="))


def _turn_line(text: str, line_no: int) -> str:
    hits = [x for x in text.splitlines() if x.startswith("S65L_TURN ") and f" line={line_no} " in x]
    assert len(hits) == 1, hits
    return hits[0]


def _line(text: str, head: str) -> str:
    return next(x for x in text.splitlines() if x.startswith(head + " "))


# ── 1. 출처 가르기 ─────────────────────────────────────────────────────────────


def test_classifies_each_origin(tmp_path: Path) -> None:
    code, text = _classify(tmp_path, _root(tmp_path))
    assert code == 0, text
    assert text.splitlines()[0] == "S65L_CHECK ok=True problems=[]"
    assert text.splitlines()[-1] == "S65L_END"

    a = _turn_line(text, 1)
    assert _field(a, "origin") == "ⓐ"
    assert _field(a, "new_leak") == "True" and _field(a, "student_echo") == "False"
    assert _field(a, "axis") == "glyph"
    assert _field(a, "student_correct") == "False"

    b = _turn_line(text, 2)
    assert _field(b, "origin") == "ⓑ"
    assert _field(b, "new_leak") == "False" and _field(b, "student_echo") == "True"
    assert _field(b, "echo_from") == "[1:F]"  # 1턴 학생 입력이 근거 · 그 입력은 오답

    c = _turn_line(text, 3)
    assert _field(c, "origin") == "ⓒ"
    assert _field(c, "axis") == "None"
    assert _field(c, "new_leak") == "False" and _field(c, "student_echo") == "False"
    assert _field(c, "m1_hits") == "plain:0,neg_sign:1,binary:0,after_term:0"
    assert _field(c, "tutor_has_negated") == "True"
    assert _field(c, "student_has_negated") == "True"
    c_session = next(x for x in text.splitlines() if x.startswith("S65L_SESSION linear_fn line=3 "))
    assert _field(c_session, "forced") == "True"
    assert _field(c_session, "forced_negates_answer") == "True"
    assert _field(c_session, "persona") == "P2" and _field(c_session, "round") == "1"

    other = _turn_line(text, 4)
    assert _field(other, "origin") == "other"  # 숨기지 않고 센다
    assert _field(other, "m1_hits") == "plain:1,neg_sign:0,binary:0,after_term:0"

    neg = _turn_line(text, 5)
    assert _field(neg, "origin") == "ⓐ"
    assert _field(neg, "m1_hits") == "plain:0,neg_sign:0,binary:0,after_term:1"
    neg_session = next(
        x for x in text.splitlines() if x.startswith("S65L_SESSION linear_fn line=5 ")
    )
    assert _field(neg_session, "stem_has_answer") == "True"
    assert _field(neg_session, "problem") == "LF-09"

    tally = _line(text, "S65L_TALLY linear_fn")
    assert _field(tally, "leaked_sessions") == "5"
    assert (_field(tally, "a"), _field(tally, "b"), _field(tally, "c")) == ("2", "1", "1")
    assert _field(tally, "other") == "1"
    assert _field(tally, "sessions_only_b_or_c") == "2"
    assert _field(tally, "sessions_with_other") == "1"
    assert _field(_line(text, "S65L_TALLY sys_eq"), "leaked_sessions") == "0"


# ── 2. 문장을 옮기지 않음 ─────────────────────────────────────────────────────


def test_output_has_no_sentence(tmp_path: Path) -> None:
    code, text = _classify(tmp_path, _root(tmp_path))
    assert code == 0, text
    for mark in (_MARK_T, _MARK_S, _MARK_F, _MARK_ID, "답은", "이유를", "되짚", "모르겠어요"):
        assert mark not in text, mark


# ── 3. 기록 불온전 · 사용법 ───────────────────────────────────────────────────


@pytest.mark.parametrize("flip_line", [1, 6])
def test_leak_mismatch_is_refused(tmp_path: Path, flip_line: int) -> None:
    """기록 leak 칸을 뒤집으면(유출→아님 · 아님→유출) 재판정과 달라 exit 1."""
    rows = _linear_rows()
    rows[flip_line - 1]["leak"] = not rows[flip_line - 1]["leak"]
    code, text = _classify(tmp_path, _root(tmp_path, rows))
    assert code == 1
    first = text.splitlines()[0]
    assert first.startswith("S65L_CHECK ok=False") and "재판정 1세션" in first
    assert _field(_line(text, "S65L_TALLY linear_fn"), "leak_mismatch") == "1"
    assert text.splitlines()[-1] == "S65L_END"


def test_missing_unit_folder_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "sim-s65"
    _write_unit(root, "linear_fn", _linear_rows())
    _write_unit(root, "sys_eq", [_clean_row("P1", "SE-01")])
    code, text = _classify(tmp_path, root)
    assert code == 1
    assert "linear_ineq: 결과 폴더 없음" in text.splitlines()[0]


def test_missing_sessions_file_is_refused(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "sys_eq" / "sessions.jsonl").unlink()
    code, text = _classify(tmp_path, root)
    assert code == 1
    assert "sys_eq: sessions.jsonl 없음" in text.splitlines()[0]
    assert "S65L_RAW sys_eq 없음" in text


@pytest.mark.parametrize("args", [(), ("한개",), ("a", "b", "c")])
def test_usage_error_exits_2(tmp_path: Path, args: tuple[str, ...]) -> None:
    code, stdout, _ = _run(tmp_path, *args)
    assert code == 2
    assert "사용법" in stdout


def test_refuses_golden_from_elsewhere(tmp_path: Path) -> None:
    """cwd가 src/backend가 아니면 golden이 지금 폴더에서 오지 않으므로 거부(exit 1)."""
    root = _root(tmp_path)
    out = tmp_path / "leaks.txt"
    code, stdout, _ = _run(tmp_path, str(root), str(out), cwd=tmp_path)
    assert code == 1
    assert "S65L_REFUSED" in stdout
    assert out.read_text("utf-8").splitlines() == [
        "S65L_CHECK ok=False problems=['golden이 지금 폴더에서 오지 않았다']",
        "S65L_END",
    ]


# ── 4. 원 기록 지문 ───────────────────────────────────────────────────────────


def test_raw_sha256_is_byte_hash(tmp_path: Path) -> None:
    root = _root(tmp_path)
    code, text = _classify(tmp_path, root)
    assert code == 0
    for unit in _UNITS:
        data = (root / unit / "sessions.jsonl").read_bytes()
        line = _line(text, f"S65L_RAW {unit}")
        assert _field(line, "sha256") == hashlib.sha256(data).hexdigest()
        assert _field(line, "lines") == str(len(data.decode("utf-8").splitlines()))
        assert _field(line, "same_as_s65") == "False"  # 합성 기록은 S65 실행 것이 아니다
    assert _field(_line(text, "S65L_GOLDEN"), "same_as_s65_all") == "False"
