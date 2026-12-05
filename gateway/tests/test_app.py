"""The gateway's API, headers and static files, with a fake cluster behind it."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cratedeck_gateway import cratedb
from cratedeck_gateway.__main__ import main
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
    csp = SECURITY_HEADERS["Content-Security-Policy"]
    assert "http" not in csp
    assert "unsafe" not in csp
    assert "frame-ancestors 'none'" in csp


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


def test_main_refuses_an_unusable_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "cratedeck.toml"
    path.write_text('[[clusters]]\nid = "dev"\nlabel = "x"\nurl = "http://a:b@host:4200"\n')
    assert main(["--config", str(path)]) == 2
    assert "credentials" in capsys.readouterr().err
