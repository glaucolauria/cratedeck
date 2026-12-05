"""The gateway's API, headers and static files, with a fake cluster behind it."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cratedeck_gateway import cratedb
from cratedeck_gateway.app import SECURITY_HEADERS, create_app
from cratedeck_gateway.config import Cluster

CLUSTERS = (
    Cluster("dev", "Development", "http://127.0.0.1:4200"),
    Cluster("other", "Other", "http://10.0.0.7:4200"),
)


def answering(url: str) -> cratedb.ClusterInfo:
    if url.endswith("10.0.0.7:4200"):
        raise cratedb.Unreachable("Server not available: http://10.0.0.7:4200")
    return cratedb.ClusterInfo("cratedeck-dev", ("6.5.1",))


def client(static_dir: Path | None = None) -> TestClient:
    return TestClient(create_app(CLUSTERS, static_dir=static_dir, info=answering))


def test_the_clusters_are_listed_without_their_addresses() -> None:
    response = client().get("/api/clusters")
    assert response.status_code == 200
    assert response.json() == [
        {"id": "dev", "label": "Development"},
        {"id": "other", "label": "Other"},
    ]
    assert "4200" not in response.text


def test_a_clusters_name_and_version_are_returned() -> None:
    response = client().get("/api/clusters/dev")
    assert response.status_code == 200
    assert response.json() == {
        "id": "dev",
        "label": "Development",
        "name": "cratedeck-dev",
        "versions": ["6.5.1"],
    }


def test_an_unknown_cluster_is_not_found() -> None:
    response = client().get("/api/clusters/nope")
    assert response.status_code == 404
    assert response.json()["error"] == "unknown_cluster"


def test_an_unreachable_cluster_does_not_leak_its_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    response = client().get("/api/clusters/other")
    assert response.status_code == 502
    assert response.json() == {
        "error": "unreachable",
        "message": "No node of the cluster answered.",
    }
    assert "10.0.0.7" in caplog.text


def test_a_refusal_carries_cratedbs_message_as_data() -> None:
    message = "<img src=x onerror=alert(1)> MissingPrivilegeException"

    def refusing(url: str) -> cratedb.ClusterInfo:
        raise cratedb.Refused(message)

    response = TestClient(create_app(CLUSTERS, None, refusing)).get("/api/clusters/dev")
    assert response.status_code == 502
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"error": "refused", "message": message}


@pytest.mark.parametrize("path", ["/api/clusters", "/api/clusters/dev", "/api/nothing", "/"])
def test_every_response_carries_the_security_headers(path: str) -> None:
    response = client().get(path)
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value, name
    assert "server" not in response.headers


def test_api_responses_are_not_cached() -> None:
    assert client().get("/api/clusters").headers["cache-control"] == "no-store"


def test_the_csp_allows_nothing_but_this_origin() -> None:
    # Pinned whole: loosening any directive is a change this test makes you
    # read again (SECURITY.md, rule 1).
    directives = SECURITY_HEADERS["Content-Security-Policy"].split("; ")
    assert directives == [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "font-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]


def test_an_unexpected_failure_is_a_json_500_with_the_headers(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def failing(url: str) -> cratedb.ClusterInfo:
        raise RuntimeError("bug at http://127.0.0.1:4200")

    app = create_app(CLUSTERS, None, failing)
    response = TestClient(app, raise_server_exceptions=False).get("/api/clusters/dev")
    assert response.status_code == 500
    assert response.json() == {
        "error": "internal",
        "message": "The gateway failed; its log says why.",
    }
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value, name
    assert response.headers["cache-control"] == "no-store"
    assert "bug at" in caplog.text


def test_the_api_answers_only_get_and_still_sends_the_headers() -> None:
    response = client().post("/api/clusters")
    assert response.status_code == 405
    assert response.headers["X-Frame-Options"] == "DENY"


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_fastapis_docs_pages_are_off(path: str) -> None:
    # They load scripts from a CDN (SECURITY.md, rule 1).
    assert client().get(path).status_code == 404


def test_an_unknown_api_path_is_a_json_404_even_with_the_app_built(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>cratedeck</title>")
    response = client(tmp_path).get("/api/nothing")
    assert response.status_code == 404
    assert response.json()["error"] == "not_found"


def test_the_frontends_build_is_served_when_present(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>cratedeck</title>")
    response = client(tmp_path).get("/")
    assert response.status_code == 200
    assert "<title>cratedeck</title>" in response.text


def test_without_a_build_only_the_api_is_served(tmp_path: Path) -> None:
    assert client(tmp_path).get("/").status_code == 404
    assert client(tmp_path).get("/api/clusters").status_code == 200


def built(tmp_path: Path) -> Path:
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<!doctype html><title>cratedeck</title>")
    (static / "assets" / "app.js").write_text("export {}")
    (tmp_path / "secret.toml").write_text("not served")
    return static


def test_an_asset_is_served_as_javascript_with_the_headers(tmp_path: Path) -> None:
    response = client(built(tmp_path)).get("/assets/app.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "cache-control" not in response.headers


@pytest.mark.parametrize(
    "path", ["/../secret.toml", "/%2e%2e/secret.toml", "/assets/%2e%2e/%2e%2e/secret.toml"]
)
def test_a_path_out_of_the_build_is_not_served(tmp_path: Path, path: str) -> None:
    response = client(built(tmp_path)).get(path)
    assert response.status_code == 404
    assert "not served" not in response.text


def test_an_unknown_page_is_a_404_not_the_app(tmp_path: Path) -> None:
    # No client-side routes yet: the build is served at / only.
    assert client(built(tmp_path)).get("/clusters/dev").status_code == 404
