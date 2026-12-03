"""Provide NetBox CRUD and tab views for VM snapshot records."""

from django.http import HttpRequest
from netbox.object_actions import (
    AddObject,
    BulkImport,
    BulkExport,
    BulkEdit,
    BulkDelete,
)
from netbox.views import generic
from utilities.views import ViewTab, register_model_view
from virtualization.models import VirtualMachine

from netbox_proxbox.object_scope import virtual_machine_tab_visible
from netbox_proxbox.filtersets import VMSnapshotFilterSet
from netbox_proxbox.forms import (
    VMSnapshotBulkEditForm,
    VMSnapshotFilterForm,
    VMSnapshotForm,
    VMSnapshotImportForm,
)
from netbox_proxbox.models import VMSnapshot
from netbox_proxbox.tables import VMSnapshotTable
from netbox_proxbox.views.mixins import TableConfigOverrideMixin
from netbox_proxbox.views.data_protection import (
    DataProtectionCalendarMixin,
    _snapshot_details,
    _snapshot_label,
)


__all__ = (
    "VMSnapshotView",
    "VMSnapshotListView",
    "VMSnapshotEditView",
    "VMSnapshotDeleteView",
    "VMSnapshotBulkDeleteView",
    "VMSnapshotBulkEditView",
    "VMSnapshotBulkImportView",
    "VMSnapshotTabView",
)


@register_model_view(VMSnapshot, "list", path="", detail=False)
class VMSnapshotListView(DataProtectionCalendarMixin, generic.ObjectListView):
    """Global list of VM snapshots with export and bulk delete actions."""

    queryset = VMSnapshot.objects.all()
    table = VMSnapshotTable
    filterset = VMSnapshotFilterSet
    filterset_form = VMSnapshotFilterForm
    template_name = "netbox_proxbox/vmsnapshot_list.html"
    actions = (AddObject, BulkImport, BulkExport, BulkEdit, BulkDelete)
    calendar_kind = "snapshot"
    calendar_timestamp_field = "snaptime"
    calendar_value_fields = ("virtual_machine__name", "name", "node")
    calendar_label_builder = staticmethod(_snapshot_label)
    calendar_detail_builder = staticmethod(_snapshot_details)
    calendar_url_name = "plugins:netbox_proxbox:vmsnapshot"


@register_model_view(VMSnapshot)
class VMSnapshotView(generic.ObjectView):
    """Detail view for one VM snapshot."""

    queryset = VMSnapshot.objects.all()


@register_model_view(VMSnapshot, "edit")
class VMSnapshotEditView(generic.ObjectEditView):
    """Create or edit a VM snapshot record."""

    queryset = VMSnapshot.objects.all()
    form = VMSnapshotForm
    default_return_url = "plugins:netbox_proxbox:vmsnapshot_list"


@register_model_view(VMSnapshot, "delete")
class VMSnapshotDeleteView(generic.ObjectDeleteView):
    """Delete a single VM snapshot."""

    queryset = VMSnapshot.objects.all()
    default_return_url = "plugins:netbox_proxbox:vmsnapshot_list"


@register_model_view(VMSnapshot, "bulk_delete", detail=False)
class VMSnapshotBulkDeleteView(generic.BulkDeleteView):
    """Bulk delete VM snapshots from the global list."""

    queryset = VMSnapshot.objects.all()
    filterset = VMSnapshotFilterSet
    table = VMSnapshotTable
    default_return_url = "plugins:netbox_proxbox:vmsnapshot_list"


@register_model_view(VMSnapshot, "bulk_edit", path="edit", detail=False)
class VMSnapshotBulkEditView(generic.BulkEditView):
    """Bulk edit VM snapshot records."""

    queryset = VMSnapshot.objects.all()
    filterset = VMSnapshotFilterSet
    table = VMSnapshotTable
    form = VMSnapshotBulkEditForm
    default_return_url = "plugins:netbox_proxbox:vmsnapshot_list"


@register_model_view(VMSnapshot, "bulk_import", path="import", detail=False)
class VMSnapshotBulkImportView(generic.BulkImportView):
    """CSV import for VM snapshot records."""

    queryset = VMSnapshot.objects.all()
    model_form = VMSnapshotImportForm
    default_return_url = "plugins:netbox_proxbox:vmsnapshot_list"


@register_model_view(VirtualMachine, "snapshots", path="snapshots")
class VMSnapshotTabView(TableConfigOverrideMixin, generic.ObjectChildrenView):
    """VM detail tab listing snapshots for that virtual machine."""

    queryset = VirtualMachine.objects.all()
    child_model = VMSnapshot
    table = VMSnapshotTable
    filterset = VMSnapshotFilterSet
    filterset_form = VMSnapshotFilterForm
    actions = (BulkExport, BulkEdit, BulkDelete)
    tab = ViewTab(
        label="Snapshots",
        visible=virtual_machine_tab_visible(
            lambda obj: VMSnapshot.objects.filter(virtual_machine=obj)
        ),
        badge=lambda obj: VMSnapshot.objects.filter(virtual_machine=obj).count(),
        permission="netbox_proxbox.view_vmsnapshot",
        weight=1100,
    )

    def get_queryset(self, request: HttpRequest):
        """Restrict parent VMs to those the user may view."""
        return VirtualMachine.objects.restrict(request.user, "view")

    def get_children(self, request: HttpRequest, parent: VirtualMachine):
        """Return snapshots for ``parent`` visible to the current user."""
        return VMSnapshot.objects.restrict(request.user, "view").filter(
            virtual_machine=parent
        )
