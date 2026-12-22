"""前端同源托管测试：dist 存在时返回页面、SPA 回退、/api 未知路径 404、无 dist 时回退 /docs。"""
from __future__ import annotations

from contextlib import contextmanager

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.service import JobService


@contextmanager
def _client(tmp_path, **kw):
    svc = JobService(tmp_path / "tripick.db", graph_builder=lambda: object())
    try:
        with TestClient(create_app(service=svc, **kw)) as client:
            yield client
    finally:
        svc.close()


def _fake_dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=\"app\">TRIPICK_INDEX</div>", encoding="utf-8")
    (dist / "assets" / "app-abc123.js").write_text("console.log('tripick')", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg xmlns=\"http://www.w3.org/2000/svg\"/>", encoding="utf-8")
    return dist


def test_spa_serves_index_static_and_share_route(tmp_path):
    dist = _fake_dist(tmp_path)
    with _client(tmp_path, frontend_dist=dist) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "TRIPICK_INDEX" in root.text
        assert root.headers["cache-control"] == "no-cache"

        # 前端路由（分享页 /s/{threadId}）直达或刷新都回退到 index.html
        share = client.get("/s/thread-123")
        assert share.status_code == 200
        assert "TRIPICK_INDEX" in share.text

        asset = client.get("/assets/app-abc123.js")
        assert asset.status_code == 200
        assert "tripick" in asset.text
        assert "immutable" in asset.headers["cache-control"]

        icon = client.get("/favicon.svg")
        assert icon.status_code == 200
        assert icon.headers["content-type"].startswith("image/svg")

        # API、健康检查与接口文档不受前端托管影响
        assert client.get("/healthz").status_code == 200
        assert client.get("/docs").status_code == 200
        nope = client.get("/api/not-exist")
        assert nope.status_code == 404
        assert nope.json()["detail"]["code"] == "not_found"


def test_spa_fallback_does_not_escape_dist(tmp_path):
    dist = _fake_dist(tmp_path)
    (tmp_path / "secret.txt").write_text("TOP_SECRET_VALUE", encoding="utf-8")
    with _client(tmp_path, frontend_dist=dist) as client:
        resp = client.get("/..%2Fsecret.txt")
        assert resp.status_code == 200
        assert "TOP_SECRET_VALUE" not in resp.text
        assert "TRIPICK_INDEX" in resp.text


def test_without_built_frontend_root_redirects_to_docs(tmp_path):
    with _client(tmp_path, frontend_dist=tmp_path / "missing") as client:
        resp = client.get("/", follow_redirects=False)
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "/docs"
        assert client.get("/api/not-exist").status_code == 404
