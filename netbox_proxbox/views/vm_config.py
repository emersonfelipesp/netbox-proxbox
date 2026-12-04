"""VM detail tab to show live Proxmox config (QEMU/LXC) via proxbox-api."""

from __future__ import annotations

import json
import re

import requests
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _
from netbox.views import generic
from pydantic import ValidationError
from utilities.views import ViewTab, register_model_view
from virtualization.models import VirtualMachine

from netbox_proxbox.object_scope import virtual_machine_tab_visible
from netbox_proxbox.services.backend_path import (
    UnsafeBackendPathSegment,
    safe_path_segment,
    safe_vm_type,
    safe_vmid,
)
from netbox_proxbox.models import FastAPIEndpoint, ProxmoxEndpoint, VMSnapshot
from netbox_proxbox.schemas.proxmox_vm import ProxmoxVMConfig
from netbox_proxbox.ui_rows import populated_rows
from netbox_proxbox.utils import get_backend_auth_headers, get_fastapi_url
from netbox_proxbox.vm_identity import resolve_vm_node, resolve_vm_type, resolve_vm_vmid
from netbox_proxbox.views.backend_sync import (
    proxmox_backend_name,
    sync_proxmox_endpoint_to_backend,
)
from netbox_proxbox.views.error_utils import (
    extract_proxmox_backend_error_detail,
    parse_requests_response_json,
)


def _extract_vmid(vm: VirtualMachine) -> int | None:
    raw = resolve_vm_vmid(vm)
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _extract_vm_type(vm: VirtualMachine) -> str:
    return resolve_vm_type(vm)


def _extract_node(vm: VirtualMachine, vmid: int | None) -> str | None:
    node = resolve_vm_node(vm).strip()
    if node:
        return node

    desc = getattr(vm, "description", "") or ""
    match = re.search(r"Synced from Proxmox node\s+([a-zA-Z0-9._-]+)", desc)
    if match:
        return match.group(1)

    if vmid is not None:
        snap_node = (
            VMSnapshot.objects.filter(virtual_machine=vm, vmid=vmid)
            .order_by("-last_updated")
            .values_list("node", flat=True)
            .first()
        )
        if snap_node:
            return str(snap_node)
    return None


def _pick_proxmox_endpoint(
    request: HttpRequest, vm: VirtualMachine
) -> ProxmoxEndpoint | None:
    proxmox_qs = ProxmoxEndpoint.objects.restrict(request.user, "view").filter(
        enabled=True
    )
    cluster_name = getattr(getattr(vm, "cluster", None), "name", None)
    if cluster_name:
        matched = proxmox_qs.filter(name=cluster_name).first()
        if matched:
            return matched
    return proxmox_qs.first()


def _config_summary_rows(
    *,
    vm_type: str,
    node: str | None,
    vmid: int | None,
    normalized: dict[str, object],
) -> list[dict[str, object]]:
    """Return populated rows for the VM config summary."""
    tags = normalized.get("tags_list") or normalized.get("tags")
    rows = [
        {"label": _("VM Type"), "value": vm_type.upper(), "kind": "text"},
        {"label": _("Node"), "value": node, "kind": "text"},
        {"label": _("VMID"), "value": vmid, "kind": "text"},
        {"label": _("Name"), "value": normalized.get("name"), "kind": "text"},
        {"label": _("CPU Cores"), "value": normalized.get("cores"), "kind": "text"},
        {"label": _("CPU Sockets"), "value": normalized.get("sockets"), "kind": "text"},
        {"label": _("Memory"), "value": normalized.get("memory"), "kind": "text"},
        {"label": _("OS Type"), "value": normalized.get("ostype"), "kind": "text"},
        {"label": _("Boot Order"), "value": normalized.get("boot"), "kind": "text"},
        {"label": _("Startup"), "value": normalized.get("startup"), "kind": "text"},
        {
            "label": _("Search Domain"),
            "value": normalized.get("searchdomain"),
            "kind": "text",
        },
        {
            "label": _("Start at Boot"),
            "value": normalized.get("start_at_boot"),
            "kind": "boolean",
        },
        {
            "label": _("Guest Agent"),
            "value": normalized.get("qemu_agent"),
            "kind": "boolean",
        },
        {
            "label": _("Tags"),
            "value": tags,
            "kind": "tags" if isinstance(tags, list) else "text",
        },
        {
            "label": _("Description"),
            "value": normalized.get("description"),
            "kind": "text",
        },
    ]
    return populated_rows(rows)


