"""NetBox plugin template hooks (see PluginConfig template_extensions)."""

from __future__ import annotations

from urllib.parse import urlsplit

from core.choices import JobStatusChoices
from core.models import Job
from django.urls import NoReverseMatch, reverse
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _
from netbox.plugins import PluginTemplateExtension
from utilities.permissions import get_permission_for_model
from utilities.views import get_viewname
from virtualization.models import VirtualMachine

from netbox_proxbox.backend_errors import (
    CLUSTER_PERMISSION_DENIED,
    job_cluster_permission_denied,
)
from netbox_proxbox.branch_intent_template import branch_intent_template_extensions
from netbox_proxbox.bug_report import build_bug_report_context, is_reportable_status
from netbox_proxbox.intent.firewall_common import resolve_firewall_endpoint
from netbox_proxbox.jobs import is_proxbox_sync_job
from netbox_proxbox.models import (
    ProxmoxCluster,
    ProxmoxEndpointService,
    ProxmoxFirewallAlias,
    ProxmoxFirewallIPSet,
    ProxmoxFirewallIPSetEntry,
    ProxmoxFirewallOptions,
    ProxmoxFirewallRule,
    ProxmoxFirewallSecurityGroup,
    ProxmoxNode,
    ProxmoxStorage,
    ProxmoxVMIntent,
    VMBackup,
    VMSnapshot,
    VMTaskHistory,
)
from netbox_proxbox.object_scope import is_proxbox_virtual_machine
from netbox_proxbox.services.endpoint_enabled import endpoint_is_enabled
from netbox_proxbox.ui_rows import has_display_value
from netbox_proxbox.views.operational import resolve_vm_endpoint_context
from netbox_proxbox.views.proxbox_access import (
    permission_enqueue_proxbox_sync,
    user_can_run_endpoint_action,
)
from netbox_proxbox.vm_identity import vm_exists_in_proxmox

__all__ = (
    "ProxboxJobTemplateExtension",
    "ProxboxIPAddressServicesTemplateExtension",
    "ProxboxSyncStateTemplateExtension",
    "ProxboxVirtualMachineTemplateExtension",
    "ProxmoxClusterTemplateExtension",
    "ProxmoxFirewallPushTemplateExtension",
    "ProxmoxNodeTemplateExtension",
    "ProxmoxStorageTemplateExtension",
    "VMBackupTemplateExtension",
    "VMSnapshotTemplateExtension",
    "VMTaskHistoryTemplateExtension",
    "template_extensions",
)


def _sync_now_action_url(target) -> str | None:
    """Reverse the registered ``proxbox_sync_now`` action URL for *target*.

    Returns ``None`` when the action is not registered for the target's model,
    so callers can hide the button instead of rendering a POST that 404s
    (issue #294: the old approach concatenated ``get_absolute_url()`` with a
    hard-coded action suffix, silently assuming a route that
    ``register_model_view`` may never have mounted).
    """
    viewname = get_viewname(target, "proxbox_sync_now")
    try:
        return reverse(viewname, kwargs={"pk": target.pk})
    except NoReverseMatch:
        return None


def _optional_related(obj: object, relation: str) -> object | None:
    """Return an optional reverse one-to-one relation without raising."""
    try:
        return getattr(obj, relation, None)
    except AttributeError:
        return None


def _intent_can_be_set(vm: object) -> bool:
    """Return whether a first Proxmox intent may be offered for this VM.

    Setting an intent belongs to the workflow that creates a new virtual
    machine. The VM must satisfy the shared Proxbox relation resolver, and an
    already-reflected VM or an unreadable state hides the button.
    """
    if not is_proxbox_virtual_machine(vm):
        return False
    try:
        if vm_exists_in_proxmox(vm):
            return False
    except Exception:  # noqa: BLE001 - an unreadable state must fail closed
        return False
    return True


def _ssh_key_count(cloud_init: object | None) -> int:
    """Count reflected cloud-init SSH keys without exposing their contents."""
    sshkeys = str(getattr(cloud_init, "sshkeys", "") or "")
    return sum(1 for line in sshkeys.splitlines() if line.strip())


