"""Stage execution: batch sync, base/stage query params, and multi-stage orchestration."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from functools import partial
from typing import TYPE_CHECKING

try:
    from netbox_proxbox.choices import SyncModeChoices, SyncTypeChoices
except ImportError:  # pragma: no cover - compatibility for focused import stubs
    from netbox_proxbox.choices import SyncTypeChoices

    class SyncModeChoices:  # type: ignore[no-redef]
        ALWAYS = "always"
        BOOTSTRAP_ONLY = "bootstrap_only"
        DISABLED = "disabled"


try:
    from netbox_proxbox.constants import SYNC_MODE_FIELDS
except ImportError:  # pragma: no cover - compatibility for focused import stubs
    SYNC_MODE_FIELDS = (
        "sync_mode_vm",
        "sync_mode_vm_template",
        "sync_mode_vm_interface",
        "sync_mode_mac",
        "sync_mode_cluster",
        "sync_mode_node",
        "sync_mode_storage",
        "sync_mode_ip_address",
        "sync_mode_sdn",
        "sync_mode_sdn_bgp",
    )
try:
    from netbox_proxbox.constants import SYNC_MODE_HIERARCHY
except ImportError:  # pragma: no cover - compatibility for focused import stubs
    SYNC_MODE_HIERARCHY = {
        "node": "cluster",
        "vm_interface": "vm",
        "ip_address": "vm_interface",
        "mac": "vm_interface",
        "sdn_bgp": "sdn",
    }
from netbox_proxbox.sync_types import (
    _StageFailureAttempt,
    _StageFailureClassification,
    _compose_stage_failure_message,
    _extract_backend_error_text,
    _format_seconds,
    _primary_stage_failure_attempt,
    _sync_stream_paths_for_stage,
    expanded_sync_stages,
    normalize_sync_types,
)
from netbox_proxbox.services.retry_after import parse_retry_after
from netbox_proxbox.services.sync_deadline import SyncJobDeadline
from netbox_proxbox.sync_params import (
    _normalize_batch_object_ids,
    _resolve_vm_batch_params,
    _resolve_vm_backup_batch_params,
    _resolve_vm_snapshot_batch_params,
    _resolve_storage_batch_params,
    _resolve_task_history_batch_params,
    _parse_description_metadata_setting,
    _proxbox_fetch_max_concurrency_setting,
    _use_guest_agent_interface_name_setting,
    _vm_interface_sync_strategy_setting,
    _ignore_ipv6_link_local_addresses_setting,
    _primary_ip_preference_setting,
    _serialize_sync_params,
    _sync_node_interfaces_setting,
    effective_overwrites_for_endpoint,
    effective_sync_modes_for_endpoint,
)
from netbox_proxbox.sync_ownership import (
    _claim_rq_sync_ownership,
    _release_rq_sync_ownership,
)

if TYPE_CHECKING:
    from netbox_proxbox.jobs import ProxboxSyncJob

_HEARTBEAT_SECONDS = 20.0
_STAGE_RETRY_MAX = 2
_STAGE_RETRY_INITIAL_DELAY = 8.0
_STAGE_RETRY_MAX_DELAY = 60.0
_SDN_SYNC_TYPE = getattr(SyncTypeChoices, "SDN", "sdn")
_WIRE_ENDPOINT_ID_CAPTURE: ContextVar[dict[str, str] | None] = ContextVar(
    "proxbox_wire_endpoint_id_capture",
    default=None,
)

# Phrases that mark a backend error as a transport/availability failure rather
# than a genuine client-side rejection.  proxbox-api raises ``ProxboxException``
# with a class-default HTTP 400 for *every* uncaught error, timeouts and refused
# connections included, so a cold or restarting backend can report a retryable
# condition under a status code that means "your request was wrong".  Matching on
# the reported cause lets those be retried without retrying real 4xx rejections.
# Every marker is specific enough that it cannot plausibly appear in a
# validation message: a bare ``"timeout"`` also matched the genuine rejection
# ``"timeout must be between 1 and 300"``, so the word alone is not usable.
# The list is checked against the strings the transport layer actually emits
# (requests/urllib3, httpx, the ssl module, glibc/BSD resolvers, and nginx) —
# see ``test_real_transport_failure_texts_are_matched``.  A phrase is only added
# when it cannot also complete a sentence about a *field* of that name, which is
# why ``"request timeout"`` is deliberately absent.
_TRANSPORT_FAILURE_MARKERS: tuple[str, ...] = (
    "timed out",
    "timeout error",
    "timeouterror",
    "read timeout",
    "readtimeout",
    "connecttimeout",
    "connectiontimeout",
    "pooltimeout",
    "writetimeout",
    "gateway timeout",
    # nginx spells its own 504 body "Gateway Time-out", with the hyphen. A real
    # 504 is already retryable by status; this matters when proxbox-api catches
    # an upstream 504 and re-reports the body under its default 400.
    "gateway time-out",
    "connection refused",
    "connection reset",
    "connection aborted",
    "connection error",
    "cannot connect",
    "bad gateway",
    "server disconnected",
    "temporarily unavailable",
    "service unavailable",
    "network is unreachable",
    # DNS. The first is glibc's EAI_AGAIN and is the common one when a container
    # starts before its resolver is ready — precisely the cold-start case here.
    "name or service not known",
    "temporary failure in name resolution",
    "nodename nor servname provided",
    # urllib3 wraps the resolver error in its own NameResolutionError text, which
    # survives even when the inner errno string is truncated away.
    "failed to resolve",
    # urllib3's outermost wrapper for a retry-exhausted connection attempt. It
    # prefixes most transport failures, so it catches the ones whose inner cause
    # was trimmed before proxbox-api re-reported it.
    "max retries exceeded",
    # TLS handshake aborted mid-way, e.g. the backend restarting behind HTTPS.
    "eof occurred in violation of protocol",
    "remote end closed connection",
)
# Payload keys that describe *why* a request failed.  Only these are searched for
# the markers above: scanning the whole payload would let unrelated content — a
# ``"timeout": 30`` config value, a VM named "connection-reset" — turn a genuine
# client rejection into a retry.  ``python_exception`` is included because
# proxbox-api reports the underlying exception there and
# ``_extract_backend_error_text()`` does not read it.
_ERROR_CAUSE_KEYS: tuple[str, ...] = (
    "python_exception",
    "exception",
    "detail",
    "message",
    "error",
)
# The same keys, plus FastAPI's per-error ``msg``, used when descending into a
# *nested* error body.  A FastAPI validation/dependency failure reports
# ``detail`` as a list of ``{"loc": [...], "msg": ..., "input": {...}}`` objects,
# so the cause can be one level down.  ``input`` is deliberately absent: it
# echoes the submitted request body, which for endpoint pushes contains
# credentials.
_NESTED_CAUSE_KEYS: tuple[str, ...] = _ERROR_CAUSE_KEYS + ("msg",)
_CAUSE_RECURSION_LIMIT = 4
try:
    from netbox_proxbox.netbox_bootstrap import BOOTSTRAP_ONLY_TAG_SLUG
except ImportError:  # pragma: no cover - compatibility for focused import stubs
    BOOTSTRAP_ONLY_TAG_SLUG = "bootstrap-only"

sync_mode_vm = SyncModeChoices.ALWAYS
sync_mode_vm_template = SyncModeChoices.ALWAYS
sync_mode_vm_interface = SyncModeChoices.ALWAYS
sync_mode_mac = SyncModeChoices.ALWAYS
sync_mode_cluster = SyncModeChoices.ALWAYS
sync_mode_node = SyncModeChoices.ALWAYS
sync_mode_storage = SyncModeChoices.ALWAYS
sync_mode_ip_address = SyncModeChoices.ALWAYS
sync_mode_sdn = SyncModeChoices.DISABLED
sync_mode_sdn_bgp = SyncModeChoices.DISABLED


def _default_sync_mode(field_name: str) -> str:
    if field_name in {"sync_mode_sdn", "sync_mode_sdn_bgp"}:
        return getattr(SyncModeChoices, "DISABLED", "disabled")
    return getattr(SyncModeChoices, "ALWAYS", "always")


# Stages that are supplementary/optional: a failure logs a warning and the sync
# continues.  Required stages (devices, VMs, storage, interfaces, IPs) are NOT
# in this set and still abort the run on failure.
_SKIPPABLE_STAGES: frozenset[str] = frozenset(
    {
        SyncTypeChoices.VIRTUAL_MACHINES_BACKUPS,  # "vm-backups"
        SyncTypeChoices.VIRTUAL_MACHINES_SNAPSHOTS,  # "vm-snapshots"
        SyncTypeChoices.TASK_HISTORY,  # "task-history"
        _SDN_SYNC_TYPE,  # read-only SDN inventory; old clusters may not support it
    }
)


def _set_sync_mode_vars(modes: dict[str, str]) -> None:
    """Update module-level sync-mode vars for the active endpoint scope."""
    for field_name in SYNC_MODE_FIELDS:
        globals()[field_name] = str(
            modes.get(field_name) or _default_sync_mode(field_name)
        )


def _active_sync_modes() -> dict[str, str]:
    """Return the current module-level sync modes after parent-child cascade."""
    raw_modes = {
        field_name: str(globals().get(field_name) or _default_sync_mode(field_name))
        for field_name in SYNC_MODE_FIELDS
    }
    return _effective_sync_modes(raw_modes)


def _resource_mode(raw_modes: dict[str, str], resource_type: str) -> str:
    """Return a normalized raw mode value for a resource type."""
    field_name = f"sync_mode_{resource_type}"
    return str(raw_modes.get(field_name) or _default_sync_mode(field_name))


def _vm_parent_disabled(raw_modes: dict[str, str]) -> bool:
    """Return whether VM descendants should be disabled by the VM parent."""
    disabled = SyncModeChoices.DISABLED
    return (
        _resource_mode(raw_modes, "vm") == disabled
        and _resource_mode(raw_modes, "vm_template") == disabled
    )


def _effective_resource_mode(
    raw_modes: dict[str, str],
    resource_type: str,
    seen: set[str] | None = None,
) -> str:
    """Resolve a resource mode, forcing disabled when any ancestor is disabled."""
    disabled = SyncModeChoices.DISABLED
    raw_mode = _resource_mode(raw_modes, resource_type)
    if raw_mode == disabled:
        return disabled

    seen = set(seen or ())
    if resource_type in seen:
        return raw_mode
    seen.add(resource_type)

    parent = SYNC_MODE_HIERARCHY.get(resource_type)
    if not parent:
        return raw_mode
    if parent == "vm":
        return disabled if _vm_parent_disabled(raw_modes) else raw_mode
    if _effective_resource_mode(raw_modes, parent, seen) == disabled:
        return disabled
    return raw_mode


def _effective_sync_modes(raw_modes: dict[str, str]) -> dict[str, str]:
    """Return raw sync modes with declarative parent-child disabled cascade applied."""
    return {
        field_name: _effective_resource_mode(
            raw_modes, field_name.removeprefix("sync_mode_")
        )
        for field_name in SYNC_MODE_FIELDS
    }


def _sync_mode_for_resource(resource_type: str) -> str:
    field_name = f"sync_mode_{resource_type}"
    return _active_sync_modes().get(field_name, SyncModeChoices.ALWAYS)


def _has_bootstrap_only_tag(obj: object) -> bool:
    """Return True when a NetBox object already has the bootstrap-only tag."""
    tags = getattr(obj, "tags", None)
    if tags is None:
        return False
    try:
        return bool(tags.filter(slug=BOOTSTRAP_ONLY_TAG_SLUG).exists())
    except Exception:  # noqa: BLE001 - tag managers vary across NetBox/test stubs
        return False


def _get_bootstrap_only_tag() -> object | None:
    """Return the bootstrap-only Tag, creating it when NetBox's Tag model exists."""
    try:
        from netbox_proxbox.netbox_bootstrap import ensure_bootstrap_only_tag
    except (ImportError, RuntimeError):
        return None
    try:
        return ensure_bootstrap_only_tag()
    except Exception:  # noqa: BLE001 - bootstrap tagging must not abort sync
        return None


