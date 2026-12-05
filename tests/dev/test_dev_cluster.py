"""The development cluster (dev/compose.yaml) and its seed (dev/seed.py).

The compose file's guarantees are read from its text, with the standard
library only; the seed runs against a fake HTTP endpoint, so no cluster is
needed. AGENTS.md, "Public repository", rule 3, is held here for the seed:
its data is synthetic.
"""

from __future__ import annotations

import io
import ipaddress
import json
import re
import urllib.error
from pathlib import Path

import pytest
import seed

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "dev" / "compose.yaml"

UNITS = {"k": 1 << 10, "m": 1 << 20, "g": 1 << 30}


def compose_lines() -> list[str]:
    return COMPOSE.read_text(encoding="utf-8").splitlines()


def services() -> dict[str, list[str]]:
    """Each service's lines, by name, from the `services:` block."""
    found: dict[str, list[str]] = {}
    current = None
    inside = False
    for line in compose_lines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            inside = line.rstrip() == "services:"
            current = None
        elif inside and re.match(r"^  \S.*:$", line):
            current = line.strip().rstrip(":")
            found[current] = []
        elif inside and current:
            found[current].append(line)
    return found


def size(text: str) -> int:
    match = re.fullmatch(r"(\d+)([kmg])", text.strip().strip("\"'").lower())
    assert match, f"not a size: {text!r}"
    return int(match.group(1)) * UNITS[match.group(2)]


# ------------------------------------------------------------- compose.yaml


def test_the_cluster_has_two_nodes_sharing_one_definition():
    found = services()
    assert sorted(found) == ["crate01", "crate02"]
    for name, lines in found.items():
        assert any(line.strip() == "<<: *crate" for line in lines), name


def test_every_image_is_pinned_by_version_and_digest():
    images = [line.split("image:", 1)[1].strip()
              for line in compose_lines() if line.strip().startswith("image:")]
    assert images
    for image in images:
        assert re.fullmatch(r"crate:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}", image), image


def test_every_port_is_bound_to_loopback():
    """The cluster trusts every connection as superuser: never on the network."""
    ports = []
    for lines in services().values():
        in_ports = False
        for line in lines:
            if line.strip() == "ports:":
                in_ports = True
            elif in_ports and line.strip().startswith("- "):
                ports.append(line.strip()[2:].split("#")[0].strip().strip("\"'"))
            else:
                in_ports = False
    assert ports
    for port in ports:
        assert port.startswith("127.0.0.1:"), port


def test_memory_is_limited_and_heap_is_half_of_it_or_less():
    text = COMPOSE.read_text(encoding="utf-8")
    heap = re.search(r"CRATE_HEAP_SIZE:\s*(\S+)", text)
    limit = re.search(r"limits:\s*\n\s*memory:\s*(\S+)", text)
    assert heap and limit
    assert size(limit.group(1)) <= 2 * UNITS["g"]
    assert size(heap.group(1)) * 2 <= size(limit.group(1))


# -------------------------------------------------------------- the data


def test_the_data_is_the_same_on_every_run():
    assert seed.dataset() == seed.dataset()
    assert seed.dataset(1) != seed.dataset(2)


def test_every_row_has_a_value_for_every_column():
    for table, (columns, rows) in seed.dataset().items():
        assert rows, table
        assert {len(row) for row in rows} == {len(columns)}, table


DOCUMENTATION_NETWORKS = [
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
]


def test_ip_addresses_come_from_the_documentation_ranges():
    columns, rows = seed.dataset()["shop.customers"]
    index = columns.index("last_ip")
    for row in rows:
        address = ipaddress.ip_address(row[index])
        assert any(address in network for network in DOCUMENTATION_NETWORKS), address


def test_email_addresses_use_the_reserved_example_domains():
    columns, rows = seed.dataset()["shop.customers"]
    index = columns.index("email")
    for row in rows:
        domain = row[index].rsplit("@", 1)[1]
        assert domain in {"example.com", "example.org", "example.net"}, domain


def test_readings_fill_several_monthly_partitions():
    columns, rows = seed.dataset()["iot.readings"]
    index = columns.index("ts")
    months = {row[index][:7] for row in rows}
    assert len(months) >= 3


# --------------------------------------------------------- HTTP and waiting


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_returning(payload):
    def opener(request, timeout):
        return Response(json.dumps(payload).encode())
    return opener


def test_only_http_urls_are_accepted():
    with pytest.raises(seed.SeedError):
        seed.Client("file:///etc/passwd")
    with pytest.raises(seed.SeedError):
        seed.Client("localhost:4200")


def test_a_statement_is_sent_as_json_to_the_sql_endpoint():
    sent = {}

    def opener(request, timeout):
        sent["url"] = request.full_url
        sent["body"] = json.loads(request.data)
        return Response(b'{"rows": [[1]]}')

    result = seed.Client("http://127.0.0.1:4200/", opener).sql("SELECT ?", args=[1])
    assert result == {"rows": [[1]]}
    assert sent == {"url": "http://127.0.0.1:4200/_sql",
                    "body": {"stmt": "SELECT ?", "args": [1]}}