_VM_CARD_FIELD_SPECS = (
    (_("Proxmox VM ID"), "proxmox_vm_id", "value", ()),
    (_("Proxmox guest UID"), "proxmox_vm_uid", "value", ()),
    (_("Proxmox cluster UID"), "proxmox_cluster_uid", "value", ()),
    (_("VM type"), "proxmox_vm_type", "value", ()),
    (_("Endpoint"), "endpoint", "related", ("proxmox_endpoint_raw_id",)),
    (_("Node"), "proxmox_node", "related", ("proxmox_node_name",)),
    (_("Cluster"), "proxmox_cluster", "related", ("proxmox_cluster_name",)),
    (_("Status"), "proxmox_status", "value", ()),
    (_("Start at boot"), "proxmox_start_at_boot", "boolean", ()),
    (
        _("Unprivileged container"),
        "proxmox_unprivileged_container",
        "boolean",
        (),
    ),
    (_("QEMU guest agent"), "proxmox_qemu_agent", "boolean", ()),
    (_("Search domain"), "proxmox_search_domain", "value", ()),
    (_("Proxmox tags"), "proxmox_tags", "value", ()),
    (_("Operating system"), "proxmox_os", "value", ()),
    (_("Storage"), "proxmox_storage", "value", ()),
    (_("Disk (GB)"), "proxmox_disk", "value", ()),
    (_("Network interfaces"), "proxmox_interfaces", "value", ()),
    (_("Proxmox VMID reference"), "proxmox_vmid", "value", ()),
    (_("Notes"), "proxmox_notes", "value", ()),
    (_("TCP states"), "proxmox_tcp_states", "value", ()),
    (_("CPU type"), "proxmox_cpu_type", "value", ()),
    (_("Storage IDs"), "proxmox_storage_ids", "value", ()),
    (_("Storage names"), "proxmox_storage_names", "value", ()),
    (_("Device names"), "proxmox_device_names", "value", ()),
    (_("Proxmox interface"), "proxmox_link", "external", ()),
)

_INTENT_FIELD_SPECS = (
    (_("Target node"), "target_node", False),
    (_("Target storage"), "target_storage", False),
    (_("ISO"), "iso", False),
    (_("Template VMID"), "template_vmid", False),
    (_("LXC swap"), "swap", False),
    (_("LXC rootfs"), "rootfs", False),
    (_("LXC OS template"), "ostemplate", False),
    (_("Cloud-init user"), "cloud_init_user", False),
    (_("Intent state"), "intent_state", False),
    (_("Last apply run"), "last_apply_run_id", False),
    (_("Cloud-init SSH keys"), "cloud_init_ssh_keys", True),
    (_("Cloud-init user-data"), "cloud_init_user_data", True),
    (_("Cloud-init network"), "cloud_init_network", True),
)


_SYNC_STATE_CARD_FIELD_SPECS = {
    "dcim.device": (
        # The raw id is the fallback rather than an em dash: when the endpoint
        # lookup did not resolve, that recorded integer is the only handle an
        # operator has for identifying which endpoint the sync came from, and
        # dropping it turns a recoverable state into an unexplained blank.
        ("Endpoint", "endpoint", "related", ("proxmox_endpoint_raw_id",)),
        ("Node", "proxmox_node", "related", ("proxmox_node_name",)),
        (
            "Cluster",
            "proxmox_cluster",
            "related",
            ("proxmox_cluster_name",),
        ),
        ("Proxmox interface", "proxmox_link", "external", ()),
        ("Proxmox tags", "proxmox_tags", "value", ()),
        ("Operating system", "proxmox_os", "value", ()),
        ("Storage", "proxmox_storage", "value", ()),
        ("Disk (GB)", "proxmox_disk", "value", ()),
        ("Network interfaces", "proxmox_interfaces", "value", ()),
        ("Proxmox VMID", "proxmox_vmid", "value", ()),
        ("Notes", "proxmox_notes", "value", ()),
        ("TCP states", "proxmox_tcp_states", "value", ()),
        ("CPU type", "proxmox_cpu_type", "value", ()),
        ("Storage IDs", "proxmox_storage_ids", "value", ()),
        ("Storage names", "proxmox_storage_names", "value", ()),
        ("Device names", "proxmox_device_names", "value", ()),
        ("Chassis manufacturer", "hardware_chassis_manufacturer", "value", ()),
        ("Chassis product", "hardware_chassis_product", "value", ()),
        ("Chassis serial", "hardware_chassis_serial", "value", ()),
    ),
    "dcim.interface": (
        ("NIC speed (Gbps)", "nic_speed_gbps", "value", ()),
        ("NIC duplex", "nic_duplex", "value", ()),
        ("NIC link up", "nic_link", "boolean", ()),
    ),
    "dcim.manufacturer": (),
    "dcim.site": (),
    "dcim.devicerole": (),
    "dcim.devicetype": (),
    "ipam.ipaddress": (
        ("Proxmox interface", "proxmox_interface", "value", ()),
        ("Proxmox MAC", "proxmox_mac", "value", ()),
        ("IP addresses", "proxmox_ip_addresses", "value", ()),
    ),
    "ipam.vlan": (("Proxmox VLAN ID", "proxmox_vlan_id", "value", ()),),
    "virtualization.cluster": (
        (
            "Proxmox cluster",
            "proxmox_cluster",
            "related",
            ("proxmox_cluster_name", "proxmox_cluster_raw_id"),
        ),
        ("Cluster status", "proxmox_cluster_status", "value", ()),
    ),
    "virtualization.clustergroup": (
        ("Cluster name", "proxmox_cluster_name", "value", ()),
        ("Cluster status", "proxmox_cluster_status", "value", ()),
    ),
    "virtualization.clustertype": (),
    "virtualization.virtualdisk": (
        (
            "Proxmox storage",
            "proxbox_storage",
            "related",
            ("proxbox_storage_raw_value", "proxbox_storage_raw_id"),
        ),
    ),
    "virtualization.vminterface": (
        (
            "Proxmox bridge",
            "proxbox_bridge",
            "related",
            ("proxbox_bridge_raw_value", "proxbox_bridge_raw_id"),
        ),
    ),
}

