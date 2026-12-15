"""Provide NetBox CRUD views for Proxmox endpoint records."""

from __future__ import annotations

from datetime import timedelta
import json
from typing import ClassVar

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q, QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.decorators.debug import sensitive_variables
from netbox.views import generic
import requests
from utilities.permissions import get_permission_for_model
from utilities.views import (
    ContentTypePermissionRequiredMixin,
    TokenConditionalLoginRequiredMixin,
    ViewTab,
    register_model_view,
)

from netbox.object_actions import (
    AddObject,
    BulkDelete,
    BulkExport,
    BulkImport,
    CloneObject,
    DeleteObject,
    EditObject,
    ObjectAction,
)
from netbox.views.generic.mixins import ActionsMixin

from netbox_proxbox.sensitive_data import require_sensitive_data_access
from netbox_proxbox.views.endpoints.sensitive_export import (
    CredentialSafeListMixin,
    SensitiveExportMixin,
)

from netbox_proxbox.filtersets import ProxmoxEndpointFilterSet
from netbox_proxbox.forms import (
    ProxmoxEndpointFilterForm,
    ProxmoxEndpointForm,
    ProxmoxEndpointImportForm,
    ProxmoxEndpointSSHSettingsForm,
    ProxmoxEndpointSettingsForm,
)
from netbox_proxbox.models import (
    NodeSSHCredential,
    ProxboxPluginSettings,
    ProxmoxEndpoint,
    ProxmoxNode,
    ProxmoxServiceCollection,
    ProxmoxServiceStatus,
)
from netbox_proxbox.models.ssh_credential import (
    AUTH_METHOD_KEY,
    AUTH_METHOD_PASSWORD,
    SSH_CRED_SOURCE_SERVICE,
)
from netbox_proxbox.services.backend_context import (
    _build_request_candidates,
    get_fastapi_endpoint_with_token,
)
from netbox_proxbox.services.endpoint_enabled import endpoint_is_enabled
from netbox_proxbox.schemas.backend_proxy import BackendRequestContext
from netbox_proxbox.tables import ProxmoxEndpointTable
from netbox_proxbox.utils import encryption as enc_helpers
from netbox_proxbox.views.proxbox_access import permission_open_ssh_terminal
from netbox_proxbox.views.confirmed_cleanup import (
    ConfirmedCleanupBulkDeleteMixin,
    ConfirmedCleanupDeleteMixin,
)
from netbox_proxbox.views.endpoints.proxmox_export import (
    _proxmox_export_fieldnames,
    _serialize_proxmox_endpoint,
)
from netbox_proxbox.views.endpoints.ssh_terminal_credential import (
    one_shot_payload,
    validate_terminal_credential,
)

__all__ = (
    "ProxmoxEndpointView",
    "ProxmoxEndpointOverwriteBehaviorView",
    "ProxmoxEndpointListView",
    "ProxmoxEndpointEditView",
    "ProxmoxEndpointSettingsView",
    "ProxmoxEndpointSSHSettingsView",
    "ProxmoxEndpointSSHTerminalView",
    "ProxmoxEndpointSSHTerminalSessionView",
    "ProxmoxEndpointServicesView",
    "ProxmoxEndpointSyncJobsTabView",
    "endpoint_sync_jobs_for",
    "ProxmoxEndpointBulkEnableAction",
    "ProxmoxEndpointBulkDisableAction",
    "ProxmoxEndpointBulkEnableView",
    "ProxmoxEndpointBulkDisableView",
    "ProxmoxEndpointDeleteView",
    "ProxmoxEndpointBulkDeleteView",
    "ProxmoxEndpointBulkImportView",
    "ProxmoxEndpointExportView",
)


class ProxmoxEndpointBulkEnableAction(ObjectAction):
    """List-view action for enabling selected Proxmox endpoints."""

    name = "bulk_enable"
    label = _("Enable Selected")
    multi = True
    permissions_required = {"change"}
    template_name = "netbox_proxbox/buttons/proxmox_endpoint_bulk_enable.html"


class ProxmoxEndpointBulkDisableAction(ObjectAction):
    """List-view action for disabling selected Proxmox endpoints."""

    name = "bulk_disable"
    label = _("Disable Selected")
    multi = True
    permissions_required = {"change"}
    template_name = "netbox_proxbox/buttons/proxmox_endpoint_bulk_disable.html"


def _build_overwrite_row_groups(
    instance: ProxmoxEndpoint,
) -> list[tuple[str, list[dict[str, object]]]]:
    """Group the resolved overwrite map by category for the Overwrite Behavior tab.

    Returns ``[(group_label, [{field, label, value, is_override}, …]), …]`` in the
    same category order the Settings edit tab uses (``OVERWRITE_FIELD_GROUPS``).
    ``value`` is the effective flag (per-field override → global fallback) and
    ``is_override`` marks fields set explicitly on this endpoint.
    """
    from netbox_proxbox.constants import OVERWRITE_FIELD_GROUPS

    effective = instance.effective_overwrites()
    return [
        (
            group_label,
            [
                {
                    "field": name,
                    "label": instance._meta.get_field(name).verbose_name,
                    "value": effective[name],
                    "is_override": getattr(instance, name) is not None,
                }
                for name in group_fields
            ],
        )
        for group_label, group_fields in OVERWRITE_FIELD_GROUPS
    ]


