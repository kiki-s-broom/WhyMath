"""S69 — `GET /golden/units`(네 번째 엔드포인트) 동결.

①목록 = `load_all()`이 찾은 단원 폴더 그대로(세 단원 · 폴더 이름 순 · 칸 세 개)
②`units/`에 폴더를 하나 더하면 목록이 하나 는다 — 코드 변경 없이(`GOLDEN_UNITS_DIR` 픽스처)
③목록에 있는 단원 = `POST /golden/session`이 받는 단원(`GOLDEN_UNITS`로 뺀 단원은 목록에도 없다)
④DB를 읽지 않는다 — 앱 시작 화면에서 세션 없이 부른다(lifespan 없이 부르는 TestClient로 확인).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from golden.api import app
from golden.core import loader

from golden import engine

_REPO = Path(__file__).resolve().parents[2]
_UNITS = _REPO / "src" / "backend" / "golden" / "units"

# 단원 목록 한 줄의 칸 — 공유 계약(`[{"unit_id","name_ko",…}]`) · 답 유형은 UnitSpec 그대로 목록
_FIELDS = {"unit_id", "name_ko", "answer_types"}

# `with`로 열지 않는다 — lifespan(스키마 생성 · DB)이 돌지 않아야 ④를 본다
client = TestClient(app)


@pytest.fixture(autouse=True)
def _default_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    """기본값(core · 단원 제한 없음 · 기본 `units/`)에서 시작한다 — 다른 테스트의 환경이 새지 않게."""
    monkeypatch.delenv(engine.ENGINE_ENV, raising=False)
    monkeypatch.delenv("GOLDEN_UNITS", raising=False)
    monkeypatch.delenv(loader.UNITS_DIR_ENV, raising=False)


def _units() -> list[dict[str, object]]:
    """`GET /golden/units` 응답 본문(200이 아니면 실패)."""
    r = client.get("/golden/units")
    assert r.status_code == 200, r.text
    body = r.json()
    assert isinstance(body, list)
    return body


def _copy_units(tmp_path: Path) -> Path:
    """세 단원 폴더를 임시 `units/`로 복사한다(원본은 건드리지 않는다)."""
    target = tmp_path / "units"
    shutil.copytree(_UNITS, target)
    return target


def _add_unit(units: Path, unit_id: str, name_ko: str) -> None:
    """이웃 폴더를 복사해 단원 하나를 더한다 — `unit.yaml` 두 칸만 바꾼다(코드 없음)."""
    target = units / unit_id
    shutil.copytree(units / sorted(p.name for p in units.iterdir())[0], target)
    path = target / "unit.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["unit_id"] = unit_id
    raw["name_ko"] = name_ko
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")


# ── ① 목록 = load_all() 그대로 ────────────────────────────────────────────────


def test_lists_three_units_from_the_unit_folders() -> None:
    body = _units()
    specs = loader.load_all()
    assert len(body) == len(specs)
    assert [u["unit_id"] for u in body] == list(specs)  # 폴더 이름 순
    for row in body:
        assert set(row) == _FIELDS
        spec = specs[str(row["unit_id"])]
        assert row["name_ko"] == spec.name_ko and row["name_ko"]
        assert row["answer_types"] == list(spec.answer_types) and row["answer_types"]


def test_session_mixes_are_not_listed() -> None:
    # 혼합(두 단원 번갈아)은 단원 폴더가 아니다 — 앱 단원 선택에는 폴더만
    ids = {u["unit_id"] for u in _units()}
    assert ids == set(loader.load_all())


# ── ② 폴더를 더하면 목록이 는다 ────────────────────────────────────────────────


def test_adding_a_unit_folder_adds_a_list_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    units = _copy_units(tmp_path)
    monkeypatch.setenv(loader.UNITS_DIR_ENV, str(units))
    before = len(_units())
    _add_unit(units, "zz_extra", "추가 단원")
    body = _units()
    assert len(body) == before + 1
    extra = [u for u in body if u["unit_id"] == "zz_extra"]
    assert extra == [
        {"unit_id": "zz_extra", "name_ko": "추가 단원", "answer_types": extra[0]["answer_types"]}
    ]


def test_listed_units_are_exactly_the_units_a_session_accepts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 앱이 고를 수 있는 단원 = 세션이 받는 단원(혼합 이름은 빼고) — 새 폴더도 둘 다에 나타난다
    units = _copy_units(tmp_path)
    _add_unit(units, "zz_extra", "추가 단원")
    monkeypatch.setenv(loader.UNITS_DIR_ENV, str(units))
    listed = {str(u["unit_id"]) for u in _units()}
    accepted = set(engine.select().known_session_units())
    assert "zz_extra" in listed
    assert listed == accepted & set(loader.load_all())


# ── ③ GOLDEN_UNITS로 뺀 단원은 목록에도 없다 ─────────────────────────────────


def test_units_excluded_by_env_are_not_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    first = next(iter(loader.load_all()))
    monkeypatch.setenv("GOLDEN_UNITS", first)
    assert [u["unit_id"] for u in _units()] == [first]
