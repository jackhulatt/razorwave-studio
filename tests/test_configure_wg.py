import io
import shlex
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import configure_wg


def test_upload_uses_stdin_and_only_sends_wg_alias(monkeypatch, tmp_path):
    monkeypatch.setattr(configure_wg, "__file__", str(tmp_path / "scripts/configure_wg.py"))
    (tmp_path / ".env").write_text("WG_API_KEY=example1234\nUNRELATED=private\n")
    calls = []
    monkeypatch.setattr(
        subprocess, "run", lambda args, input: calls.append((args, input)) or SimpleNamespace(returncode=0)
    )
    with pytest.raises(SystemExit, match="0"):
        configure_wg.main()
    ((args, data),) = calls
    assert data == b"example1234"
    assert "example1234" not in str(args) and "UNRELATED" not in str(args)
    assert shlex.split(args[-1])[-1] == configure_wg.REMOTE


@pytest.mark.parametrize("failure", ["", "validate", "restart", "snapshot"])
def test_vps_install(monkeypatch, tmp_path, failure):
    monkeypatch.chdir(tmp_path)
    env = tmp_path / ".env"
    original = b"COMPOSE_FILE=existing\nWG_APPLICATION_ID=\n"
    env.write_bytes(original)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"example1234")))

    def run(args, **kwargs):
        assert "example1234" not in str(args)
        step = (
            "restart"
            if "up" in args
            else (
                "validate"
                if "account/list" in args[-1]
                else "snapshot"
                if "daily_snapshot" in args[-1]
                else "check"
            )
        )
        if "exec" in args:
            compile(args[-1], "<pipeline>", "exec")
        return SimpleNamespace(returncode=int(failure == step and not kwargs.get("check")))

    monkeypatch.setattr(subprocess, "run", run)
    if failure:
        with pytest.raises(SystemExit):
            exec(configure_wg.REMOTE, {})
    else:
        exec(configure_wg.REMOTE, {})
    if failure in ("validate", "restart"):
        assert env.read_bytes() == original
    else:
        assert env.read_bytes().startswith(b"COMPOSE_FILE=existing\n")
        assert env.read_bytes().count(b"WG_APPLICATION_ID=") == 1
        assert env.read_bytes().endswith(b"WG_APPLICATION_ID=example1234\n")