@register_model_view(ProxmoxEndpoint)
class ProxmoxEndpointView(generic.ObjectView):
    """
    Display a single Proxmox endpoint.
    """

    queryset = ProxmoxEndpoint.objects.select_related("ssh_service__ssh_credential")

    def get_extra_context(
        self, request: HttpRequest, instance: ProxmoxEndpoint
    ) -> dict[str, object]:
        """Expose visible SSH metadata and the authorized native-cluster link."""
        from virtualization.models import Cluster

        from netbox_proxbox.models import ProxmoxEndpointService, ServiceSSHCredential
        from netbox_proxbox.services.connection_authority import (
            connection_approval_context,
        )

        service_id = (
            instance.ssh_service_id
            if instance.ssh_credential_source == SSH_CRED_SOURCE_SERVICE
            else None
        )
        service = (
            ProxmoxEndpointService.objects.restrict(request.user, "view")
            .filter(pk=service_id)
            .first()
        )
        credential = (
            ServiceSSHCredential.objects.restrict(request.user, "view")
            .filter(service=service)
            .first()
            if service is not None
            else None
        )
        openbao_credential = None
        if credential is not None and credential.storage_backend == "openbao":
            reference = (
                credential.openbao_keypair_credential_uuid
                if credential.auth_method == AUTH_METHOD_KEY
                else credential.openbao_password_credential_uuid
            )
            openbao_credential = _visible_openbao_credential(request.user, reference)
        return {
            **connection_approval_context(instance),
            "service_ssh_credential": credential,
            "ssh_application_service": service,
            "openbao_ssh_credential": openbao_credential,
            "application_services": instance.application_services.restrict(
                request.user, "view"
            ).order_by("name"),
            "visible_netbox_cluster": Cluster.objects.restrict(request.user, "view")
            .filter(pk=instance.netbox_cluster_id)
            .first(),
        }


def _visible_openbao_credential(user: object, reference: object) -> object | None:
    """Resolve a provider link only when the companion and object are visible."""
    if reference is None:
        return None
    from django.apps import apps

    from netbox_proxbox.integrations.openbao import is_netbox_openbao_installed

    if not is_netbox_openbao_installed():
        return None
    try:
        model = apps.get_model("netbox_openbao", "Credential")
    except LookupError:
        return None
    return model.objects.restrict(user, "view").filter(uuid=reference).first()


@register_model_view(ProxmoxEndpoint, "list", path="", detail=False)
class ProxmoxEndpointListView(CredentialSafeListMixin, generic.ObjectListView):
    """
    Display a list of Proxmox endpoints.
    """

    queryset = ProxmoxEndpoint.objects.select_related("ssh_service__ssh_credential")
    table = ProxmoxEndpointTable
    filterset = ProxmoxEndpointFilterSet
    filterset_form = ProxmoxEndpointFilterForm
    template_name = "netbox_proxbox/proxmoxendpoint_list.html"
    actions = (
        AddObject,
        BulkImport,
        BulkExport,
        ProxmoxEndpointBulkEnableAction,
        ProxmoxEndpointBulkDisableAction,
        BulkDelete,
    )


class _ProxmoxEndpointBulkEnabledView(
    TokenConditionalLoginRequiredMixin,
    ContentTypePermissionRequiredMixin,
    View,
):
    """Set the enabled state for selected Proxmox endpoints without side effects."""

    enabled: ClassVar[bool]
    verb: ClassVar[str]
    http_method_names: ClassVar[list[str]] = ["post"]

    def get_required_permission(self) -> str:
        """Require change permission on Proxmox endpoints."""
        return get_permission_for_model(ProxmoxEndpoint, "change")

    def _selected_queryset(self, request: HttpRequest) -> QuerySet[ProxmoxEndpoint]:
        """Resolve selected rows using NetBox list-view bulk selection semantics."""
        queryset = ProxmoxEndpoint.objects.restrict(request.user, "change")

        if request.POST.get("_all"):
            return ProxmoxEndpointFilterSet(
                request.GET,
                queryset,
                request=request,
            ).qs

        selected_ids = request.POST.getlist("pk") or request.POST.getlist("pk[]")
        if not selected_ids:
            return queryset.none()
        return queryset.filter(pk__in=selected_ids)

    def _return_url(self, request: HttpRequest) -> str:
        """Redirect back to the originating list page after the bulk action."""
        return (
            request.POST.get("return_url")
            or request.META.get("HTTP_REFERER")
            or reverse("plugins:netbox_proxbox:proxmoxendpoint_list")
        )

    def post(self, request: HttpRequest) -> HttpResponseRedirect:
        """Bulk-update only the local enabled flag for selected endpoints."""
        selected_ids = request.POST.getlist("pk") or request.POST.getlist("pk[]")
        if not selected_ids and not request.POST.get("_all"):
            messages.error(
                request,
                _("Select at least one Proxmox endpoint to {verb}.").format(
                    verb=self.verb
                ),
            )
            return HttpResponseRedirect(self._return_url(request))

        queryset = self._selected_queryset(request)
        protected = Q(allow_packer_template_builds=True) | Q(
            packer_template_builds_backend_authorized=True
        )
        protected_count = queryset.filter(protected).count()
        # Bulk toggles intentionally remain local-only. An endpoint carrying an
        # external packer grant must use a normal save so the credential-free
        # backend policy update cannot be bypassed.
        queryset = queryset.filter(
            allow_packer_template_builds=False,
            packer_template_builds_backend_authorized=False,
        )
        matched_count = queryset.count()
        updated_count = queryset.exclude(enabled=self.enabled).update(
            enabled=self.enabled
        )

        if updated_count:
            messages.success(
                request,
                _("{count} Proxmox endpoint(s) {verb}.").format(
                    count=updated_count,
                    verb=_("enabled") if self.enabled else _("disabled"),
                ),
            )
        elif matched_count:
            messages.info(
                request,
                _("Selected Proxmox endpoint(s) were already {state}.").format(
                    state=_("enabled") if self.enabled else _("disabled")
                ),
            )
        else:
            messages.warning(
                request,
                _("No selected Proxmox endpoints were available to {verb}.").format(
                    verb=self.verb
                ),
            )

        if protected_count:
            messages.warning(
                request,
                _(
                    "{count} endpoint(s) with Packer template authorization were skipped; "
                    "edit and save them individually so backend policy stays synchronized."
                ).format(count=protected_count),
            )

        return HttpResponseRedirect(self._return_url(request))


@register_model_view(
    ProxmoxEndpoint,
    "bulk_enable",
    path="enable-selected",
    detail=False,
)
class ProxmoxEndpointBulkEnableView(_ProxmoxEndpointBulkEnabledView):
    """Enable selected Proxmox endpoint records."""

    enabled = True
    verb = "enable"


