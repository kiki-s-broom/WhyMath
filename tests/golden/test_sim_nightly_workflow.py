"""야간 스모크 워크플로 `.github/workflows/golden-sim-nightly.yml` — 360 = 120 × 3단원(S47 · 인용 F-Q1 → S59 · F-Q2).

무엇을 고정하는가(지시문 S47 할 일 · 완료 기준 ③)
1. YAML로 읽힌다 · 잡 `sim-smoke`는 가짜 모드(`GOLDEN_FAKE_LLM=1`)다 — CI는 실제 LLM을 부르지 않는다.
2. 러너 스텝이 단원마다 하나씩 셋이다(일차함수 · 연립 · 일차부등식 — S59) · 각 120세션 · 합계 360.
3. 결과 폴더가 단원마다 다르다(같은 폴더면 둘째 실행이 첫째 보고서를 지운다 — run.py).
4. 둘째·셋째 스텝은 앞 단원이 빨강이어도 돈다(`!cancelled()`) — 앞 단원 실패가 뒤 단원을 숨기지 않게.
5. 러너 스텝은 러너 명령 자신이다(파이프·echo·`|| true`가 종료 코드를 가리지 않게) · 잡의 마지막
   스텝도 러너다.
6. 빨강이면 열린 PR에 `sim-red` 라벨을 붙이는 잡은 그대로다.
7. S68: 러너 스텝에 `--engine`이 없다(엔진은 core 하나 · 러너가 그 플래그를 더는 받지 않는다 —
   S65~S67은 세 스텝 모두 `--engine core`였다).
8. 잡 이름·머리 주석의 세션 수 표기가 실제 스텝과 맞는다(낡은 「240 = 120 × 2단원」 표기 금지 · S65 검토).
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

import pytest
import yaml

from golden.sim import run

_WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "golden-sim-nightly.yml"
_RUNNER = "python -m golden.sim.run"


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    data = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _runner_steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    steps = workflow["jobs"]["sim-smoke"]["steps"]
    return [s for s in steps if _RUNNER in str(s.get("run", ""))]


def _args(step: dict[str, Any]) -> dict[str, str]:
    """러너 명령의 `--이름 값` 쌍."""
    tokens = shlex.split(str(step["run"]))
    assert tokens[:3] == ["python", "-m", "golden.sim.run"], tokens
    rest = tokens[3:]
    assert len(rest) % 2 == 0, rest
    return {rest[i]: rest[i + 1] for i in range(0, len(rest), 2)}


def test_fake_mode_and_schedule(workflow: dict[str, Any]) -> None:
    job = workflow["jobs"]["sim-smoke"]
    assert job["env"]["GOLDEN_FAKE_LLM"] == "1"
    assert job["defaults"]["run"]["working-directory"] == "src/backend"
    on = workflow.get("on", workflow.get(True))  # PyYAML은 `on:`을 True로 읽는다
    assert on["schedule"] and "workflow_dispatch" in on


def test_three_units_120_each_total_360(workflow: dict[str, Any]) -> None:
    # S59: 세 번째 단원(일차부등식)을 더해 360 = 120 × 3단원(3단계 공통 규칙 12)
    steps = _runner_steps(workflow)
    args = [_args(s) for s in steps]
    # S73: 네 번째 단원(다항식의 곱셈과 나눗셈)을 더해 480 = 120 × 4단원
    assert [a["--unit"] for a in args] == ["linear_fn", "sys_eq", "linear_ineq", "poly_muldiv"]
    assert all(int(a["--sessions"]) == run.SMOKE_SESSIONS for a in args)
    assert sum(int(a["--sessions"]) for a in args) == 480
    assert {a["--unit"] for a in args} == set(run.unit_choices()) - {"mixed"}
    # 1단계 스모크와 같은 페르소나 넷(120 = 30문항 × 4 × 1회)
    assert all(a["--personas"] == "P1,P2,P5,P7" for a in args)
    assert all(int(a["--sessions"]) == 30 * len(a["--personas"].split(",")) for a in args)


def test_out_dirs_differ_per_unit(workflow: dict[str, Any]) -> None:
    dirs = [_args(s)["--out-dir"] for s in _runner_steps(workflow)]
    assert len(set(dirs)) == len(dirs) == 4
    units = ("linear_fn", "sys_eq", "linear_ineq", "poly_muldiv")
    assert all(d.endswith(u) for d, u in zip(dirs, units, strict=True))


def test_later_units_run_even_if_an_earlier_one_fails(workflow: dict[str, Any]) -> None:
    # S59: 셋째 스텝도 앞 단원이 빨강이어도 돈다
    first, *later = _runner_steps(workflow)
    assert "if" not in first and len(later) == 3
    for step in later:
        assert re.fullmatch(r"\$\{\{\s*!cancelled\(\)\s*\}\}", str(step.get("if", "")))


def test_runner_steps_are_the_bare_runner_command(workflow: dict[str, Any]) -> None:
    steps = workflow["jobs"]["sim-smoke"]["steps"]
    for step in _runner_steps(workflow):
        text = str(step["run"]).strip()
        assert "\n" not in text and not re.search(r"[|;&]|\becho\b|\|\|", text), text
    assert _RUNNER in str(steps[-1].get("run", ""))


def test_steps_have_no_engine_flag_and_the_runner_rejects_it(workflow: dict[str, Any]) -> None:
    # S68: 옛 길을 지워 엔진은 core 하나다 — 스텝에 `--engine`이 남으면 러너가 argparse 오류로 죽는다
    args = [_args(s) for s in _runner_steps(workflow)]
    assert len(args) == 4
    assert all("--engine" not in a for a in args)
    assert not hasattr(run, "ENGINE_CHOICES")  # 플래그 선택지 자체가 없다
    with pytest.raises(SystemExit) as exc:
        run.main(["--engine", "core"], environ={})
    assert exc.value.code == 2  # argparse: 모르는 인자


def test_job_name_and_header_match_the_steps(workflow: dict[str, Any]) -> None:
    # S65 검토: 단원을 더할 때 잡 이름·머리 주석이 옛 숫자로 남지 않게 실제 스텝에서 낸 값과 대조한다
    args = [_args(s) for s in _runner_steps(workflow)]
    want = f"{sum(int(a['--sessions']) for a in args)} = 120 × {len(args)}단원"
    assert want == "480 = 120 × 4단원"
    assert want in workflow["jobs"]["sim-smoke"]["name"]
    header = _WORKFLOW.read_text(encoding="utf-8").split("\nname:", 1)[0]
    assert want in header
    # 낡은 표기 — 이력 줄(「120 → 240 → 360」)은 괜찮지만 현재 상태를 240·두 단원으로 적으면 안 된다
    for stale in ("240세션", "× 2단원", "두 단원", "둘 중 하나"):
        assert stale not in header, stale
        assert stale not in workflow["jobs"]["sim-smoke"]["name"], stale


def test_label_job_still_follows_failure(workflow: dict[str, Any]) -> None:
    label = workflow["jobs"]["label-sim-red"]
    assert label["needs"] == "sim-smoke" and label["if"] == "failure()"