def _add_bootstrap_only_tag(obj: object) -> None:
    """Attach the bootstrap-only tag to a newly created object when possible."""
    tag = _get_bootstrap_only_tag()
    tags = getattr(obj, "tags", None)
    if tag is None or tags is None:
        return
    try:
        tags.add(tag)
    except Exception:  # noqa: BLE001 - bootstrap tagging must not abort sync
        return


def _bootstrap_only_should_skip_existing(obj: object, mode: str) -> bool:
    """Gate updates/deletes for objects already tagged bootstrap-only."""
    return mode == SyncModeChoices.BOOTSTRAP_ONLY and _has_bootstrap_only_tag(obj)


def _stage_skip_reason(sync_type: str) -> str | None:
    """Return why a stage should be skipped for the active sync modes."""
    disabled = SyncModeChoices.DISABLED
    vm_disabled = _sync_mode_for_resource("vm") == disabled
    template_disabled = _sync_mode_for_resource("vm_template") == disabled
    stage_resource_map = {
        SyncTypeChoices.DEVICES: "node",
        SyncTypeChoices.NETWORK_INTERFACES: "node",
        SyncTypeChoices.STORAGE: "storage",
        SyncTypeChoices.VM_INTERFACES: "vm_interface",
        SyncTypeChoices.IP_ADDRESSES: "ip_address",
        _SDN_SYNC_TYPE: "sdn",
    }
    resource_type = stage_resource_map.get(sync_type)
    if resource_type and _sync_mode_for_resource(resource_type) == disabled:
        return f"sync_mode_{resource_type}=disabled"
    if sync_type == SyncTypeChoices.VIRTUAL_MACHINES and (
        vm_disabled and template_disabled
    ):
        return "sync_mode_vm=disabled and sync_mode_vm_template=disabled"
    if sync_type in {
        SyncTypeChoices.VIRTUAL_MACHINES_DISKS,
        SyncTypeChoices.VIRTUAL_MACHINES_BACKUPS,
        SyncTypeChoices.VIRTUAL_MACHINES_SNAPSHOTS,
    } and (vm_disabled and template_disabled):
        return "VM and VM template sync modes are disabled"
    return None


def _batch_scope_refusal(
    *,
    batch_object_type: str,
    object_id: str,
    owner_pks: set[str],
    job_scope_wire_ids: Sequence[str],
    proxmox_wire_endpoint_by_pk: Mapping[str, str],
) -> tuple[str | None, dict[str, object] | None]:
    """Resolve one object's endpoint scope or return a fail-closed result."""
    if len(owner_pks) > 1:
        claimants = ", ".join(sorted(owner_pks))
        return None, {
            "batch_object_type": batch_object_type,
            "object_id": object_id,
            "status": 424,
            "error": (
                "This object's Proxmox cluster is claimed by more than one "
                f"Proxmox endpoint (ids {claimants}), so the endpoint that owns "
                "it cannot be determined and it was not synced. Syncing it "
                "against every claimant could match another cluster/node/VMID "
                "with the same name. Remove the duplicate reflected cluster, "
                "then retry."
            ),
        }
    if len(owner_pks) == 1:
        owner_pk = next(iter(owner_pks))
        pinned = proxmox_wire_endpoint_by_pk.get(owner_pk)
        if pinned:
            return pinned, None
        return None, {
            "batch_object_type": batch_object_type,
            "object_id": object_id,
            "status": 424,
            "error": (
                "The Proxmox endpoint this object belongs to "
                f"(id {owner_pk}) is not in this run's endpoint scope, so it "
                "was not synced. Syncing it against the remaining endpoints "
                "could match another cluster/node/VMID with the same name."
            ),
        }
    if len(job_scope_wire_ids) <= 1:
        return None, None
    return None, {
        "batch_object_type": batch_object_type,
        "object_id": object_id,
        "status": 424,
        "error": (
            "The Proxmox endpoint this object belongs to could not be determined "
            "— no reflected cluster names an owner — and this run spans "
            f"{len(job_scope_wire_ids)} Proxmox endpoints, so it was not synced. "
            "Syncing it against all of them could match another "
            "cluster/node/VMID with the same name. Run a staged sync first so "
            "the cluster is reflected, or retry with a single endpoint selected."
        ),
    }


def _batch_sync_params(obj: object, batch_object_type: str) -> dict[str, object]:
    """Build one selected object's individual-sync parameters."""
    resolvers = {
        "virtual-machine": _resolve_vm_batch_params,
        "vm-backup": _resolve_vm_backup_batch_params,
        "vm-snapshot": _resolve_vm_snapshot_batch_params,
        "proxmox-storage": _resolve_storage_batch_params,
        "vm-task-history": _resolve_task_history_batch_params,
    }
    resolver = resolvers.get(batch_object_type)
    if resolver is None:
        return {
            "error": f"Unsupported batch object type: {batch_object_type}",
            "status": 422,
        }
    return resolver(obj)  # type: ignore[arg-type]


