import os
from pathlib import Path
import subprocess

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "restart.sh"


@pytest.fixture
def restart_env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    commands = {
        "systemctl": """printf 'systemctl %s\\n' "$*" >> "$RESTART_TEST_LOG"
if [[ "$1" == show ]]; then printf '%s\\n' "${MOCK_LOAD_STATE:-loaded}"; fi
exit 0
""",
        "sudo": 'exec "$@"\n',
        "docker": """printf 'docker %s\\n' "$*" >> "$RESTART_TEST_LOG"
if [[ "$*" == 'compose ps -q web' ]]; then printf '%s\\n' web-test-container; fi
exit 0
""",
        "curl": """printf 'curl %s\\n' "$*" >> "$RESTART_TEST_LOG"
exit "${MOCK_CURL_EXIT:-0}"
""",
    }
    for name, body in commands.items():
        path = bin_dir / name
        path.write_text("#!/usr/bin/env bash\n" + body)
        path.chmod(0o755)
    log = tmp_path / "commands.log"
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", RESTART_TEST_LOG=str(log))
    return env, log


def test_restart_auto_restarts_only_systemd_web_service(restart_env):
    env, log = restart_env
    result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    commands = log.read_text()
    assert "systemctl restart ai-stock.service" in commands
    assert "docker" not in commands
    assert "http://127.0.0.1:8000/login" in commands
    assert "就绪检查通过" in result.stdout


def test_restart_compose_recreates_only_web_and_checks_custom_url(restart_env):
    env, log = restart_env
    env["MOCK_LOAD_STATE"] = "not-found"
    result = subprocess.run(
        ["bash", str(SCRIPT), "--url", "http://127.0.0.1:9000/login"],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    commands = log.read_text()
    assert "docker compose up -d --build --no-deps --force-recreate web" in commands
    assert "http://127.0.0.1:9000/login" in commands
    assert "systemctl restart" not in commands
    assert "compose down" not in commands


def test_restart_reports_readiness_timeout_as_failure(restart_env):
    env, _ = restart_env
    env["MOCK_CURL_EXIT"] = "22"
    result = subprocess.run(
        ["bash", str(SCRIPT), "--timeout", "1"], env=env,
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 1
    assert "就绪检查超时" in result.stderr
    assert "重启成功" not in result.stdout


def test_restart_rejects_invalid_arguments_before_touching_services(restart_env):
    env, log = restart_env
    result = subprocess.run(
        ["bash", str(SCRIPT), "--timeout", "0"], env=env, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert not log.exists()