_SYNC_STATE_CARD_SELECT_RELATED = {
    "dcim.device": (
        "proxbox_sync_state__endpoint",
        "proxbox_sync_state__proxmox_node",
        "proxbox_sync_state__proxmox_cluster",
    ),
    "virtualization.cluster": ("proxbox_sync_state__proxmox_cluster",),
    "virtualization.virtualdisk": ("proxbox_sync_state__proxbox_storage",),
    "virtualization.vminterface": ("proxbox_sync_state__proxbox_bridge",),
}


def _model_label(obj: object) -> str:
    meta = getattr(obj, "_meta", None)
    return f"{getattr(meta, 'app_label', '')}.{getattr(meta, 'model_name', '')}"


def _first_state_value(sync_state: object, *names: str) -> object | None:
    for name in names:
        value = getattr(sync_state, name, None)
        if value not in (None, ""):
            return value
    return None


def _object_url(obj: object | None) -> str | None:
    get_absolute_url = getattr(obj, "get_absolute_url", None)
    if not callable(get_absolute_url):
        return None
    try:
        return str(get_absolute_url())
    except (AttributeError, NoReverseMatch, TypeError, ValueError):
        return None


def _safe_external_url(value: object | None) -> str | None:
    raw = str(value or "").strip()
    try:
        parsed = urlsplit(raw)
        parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    return raw


def _visible_related(user: object, related: object | None) -> object | None:
    """Return the related object only when this user is allowed to see it.

    A sidecar links objects the viewer may not be permitted to see -- a Proxmox
    endpoint, node, cluster, storage, or a bridge interface. Rendering their
    name and detail URL would disclose both the existence and the identity of an
    object the caller is denied, to anyone who can view the core object the card
    is attached to. That is the same object-permission boundary the plugin's
    other detail surfaces already respect by resolving through
    ``restrict(request.user, "view")``.

    An object the caller cannot see is treated exactly as an unresolved
    relation: the card falls back to the name recorded on the sidecar and
    renders no link, which is what it already does when the foreign key is
    null. A manager without ``restrict`` fails closed rather than assuming
    visibility.
    """
    return _resolve_related(user, related)[0]


# Rendered in place of a related object the caller is not allowed to see. A
# denied relation must not fall back to the name recorded on the sidecar: that
# string *is* the object's identity, so showing it would disclose exactly what
# the permission check just refused. A genuinely unresolved relation is a
# different state and still shows its recorded name, which is useful and
# discloses nothing.
RESTRICTED_LABEL = "Restricted"


def _resolve_related(
    user: object, related: object | None
) -> tuple[object | None, bool]:
    """Return ``(visible_object, denied)`` for a sidecar relation."""
    if related is None:
        return None, False
    manager = getattr(type(related), "objects", None)
    restrict = getattr(manager, "restrict", None)
    if not callable(restrict):
        return None, True
    try:
        visible = restrict(user, "view").filter(pk=related.pk).exists()
    except (AttributeError, TypeError, ValueError):
        return None, True
    return (related, False) if visible else (None, True)


def _row_has_value(row: dict[str, object]) -> bool:
    """Return whether a card row carries data worth displaying.

    A row without a value is omitted instead of rendered as a dash, so a card
    lists only what the synchronization recorded. ``False`` and ``0`` are
    recorded values and stay; ``None``, an empty string, and an empty
    collection are not.
    """
    return has_display_value(row.get("value"))


