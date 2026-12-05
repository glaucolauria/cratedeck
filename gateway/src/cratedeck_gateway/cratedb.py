"""What the gateway asks a CrateDB cluster, through the official client."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from crate.client import connect as crate_connect
from crate.client import exceptions

DEFAULT_TIMEOUT = 5.0


class Unreachable(Exception):
    """No node of the cluster answered."""


class Refused(Exception):
    """The cluster answered with an error; the message is CrateDB's."""


@dataclass(frozen=True)
class ClusterInfo:
    name: str
    versions: tuple[str, ...]


def cluster_info(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    connect: Callable[..., Any] = crate_connect,
) -> ClusterInfo:
    """The cluster's name and the CrateDB versions its nodes run."""
    try:
        connection = connect(url, timeout=timeout)
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT name FROM sys.cluster")
            name = cursor.fetchone()[0]
            cursor.execute("SELECT DISTINCT version['number'] FROM sys.nodes ORDER BY 1")
            versions = tuple(row[0] for row in cursor.fetchall())
        finally:
            connection.close()
    except exceptions.ConnectionError as error:
        raise Unreachable(str(error)) from error
    except exceptions.Error as error:
        raise Refused(str(error.message or error)) from error
    return ClusterInfo(str(name), tuple(str(v) for v in versions))
