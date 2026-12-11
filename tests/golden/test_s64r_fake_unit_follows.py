"""S64R(G3·G4) — 단원 폴더 하나를 가짜 ID로 복제하면 코드 변경 없이 모두가 그 단원을 집는다.

드라이런(S73R)의 예행이다. 봉인 단원과 무관한 가짜 단원이다 — 기존 단원 폴더를 임시 폴더에 복사하고
`unit.yaml`의 `unit_id`·`name_ko`와 문항 ID 접두만 바꾼다(`GOLDEN_UNITS_DIR`가 그 임시 폴더를 가리킨다).
집어야 하는 곳(완료 기준 ②): ①단원 로더 ②야간 스모크 목록(`python -m golden.core.loader --json` →
matrix) ③러너가 받는 단원 값 ④혼합 세션 구성원 ⑤`GET /golden/units`(앱 단원 목록의 원천)
⑥tests/golden e2e 수집(`test_golden_path.py` — 별도 프로세스로 수집만).
앱은 단원 목록을 `GET /golden/units`에서만 받는다 — 앱 골든 코드에 단원 문자열이 없다는 것은
`test_dart_no_unit_strings.py`가 본다.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from golden.api import app
from golden.core import loader

from golden import problems
from golden.sim import run

_REPO = Path(__file__).resolve().parents[2]
_FAKE = "zz_probe_unit"  # 폴더 이름 순으로 맨 뒤 — 혼합 순서의 끝에 붙는다
_PREFIX = "ZZ"


@pytest.fixture
def units_with_fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """진짜 단원 폴더 전부 + 가짜 단원 하나(첫 단원 복제)."""
    root = tmp_path / "units"
    shutil.copytree(loader.units_dir(), root, ignore=shutil.ignore_patterns("__pycache__"))
    source_name = next(iter(loader.load_all()))
    fake = root / _FAKE
    shutil.copytree(root / source_name, fake)
    meta = yaml.safe_load((fake / "unit.yaml").read_text(encoding="utf-8"))
    meta["unit_id"], meta["name_ko"] = _FAKE, "가짜 단원(S64R 예행)"
    (fake / "unit.yaml").write_text(yaml.safe_dump(meta, allow_unicode=True), encoding="utf-8")
    path = fake / "problems.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw["problems"] if isinstance(raw, dict) else raw
    for item in items:
        item["id"] = _PREFIX + "-" + str(item["id"]).split("-", 1)[1]
        if "unit" in item:
            item["unit"] = _FAKE
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv(loader.UNITS_DIR_ENV, str(root))
    monkeypatch.delenv(problems.UNITS_ENV, raising=False)
    return root


def test_fake_unit_is_a_valid_unit(units_with_fake: Path) -> None:
    specs = loader.load_all()
    assert _FAKE in specs and specs[_FAKE].validate() == []
    assert loader.main([]) == 0  # 단원 폴더 전부 검사 통과


def test_smoke_matrix_and_runner_pick_it_up(
    units_with_fake: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert loader.main(["--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed[-1] == _FAKE and len(listed) >= 5
    assert _FAKE in run.unit_choices()


def test_mixed_session_picks_it_up(units_with_fake: Path) -> None:
    members = problems.session_mixes()[problems.MIXED]
    assert members == tuple(loader.load_all()) and members[-1] == _FAKE


def test_units_endpoint_picks_it_up(units_with_fake: Path) -> None:
    with TestClient(app) as client:
        body = client.get("/golden/units").json()
    ids = [row["unit_id"] for row in body]
    assert ids == list(loader.load_all()) and _FAKE in ids


def test_golden_path_e2e_collects_it() -> None:
    # 수집만 한다(별도 프로세스 · 픽스처 밖이라 직접 임시 폴더를 만든다) — 폴더가 늘면 e2e 항목이 는다
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "units"
        shutil.copytree(loader.units_dir(), root, ignore=shutil.ignore_patterns("__pycache__"))
        source = next(iter(loader.load_all()))
        shutil.copytree(root / source, root / _FAKE)
        meta = yaml.safe_load((root / _FAKE / "unit.yaml").read_text(encoding="utf-8"))
        meta["unit_id"] = _FAKE
        (root / _FAKE / "unit.yaml").write_text(yaml.safe_dump(meta), encoding="utf-8")
        env = {**os.environ, loader.UNITS_DIR_ENV: str(root), "GOLDEN_FAKE_LLM": "1"}
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                str(_REPO / "tests" / "golden" / "test_golden_path.py"),
                "--collect-only",
                "-q",
                "-p",
                "no:randomly",
            ],
            cwd=_REPO / "src" / "backend",
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert f"[{_FAKE}]" in result.stdout
