from __future__ import annotations

import os
from pathlib import Path
import subprocess
from typing import Any

import pytest

from tools import dashboard


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_cli_starts_uvicorn_on_fixed_loopback_default(monkeypatch):
    captured: dict[str, Any] = {}

    def fake_run(app, *, host, port):
        captured.update(app=app, host=host, port=port)

    monkeypatch.setattr(dashboard.uvicorn, "run", fake_run)

    assert dashboard.main([]) == 0
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 8765
    assert captured["app"].state.dashboard_config.project_root == PROJECT_ROOT


@pytest.mark.parametrize("host", ["0.0.0.0", "::1", "localhost", "192.168.1.8"])
def test_cli_rejects_every_non_fixed_loopback_host(host, capsys):
    with pytest.raises(SystemExit) as exc_info:
        dashboard.parse_args(["--host", host])

    assert exc_info.value.code == 2
    assert "127.0.0.1" in capsys.readouterr().err


def test_wrapper_is_cwd_independent_and_preserves_fixed_argv(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    capture_path = tmp_path / "argv.txt"
    cwd_capture_path = tmp_path / "cwd.txt"
    fake_conda = bin_dir / "conda"
    fake_conda.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$@" > "$CAPTURE_PATH"\npwd > "$CWD_CAPTURE_PATH"\n',
        encoding="utf-8",
    )
    fake_conda.chmod(0o755)
    unrelated_cwd = tmp_path / "unrelated"
    unrelated_cwd.mkdir()
    environment = os.environ.copy()
    environment.update(
        PATH=f"{bin_dir}{os.pathsep}{environment['PATH']}",
        CAPTURE_PATH=str(capture_path),
        CWD_CAPTURE_PATH=str(cwd_capture_path),
    )

    subprocess.run(
        [
            "bash",
            str(PROJECT_ROOT / "scripts" / "panfeng-dashboard.sh"),
            "--port",
            "9876",
        ],
        cwd=unrelated_cwd,
        env=environment,
        check=True,
    )

    assert capture_path.read_text(encoding="utf-8").splitlines() == [
        "run",
        "-n",
        "panfeng",
        "python",
        "-m",
        "tools.dashboard",
        "--root",
        str(PROJECT_ROOT),
        "--port",
        "9876",
    ]
    assert cwd_capture_path.read_text(encoding="utf-8").strip() == str(PROJECT_ROOT)
    script = (PROJECT_ROOT / "scripts" / "panfeng-dashboard.sh").read_text(
        encoding="utf-8"
    )
    assert 'exec "$conda_cmd" run' in script
    assert "eval" not in script