def _card_rows_from_specs(
    specs: tuple[tuple[object, str, str, tuple[str, ...]], ...],
    source: object,
    user: object = None,
) -> list[dict[str, object]]:
    """Build populated card rows from field specifications."""
    rows: list[dict[str, object]] = []
    # Resolved once: the external Proxmox link is suppressed on the same
    # authorization as the endpoint relation itself.
    _resolved_endpoint, endpoint_denied = _resolve_related(
        user, getattr(source, "endpoint", None)
    )
    for label, field_name, kind, fallback_names in specs:
        value = getattr(source, field_name, None)
        url = None
        if kind == "related":
            related, denied = _resolve_related(user, value)
            if denied:
                rows.append(
                    {
                        "label": label,
                        "value": RESTRICTED_LABEL,
                        "url": None,
                        "date": False,
                    }
                )
                continue
            value = related or _first_state_value(source, *fallback_names)
            url = _object_url(related)
            if related is None and isinstance(value, int):
                # A bare integer here is a recorded *_raw_id, not a name. Say
                # so, or the card shows a number with no indication of what it
                # is or why the relation is missing.
                value = f"Unresolved ID {value}"
        elif kind == "external":
            # The link carries the Proxmox origin and object path, which is
            # endpoint information in itself. Sanitising the URL is not enough:
            # for a viewer denied the endpoint relation it discloses the very
            # thing that check withheld.
            url = None if endpoint_denied else _safe_external_url(value)
            value = "Open in Proxmox" if url else None
        elif kind == "boolean":
            value = None if value is None else (_("Yes") if value else _("No"))
        rows.append({"label": label, "value": value, "url": url, "date": False})
    return [row for row in rows if _row_has_value(row)]


def _sync_state_card_rows(
    model_label: str, sync_state: object, user: object = None
) -> list[dict[str, object]]:
    """Build the populated rows of a sync-state card, omitting empty ones."""
    rows = _card_rows_from_specs(
        _SYNC_STATE_CARD_FIELD_SPECS[model_label], sync_state, user
    )

    rows.extend(
        (
            {
                "label": _("Last synced"),
                "value": getattr(sync_state, "proxmox_last_updated", None),
                "url": None,
                "date": True,
            },
            {
                "label": _("Last run ID"),
                "value": getattr(sync_state, "last_run_id", None),
                "url": None,
                "date": False,
            },
        )
    )
    return [row for row in rows if _row_has_value(row)]


def _vm_card_rows(
    sync_state: object | None,
    cloud_init: object | None,
    user: object = None,
) -> list[dict[str, object]]:
    """Return populated reflection rows for the VM card."""
    rows = (
        _card_rows_from_specs(_VM_CARD_FIELD_SPECS, sync_state, user)
        if sync_state is not None
        else []
    )
    if sync_state is not None:
        rows.extend(
            row
            for row in (
                {
                    "label": _("Last synced"),
                    "value": getattr(sync_state, "proxmox_last_updated", None),
                    "url": None,
                    "date": True,
                },
                {
                    "label": _("Last run ID"),
                    "value": getattr(sync_state, "last_run_id", None),
                    "url": None,
                    "date": False,
                },
            )
            if _row_has_value(row)
        )
    if cloud_init is not None:
        key_count = _ssh_key_count(cloud_init)
        cloud_rows = (
            {
                "label": _("Cloud-init user"),
                "value": getattr(cloud_init, "ciuser", None),
                "url": None,
                "date": False,
            },
            {
                "label": _("Cloud-init ipconfig0"),
                "value": getattr(cloud_init, "ipconfig0", None),
                "url": None,
                "date": False,
            },
            {
                "label": _("Stored SSH keys"),
                "value": key_count if key_count else None,
                "url": None,
                "date": False,
            },
        )
        rows.extend(row for row in cloud_rows if _row_has_value(row))
    return rows


def _intent_card_rows(intent: object) -> list[dict[str, object]]:
    """Return only populated intent fields."""
    rows = [
        {
            "label": label,
            "value": getattr(intent, field_name, None),
            "multiline": multiline,
        }
        for label, field_name, multiline in _INTENT_FIELD_SPECS
    ]
    return [row for row in rows if _row_has_value(row)]


def _mapping_value(value: object, key: str) -> object | None:
    """Read one mapping key without accepting non-mapping job metadata."""
    return value.get(key) if isinstance(value, dict) else None


def _job_runtime_context(job: object) -> dict[str, object] | None:
    """Return populated runtime-panel context, or ``None`` for no content."""
    data = getattr(job, "data", None)
    block = _mapping_value(data, "proxbox_sync")
    if not isinstance(block, dict):
        return None
    response = _mapping_value(block, "response")
    summary = _mapping_value(response, "runtime_summary")
    params = _mapping_value(block, "params")
    sync_types = _mapping_value(params, "sync_types")
    if isinstance(sync_types, (list, tuple)):
        sync_types = ", ".join(str(value) for value in sync_types)
    rows = [
        {
            "label": _("Job runtime"),
            "value": block.get("runtime_seconds"),
            "seconds": True,
        },
        {
            "label": _("Synced endpoints"),
            "value": _mapping_value(summary, "endpoint_count"),
            "seconds": False,
        },
        {
            "label": _("Endpoint runtime"),
            "value": _mapping_value(summary, "endpoint_runtime_seconds"),
            "seconds": True,
        },
        {
            "label": _("Other runtime"),
            "value": _mapping_value(summary, "other_runtime_seconds"),
            "seconds": True,
        },
        {"label": _("Sync types"), "value": sync_types, "seconds": False},
    ]
    populated = [row for row in rows if _row_has_value(row)]
    endpoint_runtimes = _mapping_value(response, "endpoint_runtimes") or []
    stages = _mapping_value(response, "stages") or []
    if not populated and not endpoint_runtimes and not stages:
        return None
    return {
        "summary_rows": populated,
        "endpoint_runtimes": endpoint_runtimes,
        "stages": stages,
    }


