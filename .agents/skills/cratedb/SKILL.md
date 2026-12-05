---
name: cratedb
description: Use when designing a cratedeck screen or gateway question from CrateDB's system tables (sys.*, information_schema), choosing the SQL behind it, the privileges it needs, how it behaves across CrateDB versions and cluster sizes, or checking it against the development cluster.
---

# CrateDB

cratedeck shows what CrateDB's own tables say. A screen starts from the
question it answers, then the system table that answers it. Built from
scratch (`AGENTS.md`, rule 8): the facts come from CrateDB's documentation
and from querying the tables, never from another admin UI's code.

## Where the facts come from

1. The reference for the version at hand:
   `https://cratedb.com/docs/crate/reference/en/<version>/`, "Admin" and
   "Interfaces" for system tables, privileges and the HTTP endpoint.
2. The tables themselves, on the development cluster:

   ```sql
   SELECT column_name, data_type FROM information_schema.columns
   WHERE table_schema = 'sys' AND table_name = 'shards'
   ORDER BY ordinal_position
   ```

When the two disagree, the cluster wins, and the version goes into the
screen's notes.

## The tables

Checked against CrateDB 6.5.

| Question | Table | Notes |
| --- | --- | --- |
| the cluster's name, master, settings | `sys.cluster` | one row |
| overall health | `sys.cluster_health` | one row: `health`, `missing_shards`, `underreplicated_shards`, `pending_tasks` |
| health per table or partition | `sys.health` | `table_schema`, `table_name`, `partition_ident`, `health`; no row means nothing to report |
| nodes: version, heap, disk, load | `sys.nodes` | `version['number']`, `heap`, `fs`, `load`, `os`, `roles`, `is_master` |
| shards and where they are | `sys.shards` | **`schema_name`**, not `table_schema`; `primary`, `state`, `routing_state`, `num_docs`, `size`, `node['name']` |
| why a shard is not allocated | `sys.allocations` | `explanation`, `decisions` |
| schemas, tables, columns | `information_schema.tables`, `.columns` | `number_of_shards`; `number_of_replicas` is **text** (`'1'`, `'0-1'`); `partitioned_by` |
| partitions | `information_schema.table_partitions` | `values` is an object with the partition's column values: it cannot be sorted on |
| running and recent queries | `sys.jobs`, `sys.jobs_log` | `stmt`, `username`, `started`, `ended`, `error` |
| query statistics | `sys.jobs_metrics` | per classification and node |
| users, roles, privileges | `sys.users`, `sys.roles`, `sys.privileges` | never select `sys.users.password` |
| repositories and snapshots | `sys.repositories`, `sys.snapshots` | `state`, `failures`, `tables` |
| checks the cluster runs | `sys.checks`, `sys.node_checks` | `severity`, `passed`, `description` |
| open sessions | `sys.sessions` | `client_address`, `auth_user` |

The schema column is named differently across tables: `schema_name` in
`sys.shards`, `table_schema` in `sys.health`, `sys.allocations`,
`sys.segments` and `information_schema`. A join between them names both.

## Writing the query

- **Aggregate in CrateDB.** `sys.shards` has a row per shard copy: a
  cluster with thousands of partitions returns hundreds of thousands of
  rows. Group and sum in SQL; return one row per thing the screen shows.
- **Bound every list** with `LIMIT`, and show that there is more when there
  is. `sys.jobs_log` and `sys.operations_log` keep up to their configured
  size per node.
- **Values bound, identifiers quoted** (`gateway` skill). A statement the
  user writes in a console is sent as written; one the app builds is not.
- **Nested values** are read with subscripts (`version['number']`,
  `node['name']`), returned as plain columns, not whole objects the
  frontend then digs into.
- **Mind the cost.** A screen that refreshes runs its query every time:
  prefer `sys.cluster_health` to scanning `sys.health`, counts to rows.

## Privileges

A user without `DQL` on a system table gets an error, not an empty
result: the gateway returns it as `refused` with CrateDB's message, and the
screen shows it in place of that part. For every screen, write down which
tables it reads, so that the documentation can say what a read-only
cratedeck user needs. Never recommend a superuser where `DQL` on named
tables would do (`SECURITY.md`, rule 5).

## Versions

- `SELECT DISTINCT version['number'] FROM sys.nodes` gives the versions in
  the cluster; during a rolling upgrade there are two.
- When a column exists only in newer versions, ask `information_schema`
  whether it is there rather than comparing version numbers, and let the
  screen go without it.
- The range of CrateDB versions cratedeck supports is not decided yet. A
  screen notes the oldest version it was checked against.

## Checking against the development cluster

`make cluster` starts two nodes with synthetic data
([docs/dev-cluster.md](../../../docs/dev-cluster.md)): partitions,
replicas, objects, full-text, a view. Try a query there before writing
the gateway function:

```bash
curl -s -H 'Content-Type: application/json' \
  -d '{"stmt": "SELECT table_name, sum(num_docs) FROM sys.shards WHERE primary GROUP BY 1"}' \
  http://127.0.0.1:4200/_sql
```

A screenshot, an issue or a fixture uses this cluster's data only
(`AGENTS.md`, "Public repository"). A fixture copies the shape of a real
answer from this cluster, never one from a cluster anyone runs.
