#!/usr/bin/env python3
"""Fill the development cluster (dev/compose.yaml) with synthetic data.

Waits for the cluster to have every node and be healthy, drops and creates
the demo tables, inserts the rows and waits for the cluster to be green
again. Running it twice leaves the same tables with the same rows: the data
comes from a fixed random seed, and every table is dropped first.

Synthetic only (AGENTS.md, "Public repository"): IP addresses come from the
documentation ranges (RFC 5737, RFC 3849), e-mail addresses from the
reserved example domains (RFC 2606), names and places are made up.
tests/dev/test_dev_cluster.py holds that.

Only the standard library, so `python3 dev/seed.py` runs anywhere.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

DEFAULT_URL = "http://127.0.0.1:4200"
DEFAULT_NODES = 2
DEFAULT_TIMEOUT = 180.0
# The name dev/compose.yaml gives the cluster. The seed drops tables only
# on a cluster of this name, so that it never empties another one that
# happens to answer on the same address (a local install, a tunnel).
CLUSTER_NAME = "cratedeck-dev"
SEED = 20261124

CUSTOMERS = 200
ORDERS = 1_000
DEVICES = 12
READINGS = 2_400
PLACES = 60
ARTICLES = 40

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)
CITIES = ["Northvale", "Eastbrook", "Lowmere", "Ashford Bay", "Kelden", "Marrow Point"]
STREETS = ["Juniper", "Quarry", "Lantern", "Harbor", "Orchard", "Copper"]
SYLLABLES = ["ka", "lo", "mi", "ren", "sa", "tor", "vel", "zu", "an", "bri"]
WORDS = [
    "cluster", "shard", "replica", "node", "partition", "query", "snapshot",
    "index", "vector", "schema", "privilege", "latency", "throughput", "join",
    "aggregation", "allocation", "recovery", "heap", "segment", "table",
]
IPV4_PREFIXES = ["192.0.2.", "198.51.100.", "203.0.113."]
IPV6_PREFIX = "2001:db8::"
EMAIL_DOMAINS = ["example.com", "example.org", "example.net"]


class SeedError(Exception):
    """A failure the user can act on; its message says how."""


Opener = Callable[..., Any]


# ------------------------------------------------------------------ HTTP


class Client:
    """CrateDB's HTTP endpoint, /_sql."""

    def __init__(self, url: str, opener: Opener = urllib.request.urlopen,
                 request_timeout: float = 60.0) -> None:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise SeedError(f"not an http(s) URL: {url!r}")
        if parsed.username or parsed.password:
            # Credentials are never put in a URL (SECURITY.md): it ends up
            # in logs and error messages. The dev cluster needs none.
            raise SeedError("the URL must not carry credentials")
        self.url = url.rstrip("/")
        self.endpoint = self.url + "/_sql"
        self.opener = opener
        self.request_timeout = request_timeout

    def sql(self, stmt: str, args: list | None = None,
            bulk_args: list[list] | None = None) -> dict:
        body: dict[str, Any] = {"stmt": stmt}
        if args is not None:
            body["args"] = args
        if bulk_args is not None:
            body["bulk_args"] = bulk_args
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            # The scheme is checked in __init__: http or https only.
            with self.opener(request, timeout=self.request_timeout) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as error:
            raise SeedError(f"{first_line(stmt)}: {error_message(error)}") from None
        except (urllib.error.URLError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise ConnectionError(f"cannot reach {self.url}: {reason}") from None
        except ValueError:
            # A body that is not JSON: a proxy's page, a node still starting.
            raise SeedError(f"{first_line(stmt)}: the answer is not JSON") from None
        if not isinstance(payload, dict):
            raise SeedError(f"{first_line(stmt)}: unexpected answer {payload!r:.80}")
        return payload


def first_line(stmt: str) -> str:
    return " ".join(stmt.split())[:80]


def error_message(error: urllib.error.HTTPError) -> str:
    """CrateDB's own message from an error response, or the HTTP status."""
    try:
        payload = json.load(error)
        return str(payload["error"]["message"])
    except (ValueError, KeyError, TypeError, OSError):
        return f"HTTP {error.code}"


# ---------------------------------------------------------------- waiting


def cluster_state(client: Client) -> tuple[int, int]:
    """The number of nodes, and of tables or partitions that are not green."""
    nodes = client.sql("SELECT count(*) FROM sys.nodes")["rows"][0][0]
    unhealthy = client.sql(
        "SELECT count(*) FROM sys.health WHERE health <> 'GREEN'"
    )["rows"][0][0]
    return int(nodes), int(unhealthy)


def check_cluster_name(client: Client, expected: str) -> None:
    """Raise unless the cluster's name is `expected`."""
    name = client.sql("SELECT name FROM sys.cluster")["rows"][0][0]
    if name != expected:
        raise SeedError(
            f"the cluster at {client.url} is named {name!r}, not {expected!r}: "
            "its tables are left alone. If you do mean to drop and recreate "
            f"the demo tables there, pass --cluster-name {name}."
        )


def wait_for_cluster(client: Client, nodes: int, timeout: float,
                     interval: float = 2.0,
                     clock: Callable[[], float] = time.monotonic,
                     sleep: Callable[[float], None] = time.sleep) -> None:
    """Return once the cluster has `nodes` nodes and is green, or raise."""
    deadline = clock() + timeout
    last = "no answer yet"
    while True:
        try:
            seen, unhealthy = cluster_state(client)
            if seen >= nodes and unhealthy == 0:
                return
            last = f"{seen} of {nodes} nodes, {unhealthy} tables or partitions not green"
        except ConnectionError as error:
            last = str(error)
        except SeedError as error:
            # A node that is starting answers with an error until it joins.
            last = str(error)
        if clock() >= deadline:
            raise SeedError(
                f"the cluster at {client.url} was not ready after {timeout:.0f}s "
                f"({last}). Is it running? `make cluster-up`, then "
                "`make cluster-logs` to see why."
            )
        sleep(interval)


# ------------------------------------------------------------------ schema

DROP = [
    "DROP VIEW IF EXISTS shop.order_totals",
    "DROP TABLE IF EXISTS shop.orders",
    "DROP TABLE IF EXISTS shop.customers",
    "DROP TABLE IF EXISTS iot.readings",
    "DROP TABLE IF EXISTS geo.places",
    "DROP TABLE IF EXISTS docs.articles",
]

CREATE = [
    # Primary key, strict object, arrays, IP, booleans; 4 shards, 1 replica.
    """CREATE TABLE shop.customers (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        email TEXT,
        active BOOLEAN,
        signup_at TIMESTAMP WITH TIME ZONE,
        last_ip IP,
        loyalty_points BIGINT,
        tags ARRAY(TEXT),
        address OBJECT(STRICT) AS (
            street TEXT,
            city TEXT,
            zip TEXT,
            location GEO_POINT
        )
    ) CLUSTERED INTO 4 SHARDS WITH (number_of_replicas = 1)""",
    # Composite key routed by customer; numeric, real, smallint, timestamp
    # without time zone, dynamic object, array of objects; 6 shards, 0-1.
    """CREATE TABLE shop.orders (
        id BIGINT,
        customer_id INTEGER,
        placed_at TIMESTAMP WITHOUT TIME ZONE,
        status TEXT,
        quantity SMALLINT,
        subtotal DOUBLE PRECISION,
        discount REAL,
        total NUMERIC(12, 2),
        items ARRAY(OBJECT(STRICT) AS (
            sku TEXT,
            qty INTEGER,
            price DOUBLE PRECISION
        )),
        metadata OBJECT(DYNAMIC),
        PRIMARY KEY (id, customer_id)
    ) CLUSTERED BY (customer_id) INTO 6 SHARDS
      WITH (number_of_replicas = '0-1')""",
    # Partitioned by a generated column, one partition per month; geo_point,
    # ignored object; 2 shards per partition, no replicas.
    """CREATE TABLE iot.readings (
        device_id TEXT,
        ts TIMESTAMP WITH TIME ZONE,
        month TIMESTAMP WITH TIME ZONE GENERATED ALWAYS AS date_trunc('month', ts),
        temperature DOUBLE PRECISION,
        humidity REAL,
        battery SMALLINT,
        online BOOLEAN,
        position GEO_POINT,
        payload OBJECT(IGNORED)
    ) CLUSTERED INTO 2 SHARDS PARTITIONED BY (month)
      WITH (number_of_replicas = 0)""",
    # geo_point and geo_shape; 3 shards, 1 replica.
    """CREATE TABLE geo.places (
        id INTEGER PRIMARY KEY,
        name TEXT,
        kind TEXT,
        position GEO_POINT,
        area GEO_SHAPE
    ) CLUSTERED INTO 3 SHARDS WITH (number_of_replicas = 1)""",
    # Full-text indexes, a vector column; 2 shards, 1 replica.
    """CREATE TABLE docs.articles (
        id INTEGER PRIMARY KEY,
        title TEXT,
        body TEXT INDEX USING FULLTEXT WITH (analyzer = 'english'),
        author TEXT,
        published_at TIMESTAMP WITH TIME ZONE,
        word_count INTEGER,
        embedding FLOAT_VECTOR(4),
        INDEX title_body_ft USING FULLTEXT (title, body) WITH (analyzer = 'english')
    ) CLUSTERED INTO 2 SHARDS WITH (number_of_replicas = 1)""",
    """CREATE VIEW shop.order_totals AS
        SELECT customer_id, count(*) AS orders, sum(subtotal) AS spent
        FROM shop.orders
        GROUP BY customer_id""",
]

TABLES = ["shop.customers", "shop.orders", "iot.readings", "geo.places", "docs.articles"]


# -------------------------------------------------------------------- data


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds")


def made_up_name(rng: random.Random) -> str:
    def word() -> str:
        return "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(2, 3))).capitalize()
    return f"{word()} {word()}"


def ip(rng: random.Random) -> str:
    if rng.random() < 0.2:
        return f"{IPV6_PREFIX}{rng.randint(1, 0xFFFF):x}"
    return f"{rng.choice(IPV4_PREFIXES)}{rng.randint(1, 254)}"


def point(rng: random.Random) -> list[float]:
    """[longitude, latitude], anywhere on land or sea: made up."""
    return [round(rng.uniform(-180, 180), 6), round(rng.uniform(-85, 85), 6)]


def customers(rng: random.Random) -> list[list]:
    rows = []
    for i in range(1, CUSTOMERS + 1):
        rows.append([
            i,
            made_up_name(rng),
            f"customer{i:04d}@{rng.choice(EMAIL_DOMAINS)}",
            rng.random() < 0.85,
            iso(EPOCH + timedelta(minutes=rng.randint(0, 300 * 24 * 60))),
            ip(rng),
            rng.randint(0, 50_000),
            rng.sample(["vip", "newsletter", "wholesale", "returning", "trial"], rng.randint(0, 3)),
            {
                "street": f"{rng.randint(1, 999)} {rng.choice(STREETS)} Street",
                "city": rng.choice(CITIES),
                "zip": f"{rng.randint(10000, 99999)}",
                "location": point(rng),
            },
        ])
    return rows


def orders(rng: random.Random) -> list[list]:
    rows = []
    for i in range(1, ORDERS + 1):
        items = [
            {"sku": f"SKU-{rng.randint(1, 300):04d}", "qty": rng.randint(1, 5),
             "price": round(rng.uniform(2, 400), 2)}
            for _ in range(rng.randint(1, 4))
        ]
        subtotal = round(sum(item["qty"] * item["price"] for item in items), 2)
        discount = rng.choice([0.0, 0.0, 0.05, 0.1, 0.15])
        metadata: dict[str, Any] = {"channel": rng.choice(["web", "mobile", "store"])}
        if rng.random() < 0.3:
            metadata["coupon"] = f"PROMO{rng.randint(1, 20):02d}"
        if rng.random() < 0.2:
            metadata["gift"] = {"wrap": True, "message_length": rng.randint(0, 140)}
        rows.append([
            i,
            rng.randint(1, CUSTOMERS),
            (EPOCH + timedelta(seconds=rng.randint(0, 330 * 24 * 3600))).replace(tzinfo=None).isoformat(),
            rng.choice(["pending", "paid", "shipped", "delivered", "cancelled"]),
            sum(item["qty"] for item in items),
            subtotal,
            discount,
            round(subtotal * (1 - discount), 2),
            items,
            metadata,
        ])
    return rows


def readings(rng: random.Random) -> list[list]:
    devices = [(f"device-{d:02d}", point(rng)) for d in range(1, DEVICES + 1)]
    rows = []
    for _ in range(READINGS):
        device, position = rng.choice(devices)
        rows.append([
            device,
            # January to June: six monthly partitions, July untouched.
            iso(EPOCH + timedelta(seconds=rng.randint(0, 181 * 24 * 3600 - 1))),
            round(rng.gauss(22, 6), 2),
            round(rng.uniform(15, 95), 1),
            rng.randint(0, 100),
            rng.random() < 0.95,
            position,
            {"firmware": f"1.{rng.randint(0, 9)}.{rng.randint(0, 20)}",
             "rssi": rng.randint(-95, -30)},
        ])
    return rows


def square(center: list[float], half: float) -> dict:
    lon, lat = center
    ring = [[lon - half, lat - half], [lon + half, lat - half],
            [lon + half, lat + half], [lon - half, lat + half],
            [lon - half, lat - half]]
    return {"type": "Polygon", "coordinates": [ring]}


def places(rng: random.Random) -> list[list]:
    rows = []
    for i in range(1, PLACES + 1):
        center = [round(rng.uniform(-170, 170), 6), round(rng.uniform(-80, 80), 6)]
        rows.append([
            i,
            f"{rng.choice(CITIES)} {rng.choice(['Park', 'Depot', 'Market', 'Pier', 'Field'])} {i}",
            rng.choice(["park", "warehouse", "store", "port", "farm"]),
            center,
            square(center, round(rng.uniform(0.01, 0.5), 3)),
        ])
    return rows


def sentence(rng: random.Random, words: int) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(words)).capitalize() + "."


