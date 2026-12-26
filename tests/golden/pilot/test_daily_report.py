"""S82 07:00 일일 리포트 · AI 운영 보조 — 리포트 숫자 = 픽스처 DB 쿼리값 · 서울 날짜 경계 · 마스킹 ·
가짜 Ollama 세 줄 · `GOLDEN_FAKE_LLM=1`이면 네트워크 0 · 메일 1통."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import uuid
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from golden.db import get_engine
from golden.pilot.ops import ai_assist, daily_report
from sqlalchemy import text

from golden import store

SEOUL = ZoneInfo("Asia/Seoul")
DAY = date(2001, 3, 5)  # 픽스처 전용 날짜(다른 테스트가 쓰지 않는 과거 · 월요일)
PII_TUTOR = "지훈아, 010-1234-5678로 연락하지 말고 식을 먼저 세워 볼까요?"


def _kst(day: int, hour: int, minute: int) -> datetime:
    return datetime(2001, 3, day, hour, minute, tzinfo=SEOUL)


async def _seed() -> dict[str, str]:
    """하루치 픽스처 — 창 안 세션 4개(닉네임 3명) · 창 밖 2개. 같은 날짜의 옛 행은 먼저 지운다."""
    await store.ensure_schema()
    tag = uuid.uuid4().hex[:6]
    nick = {k: f"dr-{k}-{tag}" for k in ("a", "b", "c", "d")}
    sid = {k: uuid.uuid4() for k in ("a1", "a2", "b1", "d1", "c_before", "c_after")}
    sessions = [
        ("a1", "a", _kst(5, 0, 5)),  # 00:05 KST = 전날 15:05 UTC — 서울 날짜로는 창 안
        ("a2", "a", _kst(5, 10, 0)),
        ("b1", "b", _kst(5, 23, 59)),
        ("d1", "d", _kst(5, 12, 0)),
        ("c_before", "c", _kst(4, 23, 59)),  # 전날 — 창 밖
        ("c_after", "c", _kst(6, 0, 0)),  # 다음 날 00:00 — 창 밖(끝은 열린 구간)
    ]
    turns = [
        # a1: 되묻기 뒤 판정까지 — 끝맺은 세션
        ("a1", "tutor_turn", "식을 세워 볼까요?", _kst(5, 0, 6)),
        ("a1", "graded", "맞았어요.", _kst(5, 0, 7)),
        # a2: 되묻기를 받고 떠남 — 끊긴 세션(튜터 발화 있음 · 개인정보 섞임)
        ("a2", "tutor_turn", "처음 되묻기", _kst(5, 10, 1)),
        ("a2", "tutor_turn", PII_TUTOR, _kst(5, 10, 2)),
        # d1: 되묻기를 받고 떠남 — 끊긴 세션
        ("d1", "tutor_turn", "양변에서 무엇을 빼면 될까요?", _kst(5, 12, 1)),
        # b1: 턴 없음 — 첫 문제를 열고 떠남(끊김 · 튜터 발화 없음)
        ("c_before", "tutor_turn", "창 밖", _kst(4, 23, 59)),
    ]
    async with get_engine().begin() as conn:
        await conn.execute(
            text(
                "delete from golden.turns where session_id in (select session_id from "
                "golden.sessions where created_at >= :a and created_at < :b)"
            ),
            {"a": _kst(3, 0, 0), "b": _kst(8, 0, 0)},
        )
        await conn.execute(
            text("delete from golden.sessions where created_at >= :a and created_at < :b"),
            {"a": _kst(3, 0, 0), "b": _kst(8, 0, 0)},
        )
        for key, who, at in sessions:
            await conn.execute(
                store.sessions.insert().values(
                    session_id=sid[key], nickname=nick[who], unit="linear_fn", created_at=at
                )
            )
        for n, (key, kind, tutor, at) in enumerate(turns):
            await conn.execute(
                store.turns.insert().values(
                    session_id=sid[key],
                    problem_id="LF-01",
                    turn_no=n,
                    student_text="학생 글",
                    tutor_text=tutor,
                    kind=kind,
                    correct=kind == "graded",
                    created_at=at,
                )
            )
    return {k: str(v) for k, v in sid.items()}


async def _db_counts() -> tuple[int, int]:
    """독립 쿼리 — 서울 날짜 하루 창의 (세션 수, 서로 다른 닉네임 수)."""
    async with get_engine().connect() as conn:
        row = (
            await conn.execute(
                text(
                    "select count(*), count(distinct nickname) from golden.sessions "
                    "where created_at >= timestamptz '2001-03-05 00:00+09' "
                    "and created_at < timestamptz '2001-03-06 00:00+09'"
                )
            )
        ).one()
    return int(row[0]), int(row[1])


@pytest.fixture
def seeded() -> dict[str, str]:
    return asyncio.run(_seed())


def test_window_is_seoul_day() -> None:
    start, end = daily_report.window(DAY)
    assert start.isoformat() == "2001-03-05T00:00:00+09:00"
    assert (end - start).total_seconds() == 24 * 3600
    # 서울 07:00에 돌면 어제 = 서울 날짜의 전날(UTC로는 아직 같은 날 22:00)
    now = datetime(2001, 3, 6, 7, 0, tzinfo=SEOUL)
    assert daily_report.yesterday(now) == DAY


def test_report_numbers_equal_db_query(seeded: dict[str, str]) -> None:
    """리포트 숫자 = 같은 창을 독립 SQL로 센 값(그리고 픽스처를 만든 손 계산값)."""
    report = asyncio.run(
        daily_report.build_report(DAY, classifier=ai_assist.fake_classifier, model="fake")
    )
    sessions, students = asyncio.run(_db_counts())
    assert report.value("세션 수") == sessions == 4
    assert report.value("활성 학생 수") == students == 3
    # 출처 표가 없는 숫자는 지어내지 않는다
    for label in ("5xx 수", "평균 응답 시간(ms)", "결함 신고 수"):
        assert report.value(label) is None
    body = report.body()
    assert "5xx 수: 측정 안 됨" in body
    assert "세션 수: 4" in body and "활성 학생 수: 3" in body
    assert len(report.assist) == 3
    assert body.rstrip().splitlines()[-5:-2] == list(report.assist)


def test_dropoffs_are_masked_and_scoped(seeded: dict[str, str]) -> None:
    data = asyncio.run(daily_report.dropoffs(DAY))
    assert data.day == "2001-03-05"
    assert data.unfinished == 3  # a2·d1(되묻기 뒤 이탈) + b1(턴 없음)
    ids = [i.session_id for i in data.items]
    assert ids == [seeded["d1"], seeded["a2"]]  # 최근에 끊긴 것부터 · 튜터 발화 있는 것만
    a2 = next(i for i in data.items if i.session_id == seeded["a2"])
    assert "010" not in a2.text and "지훈" not in a2.text
    assert "[가림]" in a2.text
    assert "처음 되묻기" not in a2.text  # 마지막 튜터 발화만
    dumped = json.dumps(data.to_json(), ensure_ascii=False)
    assert "1234" not in dumped
    assert ai_assist.DropInput.from_json(json.loads(dumped)) == data


def _items(n: int) -> ai_assist.DropInput:
    return ai_assist.DropInput(
        day="2001-03-05",
        unfinished=n + 2,
        items=tuple(ai_assist.DropItem(f"s-{k}", f"되묻기 문장 {k}") for k in range(n)),
    )


def test_fake_ollama_yields_three_lines() -> None:
    lines = asyncio.run(ai_assist.three_lines(_items(7), ai_assist.fake_classifier, "fake"))
    assert len(lines) == 3
    assert lines[0].startswith("끊김 유형 1위: ")
    assert lines[1].startswith("예시 세션: ")
    examples = lines[1].removeprefix("예시 세션: ").split(", ")
    assert 1 <= len(examples) <= 2 and all(e.startswith("s-") for e in examples)
    assert "답을 내지 않은 세션 9개 중 튜터 발화가 있는 7개" in lines[2]
    # 결정론 — 같은 입력이면 같은 세 줄
    assert lines == asyncio.run(ai_assist.three_lines(_items(7), ai_assist.fake_classifier, "fake"))


def test_top_type_is_counted_by_code() -> None:
    """1위 셈은 코드가 한다 — 주입한 분류기의 답을 그대로 센다(동률이면 목록 앞)."""
    wanted = [ai_assist.DROP_TYPES[2]] * 3 + [ai_assist.DROP_TYPES[0]] * 2

    async def classifier(texts: Sequence[str]) -> list[str]:
        assert len(texts) == 5
        return wanted

    lines = asyncio.run(ai_assist.three_lines(_items(5), classifier, "m"))
    assert lines[0] == f"끊김 유형 1위: {ai_assist.DROP_TYPES[2]} (3/5개 · 로컬 Ollama m)"
    assert lines[1] == "예시 세션: s-0, s-1"


def test_at_most_twenty_items_go_to_llm() -> None:
    seen: list[int] = []

    async def classifier(texts: Sequence[str]) -> list[str]:
        seen.append(len(texts))
        return [ai_assist.OTHER] * len(texts)

    asyncio.run(ai_assist.three_lines(_items(25), classifier, "m"))
    assert seen == [20]


def test_no_items_means_no_llm_call() -> None:
    async def classifier(texts: Sequence[str]) -> list[str]:
        raise AssertionError("발화가 없으면 부르지 않는다")

    lines = asyncio.run(ai_assist.three_lines(_items(0), classifier, "m"))
    assert len(lines) == 3 and "없음" in lines[0]


def test_fake_env_never_touches_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    """GOLDEN_FAKE_LLM=1이면 로컬 Ollama 분류기를 만들지도 않는다(네트워크 0)."""
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")

    def boom(model: str) -> Any:
        raise AssertionError("가짜 모드에서 Ollama 분류기를 만들었다")

    monkeypatch.setattr(ai_assist, "ollama_classifier", boom)
    classifier, model = ai_assist.default_classifier()
    assert model == "fake"
    assert len(asyncio.run(ai_assist.three_lines(_items(4)))) == 3


def test_parse_labels_is_strict() -> None:
    raw = '생각… {"labels": ["' + ai_assist.DROP_TYPES[1] + '", "새로운 유형"]} 끝'
    assert ai_assist.parse_labels(raw, 2) == [ai_assist.DROP_TYPES[1], ai_assist.OTHER]
    with pytest.raises(ValueError):
        ai_assist.parse_labels("JSON 없음", 2)
    with pytest.raises(ValueError):
        ai_assist.parse_labels('{"labels": ["기타"]}', 2)


def test_assist_file_lines_and_missing() -> None:
    good = json.dumps({"day": "2001-03-05", "lines": ["1", "2", "3"]})
    assert daily_report.assist_from_file(good, DAY) == ("1", "2", "3")
    assert "입력 없음" in daily_report.assist_from_file("", DAY)[0]
    other = json.dumps({"day": "2001-03-04", "lines": ["1", "2", "3"]})
    assert "날짜" in daily_report.assist_from_file(other, DAY)[0]
    # 모양이 틀린 결과는 예외 대신 한 줄(07:00 리포트를 막지 않는다 · 아래 형식 오류 테스트)
    bad = json.dumps({"day": "2001-03-05", "lines": ["1"]})
    assert daily_report.assist_from_file(bad, DAY) == ("AI 운영 보조: 입력 형식 오류 — ValueError",)


def test_assist_cli_round_trip(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Kiki 머신 배치 경로 — dropoffs JSON → ai_assist CLI(가짜) → 리포트가 그 세 줄을 붙인다."""
    monkeypatch.setenv("GOLDEN_FAKE_LLM", "1")
    src = tmp_path / "drop.json"
    out = tmp_path / "assist.json"
    src.write_text(json.dumps(_items(3).to_json(), ensure_ascii=False), encoding="utf-8")
    assert ai_assist.main(["--in", str(src), "--out", str(out)]) == 0
    lines = daily_report.assist_from_file(out.read_text(encoding="utf-8"), DAY)
    assert len(lines) == 3 and lines[0].startswith("끊김 유형 1위: ")


