"""Tests for test_backend_logs_view."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from .conftest import load_plugin_module

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_backend_logs_view_exposes_only_same_origin_plugin_urls(monkeypatch):
    proxbox_settings = SimpleNamespace(
        backend_log_file_path="/custom/proxbox.log",
        save=lambda **kwargs: None,
    )
    module = load_plugin_module(
        "netbox_proxbox.views.logs",
        monkeypatch=monkeypatch,
        proxbox_settings=proxbox_settings,
    )

    request = SimpleNamespace(
        method="GET",
        user=SimpleNamespace(is_authenticated=True),
    )
    response = module.BackendLogsView().get(request)
    context = response["context"]

    assert response["template"] == "netbox_proxbox/logs.html"
    assert context["logs_api_url"] == "/dummy/"
    assert context["sse_stream_url"] == "/dummy/"
    assert "fastapi_url" not in context
    assert "fastapi_websocket_url" not in context
    assert context["backend_log_file_path"] == "/custom/proxbox.log"
    assert context["save_log_path_api_url"] == "/dummy/"


def test_backend_logs_data_view_relays_allowlisted_query_server_side(monkeypatch):
    module = load_plugin_module("netbox_proxbox.views.logs", monkeypatch=monkeypatch)
    endpoint = SimpleNamespace(pk=17)
    context = SimpleNamespace(headers={"Authorization": "secret"})
    captured = {}
    monkeypatch.setattr(module, "_visible_logs_endpoint", lambda _request: endpoint)
    monkeypatch.setattr(module, "_backend_context", lambda endpoint_id: context)

    def _relay(relay_context, query, endpoint_id):
        captured.update(context=relay_context, query=query, endpoint_id=endpoint_id)
        return {"ok": True, "response": {"logs": [], "total": 0}}, 200

    monkeypatch.setattr(module, "_backend_logs_json", _relay)
    request = SimpleNamespace(
        user=SimpleNamespace(is_authenticated=True),
        GET={"level": "ERROR", "limit": "20", "backend_url": "forbidden"},
    )

    response = module.BackendLogsDataView().get(request)

    assert response.status_code == 200
    assert response.payload == {"logs": [], "total": 0}
    assert captured == {
        "context": context,
        "query": {"level": "ERROR", "limit": "20"},
        "endpoint_id": 17,
    }


def test_backend_logs_stream_closes_the_upstream_generator_on_disconnect(monkeypatch):
    module = load_plugin_module("netbox_proxbox.views.logs", monkeypatch=monkeypatch)
    endpoint = SimpleNamespace(pk=17)
    closed = []

    def _stream(_context, _query):
        try:
            yield "event: log\n"
        finally:
            closed.append(True)

    monkeypatch.setattr(module, "_visible_logs_endpoint", lambda _request: endpoint)
    monkeypatch.setattr(module, "_backend_context", lambda _endpoint_id: object())
    monkeypatch.setattr(module, "_backend_logs_stream", _stream)
    request = SimpleNamespace(user=object(), GET={})

    response = module.BackendLogsStreamView().get(request)
    stream = response.streaming_content
    assert next(stream) == "event: log\n"
    stream.close()

    assert closed == [True]
    assert response.content_type == "text/event-stream"
    assert response["Cache-Control"] == "no-cache, no-transform"


def test_backend_log_views_require_the_plugin_administration_permission(monkeypatch):
    module = load_plugin_module("netbox_proxbox.views.logs", monkeypatch=monkeypatch)

    required = module.permission_change_proxbox_plugin_settings()
    assert required != module.permission_view_fastapi_endpoint()
    assert "change" in required

    assert module.BackendLogsView().get_required_permission() == (
        module.permission_change_proxbox_plugin_settings()
    )
    assert module.BackendLogsDataView().get_required_permission() == (
        module.permission_change_proxbox_plugin_settings()
    )
    assert module.BackendLogsStreamView().get_required_permission() == (
        module.permission_change_proxbox_plugin_settings()
    )


def test_backend_logs_browser_code_has_no_backend_url_or_html_sink():
    script = (REPO_ROOT / "netbox_proxbox/static/netbox_proxbox/js/logs.js").read_text(
        encoding="utf-8"
    )
    template = (
        REPO_ROOT / "netbox_proxbox/templates/netbox_proxbox/logs.html"
    ).read_text(encoding="utf-8")

    assert "innerHTML" not in script
    assert "fastapiUrl" not in script
    assert "fastapi_url" not in template


def test_backend_log_path_update_view_persists_valid_absolute_path(monkeypatch):
    saved = {"update_fields": None}

    def _save(**kwargs):
        saved["update_fields"] = kwargs.get("update_fields")

    proxbox_settings = SimpleNamespace(
        backend_log_file_path="/var/log/proxbox.log",
        save=_save,
    )
    module = load_plugin_module(
        "netbox_proxbox.views.logs",
        monkeypatch=monkeypatch,
        proxbox_settings=proxbox_settings,
    )

    request = SimpleNamespace(
        method="POST",
        POST={"backend_log_file_path": "/tmp/proxbox-custom.log"},
        user=SimpleNamespace(is_authenticated=True),
    )
    response = module.BackendLogPathUpdateView().post(request)

    assert response.status_code == 200
    assert response.payload["ok"] is True
    assert response.payload["backend_log_file_path"] == "/tmp/proxbox-custom.log"
    assert proxbox_settings.backend_log_file_path == "/tmp/proxbox-custom.log"
    assert saved["update_fields"] == ["backend_log_file_path"]


def test_backend_log_path_update_view_rejects_relative_path(monkeypatch):
    proxbox_settings = SimpleNamespace(
        backend_log_file_path="/var/log/proxbox.log",
        save=lambda **kwargs: None,
    )
    module = load_plugin_module(
        "netbox_proxbox.views.logs",
        monkeypatch=monkeypatch,
        proxbox_settings=proxbox_settings,
    )

    request = SimpleNamespace(
        method="POST",
        POST={"backend_log_file_path": "var/log/proxbox.log"},
        user=SimpleNamespace(is_authenticated=True),
    )
    response = module.BackendLogPathUpdateView().post(request)

    assert response.status_code == 400
    assert response.payload["ok"] is False
    assert "must be absolute" in response.payload["error"]
