from app.main import app


def test_stock_analysis_routes_are_not_registered():
    stock_paths = sorted(
        route.path for route in app.routes if route.path.startswith("/api/stocks")
    )

    assert stock_paths == []


def test_legacy_external_write_routes_are_not_registered():
    paths = {route.path for route in app.routes}

    assert "/api/publish/publish" not in paths
    assert not any(path.startswith("/api/social-pipeline") for path in paths)
    assert not any(path.startswith("/api/publish-queue") for path in paths)
    assert not any(path.startswith("/api/commercial-growth") for path in paths)
    assert not any(path.startswith("/api/charts") for path in paths)
    assert not any(path.startswith("/api/creator") for path in paths)
    assert not any(path.startswith("/api/templates") for path in paths)