def test_report_mail_one_message(
    seeded: dict[str, str], pilot_env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """수신 주소로 1통 — 제목에 날짜 · 본문에 숫자 줄 · report_log kind='daily' 1행 sent."""
    monkeypatch.setenv(daily_report.MAIL_TO_ENV, "ops@example.test")
    report = asyncio.run(daily_report.build_report(DAY, assist_raw=""))
    assert asyncio.run(daily_report.send_report(report)) is True
    assert len(pilot_env.messages) == 1
    msg = pilot_env.messages[0]
    assert msg["To"] == "ops@example.test"
    assert "2001-03-05(월)" in msg["Subject"]
    body = msg.get_content()
    assert "세션 수: 4" in body and "입력 없음" in body

    async def _log() -> list[Any]:
        async with get_engine().connect() as conn:
            return list(
                (await conn.execute(text("select kind, status from golden.report_log"))).all()
            )

    assert asyncio.run(_log()) == [("daily", "sent")]


def test_report_cli_refuses_without_recipient(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(daily_report.MAIL_TO_ENV, raising=False)
    code = asyncio.run(daily_report._main(["report", "--date", "2001-03-05", "--assist-file", ""]))
    assert code == 2


def test_report_cli_dry_run_prints(
    seeded: dict[str, str], capsys: pytest.CaptureFixture[str], tmp_path: Any
) -> None:
    missing = tmp_path / "없음.json"
    code = asyncio.run(
        daily_report._main(
            ["report", "--date", "2001-03-05", "--dry-run", "--assist-file", str(missing)]
        )
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "세션 수: 4" in out and "AI 운영 보조" in out


# ---------------------------------------------------------------- VM·Kiki 머신 래퍼(런북이 부르는 것)

_DEPLOY = Path(__file__).resolve().parents[3] / "golden" / "pilot" / "deploy"


def _bash(
    script: str, env: dict[str, str], stdin: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["bash", str(_DEPLOY / script)],
        input=stdin,
        env={**os.environ, **env},
        capture_output=True,
        timeout=60,
        check=False,
    )


def test_assist_inbox_accepts_three_lines_only(tmp_path: Path) -> None:
    env = {"ASSIST_DIR": str(tmp_path)}
    good = json.dumps({"day": "2001-03-05", "lines": ["a", "b", "c"]}, ensure_ascii=False)
    r = _bash("assist_inbox.sh", env, good.encode())
    assert r.returncode == 0, r.stderr
    saved = tmp_path / "assist_2001-03-05.json"
    assert json.loads(saved.read_text(encoding="utf-8"))["lines"] == ["a", "b", "c"]
    for bad in (
        json.dumps({"day": "2001-03-05", "lines": ["a"]}),
        json.dumps({"day": "../../etc/x", "lines": ["a", "b", "c"]}),
        "이건 JSON이 아님",
    ):
        r = _bash("assist_inbox.sh", env, bad.encode())
        assert r.returncode == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["assist_2001-03-05.json"]  # 찌꺼기 없음


def _fake_docker(tmp_path: Path) -> Path:
    """가짜 docker — 받은 인자와 표준 입력을 파일에 남기고 0으로 끝난다."""
    fake = tmp_path / "docker"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$@" > "{tmp_path}/args.txt"\n'
        f'cat > "{tmp_path}/stdin.txt"\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    return fake


def test_daily_report_wrapper_passes_assist_file(tmp_path: Path) -> None:
    env_file = tmp_path / "report.env"
    env_file.write_text("PILOT_REPORT_MAIL_TO=ops@example.test\n", encoding="utf-8")
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    env = {
        "REPORT_ENV_FILE": str(env_file),
        "ASSIST_DIR": str(inbox),
        "DOCKER_BIN": str(_fake_docker(tmp_path)),
        "COHORT_MAIL_DAYS": "",  # 이어지는 건수 메일은 test_cohort_mail.py가 본다(요일에 따라 달라지지 않게)
    }
    day = subprocess.run(
        ["bash", "-c", "TZ=Asia/Seoul date -d yesterday +%F"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    # 결과 파일이 없으면 빈 입력(리포트가 "입력 없음"을 적는다)
    r = _bash("daily_report.sh", env)
    assert r.returncode == 0, r.stdout
    assert b"assist=none" in r.stdout
    args = (tmp_path / "args.txt").read_text(encoding="utf-8").split("\n")
    assert args[:5] == ["exec", "-i", "--env-file", str(env_file), "whymath-pilot-app"]
    assert ["--date", day, "--assist-file", "-"] == args[-5:-1]
    assert (tmp_path / "stdin.txt").read_bytes() == b""
    # 결과 파일이 있으면 그 내용이 표준 입력으로 간다
    payload = json.dumps({"day": day, "lines": ["1", "2", "3"]})
    (inbox / f"assist_{day}.json").write_text(payload, encoding="utf-8")
    r = _bash("daily_report.sh", env)
    assert r.returncode == 0 and b"assist=file" in r.stdout
    assert (tmp_path / "stdin.txt").read_text(encoding="utf-8") == payload
    # 메일 설정 파일이 없으면 보내지 않고 2
    r = _bash("daily_report.sh", {**env, "REPORT_ENV_FILE": str(tmp_path / "없음.env")})
    assert r.returncode == 2


def test_kiki_batch_ps1_passes_static_checks() -> None:
    """Kiki 머신 배치 스크립트 — 저장소 PowerShell 정적 검사(BOM·괄호·정의 전 호출)를 통과한다."""
    import importlib.util

    root = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location(
        "check_ps", root / "scripts/ops/check_ps_scripts.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = _DEPLOY / "kiki_assist_batch.ps1"
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert module.check_file(path) == []
    text_ = path.read_text(encoding="utf-8-sig")
    assert "golden.pilot.ops.ai_assist" in text_ and "cmd /c" in text_
    assert "openrouter" not in text_.lower()  # 클라우드 좌석을 부르지 않는다


@pytest.mark.parametrize(
    ("raw", "exc"),
    [
        ('{"day": "2001-03-05", "lines": ["1"]}', "ValueError"),
        ("이건 JSON이 아님", "JSONDecodeError"),
        ('["2001-03-05", "a", "b", "c"]', "ValueError"),
        ('{"day": "2001-03-05", "lines": [1, 2, 3]}', "ValueError"),
    ],
)
def test_assist_format_error_does_not_block_report(
    raw: str, exc: str, caplog: pytest.LogCaptureFixture
) -> None:
    """운영 보조 결과 모양이 틀려도 리포트는 나간다 — 한 줄 + 경고(타입명만 · 내용 없음)."""
    caplog.set_level("WARNING", logger=daily_report.__name__)
    assert daily_report.assist_from_file(raw, DAY) == (f"AI 운영 보조: 입력 형식 오류 — {exc}",)
    messages = [r.getMessage() for r in caplog.records if r.name == daily_report.__name__]
    assert messages == [f"운영 보조 결과 형식 오류: {exc}"]
    assert all("JSON이 아님" not in m for m in messages)


def test_report_with_malformed_assist_file_still_builds(seeded: dict[str, str]) -> None:
    report = asyncio.run(daily_report.build_report(DAY, assist_raw="{깨진"))
    assert report.value("세션 수") == 4
    assert report.assist == ("AI 운영 보조: 입력 형식 오류 — JSONDecodeError",)


def test_kiki_batch_cmd_lines_have_balanced_quotes() -> None:
    """`cmd /c "…"` 줄의 큰따옴표가 짝이 맞는다(PowerShell 정적 검사는 따옴표를 보지 않는다)."""
    text_ = (_DEPLOY / "kiki_assist_batch.ps1").read_text(encoding="utf-8-sig")
    lines = [line for line in text_.splitlines() if line.startswith("cmd /c ")]
    assert len(lines) == 3  # 받기(dropoffs) · 올리기 · 받기(utterances)
    for line in lines:
        assert line.count('"') % 2 == 0, line
        assert line.endswith('""') or line.endswith('`""'), line
    assert any(" dropoffs > " in line for line in lines)
    assert any(" utterances > " in line for line in lines)
    assert "golden.pilot.ops.laya_batch" in text_
