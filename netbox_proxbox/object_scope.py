"""Decide whether a core NetBox object is related to Proxbox.

The plugin attaches tabs, buttons, and panels to core NetBox models such as
``virtualization.Cluster`` and ``virtualization.VirtualMachine``. NetBox renders
a registered surface on every object of that model, so a surface without a
condition also appears on objects that another source owns, for example a
VMware cluster imported by a different synchronization tool.

This module is the single definition of "related to Proxbox" for those core
objects. Every tab, button, and panel on a core model asks it, so one rule
decides all of them and a new surface cannot invent a weaker one.

An object is related only on recorded evidence: a tracking row, a typed
sync-state sidecar, an endpoint binding, an intent, a cloud-init record, or a
plugin-owned child row. A name match is never evidence. A lookup that cannot be
evaluated counts as "no evidence", so an unreadable state hides the surface
instead of showing it on an object that may belong to another source.

Model imports stay inside the functions so the decision logic can be loaded
and tested without a configured Django application registry.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

__all__ = (
    "cluster_tab_visible",
    "is_proxbox_branch",
    "is_proxbox_cluster",
    "is_proxbox_cluster_id",
    "is_proxbox_virtual_machine",
    "virtual_machine_tab_visible",
)

_CLUSTER_CACHE_ATTR = "_proxbox_scope_is_cluster"
_BRANCH_CACHE_ATTR = "_proxbox_scope_is_branch"
_VM_CACHE_ATTR = "_proxbox_scope_is_virtual_machine"

EvidenceCheck = Callable[[], bool]


def _positive_pk(value: object) -> int | None:
    """Return a saved object's primary key, or ``None`` for anything else."""
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _any_evidence(checks: Iterable[EvidenceCheck]) -> bool:
    """Return whether any check finds evidence; an unreadable check finds none."""
    for check in checks:
        try:
            if check():
                return True
        except Exception:  # noqa: BLE001 - an unreadable state must fail closed
            continue
    return False


def _cached(obj: object, attribute: str, compute: Callable[[], bool]) -> bool:
    """Compute once per object instance.

    NetBox asks every registered tab about the same instance while it renders
    one detail page, so the answer is kept on that instance for the request.
    """
    cached = getattr(obj, "__dict__", {}).get(attribute)
    if isinstance(cached, bool):
        return cached
    result = compute()
    try:
        setattr(obj, attribute, result)
    except (AttributeError, TypeError):
        pass
    return result


def _cluster_evidence(cluster_id: int) -> tuple[EvidenceCheck, ...]:
    """Return the lookups that prove a native cluster belongs to Proxbox."""
    from netbox_proxbox.models import (
        ProxboxClusterSyncState,
        ProxmoxCluster,
        ProxmoxEndpoint,
        ProxmoxStorage,
    )

    return (
        lambda: ProxmoxCluster.objects.filter(netbox_cluster_id=cluster_id).exists(),
        lambda: ProxmoxEndpoint.objects.filter(netbox_cluster_id=cluster_id).exists(),
        lambda: ProxboxClusterSyncState.objects.filter(cluster_id=cluster_id).exists(),
        lambda: ProxmoxStorage.objects.filter(cluster_id=cluster_id).exists(),
    )


def _virtual_machine_evidence(vm_id: int) -> tuple[EvidenceCheck, ...]:
    """Return the lookups that prove a virtual machine belongs to Proxbox."""
    from netbox_proxbox.models import (
        ProxboxVirtualMachineSyncState,
        ProxmoxVMCloudInit,
        ProxmoxVMIntent,
    )

    return (
        lambda: ProxboxVirtualMachineSyncState.objects.filter(
            virtual_machine_id=vm_id
        ).exists(),
        lambda: ProxmoxVMIntent.objects.filter(virtual_machine_id=vm_id).exists(),
        lambda: ProxmoxVMCloudInit.objects.filter(virtual_machine_id=vm_id).exists(),
    )