def _application_service_rows(services: object) -> list[dict[str, object]]:
    """Return application-service rows with no bare protocol prefix."""
    rows: list[dict[str, object]] = []
    for service in services:  # type: ignore[union-attr]
        ports = getattr(service, "ports", None) or []
        protocol = getattr(service, "get_protocol_display")()
        rows.append(
            {
                "service": service,
                "endpoint": getattr(service, "endpoint", None),
                "ports": f"{protocol}/{', '.join(str(port) for port in ports)}"
                if ports
                else None,
            }
        )
    return rows


class _SyncNowButtonExtension(PluginTemplateExtension):
    """Base that renders a sync-now button on a model detail page.

    Subclasses set class attributes to parameterise the behaviour:

    * ``button_template`` – path to the Django template for the button.
    * ``context_key``      – key used to pass the page object into the template.
    * ``model_class``      – optional model type; when set, ``isinstance`` is checked first.
    * ``tracking_attr``    – optional relation name (e.g. ``"proxmox_node_tracking"``);
      when set the first related object must exist and its URL is used for the
      action.  When *None* the page object's own URL is used.
    """

    button_template: str
    context_key: str
    model_class: type | None = None
    tracking_attr: str | None = None

    def buttons(self) -> str:
        obj = self.context["object"]
        if self.model_class is not None and not isinstance(obj, self.model_class):
            return ""
        user = self.context["request"].user
        if not user.has_perm(permission_enqueue_proxbox_sync()):
            return ""
        if self.tracking_attr is not None:
            tracking = getattr(obj, self.tracking_attr).first()
            if not tracking:
                return ""
            action_url = _sync_now_action_url(tracking)
        else:
            action_url = _sync_now_action_url(obj)
        if action_url is None:
            return ""
        return self.render(
            self.button_template,
            {self.context_key: obj, "action_url": action_url},
        )


class ProxboxJobTemplateExtension(PluginTemplateExtension):
    """Inject Run now / Cancel controls on core Job detail for Proxbox Sync jobs."""

    models = ["core.job"]

    def alerts(self) -> str:
        """Load job log DOM helpers for any Proxbox job; live poll only while non-terminal."""
        obj = self.context["object"]
        if not isinstance(obj, Job):
            return ""
        if not is_proxbox_sync_job(obj):
            return ""
        parts = [self.render("netbox_proxbox/inc/job_log_assets.html")]
        if job_cluster_permission_denied(getattr(obj, "error", None)):
            parts.append(
                self.render(
                    "netbox_proxbox/inc/job_permission_alert.html",
                    {"diagnosis": CLUSTER_PERMISSION_DENIED},
                )
            )
        if obj.status in JobStatusChoices.ENQUEUED_STATE_CHOICES:
            parts.append(
                self.render(
                    "netbox_proxbox/inc/job_live_poll_alert.html",
                    {"job": obj},
                )
            )
        # Joined HTML comes from this plugin's own templates rendered above.
        return mark_safe("".join(parts))  # nosec

    def buttons(self) -> str:
        """Render Run now and Cancel buttons on Proxbox Sync job detail pages.

        Run now: shown for terminal jobs (re-run) and scheduled jobs (run immediately
        without cancelling the original).
        Cancel: shown for all enqueued states (pending, scheduled, running).
        Both buttons appear together for scheduled jobs.
        """
        obj = self.context["object"]
        if not isinstance(obj, Job) or not is_proxbox_sync_job(obj):
            return ""
        user = self.context["request"].user
        parts: list[str] = []

        show_run_now = (
            obj.status in JobStatusChoices.TERMINAL_STATE_CHOICES
            or obj.status == JobStatusChoices.STATUS_SCHEDULED
        )
        if show_run_now and user.has_perm(permission_enqueue_proxbox_sync()):
            parts.append(
                self.render(
                    "netbox_proxbox/inc/job_run_now_button.html",
                    {"job": obj},
                )
            )

        if obj.status in JobStatusChoices.ENQUEUED_STATE_CHOICES:
            if user.has_perm(get_permission_for_model(Job, "delete")):
                parts.append(
                    self.render(
                        "netbox_proxbox/inc/job_cancel_button.html",
                        {"job": obj},
                    )
                )

        # Bug report: only for jobs that ended in an error/unknown state. The
        # modal shows data the user can already see on this page, so no extra
        # permission beyond viewing the Job is required.
        if is_reportable_status(obj.status):
            parts.append(
                self.render(
                    "netbox_proxbox/inc/bug_report_button.html",
                    build_bug_report_context(obj),
                )
            )

        # Joined HTML comes from this plugin's own templates rendered above.
        return mark_safe("".join(parts)) if parts else ""  # nosec

    def left_page(self) -> str:
        """Show last Proxbox sync runtime and stage summary on Job detail."""
        obj = self.context["object"]
        if not isinstance(obj, Job) or not is_proxbox_sync_job(obj):
            return ""
        context = _job_runtime_context(obj)
        if context is None:
            return ""
        return self.render(
            "netbox_proxbox/inc/job_runtime_panel.html",
            context,
        )


