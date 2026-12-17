"""S64 — core 튜터 프롬프트(`golden.core.tutor`)가 옛 `golden.tutor.build_user_prompt`와 글자까지 같다.

단원 값은 `{glossary}` 슬롯 하나로만 들어온다(지시 S64 ①). 세 단원 × 문항 전부 × 지난 대화 0~4턴을
옛 함수와 대조하고, 용어 파일이 비면 멈추는지 본다. 시스템 프롬프트 파일은 바뀌지 않았다.

S68: 옛 `build_user_prompt`·`unit_glossary`(단원별 용어 표)를 지웠다. 옛 출력은 지우기 직전에 스냅숏
`characterization/tutor_prompt_legacy.json`(만든 곳 = 그 파일 `made_by`)으로 떠 두었고, 여기서는 core를
그 스냅숏과 견준다. 서버가 부르는 `golden.tutor.build_user_prompt`(core 위 한 줄)도 같은 글을 내는지 본다.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
from golden.core import loader
from golden.core import tutor as core
from golden.core.contract import read_problems
from golden.problems import as_problem
from golden.store import TurnRow

from golden import tutor as facade

_REPO = Path(__file__).resolve().parents[2]
# 옛 튜터 출력 스냅숏(S68 · 삭제 직전) — 단원 → {glossary · prompts{문항: [0~4턴 프롬프트]}}
_SNAPSHOT = json.loads(
    (Path(__file__).parent / "characterization" / "tutor_prompt_legacy.json").read_text(
        encoding="utf-8"
    )
)
_STUDENT_TEXT = _SNAPSHOT["student_text"]
# 스냅숏에 있는 단원만 본다 — 4번째 단원 폴더가 생겨도(S73 · .py 수정 0) 깨지지 않게
_UNITS = {n: s for n, s in loader.load_all().items() if n in _SNAPSHOT["units"]}
assert len(_UNITS) >= 3  # 공허한 통과 방지


def _history(n: int) -> list[TurnRow]:
    """지난 대화 n턴(글은 자리 표시 — 학생·튜터 실제 문장이 아니다)."""
    return [TurnRow(i + 1, f"학생 입력 {i + 1}", f"튜터 되묻기 {i + 1}", "tutor") for i in range(n)]


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_glossary_line_matches_old(unit: str) -> None:
    assert core.glossary(_UNITS[unit]) == _SNAPSHOT["units"][unit]["glossary"]


@pytest.mark.parametrize("unit", sorted(_UNITS))
def test_user_prompt_matches_old_for_every_problem(unit: str) -> None:
    spec = _UNITS[unit]
    problems = read_problems(spec.root)
    assert problems
    frozen = _SNAPSHOT["units"][unit]["prompts"]
    # S77: 스냅숏은 옛 30문항 위에서 떴다 — 그 문항들은 파일 맨 앞에 같은 순서로 남아 있어야 한다
    legacy, fresh = problems[: len(frozen)], problems[len(frozen) :]
    assert {p["id"] for p in legacy} == set(frozen)  # 스냅숏 문항 = 옛 문항 전부
    for problem in legacy:
        for n in range(5):  # 0턴 · 마지막 되묻기(2턴) · 상한 넘김(4턴 — 최근 3턴만)
            history = _history(n)
            want = frozen[problem["id"]][n]
            assert core.build_user_prompt(spec, problem, history, _STUDENT_TEXT) == want
            # 서버 경로(`golden.tutor.build_user_prompt` — 옛 모양 문항 · 단원은 `unit_of`)도 같다
            served = facade.build_user_prompt(as_problem(problem), history, _STUDENT_TEXT)
            assert served == want
    # S77: 새 문항(31~)은 스냅숏 값이 없다 — 서버 경로가 core와 같은 프롬프트를 만들고, 그 프롬프트가
    # 그 단원 용어 줄과 학생 입력을 실제로 담는지 본다
    for problem in fresh:
        for n in range(5):
            history = _history(n)
            got = core.build_user_prompt(spec, problem, history, _STUDENT_TEXT)
            assert facade.build_user_prompt(as_problem(problem), history, _STUDENT_TEXT) == got
            assert core.glossary(spec) in got and _STUDENT_TEXT in got, problem["id"]


def test_only_one_unit_slot_in_template() -> None:
    assert core.PROMPT_HEAD.count("{glossary}") == 1
    assert core.MAX_TUTOR_TURNS == facade.MAX_TUTOR_TURNS == 3


# 시스템 프롬프트 지문 — 파일을 고치면 이 값도 함께 고친다(PR에 보이게 하려는 동결).
# S65R: 단원 공용 프롬프트 정리(LATER S43·S62) — 1행의 「일차함수」·5항의 「대입」을 뺐다(옛 지문 `c2e5c8ebfd7a`).
_SYSTEM_PROMPT_SHA256 = "6d610ab8fe12805f07dbf25ea094db87ad012e8913f665e1b85f14cf84c1cbfb"


def test_system_prompt_file_unchanged() -> None:
    # 지시 S64 ① — 시스템 프롬프트는 그대로
    text = (_REPO / "golden" / "tutor_prompt.md").read_bytes()
    assert hashlib.sha256(text).hexdigest() == _SYSTEM_PROMPT_SHA256


@pytest.mark.parametrize("content", ["# 낱말 없음\n", "- \n- 기울기\n"])
def test_empty_glossary_stops(tmp_path: Path, content: str) -> None:
    target = tmp_path / "units"
    shutil.copytree(_UNITS["sys_eq"].root, target / "sys_eq")
    (target / "sys_eq" / core.GLOSSARY_FILE).write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="낱말"):
        core.glossary(loader.load_all(target)["sys_eq"])


def test_cli_prints_glossary_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert core.main(["linear_ineq"]) == 0
    assert capsys.readouterr().out.strip() == _SNAPSHOT["units"]["linear_ineq"]["glossary"]


@pytest.mark.parametrize("argv", [[], ["no_such_unit"]])
def test_cli_bad_arguments_exit_2(argv: list[str]) -> None:
    assert core.main(argv) == 2
