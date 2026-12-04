"""Provide NetBox CRUD and tab views for Proxmox VM cloud-init records (issue #363).

The model is read-only from a NetBox-user perspective: ``ProxmoxVMCloudInitForm``
disables every editable field. Edits flow in only via the plugin DRF endpoint
``/api/plugins/proxbox/vm-cloudinit/`` driven by proxbox-api.
"""

from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_variables
from netbox.object_actions import BulkExport, BulkDelete
from netbox.views import generic
from utilities.views import ViewTab, register_model_view
from virtualization.models import VirtualMachine

from netbox_proxbox.object_scope import virtual_machine_tab_visible
from netbox_proxbox.filtersets import ProxmoxVMCloudInitFilterSet
from netbox_proxbox.forms import (
    ProxmoxVMCloudInitFilterForm,
    ProxmoxVMCloudInitForm,
)
from netbox_proxbox.models import ProxmoxVMCloudInit
from netbox_proxbox.tables import ProxmoxVMCloudInitTable
from netbox_proxbox.ui_rows import populated_rows


__all__ = (
    "ProxmoxVMCloudInitView",
    "ProxmoxVMCloudInitListView",
    "ProxmoxVMCloudInitEditView",
    "ProxmoxVMCloudInitDeleteView",
    "ProxmoxVMCloudInitBulkDeleteView",
    "ProxmoxVMCloudInitTabView",
)


def _cloudinit_rows(cloudinit: ProxmoxVMCloudInit) -> list[dict[str, object]]:
    """Return populated cloud-init summary rows."""
    rows = [
        {"label": _("Cloud-init User"), "value": cloudinit.ciuser, "kind": "text"},
        {"label": _("ipconfig0"), "value": cloudinit.ipconfig0, "kind": "code"},
        {
            "label": _("SSH Keys Truncated"),
            "value": cloudinit.sshkeys_truncated,
            "kind": "boolean",
        },
        {
            "label": _("Last Synced"),
            "value": cloudinit.last_synced,
            "kind": "date",
        },
        {"label": _("Detail Record"), "value": cloudinit, "kind": "link"},
    ]
    return populated_rows(rows)


@register_model_view(ProxmoxVMCloudInit, "list", path="", detail=False)
class ProxmoxVMCloudInitListView(generic.ObjectListView):
    """Global list of Proxmox VM cloud-init records."""

    queryset = ProxmoxVMCloudInit.objects.select_related("virtual_machine")
    table = ProxmoxVMCloudInitTable
    filterset = ProxmoxVMCloudInitFilterSet
    filterset_form = ProxmoxVMCloudInitFilterForm
    template_name = "netbox_proxbox/proxmoxvmcloudinit_list.html"
    actions = (BulkExport, BulkDelete)


@register_model_view(ProxmoxVMCloudInit)
class ProxmoxVMCloudInitView(generic.ObjectView):
    """Detail view for one cloud-init record."""

    queryset = ProxmoxVMCloudInit.objects.select_related("virtual_machine")


@register_model_view(ProxmoxVMCloudInit, "add", detail=False)
@register_model_view(ProxmoxVMCloudInit, "edit")
class ProxmoxVMCloudInitEditView(generic.ObjectEditView):
    """Edit view kept for permission parity. The form disables all fields."""

    queryset = ProxmoxVMCloudInit.objects.all()
    form = ProxmoxVMCloudInitForm
    default_return_url = "plugins:netbox_proxbox:proxmoxvmcloudinit_list"


@register_model_view(ProxmoxVMCloudInit, "delete")
class ProxmoxVMCloudInitDeleteView(generic.ObjectDeleteView):
    """Delete a single cloud-init record (e.g. for a removed VM)."""

    queryset = ProxmoxVMCloudInit.objects.all()
    default_return_url = "plugins:netbox_proxbox:proxmoxvmcloudinit_list"

    @sensitive_variables()
    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> object:
        """Own provider cleanup outside NetBox's deletion transaction."""
        from netbox_proxbox.integrations.openbao_cloudinit import (
            cloudinit_mutation_boundary,
        )

        owner = self.get_object(**kwargs)
        with cloudinit_mutation_boundary(
            [owner], [], actor=request.user, request=request
        ):
            return super().post(request, *args, **kwargs)


@register_model_view(ProxmoxVMCloudInit, "bulk_delete", detail=False)
class ProxmoxVMCloudInitBulkDeleteView(generic.BulkDeleteView):
    """Bulk delete cloud-init records from the global list."""

    queryset = ProxmoxVMCloudInit.objects.all()
    filterset = ProxmoxVMCloudInitFilterSet
    table = ProxmoxVMCloudInitTable
    default_return_url = "plugins:netbox_proxbox:proxmoxvmcloudinit_list"

    def _selected_pks(self, request: HttpRequest) -> object:
        if not request.POST.get("_all"):
            return [int(pk) for pk in request.POST.getlist("pk")]
        queryset = self.queryset.model.objects.all()
        if self.filterset is not None:
            queryset = self.filterset(request.GET, queryset, request=request).qs
        return queryset.only("pk").values_list("pk", flat=True)

    def _selected_owners(self, request: HttpRequest) -> list[ProxmoxVMCloudInit]:
        selected = self._selected_pks(request)
        return list(self.queryset.filter(pk__in=selected).order_by("pk"))

    @sensitive_variables()
    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> object:
        """Own provider cleanup for every selected cloud-init owner."""
        from netbox_proxbox.integrations.openbao_cloudinit import (
            cloudinit_mutation_boundary,
        )

        owners = self._selected_owners(request)
        with cloudinit_mutation_boundary(
            owners, [], actor=request.user, request=request
        ):
            return super().post(request, *args, **kwargs)


@register_model_view(VirtualMachine, "proxmox_cloudinit", path="proxmox-cloudinit")
class ProxmoxVMCloudInitTabView(generic.ObjectView):
    """VM detail tab for the Proxmox cloud-init record (gated on row presence)."""

    queryset = VirtualMachine.objects.all()
    template_name = "netbox_proxbox/vm_proxmox_cloudinit.html"
    tab = ViewTab(
        label="Cloud-init",
        visible=virtual_machine_tab_visible(
            lambda obj: ProxmoxVMCloudInit.objects.filter(virtual_machine=obj)
        ),
        badge=lambda obj: 1 if hasattr(obj, "proxmox_cloudinit") else 0,
        permission="netbox_proxbox.view_proxmoxvmcloudinit",
        weight=1150,
        hide_if_empty=True,
    )

    def get_queryset(self, request: HttpRequest) -> object:
        """Restrict parent VMs to those the user may view."""
        return VirtualMachine.objects.restrict(request.user, "view")

    def get_extra_context(
        self, request: HttpRequest, instance: VirtualMachine
    ) -> dict[str, object]:
        """Surface the cloud-init row (if any) for the tab template."""
        cloudinit = ProxmoxVMCloudInit.objects.filter(virtual_machine=instance).first()
        return {
            "cloudinit": cloudinit,
            "cloudinit_rows": _cloudinit_rows(cloudinit) if cloudinit else [],
        }