def _post_sync_vm_tenant_assignment(obj: object) -> None:
    """Refresh one synchronized VM and apply the three tenant policies."""
    from netbox_proxbox.services.tenant_assignment import (
        maybe_assign_tenant_from_cluster,
        maybe_assign_tenant_from_regex,
        maybe_assign_tenant_from_tags,
    )

    obj.refresh_from_db()
    maybe_assign_tenant_from_regex(obj)
    maybe_assign_tenant_from_tags(obj)
    maybe_assign_tenant_from_cluster(obj)


def _batch_query_context(
    params: Mapping[str, object],
    *,
    batch_object_type: str,
    netbox_branch_schema_id: str | None,
    object_wire_scope: str | None,
    run_id: str | None,
) -> tuple[str, dict[str, object], str | None]:
    """Build the exact query and branch context for one selected object."""
    path = str(params["path"])
    query_params = dict(params.get("query_params") or {})
    branch_schema_id = str(netbox_branch_schema_id) if netbox_branch_schema_id else None
    if branch_schema_id:
        query_params["netbox_branch_schema_id"] = branch_schema_id
    if object_wire_scope:
        query_params["proxmox_endpoint_ids"] = object_wire_scope
    if batch_object_type == "virtual-machine" and run_id:
        query_params["run_id"] = run_id
    return path, query_params, branch_schema_id


async def _dispatch_batch_selected_sync(
    obj: object,
    *,
    object_id: str,
    batch_object_type: str,
    params: Mapping[str, object],
    object_wire_scope: str | None,
    netbox_branch_schema_id: str | None,
    fastapi_endpoint_id: int | None,
    run_id: str | None,
    sync_individual_with_dependencies: Callable[..., tuple[dict, int, list[dict]]],
) -> dict[str, object]:
    """Dispatch one prepared selected-object sync and normalize its result."""
    path, query_params, branch_schema_id = _batch_query_context(
        params,
        batch_object_type=batch_object_type,
        netbox_branch_schema_id=netbox_branch_schema_id,
        object_wire_scope=object_wire_scope,
        run_id=run_id,
    )

    def _call_sync() -> tuple[dict, int, list[dict]]:
        return sync_individual_with_dependencies(
            path,
            query_params,
            netbox_branch_schema_id=branch_schema_id,
            fastapi_endpoint_id=fastapi_endpoint_id,
            proxmox_endpoint_ids=object_wire_scope,
        )

    response, status, dependencies = await asyncio.to_thread(_call_sync)
    if batch_object_type == "virtual-machine" and 200 <= int(status) < 300:
        await asyncio.to_thread(_post_sync_vm_tenant_assignment, obj)
    return {
        "batch_object_type": batch_object_type,
        "object_id": object_id,
        "status": status,
        "response": response,
        "dependencies": dependencies,
        "error": response.get("error") if isinstance(response, dict) else None,
    }


async def _run_one_batch_selected_sync(
    *,
    object_id: str,
    batch_object_type: str,
    object_by_id: Mapping[str, object],
    owner_pks_by_object_id: Mapping[str, set[str]],
    job_scope_wire_ids: Sequence[str],
    proxmox_wire_endpoint_ids: str | None,
    proxmox_wire_endpoint_by_pk: Mapping[str, str],
    netbox_branch_schema_id: str | None,
    fastapi_endpoint_id: int | None,
    run_id: str | None,
    semaphore: asyncio.Semaphore,
    sync_individual_with_dependencies: Callable[..., tuple[dict, int, list[dict]]],
) -> dict[str, object]:
    """Run one endpoint-scoped selected-object sync."""
    async with semaphore:
        obj = object_by_id.get(object_id)
        if obj is None:
            return {
                "batch_object_type": batch_object_type,
                "object_id": object_id,
                "status": 404,
                "error": "Selected object was not found.",
            }
        owner_pks = owner_pks_by_object_id.get(object_id) or set()
        pinned_scope, refusal = _batch_scope_refusal(
            batch_object_type=batch_object_type,
            object_id=object_id,
            owner_pks=owner_pks,
            job_scope_wire_ids=job_scope_wire_ids,
            proxmox_wire_endpoint_by_pk=proxmox_wire_endpoint_by_pk,
        )
        if refusal is not None:
            return refusal
        object_wire_scope = pinned_scope or proxmox_wire_endpoint_ids
        params = _batch_sync_params(obj, batch_object_type)
        if params.get("error"):
            return {
                "batch_object_type": batch_object_type,
                "object_id": object_id,
                "status": int(params.get("status") or 422),
                "error": str(params.get("error")),
            }
        return await _dispatch_batch_selected_sync(
            obj,
            object_id=object_id,
            batch_object_type=batch_object_type,
            params=params,
            object_wire_scope=object_wire_scope,
            netbox_branch_schema_id=netbox_branch_schema_id,
            fastapi_endpoint_id=fastapi_endpoint_id,
            run_id=run_id,
            sync_individual_with_dependencies=sync_individual_with_dependencies,
        )


def _selected_object_queryset(batch_object_type: str) -> object:
    """Return the selected-object queryset for one supported batch type."""
    from virtualization.models import VirtualMachine

    from netbox_proxbox.models import (
        ProxmoxStorage,
        VMBackup,
        VMSnapshot,
        VMTaskHistory,
    )

    model_map = {
        "virtual-machine": VirtualMachine.objects.select_related(
            "cluster", "device", "site", "role", "tenant", "platform"
        ),
        "vm-backup": VMBackup.objects.select_related(
            "virtual_machine", "proxmox_storage", "proxmox_storage__cluster"
        ),
        "vm-snapshot": VMSnapshot.objects.select_related(
            "virtual_machine", "proxmox_storage", "proxmox_storage__cluster"
        ),
        "proxmox-storage": ProxmoxStorage.objects.select_related("cluster"),
        "vm-task-history": VMTaskHistory.objects.select_related("virtual_machine"),
    }
    queryset = model_map.get(batch_object_type)
    if queryset is None:
        raise ValueError(f"Unsupported batch object type: {batch_object_type!r}")
    return queryset


def _batch_owner_pks(
    object_by_id: Mapping[str, object],
    batch_object_type: str,
    proxmox_wire_endpoint_by_pk: Mapping[str, str],
) -> dict[str, set[str]]:
    """Resolve selected objects' native clusters to endpoint claimants."""
    if not proxmox_wire_endpoint_by_pk:
        return {}
    cluster_id_by_object_id = {
        object_id: _batch_object_core_cluster_id(obj, batch_object_type)
        for object_id, obj in object_by_id.items()
    }
    owner_by_cluster = _owner_endpoint_pks_by_cluster_id(
        [cluster_id for cluster_id in cluster_id_by_object_id.values() if cluster_id]
    )
    return {
        object_id: owner_by_cluster[cluster_id]
        for object_id, cluster_id in cluster_id_by_object_id.items()
        if cluster_id and cluster_id in owner_by_cluster
    }


def _batch_wire_ids(proxmox_wire_endpoint_ids: str | None) -> list[str]:
    """Split one job-wide backend endpoint scope once per batch."""
    return [
        wire_id.strip()
        for wire_id in (proxmox_wire_endpoint_ids or "").split(",")
        if wire_id.strip()
    ]