def articles(rng: random.Random) -> list[list]:
    rows = []
    for i in range(1, ARTICLES + 1):
        body = " ".join(sentence(rng, rng.randint(6, 14)) for _ in range(rng.randint(3, 8)))
        rows.append([
            i,
            sentence(rng, rng.randint(3, 6)).rstrip("."),
            body,
            made_up_name(rng),
            iso(EPOCH + timedelta(days=rng.randint(0, 330))),
            len(body.split()),
            [round(rng.uniform(-1, 1), 4) for _ in range(4)],
        ])
    return rows


def dataset(seed: int = SEED) -> dict[str, tuple[list[str], list[list]]]:
    """Every table's columns and rows, the same for the same seed."""
    rng = random.Random(seed)
    return {
        "shop.customers": (
            ["id", "name", "email", "active", "signup_at", "last_ip",
             "loyalty_points", "tags", "address"],
            customers(rng)),
        "shop.orders": (
            ["id", "customer_id", "placed_at", "status", "quantity", "subtotal",
             "discount", "total", "items", "metadata"],
            orders(rng)),
        "iot.readings": (
            ["device_id", "ts", "temperature", "humidity", "battery", "online",
             "position", "payload"],
            readings(rng)),
        "geo.places": (["id", "name", "kind", "position", "area"], places(rng)),
        "docs.articles": (
            ["id", "title", "body", "author", "published_at", "word_count", "embedding"],
            articles(rng)),
    }


