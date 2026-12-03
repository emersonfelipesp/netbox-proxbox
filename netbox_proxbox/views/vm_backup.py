"""Provide NetBox CRUD and tab views for VM backup records."""

from django.http import HttpRequest
from netbox.object_actions import BulkDelete, BulkExport
from netbox.views import generic
from utilities.views import ViewTab, register_model_view
from virtualization.models import VirtualMachine

from netbox_proxbox.object_scope import virtual_machine_tab_visible
from netbox_proxbox.filtersets import VMBackupFilterSet
from netbox_proxbox.forms import VMBackupFilterForm, VMBackupForm
from netbox_proxbox.models import VMBackup
from netbox_proxbox.tables import VMBackupTable
from netbox_proxbox.views.mixins import TableConfigOverrideMixin
from netbox_proxbox.views.data_protection import (
    DataProtectionCalendarMixin,
    _backup_details,
    _backup_label,
)


__all__ = (
    "VMBackupView",
    "VMBackupListView",
    "VMBackupEditView",
    "VMBackupDeleteView",
    "VMBackupBulkDeleteView",
    "VMBackupTabView",
)


@register_model_view(VMBackup, "list", path="", detail=False)
class VMBackupListView(DataProtectionCalendarMixin, generic.ObjectListView):
    """Global list of VM backups with export and bulk delete actions."""

    queryset = VMBackup.objects.all()
    table = VMBackupTable
    filterset = VMBackupFilterSet
    filterset_form = VMBackupFilterForm
    template_name = "netbox_proxbox/vmbackup_list.html"
    actions = (BulkExport, BulkDelete)
    calendar_kind = "backup"
    calendar_timestamp_field = "creation_time"
    calendar_value_fields = (
        "virtual_machine__name",
        "virtual_machine__device__name",
        "volume_id",
    )
    calendar_label_builder = staticmethod(_backup_label)
    calendar_detail_builder = staticmethod(_backup_details)
    calendar_url_name = "plugins:netbox_proxbox:vmbackup"


@register_model_view(VMBackup)
class VMBackupView(generic.ObjectView):
    """Detail view for one VM backup."""

    queryset = VMBackup.objects.all()


@register_model_view(VMBackup, "edit")
class VMBackupEditView(generic.ObjectEditView):
    """Create or edit a VM backup record."""

    queryset = VMBackup.objects.all()
    form = VMBackupForm
    default_return_url = "plugins:netbox_proxbox:vmbackup_list"


@register_model_view(VMBackup, "delete")
class VMBackupDeleteView(generic.ObjectDeleteView):
    """Delete a single VM backup."""

    queryset = VMBackup.objects.all()
    default_return_url = "plugins:netbox_proxbox:vmbackup_list"


@register_model_view(VMBackup, "bulk_delete", detail=False)
class VMBackupBulkDeleteView(generic.BulkDeleteView):
    """Bulk delete VM backups from the global list."""

    queryset = VMBackup.objects.all()
    filterset = VMBackupFilterSet
    table = VMBackupTable
    default_return_url = "plugins:netbox_proxbox:vmbackup_list"


@register_model_view(VirtualMachine, "backups", path="backups")
class VMBackupTabView(TableConfigOverrideMixin, generic.ObjectChildrenView):
    """VM detail tab listing backups for that virtual machine."""

    queryset = VirtualMachine.objects.all()
    child_model = VMBackup
    table = VMBackupTable
    filterset = VMBackupFilterSet
    filterset_form = VMBackupFilterForm
    actions = (BulkExport, BulkDelete)
    tab = ViewTab(
        label="Backups",
        visible=virtual_machine_tab_visible(
            lambda obj: VMBackup.objects.filter(virtual_machine=obj)
        ),
        badge=lambda obj: VMBackup.objects.filter(virtual_machine=obj).count(),
        permission="netbox_proxbox.view_vmbackup",
        weight=1000,
    )

    def get_queryset(self, request: HttpRequest):
        """Restrict parent VMs to those the user may view."""
        return VirtualMachine.objects.restrict(request.user, "view")

    def get_children(self, request: HttpRequest, parent: VirtualMachine):
        """Return backups for ``parent`` visible to the current user."""
        return VMBackup.objects.restrict(request.user, "view").filter(
            virtual_machine=parent
        )