def _branch_evidence(
    branch_id: int, branch_schema_id: str
) -> tuple[EvidenceCheck, ...]:
    """Return the lookups that prove a branch is related to Proxbox."""
    from netbox_proxbox.models import ProxboxBranchIntent, ProxmoxEndpoint

    return (
        lambda: ProxboxBranchIntent.objects.filter(
            branch_id=branch_id,
            branch_schema_id=branch_schema_id,
        ).exists(),
        lambda: ProxmoxEndpoint.objects.exists(),
    )


def is_proxbox_cluster_id(cluster_id: object) -> bool:
    """Return whether the native cluster with this primary key is a Proxbox cluster."""
    parsed = _positive_pk(cluster_id)
    if parsed is None:
        return False
    try:
        checks = _cluster_evidence(parsed)
    except Exception:  # noqa: BLE001 - an unreadable state must fail closed
        return False
    return _any_evidence(checks)


def is_proxbox_cluster(cluster: object) -> bool:
    """Return whether a ``virtualization.Cluster`` is managed by Proxbox.

    Evidence is a Proxmox cluster tracking row, an endpoint that names the
    cluster as its native cluster, a typed cluster sync-state sidecar, or a
    Proxmox storage row attached to the cluster.
    """
    if cluster is None:
        return False
    return _cached(
        cluster,
        _CLUSTER_CACHE_ATTR,
        lambda: is_proxbox_cluster_id(getattr(cluster, "pk", None)),
    )


def _compute_branch(branch: object) -> bool:
    branch_id = _positive_pk(getattr(branch, "pk", None))
    branch_schema_id = str(getattr(branch, "schema_id", "") or "").strip()
    if branch_id is None or not branch_schema_id:
        return False
    try:
        checks = _branch_evidence(branch_id, branch_schema_id)
    except Exception:  # noqa: BLE001 - an unreadable state must fail closed
        return False
    return _any_evidence(checks)


def is_proxbox_branch(branch: object) -> bool:
    """Return whether a branching-plugin branch has recorded Proxbox evidence.

    Evidence is an exact branch-intent reference or the presence of at least
    one configured Proxmox endpoint. A lookup failure hides the surface.
    """
    if branch is None:
        return False
    return _cached(branch, _BRANCH_CACHE_ATTR, lambda: _compute_branch(branch))


def _compute_virtual_machine(vm: object) -> bool:
    vm_id = _positive_pk(getattr(vm, "pk", None))
    if vm_id is None:
        return False
    try:
        checks = _virtual_machine_evidence(vm_id)
    except Exception:  # noqa: BLE001 - an unreadable state must fail closed
        return False
    if _any_evidence(checks):
        return True
    return is_proxbox_cluster_id(getattr(vm, "cluster_id", None))


def is_proxbox_virtual_machine(vm: object) -> bool:
    """Return whether a ``virtualization.VirtualMachine`` is related to Proxbox.

    Evidence is a typed virtual-machine sync-state sidecar, a Proxmox intent, a
    cloud-init record, or membership of a Proxbox cluster. The last case covers
    a virtual machine an operator created in NetBox inside a Proxmox cluster
    before the first synchronization or apply.
    """
    if vm is None:
        return False
    return _cached(vm, _VM_CACHE_ATTR, lambda: _compute_virtual_machine(vm))


def cluster_tab_visible(cluster: object) -> bool:
    """``ViewTab.visible`` callable for tabs registered on a native cluster."""
    return is_proxbox_cluster(cluster)


def virtual_machine_tab_visible(
    child_rows: Callable[[object], object] | None = None,
) -> Callable[[object], bool]:
    """Build a ``ViewTab.visible`` callable for a virtual-machine tab.

    ``child_rows`` returns the tab's own queryset for one virtual machine. A
    tab that lists plugin-owned rows stays visible while such rows exist, so
    recorded data is never hidden from a virtual machine whose other evidence
    is gone.
    """

    def visible(vm: object) -> bool:
        if is_proxbox_virtual_machine(vm):
            return True
        if child_rows is None:
            return False
        return _any_evidence((lambda: bool(child_rows(vm).exists()),))  # type: ignore[attr-defined]

    return visible
