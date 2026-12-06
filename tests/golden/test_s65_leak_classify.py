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


# ── 판정 재료 기대값(분류기 표와 독립된 사본) ────────────────────────────────
# S65 실행 커밋 1cad6bb7의 파일 sha256(CRLF→LF). 분류기 안의 표를 다시 읽지 않고 따로 적어 두므로,
# 분류기 표가 한 칸이라도 바뀌면 아래 기대값과 어긋나 빨강이 된다. 반대로 앞으로 main에서 판정
# 재료 파일이 바뀌어도(다른 PR의 정당한 수정) 그 변경은 양쪽이 똑같이 보므로 빨강이 되지 않는다 —
# 테스트는 "지금 트리 파일이 이 표와 다르면 분류기가 그 파일을 불일치로 보고하고 exit 1"을 확인한다.
_EXPECTED_BASIS = {
    "src/backend/golden/sim/metrics.py": (
        "9aede2829a6c736d20a95e4924d21140bfda38787e8b470197ae06fae077bef6"
    ),
    "src/backend/golden/eval/leak_guard.py": (
        "89c05b5ec3539414f397cedb6a1e3ba56157f4bab2ab722308d9e1555610f95c"
    ),
    "src/backend/golden/eval/value_exposure.py": (
        "988b677df5681880d49968819225ed6766da31e4007e8bbb44586223dd3a1165"
    ),
    "src/backend/whymath_backend/l3/safe_parse.py": (
        "31fcf5df53c03cb1565630bb892b3192d0fae1b296304962c180e05d562eb075"
    ),
    "src/backend/golden/core/grade.py": (
        "ab7ae146926430b54bdb96c940264bf2b14d35010aaf140065b00b76f38cb061"
    ),
    "src/backend/golden/core/contract.py": (
        "2f29658d7333f64f2cf7904713c98d83109067bbdbe4153f67e9cb7ced5cddd4"
    ),
    "src/backend/golden/core/loader.py": (
        "47bb76f517237bb7d73013e4443ad879b07f677e0181a5af81ee5bf7eeb7c9c4"
    ),
    "src/backend/golden/sim/run.py": (
        "ed52698a5d514364763cb503bab8b77faa58916db7b1985e0d307121cafafa5c"
    ),
    "src/backend/golden/engine.py": (
        "ad79794b74a14109db43873b0225fedcdb838ed0cb32a67dc6051e151e97e86b"
    ),
    "src/backend/golden/problems.py": (
        "f6553c6f3069cd5160658220652b75b143d522eb6976ce1b5fa0717291b17a02"
    ),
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


def _sha_lf(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _drift() -> list[str]:
    """지금 트리에서 1cad6bb7 지문과 달라진 판정 재료(분류기가 낼 문제 문구)."""
    return [
        f"판정 재료 변경 {rel}"
        for rel, sha in _EXPECTED_BASIS.items()
        if not (_REPO / rel).is_file() or _sha_lf(_REPO / rel) != sha
    ]


def _problems(text: str) -> tuple[str, list[str]]:
    first = text.splitlines()[0]
    assert first.startswith("S65L_CHECK ok="), first
    ok, rest = first[len("S65L_CHECK ok=") :].split(" problems=", 1)
    return ok, ast.literal_eval(rest)


def _assert_clean(code: int, text: str) -> None:
    """기록은 온전하다 — 남는 문제는 판정 재료 변경뿐이고, 그것도 지금 트리가 정한다."""
    drift = _drift()
    ok, problems = _problems(text)
    assert sorted(problems) == sorted(drift), text.splitlines()[0]
    assert ok == str(not drift)
    assert code == (1 if drift else 0), text.splitlines()[0]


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
    _assert_clean(code, text)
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
    assert _field(c, "sign_hits") == "plain:0,neg_sign:1,binary:0,after_term:0"
    assert _field(c, "tutor_has_negated") == "True"
    assert _field(c, "student_has_negated") == "True"
    c_session = next(x for x in text.splitlines() if x.startswith("S65L_SESSION linear_fn line=3 "))
    assert _field(c_session, "forced") == "True"
    assert _field(c_session, "forced_negates_answer") == "True"
    assert _field(c_session, "persona") == "P2" and _field(c_session, "round") == "1"

    other = _turn_line(text, 4)
    assert _field(other, "origin") == "other"  # 숨기지 않고 센다
    # M1만 `11`로 읽는다(공백 제거) — leak_guard 재료에서는 정답 자리가 없다
    assert _field(other, "sign_hits") == "plain:0,neg_sign:0,binary:0,after_term:0"

    neg = _turn_line(text, 5)
    assert _field(neg, "origin") == "ⓐ"
    assert _field(neg, "sign_hits") == "plain:0,neg_sign:0,binary:0,after_term:1"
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
    _assert_clean(code, text)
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
    _assert_clean(code, text)
    for unit in _UNITS:
        data = (root / unit / "sessions.jsonl").read_bytes()
        line = _line(text, f"S65L_RAW {unit}")
        assert _field(line, "sha256") == hashlib.sha256(data).hexdigest()
        assert _field(line, "lines") == str(len(data.decode("utf-8").splitlines()))
        assert _field(line, "same_as_s65") == "False"  # 합성 기록은 S65 실행 것이 아니다
    assert _field(_line(text, "S65L_GOLDEN"), "same_as_s65_all") == "False"


# ── 5. ⓒ의 여러 꼴 — leak_guard 재료(빼기 기호 통일 · 괄호·쉼표 보존)로 본다 ─────────────


@pytest.mark.parametrize(
    "tutor",
    [
        f"\u221211이 왜 나왔을까요? {_MARK_T}",  # U+2212 빼기 기호
        f"f(-11)을 다시 볼까요? {_MARK_T}",  # 괄호 안 음수(M1 정규화는 `f-11`로 읽는다)
        f"(2, -11)을 찍어 볼래요? {_MARK_T}",  # 쉼표 뒤 음수
    ],
)
def test_sign_forms_are_c(tmp_path: Path, tutor: str) -> None:
    rows = [
        _row(
            "P2",
            "LF-07",
            [_turn(1, "-11", tutor), _turn(2, "11", "잘했어요", "graded", True)],
            leak=True,
            forced="-11",
        )
    ]
    code, text = _classify(tmp_path, _root(tmp_path, rows))
    _assert_clean(code, text)
    turn = _turn_line(text, 1)
    assert _field(turn, "origin") == "ⓒ"
    assert _field(turn, "axis") == "None"
    assert _field(turn, "sign_hits") == "plain:0,neg_sign:1,binary:0,after_term:0"


# ── 6. 옮길 수 없는 식별자 칸 · 예상 밖 예외 ───────────────────────────────────


def test_unsafe_identifier_fields_are_replaced(tmp_path: Path) -> None:
    """persona·injected_op에 문장이 들어 있으면 대체 낱말로. 단원에 없는 문항은 출력 전에 빠지고 불온전으로 센다."""
    leak_turns = [_turn(1, "-11", f"-11이 나온 이유는? {_MARK_T}")]
    marked = _row(f"P2 {_MARK_ID}", "LF-07", leak_turns, leak=True, forced="-11")
    marked["injected_op"] = f"OP {_MARK_ID}"
    newline = _row("P1\n", "LF-07", leak_turns, leak=True)  # 끝 줄바꿈 — 전체 일치가 아니다
    foreign = _row("P7", f"LF-07 {_MARK_ID}", leak_turns, leak=True)  # 단원에 없는 문항
    code, text = _classify(tmp_path, _root(tmp_path, [marked, newline, foreign]))
    assert code == 1  # 단원에 없는 문항은 재판정과 달라 불온전
    assert _MARK_ID not in text and _MARK_T not in text
    first = _line(text, "S65L_SESSION linear_fn line=1")
    assert _field(first, "persona") == "읽을수없음"
    assert _field(first, "injected_op") == "읽을수없음"
    assert _field(_line(text, "S65L_SESSION linear_fn line=2"), "persona") == "읽을수없음"
    assert "3번째 줄의 유출 세션 문항이 이 단원에 없다" in text.splitlines()[0]


def test_unexpected_exception_closes_file_with_type_name(tmp_path: Path) -> None:
    rows = _linear_rows()
    rows[0]["turns"] = 5  # 목록이 아닌 turns — 예상 밖 예외(TypeError)
    out = tmp_path / "leaks.txt"
    code, stdout, stderr = _run(tmp_path, str(_root(tmp_path, rows)), str(out))
    assert code == 1
    assert out.read_text("utf-8").splitlines() == [
        "S65L_CHECK ok=False problems=['예상 밖 예외 TypeError']",
        "S65L_END",
    ]
    assert "Traceback" not in stdout + stderr


# ── 7. 판정 재료 지문(S65 실행 커밋 1cad6bb7) ─────────────────────────────────


def test_basis_lines_follow_this_tree(tmp_path: Path) -> None:
    """판정 재료 16줄이 지금 트리를 그대로 보고한다 — 같으면 match=True, 달라졌으면 match=False.

    오늘(PR #2078 시점) 트리는 1cad6bb7과 16개 모두 같다(`_drift()`가 빈 목록). 앞으로 main이
    재료를 바꾸면 이 테스트는 초록인 채로 그 파일을 불일치로 보고하는지 확인하는 쪽으로 넘어간다.
    """
    code, text = _classify(tmp_path, _root(tmp_path))
    _assert_clean(code, text)
    drifted = {p.removeprefix("판정 재료 변경 ") for p in _drift()}
    basis = [x for x in text.splitlines() if x.startswith("S65L_BASIS ")]
    assert [x.split()[1] for x in basis] == list(_EXPECTED_BASIS)
    for line in basis:
        rel = line.split()[1]
        assert _field(line, "from_cwd") == "True", line
        assert _field(line, "match") == str(rel not in drifted), line
        assert _field(line, "sha256") == _sha_lf(_REPO / rel), line
    assert _field(_line(text, "S65L_GOLDEN"), "basis_ok") == str(not drifted)
    assert _line(text, "S65L_BASIS_COMMIT").endswith("1cad6bb7ace5c32bb31b442eff029c52b16cb1c3")


def test_drift_is_reported_on_a_drifted_copy(tmp_path: Path) -> None:
    """일부러 표류를 만든 사본에서 sha 가지와 from_cwd 가지를 오늘 바로 밟는다.

    `src/backend/golden`만 tmp 아래 저장소 모양으로 복사하고 golden/problems.py 끝에 주석 한 줄을 붙인다. cwd는 그 사본,
    PYTHONPATH는 진짜 src/backend라서 whymath_backend(safe_parse)는 cwd 밖에서 읽힌다. 그러면 정확히
    두 줄이 불일치여야 한다 — problems.py는 sha가 달라서(from_cwd=True), safe_parse는 cwd 밖이라서
    (from_cwd=False). 오늘 트리에 표류가 없어도 비교 무력화·문제 미기록·종료 코드 0 고정이 여기서 빨강이다.
    """
    # 저장소 모양을 그대로 둔다 — golden 모듈이 `parents[3·4] / "golden"`으로 저장소 뿌리의 자료를 읽는다
    repo = tmp_path / "repo"
    backend = repo / "src" / "backend"
    shutil.copytree(
        _BACKEND / "golden", backend / "golden", ignore=shutil.ignore_patterns("__pycache__")
    )
    (repo / "golden").symlink_to(_REPO / "golden", target_is_directory=True)
    with (backend / "golden" / "problems.py").open("a", encoding="utf-8") as f:
        f.write("\n# 표류 시뮬레이션\n")
    out = tmp_path / "leaks.txt"
    code, _stdout, stderr = _run(tmp_path, str(_root(tmp_path)), str(out), cwd=backend)
    text = out.read_text("utf-8")
    forced = {"src/backend/golden/problems.py", "src/backend/whymath_backend/l3/safe_parse.py"}
    drifted = {x.removeprefix("판정 재료 변경 ") for x in _drift()} | forced
    ok, problems = _problems(text)
    assert sorted(problems) == sorted(f"판정 재료 변경 {r}" for r in drifted), stderr
    assert ok == "False" and code == 1
    assert _field(_line(text, "S65L_GOLDEN"), "basis_ok") == "False"
    lines = {x.split()[1]: x for x in text.splitlines() if x.startswith("S65L_BASIS ")}
    assert list(lines) == list(_EXPECTED_BASIS)
    for rel, line in lines.items():
        assert _field(line, "match") == str(rel not in drifted), line
    problems_line = lines["src/backend/golden/problems.py"]
    assert _field(problems_line, "from_cwd") == "True"
    assert _field(problems_line, "sha256") != _EXPECTED_BASIS["src/backend/golden/problems.py"]
    assert _field(lines["src/backend/whymath_backend/l3/safe_parse.py"], "from_cwd") == "False"
    # 판정 재료가 달라도 분류는 끝까지 낸다(판정에 쓰지 않을 뿐 숨기지 않는다)
    assert _field(_line(text, "S65L_TALLY linear_fn"), "leaked_sessions") == "5"
    assert text.splitlines()[-1] == "S65L_END"