class ProxboxVirtualMachineTemplateExtension(PluginTemplateExtension):
    """Inject Sync Now action on VirtualMachine detail pages."""

    models = ["virtualization.virtualmachine"]

    def left_page(self) -> str:
        """Render typed Proxmox reflection data on a VM detail page."""
        obj = self.context["object"]
        if not isinstance(obj, VirtualMachine):
            return ""

        vm = (
            VirtualMachine.objects.select_related(
                "proxbox_sync_state__endpoint",
                "proxbox_sync_state__proxmox_node",
                "proxbox_sync_state__proxmox_cluster",
                "proxmox_cloudinit",
            )
            .filter(pk=obj.pk)
            .first()
        )
        if vm is None:
            return ""
        sync_state = _optional_related(vm, "proxbox_sync_state")
        cloud_init = _optional_related(vm, "proxmox_cloudinit")
        rows = _vm_card_rows(
            sync_state,
            cloud_init,
            getattr(self.context.get("request"), "user", None),
        )
        if not rows:
            return ""
        rendered = self.render(
            "netbox_proxbox/inc/vm_proxmox_card.html",
            {"rows": rows},
        )
        # The rendered HTML comes from this plugin's own autoescaped template.
        return mark_safe(rendered)  # nosec

    def buttons(self) -> str:
        """Handle buttons."""
        obj = self.context["object"]
        if not isinstance(obj, VirtualMachine):
            return ""
        user = self.context["request"].user
        parts: list[str] = []
        intent = _optional_related(obj, "proxbox_intent")
        if intent is not None and user.has_perm(
            get_permission_for_model(ProxmoxVMIntent, "change")
        ):
            parts.append(
                self.render(
                    "netbox_proxbox/inc/vm_intent_button.html",
                    {
                        "intent_url": reverse(
                            "plugins:netbox_proxbox:proxmoxvmintent_edit",
                            args=[intent.pk],
                        ),
                        "intent_label": "Edit Proxmox intent",
                    },
                )
            )
        elif (
            intent is None
            and user.has_perm(get_permission_for_model(ProxmoxVMIntent, "add"))
            and _intent_can_be_set(obj)
        ):
            parts.append(
                self.render(
                    "netbox_proxbox/inc/vm_intent_button.html",
                    {
                        "intent_url": (
                            reverse("plugins:netbox_proxbox:proxmoxvmintent_add")
                            + f"?virtual_machine={obj.pk}"
                        ),
                        "intent_label": "Set Proxmox intent",
                    },
                )
            )
        # Sync Now refreshes a guest from Proxmox, so it is offered only on a
        # virtual machine related to Proxbox, never on one another source owns.
        if is_proxbox_virtual_machine(obj) and user.has_perm(
            permission_enqueue_proxbox_sync()
        ):
            action_url = _sync_now_action_url(obj)
            if action_url is not None:
                parts.append(
                    self.render(
                        "netbox_proxbox/inc/vm_sync_now_button.html",
                        {
                            "vm": obj,
                            "action_url": action_url,
                        },
                    )
                )
        resolved = resolve_vm_endpoint_context(obj)
        if resolved is not None:
            endpoint_id, _vmid, _vm_type = resolved
            if user_can_run_endpoint_action(user, endpoint_id):
                from netbox_proxbox.models import ProxmoxEndpoint

                endpoint = ProxmoxEndpoint.objects.filter(pk=endpoint_id).first()
                allow_writes = bool(
                    endpoint and getattr(endpoint, "allow_writes", False)
                )
                base = obj.get_absolute_url()
                parts.append(
                    self.render(
                        "netbox_proxbox/inc/vm_operational_buttons.html",
                        {
                            "vm": obj,
                            "allow_writes": allow_writes,
                            "action_start_url": f"{base}proxbox-operational-start/",
                            "action_stop_url": f"{base}proxbox-operational-stop/",
                            "action_snapshot_url": f"{base}proxbox-operational-snapshot/",
                            "action_migrate_url": f"{base}proxbox-operational-migrate/",
                        },
                    )
                )
        # Joined HTML comes from this plugin's own templates rendered above.
        return mark_safe("".join(parts)) if parts else ""  # nosec

    def right_page(self) -> str:
        """Render the intent card only when this VM has an intent row."""
        obj = self.context["object"]
        if not isinstance(obj, VirtualMachine):
            return ""
        request = self.context.get("request")
        user = getattr(request, "user", None)
        view_permission = get_permission_for_model(ProxmoxVMIntent, "view")
        has_perm = getattr(user, "has_perm", None)
        if not callable(has_perm) or not has_perm(view_permission):
            return ""

        manager = ProxmoxVMIntent.objects
        restrict = getattr(manager, "restrict", None)
        if not callable(restrict):
            return ""
        try:
            queryset = restrict(user, "view")
            intent = (
                queryset.select_related("virtual_machine")
                .filter(virtual_machine=obj)
                .first()
            )
        except Exception:  # noqa: BLE001 - authorization must fail closed
            return ""
        if intent is None:
            return ""
        rows = _intent_card_rows(intent)
        if not rows:
            return ""
        edit_url = None
        if user.has_perm(get_permission_for_model(ProxmoxVMIntent, "change")):
            edit_url = reverse(
                "plugins:netbox_proxbox:proxmoxvmintent_edit", args=[intent.pk]
            )
        rendered = self.render(
            "netbox_proxbox/inc/vm_proxmox_intent_card.html",
            {"rows": rows, "edit_url": edit_url},
        )
        return mark_safe(rendered)  # nosec - autoescaped plugin template