def _empty_config_context(
    *, vmid: int | None, vm_type: str, node: str | None
) -> dict[str, object]:
    """Return the stable context shape for every config-tab outcome."""
    return {
        "vmid": vmid,
        "vm_type": vm_type,
        "node": node,
        "config_payload": None,
        "firewall_payload": None,
        "config_sections": {"disks": [], "networks": [], "advanced": []},
        "config_rows": [],
        "normalized": {},
        "detail": None,
        "config_payload_json": "{}",
        "firewall_payload_json": "",
    }


def _backend_target(
    request: HttpRequest,
    instance: VirtualMachine,
    context: dict[str, object],
) -> tuple[str, bool, dict[str, str], ProxmoxEndpoint] | None:
    """Resolve and synchronize the backend target or set a local refusal."""
    fastapi_obj = (
        FastAPIEndpoint.objects.restrict(request.user, "view")
        .filter(enabled=True)
        .first()
    )
    proxmox_obj = _pick_proxmox_endpoint(request, instance)
    if fastapi_obj is None:
        context["detail"] = "No FastAPI endpoint is visible."
        return None
    if proxmox_obj is None:
        context["detail"] = "No Proxmox endpoint is visible."
        return None

    fastapi_info = get_fastapi_url(fastapi_obj) or {}
    fastapi_url = fastapi_info.get("http_url")
    if not fastapi_url:
        context["detail"] = "No FastAPI backend URL is configured."
        return None

    verify_ssl = bool(fastapi_info.get("verify_ssl", True))
    headers = get_backend_auth_headers(fastapi_obj)
    sync_ok, sync_detail, _ = sync_proxmox_endpoint_to_backend(
        proxmox_obj,
        base_url=fastapi_url,
        auth_headers=headers,
        backend_verify_ssl=verify_ssl,
        timeout=8,
    )
    if not sync_ok:
        context["detail"] = sync_detail
        return None
    return str(fastapi_url), verify_ssl, headers, proxmox_obj


def _store_validated_config(
    context: dict[str, object],
    *,
    parsed: dict[str, object],
    instance: VirtualMachine,
    vm_type: str,
    node: str,
    vmid: int,
) -> bool:
    """Validate and store one backend config payload."""
    try:
        validated = ProxmoxVMConfig.model_validate(parsed)
        normalized = validated.to_normalized_context(vm_name=instance.name or "")
    except ValidationError as exc:
        context["detail"] = f"Config validation failed: {exc}"
        return False

    disks, networks, advanced = validated.flatten_sections(parsed)
    context["config_payload"] = parsed
    context["config_sections"] = {
        "disks": disks,
        "networks": networks,
        "advanced": advanced,
    }
    context["normalized"] = normalized
    context["config_rows"] = _config_summary_rows(
        vm_type=vm_type,
        node=node,
        vmid=vmid,
        normalized=normalized,
    )
    return True


def _fetch_firewall_payload(
    context: dict[str, object],
    *,
    url: str,
    query_params: dict[str, str],
    headers: dict[str, str],
    verify_ssl: bool,
) -> None:
    """Best-effort load of the optional QEMU firewall payload."""
    try:
        response = requests.get(
            url,
            params=query_params,
            headers=headers,
            verify=verify_ssl,
            timeout=8,
            allow_redirects=False,
        )
        if response.status_code >= 400:
            return
        parsed, error = parse_requests_response_json(
            response, log_label="proxmox/qemu-firewall"
        )
        if not error:
            context["firewall_payload"] = parsed
    except requests.exceptions.RequestException:
        pass