async def _run_batch_selected_sync(
    self: "ProxboxSyncJob",
    *,
    batch_object_type: str,
    batch_object_ids: list[str],
    netbox_branch_schema_id: str | None = None,
    fastapi_endpoint_id: int | None = None,
    proxmox_wire_endpoint_ids: str | None = None,
    proxmox_wire_endpoint_by_pk: dict[str, str] | None = None,
    run_id: str | None = None,
) -> dict[str, object]:
    """Run selected object syncs concurrently with asyncio.gather.

    ``fastapi_endpoint_id`` pins every per-object call to the backend the job
    selected and preflighted. Without it each call resolves the *first* enabled
    backend independently, so on a multi-backend install a batch run could
    validate one backend and then sync against another.

    ``proxmox_wire_endpoint_ids`` pins the *Proxmox* side the same way: a
    comma-separated list of backend endpoint ids, already resolved by the
    caller. The individual-sync routes resolve their Proxmox sessions through
    the same dependency the streaming stages use, and that dependency treats an
    absent filter as "every endpoint I hold" — so omitting the scope widens the
    run to endpoints the operator disabled in NetBox rather than narrowing it.

    ``proxmox_wire_endpoint_by_pk`` narrows it the rest of the way, per object.
    The job-wide scope stops the backend reaching endpoints this NetBox
    disabled, but it still asks *all* the enabled ones — and a selected-object
    request names only a cluster/node/VMID, which are unique per endpoint and
    not across the estate. Two Proxmox installations each holding a
    ``cluster01/pve1/100`` would both answer, and whichever the backend picked
    would be written into this object's NetBox row. So each object is pinned to
    the single backend id its own ``ProxmoxCluster → ProxmoxEndpoint`` chain
    names. An object whose owner is known but is *not* in the map — its endpoint
    drifted and was skipped from the scope — is failed explicitly rather than
    being asked of the remaining endpoints, which is precisely the case that
    would otherwise sync from the wrong estate. So is an object whose cluster is
    claimed by *two* endpoints: that is proof the duplicated namespace exists
    here, so widening would ask both and keep whichever answered. An owner that
    cannot be determined **at all** — nothing has reflected this cluster yet —
    falls back to the job-wide scope only while that scope names a *single*
    endpoint, where falling back and pinning are the same request; a run
    spanning two or more refuses the object instead. That keeps first-ever
    syncs working on the installs the fallback was written for — one endpoint,
    nothing reflected yet — without letting "unknown" widen in the very estate
    where a duplicated identifier is possible.

    ``run_id`` is forwarded only to virtual-machine writes. It gives the
    plugin-side relation resolver a necessary current-run filter. The resolver
    still requires independent native-cluster ownership because proxbox-api may
    stamp a sidecar even when its optional identity payload was not rewritten.
    """
    from netbox_proxbox.services.individual_sync import (
        sync_individual_with_dependencies,
    )

    queryset = _selected_object_queryset(batch_object_type)
    object_ids = _normalize_batch_object_ids(batch_object_ids)
    objects = list(queryset.filter(pk__in=object_ids))
    object_by_id = {str(getattr(obj, "pk", "")): obj for obj in objects}

    # Resolve every object's owning endpoint in one query, here rather than
    # inside `run_one()`: the batch can carry hundreds of objects and this is
    # the same place the object fetch already happens.
    #
    # The map is object id → *set* of claiming endpoint pks, deliberately kept
    # tri-state (see `_owner_endpoint_pks_by_cluster_id()`): one claimant pins,
    # two or more refuses the object, and none widens to the job-wide scope —
    # but only while that scope names a single endpoint.
    owner_pks_by_object_id = _batch_owner_pks(
        object_by_id,
        batch_object_type,
        proxmox_wire_endpoint_by_pk or {},
    )

    # The unknown-owner fallback in `run_one()` widens an object back to the
    # whole run's scope. That is only safe while the run names **one** endpoint,
    # where "the job-wide scope" and "one specific endpoint" are the same
    # request. Count the ids once here rather than re-splitting per object.
    job_scope_wire_ids = _batch_wire_ids(proxmox_wire_endpoint_ids)

    semaphore = asyncio.Semaphore(_proxbox_fetch_max_concurrency_setting())
    run_one = partial(
        _run_one_batch_selected_sync,
        batch_object_type=batch_object_type,
        object_by_id=object_by_id,
        owner_pks_by_object_id=owner_pks_by_object_id,
        job_scope_wire_ids=job_scope_wire_ids,
        proxmox_wire_endpoint_ids=proxmox_wire_endpoint_ids,
        proxmox_wire_endpoint_by_pk=proxmox_wire_endpoint_by_pk or {},
        netbox_branch_schema_id=netbox_branch_schema_id,
        fastapi_endpoint_id=fastapi_endpoint_id,
        run_id=run_id,
        semaphore=semaphore,
        sync_individual_with_dependencies=sync_individual_with_dependencies,
    )
    results = await asyncio.gather(
        *(run_one(object_id=str(object_id)) for object_id in object_ids)
    )
    succeeded = sum(1 for item in results if int(item.get("status", 500)) < 400)
    failed = len(results) - succeeded
    return {
        "batch_object_type": batch_object_type,
        "batch_object_label": batch_object_type.replace("-", " ").title(),
        "total": len(results),
        "succeeded": succeeded,
        "failed": failed,
        "results": results,
    }


def _build_base_query_params(
    proxmox_endpoint_ids: list[str] | None,
    netbox_endpoint_ids: list[str] | None,
    wire_proxmox_endpoint_ids: list[str] | None = None,
) -> dict[str, str]:
    """Build base query parameters for sync stages.

    Overwrite flags resolve per-endpoint when exactly one Proxmox endpoint is in
    scope. Full syncs split multiple Proxmox endpoints into separate one-
    endpoint SSE requests before calling this helper, because the backend
    accepts one flat overwrite flag group per request. Direct helper calls
    without a concrete endpoint fall back to the global
    ``ProxboxPluginSettings`` singleton.

    ``proxmox_endpoint_ids`` are **plugin** ``ProxmoxEndpoint`` primary keys and
    are used only to resolve plugin-side per-endpoint overwrite flags and sync
    modes. ``wire_proxmox_endpoint_ids`` are the **backend** database ids the
    proxbox-api ``proxmox_sessions`` dependency filters on; they are what gets
    sent on the wire. When the backend ids are not supplied the plugin pks are
    used as-is (legacy single-id-space callers/tests).

    ``netbox_endpoint_ids`` remains plugin-side job metadata for operator
    selection and reporting. proxbox-api has no corresponding query parameter,
    so it must not be represented as backend scope on the wire.
    """
    del netbox_endpoint_ids
    base_query: dict[str, str] = {}
    base_query["use_guest_agent_interface_name"] = (
        "true" if _use_guest_agent_interface_name_setting() else "false"
    )
    base_query["vm_interface_sync_strategy"] = _vm_interface_sync_strategy_setting()
    base_query["fetch_max_concurrency"] = str(_proxbox_fetch_max_concurrency_setting())
    base_query["ignore_ipv6_link_local_addresses"] = (
        "true" if _ignore_ipv6_link_local_addresses_setting() else "false"
    )
    base_query["primary_ip_preference"] = _primary_ip_preference_setting()
    base_query["parse_description_metadata"] = (
        "true" if _parse_description_metadata_setting() else "false"
    )
    base_query["sync_node_interfaces"] = (
        "true" if _sync_node_interfaces_setting() else "false"
    )

    single_endpoint_id = (
        proxmox_endpoint_ids[0]
        if proxmox_endpoint_ids and len(proxmox_endpoint_ids) == 1
        else None
    )
    overwrites = effective_overwrites_for_endpoint(single_endpoint_id)
    for name, value in overwrites.items():
        base_query[name] = "true" if value else "false"

    sync_modes = effective_sync_modes_for_endpoint(single_endpoint_id)
    _set_sync_mode_vars(sync_modes)
    for name, value in _active_sync_modes().items():
        base_query[name] = value

    wire_ids = (
        wire_proxmox_endpoint_ids
        if wire_proxmox_endpoint_ids is not None
        else proxmox_endpoint_ids
    )
    if wire_ids:
        base_query["proxmox_endpoint_ids"] = ",".join(wire_ids)
    return base_query


def _build_stage_query_params(
    base_query: dict[str, str],
    sync_type: str,
    target_vm_ids: list[str],
    disable_vm_network_on_vm_stage: bool = False,
    iface_disabled: bool = False,
    ip_disabled: bool = False,
    mac_disabled: bool = False,
    run_id: str | None = None,
) -> dict[str, str]:
    """Build query parameters for a specific sync stage."""
    query_params = dict(base_query)
    if sync_type == SyncTypeChoices.VIRTUAL_MACHINES_BACKUPS:
        query_params["delete_nonexistent_backup"] = "true"
    if sync_type == SyncTypeChoices.VIRTUAL_MACHINES_SNAPSHOTS:
        query_params["delete_nonexistent_snapshot"] = "true"
    if sync_type == SyncTypeChoices.VIRTUAL_MACHINES:
        # Task history has its own stage. Leaving the backend's VM-stage default
        # enabled performs the same expensive discovery twice during a full
        # sync and also hides task-history failures inside the required VM pass.
        query_params["sync_task_history"] = "false"
        if disable_vm_network_on_vm_stage:
            # Dedicated stages or disabled interfaces own network sync behavior.
            query_params["sync_vm_network"] = "false"
        else:
            if ip_disabled:
                query_params["assign_vm_interface_ips"] = "false"
            if mac_disabled:
                query_params["sync_vm_interface_macs"] = "false"
    if sync_type == SyncTypeChoices.VM_INTERFACES and mac_disabled:
        query_params["sync_vm_interface_macs"] = "false"
    if sync_type == SyncTypeChoices.VIRTUAL_MACHINES and run_id:
        query_params["run_id"] = run_id
    if target_vm_ids:
        query_params["netbox_vm_ids"] = ",".join(target_vm_ids)
    return query_params


