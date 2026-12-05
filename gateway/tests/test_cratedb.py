"""What the gateway asks CrateDB, against a fake connection with the real errors."""

from __future__ import annotations

from typing import Any

import pytest
from crate.client import exceptions

from cratedeck_gateway import cratedb


class FakeCursor:
    def __init__(self, answers: dict[str, list[list[Any]]], failure: Exception | None) -> None:
        self.answers = answers
        self.failure = failure
        self.rows: list[list[Any]] = []
        self.statements: list[str] = []

    def execute(self, stmt: str) -> None:
        self.statements.append(stmt)
        if self.failure:
            raise self.failure
        self.rows = self.answers[stmt]

    def fetchone(self) -> list[Any]:
        return self.rows[0]

    def fetchall(self) -> list[list[Any]]:
        return self.rows


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        self._cursor = cursor
        self.closed = False

    def cursor(self) -> FakeCursor:
        return self._cursor

    def close(self) -> None:
        self.closed = True


ANSWERS = {
    "SELECT name FROM sys.cluster": [["cratedeck-dev"]],
    "SELECT DISTINCT version['number'] FROM sys.nodes ORDER BY 1": [["6.4.8"], ["6.5.1"]],
}


def connector(failure: Exception | None = None, on_connect: Exception | None = None) -> Any:
    calls: dict[str, Any] = {}

    def connect(url: str, timeout: float) -> FakeConnection:
        calls.update(url=url, timeout=timeout)
        if on_connect:
            raise on_connect
        connection = FakeConnection(FakeCursor(ANSWERS, failure))
        calls["connection"] = connection
        return connection

    connect.calls = calls  # type: ignore[attr-defined]
    return connect


def test_the_name_and_every_nodes_version_are_read() -> None:
    connect = connector()
    info = cratedb.cluster_info("http://127.0.0.1:4200", timeout=3, connect=connect)
    assert info == cratedb.ClusterInfo("cratedeck-dev", ("6.4.8", "6.5.1"))
    assert connect.calls["url"] == "http://127.0.0.1:4200"
    assert connect.calls["timeout"] == 3
    assert connect.calls["connection"].closed


def test_an_unreachable_cluster_is_unreachable() -> None:
    failure = exceptions.ConnectionError("Server not available")
    with pytest.raises(cratedb.Unreachable, match="Server not available"):
        cratedb.cluster_info("http://127.0.0.1:4200", connect=connector(on_connect=failure))


def test_a_refusal_carries_cratedbs_message_and_closes_the_connection() -> None:
    failure = exceptions.ProgrammingError("MissingPrivilegeException[Missing 'DQL' privilege]")
    connect = connector(failure=failure)
    with pytest.raises(cratedb.Refused, match=r"MissingPrivilegeException\[Missing 'DQL'"):
        cratedb.cluster_info("http://127.0.0.1:4200", connect=connect)
    assert connect.calls["connection"].closed
