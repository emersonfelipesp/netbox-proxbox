"""REST shim that mirrors the HA UI views over JSON.

`HAClusterView` (`netbox_proxbox/views/ha.py`) and `ProxmoxVMHATabView`
(`netbox_proxbox/views/vm_ha.py`) render Django HTML pages by calling
proxbox-api 0.0.12+ at `/proxmox/cluster/ha/summary` and
`/proxmox/cluster/ha/resources/by-vm/{vmid}`. The frontend (and any other
JSON consumer routed through an external API service
`/netbox/netbox-proxbox/plugin/{path}` proxy) needs the same data without
parsing HTML, so we expose the two upstream calls as plain DRF
`APIView`s under `/api/plugins/proxbox/ha/`.

Any 404 from upstream is rebadged as 503 with the same hint the HTML
pages already render: "upgrade proxbox-api to v0.0.12 or later".
"""

from __future__ import annotations

import requests
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from virtualization.models import VirtualMachine

from netbox_proxbox.services._endpoint_errors import translate_request_exception
from netbox_proxbox.services.backend_context import get_fastapi_request_context
from netbox_proxbox.services.endpoint_scope import (
    enabled_backend_endpoint_scope,
    viewable_enabled_endpoint_ids,
)
from netbox_proxbox.vm_identity import resolve_vm_endpoint_context

_BACKEND_NOT_CONFIGURED = "No FastAPI backend endpoint is configured."
_BACKEND_TOO_OLD = (
    "Backend does not support HA endpoints — upgrade proxbox-api to v0.0.12 or later."
)
_HA_REQUEST_TIMEOUT = 15
_VM_ID_PARAMETER = "virtual_machine_id"