def _iter_cause_strings(value: object, depth: int = 0) -> Iterator[str]:
    """Yield the error-describing strings reachable from ``value``.

    FastAPI reports validation and dependency errors as a *list* under
    ``detail`` (``[{"loc": [...], "msg": "...", "input": {...}}]``), so a
    transport failure surfaced through that shape is invisible to a flat
    ``payload["detail"]`` read. Recursion is therefore necessary — but it stays
    keyed on ``_NESTED_CAUSE_KEYS`` so submitted ``input`` (which echoes the
    request body, credentials included) is never scanned.
    """
    if depth > _CAUSE_RECURSION_LIMIT:
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _iter_cause_strings(item, depth + 1)
    elif isinstance(value, dict):
        for key in _NESTED_CAUSE_KEYS:
            if key in value:
                yield from _iter_cause_strings(value[key], depth + 1)


def _names_transport_failure(payload: object) -> bool:
    """Return ``True`` when the payload's *cause* names a transport failure.

    Only the error-describing fields are searched (``_NESTED_CAUSE_KEYS``),
    never the payload as a whole, so ordinary data that happens to contain a
    marker word cannot make a real rejection look retryable. A non-dict body is
    matched whole because then the body *is* the error text.
    """
    if isinstance(payload, dict):
        parts = [_extract_backend_error_text(payload) or ""]
        for key in _ERROR_CAUSE_KEYS:
            if key in payload:
                parts.extend(_iter_cause_strings(payload[key]))
        haystack = " ".join(parts)
    else:
        haystack = str(payload)
    lowered = haystack.lower()
    return any(marker in lowered for marker in _TRANSPORT_FAILURE_MARKERS)


def _is_retryable_stage_failure(status: int, payload: object) -> bool:
    """Return ``True`` when a failed stage is worth retrying.

    5xx and 429 are retryable by definition. A 400 is retryable only when the
    reported cause names a transport failure — see ``_TRANSPORT_FAILURE_MARKERS``
    for why proxbox-api can report one under a 400.
    """
    if status >= 500 or status == 429:
        return True
    if status != 400:
        return False
    return _names_transport_failure(payload)


def _stage_retry_after(payload: object) -> float | None:
    """Return a bounded Retry-After delta from a stream failure payload."""
    if not isinstance(payload, dict):
        return None
    value = payload.get("retry_after")
    headers = payload.get("headers")
    if value is None and isinstance(headers, dict):
        value = headers.get("Retry-After") or headers.get("retry-after")
    return parse_retry_after(value, maximum=_STAGE_RETRY_MAX_DELAY)


def _stage_retry_delay(payload: object, retry_index: int) -> float:
    """Prefer Retry-After, otherwise return bounded exponential backoff."""
    retry_after = _stage_retry_after(payload)
    if retry_after is not None:
        return retry_after
    return min(
        _STAGE_RETRY_INITIAL_DELAY * (2**retry_index),
        _STAGE_RETRY_MAX_DELAY,
    )


# Causes that identify a transport failure for *attribution* only. They are
# deliberately kept apart from ``_TRANSPORT_FAILURE_MARKERS`` so that adding a
# phrase here never widens which failures are retried.
_TRANSPORT_ATTRIBUTION_MARKERS: tuple[str, ...] = (
    "tls error",
    "tls stream open failure",
    "ssl error",
    "sslerror",
    "certificate verify failed",
    "eof occurred in violation of protocol",
    "ended without a complete event",
)


def _classify_stage_failure(
    status: int, payload: object
) -> _StageFailureClassification:
    """Classify a failed attempt without changing retry eligibility.

    ``run_sync_stream`` stamps every failed payload with ``failure_kind`` — the
    producer is the only code that knows whether a backend-authored body was
    received — and that verdict is final: a completed stream whose ``complete``
    event said ``ok=false`` is an application failure even though the proxy
    returns it as HTTP 503, and a TLS or connection failure is transport even
    when a validation ``input`` value happens to contain a marker phrase.
    Payloads without provenance (other producers, hand-built responses) fall
    back to the cause text, then to the gateway status codes.
    """
    if isinstance(payload, dict):
        kind = payload.get("failure_kind")
        if kind in ("transport", "application"):
            return kind
        if "response" in payload:
            return "application"
    if _names_transport_failure(payload) or _names_transport_attribution(payload):
        return "transport"
    if status in {502, 503, 504}:
        return "transport"
    return "application"


def _backend_not_ready_attempt(
    attempts: Sequence[_StageFailureAttempt],
) -> _StageFailureAttempt | None:
    """Return the first attempt that reported a not-yet-bootstrapped backend.

    The readiness advisory is independent of primary-cause selection: a backend
    that was still initialising on *any* attempt is worth telling the operator
    about, even when an earlier attempt already carried the application cause.
    """
    for attempt in attempts:
        if attempt.status in (503, 404) and "init_ok" in attempt.detail:
            return attempt
    return None


def _names_transport_attribution(payload: object) -> bool:
    """Return ``True`` when the payload's cause names a TLS or stream-open failure."""
    if isinstance(payload, dict):
        haystack = _extract_backend_error_text(payload) or ""
    else:
        haystack = str(payload)
    lowered = haystack.lower()
    return any(marker in lowered for marker in _TRANSPORT_ATTRIBUTION_MARKERS)


def _execute_stage_sync(
    job: "ProxboxSyncJob",
    sync_type: str,
    stream_path: str,
    query_params: dict[str, str] | None,
    on_frame: Callable[[str, dict[str, object]], None],
    endpoint_id: int | None = None,
    preflight_hint: str | None = None,
    deadline: SyncJobDeadline | None = None,
) -> tuple[dict[str, object], float]:
    """Execute a single stage sync and return payload.

    ``preflight_hint`` carries non-fatal warnings from the pre-sync preflight so
    a stage failure can name the earlier problem that likely caused it, instead
    of leaving the operator with only whatever error the backend surfaced.
    """
    from netbox_proxbox.services import run_sync_stream

    job.logger.info(f"Starting stage: {sync_type} ({stream_path})")
    stage_started = time.monotonic()
    last_heartbeat = stage_started

    def _heartbeat() -> None:
        nonlocal last_heartbeat
        now = time.monotonic()
        if now - last_heartbeat < _HEARTBEAT_SECONDS:
            return
        elapsed = _format_seconds(now - stage_started)
        job.logger.info(
            f"Stage '{sync_type}' still running on '{stream_path}' (elapsed {elapsed})"
        )
        last_heartbeat = now

    def _on_frame_with_heartbeat(
        event: str,
        data: dict[str, object],
        forward: Callable[[str, dict[str, object]], None],
    ) -> None:
        forward(event, data)
        _heartbeat()

    attempts: list[_StageFailureAttempt] = []
    for _attempt in range(_STAGE_RETRY_MAX + 1):
        remaining = deadline.remaining(time.monotonic()) if deadline else 3600.0
        if remaining <= 0:
            raise RuntimeError("Job deadline reached before the stage could finish.")
        job.logger.info(f"Checking backend readiness for stage '{sync_type}'...")
        attempt_started = time.monotonic()
        payload, status = run_sync_stream(
            stream_path,
            query_params=query_params,
            on_frame=lambda e, d: _on_frame_with_heartbeat(e, d, on_frame),
            endpoint_id=endpoint_id,
            timeout=min(3600.0, remaining),
            deadline=deadline,
        )
        if status >= 400:
            attempts.append(
                _StageFailureAttempt(
                    attempt_index=_attempt + 1,
                    status=status,
                    detail=_extract_backend_error_text(payload) or str(payload),
                    classification=_classify_stage_failure(status, payload),
                    elapsed=round(time.monotonic() - attempt_started, 3),
                    payload=payload,
                )
            )
        elapsed = _format_seconds(time.monotonic() - stage_started)
        job.job.save(update_fields=["log_entries"])

        if status < 400:
            stage_runtime = round(time.monotonic() - stage_started, 3)
            job.logger.info(
                f"Stage completed: {sync_type} ({stream_path}) HTTP {status} in {elapsed}"
            )
            return payload, stage_runtime

        if _is_retryable_stage_failure(status, payload) and _attempt < _STAGE_RETRY_MAX:
            retry_detail = attempts[-1].detail
            retry_delay = _stage_retry_delay(payload, _attempt)
            if deadline:
                retry_delay = deadline.cap(retry_delay, time.monotonic())
                if retry_delay <= 0:
                    raise RuntimeError(
                        "Job deadline reached before the stage could be retried."
                    )
            job.logger.warning(
                f"Stage {sync_type} failed (HTTP {status}): {retry_detail} "
                f"-- retrying in {retry_delay:.0f}s "
                f"(attempt {_attempt + 1}/{_STAGE_RETRY_MAX})"
            )
            job.job.save(update_fields=["log_entries"])
            time.sleep(retry_delay)
            continue

        # 4xx (not retryable) or all retries exhausted
        break

    user_detail = _compose_stage_failure_message(sync_type, attempts)
    readiness_attempt = _backend_not_ready_attempt(attempts)
    if readiness_attempt is not None:
        job.logger.error(
            f"Backend not ready for stage '{sync_type}': {readiness_attempt.detail}. "
            "Check proxbox-api bootstrap logs and verify NetBox connectivity."
        )
    if preflight_hint:
        # The backend often reports a generic downstream symptom (a failed tag,
        # a missing object) when the real cause was an earlier preflight problem.
        # Say so, so the operator fixes the cause instead of the symptom.
        job.logger.error(
            f"Stage '{sync_type}' likely failed because of an earlier "
            f"problem. {preflight_hint}"
        )
        user_detail = f"{user_detail} {preflight_hint}"
    job.logger.error(user_detail)
    raise RuntimeError(user_detail)


