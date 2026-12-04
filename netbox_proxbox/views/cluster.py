"""Provide Cluster detail tabs for Proxmox storage and summary."""

from __future__ import annotations

from django.db.models import Q
from django.http import HttpRequest
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from netbox.object_actions import BulkDelete, BulkExport
from netbox.views import generic
from utilities.views import ViewTab, register_model_view
from virtualization.models import Cluster
from virtualization.views import ClusterVirtualMachinesView

from netbox_proxbox.filtersets import ProxmoxStorageFilterSet
from netbox_proxbox.forms import ProxmoxStorageFilterForm
from netbox_proxbox.models import ProxmoxStorage
from netbox_proxbox.object_scope import cluster_tab_visible, is_proxbox_cluster_id
from netbox_proxbox.tables import ProxmoxStorageTable
from netbox_proxbox.views.mixins import TableConfigOverrideMixin


__all__ = (
    "ClusterStoragesTabView",
    "ClusterSummaryTabView",
    "ProxboxClusterBulkDelete",
    "enable_cluster_vm_bulk_delete",
)


def _request_cluster_id(context: object) -> object:
    """Return the cluster primary key from the URL of the rendered request."""
    try:
        request = context["request"]  # type: ignore[index]
    except (KeyError, TypeError):
        return None
    match = getattr(request, "resolver_match", None)
    kwargs = getattr(match, "kwargs", None)
    return kwargs.get("pk") if isinstance(kwargs, dict) else None


class ProxboxClusterBulkDelete(BulkDelete):
    """Offer virtual-machine bulk deletion only on a cluster related to Proxbox.

    NetBox renders a child-view action for every cluster, so the scope decision
    is made here at render time. On a cluster without recorded Proxbox evidence
    the action renders nothing and the tab is identical to stock NetBox. The
    cluster is read from the request URL, which every render path of the tab
    carries, and not from a template context variable.
    """

    @classmethod
    def render(cls, context: object, obj: object, **kwargs: object) -> str:
        if not is_proxbox_cluster_id(_request_cluster_id(context)):
            return ""
        return super().render(context, obj, **kwargs)


def enable_cluster_vm_bulk_delete() -> None:
    """Add the scoped bulk-delete action to NetBox's cluster virtual machines tab.

    NetBox 4.5 through 4.7 declare that tab's actions without a multi-object
    delete, so the selected-row toolbar renders only bulk edit. The scoped
    action is appended and no stock action is removed or replaced. It targets
    NetBox's core bulk-delete view, so the core permission, confirmation,
    changelog, and protected-object handling still apply.
    """
    actions = tuple(ClusterVirtualMachinesView.actions)
    if any(issubclass(action, BulkDelete) for action in actions):
        return
    ClusterVirtualMachinesView.actions = (*actions, ProxboxClusterBulkDelete)


enable_cluster_vm_bulk_delete()


@register_model_view(Cluster, "proxbox-storages", path="storages")
class ClusterStoragesTabView(TableConfigOverrideMixin, generic.ObjectChildrenView):
    """Cluster detail tab listing Proxmox storages for this cluster."""

    queryset = Cluster.objects.all()
    child_model = ProxmoxStorage
    table = ProxmoxStorageTable
    filterset = ProxmoxStorageFilterSet
    filterset_form = ProxmoxStorageFilterForm
    actions = (BulkExport, BulkDelete)
    tab = ViewTab(
        label="Storages",
        visible=cluster_tab_visible,
        badge=lambda obj: ProxmoxStorage.objects.filter(cluster=obj).count(),
        permission="netbox_proxbox.view_proxmoxstorage",
        weight=1000,
    )
    table_exclude = ("cluster",)

    def get_queryset(self, request: HttpRequest):
        """Restrict parent clusters to those the user may view."""
        return Cluster.objects.restrict(request.user, "view")

    def get_children(self, request: HttpRequest, parent: Cluster):
        """Return storages for ``parent`` visible to the current user."""
        return ProxmoxStorage.objects.restrict(request.user, "view").filter(
            cluster=parent
        )


@register_model_view(Cluster, "proxbox-summary", path="summary")
class ClusterSummaryTabView(generic.ObjectView):
    """Cluster detail tab showing Proxmox summary and metrics."""

    queryset = Cluster.objects.all()
    template_name = "netbox_proxbox/cluster/cluster_summary.html"
    tab = ViewTab(
        label="Proxmox Summary",
        visible=cluster_tab_visible,
        permission="netbox_proxbox.view_proxmoxstorage",
        weight=1100,
    )

    def get_extra_context(
        self, request: HttpRequest, instance: Cluster
    ) -> dict[str, object]:
        """Gather Proxmox-related data for this cluster."""
        storages = ProxmoxStorage.objects.restrict(request.user, "view").filter(
            cluster=instance
        )
        storage_count = storages.count()

        from netbox_proxbox.models import ProxmoxEndpoint

        proxmox_endpoint = (
            ProxmoxEndpoint.objects.restrict(request.user, "view")
            .filter(
                Q(netbox_cluster=instance)
                | Q(proxmox_clusters__netbox_cluster=instance)
            )
            .order_by("pk")
            .first()
        )
        summary_rows: list[dict[str, object]] = [
            {"label": _("Cluster Name"), "value": instance.name, "url": None}
        ]
        if proxmox_endpoint is not None:
            summary_rows.append(
                {
                    "label": _("Proxmox Endpoint"),
                    "value": proxmox_endpoint,
                    "url": proxmox_endpoint.get_absolute_url(),
                }
            )
        if storage_count:
            summary_rows.append(
                {
                    "label": _("Storage Count"),
                    "value": storage_count,
                    "url": reverse(
                        "virtualization:cluster_proxbox-storages",
                        kwargs={"pk": instance.pk},
                    ),
                }
            )
        return {
            "cluster": instance,
            "summary_rows": summary_rows,
            "storage_count": storage_count,
            "storages": storages[:10],
            "proxmox_endpoint": proxmox_endpoint,
        }
