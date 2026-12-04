"""Register plugin UI routes for pages, models, sync actions, and status checks."""

from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.urls import include, path
from django.views.generic import RedirectView
from netbox.registry import registry
from utilities.urls import get_model_urls

from netbox_proxbox import views
from netbox_proxbox.views.apply_jobs import (
    ProxmoxApplyJobCancelView,
    ProxmoxApplyJobListView,
    ProxmoxApplyJobView,
)
from netbox_proxbox.views.deletion_requests import (
    DeletionRequestApproveView,
    DeletionRequestListView,
    DeletionRequestRejectView,
    DeletionRequestView,
)
from netbox_proxbox.views.plan_summary import IntentPlanSummaryView

# The ``sync_now`` package only exposes its views through a lazy ``__getattr__``
# (to dodge circular imports at app-init time), so nothing ever executed their
# ``@register_model_view`` decorators and the plugin-model "Sync Now" actions
# registered no URL at all. Importing them here -- before the
# ``get_model_urls()`` calls below are evaluated -- is what actually registers
# them. Imported for the decorator side effect only.
from netbox_proxbox.views.sync_now import (  # noqa: F401
    backup as _sync_now_backup,
    cluster as _sync_now_cluster,
    node as _sync_now_node,
    snapshot as _sync_now_snapshot,
    storage as _sync_now_storage,
    task_history as _sync_now_task_history,
)
from netbox_proxbox.websocket_client import WebSocketView

app_name = "netbox_proxbox"


_PDM_ENDPOINT_MODEL_NAME = "pdmendpoint"


def _is_pdm_endpoint_base_detail(config: dict) -> bool:
    """Return True for the unnamed per-object detail slot of ``PDMEndpoint``.

    ``register_model_view`` stores the empty string for a model's base detail
    view, so an unnamed ``detail`` registration is the slot that backs
    ``/pdm/endpoints/<pk>/``. Named registrations (``sync_now``, ``edit``, …)
    are separate routes and are never touched.
    """
    return bool(config.get("detail", True)) and not config.get("name")


def _install_pdm_endpoint_detail_override() -> None:
    """Make the Proxbox ``PDMEndpoint`` detail view the only base detail slot.

    NetBox's ``register_model_view`` appends registrations; it does not replace
    an existing view with the same name/path.  ``netbox_pdm`` registers its own
    base detail view for this model, so the Proxbox view — which adds the
    discovered-remotes context — has to displace it explicitly.

    The replacement is **class-aware and idempotent**, which the earlier
    unconditional "drop every base detail registration" was not.  The registry
    is process-global while module imports are cached: a second import or
    reload of this module does *not* re-run the already-imported view modules'
    decorators, so blindly dropping the base detail slot removed the Proxbox
    override itself and left the model with no detail route at all — after
    which ``get_model_urls()`` snapshots a registry that cannot resolve
    ``/pdm/endpoints/<pk>/``.  This helper therefore keeps an override that is
    already installed, removes only *foreign* base detail registrations, and
    refuses to guess when the registry holds a shape it does not recognise.
    """
    # Importing the module runs its ``@register_model_view`` decorators. On a
    # repeat import Python serves the cached module and registers nothing --
    # exactly why the pruning below must never remove an override it finds
    # already in place.
    from netbox_proxbox.views.endpoints.pdm import PDMEndpointView

    model_views = (
        registry["views"]
        .setdefault("netbox_proxbox", {})
        .setdefault(_PDM_ENDPOINT_MODEL_NAME, [])
    )
    base_detail = [
        config for config in model_views if _is_pdm_endpoint_base_detail(config)
    ]
    override = [
        config for config in base_detail if config.get("view") is PDMEndpointView
    ]
    foreign = [
        config for config in base_detail if config.get("view") is not PDMEndpointView
    ]

    if len(override) != 1:
        raise ImproperlyConfigured(
            "netbox-proxbox expected exactly one of its own PDMEndpoint detail "
            f"registrations in the view registry, found {len(override)}."
        )
    if len(foreign) > 1:
        raise ImproperlyConfigured(
            "netbox-proxbox refuses to replace an unrecognised PDMEndpoint "
            f"detail registry shape: {len(foreign)} companion base detail views "
            "are registered."
        )
    if not foreign:
        return

    # Identity, not equality: two registrations can compare equal by value.
    foreign_ids = {id(config) for config in foreign}
    registry["views"]["netbox_proxbox"][_PDM_ENDPOINT_MODEL_NAME] = [
        config for config in model_views if id(config) not in foreign_ids
    ]