def _proxmox_endpoint_scopes(
    proxmox_endpoint_ids: object,
) -> list[list[str]]:
    """Return one flat-query endpoint scope per backend SSE run."""
    requested: list[str] = []
    for value in list(proxmox_endpoint_ids or []):
        endpoint_id = str(value).strip()
        if not endpoint_id:
            continue
        try:
            int(endpoint_id)
        except (TypeError, ValueError):
            continue
        requested.append(endpoint_id)
    if requested:
        try:
            from netbox_proxbox.models import ProxmoxEndpoint

            enabled_ids = {
                str(pk)
                for pk in ProxmoxEndpoint.objects.filter(
                    pk__in=[int(endpoint_id) for endpoint_id in requested],
                    enabled=True,
                ).values_list("pk", flat=True)
            }
        except (ImportError, RuntimeError, AttributeError, ValueError):
            enabled_ids = set(requested)
        return [
            [endpoint_id] for endpoint_id in requested if endpoint_id in enabled_ids
        ]

    try:
        from netbox_proxbox.models import ProxmoxEndpoint

        endpoint_ids = [
            str(pk)
            for pk in ProxmoxEndpoint.objects.filter(enabled=True).values_list(
                "pk", flat=True
            )
        ]
    except (ImportError, RuntimeError, AttributeError):
        endpoint_ids = []
    # No enabled endpoint means *no scope*, never the empty scope. An empty scope
    # reaches the backend as a request with no ``proxmox_endpoint_ids`` at all,
    # which the backend reads as "sync every endpoint you hold" — so disabling the
    # last ProxmoxEndpoint would have widened the sync to whatever proxbox-api
    # still had registered, instead of stopping it. The caller turns an empty
    # scope list into a fail-loud endpoint-scope record.
    return [[endpoint_id] for endpoint_id in endpoint_ids]


def _endpoint_display_name(endpoint_id: str | None) -> str:
    """Return the configured endpoint name for failure summaries."""
    if endpoint_id is None:
        return ""
    from netbox_proxbox.models import ProxmoxEndpoint

    try:
        names = ProxmoxEndpoint.objects.filter(pk=endpoint_id).values_list(
            "name", flat=True
        )
        name = names.first() if hasattr(names, "first") else next(iter(names), "")
    except (AttributeError, TypeError):
        return ""
    return str(name or "")


def _resolve_wire_endpoint_ids(
    endpoint_scopes: list[list[str]],
    fastapi_endpoint_id: int | None = None,
) -> tuple[dict[str, str], str | None]:
    """Map plugin ``ProxmoxEndpoint`` pks (used in scopes) to backend database ids.

    The backend's ``proxmox_sessions`` dependency filters on its *own* endpoint
    ids, which differ from NetBox plugin primary keys. Returns
    ``({plugin_pk_str: backend_id_str}, error)``; ``error`` is set only when the
    backend endpoint list could not be fetched. Plugin pks with no backend match
    are omitted so the caller can fail loud per endpoint rather than syncing an
    unscoped (all-endpoint) request.

    ``fastapi_endpoint_id`` must be the *same* backend the stages will run
    against: the ids returned here are that backend's own primary keys and are
    meaningless — or worse, wrong but valid — against a different one.
    """
    plugin_pks = {
        scope[0] for scope in endpoint_scopes if scope and str(scope[0]).strip()
    }
    if not plugin_pks:
        return {}, None

    from netbox_proxbox.models import ProxmoxEndpoint
    from netbox_proxbox.services.backend_proxy import get_fastapi_request_context
    from netbox_proxbox.views.backend_sync import resolve_backend_endpoint_ids

    ctx = get_fastapi_request_context(endpoint_id=fastapi_endpoint_id)
    if ctx is None or not ctx.http_url:
        return (
            {},
            "FastAPI endpoint not configured; cannot resolve backend endpoint ids",
        )

    endpoints = list(
        ProxmoxEndpoint.objects.filter(
            pk__in=[int(pk) for pk in plugin_pks], enabled=True
        )
    )
    if not endpoints:
        return {}, None
    mapping, error = resolve_backend_endpoint_ids(
        endpoints,
        base_url=ctx.http_url,
        auth_headers=ctx.headers or {},
        backend_verify_ssl=bool(ctx.verify_ssl),
    )
    if error:
        return {}, error
    resolved = {str(pk): str(backend_id) for pk, backend_id in mapping.items()}
    capture = _WIRE_ENDPOINT_ID_CAPTURE.get()
    if capture is not None:
        capture.update(resolved)
    return resolved, None


@contextmanager
def capture_wire_endpoint_ids() -> Iterator[dict[str, str]]:
    """Capture wire endpoint ids resolved inside one stage-run call tree."""
    captured: dict[str, str] = {}
    token = _WIRE_ENDPOINT_ID_CAPTURE.set(captured)
    try:
        yield captured
    finally:
        _WIRE_ENDPOINT_ID_CAPTURE.reset(token)


def _no_endpoint_scope_reason(requested_endpoint_ids: object) -> str:
    """Explain why a run resolved *no* Proxmox endpoint scope at all.

    Shared by the staged and the selected-object paths so both refuse in the
    same words. The two cases read very differently to an operator — a stale
    selection on this one run, versus an estate with nothing enabled — and the
    second has to say out loud that dropping the filter is not the safe
    degradation, because "just sync everything then" is exactly the fix the
    message would otherwise invite.
    """
    if requested_endpoint_ids:
        return (
            "every Proxmox endpoint selected for this run is disabled or no "
            "longer exists, so there was nothing to sync"
        )
    return (
        "no enabled Proxmox endpoint exists in NetBox, so there was "
        "nothing to sync. Syncing without an endpoint filter is not a "
        "fallback: the backend would sync every endpoint it still holds, "
        "including ones disabled here"
    )


def _batch_wire_endpoint_scope(
    requested_endpoint_ids: object,
    fastapi_endpoint_id: int | None = None,
) -> tuple[str, list[str], str | None, dict[str, str]]:
    """Resolve the backend Proxmox endpoint scope for a selected-object run.

    Returns ``(comma_separated_backend_ids, skipped_plugin_pks, error,
    wire_id_by_plugin_pk)``.

    The trailing map is what lets the caller narrow *per object* instead of
    sending the whole job-wide scope with every request. The job-wide scope is
    still the right answer when an object's own endpoint cannot be determined,
    so both are returned rather than one replacing the other.

    The selected-object path reaches proxbox-api through ``sync_individual()``
    rather than the SSE stage loop, but both land on the same
    ``ProxmoxSessionsDep`` — and that dependency reads a *missing*
    ``proxmox_endpoint_ids`` as "use every endpoint I hold". So the batch path
    needs exactly the resolution and the fail-loud behaviour the staged path
    already has; without it, a selected-object sync against a NetBox whose
    endpoints are all disabled still reaches whatever the backend kept.

    A *partially* resolvable scope is not an error: the resolved endpoints are
    returned and the rest are reported as ``skipped_plugin_pks`` for the caller
    to log. Failing the whole run because one unrelated endpoint drifted would
    be a regression, while the narrowed scope is still strictly safer than the
    unscoped request this replaces.

    What the narrowed scope does **not** do on its own is guarantee that an
    object living on a skipped endpoint fails loudly. It only does so when no
    other in-scope endpoint can answer for it — and Proxmox identifiers are not
    globally unique, so a cluster name, node name or VMID duplicated across two
    estates would be answered by the wrong one. Per-object pinning through
    ``_owner_endpoint_pks_by_cluster_id()`` is what closes that gap; this map is
    the input it needs.
    """
    endpoint_scopes = _proxmox_endpoint_scopes(requested_endpoint_ids)
    if not endpoint_scopes:
        return "", [], _no_endpoint_scope_reason(requested_endpoint_ids), {}

    wire_ids, error = _resolve_wire_endpoint_ids(
        endpoint_scopes, fastapi_endpoint_id=fastapi_endpoint_id
    )
    if error:
        return (
            "",
            [],
            (
                "the enabled Proxmox endpoints could not be resolved to ProxBox "
                f"backend ids, so this sync would not have been scoped to them: {error}"
            ),
            {},
        )

    plugin_pks = [scope[0] for scope in endpoint_scopes if scope]
    resolved = {str(pk): str(wire_ids[pk]) for pk in plugin_pks if pk in wire_ids}
    scope_ids = [wire_ids[pk] for pk in plugin_pks if pk in wire_ids]
    skipped = [pk for pk in plugin_pks if pk not in wire_ids]
    if not scope_ids:
        return (
            "",
            skipped,
            (
                "none of the enabled Proxmox endpoints is registered with this "
                "ProxBox backend under a matching connection target, so this "
                "sync would not have been scoped to them"
            ),
            {},
        )
    return ",".join(scope_ids), skipped, None, resolved


