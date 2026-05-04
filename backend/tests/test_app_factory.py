from pathlib import Path

from fastapi.testclient import TestClient

from flopsy.config import AppConfig
from flopsy.server import create_app


def test_create_app_registers_routes_without_lifespan(tmp_path: Path) -> None:
    app = create_app(AppConfig(base_dir=tmp_path), enable_lifespan=False)

    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0"}
    assert app.state.config.base_dir == tmp_path
    assert not hasattr(app.state, "services")


def test_runtime_routes_report_uninitialized_without_lifespan(tmp_path: Path) -> None:
    app = create_app(AppConfig(base_dir=tmp_path), enable_lifespan=False)

    with TestClient(app) as client:
        response = client.get("/api/hardware")

    assert response.status_code == 503
    assert response.json()["detail"] == "Backend services are not initialized"


def test_extracted_domain_routers_are_registered_without_lifespan(tmp_path: Path) -> None:
    app = create_app(AppConfig(base_dir=tmp_path), enable_lifespan=False)
    paths = {getattr(route, "path", "") for route in app.routes}

    assert "/api/queue/submit" in paths
    assert "/api/gallery" in paths
    assert "/api/upscale" in paths
    assert "/api/sources/discover" in paths
    assert "/api/library/variables" in paths
