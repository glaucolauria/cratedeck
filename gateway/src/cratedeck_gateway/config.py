"""The clusters the gateway may talk to, read from a TOML file.

The browser never sends a cluster's address: it names a cluster by its id,
and only the clusters listed here exist (SECURITY.md, "Design rules for the
app", rule 1). An address is http(s), with no credentials in it.

    [[clusters]]
    id = "dev"
    label = "Development cluster"
    url = "http://127.0.0.1:4200"
"""

from __future__ import annotations

import re
import tomllib
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ID = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
CLUSTER_KEYS = {"id", "label", "url"}


class ConfigError(Exception):
    """The configuration cannot be used; the message says why and where."""


@dataclass(frozen=True)
class Cluster:
    id: str
    label: str
    url: str


def load(path: Path) -> tuple[Cluster, ...]:
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError:
        raise ConfigError(f"{path}: no such file") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path}: {error}") from None
    return parse(data, str(path))


def parse(data: dict[str, Any], source: str = "config") -> tuple[Cluster, ...]:
    unknown = set(data) - {"clusters"}
    if unknown:
        raise ConfigError(f"{source}: unknown keys {sorted(unknown)}")
    entries = data.get("clusters")
    if not isinstance(entries, list) or not entries:
        raise ConfigError(f"{source}: no [[clusters]] configured")
    clusters = tuple(cluster(entry, f"{source}: clusters[{i}]") for i, entry in enumerate(entries))
    ids = [c.id for c in clusters]
    duplicated = sorted({i for i in ids if ids.count(i) > 1})
    if duplicated:
        raise ConfigError(f"{source}: duplicated cluster ids {duplicated}")
    return clusters


def cluster(entry: Any, where: str) -> Cluster:
    if not isinstance(entry, dict):
        raise ConfigError(f"{where}: not a table")
    unknown = set(entry) - CLUSTER_KEYS
    if unknown:
        # A password among them would otherwise be accepted and ignored.
        raise ConfigError(f"{where}: unknown keys {sorted(unknown)}")
    missing = CLUSTER_KEYS - set(entry)
    if missing:
        raise ConfigError(f"{where}: missing {sorted(missing)}")
    if not all(isinstance(entry[key], str) for key in CLUSTER_KEYS):
        raise ConfigError(f"{where}: id, label and url are strings")
    if not ID.fullmatch(entry["id"]):
        raise ConfigError(f"{where}: id must be lowercase letters, digits and dashes")
    if not entry["label"].strip():
        raise ConfigError(f"{where}: empty label")
    return Cluster(entry["id"], entry["label"].strip(), url(entry["url"], where))


def url(value: str, where: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ConfigError(f"{where}: url must be http(s)://host[:port]")
    if parsed.username is not None or parsed.password is not None:
        # Never in a URL (SECURITY.md): it ends up in logs and messages.
        raise ConfigError(f"{where}: url must not carry credentials")
    if parsed.query or parsed.fragment or parsed.path not in ("", "/"):
        raise ConfigError(f"{where}: url is a host and port only")
    try:
        port = parsed.port  # urllib refuses a port above 65535 here
    except ValueError:
        port = 0
    if port == 0:
        raise ConfigError(f"{where}: url has an invalid port")
    return f"{parsed.scheme}://{parsed.netloc}"