def _batch_object_core_cluster_id(obj: object, batch_object_type: str) -> int | None:
    """Return the core ``virtualization.Cluster`` id a selected object belongs to.

    All five batch object types converge on a core cluster, though by different
    routes: a VM and a ``ProxmoxStorage`` carry it directly (``ProxmoxStorage``
    FKs to ``virtualization.Cluster``, not to ``ProxmoxCluster``), while backups,
    snapshots and task-history rows reach it through the object they describe.
    The backup case prefers its storage because that is the cluster its own sync
    parameters are built from — using the VM's would resolve an owner the
    request itself does not name.
    """

    def _cluster_id_of(candidate: object) -> int | None:
        value = getattr(candidate, "cluster_id", None)
        try:
            return int(value) if value else None
        except (TypeError, ValueError):
            return None

    if batch_object_type in {"virtual-machine", "proxmox-storage"}:
        return _cluster_id_of(obj)
    if batch_object_type == "vm-backup":
        return _cluster_id_of(getattr(obj, "proxmox_storage", None)) or _cluster_id_of(
            getattr(obj, "virtual_machine", None)
        )
    if batch_object_type in {"vm-snapshot", "vm-task-history"}:
        return _cluster_id_of(getattr(obj, "virtual_machine", None)) or _cluster_id_of(
            getattr(obj, "proxmox_storage", None)
        )
    return None


def _batch_object_owner_endpoint_pks(obj: object, batch_object_type: str) -> set[str]:
    """Return every plugin ``ProxmoxEndpoint`` pk that claims ``obj``'s cluster.

    Proxmox identifiers are scoped to an endpoint, not to the estate: two
    unrelated Proxmox installations can each have a ``cluster01`` with a node
    ``pve1`` running VMID ``100``. A selected-object request carries only those
    names, so sending it with the job-wide endpoint scope asks *every* in-scope
    endpoint and takes whichever answers — which on a duplicate is silently the
    wrong estate's data, written into this object's NetBox row.

    ``ProxmoxCluster`` is the join that settles it: it FKs to both the core
    cluster the object hangs off and the ``ProxmoxEndpoint`` it was reflected
    from. This mirrors ``views/vm_sync_now.py::_endpoint_ids_for_vm()``.

    The result is a **set**, not a single pk, because the caller has to keep
    three outcomes apart: exactly one claimant is the owner and the object pins
    there; an empty set is *unknown* (no cluster, or nothing reflected yet) and
    may widen to the job-wide scope so a first-ever sync can still discover its
    endpoint; two or more claimants is *ambiguous* and must fail the object,
    because a duplicated namespace is precisely where widening would let the
    wrong estate answer. Do not collapse ambiguous into unknown here — that
    reintroduces the cross-estate write this resolution exists to prevent.

    ``_run_batch_selected_sync()`` does not call this per object; it runs
    ``_owner_endpoint_pks_by_cluster_id()`` once for the whole batch and
    classifies the same three ways. This is the single-object equivalent.
    """
    cluster_id = _batch_object_core_cluster_id(obj, batch_object_type)
    if not cluster_id:
        return set()
    return _owner_endpoint_pks_by_cluster_id([cluster_id]).get(cluster_id, set())


def _owner_endpoint_pks_by_cluster_id(cluster_ids: list[int]) -> dict[int, set[str]]:
    """Map core cluster id → the set of ``ProxmoxEndpoint`` pks claiming it.

    One query for the whole batch: a selected-object run can carry hundreds of
    objects, and resolving each one's owner separately would put a query per
    object in front of a sync that is already doing one HTTP call per object.

    The **whole claim set** is returned, not just the unambiguous singletons,
    because the caller needs to tell three states apart and collapsing them here
    would destroy the distinction. A cluster absent from the map is *unknown* —
    nothing has reflected it yet — and may safely widen to the job-wide scope. A
    cluster mapping to two or more pks is *ambiguous*: we know the estate has a
    duplicated namespace, which is the one case where widening is actively
    dangerous. See ``_batch_object_owner_endpoint_pks()``.
    """
    if not cluster_ids:
        return {}

    from netbox_proxbox.models import ProxmoxCluster

    seen: dict[int, set[str]] = {}
    rows = (
        ProxmoxCluster.objects.filter(netbox_cluster_id__in=set(cluster_ids))
        .exclude(endpoint__isnull=True)
        .values_list("netbox_cluster_id", "endpoint_id")
        .distinct()
    )
    for cluster_id, endpoint_pk in rows:
        seen.setdefault(int(cluster_id), set()).add(str(endpoint_pk))
    return seen


def _record_unresolved_endpoint(
    job: "ProxboxSyncJob",
    endpoint_id: str | None,
    stages: list[str],
    stages_out: list[dict[str, object]],
    wire_resolve_error: str | None,
) -> None:
    """Record disabled-stage skips or one fail-loud unresolved scope."""
    _set_sync_mode_vars(effective_sync_modes_for_endpoint(endpoint_id))
    mode_skips = {stage: _stage_skip_reason(stage) for stage in stages}
    if all(reason is not None for reason in mode_skips.values()):
        job.logger.info(
            f"Proxmox endpoint {endpoint_id} is not registered on the ProxBox "
            "backend, but every selected stage is disabled by its sync modes — "
            "recording skips instead of failing"
        )
        for stage, skip_reason in mode_skips.items():
            stages_out.append(
                {
                    "sync_type": stage,
                    "endpoint_id": endpoint_id,
                    "stream_path": None,
                    "runtime_seconds": 0.0,
                    "result_summary": {
                        "ok": True,
                        "skipped": True,
                        "reason": skip_reason,
                    },
                }
            )
        return
    reason = wire_resolve_error or (
        f"Proxmox endpoint {endpoint_id} could not be resolved to a current "
        "ProxBox backend endpoint (not registered, or the backend's stored copy "
        "points at a different host or port); skipping to avoid syncing the "
        "wrong endpoint"
    )
    job.logger.error(f"Skipping SSE sync for Proxmox endpoint {endpoint_id}: {reason}")
    stages_out.append(
        {
            "sync_type": "endpoint-scope",
            "endpoint_id": endpoint_id,
            "stream_path": None,
            "runtime_seconds": 0.0,
            "result_summary": {"ok": False, "error": reason},
        }
    )


