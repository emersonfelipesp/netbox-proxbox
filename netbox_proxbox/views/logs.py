"""Backend logs page view for viewing proxbox-api log buffer."""

from __future__ import annotations

from pathlib import PurePosixPath
from collections.abc import Iterator
from typing import TYPE_CHECKING

from django.http import HttpRequest, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views import View

from netbox_proxbox.models import FastAPIEndpoint, ProxboxPluginSettings
from netbox_proxbox.views.proxbox_access import (
    permission_change_proxbox_plugin_settings,
    permission_view_fastapi_endpoint,
)
from utilities.views import (
    ContentTypePermissionRequiredMixin,
    TokenConditionalLoginRequiredMixin,
)

if TYPE_CHECKING:
    from netbox_proxbox.services.backend_proxy import BackendRequestContext

DEFAULT_BACKEND_LOG_FILE_PATH = "/var/log/proxbox.log"
_LOG_QUERY_FIELDS = frozenset(
    {
        "errors_only",
        "level",
        "limit",
        "newer_than_id",
        "offset",
        "older_than_id",
        "operation_id",
        "since",
    }
)
_STREAM_QUERY_FIELDS = frozenset(
    {"errors_only", "level", "newer_than_id", "operation_id"}
)


def _visible_logs_endpoint(request: HttpRequest) -> FastAPIEndpoint | None:
    """Return the first enabled backend endpoint visible to this actor."""
    return (
        FastAPIEndpoint.objects.restrict(request.user, "view")
        .filter(enabled=True)
        .first()
    )


def _forwarded_log_query(
    request: HttpRequest, allowed_fields: frozenset[str]
) -> dict[str, str]:
    """Copy only documented, bounded log-filter values to proxbox-api."""
    return {
        name: str(request.GET.get(name))[:512]
        for name in allowed_fields
        if request.GET.get(name) not in (None, "")
    }


def _backend_context(endpoint_id: int) -> BackendRequestContext | None:
    """Resolve server-side backend URL, TLS, and credential state."""
    from netbox_proxbox.services.backend_proxy import (  # noqa: PLC0415
        get_fastapi_request_context,
    )

    return get_fastapi_request_context(endpoint_id=endpoint_id)


def _backend_logs_json(
    context: BackendRequestContext, query: dict[str, str], endpoint_id: int
) -> tuple[dict[str, object], int]:
    """Fetch the bounded backend log page without exposing transport metadata."""
    from netbox_proxbox.services.backend_proxy import request_backend_json  # noqa: PLC0415

    return request_backend_json(
        context,
        "admin/logs",
        query_params=query,
        timeout=(5, 30),
        endpoint_id=endpoint_id,
    )


def _backend_logs_stream(
    context: BackendRequestContext, query: dict[str, str]
) -> Iterator[str]:
    """Return the backend SSE generator, which closes upstream on disconnect."""
    from netbox_proxbox.services.backend_proxy import (  # noqa: PLC0415
        iter_backend_sse_lines,
    )

    return iter_backend_sse_lines(context, "admin/logs/stream", query)


def _validate_backend_log_file_path(
    raw_value: str | None,
) -> tuple[str | None, str | None]:
    """Return normalized log file path or validation error message."""
    path = (raw_value or "").strip()
    if not path:
        return None, "Backend log file path is required."
    if not PurePosixPath(path).is_absolute():
        return (
            None,
            "Backend log file path must be absolute (for example /var/log/proxbox.log).",
        )
    if path.endswith("/"):
        return (
            None,
            "Backend log file path must include a filename, not only a directory.",
        )
    return path, None


class _BackendLogsPermissionMixin(ContentTypePermissionRequiredMixin):
    """Require the plugin administration permission for backend log access.

    The relays call administrative proxbox-api routes with the server-held
    backend key, so read access to a backend endpoint record is not sufficient.
    """

    def get_required_permission(self) -> str:
        return permission_change_proxbox_plugin_settings()


class BackendLogsView(
    TokenConditionalLoginRequiredMixin, _BackendLogsPermissionMixin, View
):
    """Display backend logs from the proxbox-api log buffer."""

    template_name = "netbox_proxbox/logs.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        """Render the logs page with same-origin plugin relay URLs."""
        settings_obj = ProxboxPluginSettings.get_solo()

        return render(
            request,
            self.template_name,
            {
                "logs_api_url": reverse("plugins:netbox_proxbox:backend_logs_data"),
                "sse_stream_url": reverse("plugins:netbox_proxbox:backend_logs_stream"),
                "backend_log_file_path": settings_obj.backend_log_file_path
                or DEFAULT_BACKEND_LOG_FILE_PATH,
                "save_log_path_api_url": reverse(
                    "plugins:netbox_proxbox:backend_logs_path_update"
                ),
            },
        )


class BackendLogsDataView(
    TokenConditionalLoginRequiredMixin, _BackendLogsPermissionMixin, View
):
    """Relay bounded JSON log queries through server-held backend credentials."""

    def get(self, request: HttpRequest) -> JsonResponse:
        endpoint = _visible_logs_endpoint(request)
        if endpoint is None:
            return JsonResponse({"detail": "No visible backend endpoint."}, status=404)
        context = _backend_context(endpoint.pk)
        if context is None:
            return JsonResponse({"detail": "Backend is unavailable."}, status=503)
        envelope, status = _backend_logs_json(
            context, _forwarded_log_query(request, _LOG_QUERY_FIELDS), endpoint.pk
        )
        body = envelope.get("response")
        if envelope.get("ok") is True and isinstance(body, dict):
            return JsonResponse(body)
        return JsonResponse(
            {"detail": str(envelope.get("detail") or "Backend log request failed.")},
            status=status,
        )


class BackendLogsStreamView(
    TokenConditionalLoginRequiredMixin, _BackendLogsPermissionMixin, View
):
    """Relay backend SSE while keeping the backend URL and key server-side."""

    def get(self, request: HttpRequest) -> HttpResponse:
        endpoint = _visible_logs_endpoint(request)
        if endpoint is None:
            return JsonResponse({"detail": "No visible backend endpoint."}, status=404)
        context = _backend_context(endpoint.pk)
        if context is None:
            return JsonResponse({"detail": "Backend is unavailable."}, status=503)
        response = StreamingHttpResponse(
            _backend_logs_stream(
                context, _forwarded_log_query(request, _STREAM_QUERY_FIELDS)
            ),
            content_type="text/event-stream",
        )
        response["Cache-Control"] = "no-cache, no-transform"
        response["X-Accel-Buffering"] = "no"
        return response


class BackendLogPathUpdateView(
    TokenConditionalLoginRequiredMixin,
    ContentTypePermissionRequiredMixin,
    View,
):
    """Persist backend log file destination for proxbox-api."""

    http_method_names = ["post"]

    def get_required_permission(self) -> str:
        """Require Proxbox plugin settings change permission."""
        return permission_change_proxbox_plugin_settings()

    def post(self, request: HttpRequest) -> JsonResponse:
        """Validate and persist a new backend log file path."""
        cleaned_path, error = _validate_backend_log_file_path(
            request.POST.get("backend_log_file_path")
        )
        if error is not None or cleaned_path is None:
            return JsonResponse({"ok": False, "error": error}, status=400)

        settings_obj = ProxboxPluginSettings.get_solo()
        settings_obj.backend_log_file_path = cleaned_path
        settings_obj.save(update_fields=["backend_log_file_path"])
        return JsonResponse(
            {
                "ok": True,
                "backend_log_file_path": cleaned_path,
                "message": "Saved. Changes apply after proxbox-api restart.",
            }
        )
