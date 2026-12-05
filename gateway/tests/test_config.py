"""The configuration admits only http(s) clusters, by id, without credentials."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from cratedeck_gateway.config import Cluster, ConfigError, load, parse

DEV = {"id": "dev", "label": "Development", "url": "http://127.0.0.1:4200"}


def config(**changes: Any) -> dict[str, Any]:
    return {"clusters": [{**DEV, **changes}]}


def test_a_cluster_is_read_from_a_toml_file(tmp_path: Path) -> None:
    path = tmp_path / "cratedeck.toml"
    path.write_text(
        '[[clusters]]\nid = "dev"\nlabel = " Development "\nurl = "https://crate.example:4200/"\n'
    )
    assert load(path) == (Cluster("dev", "Development", "https://crate.example:4200"),)


def test_the_repositorys_development_config_is_valid() -> None:
    path = Path(__file__).parents[1] / "cratedeck.dev.toml"
    assert load(path) == (Cluster("dev", "Development cluster", "http://127.0.0.1:4200"),)


def test_a_missing_file_says_so(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="no such file"):
        load(tmp_path / "absent.toml")


def test_invalid_toml_says_where(tmp_path: Path) -> None:
    path = tmp_path / "broken.toml"
    path.write_text("[[clusters]\n")
    with pytest.raises(ConfigError, match=r"broken\.toml"):
        load(path)


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        ({}, "no \\[\\[clusters\\]\\]"),
        ({"clusters": []}, "no \\[\\[clusters\\]\\]"),
        ({"clusters": [DEV], "listen": "localhost"}, "unknown keys \\['listen'\\]"),
        ({"clusters": ["dev"]}, "not a table"),
        ({"clusters": [DEV, DEV]}, "duplicated cluster ids \\['dev'\\]"),
        (config(**{"password": "secret"}), "unknown keys \\['password'\\]"),
        ({"clusters": [{"id": "dev", "label": "x"}]}, "missing \\['url'\\]"),
        (config(id="Dev Cluster"), "lowercase"),
        (config(id=7), "strings"),
        (config(label="  "), "empty label"),
        (config(url="ftp://127.0.0.1:4200"), "http\\(s\\)"),
        (config(url="127.0.0.1:4200"), "http\\(s\\)"),
        (config(url="http://crate:secret@127.0.0.1:4200"), "credentials"),
        (config(url="http://crate@127.0.0.1:4200"), "credentials"),
        (config(url="http://127.0.0.1:4200/_sql"), "host and port only"),
        (config(url="http://127.0.0.1:4200/?x=1"), "host and port only"),
    ],
)
def test_an_unusable_config_is_refused(data: dict[str, Any], reason: str) -> None:
    with pytest.raises(ConfigError, match=reason) as raised:
        parse(data)
    assert "secret" not in str(raised.value)
