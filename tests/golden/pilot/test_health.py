"""S78 — `GET /golden/health`와 점검 중 스위치(`PILOT_MAINTENANCE`) 동결.

①DB가 살아 있으면 200 · ok/db true · version = GOLDEN_GIT_SHA(없으면 "unknown")
②DB에 닿지 않으면 503 · ok/db false — 외부 가용성 체크가 다운을 잡을 수 있어야 한다(변별력)
③점검 중이면 health 밖의 `/golden/*`가 503 안내 · health는 200 그대로
④점검 꺼짐(없음·0)이면 다른 엔드포인트가 평소대로 답한다
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from golden.api import app

from golden import db
from golden.pilot import health as pilot_health


@pytest.fixture
def client() -> Iterator[TestClient]:
    """lifespan(스키마 생성)까지 도는 클라이언트 — 실제 DB(CI postgres 서비스)에 붙는다."""
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """다른 테스트의 값이 새지 않게 두 변수를 지우고 시작한다."""
    monkeypatch.delenv(pilot_health.MAINTENANCE_ENV, raising=False)
    monkeypatch.delenv(pilot_health.VERSION_ENV, raising=False)


def test_health_ok_with_db(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(pilot_health.VERSION_ENV, "abc1234")
    r = client.get("/golden/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "db": True, "version": "abc1234", "maintenance": False}


def test_health_version_unknown_when_unset(client: TestClient) -> None:
    assert client.get("/golden/health").json()["version"] == "unknown"


def test_health_503_when_db_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    """닫힌 포트를 가리키는 엔진으로 바꾸면 503 — DB가 죽어도 200이면 외부 체크가 못 잡는다."""
    dead = db.make_engine("postgresql+asyncpg://whymath@127.0.0.1:9/whymath")
    monkeypatch.setattr(pilot_health, "get_engine", lambda: dead)
    # lifespan 없이 부른다(스키마 생성이 죽은 DB에서 실패하지 않게)
    r = TestClient(app).get("/golden/health")
    assert r.status_code == 503
    body = r.json()
    assert body["ok"] is False and body["db"] is False


def test_maintenance_blocks_student_endpoints_but_not_health(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(pilot_health.MAINTENANCE_ENV, "1")
    r = client.get("/golden/units")
    assert r.status_code == 503
    assert r.json() == {"maintenance": True, "detail": pilot_health.MAINTENANCE_MESSAGE}
    r = client.post("/golden/session", json={"nickname": "점검"})
    assert r.status_code == 503
    h = client.get("/golden/health")
    assert h.status_code == 200
    assert h.json()["maintenance"] is True


@pytest.mark.parametrize("value", [None, "0", "true", ""])
def test_maintenance_off_unless_exactly_one(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    """`1`만 켠다 — 다른 값은 꺼짐(오타로 서비스 전체가 막히지 않게)."""
    if value is not None:
        monkeypatch.setenv(pilot_health.MAINTENANCE_ENV, value)
    assert client.get("/golden/units").status_code == 200
