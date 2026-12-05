"""The command line: the config it reads, and how it runs uvicorn."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import uvicorn

from cratedeck_gateway import __main__ as cli

CONFIG = '[[clusters]]\nid = "dev"\nlabel = "Development"\nurl = "http://127.0.0.1:4200"\n'


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: calls.update(kwargs))
    return calls


def test_main_refuses_an_unusable_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], ran: dict[str, Any]
) -> None:
    path = tmp_path / "cratedeck.toml"
    path.write_text('[[clusters]]\nid = "dev"\nlabel = "x"\nurl = "http://a:b@host:4200"\n')
    assert cli.main(["--config", str(path)]) == 2
    assert "credentials" in capsys.readouterr().err
    assert ran == {}


def test_main_listens_on_this_machine_only_without_server_or_proxy_headers(
    tmp_path: Path, ran: dict[str, Any]
) -> None:
    path = tmp_path / "cratedeck.toml"
    path.write_text(CONFIG)
    assert cli.main(["--config", str(path)]) == 0
    assert ran == {
        "host": "127.0.0.1",
        "port": 8080,
        "server_header": False,
        "proxy_headers": False,
    }


def test_main_reads_the_config_named_in_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ran: dict[str, Any]
) -> None:
    path = tmp_path / "elsewhere.toml"
    path.write_text(CONFIG)
    monkeypatch.setenv("CRATEDECK_CONFIG", str(path))
    assert cli.main([]) == 0
    assert ran["host"] == "127.0.0.1"
