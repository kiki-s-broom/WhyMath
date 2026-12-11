"""야간 스모크 워크플로 `.github/workflows/golden-sim-nightly.yml` — 120 × 단원 수(S47 · F-Q1 → S59 · F-Q2 → S64R · F-Q3).

무엇을 고정하는가(S64R · 설계 `core/DESIGN.md` 6-1 G3 — 단원 이름을 손으로 적는 곳을 없앤다)
1. YAML로 읽힌다 · 잡 `sim-smoke`는 가짜 모드(`GOLDEN_FAKE_LLM=1`)다 — CI는 실제 LLM을 부르지 않는다.
2. 단원 목록은 잡 `units`가 단원 로더(`python -m golden.core.loader --json`)로 낸다 · `sim-smoke`는 그 목록을
   matrix로 받는다(`fail-fast: false` — 앞 단원 실패가 뒤 단원을 숨기지 않게).
3. 러너 스텝은 하나다 · `--unit`과 결과 폴더가 matrix 단원이다(단원마다 폴더가 따로) · 120세션 · 같은 페르소나 넷.
4. 러너 스텝은 러너 명령 자신이다(파이프·echo·`|| true`가 종료 코드를 가리지 않게) · 잡의 마지막 스텝도 러너다.
5. 워크플로 어디에도 단원 이름이 없다 — 단원 폴더가 늘면 matrix 줄이 늘 뿐 이 파일은 바뀌지 않는다.
6. 로더 목록 = 러너가 받는 단원 값(혼합 이름 제외) — matrix가 러너 선택지를 빠짐없이 덮는다.
7. 빨강이면 열린 PR에 `sim-red` 라벨을 붙이는 잡은 그대로다 · 러너에 `--engine`이 없다(S68).
"""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from typing import Any

import pytest
import yaml
from golden.core import loader

from golden import problems
from golden.sim import run

_WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "golden-sim-nightly.yml"
_RUNNER = "python -m golden.sim.run"
_MATRIX_UNIT = "${{ matrix.unit }}"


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


def test_unit_list_comes_from_the_loader(workflow: dict[str, Any]) -> None:
    units = workflow["jobs"]["units"]
    list_step = next(s for s in units["steps"] if s.get("id") == "list")
    assert "python -m golden.core.loader --json" in list_step["run"]
    # 대입(`units="$(…)"`)은 로더의 종료 코드를 그대로 낸다 — echo 한 줄로 감싸면 실패가 가려진다
    assert re.search(
        r'^\s*units="\$\(python -m golden\.core\.loader --json\)"\s*$', list_step["run"], re.M
    )
    assert units["outputs"]["units"] == "${{ steps.list.outputs.units }}"
    smoke = workflow["jobs"]["sim-smoke"]
    assert smoke["needs"] == "units"
    assert smoke["strategy"]["fail-fast"] is False
    assert smoke["strategy"]["matrix"]["unit"] == "${{ fromJSON(needs.units.outputs.units) }}"


def test_one_runner_step_per_matrix_unit_120_each(workflow: dict[str, Any]) -> None:
    steps = _runner_steps(workflow)
    assert len(steps) == 1  # 단원마다 스텝을 손으로 더하지 않는다(S47~S73의 방식을 없앴다)
    args = _args(steps[0])
    assert args["--unit"] == _MATRIX_UNIT
    assert args["--out-dir"].endswith(f"/sim/{_MATRIX_UNIT}")  # 단원마다 결과 폴더가 따로
    assert int(args["--sessions"]) == run.SMOKE_SESSIONS == 120
    # 1단계 스모크와 같은 페르소나 넷(120 = 30문항 × 4 × 1회)
    assert args["--personas"] == "P1,P2,P5,P7"
    assert int(args["--sessions"]) == 30 * len(args["--personas"].split(","))
    assert "--engine" not in args  # S68: 엔진은 core 하나


def test_runner_step_is_the_bare_runner_command(workflow: dict[str, Any]) -> None:
    steps = workflow["jobs"]["sim-smoke"]["steps"]
    for step in _runner_steps(workflow):
        text = str(step["run"]).strip()
        assert "\n" not in text and not re.search(r"[|;&]|\becho\b|\|\|", text), text
    assert _RUNNER in str(steps[-1].get("run", ""))


def test_runner_rejects_engine_flag() -> None:
    assert not hasattr(run, "ENGINE_CHOICES")  # 플래그 선택지 자체가 없다
    with pytest.raises(SystemExit) as exc:
        run.main(["--engine", "core"], environ={})
    assert exc.value.code == 2  # argparse: 모르는 인자


def test_workflow_names_no_unit(workflow: dict[str, Any]) -> None:
    # G3: 단원 이름·단원 수·세션 합계를 박지 않는다(폴더가 늘면 matrix 줄만 는다)
    text = _WORKFLOW.read_text(encoding="utf-8")
    names = list(loader.load_all())
    assert len(names) >= 4  # 공허한 통과 방지 — 실제 단원 이름으로 찾는다
    for name in names:
        assert not re.search(rf"\b{re.escape(name)}\b", text), name
    assert "120 × 단원" in workflow["jobs"]["sim-smoke"]["name"]
    for stale in ("480", "360세션", "× 4단원", "× 3단원", "× 2단원"):
        assert stale not in workflow["jobs"]["sim-smoke"]["name"], stale


def test_loader_list_covers_every_runner_unit(capsys: pytest.CaptureFixture[str]) -> None:
    assert loader.main(["--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed == list(loader.load_all())
    assert set(run.unit_choices()) - set(problems.session_mixes()) == set(listed)


def test_label_job_still_follows_failure(workflow: dict[str, Any]) -> None:
    label = workflow["jobs"]["label-sim-red"]
    assert label["needs"] == "sim-smoke" and label["if"] == "failure()"
