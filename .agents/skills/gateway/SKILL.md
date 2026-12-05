---
name: gateway
description: Use when writing or changing cratedeck's Python gateway (gateway/): a new API endpoint, a question asked of CrateDB, the cluster configuration, error handling, security headers, or the gateway's tests. FastAPI and the official crate client, Python 3.15, uv.
---

# Gateway

The gateway is the only thing the browser talks to, and the only thing
that talks to CrateDB (`SECURITY.md`, "Design rules for the app"). It
serves the frontend's build and a small JSON API under `/api`. Python
3.15, FastAPI, the official `crate` client; dependencies in
`gateway/uv.lock`.

## Layout

| File | Holds |
| --- | --- |
| `src/cratedeck_gateway/config.py` | the TOML configuration: `[[clusters]]` with `id`, `label`, `url`; validation |
| `src/cratedeck_gateway/cratedb.py` | every question asked of CrateDB, one function each, and the errors `Unreachable` and `Refused` |
| `src/cratedeck_gateway/app.py` | `create_app()`: the routes, the security headers, the static files |
| `src/cratedeck_gateway/__main__.py` | the command line: `--config`, `--host`, `--port` |
| `tests/` | one test module per source module |
| `cratedeck.dev.toml` | the development cluster (`make cluster`) |

## Clusters

- The browser names a cluster by its `id`; the gateway looks it up in the
  configuration. An endpoint never accepts an address, a host or a URL
  from a request: that would let any page make the gateway reach any host
  (SSRF).
- `config.py` refuses what it cannot use, with the reason and the place:
  unknown keys, a duplicated id, a URL that is not `http(s)://host:port`,
  a URL with credentials. A new setting is a new known key, validated, with
  a test that refuses its bad values.
- The API never returns a cluster's `url`.

## Asking CrateDB

Every question is a function in `cratedb.py`: it takes the cluster's URL
and a `connect` it can be given in tests (by default `open_connection`),
opens a connection, closes it in `finally`, maps the client's errors, and
returns a frozen dataclass, never the client's rows. `cluster_info` is the
model; a new question follows it:

```python
def tables(url: str, schema: str, connect: Callable[..., Any] = open_connection) -> tuple[Table, ...]:
    try:
        connection = connect(url, timeout=DEFAULT_TIMEOUT)
        try:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT table_name, number_of_shards FROM information_schema.tables "
                "WHERE table_schema = ? ORDER BY table_name LIMIT 1000",
                (schema,),
            )
            rows = cursor.fetchall()
        finally:
            connection.close()
    except exceptions.ConnectionError as error:
        raise Unreachable(str(error)) from error
    except exceptions.Error as error:
        if isinstance(error.__cause__, RedirectRefused):
            raise Unreachable(str(error.__cause__)) from error
        raise Refused(getattr(error, "message", None) or NO_MESSAGE) from error
    return tuple(Table(name, shards) for name, shards in rows)
```

When a second question lands, move the mapping into one helper instead of
copying it.

- **Values are bound** with `?` and a parameter tuple. Never format a
  value into the statement, even one that looks safe.
- **Identifiers are quoted.** A statement that needs a schema, table,
  column or user name the app read (`SHOW CREATE TABLE`, `REFRESH TABLE`,
  `GRANT`) quotes it: `'"' + name.replace('"', '""') + '"'`, and
  `schema.table` as two quoted parts. Add the helper to `cratedb.py`, with
  its tests (a quote inside the name, a dot inside the name), the first
  time it is needed.
- **Errors:** `crate.client.exceptions.ConnectionError` becomes
  `Unreachable`; any other `crate.client.exceptions.Error` becomes
  `Refused`, carrying CrateDB's `message` only: `str()` of the error holds
  the server's trace, and is never sent. Catch nothing broader.
- **No redirects.** The client follows a 3xx to whatever host `Location`
  names, credentials included. `open_connection` uses
  `ConfiguredHostOnly`, which refuses it; a refused redirect is
  `Unreachable`. Never connect through `crate_connect(url)` directly.
- **An empty answer** (no row where one is expected) is a `Refused` with
  a sentence, not an `IndexError`.
- **Bounded:** a question that can return many rows has a `LIMIT` or
  aggregates in SQL; the gateway does not page through a table in Python.
- Which system tables to read, and their quirks: the `cratedb` skill.

## Endpoints

- Routes live under `/api/`, inside `create_app()`, as plain `def`: the
  `crate` client blocks, and FastAPI runs a `def` route in its threadpool.
- The response is a Pydantic model (`response_model=`). An error is
  `error(status, code, message)`: `{"error": "<code>", "message": "<text
  the screen may show>"}`.

| Case | Status | `error` |
| --- | --- | --- |
| unknown cluster id | 404 | `unknown_cluster` |
| no node answered | 502 | `unreachable`; the reason goes to the log, not the response (it names the address) |
| CrateDB answered with an error | 502 | `refused`; the message is CrateDB's |
| unknown `/api/` path | 404 | `not_found` |
| anything unexpected | 500 | `internal`; the traceback goes to the log |

- Every response gets `SECURITY_HEADERS`, a 500 included (the middleware
  answers it, since Starlette's own 500 bypasses it); `/api/` responses also get
  `Cache-Control: no-store`. The CSP allows this origin only: no change
  that needs another origin, an inline script or an inline style.
- FastAPI's `/docs`, `/redoc` and `/openapi.json` stay off: they load
  scripts from a CDN.

## Credentials

Not implemented yet: authenticating against a cluster is an issue of its
own. Until then the configuration refuses a `password` key and a URL with
credentials. When it lands, the rules in `SECURITY.md` hold: never logged,
never in a URL, never written where the user did not choose, never sent
anywhere but that cluster.

## Tests

- `create_app(clusters, static_dir, info)` and every function in
  `cratedb.py` take their collaborators as arguments. Tests pass fakes;
  no test reaches a real cluster or the network.
- The fakes raise the client's real exceptions
  (`crate.client.exceptions.ConnectionError`, `ProgrammingError`), so the
  mapping to `Unreachable` and `Refused` is what is tested.
- Every endpoint has its success test and each row of the error table
  above. A message from CrateDB that looks like HTML is returned as JSON
  data (`test_a_refusal_carries_cratedbs_message_as_data`).
- `ruff` (with the security rules, `S`) and `mypy --strict` hold the
  tests too. A suppression is the last resort (`quality-gate`).

## Commands

```bash
make dev-gateway                          # the gateway on 127.0.0.1:8080, against make cluster
uv --directory gateway run --locked pytest
uv --directory gateway add <package>==<version>   # then: make install, make audit
```

A new dependency is a version at least seven days old (`exclude-newer` in
`pyproject.toml` enforces it), and needs a security note and a `cybersec`
review (`AGENTS.md`, "Working here").
