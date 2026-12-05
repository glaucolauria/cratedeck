"""The gateway: the app's API, the frontend's build, and the security headers.

The browser talks to this origin only; this process talks only to the
clusters in its configuration (SECURITY.md, "Design rules for the app").
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import cratedb
from .config import Cluster

log = logging.getLogger("cratedeck.gateway")

STATIC = Path(__file__).parent / "static"

# Everything the app needs comes from its own origin: no CDN, no font, no
# frame (SECURITY.md, rule 1). Vite's build has no inline script or style.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
}

Info = Callable[[str], cratedb.ClusterInfo]


class ClusterOut(BaseModel):
    id: str
    label: str


class ClusterInfoOut(BaseModel):
    id: str
    label: str
    name: str
    versions: list[str]


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code, "message": message})


def create_app(
    clusters: tuple[Cluster, ...],
    static_dir: Path | None = STATIC,
    info: Info = cratedb.cluster_info,
) -> FastAPI:
    # No /docs, /redoc or /openapi.json: FastAPI's docs pages load their
    # scripts from a CDN.
    app = FastAPI(title="cratedeck gateway", docs_url=None, redoc_url=None, openapi_url=None)
    by_id = {cluster.id: cluster for cluster in clusters}

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            response = await call_next(request)
        except Exception:
            # Starlette answers an unhandled error outside this middleware,
            # without these headers: answer it here instead, and say nothing
            # about it beyond the log.
            log.exception("unhandled error on %s %s", request.method, request.url.path)
            response = error(500, "internal", "The gateway failed; its log says why.")
        response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/clusters")
    def list_clusters() -> list[ClusterOut]:
        return [ClusterOut(id=c.id, label=c.label) for c in clusters]

    @app.get("/api/clusters/{cluster_id}", response_model=ClusterInfoOut)
    def get_cluster(cluster_id: str) -> ClusterInfoOut | JSONResponse:
        cluster = by_id.get(cluster_id)
        if cluster is None:
            return error(404, "unknown_cluster", "No cluster with this id is configured.")
        try:
            found = info(cluster.url)
        except cratedb.Unreachable as unreachable:
            # The reason names the cluster's address: logged here, not sent.
            log.warning("cluster %s unreachable: %s", cluster.id, unreachable)
            return error(502, "unreachable", "No node of the cluster answered.")
        except cratedb.Refused as refused:
            # CrateDB's own message, set by cratedb.py: never str() of an
            # exception, which can carry a trace.
            return error(502, "refused", refused.message)
        return ClusterInfoOut(
            id=cluster.id, label=cluster.label, name=found.name, versions=list(found.versions)
        )

    @app.get("/api/{rest:path}", include_in_schema=False)
    def unknown_api(rest: str) -> JSONResponse:
        return error(404, "not_found", "No such API endpoint.")

    if static_dir is not None and (static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="app")

    return app
