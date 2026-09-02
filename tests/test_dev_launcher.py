from __future__ import annotations

from pathlib import Path
import subprocess


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = PROJECT_ROOT / "scripts" / "panfeng-dev.sh"


def test_dev_launcher_help_is_available():
    result = subprocess.run(
        ["bash", str(LAUNCHER), "--help"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )

    assert "--api-port PORT" in result.stderr
    assert "--web-port PORT" in result.stderr


def test_dev_launcher_rejects_invalid_ports():
    result = subprocess.run(
        ["bash", str(LAUNCHER), "--api-port", "0"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "between 1 and 65535" in result.stderr


def test_dev_launcher_keeps_local_fixed_commands():
    script = LAUNCHER.read_text(encoding="utf-8")

    assert "--host 127.0.0.1" in script
    assert "pnpm exec rspack dev" in script
    assert "scripts/panfeng-dashboard.sh" in script
    assert "trap cleanup EXIT" in script
    assert "port_is_listening" in script
    assert "0.0.0.0" not in script
    assert "eval " not in script
