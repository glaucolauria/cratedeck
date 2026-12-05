# The development cluster

**English** · [Português](dev-cluster.pt-BR.md)

A local CrateDB cluster for developing and testing cratedeck: two nodes,
1 GiB of memory each, and five tables of synthetic data that cover most of
CrateDB's column types, sharding and partitioning. Everything runs on your
machine and is reachable from it only.

## Requirements

- Docker with Compose v2 (`docker compose version`), or Podman with
  `podman compose`: `make cluster COMPOSE="podman compose"`.
- `python3` (3.9 or later), for the seed. No package to install.
- About 2 GiB of free memory.
- `vm.max_map_count` of at least 262144 on the host, or CrateDB refuses
  to start. `make cluster-up` checks it on Linux and WSL. To set it until
  the next reboot:

  ```bash
  sudo sysctl -w vm.max_map_count=262144
  ```

  To keep it, add `vm.max_map_count=262144` to `/etc/sysctl.d/99-crate.conf`
  (on WSL, run `sudo sysctl -w …` again after `wsl --shutdown`, or add it to
  a `[boot] command=` in `/etc/wsl.conf`). On macOS and Windows with Docker
  Desktop, the setting lives inside Docker's own VM.

## Usage

```bash
make cluster         # start both nodes, then seed them
make cluster-seed    # drop the demo tables and seed them again
make cluster-logs    # the nodes' last log lines
make cluster-down    # stop; the data stays in the volumes
make cluster-reset   # stop and delete the data
```

| What | Where |
| --- | --- |
| CrateDB Admin UI and HTTP endpoint, node `crate01` | <http://127.0.0.1:4200> |
| The same on node `crate02` | <http://127.0.0.1:4201> |
| PostgreSQL wire protocol | `127.0.0.1:5432` (`crate01`), `127.0.0.1:5433` (`crate02`) |
| User | `crate`, no password |

The seed waits up to 180 seconds for both nodes to join and the cluster
to be green, and says why when it gives up. It can be run as often as you
like: every run drops the demo tables and recreates them with the same
rows. It only does that on a cluster named `cratedeck-dev`, the name
`dev/compose.yaml` gives it: if something else answers on port 4200 (a
CrateDB of your own, a tunnel), the seed leaves it alone and says so. Its
options, `--cluster-name` among them: `python3 dev/seed.py --help`.

## What is in it

| Table | Rows | Shards, replicas | Shows |
| --- | --- | --- | --- |
| `shop.customers` | 200 | 4, 1 | primary key, `TEXT`, `BOOLEAN`, `BIGINT`, `IP` (v4 and v6), `TIMESTAMP WITH TIME ZONE`, `ARRAY(TEXT)`, a strict `OBJECT` with a `GEO_POINT` inside |
| `shop.orders` | 1,000 | 6, `0-1` | composite key routed by `customer_id`, `SMALLINT`, `REAL`, `DOUBLE PRECISION`, `NUMERIC(12, 2)`, `TIMESTAMP WITHOUT TIME ZONE`, a dynamic `OBJECT`, an `ARRAY` of objects |
| `iot.readings` | 2,400 | 2 per partition, 0 | partitioned by month through a generated column (6 partitions), an ignored `OBJECT` |
| `geo.places` | 60 | 3, 1 | `GEO_POINT`, `GEO_SHAPE` (polygons) |
| `docs.articles` | 40 | 2, 1 | full-text indexes (a column's and a named one over two columns), `FLOAT_VECTOR(4)` |

And one view, `shop.order_totals`, over `shop.orders`.

The data is synthetic and the same on every run: made-up names and places,
e-mail addresses on the reserved `example.*` domains, and IP addresses from
the ranges reserved for documentation. Never load real data into this
cluster for a screenshot, an issue or a test (`AGENTS.md`, "Public
repository").

## Security

The cluster has no authentication: every connection is the superuser,
`crate`. That is why `dev/compose.yaml` binds every port to `127.0.0.1`,
and a test (`tests/dev/test_dev_cluster.py`) fails if a port is published
on any other address. Do not change that to reach it from another machine.

Loopback keeps other machines out, not the pages open in your own browser:
a web page you visit can send requests to `http://127.0.0.1:4200`, and the
cluster would run them as `crate`. Keep only the synthetic data in it, and
stop it (`make cluster-down`) when you are not using it.