def test_a_sql_error_carries_cratedbs_message():
    def opener(request, timeout):
        body = io.BytesIO(b'{"error": {"message": "SQLParseException[boom]", "code": 4000}}')
        raise urllib.error.HTTPError(request.full_url, 400, "Bad Request", {}, body)

    with pytest.raises(seed.SeedError, match=r"SELECT nonsense: SQLParseException\[boom\]"):
        seed.Client("http://127.0.0.1:4200", opener).sql("SELECT nonsense")


def test_an_unreachable_cluster_is_a_connection_error():
    def opener(request, timeout):
        raise urllib.error.URLError("Connection refused")

    with pytest.raises(ConnectionError, match="cannot reach http://127.0.0.1:4200: Connection refused"):
        seed.Client("http://127.0.0.1:4200", opener).sql("SELECT 1")


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class StateClient:
    """Answers the health queries from a list of (nodes, unhealthy) or errors."""

    url = "http://127.0.0.1:4200"

    def __init__(self, states):
        self.states = list(states)
        self.current = None

    def sql(self, stmt, args=None, bulk_args=None):
        if "sys.nodes" in stmt:
            self.current = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            if isinstance(self.current, Exception):
                raise self.current
            return {"rows": [[self.current[0]]]}
        return {"rows": [[self.current[1]]]}


def test_waiting_returns_once_every_node_is_there_and_green():
    clock = FakeClock()
    client = StateClient([ConnectionError("refused"), (1, 0), (2, 3), (2, 0)])
    seed.wait_for_cluster(client, 2, timeout=60, clock=clock, sleep=clock.sleep)
    assert clock.now == 6.0


@pytest.mark.parametrize("state, reason", [
    (ConnectionError("cannot reach it: refused"), "cannot reach it: refused"),
    (seed.SeedError("SELECT: not ready"), "SELECT: not ready"),
    ((1, 0), "1 of 2 nodes"),
    ((2, 4), "4 tables or partitions not green"),
])
def test_waiting_gives_up_after_the_timeout_saying_why(state, reason):
    clock = FakeClock()
    with pytest.raises(seed.SeedError) as raised:
        seed.wait_for_cluster(StateClient([state]), 2, timeout=10,
                              clock=clock, sleep=clock.sleep)
    assert reason in str(raised.value)
    assert "make cluster-up" in str(raised.value)
    assert clock.now == 10.0


# ------------------------------------------------------------- the seed


class RecordingClient(StateClient):
    def __init__(self, failed_rows=0):
        super().__init__([(2, 0)])
        self.statements = []
        self.failed_rows = failed_rows

    def sql(self, stmt, args=None, bulk_args=None):
        if "sys." in stmt:
            return super().sql(stmt)
        self.statements.append(stmt)
        if bulk_args is not None:
            results = [{"rowcount": 1} for _ in bulk_args]
            for result in results[:self.failed_rows]:
                result["rowcount"] = -2
            return {"results": results}
        return {"rowcount": 1}


def created(statements, kind):
    pattern = re.compile(rf"^CREATE {kind} (\S+)")
    return [m.group(1) for s in statements if (m := pattern.match(s))]


def test_every_table_and_view_is_dropped_before_it_is_created():
    client = RecordingClient()
    seed.seed(client, 2, timeout=1, log=lambda _: None)
    statements = client.statements
    for kind in ("TABLE", "VIEW"):
        for name in created(statements, kind):
            drop = statements.index(f"DROP {kind} IF EXISTS {name}")
            create = next(i for i, s in enumerate(statements)
                          if s.startswith(f"CREATE {kind} {name} "))
            assert drop < create, name
    # The view depends on shop.orders, so it goes first.
    assert statements.index("DROP VIEW IF EXISTS shop.order_totals") == 0


def test_every_created_table_is_filled_and_refreshed():
    client = RecordingClient()
    seed.seed(client, 2, timeout=1, log=lambda _: None)
    tables = created(client.statements, "TABLE")
    assert sorted(tables) == sorted(seed.TABLES) == sorted(seed.dataset())
    for table in tables:
        assert any(s.startswith(f"INSERT INTO {table} ") for s in client.statements)
        assert f"REFRESH TABLE {table}" in client.statements


def test_a_second_run_sends_the_same_statements():
    first, second = RecordingClient(), RecordingClient()
    seed.seed(first, 2, timeout=1, log=lambda _: None)
    seed.seed(second, 2, timeout=1, log=lambda _: None)
    assert first.statements == second.statements


def test_rows_the_cluster_refused_fail_the_seed():
    with pytest.raises(seed.SeedError, match="shop.customers: 3 rows"):
        seed.insert(RecordingClient(failed_rows=3), "shop.customers",
                    ["id"], [[1], [2], [3], [4]])


def test_main_reports_an_unreachable_cluster_and_fails(capsys):
    # Port 9 (discard) on loopback: nothing listens there in CI.
    code = seed.main(["--url", "http://127.0.0.1:9", "--timeout", "0"])
    assert code == 1
    err = capsys.readouterr().err
    assert err.startswith("seed: the cluster at http://127.0.0.1:9 was not ready")