@register_model_view(
    ProxmoxEndpoint,
    "bulk_disable",
    path="disable-selected",
    detail=False,
)
class ProxmoxEndpointBulkDisableView(_ProxmoxEndpointBulkEnabledView):
    """Disable selected Proxmox endpoint records."""

    enabled = False
    verb = "disable"


@register_model_view(ProxmoxEndpoint, "bulk_import", path="import", detail=False)
class ProxmoxEndpointBulkImportView(generic.BulkImportView):
    """Bulk import Proxmox endpoints from structured data.

    An ``id`` column exported from another NetBox instance is silently discarded —
    rows are always treated as new creates with auto-assigned PKs.
    """

    queryset = ProxmoxEndpoint.objects.all()
    model_form = ProxmoxEndpointImportForm

    def create_and_update_objects(
        self, form: ProxmoxEndpointImportForm, request: HttpRequest
    ) -> list[object]:
        # Strip any exported 'id' column before NetBox processes the records.
        # create_and_update_objects() prefetches by id first, then _process_import_records()
        # looks up each id — both must not see it, so we remove it here.
        for record in form.cleaned_data.get("data", []):
            record.pop("id", None)
        return super().create_and_update_objects(form, request)


@register_model_view(ProxmoxEndpoint, "export", path="export", detail=False)
class ProxmoxEndpointExportView(SensitiveExportMixin, generic.ObjectListView):
    """Download filtered Proxmox endpoints as CSV, JSON, or YAML; secrets require explicit authorization."""

    queryset = ProxmoxEndpoint.objects.all()
    filterset = ProxmoxEndpointFilterSet
    allowed_formats = {"csv", "json", "yaml"}

    def get_required_permission(self) -> str:
        """Require model ``view`` on Proxmox endpoints (same as the list)."""
        return get_permission_for_model(self.queryset.model, "view")

    def _validate_sensitive_export_token(self, request: HttpRequest) -> bool:
        """Authorize the current actor; supplied tokens do not confer access."""
        require_sensitive_data_access(request.user)
        return True

    def _resolve_export_format(self, request: HttpRequest) -> str:
        """Normalize ``format`` from GET/POST to one of ``allowed_formats`` (default csv)."""
        format_value = (
            request.POST.get("format") or request.GET.get("format") or "csv"
        ).lower()
        return format_value if format_value in self.allowed_formats else "csv"

    @sensitive_variables()
    def _export_response(
        self, request: HttpRequest, include_sensitive: bool, data_format: str
    ) -> HttpResponse:
        """Serialize the current filtered queryset to a downloadable HTTP response."""
        import csv
        import io
        import json

        import yaml

        queryset = self.authorized_export_queryset(
            request, include_sensitive=include_sensitive
        )

        fieldnames = _proxmox_export_fieldnames(include_sensitive)
        rows = [
            _serialize_proxmox_endpoint(endpoint, include_sensitive, user=request.user)
            for endpoint in queryset
        ]

        if data_format == "json":
            payload = json.dumps(rows, indent=2)
            response = HttpResponse(payload, content_type="application/json")
        elif data_format == "yaml":
            payload = yaml.safe_dump(rows, sort_keys=False)
            response = HttpResponse(payload, content_type="application/yaml")
        else:
            buffer = io.StringIO()
            writer = csv.DictWriter(buffer, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
            response = HttpResponse(buffer.getvalue(), content_type="text/csv")

        suffix = "with-secrets" if include_sensitive else "safe"
        response["Content-Disposition"] = (
            f'attachment; filename="netbox_proxbox_proxmox_endpoints_{suffix}.{data_format}"'
        )
        if include_sensitive:
            response["Cache-Control"] = "no-store"
        return response

    def get(self, request: HttpRequest) -> HttpResponse:
        """Export without passwords or token values (safe columns only)."""
        data_format = self._resolve_export_format(request)
        return self._export_response(
            request,
            include_sensitive=False,
            data_format=data_format,
        )

    def post(self, request: HttpRequest) -> HttpResponse:
        """Export with optional secrets under the current actor's explicit grant."""
        include_sensitive = request.POST.get("include_sensitive") == "true"
        data_format = self._resolve_export_format(request)
        return self.protected_export_response(
            request,
            include_sensitive=include_sensitive,
            data_format=data_format,
        )


@register_model_view(ProxmoxEndpoint, "add", detail=False)
@register_model_view(ProxmoxEndpoint, "edit")
class ProxmoxEndpointEditView(generic.ObjectEditView):
    """
    Add or edit a Proxmox endpoint.
    """

    queryset = ProxmoxEndpoint.objects.all()
    form = ProxmoxEndpointForm
    template_name = "netbox_proxbox/proxmoxendpoint_edit.html"

    @sensitive_variables()
    def post(
        self, request: HttpRequest, *args: object, **kwargs: object
    ) -> HttpResponse:
        """Enter provider ownership before NetBox opens its edit transaction."""
        from netbox_proxbox.integrations.openbao_service import (
            service_chain_request_boundary,
        )

        endpoint = self.get_object(**kwargs)
        with service_chain_request_boundary(
            endpoint,
            request.POST,
            actor=request.user,
            request=request,
        ):
            return super().post(request, *args, **kwargs)

    def get_form_kwargs(self) -> dict[str, object]:
        kwargs = super().get_form_kwargs()
        kwargs["request_user"] = self.request.user
        return kwargs


@register_model_view(ProxmoxEndpoint, "settings", path="settings")
class ProxmoxEndpointSettingsView(ActionsMixin, generic.ObjectEditView):
    """
    Edit Proxmox-specific per-endpoint overrides on a dedicated Settings tab.

    Hosts connection tunables (timeout / max_retries / retry_backoff) and the
    per-endpoint overwrite_* overrides. Empty overwrite values fall back to the
    global ProxboxPluginSettings.
    """

    queryset = ProxmoxEndpoint.objects.all()
    form = ProxmoxEndpointSettingsForm
    template_name = "netbox_proxbox/proxmoxendpoint_settings.html"
    # Same single-object actions the detail view exposes, so the shared object
    # header renders the identical Clone/Edit/Delete buttons on this edit tab.
    actions = (CloneObject, EditObject, DeleteObject)
    tab = ViewTab(
        label="Settings",
        permission="netbox_proxbox.view_proxmoxendpoint",
        weight=900,
    )

    def get_extra_context(
        self, request: HttpRequest, instance: ProxmoxEndpoint
    ) -> dict[str, object]:
        """Expose grouped overwrite metadata so the template can render category cards."""
        from netbox_proxbox.constants import (
            OVERWRITE_FIELD_GROUPS,
            RPC_FIELD_GROUPS,
            SYNC_MODE_FIELD_GROUPS,
        )
        from netbox_proxbox.integrations.bgp import netbox_bgp_status

        return {
            "netbox_bgp_status": netbox_bgp_status(),
            "overwrite_field_groups": OVERWRITE_FIELD_GROUPS,
            "rpc_field_groups": RPC_FIELD_GROUPS,
            "sync_mode_field_groups": SYNC_MODE_FIELD_GROUPS,
            # ObjectEditView (unlike ObjectView) does not inject ``tab`` into the
            # context, so expose it here for the object tab strip in the template
            # to highlight this Settings tab as active (and to keep the primary
            # detail tab, gated on ``{% if not tab %}``, inactive).
            "tab": self.tab,
            # ObjectEditView does not compute ``actions`` either; supply the
            # permitted single-object actions so the shared object header renders
            # the same Clone/Edit/Delete buttons as the detail page.
            "actions": self.get_permitted_actions(request.user, model=instance),
        }


@register_model_view(ProxmoxEndpoint, "overwrite_behavior", path="overwrite-behavior")
class ProxmoxEndpointOverwriteBehaviorView(generic.ObjectView):
    """Read-only tab showing the resolved sync-overwrite behavior by category.

    Moves the former detail-page "Sync Overwrite Behavior" card onto its own tab
    and splits the ``overwrite_*`` flags into per-category sub-tabs (Device /
    Virtual Machine / Cluster / Node Interface / Storage / VM Interface / IP
    Address), mirroring the grouping of the Settings edit tab.
    """

    queryset = ProxmoxEndpoint.objects.all()
    template_name = "netbox_proxbox/proxmoxendpoint_overwrite_behavior.html"
    tab = ViewTab(
        label="Overwrite Behavior",
        permission="netbox_proxbox.view_proxmoxendpoint",
        weight=905,
    )

    def get_extra_context(
        self, request: HttpRequest, instance: ProxmoxEndpoint
    ) -> dict[str, object]:
        """Expose the resolved overwrite map grouped by category for the sub-tabs."""
        return {"overwrite_row_groups": _build_overwrite_row_groups(instance)}


@register_model_view(ProxmoxEndpoint, "ssh_settings", path="ssh-settings")
class ProxmoxEndpointSSHSettingsView(ActionsMixin, generic.ObjectEditView):
    """Edit endpoint-level SSH fallback credentials for browser terminals."""

    queryset = ProxmoxEndpoint.objects.all()
    form = ProxmoxEndpointSSHSettingsForm
    template_name = "netbox_proxbox/proxmoxendpoint_ssh_settings.html"
    actions = (CloneObject, EditObject, DeleteObject)
    tab = ViewTab(
        label="SSH",
        permission="netbox_proxbox.change_proxmoxendpoint",
        weight=925,
    )

    @sensitive_variables()
    def post(
        self, request: HttpRequest, *args: object, **kwargs: object
    ) -> HttpResponse:
        """Enter provider ownership before NetBox opens its edit transaction."""
        from netbox_proxbox.integrations.openbao_service import (
            service_chain_request_boundary,
        )

        endpoint = self.get_object(**kwargs)
        with service_chain_request_boundary(
            endpoint,
            request.POST,
            actor=request.user,
            request=request,
        ):
            return super().post(request, *args, **kwargs)

    def get_form_kwargs(self) -> dict[str, object]:
        kwargs = super().get_form_kwargs()
        kwargs["request_user"] = self.request.user
        return kwargs

    def get_extra_context(
        self, request: HttpRequest, instance: ProxmoxEndpoint
    ) -> dict[str, object]:
        """Expose ``tab`` + ``actions`` so the shared object header renders.

        ``ObjectEditView`` injects neither ``tab`` (needed to highlight the
        active SSH tab) nor ``actions`` (needed for the header's Clone/Edit/Delete
        buttons), so the object header in ``proxmoxendpoint_ssh_settings.html``
        matches the detail page.
        """
        return {
            "tab": self.tab,
            "actions": self.get_permitted_actions(request.user, model=instance),
        }


def _terminal_websocket_url(base_websocket_url: str, websocket_path: str) -> str:
    """Append the SSH session path to the configured browser WebSocket base URL."""
    base = (base_websocket_url or "").rstrip("/")
    if base.endswith("/ws"):
        base = base[:-3]
    return f"{base}{websocket_path}"


@register_model_view(ProxmoxEndpoint, "ssh_terminal", path="ssh-terminal")
class ProxmoxEndpointSSHTerminalView(generic.ObjectView):
    """Browser terminal tab for Proxmox endpoint and node SSH sessions."""

    queryset = ProxmoxEndpoint.objects.all()
    template_name = "netbox_proxbox/proxmoxendpoint_ssh_terminal.html"
    tab = ViewTab(
        label="Terminal",
        permission=permission_open_ssh_terminal(),
        weight=950,
    )

    def get_extra_context(
        self, request: HttpRequest, instance: ProxmoxEndpoint
    ) -> dict[str, object]:
        nodes = ProxmoxNode.objects.filter(endpoint=instance).order_by("name")
        cred_node_ids = set(
            NodeSSHCredential.objects.filter(node__endpoint=instance).values_list(
                "node_id", flat=True
            )
        )
        node_options = [
            {
                "id": node.pk,
                "name": node.name,
                "host": node.ip_address,
                "online": node.online,
                # True when a NodeSSHCredential is already stored for this node.
                # The Terminal-tab JS uses this to decide whether to prompt for
                # credentials before connecting.
                "ssh_ready": node.pk in cred_node_ids,
            }
            for node in nodes
        ]
        can_store_credentials = request.user.has_perm(
            "netbox_proxbox.add_nodesshcredential"
        ) and request.user.has_perm("netbox_proxbox.change_nodesshcredential")
        return {
            "node_options": node_options,
            "endpoint_host": instance.ssh_host,
            "endpoint_ssh_ready": instance.has_ssh_terminal_credentials,
            "endpoint_ssh_access_enabled": instance.ssh_access_enabled,
            "can_store_credentials": can_store_credentials,
            "terminal_permission": permission_open_ssh_terminal(),
        }


@register_model_view(
    ProxmoxEndpoint,
    "ssh_terminal_session",
    path="ssh-terminal/session",
)
class ProxmoxEndpointSSHTerminalSessionView(View):
    """Create proxbox-api SSH terminal tickets without exposing backend API keys."""

    @sensitive_variables()
    def post(self, request: HttpRequest, pk: int) -> JsonResponse:
        error = self._authorization_error(request)
        if error is not None:
            return error

        endpoint = get_object_or_404(
            ProxmoxEndpoint.objects.restrict(request.user, "view").restrict(
                request.user, "open_ssh_terminal"
            ),
            pk=pk,
        )
        if not endpoint_is_enabled(endpoint):
            return JsonResponse(
                {"error": "Proxmox endpoint is disabled."},
                status=409,
            )
        parsed, error = self._parse_terminal_request(request)
        if error is not None:
            return error
        body, cols, rows = parsed
        backend_payload = self._base_terminal_payload(
            request,
            endpoint,
            body,
            cols=cols,
            rows=rows,
        )
        error = self._apply_terminal_target(
            request,
            endpoint,
            body,
            backend_payload,
        )
        if error is not None:
            return error
        return self._start_terminal_session(backend_payload)

    def _authorization_error(self, request: HttpRequest) -> JsonResponse | None:
        """Return the first terminal-session authorization failure."""
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Authentication required."}, status=401)
        if not request.user.has_perm(permission_open_ssh_terminal()):
            return JsonResponse({"error": "Permission denied."}, status=403)
        return None

    @sensitive_variables()
    def _parse_terminal_request(
        self,
        request: HttpRequest,
    ) -> tuple[tuple[dict[str, object], int, int], JsonResponse | None]:
        """Decode the request body and clamp its terminal dimensions."""
        try:
            body = json.loads(request.body.decode() or "{}")
        except json.JSONDecodeError:
            return ({}, 0, 0), JsonResponse(
                {"error": "Invalid JSON payload."}, status=400
            )

        try:
            cols = max(20, min(400, int(body.get("cols") or 120)))
            rows = max(5, min(200, int(body.get("rows") or 32)))
        except (TypeError, ValueError):
            return ({}, 0, 0), JsonResponse(
                {"error": "Invalid terminal size."}, status=400
            )
        return (body, cols, rows), None

    def _base_terminal_payload(
        self,
        request: HttpRequest,
        endpoint: ProxmoxEndpoint,
        body: dict[str, object],
        *,
        cols: int,
        rows: int,
    ) -> dict[str, object]:
        """Build the backend payload fields shared by every terminal target."""
        return {
            "target_type": body.get("target_type"),
            "endpoint_id": endpoint.pk,
            "actor": getattr(request.user, "username", "") or str(request.user),
            "cols": cols,
            "rows": rows,
        }

    @sensitive_variables()
    def _apply_terminal_target(
        self,
        request: HttpRequest,
        endpoint: ProxmoxEndpoint,
        body: dict[str, object],
        backend_payload: dict[str, object],
    ) -> JsonResponse | None:
        """Validate and apply the selected endpoint or node target."""
        target_type = body.get("target_type")
        credential = body.get("credential")
        # A credential typed into the modal (store OR one-shot) opens SSH from the
        # inline material, bypassing the plugin's stored-credential access gate, so
        # enforce the endpoint's SSH access method here explicitly.
        if credential is not None and not endpoint.ssh_access_enabled:
            return JsonResponse(
                {
                    "error": (
                        "SSH access is disabled on this endpoint. Set the access "
                        "method to 'API + SSH' to use the terminal."
                    )
                },
                status=403,
            )

        if target_type == "node":
            return self._apply_node_target(request, endpoint, body, backend_payload)
        if target_type == "endpoint":
            return self._apply_endpoint_target(endpoint, body, backend_payload)
        return JsonResponse({"error": "Unsupported terminal target."}, status=400)

    @sensitive_variables()
    def _apply_node_target(
        self,
        request: HttpRequest,
        endpoint: ProxmoxEndpoint,
        body: dict[str, object],
        backend_payload: dict[str, object],
    ) -> JsonResponse | None:
        """Resolve a node target and apply optional modal credentials."""
        node = ProxmoxNode.objects.filter(
            endpoint=endpoint,
            pk=body.get("node_id"),
        ).first()
        if node is None:
            return JsonResponse({"error": "Node not found for endpoint."}, status=404)
        backend_payload["node_id"] = node.pk
        backend_payload["host"] = node.ip_address
        credential = body.get("credential")
        if credential is None:
            return None
        return self._apply_node_credential(
            request,
            node,
            credential,
            bool(body.get("store")),
            backend_payload,
        )

    @sensitive_variables()
    def _apply_endpoint_target(
        self,
        endpoint: ProxmoxEndpoint,
        body: dict[str, object],
        backend_payload: dict[str, object],
    ) -> JsonResponse | None:
        """Apply stored or one-shot credentials to an endpoint target."""
        credential = body.get("credential")
        if credential is None:
            return self._apply_stored_endpoint_target(endpoint, backend_payload)
        if body.get("store"):
            return JsonResponse(
                {
                    "error": (
                        "Store endpoint SSH credentials from the endpoint's "
                        "SSH settings tab, not the terminal modal."
                    )
                },
                status=400,
            )
        host = (endpoint.ssh_host or "").strip()
        if not host:
            return JsonResponse(
                {"error": "Endpoint has no resolvable SSH host."},
                status=422,
            )
        data, error = validate_terminal_credential(credential)
        if error is not None:
            return JsonResponse({"error": error}, status=400)
        backend_payload["host"] = host
        backend_payload["one_shot_credential"] = one_shot_payload(data)
        return None

    def _apply_stored_endpoint_target(
        self,
        endpoint: ProxmoxEndpoint,
        backend_payload: dict[str, object],
    ) -> JsonResponse | None:
        """Apply configured endpoint fallback credentials to the payload."""
        if not endpoint.has_ssh_terminal_credentials:
            return JsonResponse(
                {"error": "Endpoint SSH fallback credentials are not configured."},
                status=409,
            )
        backend_payload["host"] = endpoint.ssh_host
        return None

    @sensitive_variables()
    def _start_terminal_session(
        self,
        backend_payload: dict[str, object],
    ) -> JsonResponse:
        """Resolve proxbox-api authority and request one terminal session."""

        fastapi_endpoint, context = get_fastapi_endpoint_with_token()
        if fastapi_endpoint is None or context is None or not context.http_url:
            return JsonResponse(
                {"error": "No FastAPI endpoint configured."}, status=503
            )

        headers = dict(context.headers)
        headers["X-Proxbox-Actor"] = backend_payload["actor"]
        candidates = _build_request_candidates(
            context.http_url.rstrip("/"),
            context.ip_address_url.rstrip("/") if context.ip_address_url else None,
            "ssh/sessions",
            context.verify_ssl,
        )
        response, error = self._request_terminal_session(
            candidates,
            backend_payload,
            headers,
        )
        if error is not None:
            return error
        return self._terminal_session_response(response, fastapi_endpoint, context)

    @sensitive_variables()
    def _request_terminal_session(
        self,
        candidates: list[tuple[str, bool]],
        backend_payload: dict[str, object],
        headers: dict[str, str],
    ) -> tuple[requests.Response | None, JsonResponse | None]:
        """Try each trusted proxbox-api URL until one returns a response."""
        last_error = "Unable to reach proxbox-api."
        for url, verify_ssl in candidates:
            try:
                response = requests.post(
                    url,
                    json=backend_payload,
                    headers=headers,
                    verify=verify_ssl,
                    timeout=10,
                    allow_redirects=False,
                )
            except requests.RequestException as exc:
                last_error = str(exc)
                continue
            return response, None
        return None, JsonResponse({"error": last_error}, status=502)

    @sensitive_variables()
    def _terminal_session_response(
        self,
        response: requests.Response,
        fastapi_endpoint: object,
        context: BackendRequestContext,
    ) -> JsonResponse:
        """Validate and expose the allowlisted terminal-session response."""
        if response.status_code >= 400:
            return JsonResponse(
                {"error": response.text or "proxbox-api rejected terminal session."},
                status=response.status_code if response.status_code < 500 else 502,
            )
        try:
            data = response.json()
        except ValueError:
            return JsonResponse(
                {"error": "proxbox-api returned a non-JSON terminal response."},
                status=502,
            )
        websocket_base = getattr(context, "websocket_url", "") or getattr(
            fastapi_endpoint, "websocket_url", ""
        )
        if not websocket_base:
            return JsonResponse(
                {"error": "FastAPI endpoint WebSocket URL is not configured."},
                status=503,
            )
        return JsonResponse(
            {
                "session_id": data.get("session_id"),
                "ticket": data.get("ticket"),
                "websocket_url": _terminal_websocket_url(
                    str(websocket_base),
                    str(data.get("websocket_path") or ""),
                ),
                "expires_at": data.get("expires_at"),
            }
        )

    @sensitive_variables()
    def _apply_node_credential(
        self,
        request: HttpRequest,
        node: ProxmoxNode,
        credential: object,
        store: bool,
        backend_payload: dict,
    ) -> JsonResponse | None:
        """Handle a modal-supplied node credential (store or one-shot).

        On the **store** path it persists an encrypted ``NodeSSHCredential`` and
        leaves ``backend_payload`` untouched so proxbox-api fetches the freshly
        stored secret. On the **one-shot** path it adds ``one_shot_credential`` to
        ``backend_payload`` and stores nothing. Returns a ``JsonResponse`` on
        failure, or ``None`` on success.
        """
        data, error = validate_terminal_credential(credential)
        if error is not None:
            return JsonResponse({"error": error}, status=400)

        if not store:
            backend_payload["one_shot_credential"] = one_shot_payload(data)
            return None

        # Store path: persist an encrypted NodeSSHCredential, then open a normal
        # session that fetches the stored secret.
        if not (
            request.user.has_perm("netbox_proxbox.add_nodesshcredential")
            and request.user.has_perm("netbox_proxbox.change_nodesshcredential")
        ):
            return JsonResponse(
                {
                    "error": (
                        "You do not have permission to store SSH credentials. "
                        'Use "Use once" instead.'
                    )
                },
                status=403,
            )

        key = ProxboxPluginSettings.get_solo().encryption_key or ""
        if not key:
            return JsonResponse(
                {
                    "error": (
                        "Cannot store credentials: the plugin encryption key is "
                        'not configured. Use "Use once" instead.'
                    )
                },
                status=503,
            )

        cred = NodeSSHCredential.objects.filter(node=node).first()
        if cred is None:
            cred = NodeSSHCredential(node=node)
        cred.username = data["username"]
        cred.port = data["port"]
        cred.auth_method = data["auth_method"]
        cred.known_host_fingerprint = data["known_host_fingerprint"]
        from netbox_proxbox.services.encryption_recovery import (
            mark_encrypted_fields_for_write,
        )

        try:
            if data["auth_method"] == AUTH_METHOD_KEY:
                cred.set_private_key(data["private_key"], key=key)
                mark_encrypted_fields_for_write(cred, "password_enc")
                cred.password_enc = ""
            else:
                cred.set_password(data["password"], key=key)
                mark_encrypted_fields_for_write(cred, "private_key_enc")
                cred.private_key_enc = ""
            cred.full_clean()
            cred.save()
        except enc_helpers.EncryptionError:
            return JsonResponse(
                {
                    "error": (
                        "Cannot store credentials because plugin encryption is "
                        "unavailable. Repair the encryption key and try again."
                    )
                },
                status=503,
            )
        except ValidationError as exc:
            return JsonResponse(
                {"error": "; ".join(exc.messages) or "Invalid SSH credential."},
                status=400,
            )
        return None


@register_model_view(ProxmoxEndpoint, "services", path="services")
class ProxmoxEndpointServicesView(generic.ObjectView):
    """Services tab showing projected systemctl state for a Proxmox endpoint."""

    queryset = ProxmoxEndpoint.objects.all()
    template_name = "netbox_proxbox/proxmoxendpoint_services.html"
    tab = ViewTab(
        label="Services",
        permission="netbox_proxbox.view_proxmoxendpoint",
        weight=930,
    )

    def _services_url(self, instance: ProxmoxEndpoint) -> str:
        return reverse(
            "plugins:netbox_proxbox:proxmoxendpoint_services",
            args=[instance.pk],
        )

    def post(self, request: HttpRequest, pk: int) -> HttpResponseRedirect:
        """Queue an on-demand service collection from the Refresh now control."""
        change_permission = get_permission_for_model(ProxmoxEndpoint, "change")
        if not request.user.has_perm(change_permission):
            messages.error(
                request,
                _("You do not have permission to refresh service monitoring."),
            )
            return HttpResponseRedirect(
                reverse(
                    "plugins:netbox_proxbox:proxmoxendpoint_services",
                    args=[pk],
                )
            )
        endpoint = get_object_or_404(
            ProxmoxEndpoint.objects.restrict(request.user, "change"),
            pk=pk,
        )
        if not endpoint.service_monitoring_enabled:
            messages.error(
                request,
                _("Service monitoring is disabled for this endpoint."),
            )
            return HttpResponseRedirect(self._services_url(endpoint))
        from netbox_proxbox.services.endpoint_enabled import endpoint_is_enabled

        if not endpoint_is_enabled(endpoint):
            messages.error(
                request,
                _("Endpoint is disabled; disabled endpoints are never contacted."),
            )
            return HttpResponseRedirect(self._services_url(endpoint))
        if not endpoint.service_monitoring_eligible:
            messages.error(
                request,
                _(
                    "Service monitoring requires write permission, API + SSH "
                    "access, complete endpoint SSH credentials, and netbox-rpc "
                    "enabled for this endpoint."
                ),
            )
            return HttpResponseRedirect(self._services_url(endpoint))

        from netbox_proxbox.integrations.rpc import collect_systemctl_services

        execution = collect_systemctl_services(
            endpoint,
            requested_by=request.user,
            trigger="on_demand",
        )
        if execution is None:
            messages.error(
                request,
                _(
                    "Could not queue service monitoring. Confirm netbox-rpc is "
                    "installed and the systemctl procedure is enabled."
                ),
            )
        else:
            messages.success(
                request,
                _("Queued service monitoring refresh via netbox-rpc."),
            )
        return HttpResponseRedirect(self._services_url(endpoint))

    def get_extra_context(
        self, request: HttpRequest, instance: ProxmoxEndpoint
    ) -> dict[str, object]:
        """Project finished executions and expose service heartbeat data."""
        from netbox_proxbox.integrations.rpc import project_completed_collections

        project_completed_collections()
        instance.refresh_from_db(
            fields=[
                "service_monitoring_last_success_at",
                "service_monitoring_last_status",
                "service_monitoring_last_error",
            ]
        )
        statuses = ProxmoxServiceStatus.objects.filter(endpoint=instance).order_by(
            "unit"
        )
        collections = list(
            ProxmoxServiceCollection.objects.filter(endpoint=instance).order_by(
                "-collected_at",
                "-pk",
            )[:10]
        )
        interval_minutes = max(
            1,
            int(getattr(instance, "service_monitoring_interval_minutes", 5) or 5),
        )
        last_success_at = instance.service_monitoring_last_success_at
        stale_after = (
            last_success_at + timedelta(minutes=interval_minutes * 3)
            if last_success_at
            else None
        )
        now = timezone.now()
        latest_collection = collections[0] if collections else None
        reachable = bool(
            latest_collection
            and latest_collection.status == "succeeded"
            and latest_collection.reachable
        )
        heartbeat = {
            "last_success_at": last_success_at,
            "last_status": instance.service_monitoring_last_status,
            "last_error": instance.service_monitoring_last_error,
            "interval_minutes": interval_minutes,
            "stale_after": stale_after,
            "is_stale": bool(stale_after is None or now > stale_after),
            "reachable": reachable,
        }
        return {
            "service_statuses": statuses,
            "service_collections": collections,
            "service_heartbeat": heartbeat,
            "can_refresh_services": bool(
                instance.service_monitoring_enabled
                and instance.service_monitoring_eligible
                and request.user.has_perm(
                    get_permission_for_model(ProxmoxEndpoint, "change")
                )
            ),
        }


def endpoint_sync_jobs_for(request: HttpRequest, instance: ProxmoxEndpoint) -> list:
    """Return the Proxbox sync ``core.Job`` rows scoped to ``instance``.

    Includes jobs whose stored ``proxbox_sync.params.proxmox_endpoint_ids`` contains
    this endpoint's PK, plus jobs with an empty endpoint filter (which apply to all
    endpoints). Shared by the Sync Jobs tab GET render and the create-routine POST
    error re-render so both show the same list.
    """
    from core.models import Job
    from netbox_proxbox.jobs import is_proxbox_sync_job

    endpoint_pk_str = str(instance.pk)
    jobs_qs = Job.objects.restrict(request.user, "view").order_by("-created")

    endpoint_jobs: list = []
    for job in jobs_qs.iterator():
        if not is_proxbox_sync_job(job):
            continue
        # Guard every level: historical/foreign Job.data may not be a dict at any
        # depth, so never assume ``.get`` is available (avoids a 500 on bad rows).
        data = getattr(job, "data", None)
        block = data.get("proxbox_sync") if isinstance(data, dict) else None
        params = block.get("params") if isinstance(block, dict) else None
        raw_ids = (
            params.get("proxmox_endpoint_ids") if isinstance(params, dict) else None
        )
        if raw_ids is None or raw_ids == []:
            # No endpoint filter (missing/empty) → an all-endpoints job.
            endpoint_jobs.append(job)
        elif not isinstance(raw_ids, list):
            # Corrupt value (wrong type) → do NOT silently show it on every
            # endpoint; skip rather than treat it as an all-endpoints job.
            continue
        elif endpoint_pk_str in [str(e) for e in raw_ids]:
            endpoint_jobs.append(job)

    return endpoint_jobs


@register_model_view(ProxmoxEndpoint, "sync_jobs", path="sync-jobs")
class ProxmoxEndpointSyncJobsTabView(generic.ObjectView):
    """Sync Jobs tab: lists Proxbox sync jobs for this endpoint and hosts the
    "Create Sync Job" modal that schedules an immediate or recurring routine
    scoped to the viewed endpoint.

    GET renders the history table plus the (unbound) modal form. POST creates the
    routine (validated + hard-scoped to this endpoint) and, on validation error,
    re-renders this same tab with the modal reopened so field errors are visible.
    Scheduling is entirely NetBox-native (``core.Job`` + ``ProxboxSyncJob`` +
    django_rq); there is no dependency on an external control plane.
    """

    queryset = ProxmoxEndpoint.objects.all()
    template_name = "netbox_proxbox/proxmoxendpoint_sync_jobs.html"
    tab = ViewTab(
        label="Sync Jobs",
        permission="netbox_proxbox.view_proxmoxendpoint",
        weight=875,
    )

    def get_extra_context(
        self, request: HttpRequest, instance: ProxmoxEndpoint
    ) -> dict[str, object]:
        from netbox_proxbox.forms.schedule_sync import ScheduleSyncForm

        form = ScheduleSyncForm(use_bootstrap_sync_checkboxes=True)
        # The tab modal advertises "leave Schedule at blank to run immediately",
        # so default the recurrence to one-time (blank interval) instead of the
        # standalone scheduler page's hourly default — otherwise an untouched
        # submit would silently create a recurring hourly job.
        form.fields["interval_value"].initial = None
        return {
            "endpoint_sync_jobs": endpoint_sync_jobs_for(request, instance),
            "schedule_form": form,
            "show_create_modal": False,
        }

    def post(self, request: HttpRequest, **kwargs: object) -> HttpResponse:
        """Create an immediate or recurring sync routine scoped to this endpoint.

        Delegates gating + enqueue to
        ``schedule_sync.handle_endpoint_sync_routine_post`` (which is unit-loadable
        without NetBox) and only owns the HTTP response mapping here: 403 on missing
        permission, redirect back to this tab on success/refusal, or re-render this
        tab with the bound form so the modal reopens showing field errors.
        """
        from netbox_proxbox.views.schedule_sync import (
            handle_endpoint_sync_routine_post,
        )

        instance = self.get_object(**kwargs)
        outcome, form = handle_endpoint_sync_routine_post(
            request, instance, request.POST
        )

        if outcome == "forbidden":
            # The tab view's own gate only requires ``view`` on the endpoint;
            # queueing a job additionally requires ``add`` on core Job.
            return HttpResponse(status=403)

        redirect_url = reverse(
            "plugins:netbox_proxbox:proxmoxendpoint_sync_jobs",
            kwargs={"pk": instance.pk},
        )
        if outcome in ("disabled", "created", "error"):
            # Warning / success / error message already posted by the handler.
            return HttpResponseRedirect(redirect_url)

        # outcome == "invalid": re-render this tab (same context ObjectView.get()
        # builds) with the bound form so the modal reopens showing field errors.
        actions = self.get_permitted_actions(request.user, model=instance)
        return render(
            request,
            self.get_template_name(),
            {
                "object": instance,
                "actions": actions,
                "tab": self.tab,
                "layout": self.layout,
                "endpoint_sync_jobs": endpoint_sync_jobs_for(request, instance),
                "schedule_form": form,
                "show_create_modal": True,
            },
        )


class _EndpointServiceCleanupMixin:
    """Clean endpoint-owned service state in the confirmed delete scope."""

    def cleanup_boundary(self, request, objects):
        from netbox_proxbox.integrations.openbao_service import (
            endpoint_service_cleanup_boundary,
        )

        return endpoint_service_cleanup_boundary(
            objects, actor=request.user, request=request
        )

    def cleanup_objects(self, request, objects) -> None:
        from netbox_proxbox.integrations.openbao_service import (
            cleanup_endpoint_services,
        )

        for endpoint in objects:
            cleanup_endpoint_services(endpoint, actor=request.user)


@register_model_view(ProxmoxEndpoint, "delete")
class ProxmoxEndpointDeleteView(
    _EndpointServiceCleanupMixin,
    ConfirmedCleanupDeleteMixin,
    generic.ObjectDeleteView,
):
    """
    Delete a Proxmox endpoint.
    """

    queryset = ProxmoxEndpoint.objects.filter(
        allow_packer_template_builds=False,
        packer_template_builds_backend_authorized=False,
    )


@register_model_view(ProxmoxEndpoint, "bulk_delete", detail=False)
class ProxmoxEndpointBulkDeleteView(
    _EndpointServiceCleanupMixin,
    ConfirmedCleanupBulkDeleteMixin,
    generic.BulkDeleteView,
):
    """Bulk-delete Proxmox endpoint records."""

    queryset = ProxmoxEndpoint.objects.filter(
        allow_packer_template_builds=False,
        packer_template_builds_backend_authorized=False,
    )
    filterset = ProxmoxEndpointFilterSet
    table = ProxmoxEndpointTable