# -------------------------------------------------------------------- seed


def insert(client: Client, table: str, columns: list[str], rows: list[list],
           batch: int = 500) -> None:
    placeholders = ", ".join("?" for _ in columns)
    stmt = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
    for number, start in enumerate(range(0, len(rows), batch), 1):
        chunk = rows[start:start + batch]
        results = client.sql(stmt, bulk_args=chunk).get("results")
        # CrateDB answers a bulk request with one result per row; a row it
        # refused has a rowcount of -2.
        if not isinstance(results, list) or len(results) != len(chunk):
            raise SeedError(f"{table}: batch {number} got no result for every row")
        failed = sum(1 for r in results if r.get("rowcount") != 1)
        if failed:
            raise SeedError(f"{table}: {failed} rows of batch {number} were not inserted")


def seed(client: Client, nodes: int, timeout: float,
         cluster_name: str = CLUSTER_NAME,
         log: Callable[[str], None] = print) -> None:
    log(f"waiting for {nodes} nodes at {client.url} …")
    wait_for_cluster(client, nodes, timeout)
    check_cluster_name(client, cluster_name)
    for stmt in DROP + CREATE:
        client.sql(stmt)
    for table, (columns, rows) in dataset().items():
        insert(client, table, columns, rows)
        log(f"  {table}: {len(rows)} rows")
    for table in TABLES:
        client.sql(f"REFRESH TABLE {table}")
    log("waiting for the replicas …")
    wait_for_cluster(client, nodes, timeout)
    log("done.")


def main(argv: list[str] | None = None,
         opener: Opener = urllib.request.urlopen) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default=DEFAULT_URL,
                        help=f"the cluster's HTTP endpoint (default {DEFAULT_URL})")
    parser.add_argument("--nodes", type=int, default=DEFAULT_NODES,
                        help=f"nodes to wait for (default {DEFAULT_NODES})")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help=f"seconds to wait for the cluster (default {DEFAULT_TIMEOUT:.0f})")
    parser.add_argument("--cluster-name", default=CLUSTER_NAME,
                        help="seed only a cluster of this name, since the seed drops "
                             f"its demo tables first (default {CLUSTER_NAME})")
    options = parser.parse_args(argv)
    try:
        seed(Client(options.url, opener), options.nodes, options.timeout,
             options.cluster_name)
    except (SeedError, ConnectionError) as error:
        print(f"seed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