class ProxboxSyncStateTemplateExtension(PluginTemplateExtension):
    """Render typed Proxbox sync state on supported core-object detail pages."""

    models = list(_SYNC_STATE_CARD_FIELD_SPECS)

    def left_page(self) -> str:
        """Render nothing until the object has a typed sidecar row."""
        obj = self.context["object"]
        model_label = _model_label(obj)
        if model_label not in _SYNC_STATE_CARD_FIELD_SPECS:
            return ""

        manager = getattr(type(obj), "objects", None)
        if manager is None:
            return ""
        select_related = _SYNC_STATE_CARD_SELECT_RELATED.get(
            model_label,
            ("proxbox_sync_state",),
        )
        selected = manager.select_related(*select_related).filter(pk=obj.pk).first()
        if selected is None:
            return ""
        sync_state = _optional_related(selected, "proxbox_sync_state")
        if sync_state is None:
            return ""

        rows = _sync_state_card_rows(
            model_label,
            sync_state,
            getattr(self.context.get("request"), "user", None),
        )
        if not rows:
            return ""
        rendered = self.render(
            "netbox_proxbox/inc/sync_state_card.html",
            {"rows": rows},
        )
        # The rendered HTML comes from this plugin's own autoescaped template.
        return mark_safe(rendered)  # nosec


class ProxmoxClusterTemplateExtension(_SyncNowButtonExtension):
    """Inject Sync Now action on virtualization.Cluster detail pages."""

    models = ["virtualization.cluster"]
    button_template = "netbox_proxbox/inc/cluster_sync_now_button.html"
    context_key = "cluster"
    tracking_attr = "proxmox_cluster_tracking"

    def left_page(self) -> str:
        """Show the authoritative endpoint even when no typed sidecar exists."""
        from netbox_proxbox.models import ProxmoxEndpoint

        user = getattr(self.context.get("request"), "user", None)
        if user is None:
            return ""
        endpoint = (
            ProxmoxEndpoint.objects.restrict(user, "view")
            .filter(netbox_cluster_id=self.context["object"].pk)
            .first()
        )
        if endpoint is None:
            return ""
        return self.render(
            "netbox_proxbox/inc/cluster_endpoint_card.html", {"endpoint": endpoint}
        )


class ProxmoxNodeTemplateExtension(_SyncNowButtonExtension):
    """Inject Sync Now action on dcim.Device detail pages for Proxmox nodes."""

    models = ["dcim.device"]
    button_template = "netbox_proxbox/inc/node_sync_now_button.html"
    context_key = "device"
    tracking_attr = "proxmox_node_tracking"


class ProxmoxStorageTemplateExtension(_SyncNowButtonExtension):
    """Inject Sync Now action on ProxmoxStorage detail pages."""

    models = ["netbox_proxbox.proxmoxstorage"]
    button_template = "netbox_proxbox/inc/storage_sync_now_button.html"
    context_key = "storage"
    model_class = ProxmoxStorage


