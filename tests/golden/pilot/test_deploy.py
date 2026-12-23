"""S78 — 파일럿 VM 배포 묶음(`golden/pilot/deploy/`) 정적 동결 + backup.sh fail-closed 실행 검사.

①compose에 평문 비밀번호·trust 인증이 없다 — 자격증명은 `${VAR:?}`(비면 기동 거부)
②이미지 태그는 불변 태그 변수만(`latest` 금지)
③외부에 여는 포트는 proxy의 80·443뿐(app·db는 호스트 포트 없음)
④Caddy가 `/golden/*`만 내보낸다
⑤backup.sh: 암호화 준비(공개키 파일·age)가 없으면 덤프를 만들기 전에 exit 1 · 오프사이트 미설정도 exit 1
⑥backup.sh: 성공 경로에서 평문이 남지 않고 `.age`만 남는다(가짜 docker로 끝까지 실행)
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

_REPO = Path(__file__).resolve().parents[3]
_DEPLOY = _REPO / "golden" / "pilot" / "deploy"
_COMPOSE = _DEPLOY / "docker-compose.vm.yml"
_BACKUP = _DEPLOY / "backup.sh"


def _compose() -> dict[str, object]:
    data = yaml.safe_load(_COMPOSE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _services() -> dict[str, dict[str, object]]:
    services = _compose()["services"]
    assert isinstance(services, dict)
    return services


def test_compose_has_no_plaintext_secret_or_trust() -> None:
    text = _COMPOSE.read_text(encoding="utf-8")
    # trust 인증은 이 변수로만 켜진다 — 이름 자체가 없어야 한다(주석의 "trust" 낱말은 설명이다)
    assert "POSTGRES_HOST_AUTH_METHOD" not in text
    assert "scram-sha-256" in text
    for name, svc in _services().items():
        env = svc.get("environment", {})
        assert isinstance(env, dict)
        for key, value in env.items():
            if "PASSWORD" in key or "SECRET" in key:
                assert str(value).startswith("${") and ":?" in str(value), (name, key)
    db_url = _services()["app"]["environment"]["WHYMATH_DATABASE_URL"]  # type: ignore[index]
    assert "${PILOT_DB_PASSWORD:?" in str(db_url)


def test_compose_image_tag_is_immutable_variable() -> None:
    image = str(_services()["app"]["image"])
    assert image.startswith("whymath-golden:${GOLDEN_IMAGE_TAG:?")
    assert "latest" not in image.split("${")[0]


def test_only_proxy_publishes_ports() -> None:
    services = _services()
    assert "ports" not in services["app"]
    assert "ports" not in services["db"]
    ports = services["proxy"]["ports"]
    assert isinstance(ports, list)
    assert {str(p).split(":")[0] for p in ports} == {"80", "443"}


def test_caddy_exposes_only_golden_paths() -> None:
    text = (_DEPLOY / "Caddyfile").read_text(encoding="utf-8")
    assert "@app path /golden/* /pilot/*" in text
    assert "reverse_proxy app:8000" in text
    assert text.count("reverse_proxy") == 1


def test_caddy_blocks_admin_invite_before_proxy() -> None:
    """관리자 초대(/pilot/invite)는 바깥에서 404 — 프록시 블록보다 먼저 와야 한다(S81)."""
    text = (_DEPLOY / "Caddyfile").read_text(encoding="utf-8")
    block = text.index("handle /pilot/invite {")
    assert 'respond "not found" 404' in text[block : block + 80]
    assert block < text.index("handle @app {")


def test_app_routes_are_covered_by_caddy() -> None:
    """앱이 여는 /pilot·/golden 라우트 접두사가 Caddy 통과 목록에 모두 있다(S81 결함 재발 방지)."""
    import re

    text = (_DEPLOY / "Caddyfile").read_text(encoding="utf-8")
    allowed = set(re.search(r"@app path (.+)", text).group(1).split())  # type: ignore[union-attr]
    src = _REPO / "src" / "backend" / "golden"
    prefixes = set()
    for f in src.rglob("*.py"):
        prefixes |= set(re.findall(r'APIRouter\(prefix="(/[a-z]+)', f.read_text(encoding="utf-8")))
    assert prefixes, "라우터를 하나도 못 찾았다(스캔 0건은 실패)"
    for pre in prefixes:
        assert f"{pre}/*" in allowed, f"{pre} 라우트가 Caddy에서 막힌다"


def test_compose_without_env_refuses_to_start() -> None:
    """빈 env로 `docker compose config`가 실패해야 한다(docker가 없으면 건너뛴다)."""
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("docker 없음")
    probe = subprocess.run([docker, "compose", "version"], capture_output=True, check=False)
    if probe.returncode != 0:
        pytest.skip("docker compose 없음")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PILOT_", "GOLDEN_"))}
    r = subprocess.run(
        [docker, "compose", "-f", str(_COMPOSE), "config", "-q"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert r.returncode != 0
    assert "GOLDEN_IMAGE_TAG" in r.stderr or "PILOT_" in r.stderr


# ---- backup.sh 실행 검사 -------------------------------------------------------------

_FAKE_DOCKER = """#!/usr/bin/env bash
# 가짜 docker — exec pg_dump는 PGDMP 파일을, cp는 그 파일을 복사한다(컨테이너 = $FAKE_ROOT)
set -e
cmd="$1"; shift
case "$cmd" in
  exec)
    shift  # 컨테이너 이름
    # pgx 형태(sh -c '<비밀번호 주입>' sh <명령> …)면 앞 네 칸을 건너 실제 명령만 본다
    if [[ "$1" == "sh" && "$2" == "-c" ]]; then shift 4; fi
    case "$1" in
      pg_dump) out="${@: -1}"; printf 'PGDMP-fake-dump' > "$FAKE_ROOT$out" ;;
      pg_restore) [[ "$FAKE_RESTORE_FAIL" == "1" ]] && exit 1; exit 0 ;;
      rm) shift; [[ "$1" == "-f" ]] && shift; rm -f "$FAKE_ROOT$1" ;;
    esac ;;
  cp) src="${1#*:}"; cp "$FAKE_ROOT$src" "$2" ;;
