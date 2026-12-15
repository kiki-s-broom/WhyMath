"""S80 마스킹 통과 검사 도구 — 세 묶음 건수 · 원문은 저장소 밖 쌍 파일에만 · 빈 묶음 거부."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from golden.pilot import mask_pass

_DB = os.environ.get("WHYMATH_DATABASE_URL", "postgresql+asyncpg://whymath@127.0.0.1:5432/whymath")


def _ai_dir(tmp_path: Path) -> Path:
    """시뮬레이터 결과 모양의 jsonl 한 개(합성 글 · 중첩 turns)."""
    out = tmp_path / "sim" / "2026-12-15"
    out.mkdir(parents=True)
    line = {"turns": [{"student": "모르겠어요"}, {"student": "민수야 010-2345-6789"}], "x": 1}
    (out / "sessions.jsonl").write_text(json.dumps(line, ensure_ascii=False) + "\n", "utf-8")
    return tmp_path / "sim"


def test_three_bundles_counts_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """세 묶음의 건수가 나오고, 화면에는 원문이 없으며, 쌍은 저장소 밖 파일에만 있다."""

    async def fake_human(_: str) -> list[str]:
        return ["y=2x+1", "선생님 저 서울한빛중 다녀요"]

    monkeypatch.setattr(mask_pass, "human_texts", fake_human)
    pairs = tmp_path / "pairs"
    code = mask_pass.main(
        ["--human-db", _DB, "--ai-dir", str(_ai_dir(tmp_path)), "--pairs-dir", str(pairs)]
    )
    out = capsys.readouterr().out
    result = json.loads(out)
    assert code == 0
    assert result["human"]["total"] == 2 and result["human"]["masked"] == 1
    assert result["ai"]["total"] == 2 and result["ai"]["masked"] == 1
    assert result["synthetic"]["misses"] == 0 and result["synthetic"]["total"] >= 100
    assert "010-2345-6789" not in out and "한빛중" not in out
    lines = (pairs / "pairs.jsonl").read_text("utf-8").splitlines()
    assert len(lines) == 4


def test_review_candidate_turns_exit_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """필터가 못 가렸는데 개인정보처럼 보이는 글이 있으면 1(사람 확인 필요)."""

    async def fake_human(_: str) -> list[str]:
        return ["번호는 삼삼오 칠칠칠 구구구구"]  # 한글 숫자 — 규칙이 못 가리는 모양

    monkeypatch.setattr(mask_pass, "human_texts", fake_human)
    code = mask_pass.main(
        ["--human-db", _DB, "--ai-dir", str(_ai_dir(tmp_path)), "--pairs-dir", str(tmp_path / "p")]
    )
    assert code == 1
    assert json.loads(capsys.readouterr().out)["human"]["review_candidates"] == 1


def test_refuses_pairs_inside_repo_and_empty_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """쌍 폴더가 저장소 안이면 2 · 묶음이 비면 2(0건 스캔은 통과가 아니다)."""
    inside = mask_pass.REPO_ROOT / "golden" / "reports_phase4" / "S80" / "pairs"
    args = ["--human-db", _DB, "--ai-dir", str(_ai_dir(tmp_path))]
    assert mask_pass.main([*args, "--pairs-dir", str(inside)]) == 2
    assert not inside.exists()

    async def empty(_: str) -> list[str]:
        return []

    monkeypatch.setattr(mask_pass, "human_texts", empty)
    assert mask_pass.main([*args, "--pairs-dir", str(tmp_path / "p")]) == 2


def test_human_texts_reads_golden_turns() -> None:
    """실 DB 읽기 — 골든 turns 표의 학생 글을 읽는다(e2e가 남긴 행)."""
    import asyncio

    from fastapi.testclient import TestClient
    from golden.api import app

    client = TestClient(app)
    sid = client.post("/golden/session", json={"nickname": "s80-pass"}).json()["session_id"]
    pid = client.get(f"/golden/next?session_id={sid}").json()["id"]
    client.post(
        "/golden/answer", json={"session_id": sid, "problem_id": pid, "text": "s80 통과검사 글"}
    )
    assert "s80 통과검사 글" in asyncio.run(mask_pass.human_texts(_DB))


def test_human_dir_bundle_without_db(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """사람 출처를 DB 대신 jsonl 폴더로 줄 수 있다(시연 DB가 일회용이라 기록이 파일로만 남은 경우)."""
    human = tmp_path / "human"
    human.mkdir()
    (human / "self.jsonl").write_text(
        json.dumps({"student_text": "제 메일은 kim.test@naver.com"}, ensure_ascii=False) + "\n",
        "utf-8",
    )
    code = mask_pass.main(
        [
            "--human-dir",
            str(human),
            "--ai-dir",
            str(_ai_dir(tmp_path)),
            "--pairs-dir",
            str(tmp_path / "p"),
        ]
    )
    result = json.loads(capsys.readouterr().out)
    assert code == 0
    assert result["human"] == {
        "bundle": "사람출처",
        "total": 1,
        "masked": 1,
        "kinds": {"email": 1},
        "review_candidates": 0,
    }