class VMBackupTemplateExtension(_SyncNowButtonExtension):
    """Inject Sync Now action on VMBackup detail pages."""

    models = ["netbox_proxbox.vmbackup"]
    button_template = "netbox_proxbox/inc/vm_backup_sync_now_button.html"
    context_key = "backup"
    model_class = VMBackup


class VMSnapshotTemplateExtension(_SyncNowButtonExtension):
    """Inject Sync Now action on VMSnapshot detail pages."""

    models = ["netbox_proxbox.vmsnapshot"]
    button_template = "netbox_proxbox/inc/vm_snapshot_sync_now_button.html"
    context_key = "snapshot"
    model_class = VMSnapshot


class VMTaskHistoryTemplateExtension(_SyncNowButtonExtension):
    """Inject Sync Now action on VMTaskHistory detail pages."""

    models = ["netbox_proxbox.vmtaskhistory"]
    button_template = "netbox_proxbox/inc/task_history_sync_now_button.html"
    context_key = "task_history"
    model_class = VMTaskHistory


class ProxmoxFirewallPushTemplateExtension(PluginTemplateExtension):
    """Inject a Push to Proxmox button on firewall object detail pages."""

    models = [
        "netbox_proxbox.proxmoxfirewallsecuritygroup",
        "netbox_proxbox.proxmoxfirewallrule",
        "netbox_proxbox.proxmoxfirewallipset",
        "netbox_proxbox.proxmoxfirewallipsetentry",
        "netbox_proxbox.proxmoxfirewallalias",
        "netbox_proxbox.proxmoxfirewalloptions",
    ]
    model_classes = (
        ProxmoxFirewallSecurityGroup,
        ProxmoxFirewallRule,
        ProxmoxFirewallIPSet,
        ProxmoxFirewallIPSetEntry,
        ProxmoxFirewallAlias,
        ProxmoxFirewallOptions,
    )

    def buttons(self) -> str:
        """Render Push to Proxmox for supported firewall objects."""
        obj = self.context["object"]
        if not isinstance(obj, self.model_classes):
            return ""
        user = self.context["request"].user
        endpoint = resolve_firewall_endpoint(obj)
        if (
            endpoint is None
            or not endpoint_is_enabled(endpoint)
            or not user_can_run_endpoint_action(user, endpoint.pk)
        ):
            return ""
        allow_writes = bool(endpoint and getattr(endpoint, "allow_writes", False))
        return self.render(
            "netbox_proxbox/inc/firewall_push_button.html",
            {
                "object": obj,
                "allow_writes": allow_writes,
                "action_url": f"{obj.get_absolute_url()}push-to-proxmox/",
                "api_push_url": _firewall_api_action_url(obj, "push"),
            },
        ) + self.render("netbox_proxbox/inc/firewall_push_assets.html", {})

    def right_page(self) -> str:
        """Render a NetBox-vs-Proxmox preview panel."""
        obj = self.context["object"]
        if not isinstance(obj, self.model_classes):
            return ""
        user = self.context["request"].user
        endpoint = resolve_firewall_endpoint(obj)
        if (
            endpoint is None
            or not endpoint_is_enabled(endpoint)
            or not user_can_run_endpoint_action(user, endpoint.pk)
        ):
            return ""
        return self.render(
            "netbox_proxbox/inc/firewall_preview_panel.html",
            {
                "object": obj,
                "api_preview_url": _firewall_api_action_url(obj, "preview"),
            },
        )


class ProxboxIPAddressServicesTemplateExtension(PluginTemplateExtension):
    """List visible Proxbox application services bound to an IP address."""

    models = ["ipam.ipaddress"]

    def right_page(self) -> str:
        ip_address = self.context["object"]
        user = self.context["request"].user
        services = list(
            ProxmoxEndpointService.objects.restrict(user, "view")
            .filter(ipaddresses=ip_address)
            .select_related("endpoint")
        )
        if not services:
            return ""
        return self.render(
            "netbox_proxbox/inc/ip_address_application_services.html",
            {"service_rows": _application_service_rows(services)},
        )


def _firewall_api_action_url(obj: object, action: str) -> str:
    basename = obj._meta.model_name
    return reverse(
        f"plugins-api:netbox_proxbox-api:{basename}-{action}",
        kwargs={"pk": obj.pk},
    )


template_extensions = [
    ProxboxJobTemplateExtension,
    ProxboxVirtualMachineTemplateExtension,
    ProxboxSyncStateTemplateExtension,
    ProxmoxClusterTemplateExtension,
    ProxmoxNodeTemplateExtension,
    ProxmoxStorageTemplateExtension,
    VMBackupTemplateExtension,
    VMSnapshotTemplateExtension,
    VMTaskHistoryTemplateExtension,
    ProxmoxFirewallPushTemplateExtension,
    ProxboxIPAddressServicesTemplateExtension,
    *branch_intent_template_extensions(),
]