esac
"""


def _setup(tmp_path: Path) -> dict[str, str]:
    """가짜 docker·rclone과 age 키를 준비한 환경변수를 돌려준다."""
    if shutil.which("age") is None or shutil.which("age-keygen") is None:
        pytest.skip("age 없음")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "root" / "tmp").mkdir(parents=True)
    docker = bin_dir / "docker"
    docker.write_text(_FAKE_DOCKER, encoding="utf-8")
    rclone = bin_dir / "rclone"
    rclone.write_text('#!/usr/bin/env bash\necho "$@" >> "$RCLONE_LOG"\n', encoding="utf-8")
    for f in (docker, rclone):
        f.chmod(0o755)
    key = tmp_path / "identity.txt"
    subprocess.run(["age-keygen", "-o", str(key)], capture_output=True, check=True)
    pub = subprocess.run(["age-keygen", "-y", str(key)], capture_output=True, text=True, check=True)
    recipients = tmp_path / "recipients.txt"
    recipients.write_text(pub.stdout, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("BACKUP_")}
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "FAKE_ROOT": str(tmp_path / "root"),
            "FAKE_RESTORE_FAIL": "0",
            "RCLONE_LOG": str(tmp_path / "rclone.log"),
            "BACKUP_DIR": str(tmp_path / "backups"),
            "BACKUP_AGE_RECIPIENTS": str(recipients),
            "BACKUP_RCLONE_REMOTE": "fake:remote",
        }
    )
    return env


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_BACKUP), *args], capture_output=True, text=True, env=env, check=False
    )


def test_backup_success_leaves_only_ciphertext(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    r = _run(env)
    assert r.returncode == 0, r.stderr
    files = sorted(p.name for p in (tmp_path / "backups").iterdir())
    assert len(files) == 1 and files[0].endswith(".dump.age")
    assert not (tmp_path / "backups" / files[0]).read_bytes().startswith(b"PGDMP")
    log = (tmp_path / "rclone.log").read_text(encoding="utf-8")
    assert "copy" in log and "fake:remote" in log and "delete" in log


def test_backup_refuses_without_recipients(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    env.pop("BACKUP_AGE_RECIPIENTS")
    r = _run(env)
    assert r.returncode == 1
    assert "BACKUP_AGE_RECIPIENTS" in r.stderr
    assert not (tmp_path / "backups").exists()


def test_backup_refuses_without_offsite(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    env.pop("BACKUP_RCLONE_REMOTE")
    r = _run(env)
    assert r.returncode == 1
    assert "BACKUP_RCLONE_REMOTE" in r.stderr


def test_backup_corrupt_dump_is_not_copied_out(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    env["FAKE_RESTORE_FAIL"] = "1"
    r = _run(env)
    assert r.returncode == 1
    assert "pg_restore --list" in r.stderr
    assert list((tmp_path / "backups").iterdir()) == []


def test_backup_plaintext_output_is_rejected(tmp_path: Path) -> None:
    """age 자리에 복사기를 넣으면(암호화가 아니라 복사) PGDMP 자가검증이 막는다."""
    env = _setup(tmp_path)
    fake_age = tmp_path / "bin" / "age"
    fake_age.write_text('#!/usr/bin/env bash\ncp "${@: -1}" "$4"\n', encoding="utf-8")
    fake_age.chmod(0o755)
    env["AGE_BIN"] = str(fake_age)
    r = _run(env)
    assert r.returncode == 1
    assert "PGDMP" in r.stderr
    assert list((tmp_path / "backups").iterdir()) == []
