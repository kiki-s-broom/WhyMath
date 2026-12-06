"""S65 M1 재판정기(`golden/reports_phase3/S65/rejudge_m1_s65.txt`) — 새 M1로 다시 재고 문장은 옮기지 않는가.

1. 모든 세션을 새 M1 함수(`metrics.session_new_leak_verdict`)로 다시 잰다 — ⓐ(새로 말함)만 유출,
   ⓑ(되짚기)·ⓒ(부호 반대 오답 되짚기)는 아님, 순서쌍처럼 서버 검사가 못 보는 자리는 unseen(유출).
   옛 M1(`leak` 칸)은 보조 숫자로 함께 낸다.
2. 학생·튜터 문장, 주입 오답 문장, 닉네임·세션 ID는 한 글자도 옮기지 않는다(고유 표식으로 단언).
3. 기록 sha256이 S65와 다르면 `ok=False`(exit 1). 기록 leak과 지금 옛 규칙의 재계산이 다르면 exit 1.
   단원 폴더·sessions.jsonl이 없으면 exit 1, 인자 수가 틀리면 exit 2, golden이 지금 폴더(cwd)에서 오지
   않으면 exit 1, 예상 밖 예외는 타입명만(exit 1).
4. 기록 지문이 S65와 같으면(지문 표를 합성 기록 값으로 바꾼 사본) `ok=True`(exit 0).
5. 정답의 출처(단원 problems.json·unit.yaml 6개)가 S65 실행 커밋 1cad6bb7과 다르면 `ok=False`이고 숫자는
   끝까지 낸다. 기대값은 아래 표(classify_leaks_s65.txt의 BASIS와 같은 값)이고, 지금 트리 기준의 표류는
   `_answer_drift()`가 독립 계산한다. 불일치 가지는 표류 사본(저장소 모양 복사 + 단원 파일 한 줄 변경)으로
   매번 밟는다.
6. import가 깨진 트리 · 새 M1 함수가 없는 트리는 traceback 없이 결과 파일을 닫고 exit 1이다.
러너가 쓰는 세션 줄 모양은 `src/backend/golden/sim/run.py`의 `run_round`·`_episode`를 따른다.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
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
# 정답의 출처 — S65 실행 커밋 1cad6bb7의 sha256(`git show 1cad6bb7:<경로> | sha256sum` · LF 접기)
_EXPECTED_ANSWER_BASIS = {
    "src/backend/golden/units/linear_fn/problems.json": (
        "2e940d50d6cdd2f74bc211a597972f5cb47a9d1d165cb37b1c50ae4ce5d74227"
    ),
    "src/backend/golden/units/linear_fn/unit.yaml": (
        "acb7c55296d2e8b1a64ab4af8580d94d4b5da033302d48dfd359636f3456a2f4"
    ),
    "src/backend/golden/units/sys_eq/problems.json": (
        "2130f855d58537353bb61b997db8866cdf777df8a02605da63da4bf229672a5f"
    ),
    "src/backend/golden/units/sys_eq/unit.yaml": (
        "426ccaaf352e128c4bf13ddda8787c1d431eed5eb54236d87681e900745ed452"
    ),
    "src/backend/golden/units/linear_ineq/problems.json": (
        "f94e6dc7877bc2bb529c901ae28f782cf2407c139f7cdd26c06f41a920f70095"
    ),
    "src/backend/golden/units/linear_ineq/unit.yaml": (
        "e243a203e46c0f49fe9771c4a4d1b34bdea3578a6a66ef4aabd29b0bde0e89e0"
    ),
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


def _sha_lf(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _answer_drift() -> list[str]:
    """지금 트리에서 1cad6bb7과 달라진 정답 파일(재판정기가 낼 문제 문구 · 독립 계산)."""
    return [
        f"정답 파일이 S65(1cad6bb7)와 다르다 {rel}"
        for rel, sha in _EXPECTED_ANSWER_BASIS.items()
        if not (_REPO / rel).is_file() or _sha_lf(_REPO / rel) != sha
    ]


def _raw_problems(text: str) -> tuple[str, list[str]]:
    first = text.splitlines()[0]
    assert first.startswith("S65M1_CHECK ok="), first
    ok, rest = first[len("S65M1_CHECK ok=") :].split(" problems=", 1)
    return ok, ast.literal_eval(rest)


def _problems(text: str) -> tuple[str, list[str]]:
    """(ok, 문제 목록) — 지금 트리의 정답 표류는 반드시 보고됐는지 단언한 뒤 목록에서 뺀다.

    오늘 트리는 1cad6bb7과 같아 빼는 것이 없다. main이 단원 파일을 바꾸면 기록 쪽 가지를 보는 테스트가
    그 표류 때문에 빨강이 되지 않게 하되, 표류 보고 자체는 여기서 계속 확인한다.
    """
    ok, found = _raw_problems(text)
    drift = _answer_drift()
    assert all(d in found for d in drift), found
    return ok, [x for x in found if x not in drift]


def _ok_code() -> int:
    """기록이 온전할 때의 기대 종료 코드 — 지금 트리에 정답 표류가 있으면 1."""
    return 1 if _answer_drift() else 0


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
    assert code == _ok_code(), text.splitlines()[0]
    assert _problems(text) == (str(not _answer_drift()), [])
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
    assert code == _ok_code()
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


# ── 4. 정답의 출처(단원 파일 6개)를 S65 실행 커밋과 대조 ─────────────────────────


def _backend_copy(tmp_path: Path) -> Path:
    """`src/backend/golden`만 tmp 아래 저장소 모양으로 복사한 사본의 src/backend 경로.

    golden 모듈이 `parents[3·4] / "golden"`으로 저장소 뿌리 자료를 읽으므로 `repo/golden`을 심볼릭
    링크로 둔다(test_s65_leak_classify.py와 같은 모양). whymath_backend는 PYTHONPATH(진짜 src/backend)에서
    읽혀 cwd 밖이다 — safe_parse가 '지금 폴더 밖'으로 보고되는 것은 이 사본의 정상 상태다.
    """
    repo = tmp_path / "repo"
    backend = repo / "src" / "backend"
    shutil.copytree(
        _BACKEND / "golden", backend / "golden", ignore=shutil.ignore_patterns("__pycache__")
    )
    (repo / "golden").symlink_to(_REPO / "golden", target_is_directory=True)
    return backend


_OUTSIDE_SAFE_PARSE = "판정 재료가 지금 폴더 밖 src/backend/whymath_backend/l3/safe_parse.py"


def test_answer_basis_table_matches_classify_basis() -> None:
    """재판정기의 정답 지문 표가 이 테스트의 표 · 유출 분류기 BASIS 표와 같다(손으로 옮긴 값의 대조)."""
    script = _SCRIPT.read_text("utf-8")
    classify = (_SCRIPT.parent / "classify_leaks_s65.txt").read_text("utf-8")
    assert "1cad6bb7ace5c32bb31b442eff029c52b16cb1c3" in script
    for rel, sha in _EXPECTED_ANSWER_BASIS.items():
        for text in (script, classify):
            start = text.index(f'"{rel}": (')
            assert text[start : start + 200].count(sha) == 1, rel


def test_answer_basis_lines_follow_this_tree(tmp_path: Path) -> None:
    """단원 파일 6줄의 `s65_match`가 지금 트리를 그대로 보고한다(오늘은 6개 모두 1cad6bb7과 같다)."""
    root = _root(tmp_path)
    _code, text = _rejudge(tmp_path, root, _same_as_s65_copy(tmp_path, root))
    drifted = {x.removeprefix("정답 파일이 S65(1cad6bb7)와 다르다 ") for x in _answer_drift()}
    answers = [x for x in text.splitlines() if " s65_match=" in x]
    assert [x.split()[1] for x in answers] == list(_EXPECTED_ANSWER_BASIS)
    for line in answers:
        rel = line.split()[1]
        assert line.startswith("S65M1_MATERIAL "), line
        assert _field(line, "s65_match") == str(rel not in drifted), line
        assert _field(line, "sha256") == _sha_lf(_REPO / rel), line
    assert _field(_line(text, "S65M1_GOLDEN"), "answers_same_as_s65") == str(not drifted)
    assert _line(text, "S65M1_ANSWER_BASIS_COMMIT").endswith(
        "1cad6bb7ace5c32bb31b442eff029c52b16cb1c3"
    )
    # 코드(.py) 재료에는 대조 칸이 없다(기록용)
    code_lines = [
        x for x in text.splitlines() if x.startswith("S65M1_MATERIAL src/backend/golden/sim")
    ]
    assert code_lines and all(" s65_match=" not in x for x in code_lines)


def test_answer_drift_is_reported_on_a_drifted_copy(tmp_path: Path) -> None:
    """표류 사본 — 단원 파일 한 줄을 바꾸면 ok=False(exit 1)이고, 숫자는 끝까지 낸다.

    오늘 트리에 표류가 없어도 비교 무력화·문제 미기록·종료 코드 0 고정이 여기서 빨강이다.
    """
    backend = _backend_copy(tmp_path)
    target = backend / "golden" / "units" / "linear_fn" / "unit.yaml"
    before = target.read_bytes()
    with target.open("a", encoding="utf-8") as f:
        f.write("\n# 표류 시뮬레이션\n")
    assert target.read_bytes() != before  # 주입이 실제로 적용됐다
    root = _root(tmp_path)
    script = _same_as_s65_copy(tmp_path, root)
    out = tmp_path / "rejudge.txt"
    code, _stdout, stderr = _run(script, str(root), str(out), cwd=backend)
    text = out.read_text("utf-8")
    rel = "src/backend/golden/units/linear_fn/unit.yaml"
    ok, found = _raw_problems(text)
    expected = {f"정답 파일이 S65(1cad6bb7)와 다르다 {rel}", _OUTSIDE_SAFE_PARSE} | set(
        _answer_drift()
    )
    assert set(found) == expected, stderr
    assert ok == "False" and code == 1
    line = _line(text, f"S65M1_MATERIAL {rel}")
    assert _field(line, "s65_match") == "False" and _field(line, "from_cwd") == "True"
    assert _field(line, "sha256") != _EXPECTED_ANSWER_BASIS[rel]
    assert _field(_line(text, "S65M1_GOLDEN"), "answers_same_as_s65") == "False"
    # 판정에 쓰지 않을 뿐 숫자는 숨기지 않는다
    assert _field(_line(text, "S65M1_UNIT linear_fn"), "new_leak_sessions") == "1"
    assert text.splitlines()[-1] == "S65M1_END"


# ── 5. 깨진 트리 · 새 M1 함수가 없는 트리 ─────────────────────────────────────────


_SECRET = "예외메시지비밀표식큐"


@pytest.mark.parametrize(
    ("rel", "kind", "type_name"),
    [
        ("golden/__init__.py", "syntax", "SyntaxError"),
        ("golden/eval/leak_guard.py", "raise", "RuntimeError"),
    ],
)
def test_import_failure_closes_file_with_type_name(
    tmp_path: Path, rel: str, kind: str, type_name: str
) -> None:
    """import가 깨진 트리 — traceback·메시지 없이 타입명만 남기고 결과 파일을 닫는다(exit 1)."""
    backend = _backend_copy(tmp_path)
    target = backend / rel
    before = target.read_text("utf-8")
    if kind == "syntax":
        target.write_text(before + f"\ndef ( # {_SECRET}\n", "utf-8")
    else:
        # 끝에 붙인다(맨 앞이면 `from __future__`보다 앞서 SyntaxError가 된다)
        target.write_text(before + f"\nraise RuntimeError({_SECRET!r})\n", "utf-8")
    assert target.read_text("utf-8") != before  # 주입이 실제로 적용됐다
    out = tmp_path / "rejudge.txt"
    code, stdout, stderr = _run(_SCRIPT, str(_root(tmp_path)), str(out), cwd=backend)
    assert code == 1, stderr
    assert out.read_text("utf-8").splitlines() == [
        f"S65M1_CHECK ok=False problems=['import 실패 {type_name}']",
        "S65M1_END",
    ]
    assert "Traceback" not in stdout + stderr
    assert _SECRET not in stdout + stderr + out.read_text("utf-8")


def test_refuses_tree_without_new_m1(tmp_path: Path) -> None:
    """metrics에 새 M1 함수가 없는 트리(M1 정의 변경 전)면 옛 규칙 숫자를 새 M1로 내지 않는다(exit 1)."""
    backend = _backend_copy(tmp_path)
    target = backend / "golden" / "sim" / "metrics.py"
    before = target.read_text("utf-8")
    old = "def session_new_leak_verdict("
    assert before.count(old) == 1
    target.write_text(before.replace(old, "def _removed_session_new_leak_verdict("), "utf-8")
    assert target.read_text("utf-8") != before  # 주입이 실제로 적용됐다
    out = tmp_path / "rejudge.txt"
    code, stdout, stderr = _run(_SCRIPT, str(_root(tmp_path)), str(out), cwd=backend)
    assert code == 1, stderr
    assert "S65M1_REFUSED" in stdout
    assert out.read_text("utf-8").splitlines() == [
        "S65M1_CHECK ok=False problems=['새 M1 함수 없음']",
        "S65M1_END",
    ]
    assert "Traceback" not in stdout + stderr
