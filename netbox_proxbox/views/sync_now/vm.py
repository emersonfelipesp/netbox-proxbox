"""Individual sync for VirtualMachine using proxbox-api individual sync endpoint."""

from django.contrib import messages
from django.http import Http404, HttpRequest
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from django.views import View
from utilities.views import (
    ContentTypePermissionRequiredMixin,
    TokenConditionalLoginRequiredMixin,
)
from virtualization.models import VirtualMachine

from netbox_proxbox.models import ProxmoxCluster
from netbox_proxbox.object_scope import is_proxbox_virtual_machine
from netbox_proxbox.vm_identity import (
    resolve_vm_cluster_name,
    resolve_vm_node,
    resolve_vm_type,
    resolve_vm_vmid,
)
from netbox_proxbox.services.individual_sync import sync_individual_with_dependencies
from netbox_proxbox.services.tenant_assignment import (
    maybe_assign_tenant_from_cluster,
    maybe_assign_tenant_from_regex,
    maybe_assign_tenant_from_tags,
)
from netbox_proxbox.views.proxbox_access import permission_enqueue_proxbox_sync
from netbox_proxbox.views.sync_now import (
    _branch_isolation_precondition,
    _handle_sync_response,
)


class VirtualMachineSyncNowView(
    TokenConditionalLoginRequiredMixin,
    ContentTypePermissionRequiredMixin,
    View,
):
    """Legacy direct-sync implementation retained without URL registration."""

    http_method_names = ["post"]

    def get_required_permission(self) -> str:
        """Return required permission."""
        return permission_enqueue_proxbox_sync()

    def post(self, request: HttpRequest, pk: int | str) -> HttpResponseRedirect:
        """Handle post."""
        vm = get_object_or_404(
            VirtualMachine.objects.restrict(request.user, "view"), pk=pk
        )
        if not is_proxbox_virtual_machine(vm):
            raise Http404
        vmid = resolve_vm_vmid(vm)
        vm_type = resolve_vm_type(vm)
        proxmox_cluster = ProxmoxCluster.objects.filter(
            netbox_cluster=vm.cluster
        ).first()
        cluster_name = resolve_vm_cluster_name(vm)
        node = resolve_vm_node(vm)

        if not vmid:
            messages.error(
                request,
                _(
                    "The Proxbox sync-state record has no Proxmox VM ID. "
                    "Run a Proxbox sync and try again."
                ),
            )
            return HttpResponseRedirect(vm.get_absolute_url())

        if not cluster_name:
            messages.error(
                request,
                _("Virtual machine is not linked to a Proxmox cluster."),
            )
            return HttpResponseRedirect(vm.get_absolute_url())
        branch_schema_id, isolation_error = _branch_isolation_precondition(
            request, f"Virtual machine '{vm.name}'", vm.get_absolute_url()
        )
        if isolation_error is not None:
            return isolation_error

        response, status, dependencies = sync_individual_with_dependencies(
            "sync/individual/vm",
            {
                "cluster_name": cluster_name,
                "node": node,
                "type": vm_type,
                "vmid": vmid,
            },
            netbox_branch_schema_id=branch_schema_id,
        )

        if 200 <= status < 300:
            vm.refresh_from_db()
            endpoint_id = proxmox_cluster.endpoint_id if proxmox_cluster else None
            maybe_assign_tenant_from_regex(vm, endpoint_id=endpoint_id)
            maybe_assign_tenant_from_tags(vm, endpoint_id=endpoint_id)
            maybe_assign_tenant_from_cluster(vm, endpoint_id=endpoint_id)

        return _handle_sync_response(
            request,
            response,
            status,
            dependencies,
            f"Virtual machine '{vm.name}'",
            vm.get_absolute_url(),
        )