def _vm_endpoint_id(request: Request, vmid: int) -> int | Response:
    """Resolve and authorize the endpoint for the requested NetBox VM."""
    raw_vm_id = request.query_params.get(_VM_ID_PARAMETER)
    if raw_vm_id in (None, ""):
        return Response(
            {
                "detail": (
                    "Query parameter 'virtual_machine_id' is required; pass the "
                    "NetBox virtual machine primary key."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        vm_id = int(raw_vm_id)
    except TypeError, ValueError:
        vm_id = 0
    if vm_id < 1 or str(raw_vm_id).strip() != str(vm_id):
        return Response(
            {
                "detail": "Query parameter 'virtual_machine_id' must be a positive integer."
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        vm = (
            VirtualMachine.objects.restrict(request.user, "view")
            .select_related(
                "proxbox_sync_state__endpoint",
                "proxbox_sync_state__proxmox_cluster",
                "proxbox_sync_state__proxmox_node",
            )
            .get(pk=vm_id)
        )
    except VirtualMachine.DoesNotExist:
        return Response(
            {
                "detail": (
                    "The requested virtual machine does not exist or is not visible "
                    "to this user."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    resolved = resolve_vm_endpoint_context(vm)
    if resolved is None:
        return Response(
            {
                "detail": (
                    "The requested virtual machine's synchronized Proxmox endpoint "
                    "identity is missing, disabled, or inconsistent, or it has no "
                    "synchronized Proxmox VM ID. Run a Proxbox sync and try again."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    endpoint_id, resolved_vmid, _vm_type = resolved
    if resolved_vmid != vmid:
        return Response(
            {
                "detail": (
                    "The requested virtual machine's synchronized Proxmox VM ID "
                    "does not match the path vmid."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    if endpoint_id not in set(viewable_enabled_endpoint_ids(request.user)):
        return Response(
            {
                "detail": (
                    "The requested virtual machine's Proxmox endpoint is disabled "
                    "or is not visible to this user."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    return endpoint_id


def _proxy_get(
    url: str,
    *,
    headers: dict,
    verify: bool,
    timeout: int,
    params: dict[str, str] | None = None,
) -> Response:
    """Forward a GET to proxbox-api and translate errors into DRF responses."""
    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=timeout,
            verify=verify,
            allow_redirects=False,
        )
    except requests.exceptions.RequestException as exc:
        return Response(
            {"detail": translate_request_exception(exc)},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    if response.status_code == 404:
        return Response(
            {"detail": _BACKEND_TOO_OLD},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if not response.ok:
        return Response(
            {"detail": f"Upstream HA call failed: {response.status_code}"},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    try:
        payload = response.json()
    except ValueError as exc:
        return Response(
            {"detail": f"Invalid HA payload from backend: {exc}"},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    return Response(payload)


class HAClusterSummaryAPIView(APIView):
    """API mirror of `/plugins/proxbox/ha/`.

    Proxies `GET {proxbox-api}/proxmox/cluster/ha/summary`. Permissions
    follow `_ProxboxDashboardPermission` (defined in
    `netbox_proxbox.api.views`) so the API and HTML pages gate on the
    same rule.
    """

    @property
    def permission_classes(self) -> list:
        from netbox_proxbox.api.views import _ProxboxDashboardPermission

        return [_ProxboxDashboardPermission]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        """Return aggregated cluster HA status, groups, and resources."""
        ctx = get_fastapi_request_context()
        if ctx is None or not ctx.http_url:
            return Response(
                {"detail": _BACKEND_NOT_CONFIGURED},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        scope_params, _, scope_error = enabled_backend_endpoint_scope(
            endpoint_ids=viewable_enabled_endpoint_ids(request.user),
            base_url=ctx.http_url,
            auth_headers=ctx.headers or {},
            backend_verify_ssl=ctx.verify_ssl,
            timeout=_HA_REQUEST_TIMEOUT,
        )
        if scope_error:
            return Response(
                {"detail": scope_error},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        if scope_params is None:
            return Response(
                {"detail": "No enabled Proxmox endpoints configured."},
                status=status.HTTP_200_OK,
            )

        return _proxy_get(
            f"{ctx.http_url}/proxmox/cluster/ha/summary",
            headers=ctx.headers or {},
            verify=ctx.verify_ssl,
            timeout=_HA_REQUEST_TIMEOUT,
            params=scope_params,
        )


class HAVMResourceAPIView(APIView):
    """API mirror of the per-VM HA tab.

    Proxies `GET {proxbox-api}/proxmox/cluster/ha/resources/by-vm/{vmid}`.
    Returns `{}` (HTTP 200) when the upstream returns ``null`` so the
    frontend can render an empty state without special-casing JSON null.
    """

    @property
    def permission_classes(self) -> list:
        from netbox_proxbox.api.views import _ProxboxDashboardPermission

        return [_ProxboxDashboardPermission]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name=_VM_ID_PARAMETER,
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=True,
                description="NetBox virtual machine primary key.",
            )
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request, vmid: int) -> Response:
        """Return the HA resource record for ``vmid`` or an empty object."""
        endpoint_id = _vm_endpoint_id(request, vmid)
        if isinstance(endpoint_id, Response):
            return endpoint_id

        ctx = get_fastapi_request_context()
        if ctx is None or not ctx.http_url:
            return Response(
                {"detail": _BACKEND_NOT_CONFIGURED},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        scope_params, _, scope_error = enabled_backend_endpoint_scope(
            endpoint_ids=[endpoint_id],
            base_url=ctx.http_url,
            auth_headers=ctx.headers or {},
            backend_verify_ssl=ctx.verify_ssl,
            timeout=10,
        )
        if scope_error:
            return Response(
                {"detail": scope_error},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        if scope_params is None:
            return Response(
                {
                    "detail": (
                        "The requested virtual machine's Proxmox endpoint is no "
                        "longer enabled or available."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        proxied = _proxy_get(
            f"{ctx.http_url}/proxmox/cluster/ha/resources/by-vm/{vmid}",
            headers=ctx.headers or {},
            verify=ctx.verify_ssl,
            timeout=10,
            params=scope_params,
        )
        if proxied.status_code == status.HTTP_200_OK and proxied.data is None:
            return Response({})
        return proxied
