# Running the app

**English** · [Português](app.pt-BR.md)

cratedeck is two parts: a React frontend (`web/`) and a small Python
gateway (`gateway/`) that serves it and talks to CrateDB. The browser only
ever talks to the gateway; the gateway only talks to the clusters listed in
its configuration. So nothing changes on the cluster: no CORS, no restart.

```
browser ──▶ gateway (127.0.0.1:8080) ──▶ CrateDB clusters in cratedeck.toml
             serves web/'s build
```

Today the app lists the configured clusters with each one's name and
CrateDB version: the architecture working end to end, before the first
feature.

## Requirements

- [`uv`](https://docs.astral.sh/uv/). It fetches the Python version in
  `gateway/.python-version` (3.15) by itself.
- Node at the version in `web/.node-version`. pnpm runs at the version the
  `Makefile` pins, through `npm exec`; nothing is installed globally.
- A cluster to talk to: `make cluster` starts the development one
  ([dev-cluster.md](dev-cluster.md)).

## Usage

```bash
make install    # the gateway's and the frontend's dependencies, from their lockfiles
make cluster    # the development cluster, if it is not running yet
make run        # build the frontend and serve it on http://127.0.0.1:8080
```

While working on the frontend, use two terminals, then open
<http://127.0.0.1:5173>. Vite reloads on every change and forwards `/api`
to the gateway:

```bash
make dev-gateway
make dev-web
```

## Configuration

The gateway reads its clusters from a TOML file, passed with `--config` or
in `CRATEDECK_CONFIG`. `make run` uses `gateway/cratedeck.dev.toml`, which
points at the development cluster:

```toml
[[clusters]]
id = "dev"                      # lowercase letters, digits, dashes
label = "Development cluster"   # what the screen shows
url = "http://127.0.0.1:4200"   # http(s), host and port only
```

The gateway refuses a file it cannot use, and says why: an unknown key, a
duplicated id, or a URL that is not plain `http(s)://host:port`. A URL with
credentials in it is refused too. Authentication against a cluster arrives
with its own issue.

The gateway listens on `127.0.0.1:8080`, this machine only. Change it with
`--host` and `--port` on `python -m cratedeck_gateway`.

## Security

- Every response carries a Content-Security-Policy that allows this origin
  only, and refuses to be framed.
- The API never returns a cluster's address. If a cluster cannot be
  reached, the reason goes to the gateway's log, not to the browser.
- CrateDB's error messages are shown as text, never as HTML.
- The gateway does not follow a redirect from a cluster: a node that
  answers with one is treated as unreachable, so a cluster cannot send the
  gateway to another host.
- The gateway has no login of its own yet. Anyone who can reach its port
  can use it, so keep the default `127.0.0.1`; if it must be reachable from
  elsewhere, put it behind a reverse proxy that authenticates and serves
  HTTPS (and sends `Strict-Transport-Security`).

The rules behind these are in [SECURITY.md](../SECURITY.md), "Design rules
for the app".
