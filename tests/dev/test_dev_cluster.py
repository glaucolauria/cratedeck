"""The development cluster (dev/compose.yaml) and its seed (dev/seed.py).

The compose file's guarantees are read from its text, with the standard
library only; the seed runs against a fake HTTP endpoint, so no cluster is
needed. AGENTS.md, "Public repository", rule 3, is held here for the seed:
its data is synthetic.
"""

from __future__ import annotations

import hashlib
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


def blocks() -> dict[str, list[str]]:
    """Each top-level key's lines, comments and blank lines left out."""
    found: dict[str, list[str]] = {}
    current = None
    for line in compose_lines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            current = line.split(":", 1)[0]
            found[current] = [line]
        elif current:
            found[current].append(line)
    return found


def services() -> dict[str, list[str]]:
    """Each service's own lines, by name, from the `services:` block."""
    found: dict[str, list[str]] = {}
    current = None
    for line in blocks()["services"][1:]:
        if re.match(r"^  \S.*:$", line):
            current = line.strip().rstrip(":")
            found[current] = []
        elif current:
            found[current].append(line)
    return found


def effective(service: str, pattern: str) -> str | None:
    """A value as the service sees it: its own, else the shared `x-crate`'s."""
    for lines in (services()[service], blocks()["x-crate"]):
        match = re.search(pattern, "\n".join(lines))
        if match:
            return match.group(1)
    return None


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
    for name, lines in services().items():
        in_ports = False
        for line in lines:
            if line.strip().startswith("ports:"):
                # Block style only, so that every mapping is read here.
                assert line.strip() == "ports:", f"{name}: {line.strip()}"
                in_ports = True
            elif in_ports and line.strip().startswith("- "):
                ports.append(line.strip()[2:].split("#")[0].strip().strip("\"'"))
            else:
                in_ports = False
    assert ports
    for port in ports:
        assert port.startswith("127.0.0.1:"), port


def test_no_node_shares_the_hosts_network():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "network_mode" not in text
    assert "<<: *crate" in text and "x-crate: &crate" in text


@pytest.mark.parametrize("service", sorted(services()))
def test_every_node_has_a_memory_limit_and_a_heap_of_half_of_it_or_less(service):
    heap = effective(service, r"CRATE_HEAP_SIZE:\s*(\S+)")
    limit = effective(service, r"limits:\s*\n\s*memory:\s*(\S+)")
    assert heap and limit, service
    assert size(limit) <= 2 * UNITS["g"]
    assert size(heap) * 2 <= size(limit)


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


def test_readings_fill_six_monthly_partitions():
    """docs/dev-cluster.md promises six partitions, January to June."""
    columns, rows = seed.dataset()["iot.readings"]
    index = columns.index("ts")
    months = {row[index][:7] for row in rows}
    assert months == {f"2026-{m:02d}" for m in range(1, 7)}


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


@pytest.mark.parametrize("url", [
    "http://crate:secret@127.0.0.1:4200",
    "http://crate@127.0.0.1:4200",
    "https://:secret@127.0.0.1:4200",
])
def test_a_url_with_credentials_is_refused_without_echoing_them(url):
    with pytest.raises(seed.SeedError) as raised:
        seed.Client(url)
    assert "secret" not in str(raised.value)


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

    def __init__(self, states, name="cratedeck-dev"):
        self.states = list(states)
        self.current = None
        self.name = name

    def sql(self, stmt, args=None, bulk_args=None):
        if "sys.cluster" in stmt:
            return {"rows": [[self.name]]}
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
    """A green cluster that records every statement and every row sent."""

    def __init__(self, name="cratedeck-dev", refuse=None, events=None):
        super().__init__([(2, 0)], name)
        self.statements = []
        self.rows = {}
        self.batches = 0
        self.refuse = refuse or {}  # batch number -> rows refused in it
        self.events = events if events is not None else []

    def sql(self, stmt, args=None, bulk_args=None):
        self.events.append(stmt.split(" FROM ")[-1] if "sys." in stmt else stmt.split()[0])
        if "sys." in stmt:
            return super().sql(stmt)
        self.statements.append(stmt)
        if bulk_args is not None:
            self.batches += 1
            table = stmt.split()[2]
            self.rows.setdefault(table, []).extend(bulk_args)
            results = [{"rowcount": 1} for _ in bulk_args]
            for result in results[:self.refuse.get(self.batches, 0)]:
                result["rowcount"] = -2
            return {"results": results}
        return {"rowcount": 1}