urlpatterns = [
    # Home lives at ``home/`` (not the bare plugin root) so its menu-item URL is
    # not a prefix of every other Proxbox page URL. NetBox's sidenav active-link
    # detection (utilities sidenav.ts ``getActiveLinks``) marks a menu item
    # active when its href is a substring of the current URL, which made the
    # "Homepage" entry highlight on every Proxbox page when it sat at the root.
    # The bare root 302-redirects to ``home`` so bookmarks and inbound links to
    # ``/plugins/proxbox/`` keep working.
    path(
        "",
        RedirectView.as_view(
            pattern_name="plugins:netbox_proxbox:home", permanent=False
        ),
        name="home_redirect",
    ),
    path("home/", views.HomeView.as_view(), name="home"),
    path(
        "quick-edit/<str:endpoint_type>/<int:pk>/",
        views.HomeQuickEditView.as_view(),
        name="home_quick_edit",
    ),
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path(
        "data-protection/",
        views.DataProtectionView.as_view(),
        name="data_protection",
    ),
    path("ha/", views.HAClusterView.as_view(), name="ha"),
    path("sitemap.txt", views.SitemapView.as_view(), name="sitemap"),
    path("clusters/", views.ClustersView.as_view(), name="clusters"),
    path("nodes/", views.NodesView.as_view(), name="nodes"),
    # ``ProxmoxCluster``/``ProxmoxNode`` detail routes. Both models have always
    # pointed ``get_absolute_url()`` at ``proxmoxcluster``/``proxmoxnode``, and
    # their ``proxbox_sync_now`` action views were registered, but neither name
    # was ever mounted -- so the reverse failed and the Sync Now action was
    # unreachable (issue #618). Mounting ``get_model_urls`` here registers both
    # the detail view and the already-declared sync-now action.
    path(
        "proxmox-clusters/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxcluster")),
    ),
    path(
        "proxmox-nodes/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxnode")),
    ),
    path(
        "virtual_machines/",
        views.VirtualMachinesView.as_view(),
        name="virtual_machines",
    ),
    path(
        "virtual-machines/<int:pk>/console/session/",
        views.ProxboxVMConsoleSessionView.as_view(),
        name="virtualmachine_console_session",
    ),
    path(
        "lxc_containers/",
        views.LXCContainersView.as_view(),
        name="lxc_containers",
    ),
    path(
        "soft-deleted-vms/",
        views.SoftDeletedVirtualMachinesView.as_view(),
        name="soft_deleted_vms",
    ),
    path(
        "soft-deleted-vms/delete/",
        views.SoftDeletedVirtualMachinesBulkDeleteView.as_view(),
        name="soft_deleted_vms_bulk_delete",
    ),
    path("interfaces/", views.InterfacesView.as_view(), name="interfaces"),
    path(
        "guest-vm-interfaces/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "guestvminterface")),
    ),
    path(
        "guest-vm-interfaces/",
        include(get_model_urls("netbox_proxbox", "guestvminterface", detail=False)),
    ),
    path(
        "guest-vm-interface-addresses/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "guestvminterfaceaddress")),
    ),
    path(
        "guest-vm-interface-addresses/",
        include(
            get_model_urls(
                "netbox_proxbox",
                "guestvminterfaceaddress",
                detail=False,
            )
        ),
    ),
    path("ip-addresses/", views.IPAddressesView.as_view(), name="ip_addresses"),
    path("virtual-disks/", views.VirtualDisksView.as_view(), name="virtual_disks"),
    path("contributing/", views.ContributingView.as_view(), name="contributing"),
    path("community/", views.CommunityView.as_view(), name="community"),
    path("discussions/", views.discussions_redirect, name="discussions"),
    path(
        "endpoints/proxmox/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxendpoint")),
    ),
    path(
        "endpoints/proxmox/",
        include(get_model_urls("netbox_proxbox", "proxmoxendpoint", detail=False)),
    ),
    path(
        "endpoint-services/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxendpointservice")),
    ),
    path(
        "endpoint-services/",
        include(
            get_model_urls("netbox_proxbox", "proxmoxendpointservice", detail=False)
        ),
    ),
    path(
        "service-ssh-credentials/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "servicesshcredential")),
    ),
    path(
        "service-ssh-credentials/",
        include(get_model_urls("netbox_proxbox", "servicesshcredential", detail=False)),
    ),
    path(
        "endpoints/netbox/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "netboxendpoint")),
    ),
    path(
        "endpoints/netbox/",
        include(get_model_urls("netbox_proxbox", "netboxendpoint", detail=False)),
    ),
    path(
        "endpoints/fastapi/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "fastapiendpoint")),
    ),
    path(
        "endpoints/fastapi/",
        include(get_model_urls("netbox_proxbox", "fastapiendpoint", detail=False)),
    ),
    path(
        "ssh-credentials/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "nodesshcredential")),
    ),
    path(
        "ssh-credentials/",
        include(get_model_urls("netbox_proxbox", "nodesshcredential", detail=False)),
    ),
    path(
        "storage/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxstorage")),
    ),
    path(
        "storage/",
        include(get_model_urls("netbox_proxbox", "proxmoxstorage", detail=False)),
    ),
    path("backups/<int:pk>/", include(get_model_urls("netbox_proxbox", "vmbackup"))),
    path(
        "backups/", include(get_model_urls("netbox_proxbox", "vmbackup", detail=False))
    ),
    path(
        "vm-templates/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxvmtemplate")),
    ),
    path(
        "vm-templates/",
        include(get_model_urls("netbox_proxbox", "proxmoxvmtemplate", detail=False)),
    ),
    path(
        "metrics/influxdb/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxmetricsinfluxdb")),
    ),
    path(
        "metrics/influxdb/",
        include(
            get_model_urls(
                "netbox_proxbox",
                "proxmoxmetricsinfluxdb",
                detail=False,
            )
        ),
    ),
    path(
        "backup-routines/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "backuproutine")),
    ),
    path(
        "backup-routines/",
        include(get_model_urls("netbox_proxbox", "backuproutine", detail=False)),
    ),
    path(
        "cloud-image-templates/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "cloudimagetemplate")),
    ),
    path(
        "cloud-image-templates/",
        include(get_model_urls("netbox_proxbox", "cloudimagetemplate", detail=False)),
    ),
    path(
        "replications/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "replication")),
    ),
    path(
        "replications/",
        include(get_model_urls("netbox_proxbox", "replication", detail=False)),
    ),
    path(
        "snapshots/<int:pk>/", include(get_model_urls("netbox_proxbox", "vmsnapshot"))
    ),
    path(
        "snapshots/",
        include(get_model_urls("netbox_proxbox", "vmsnapshot", detail=False)),
    ),
    path(
        "task-history/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "vmtaskhistory")),
    ),
    path(
        "task-history/",
        include(get_model_urls("netbox_proxbox", "vmtaskhistory", detail=False)),
    ),
    path(
        "vm-cloudinit/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxvmcloudinit")),
    ),
    path(
        "vm-cloudinit/",
        include(get_model_urls("netbox_proxbox", "proxmoxvmcloudinit", detail=False)),
    ),
    path(
        "vm-intents/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxvmintent")),
    ),
    path(
        "vm-intents/",
        include(get_model_urls("netbox_proxbox", "proxmoxvmintent", detail=False)),
    ),
    path(
        "branch-intents/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxboxbranchintent")),
    ),
    path(
        "branch-intents/",
        include(get_model_urls("netbox_proxbox", "proxboxbranchintent", detail=False)),
    ),
    # Firewall models
    path(
        "firewall/security-groups/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewallsecuritygroup")),
    ),
    path(
        "firewall/security-groups/",
        include(
            get_model_urls(
                "netbox_proxbox", "proxmoxfirewallsecuritygroup", detail=False
            )
        ),
    ),
    path(
        "firewall/rules/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewallrule")),
    ),
    path(
        "firewall/rules/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewallrule", detail=False)),
    ),
    path(
        "firewall/ipsets/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewallipset")),
    ),
    path(
        "firewall/ipsets/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewallipset", detail=False)),
    ),
    path(
        "firewall/ipset-entries/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewallipsetentry")),
    ),
    path(
        "firewall/ipset-entries/",
        include(
            get_model_urls("netbox_proxbox", "proxmoxfirewallipsetentry", detail=False)
        ),
    ),
    path(
        "firewall/aliases/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewallalias")),
    ),
    path(
        "firewall/aliases/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewallalias", detail=False)),
    ),
    path(
        "firewall/options/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxfirewalloptions")),
    ),
    path(
        "firewall/options/",
        include(
            get_model_urls("netbox_proxbox", "proxmoxfirewalloptions", detail=False)
        ),
    ),
    # SDN models
    path(
        "sdn/fabrics/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnfabric")),
    ),
    path(
        "sdn/fabrics/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnfabric", detail=False)),
    ),
    path(
        "sdn/controllers/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdncontroller")),
    ),
    path(
        "sdn/controllers/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdncontroller", detail=False)),
    ),
    path(
        "sdn/zones/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnzone")),
    ),
    path(
        "sdn/zones/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnzone", detail=False)),
    ),
    path(
        "sdn/vnets/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnvnet")),
    ),
    path(
        "sdn/vnets/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnvnet", detail=False)),
    ),
    path(
        "sdn/subnets/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnsubnet")),
    ),
    path(
        "sdn/subnets/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnsubnet", detail=False)),
    ),
    path(
        "sdn/bindings/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnbinding")),
    ),
    path(
        "sdn/bindings/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnbinding", detail=False)),
    ),
    path(
        "sdn/route-maps/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnroutemap")),
    ),
    path(
        "sdn/route-maps/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnroutemap", detail=False)),
    ),
    path(
        "sdn/prefix-lists/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnprefixlist")),
    ),
    path(
        "sdn/prefix-lists/",
        include(get_model_urls("netbox_proxbox", "proxmoxsdnprefixlist", detail=False)),
    ),
    # Datacenter models
    path(
        "datacenter/cpu-models/<int:pk>/",
        include(get_model_urls("netbox_proxbox", "proxmoxdatacentercpumodel")),
    ),
    path(
        "datacenter/cpu-models/",
        include(
            get_model_urls("netbox_proxbox", "proxmoxdatacentercpumodel", detail=False)
        ),
    ),
    # HA operational actions (AJAX POST)
    path("ha/arm/", views.HaArmView.as_view(), name="ha_arm"),
    path("ha/disarm/", views.HaDisarmView.as_view(), name="ha_disarm"),
    path("sync/devices/", views.sync_devices, name="sync_devices"),
    path("sync/storage/", views.sync_storage, name="sync_storage"),
    path(
        "sync/selected/virtual-machines/",
        views.sync_selected_virtual_machines,
        name="sync_selected_virtual_machines",
    ),
    path(
        "sync/selected/backups/",
        views.sync_selected_vm_backups,
        name="sync_selected_vm_backups",
    ),
    path(
        "sync/selected/snapshots/",
        views.sync_selected_vm_snapshots,
        name="sync_selected_vm_snapshots",
    ),
    path(
        "sync/selected/storage/",
        views.sync_selected_storage,
        name="sync_selected_storage",
    ),
    path(
        "sync/selected/task-history/",
        views.sync_selected_vm_task_history,
        name="sync_selected_vm_task_history",
    ),
    path(
        "sync/virtual-machines/",
        views.sync_virtual_machines,
        name="sync_virtual_machines",
    ),
    path(
        "sync/virtual-machines/backups/", views.sync_vm_backups, name="sync_vm_backups"
    ),
    path(
        "sync/virtual-machines/snapshots/",
        views.sync_vm_snapshots,
        name="sync_vm_snapshots",
    ),
    path(
        "sync/backup-routines/",
        views.sync_backup_routines,
        name="sync_backup_routines",
    ),
    path(
        "sync/replications/",
        views.sync_replications,
        name="sync_replications",
    ),
    path(
        "sync/virtual-machines/virtual-disks/",
        views.sync_virtual_disks,
        name="sync_virtual_disks",
    ),
    path(
        "sync/network-interfaces/",
        views.sync_network_interfaces,
        name="sync_network_interfaces",
    ),
    path(
        "sync/ip-addresses/",
        views.sync_ip_addresses,
        name="sync_ip_addresses",
    ),
    path("sync/full-update/", views.sync_full_update, name="sync_full_update"),
    path(
        "intent/apply-jobs/",
        ProxmoxApplyJobListView.as_view(),
        name="proxmoxapplyjob_list",
    ),
    path(
        "intent/apply-jobs/<int:pk>/",
        ProxmoxApplyJobView.as_view(),
        name="proxmoxapplyjob",
    ),
    path(
        "intent/apply-jobs/<int:pk>/cancel/",
        ProxmoxApplyJobCancelView.as_view(),
        name="proxmoxapplyjob_cancel",
    ),
    path(
        "intent/plan-summary/<int:branch_id>/",
        IntentPlanSummaryView.as_view(),
        name="plan_summary",
    ),
    path(
        "intent/deletion-requests/",
        DeletionRequestListView.as_view(),
        name="deletionrequest_list",
    ),
    path(
        "intent/deletion-requests/<int:pk>/",
        DeletionRequestView.as_view(),
        name="deletionrequest",
    ),
    path(
        "intent/deletion-requests/<int:pk>/approve/",
        DeletionRequestApproveView.as_view(),
        name="deletionrequest_approve",
    ),
    path(
        "intent/deletion-requests/<int:pk>/reject/",
        DeletionRequestRejectView.as_view(),
        name="deletionrequest_reject",
    ),
    path("sync/schedule/", views.ScheduleSyncView.as_view(), name="schedule_sync"),
    path("settings/", views.SettingsView.as_view(), name="settings"),
    path(
        "settings/encryption/rotate/",
        views.EncryptionKeyRotateView.as_view(),
        name="encryption_key_rotate",
    ),
    path(
        "settings/encryption/reset/",
        views.EncryptedSecretResetView.as_view(),
        name="encrypted_secret_reset",
    ),
    path(
        "sync-state/bootstrap-status/",
        views.BootstrapStatusView.as_view(),
        name="bootstrap_status",
    ),
    path(
        "sync-state/repair/",
        views.RepairSyncStateView.as_view(),
        name="repair_sync_state",
    ),
    # Deliberately not registered in ``navigation.py``: the repair page is an
    # operator recovery action reached from the Proxbox home page footer.
    path(
        "sync-state/",
        views.SyncStateRepairPageView.as_view(),
        name="sync_state_repair_page",
    ),
    path(
        "sync/schedule/quick/",
        views.QuickScheduleSyncFromHomeView.as_view(),
        name="schedule_sync_quick",
    ),
    path(
        "keepalive-status/<str:service>/<int:pk>/",
        views.get_service_status,
        name="keepalive_status",
    ),
    path("proxmox-card/<int:pk>/", views.get_proxmox_card, name="proxmox_card"),
    path("websocket/<str:message>", WebSocketView.as_view(), name="websocket"),
    path("jobs/<int:pk>/stream/", views.JobStreamSSEView.as_view(), name="job_stream"),
    # Proxbox-only view of core Jobs. The "Sync Jobs" menu entry points here
    # rather than at ``core:job_list``, which lists every job in the instance.
    path("jobs/", views.ProxboxJobListView.as_view(), name="job_list"),
    path("logs/", views.BackendLogsView.as_view(), name="backend_logs"),
    path("logs/data/", views.BackendLogsDataView.as_view(), name="backend_logs_data"),
    path(
        "logs/stream/",
        views.BackendLogsStreamView.as_view(),
        name="backend_logs_stream",
    ),
    path(
        "logs/path/",
        views.BackendLogPathUpdateView.as_view(),
        name="backend_logs_path_update",
    ),
]

# PDMEndpoint and PDMRemote have app_label="netbox_proxbox", so NetBox's
# get_action_url() generates "plugins:netbox_proxbox:pdmendpoint_edit" etc.
# The CRUD views live in netbox_pdm, but they must also be reachable under this
# namespace — otherwise ActionsColumn crashes the list page with NoReverseMatch.
if apps.is_installed("netbox_pdm"):
    import netbox_pdm.views as _netbox_pdm_views  # noqa: F401 — triggers @register_model_view

    _install_pdm_endpoint_detail_override()

    urlpatterns += [
        path(
            "pdm/endpoints/",
            include(get_model_urls("netbox_proxbox", "pdmendpoint", detail=False)),
        ),
        path(
            "pdm/endpoints/<int:pk>/",
            include(get_model_urls("netbox_proxbox", "pdmendpoint")),
        ),
        path(
            "pdm/remotes/",
            include(get_model_urls("netbox_proxbox", "pdmremote", detail=False)),
        ),
        path(
            "pdm/remotes/<int:pk>/",
            include(get_model_urls("netbox_proxbox", "pdmremote")),
        ),
    ]