def _run_all_stages_sync(
    job: "ProxboxSyncJob",
    stages: list[str],
    params: dict[str, object],
    run_started: float,
    deadline: SyncJobDeadline | None = None,
    preflight_hint: str | None = None,
) -> list[dict[str, object]]:
    """Run all sync stages in order and return stage results.

    ``preflight_hint`` is forwarded to every stage so a failure can point back at
    a non-fatal preflight problem that plausibly caused it.
    """
    endpoint_scopes = _proxmox_endpoint_scopes(params.get("proxmox_endpoint_ids"))
    if not endpoint_scopes:
        # Nothing enabled to sync. Returning here — rather than falling through to
        # a stage loop that never iterates — is what makes the run *fail loud*:
        # an empty ``stages_out`` finishes green, having synced nothing, which is
        # the silent no-op this preflight work exists to eliminate. The caller
        # turns this record into a "No sync stage ran" error.
        return _empty_endpoint_scope_result(job, params)

    # Read before resolving: the backend-local ids below are only valid against
    # the backend the stages will actually run on.
    fastapi_endpoint_id = params.get("fastapi_endpoint_id")
    backend_id_by_pk, wire_resolve_error = _resolve_wire_endpoint_ids(
        endpoint_scopes,
        fastapi_endpoint_id=fastapi_endpoint_id,  # type: ignore[arg-type]
    )

    flush_interval = 2.0
    log_throttle = 1.5
    last_flush = time.monotonic()
    last_progress_log = time.monotonic()

    def on_frame(event: str, data: dict[str, object]) -> None:
        nonlocal last_flush, last_progress_log
        if event == "complete":
            return
        now = time.monotonic()
        line = json.dumps(data, default=str)
        if len(line) > 600:
            line = line[:600] + "…"
        if event == "error" or now - last_progress_log >= log_throttle:
            job.logger.info("[proxbox-stream] {}: {}".format(event, line))
            last_progress_log = now
        if now - last_flush >= flush_interval:
            job.job.save(update_fields=["log_entries"])
            last_flush = now

    stages_out: list[dict[str, object]] = []

    target_vm_ids = [str(x) for x in list(params.get("netbox_vm_ids") or []) if str(x)]
    netbox_branch_schema_id = params.get("netbox_branch_schema_id")
    sync_run_id = str(params.get("run_id") or "").strip() or None
    for endpoint_scope in _iter_scopes_before_deadline(
        job, endpoint_scopes, stages_out, run_started, deadline
    ):
        endpoint_id = endpoint_scope[0] if endpoint_scope else None
        endpoint_failed = False
        wire_scope, unresolved = _wire_scope_for_stage_endpoint(
            job,
            endpoint_scope,
            backend_id_by_pk,
            stages,
            stages_out,
            wire_resolve_error,
        )
        if unresolved:
            continue
        base_query = _build_base_query_params(
            endpoint_scope,
            params.get("netbox_endpoint_ids"),
            wire_proxmox_endpoint_ids=wire_scope,
        )
        if netbox_branch_schema_id:
            base_query["netbox_branch_schema_id"] = str(netbox_branch_schema_id)

        (
            iface_disabled,
            ip_disabled,
            mac_disabled,
            disable_vm_network_on_vm_stage,
        ) = _network_stage_options(stages)

        for st in stages:
            skip_reason = _stage_skip_reason(st)
            if skip_reason:
                job.logger.info(
                    f"Skipping stage {st} for endpoint "
                    f"{endpoint_id or 'unscoped'}: {skip_reason}"
                )
                stages_out.append(_skipped_stage_result(st, endpoint_id, skip_reason))
                continue
            query_params = _build_stage_query_params(
                base_query,
                st,
                target_vm_ids,
                disable_vm_network_on_vm_stage=disable_vm_network_on_vm_stage,
                iface_disabled=iface_disabled,
                ip_disabled=ip_disabled,
                mac_disabled=mac_disabled,
                run_id=sync_run_id,
            )
            stage_paths = _sync_stream_paths_for_stage(st, target_vm_ids)

            for stream_path in stage_paths:
                try:
                    payload, stage_runtime = _execute_stage_sync(
                        job,
                        st,
                        stream_path,
                        query_params,
                        on_frame,
                        fastapi_endpoint_id,
                        preflight_hint=preflight_hint,
                        deadline=deadline,
                    )
                except RuntimeError as exc:
                    if _optional_stage_can_skip(st, exc):
                        job.logger.warning(
                            f"Optional stage '{st}' failed and was skipped: {exc}"
                        )
                        job.job.save(update_fields=["log_entries"])
                        continue
                    cause = str(exc)
                    job.logger.error(
                        f"Stopping remaining stages for Proxmox endpoint "
                        f"{endpoint_id or 'unscoped'} after required stage '{st}' "
                        f"failed: {cause}"
                    )
                    stages_out.append(
                        {
                            "sync_type": "endpoint-scope",
                            "endpoint_id": endpoint_id,
                            "endpoint_name": _endpoint_display_name(endpoint_id),
                            "stream_path": stream_path,
                            "runtime_seconds": round(time.monotonic() - run_started, 3),
                            "result_summary": {
                                "ok": False,
                                "stage": st,
                                "error": cause,
                            },
                        }
                    )
                    endpoint_failed = True
                    break
                response = payload.get("response") or {}
                stages_out.append(
                    {
                        "sync_type": st,
                        "endpoint_id": endpoint_id,
                        "stream_path": stream_path,
                        "runtime_seconds": stage_runtime,
                        "result_summary": {
                            "path": payload.get("path"),
                            "ok": response.get("ok"),
                        },
                    }
                )
            if endpoint_failed:
                break

    return stages_out


def _empty_endpoint_scope_result(
    job: "ProxboxSyncJob", params: dict[str, object]
) -> list[dict[str, object]]:
    """Build the fatal no-endpoint result used by whole-stage orchestration."""
    reason = _no_endpoint_scope_reason(params.get("proxmox_endpoint_ids"))
    job.logger.error(f"Skipping SSE sync entirely: {reason}")
    return [
        {
            "sync_type": "endpoint-scope",
            "endpoint_id": None,
            "stream_path": None,
            "runtime_seconds": 0.0,
            "result_summary": {"ok": False, "error": reason},
        }
    ]


def _wire_scope_for_stage_endpoint(
    job: "ProxboxSyncJob",
    endpoint_scope: list[str],
    backend_id_by_pk: dict[str, str],
    stages: list[str],
    stages_out: list[dict[str, object]],
    wire_resolve_error: str | None,
) -> tuple[list[str] | None, bool]:
    """Resolve and log one endpoint's backend-local stage scope."""
    if not endpoint_scope:
        job.logger.info("Running SSE sync with no Proxmox endpoint filter")
        return None, False
    endpoint_id = endpoint_scope[0]
    backend_id = backend_id_by_pk.get(str(endpoint_id))
    if backend_id is None:
        _record_unresolved_endpoint(
            job, endpoint_id, stages, stages_out, wire_resolve_error
        )
        return None, True
    job.logger.info(
        f"Running SSE sync for Proxmox endpoint {endpoint_id} (backend id {backend_id})"
    )
    return [backend_id], False


def _optional_stage_can_skip(sync_type: str, exc: RuntimeError) -> bool:
    """Return whether a failed optional stage may continue before deadline."""
    return sync_type in _SKIPPABLE_STAGES and "Job deadline reached" not in str(exc)


def _network_stage_options(stages: list[str]) -> tuple[bool, bool, bool, bool]:
    """Return network-mode flags shared by each endpoint stage loop."""
    iface_disabled = _sync_mode_for_resource("vm_interface") == SyncModeChoices.DISABLED
    ip_disabled = _sync_mode_for_resource("ip_address") == SyncModeChoices.DISABLED
    mac_disabled = _sync_mode_for_resource("mac") == SyncModeChoices.DISABLED
    dedicated = bool(
        {SyncTypeChoices.VM_INTERFACES, SyncTypeChoices.IP_ADDRESSES}.intersection(
            stages
        )
    )
    disable_on_vm = SyncTypeChoices.VIRTUAL_MACHINES in stages and (
        dedicated or iface_disabled
    )
    return iface_disabled, ip_disabled, mac_disabled, disable_on_vm


def _skipped_stage_result(
    sync_type: str,
    endpoint_id: str | None,
    reason: str,
) -> dict[str, object]:
    """Build one successful stage record for a configured skip."""
    return {
        "sync_type": sync_type,
        "endpoint_id": endpoint_id,
        "stream_path": None,
        "runtime_seconds": 0.0,
        "result_summary": {"ok": True, "skipped": True, "reason": reason},
    }


def _record_deadline_endpoints(
    job: "ProxboxSyncJob",
    endpoint_scopes: list[list[str]],
    stages_out: list[dict[str, object]],
    run_started: float,
) -> None:
    """Persist one clear failure record for every endpoint left at deadline."""
    cause = "Job deadline reached; no time remains before the persistence reserve."
    for endpoint_scope in endpoint_scopes:
        endpoint_id = endpoint_scope[0] if endpoint_scope else None
        job.logger.error(
            f"Skipping remaining stages for Proxmox endpoint "
            f"{endpoint_id or 'unscoped'}: {cause}"
        )
        stages_out.append(
            {
                "sync_type": "endpoint-scope",
                "endpoint_id": endpoint_id,
                "endpoint_name": _endpoint_display_name(endpoint_id),
                "stream_path": None,
                "runtime_seconds": round(time.monotonic() - run_started, 3),
                "result_summary": {"ok": False, "error": cause},
            }
        )


def _iter_scopes_before_deadline(
    job: "ProxboxSyncJob",
    endpoint_scopes: list[list[str]],
    stages_out: list[dict[str, object]],
    run_started: float,
    deadline: SyncJobDeadline | None,
) -> Iterator[list[str]]:
    """Yield endpoint scopes until the executable budget is exhausted."""
    for index, endpoint_scope in enumerate(endpoint_scopes):
        if deadline and deadline.remaining(time.monotonic()) <= 0:
            _record_deadline_endpoints(
                job, endpoint_scopes[index:], stages_out, run_started
            )
            return
        yield endpoint_scope