def quiet_seed(client, **options):
    seed.seed(client, 2, timeout=1, log=lambda _: None, **options)


def created(statements, kind):
    pattern = re.compile(rf"^CREATE {kind} (\S+)")
    return [m.group(1) for s in statements if (m := pattern.match(s))]


def test_every_table_and_view_is_dropped_before_it_is_created():
    client = RecordingClient()
    quiet_seed(client)
    statements = client.statements
    for kind in ("TABLE", "VIEW"):
        for name in created(statements, kind):
            drop = statements.index(f"DROP {kind} IF EXISTS {name}")
            create = next(i for i, s in enumerate(statements)
                          if s.startswith(f"CREATE {kind} {name} "))
            assert drop < create, name
    # The view depends on shop.orders, so it goes first.
    assert statements.index("DROP VIEW IF EXISTS shop.order_totals") == 0


def test_every_row_of_every_table_is_sent_and_refreshed():
    client = RecordingClient()
    quiet_seed(client)
    tables = created(client.statements, "TABLE")
    assert sorted(tables) == sorted(seed.TABLES) == sorted(seed.dataset())
    for table, (_, rows) in seed.dataset().items():
        assert client.rows[table] == rows, table
        assert f"REFRESH TABLE {table}" in client.statements
    # 1,000 and 2,400 rows: more than one batch, the last one partial.
    assert client.batches > len(tables)


def test_the_seed_waits_checks_the_name_then_writes_then_waits_again(monkeypatch):
    events = []

    def wait(client, nodes, timeout, **_):
        events.append("wait")

    monkeypatch.setattr(seed, "wait_for_cluster", wait)
    quiet_seed(RecordingClient(events=events))
    assert events[:3] == ["wait", "sys.cluster", "DROP"]
    assert events[-1] == "wait"
    assert events[-2] == "REFRESH"
    assert events.count("wait") == 2


def test_a_cluster_that_turns_unhealthy_after_the_inserts_fails_the_seed(monkeypatch):
    calls = []

    def wait(client, nodes, timeout, **_):
        calls.append(1)
        if len(calls) == 2:
            raise seed.SeedError("2 of 2 nodes, 3 tables or partitions not green")

    monkeypatch.setattr(seed, "wait_for_cluster", wait)
    with pytest.raises(seed.SeedError, match="not green"):
        quiet_seed(RecordingClient())


def test_another_cluster_is_left_untouched():
    """The seed drops tables: never on a cluster that is not the dev one."""
    client = RecordingClient(name="production-like")
    with pytest.raises(seed.SeedError, match="named 'production-like', not 'cratedeck-dev'"):
        quiet_seed(client)
    assert client.statements == []


def test_another_cluster_is_seeded_when_named_explicitly():
    client = RecordingClient(name="my-test-cluster")
    quiet_seed(client, cluster_name="my-test-cluster")
    assert client.statements[0] == "DROP VIEW IF EXISTS shop.order_totals"


def test_the_expected_name_is_the_one_compose_gives_the_cluster():
    assert f"-Ccluster.name={seed.CLUSTER_NAME}" in COMPOSE.read_text(encoding="utf-8")


def test_rows_the_cluster_refused_fail_the_seed():
    with pytest.raises(seed.SeedError, match="shop.customers: 3 rows of batch 1"):
        seed.insert(RecordingClient(refuse={1: 3}), "shop.customers",
                    ["id"], [[1], [2], [3], [4]])


def test_a_refusal_in_a_later_batch_names_that_batch():
    client = RecordingClient(refuse={3: 1})
    with pytest.raises(seed.SeedError, match="t: 1 rows of batch 3"):
        seed.insert(client, "t", ["id"], [[i] for i in range(5)], batch=2)


@pytest.mark.parametrize("answer", [{}, {"results": None}, {"results": [{"rowcount": 1}]}])
def test_an_answer_without_a_result_per_row_fails_the_seed(answer):
    class Client:
        def sql(self, stmt, args=None, bulk_args=None):
            return answer

    with pytest.raises(seed.SeedError, match="t: batch 1 got no result for every row"):
        seed.insert(Client(), "t", ["id"], [[1], [2]])


