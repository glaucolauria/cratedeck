"""What the gateway asks CrateDB, against a fake connection with the real errors."""

from __future__ import annotations

from typing import Any

import pytest
from crate.client import connect as crate_connect
from crate.client import exceptions

from cratedeck_gateway import cratedb

NAME = "SELECT name FROM sys.cluster"
VERSIONS = "SELECT DISTINCT version['number'] FROM sys.nodes ORDER BY 1"
ANSWERS: dict[str, list[list[Any]]] = {NAME: [["cratedeck-dev"]], VERSIONS: [["6.4.8"], ["6.5.1"]]}


class FakeCursor:
    def __init__(self, answers: dict[str, list[list[Any]]], failures: dict[str, Exception]) -> None:
        self.answers = answers
        self.failures = failures
        self.rows: list[list[Any]] = []

    def execute(self, stmt: str) -> None:
        if stmt in self.failures:
            raise self.failures[stmt]
        self.rows = self.answers[stmt]

    def fetchone(self) -> list[Any] | None:
        return self.rows[0] if self.rows else None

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


class Connector:
    """Stands in for open_connection, recording what it was asked."""

    def __init__(
        self,
        answers: dict[str, list[list[Any]]] = ANSWERS,
        failures: dict[str, Exception] | None = None,
        on_connect: Exception | None = None,
    ) -> None:
        self.answers = answers
        self.failures = failures or {}
        self.on_connect = on_connect
        self.url = ""
        self.timeout = 0.0
        self.connection: FakeConnection | None = None

    def __call__(self, url: str, timeout: float) -> FakeConnection:
        self.url, self.timeout = url, timeout
        if self.on_connect:
            raise self.on_connect
        self.connection = FakeConnection(FakeCursor(self.answers, self.failures))
        return self.connection

    @property
    def closed(self) -> bool:
        return self.connection is not None and self.connection.closed


def info(connect: Connector) -> cratedb.ClusterInfo:
    return cratedb.cluster_info("http://127.0.0.1:4200", timeout=3, connect=connect)


def test_the_name_and_every_nodes_version_are_read() -> None:
    connect = Connector()
    assert info(connect) == cratedb.ClusterInfo("cratedeck-dev", ("6.4.8", "6.5.1"))
    assert (connect.url, connect.timeout) == ("http://127.0.0.1:4200", 3)
    assert connect.closed


def test_no_node_answering_the_connection_is_unreachable() -> None:
    failure = exceptions.ConnectionError("Server not available")
    with pytest.raises(cratedb.Unreachable, match="Server not available"):
        info(Connector(on_connect=failure))


@pytest.mark.parametrize("stmt", [NAME, VERSIONS])
def test_a_node_lost_during_a_question_is_unreachable_and_the_connection_closed(
    stmt: str,
) -> None:
    connect = Connector(failures={stmt: exceptions.ConnectionError("Server not available")})
    with pytest.raises(cratedb.Unreachable):
        info(connect)
    assert connect.closed


@pytest.mark.parametrize(
    "failure",
    [exceptions.ProgrammingError, exceptions.OperationalError, exceptions.DatabaseError],
)
@pytest.mark.parametrize("stmt", [NAME, VERSIONS])
def test_a_refusal_carries_cratedbs_message_and_closes_the_connection(
    failure: type[exceptions.Error], stmt: str
) -> None:
    connect = Connector(failures={stmt: failure("MissingPrivilegeException[Missing 'DQL']")})
    with pytest.raises(cratedb.Refused, match=r"^MissingPrivilegeException\[Missing 'DQL'\]$"):
        info(connect)
    assert connect.closed


def test_a_refusal_without_a_message_says_so_and_never_sends_the_trace() -> None:
    failure = exceptions.ProgrammingError(error_trace="at io.crate.Secret(http://10.0.0.7:4200)")
    with pytest.raises(cratedb.Refused) as raised:
        info(Connector(failures={NAME: failure}))
    assert str(raised.value) == cratedb.NO_MESSAGE


@pytest.mark.parametrize(
    "answers",
    [
        {NAME: [], VERSIONS: [["6.5.1"]]},
        {NAME: [[None]], VERSIONS: [["6.5.1"]]},
        {NAME: [["cratedeck-dev"]], VERSIONS: []},
    ],
)
def test_an_empty_answer_is_a_refusal_not_a_crash(answers: dict[str, list[list[Any]]]) -> None:
    with pytest.raises(cratedb.Refused, match="without its cluster name"):
        info(Connector(answers=answers))


class Redirecting:
    """A node that answers every request with a redirect to another host."""

    def __init__(self) -> None:
        self.requests = 0

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        self.requests += 1
        return self

    status = 307
    reason = "Temporary Redirect"

    def get_redirect_location(self) -> str:
        return "http://10.0.0.9:4200/_sql"

    def close(self) -> None:
        pass


def test_a_redirect_to_another_host_is_unreachable() -> None:
    client = cratedb.ConfiguredHostOnly(["http://127.0.0.1:4200"], timeout=1)
    node = Redirecting()
    client.server_pool["http://127.0.0.1:4200"] = node

    def connect(url: str, timeout: float) -> Any:
        return crate_connect(client=client)

    with pytest.raises(cratedb.Unreachable, match="refused to follow a redirect"):
        cratedb.cluster_info("http://127.0.0.1:4200", connect=connect)
    assert list(client.server_pool) == ["http://127.0.0.1:4200"]
    assert node.requests == 1


def test_the_default_connection_uses_the_client_that_refuses_redirects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: dict[str, Any] = {}
    monkeypatch.setattr(cratedb, "crate_connect", lambda **kwargs: made.update(kwargs))
    cratedb.open_connection("http://127.0.0.1:4200", timeout=2)
    assert isinstance(made["client"], cratedb.ConfiguredHostOnly)
    assert list(made["client"].server_pool) == ["http://127.0.0.1:4200"]