def _fetch_config_payload(
    context: dict[str, object],
    *,
    instance: VirtualMachine,
    vm_type: str,
    node: str,
    vmid: int,
    node_segment: str,
    vm_type_segment: str,
    vmid_segment: str,
    fastapi_url: str,
    verify_ssl: bool,
    headers: dict[str, str],
    proxmox_obj: ProxmoxEndpoint,
) -> None:
    """Load, validate, and store a VM config plus its optional firewall."""
    query_params: dict[str, str] = {"source": "database"}
    backend_name = proxmox_backend_name(proxmox_obj)
    if backend_name:
        query_params["name"] = backend_name
    config_url = (
        f"{fastapi_url}/proxmox/{node_segment}/{vm_type_segment}/{vmid_segment}/config"
    )

    try:
        response = requests.get(
            config_url,
            params=query_params,
            headers=headers,
            verify=verify_ssl,
            timeout=8,
            allow_redirects=False,
        )
        response.raise_for_status()
        parsed, parse_error = parse_requests_response_json(
            response, log_label="proxmox/vm-config"
        )
        if parse_error:
            context["detail"] = parse_error
            return
        if not isinstance(parsed, dict):
            context["detail"] = "Unexpected VM config payload type."
            return
        if not _store_validated_config(
            context,
            parsed=parsed,
            instance=instance,
            vm_type=vm_type,
            node=node,
            vmid=vmid,
        ):
            return
        if vm_type == "qemu":
            _fetch_firewall_payload(
                context,
                url=f"{fastapi_url}/proxmox/nodes/{node_segment}/qemu/{vmid_segment}/firewall",
                query_params=query_params,
                headers=headers,
                verify_ssl=verify_ssl,
            )
    except requests.exceptions.RequestException as exc:
        detail, _ = extract_proxmox_backend_error_detail(
            exc,
            proxmox_host=proxmox_obj.domain
            or str(proxmox_obj.ip_address).split("/")[0],
            proxmox_port=proxmox_obj.port,
            backend_url=config_url,
        )
        context["detail"] = detail


def _finalize_payload_json(context: dict[str, object]) -> None:
    """Serialize only payloads that the template can display."""
    if context["config_payload"]:
        context["config_payload_json"] = json.dumps(
            context["config_payload"], indent=2, sort_keys=True
        )
    if context["firewall_payload"] is not None:
        context["firewall_payload_json"] = json.dumps(
            context["firewall_payload"], indent=2, sort_keys=True
        )


@register_model_view(VirtualMachine, "proxmox_config", path="proxmox-config")
class ProxmoxVMConfigTabView(generic.ObjectView):
    """Live Proxmox config tab for VM details (supports QEMU and LXC)."""

    queryset = VirtualMachine.objects.all()
    template_name = "netbox_proxbox/vm_proxmox_config.html"
    tab = ViewTab(
        label="Proxmox Config",
        visible=virtual_machine_tab_visible(),
        permission="virtualization.view_virtualmachine",
        weight=1200,
    )

    def get_queryset(self, request: HttpRequest) -> object:
        """Return queryset."""
        return VirtualMachine.objects.restrict(request.user, "view")

    def get_extra_context(
        self, request: HttpRequest, instance: VirtualMachine
    ) -> dict[str, object]:
        """Return extra context."""
        vmid = _extract_vmid(instance)
        vm_type = _extract_vm_type(instance)
        node = _extract_node(instance, vmid)
        context = _empty_config_context(vmid=vmid, vm_type=vm_type, node=node)

        if vmid is None:
            context["detail"] = (
                "The Proxbox sync-state record has no Proxmox VM ID. "
                "Run a Proxbox sync and try again."
            )
            return context
        if not node:
            context["detail"] = (
                "Unable to determine Proxmox node for this VM. "
                "Run a Proxbox sync to populate its sync-state record."
            )
            return context
        try:
            node_segment = safe_path_segment(node)
            vm_type_segment = safe_vm_type(vm_type)
            vmid_segment = safe_vmid(vmid)
        except UnsafeBackendPathSegment:
            context["detail"] = (
                "The Proxmox node name, guest type, or VM ID recorded for this VM "
                "is not a valid identifier, so no backend request was made."
            )
            return context

        target = _backend_target(request, instance, context)
        if target is None:
            return context
        fastapi_url, verify_ssl, headers, proxmox_obj = target
        _fetch_config_payload(
            context,
            instance=instance,
            vm_type=vm_type,
            node=node,
            vmid=vmid,
            node_segment=node_segment,
            vm_type_segment=vm_type_segment,
            vmid_segment=vmid_segment,
            fastapi_url=fastapi_url,
            verify_ssl=verify_ssl,
            headers=headers,
            proxmox_obj=proxmox_obj,
        )
        _finalize_payload_json(context)
        return context