@pytest.mark.parametrize("body", [b"<html>proxy</html>", b"[1, 2]"])
def test_an_answer_that_is_not_a_json_object_is_a_seed_error(body):
    def opener(request, timeout):
        return Response(body)

    with pytest.raises(seed.SeedError, match="SELECT 1: "):
        seed.Client("http://127.0.0.1:4200", opener).sql("SELECT 1")


def test_main_reports_an_unreachable_cluster_and_fails(capsys):
    def opener(request, timeout):
        raise urllib.error.URLError("Connection refused")

    code = seed.main(["--url", "http://127.0.0.1:4200", "--timeout", "0"], opener)
    assert code == 1
    err = capsys.readouterr().err
    assert err.startswith("seed: the cluster at http://127.0.0.1:4200 was not ready")
    assert "Connection refused" in err


# ------------------------------------------------- the data against the DDL


def split_top_level(text):
    """Split on the commas outside parentheses."""
    parts, depth, current = [], 0, ""
    for char in text:
        depth += {"(": 1, ")": -1}.get(char, 0)
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    return parts + [current.strip()]


def inside(text, start):
    """The text between the parenthesis at `start` and the one closing it."""
    depth = 0
    for i in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            return text[start + 1:i]
    raise AssertionError("unbalanced parentheses")


def columns_of(definition):
    """{name: definition} of a column list, indexes and keys left out."""
    found = {}
    for part in split_top_level(definition):
        name = part.split()[0]
        if name.upper() not in ("INDEX", "PRIMARY"):
            found[name] = part
    return found


def ddl():
    """{table: {column: definition}} from the seed's CREATE TABLE statements."""
    tables = {}
    for stmt in seed.CREATE:
        match = re.match(r"CREATE TABLE (\S+) \(", stmt)
        if match:
            tables[match.group(1)] = columns_of(inside(stmt, match.end() - 1))
    return tables


def strict_fields(definition):
    start = definition.upper().index("OBJECT(STRICT) AS (") + len("OBJECT(STRICT) AS ")
    return set(columns_of(inside(definition, start)))


def values(table, column):
    columns, rows = seed.dataset()[table]
    return [row[columns.index(column)] for row in rows]


def test_the_rows_carry_exactly_the_columns_each_table_declares():
    for table, columns in ddl().items():
        stored = {n for n, d in columns.items() if "GENERATED" not in d.upper()}
        assert set(seed.dataset()[table][0]) == stored, table


def test_strict_objects_carry_exactly_their_declared_fields():
    checked = 0
    for table, columns in ddl().items():
        for column, definition in columns.items():
            if "OBJECT(STRICT)" not in definition.upper():
                continue
            fields = strict_fields(definition)
            for value in values(table, column):
                for obj in value if definition.upper().startswith(f"{column.upper()} ARRAY") else [value]:
                    assert set(obj) == fields, (table, column, obj)
            checked += 1
    assert checked == 2  # shop.customers.address, shop.orders.items


LIMITS = {"SMALLINT": 2**15, "INTEGER": 2**31, "BIGINT": 2**63}


def test_every_value_fits_its_column_type():
    for table, columns in ddl().items():
        for column, definition in columns.items():
            kind = definition.split()[1].upper()
            if "GENERATED" in definition.upper():
                continue
            for value in values(table, column):
                if kind in LIMITS:
                    assert isinstance(value, int) and -LIMITS[kind] <= value < LIMITS[kind], (table, column, value)
                elif kind.startswith("FLOAT_VECTOR("):
                    assert len(value) == int(kind[13:-1]), (table, column)
                elif kind == "GEO_POINT":
                    lon, lat = value
                    assert -180 <= lon <= 180 and -90 <= lat <= 90, (table, column, value)
                elif kind == "GEO_SHAPE":
                    assert value["type"] == "Polygon"
                    for ring in value["coordinates"]:
                        assert ring[0] == ring[-1] and len(ring) >= 4, (table, column)
                        for lon, lat in ring:
                            assert -180 <= lon <= 180 and -90 <= lat <= 90, (table, column)


# sha256 of the dataset as sorted JSON; the same on Python 3.12 and 3.14.
PINNED_DIGEST = "a37e360a6e160e9f745fb3c6d10abb407fc290761cad26afe10d92d2b3287a46"


def test_the_data_has_not_drifted():
    """The rows a screenshot or a test relies on stay the same across runs and
    Python versions. A change to the seed's data updates this digest."""
    digest = hashlib.sha256(json.dumps(seed.dataset(), sort_keys=True).encode()).hexdigest()
    assert digest == PINNED_DIGEST
