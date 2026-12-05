"""What the gateway asks a CrateDB cluster, through the official client."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from crate.client import connect as crate_connect
from crate.client import exceptions
from crate.client.http import Client

DEFAULT_TIMEOUT = 5.0

# Shown when CrateDB refuses without a message. str() of the client's error
# would carry the server's stack trace, so it is never sent.
NO_MESSAGE = "CrateDB refused the request without saying why."


class Unreachable(Exception):
    """No node of the cluster answered."""


class Refused(Exception):
    """The cluster answered with an error; `message` is CrateDB's, safe to send."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class RedirectRefused(Exception):
    """A node answered with a redirect, which the gateway does not follow."""


@dataclass(frozen=True)
class ClusterInfo:
    name: str
    versions: tuple[str, ...]


# The client ships no type information, so mypy sees Client as Any.
class ConfiguredHostOnly(Client):  # type: ignore[misc]
    """The official client, minus following a redirect to another host.

    On a 3xx answer the client adds the host its Location names to its pool
    and sends the request there, credentials included. The gateway talks
    only to the clusters in its configuration (SECURITY.md, rule 1), so a
    redirect is refused instead. Its only caller is the redirect branch of
    Client._request (crate 2.4.0, pinned in uv.lock), which wraps what it
    raises in a ProgrammingError: cluster_info reads the cause.
    test_a_redirect_to_another_host_is_unreachable holds it when crate moves.
    """

    def _add_server(self, server: str) -> None:
        raise RedirectRefused(f"refused to follow a redirect to {server}")


def open_connection(url: str, timeout: float) -> Any:
    return crate_connect(client=ConfiguredHostOnly([url], timeout=timeout))


def cluster_info(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    connect: Callable[..., Any] = open_connection,
) -> ClusterInfo:
    """The cluster's name and the CrateDB versions its nodes run."""
    try:
        connection = connect(url, timeout=timeout)
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT name FROM sys.cluster")
            row = cursor.fetchone()
            cursor.execute("SELECT DISTINCT version['number'] FROM sys.nodes ORDER BY 1")
            versions = tuple(str(node[0]) for node in cursor.fetchall())
        finally:
            connection.close()
    except exceptions.ConnectionError as error:
        raise Unreachable(str(error)) from error
    except exceptions.Error as error:
        if isinstance(error.__cause__, RedirectRefused):
            # Its message names the other host: logged by the caller, not sent.
            raise Unreachable(str(error.__cause__)) from error
        # The client sets .message only when CrateDB sent one.
        raise Refused(getattr(error, "message", None) or NO_MESSAGE) from error
    if not row or row[0] is None or not versions:
        raise Refused("CrateDB answered without its cluster name or its nodes' versions.")
    return ClusterInfo(str(row[0]), versions)
