"""Behavior tests for direct plugin-model Sync Now action views."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types
from types import SimpleNamespace

import pytest

from tests.conftest import HttpResponseRedirect, load_plugin_module


REPO_ROOT = Path(__file__).resolve().parents[1]


DIRECT_ACTIONS = (
    (
        "cluster",
        "ProxmoxClusterSyncNowView",
        None,
        "Cluster 'shared-cluster'",
    ),
    (
        "node",
        "ProxmoxNodeSyncNowView",
        None,
        "Node 'pve-a'",
    ),
    (
        "storage",
        "ProxmoxStorageSyncNowView",
        None,
        "Storage 'local-lvm'",
    ),
    (
        "backup",
        "VMBackupSyncNowView",
        "_resolve_vm_backup_batch_params",
        "Backup 'backup/vol-100'",
    ),
    (
        "snapshot",
        "VMSnapshotSyncNowView",
        "_resolve_vm_snapshot_batch_params",
        "Snapshot 'before-upgrade'",
    ),
    (
        "task_history",
        "VMTaskHistorySyncNowView",
        "_resolve_task_history_batch_params",
        "Task history 'UPID:pve:100'",
    ),
)

RESOLVER_ACTIONS = tuple(action for action in DIRECT_ACTIONS if action[2] is not None)
ISOLATION_ACTIONS = (*DIRECT_ACTIONS, ("vm", "VirtualMachineSyncNowView", None, ""))


def _install_action_stubs(
    monkeypatch,
    *,
    resolver_name=None,
    resolver_result=None,
    scope_result=None,
) -> dict[str, object]:
    captured = {}

    individual_sync = types.ModuleType("netbox_proxbox.services.individual_sync")

    def fake_sync(path, query_params, **kwargs):
        captured["sync"] = (path, query_params, kwargs)
        return {"action": "updated"}, 200, ["cluster"]

    individual_sync.sync_individual_with_dependencies = fake_sync
    monkeypatch.setitem(
        sys.modules,
        "netbox_proxbox.services.individual_sync",
        individual_sync,
    )

    branch_lifecycle = types.ModuleType("netbox_proxbox.services.branch_lifecycle")
    branch_lifecycle.BranchingUnavailableError = type(
        "BranchingUnavailableError", (RuntimeError,), {}
    )
    branch_lifecycle.ActiveBranchRequiredError = type(
        "ActiveBranchRequiredError", (RuntimeError,), {}
    )
    branch_lifecycle.require_branch_isolation_or_raise = lambda: SimpleNamespace(
        state="enabled"
    )
    branch_lifecycle.require_active_branch_schema_id = lambda decision: "branch-schema"
    monkeypatch.setitem(
        sys.modules,
        "netbox_proxbox.services.branch_lifecycle",
        branch_lifecycle,
    )

    sync_params = types.ModuleType("netbox_proxbox.sync_params")
    if resolver_name is not None:
        setattr(sync_params, resolver_name, lambda obj: resolver_result)
    monkeypatch.setitem(sys.modules, "netbox_proxbox.sync_params", sync_params)

    tenant_assignment = types.ModuleType("netbox_proxbox.services.tenant_assignment")
    tenant_assignment.maybe_assign_tenant_from_cluster = lambda *args, **kwargs: False
    tenant_assignment.maybe_assign_tenant_from_regex = lambda *args, **kwargs: False
    tenant_assignment.maybe_assign_tenant_from_tags = lambda *args, **kwargs: False
    monkeypatch.setitem(
        sys.modules,
        "netbox_proxbox.services.tenant_assignment",
        tenant_assignment,
    )

    object_scope = types.ModuleType("netbox_proxbox.object_scope")
    object_scope.is_proxbox_virtual_machine = lambda _obj: True
    monkeypatch.setitem(sys.modules, "netbox_proxbox.object_scope", object_scope)

    endpoint_scope = types.ModuleType("netbox_proxbox.views.sync_now.endpoint_scope")
    resolved_scope = scope_result or (
        {
            "fastapi_endpoint_id": 7,
            "proxmox_endpoint_ids": "71",
        },
        "shared-cluster",
        None,
    )
    endpoint_scope.resolve_target_proxmox_endpoint_scope = lambda *args, **kwargs: (
        resolved_scope
    )
    monkeypatch.setitem(
        sys.modules,
        "netbox_proxbox.views.sync_now.endpoint_scope",
        endpoint_scope,
    )

    sync_now = types.ModuleType("netbox_proxbox.views.sync_now")
    sync_now.__path__ = []

    def handle_sync_response(
        request,
        response,
        status,
        dependencies,
        object_label,
        redirect_url,
    ):
        captured["handled"] = (
            response,
            status,
            dependencies,
            object_label,
            redirect_url,
        )
        return HttpResponseRedirect(redirect_url)

    sync_now._handle_sync_response = handle_sync_response

    def branch_isolation_precondition(request, object_label, redirect_url):
        captured["isolation"] = (object_label, redirect_url)
        return "branch-schema", None

    sync_now._branch_isolation_precondition = branch_isolation_precondition
    monkeypatch.setitem(sys.modules, "netbox_proxbox.views.sync_now", sync_now)
    return captured


def _target(module_name: str, pk: int):
    common = {
        "pk": pk,
        "get_absolute_url": lambda: f"/plugins/proxbox/target/{pk}/",
    }
    if module_name == "cluster":
        return SimpleNamespace(name="shared-cluster", **common)
    if module_name == "node":
        return SimpleNamespace(
            name="pve-a",
            proxmox_cluster=SimpleNamespace(name="shared-cluster"),
            netbox_device=None,
            **common,
        )
    if module_name == "storage":
        return SimpleNamespace(
            name="local-lvm",
            cluster=SimpleNamespace(name="shared-cluster"),
            **common,
        )
    if module_name == "vm":
        return SimpleNamespace(
            name="vm-100",
            cluster=SimpleNamespace(name="shared-cluster"),
            device=None,
            proxbox_sync_state=SimpleNamespace(
                proxmox_vm_id=100,
                proxmox_vm_type="qemu",
            ),
            custom_field_data={},
            **common,
        )
    return SimpleNamespace(
        pk=pk,
        volume_id="backup/vol-100",
        name="before-upgrade",
        upid="UPID:pve:100",
        get_absolute_url=common["get_absolute_url"],
    )


@pytest.mark.parametrize(
    ("module_name", "view_name", "resolver_name", "object_label"),
    DIRECT_ACTIONS,
)
def test_direct_action_uses_resolved_params_and_active_branch(
    monkeypatch,
    module_name,
    view_name,
    resolver_name,
    object_label,
):
    resolver_result = None
    if resolver_name is not None:
        resolver_result = {
            "path": f"sync/individual/{module_name}",
            "query_params": {"pk": 17},
        }
    captured = _install_action_stubs(
        monkeypatch,
        resolver_name=resolver_name,
        resolver_result=resolver_result,
    )
    module = load_plugin_module(
        f"netbox_proxbox.views.sync_now.{module_name}",
        monkeypatch=monkeypatch,
    )
    target = _target(module_name, 17)
    monkeypatch.setattr(module, "get_object_or_404", lambda *args, **kwargs: target)

    request = SimpleNamespace(user=SimpleNamespace(username="operator"))
    response = getattr(module, view_name)().post(request, pk=17)

    assert response.url == "/plugins/proxbox/target/17/"
    expected_calls = {
        "cluster": (
            "sync/individual/cluster",
            {"cluster_name": "shared-cluster"},
        ),
        "node": (
            "sync/individual/node",
            {"cluster_name": "shared-cluster", "node_name": "pve-a"},
        ),
        "storage": (
            "sync/individual/storage",
            {"cluster_name": "shared-cluster", "storage_name": "local-lvm"},
        ),
    }
    expected_path, expected_query = expected_calls.get(
        module_name,
        (
            f"sync/individual/{module_name}",
            {"pk": 17, "cluster_name": "shared-cluster"},
        ),
    )
    assert captured["sync"] == (
        expected_path,
        expected_query,
        {
            "netbox_branch_schema_id": "branch-schema",
            "fastapi_endpoint_id": 7,
            "proxmox_endpoint_ids": "71",
        },
    )
    assert captured["handled"] == (
        {"action": "updated"},
        200,
        ["cluster"],
        object_label,
        "/plugins/proxbox/target/17/",
    )


@pytest.mark.parametrize(
    ("module_name", "view_name", "resolver_name", "object_label"),
    RESOLVER_ACTIONS,
)
def test_direct_action_with_missing_context_redirects_without_syncing(
    monkeypatch,
    module_name,
    view_name,
    resolver_name,
    object_label,
):
    captured = _install_action_stubs(
        monkeypatch,
        resolver_name=resolver_name,
        resolver_result={"error": "missing context", "status": 422},
    )
    module = load_plugin_module(
        f"netbox_proxbox.views.sync_now.{module_name}",
        monkeypatch=monkeypatch,
    )
    target = _target(module_name, 23)
    monkeypatch.setattr(module, "get_object_or_404", lambda *args, **kwargs: target)

    request = SimpleNamespace(user=SimpleNamespace(username="operator"))
    response = getattr(module, view_name)().post(request, pk=23)

    assert response.url == "/plugins/proxbox/target/23/"
    assert "sync" not in captured
    assert "handled" not in captured
    assert module._messages_stub.calls
    assert module._messages_stub.calls[-1][0] == "error"


@pytest.mark.parametrize(
    ("module_name", "view_name", "resolver_name", "object_label"),
    DIRECT_ACTIONS,
)
def test_direct_action_with_unresolved_owner_redirects_without_syncing(
    monkeypatch,
    module_name,
    view_name,
    resolver_name,
    object_label,
):
    captured = _install_action_stubs(
        monkeypatch,
        resolver_name=resolver_name,
        resolver_result={
            "path": f"sync/individual/{module_name}",
            "query_params": {"cluster_name": "shared-cluster"},
        },
        scope_result=(None, None, "The owning Proxmox endpoint is disabled."),
    )
    module = load_plugin_module(
        f"netbox_proxbox.views.sync_now.{module_name}",
        monkeypatch=monkeypatch,
    )
    target = _target(module_name, 29)
    monkeypatch.setattr(module, "get_object_or_404", lambda *args, **kwargs: target)

    request = SimpleNamespace(user=SimpleNamespace(username="operator"))
    response = getattr(module, view_name)().post(request, pk=29)

    assert response.url == "/plugins/proxbox/target/29/"
    assert "sync" not in captured
    assert "handled" not in captured
    assert module._messages_stub.calls[-1] == (
        "error",
        "The owning Proxmox endpoint is disabled.",
    )


@pytest.mark.parametrize(
    ("module_name", "view_name", "resolver_name", "object_label"),
    ISOLATION_ACTIONS,
)
def test_missing_active_branch_stops_every_individual_transport(
    monkeypatch,
    module_name,
    view_name,
    resolver_name,
    object_label,
):
    """Every enabled action must return 409 before individual transport."""
    captured = _install_action_stubs(
        monkeypatch,
        resolver_name=resolver_name,
        resolver_result={"path": "unused", "query_params": {}},
    )
    lifecycle = sys.modules["netbox_proxbox.services.branch_lifecycle"]

    def require_active(decision):
        del decision
        raise lifecycle.ActiveBranchRequiredError(
            "Proxbox sync refused: branch isolation is enabled, but this request "
            "has no active READY branch schema; activate a branch or disable "
            "branch isolation."
        )

    lifecycle.require_active_branch_schema_id = require_active
    module = load_plugin_module(
        f"netbox_proxbox.views.sync_now.{module_name}",
        monkeypatch=monkeypatch,
    )
    monkeypatch.setattr(
        module,
        "_branch_isolation_precondition",
        _load_current_sync_now_init()._branch_isolation_precondition,
    )
    target = _target(module_name, 31)
    monkeypatch.setattr(module, "get_object_or_404", lambda *args, **kwargs: target)

    response = getattr(module, view_name)().post(
        SimpleNamespace(user=SimpleNamespace(username="operator")), pk=31
    )

    assert response.status_code == 409
    assert "activate a branch or disable branch isolation" in response.content
    assert "sync" not in captured


def _load_real_sync_params():
    spec = importlib.util.spec_from_file_location(
        "_sync_now_contract_sync_params",
        REPO_ROOT / "netbox_proxbox" / "sync_params.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_real_task_history_resolver(monkeypatch):
    _install_action_stubs(
        monkeypatch,
        resolver_name="_resolve_task_history_batch_params",
        resolver_result={"unused": True},
    )
    load_plugin_module(
        "netbox_proxbox.views.sync_now.task_history",
        monkeypatch=monkeypatch,
    )
    return _load_real_sync_params()._resolve_task_history_batch_params


def _load_real_snapshot_resolver(monkeypatch):
    _install_action_stubs(
        monkeypatch,
        resolver_name="_resolve_vm_snapshot_batch_params",
        resolver_result={"unused": True},
    )
    load_plugin_module(
        "netbox_proxbox.views.sync_now.snapshot",
        monkeypatch=monkeypatch,
    )
    return _load_real_sync_params()._resolve_vm_snapshot_batch_params


def test_task_history_action_sends_exact_individual_query_contract(monkeypatch):
    """The registered action must use the backend's exact ``type`` contract."""
    captured = _install_action_stubs(
        monkeypatch,
        resolver_name="_resolve_task_history_batch_params",
        resolver_result={"unused": True},
    )
    module = load_plugin_module(
        "netbox_proxbox.views.sync_now.task_history",
        monkeypatch=monkeypatch,
    )
    real_sync_params = _load_real_sync_params()
    monkeypatch.setattr(
        module,
        "_resolve_task_history_batch_params",
        real_sync_params._resolve_task_history_batch_params,
    )

    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    vm = SimpleNamespace(
        cluster=cluster,
        cluster_id=cluster.pk,
        device=SimpleNamespace(name="pve-a"),
        virtual_machine_type=SimpleNamespace(slug="qemu"),
        proxbox_sync_state=SimpleNamespace(
            proxmox_vm_id=100,
            proxmox_vm_type="qemu",
        ),
        custom_field_data={},
    )
    task_history = SimpleNamespace(
        pk=17,
        virtual_machine=vm,
        node="pve-a",
        vm_type="qemu",
        upid="UPID:pve-a:100",
        get_absolute_url=lambda: "/plugins/proxbox/task-history/17/",
    )
    monkeypatch.setattr(
        module, "get_object_or_404", lambda *args, **kwargs: task_history
    )

    request = SimpleNamespace(user=SimpleNamespace(username="operator"))
    response = module.VMTaskHistorySyncNowView().post(request, pk=17)

    assert response.url == "/plugins/proxbox/task-history/17/"
    assert captured["sync"] == (
        "sync/individual/task-history",
        {
            "node": "pve-a",
            "type": "qemu",
            "vmid": "100",
            "upid": "UPID:pve-a:100",
            "cluster_name": "shared-cluster",
        },
        {
            "netbox_branch_schema_id": "branch-schema",
            "fastapi_endpoint_id": 7,
            "proxmox_endpoint_ids": "71",
        },
    )


def test_task_history_real_resolver_prefers_typed_vm_sync_state_vmid(monkeypatch):
    resolver = _load_real_task_history_resolver(monkeypatch)
    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    vm = SimpleNamespace(
        cluster=cluster,
        cluster_id=cluster.pk,
        device=SimpleNamespace(name="pve-a"),
        proxbox_sync_state=SimpleNamespace(
            proxmox_vm_id=100,
            proxmox_vm_type="qemu",
        ),
        custom_field_data={"proxmox_vm_id": 999},
    )
    task_history = SimpleNamespace(
        pk=17,
        virtual_machine=vm,
        node="pve-a",
        vm_type="qemu",
        upid="UPID:pve-a:100",
    )

    assert resolver(task_history) == {
        "path": "sync/individual/task-history",
        "query_params": {
            "node": "pve-a",
            "type": "qemu",
            "vmid": "100",
            "upid": "UPID:pve-a:100",
            "cluster_name": "shared-cluster",
        },
    }


def test_task_history_real_resolver_refuses_missing_vmid(monkeypatch):
    resolver = _load_real_task_history_resolver(monkeypatch)
    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    task_history = SimpleNamespace(
        pk=17,
        virtual_machine=SimpleNamespace(
            cluster=cluster,
            cluster_id=cluster.pk,
            device=SimpleNamespace(name="pve-a"),
            proxbox_sync_state=SimpleNamespace(proxmox_vm_id=None),
            custom_field_data={},
        ),
        node="pve-a",
        vm_type="qemu",
        upid="UPID:pve-a:100",
    )

    assert resolver(task_history) == {
        "error": "Missing task-history sync context.",
        "status": 422,
    }


@pytest.mark.parametrize(
    ("stored_vm_type", "vm_type_slug", "typed_vm_type", "expected_type"),
    (
        ("unknown", "lxc-container", None, "lxc"),
        ("", "qemu-virtual-machine", None, "qemu"),
        (None, None, " LXC ", "lxc"),
        ("openvz", "qemu-virtual-machine", None, "qemu"),
    ),
)
def test_task_history_real_resolver_derives_supported_type_from_typed_state_or_native(
    monkeypatch,
    stored_vm_type,
    vm_type_slug,
    typed_vm_type,
    expected_type,
):
    resolver = _load_real_task_history_resolver(monkeypatch)
    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    vm = SimpleNamespace(
        cluster=cluster,
        cluster_id=cluster.pk,
        device=SimpleNamespace(name="pve-a"),
        virtual_machine_type=(
            SimpleNamespace(slug=vm_type_slug) if vm_type_slug is not None else None
        ),
        proxbox_sync_state=SimpleNamespace(
            proxmox_vm_id=100,
            proxmox_vm_type=typed_vm_type or "",
        ),
        custom_field_data={},
    )
    task_history = SimpleNamespace(
        pk=17,
        virtual_machine=vm,
        node="pve-a",
        vm_type=stored_vm_type,
        upid="UPID:pve-a:100",
    )

    assert resolver(task_history) == {
        "path": "sync/individual/task-history",
        "query_params": {
            "node": "pve-a",
            "type": expected_type,
            "vmid": "100",
            "upid": "UPID:pve-a:100",
            "cluster_name": "shared-cluster",
        },
    }


def test_task_history_real_resolver_refuses_underivable_type(monkeypatch):
    resolver = _load_real_task_history_resolver(monkeypatch)
    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    vm = SimpleNamespace(
        cluster=cluster,
        cluster_id=cluster.pk,
        device=SimpleNamespace(name="pve-a"),
        virtual_machine_type=SimpleNamespace(slug="legacy-guest"),
        proxbox_sync_state=SimpleNamespace(
            proxmox_vm_id=100,
            proxmox_vm_type="",
        ),
        custom_field_data={},
    )
    task_history = SimpleNamespace(
        pk=17,
        virtual_machine=vm,
        node="pve-a",
        vm_type="legacy-openvz",
        upid="UPID:pve-a:100",
    )

    result = resolver(task_history)

    assert result["status"] == 422
    assert "UPID:pve-a:100" in result["error"]
    assert "legacy-openvz" in result["error"]
    assert "qemu or lxc" in result["error"]


def test_task_history_action_refuses_underivable_type_without_syncing(monkeypatch):
    captured = _install_action_stubs(
        monkeypatch,
        resolver_name="_resolve_task_history_batch_params",
        resolver_result={"unused": True},
    )
    module = load_plugin_module(
        "netbox_proxbox.views.sync_now.task_history",
        monkeypatch=monkeypatch,
    )
    real_sync_params = _load_real_sync_params()
    monkeypatch.setattr(
        module,
        "_resolve_task_history_batch_params",
        real_sync_params._resolve_task_history_batch_params,
    )
    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    task_history = SimpleNamespace(
        pk=17,
        virtual_machine=SimpleNamespace(
            cluster=cluster,
            cluster_id=cluster.pk,
            device=SimpleNamespace(name="pve-a"),
            virtual_machine_type=SimpleNamespace(slug="legacy-guest"),
            proxbox_sync_state=SimpleNamespace(
                proxmox_vm_id=100,
                proxmox_vm_type="",
            ),
            custom_field_data={},
        ),
        node="pve-a",
        vm_type="legacy-openvz",
        upid="UPID:pve-a:100",
        get_absolute_url=lambda: "/plugins/proxbox/task-history/17/",
    )
    monkeypatch.setattr(
        module, "get_object_or_404", lambda *args, **kwargs: task_history
    )

    response = module.VMTaskHistorySyncNowView().post(
        SimpleNamespace(user=SimpleNamespace(username="operator")),
        pk=17,
    )

    assert response.url == "/plugins/proxbox/task-history/17/"
    assert "sync" not in captured
    assert "legacy-openvz" in module._messages_stub.calls[-1][1]


def test_snapshot_action_sends_authoritative_lxc_subtype(monkeypatch):
    captured = _install_action_stubs(
        monkeypatch,
        resolver_name="_resolve_vm_snapshot_batch_params",
        resolver_result={"unused": True},
    )
    module = load_plugin_module(
        "netbox_proxbox.views.sync_now.snapshot",
        monkeypatch=monkeypatch,
    )
    monkeypatch.setattr(
        module,
        "_resolve_vm_snapshot_batch_params",
        _load_real_sync_params()._resolve_vm_snapshot_batch_params,
    )

    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    snapshot = SimpleNamespace(
        pk=17,
        virtual_machine=SimpleNamespace(
            cluster=cluster,
            cluster_id=cluster.pk,
            custom_field_data={},
        ),
        proxmox_storage=SimpleNamespace(name="local-lvm"),
        node="pve-a",
        subtype="lxc",
        vmid=100,
        name="before-upgrade",
        get_absolute_url=lambda: "/plugins/proxbox/snapshot/17/",
    )
    monkeypatch.setattr(module, "get_object_or_404", lambda *args, **kwargs: snapshot)

    response = module.VMSnapshotSyncNowView().post(
        SimpleNamespace(user=SimpleNamespace(username="operator")),
        pk=17,
    )

    assert response.url == "/plugins/proxbox/snapshot/17/"
    assert captured["sync"] == (
        "sync/individual/snapshot",
        {
            "cluster_name": "shared-cluster",
            "node": "pve-a",
            "type": "lxc",
            "vmid": "100",
            "snapshot_name": "before-upgrade",
        },
        {
            "netbox_branch_schema_id": "branch-schema",
            "fastapi_endpoint_id": 7,
            "proxmox_endpoint_ids": "71",
        },
    )


@pytest.mark.parametrize(
    ("typed_vm_type", "native_vm_type_slug", "expected_type"),
    (
        ("lxc", "qemu-virtual-machine", "lxc"),
        ("", "lxc-container", "lxc"),
    ),
)
def test_snapshot_real_resolver_falls_back_to_typed_then_native_vm_type(
    monkeypatch,
    typed_vm_type,
    native_vm_type_slug,
    expected_type,
):
    resolver = _load_real_snapshot_resolver(monkeypatch)
    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    snapshot = SimpleNamespace(
        pk=17,
        virtual_machine=SimpleNamespace(
            cluster=cluster,
            cluster_id=cluster.pk,
            virtual_machine_type=SimpleNamespace(slug=native_vm_type_slug),
            proxbox_sync_state=SimpleNamespace(proxmox_vm_type=typed_vm_type),
            custom_field_data={},
        ),
        node="pve-a",
        subtype="unknown",
        vmid=100,
        name="before-upgrade",
    )

    assert resolver(snapshot)["query_params"]["type"] == expected_type


@pytest.mark.parametrize("subtype", (None, "openvz"))
def test_snapshot_real_resolver_refuses_unknown_type_without_vm_fallback(
    monkeypatch,
    subtype,
):
    resolver = _load_real_snapshot_resolver(monkeypatch)
    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    snapshot = SimpleNamespace(
        pk=17,
        virtual_machine=SimpleNamespace(
            cluster=cluster,
            cluster_id=cluster.pk,
            proxbox_sync_state=SimpleNamespace(proxmox_vm_type=""),
            custom_field_data={},
        ),
        node="pve-a",
        subtype=subtype,
        vmid=100,
        name="before-upgrade",
    )

    assert resolver(snapshot) == {
        "error": "Missing snapshot sync context.",
        "status": 422,
    }


class _TrackingQuerySet:
    def __init__(self, rows):
        self.rows = list(rows)

    def select_related(self, *args):
        return self

    def filter(self, **kwargs):
        rows = self.rows
        if "netbox_cluster_id" in kwargs:
            rows = [
                row
                for row in rows
                if row.netbox_cluster_id == kwargs["netbox_cluster_id"]
            ]
        if "netbox_cluster" in kwargs:
            rows = [
                row for row in rows if row.netbox_cluster is kwargs["netbox_cluster"]
            ]
        return _TrackingQuerySet(rows)

    def first(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


def _tracking_row(*, pk, cluster, endpoint):
    return SimpleNamespace(
        pk=pk,
        name=cluster.name,
        netbox_cluster=cluster,
        netbox_cluster_id=cluster.pk,
        endpoint=endpoint,
    )


def _scope_target(action_name, cluster, endpoint):
    vm = SimpleNamespace(cluster=cluster, cluster_id=cluster.pk)
    storage = SimpleNamespace(cluster=cluster, cluster_id=cluster.pk)
    tracking = _tracking_row(pk=101, cluster=cluster, endpoint=endpoint)
    if action_name == "cluster":
        return tracking
    if action_name == "node":
        return SimpleNamespace(
            endpoint=endpoint,
            proxmox_cluster=tracking,
            netbox_device=None,
        )
    if action_name == "storage":
        return storage
    if action_name == "backup":
        return SimpleNamespace(proxmox_storage=storage, virtual_machine=vm)
    if action_name == "snapshot":
        return SimpleNamespace(virtual_machine=vm, proxmox_storage=storage)
    return SimpleNamespace(virtual_machine=vm)


def _load_endpoint_scope(monkeypatch, *, backend_ids):
    context = SimpleNamespace(
        endpoint_id=7,
        http_url="https://proxbox.local:8800",
        headers={"X-Proxbox-API-Key": "test-key"},
        verify_ssl=True,
    )
    backend_context = types.ModuleType("netbox_proxbox.services.backend_context")
    backend_context.get_fastapi_request_context = lambda: context
    monkeypatch.setitem(
        sys.modules,
        "netbox_proxbox.services.backend_context",
        backend_context,
    )

    captured = {"resolved": []}
    backend_sync = types.ModuleType("netbox_proxbox.views.backend_sync")

    def resolve_backend_endpoint_id(endpoint, **kwargs):
        captured["resolved"].append((endpoint, kwargs))
        return backend_ids[endpoint.pk], None

    backend_sync.resolve_backend_endpoint_id = resolve_backend_endpoint_id
    monkeypatch.setitem(
        sys.modules,
        "netbox_proxbox.views.backend_sync",
        backend_sync,
    )

    module = load_plugin_module(
        "netbox_proxbox.views.sync_now.endpoint_scope",
        monkeypatch=monkeypatch,
    )
    return module, captured


@pytest.mark.parametrize(
    "action_name",
    ("cluster", "node", "storage", "backup", "snapshot", "task_history"),
)
def test_direct_action_scope_uses_linked_cluster_not_duplicate_name(
    monkeypatch, action_name
):
    """A same-named cluster on another estate must never enter the scope."""
    module, captured = _load_endpoint_scope(monkeypatch, backend_ids={1: 101, 2: 202})
    cluster_a = SimpleNamespace(pk=41, name="shared-cluster")
    cluster_b = SimpleNamespace(pk=42, name="shared-cluster")
    endpoint_a = SimpleNamespace(pk=1, name="pve-a", enabled=True)
    endpoint_b = SimpleNamespace(pk=2, name="pve-b", enabled=True)
    module.ProxmoxCluster.objects = _TrackingQuerySet(
        [
            _tracking_row(pk=1, cluster=cluster_a, endpoint=endpoint_a),
            _tracking_row(pk=2, cluster=cluster_b, endpoint=endpoint_b),
        ]
    )

    scope, cluster_name, error = module.resolve_target_proxmox_endpoint_scope(
        _scope_target(action_name, cluster_a, endpoint_a),
        prefer_storage=action_name == "backup",
    )

    assert error is None
    assert cluster_name == "shared-cluster"
    assert scope == {
        "fastapi_endpoint_id": 7,
        "proxmox_endpoint_ids": "101",
    }
    assert [endpoint.pk for endpoint, _ in captured["resolved"]] == [1]


@pytest.mark.parametrize(
    "action_name",
    ("cluster", "node", "storage", "backup", "snapshot", "task_history"),
)
def test_direct_action_scope_refuses_disabled_owner_without_sync(
    monkeypatch, action_name
):
    """A disabled owner stays unusable even if the backend still holds it."""
    module, captured = _load_endpoint_scope(monkeypatch, backend_ids={1: 101, 2: 202})
    cluster_a = SimpleNamespace(pk=41, name="shared-cluster")
    cluster_b = SimpleNamespace(pk=42, name="shared-cluster")
    endpoint_a = SimpleNamespace(pk=1, name="pve-a", enabled=False)
    endpoint_b = SimpleNamespace(pk=2, name="pve-b", enabled=True)
    module.ProxmoxCluster.objects = _TrackingQuerySet(
        [
            _tracking_row(pk=1, cluster=cluster_a, endpoint=endpoint_a),
            _tracking_row(pk=2, cluster=cluster_b, endpoint=endpoint_b),
        ]
    )

    scope, cluster_name, error = module.resolve_target_proxmox_endpoint_scope(
        _scope_target(action_name, cluster_a, endpoint_a),
        prefer_storage=action_name == "backup",
    )

    assert scope is None
    assert cluster_name is None
    assert "disabled" in str(error).lower()
    assert captured["resolved"] == []


@pytest.mark.parametrize(
    "action_name",
    ("cluster", "node", "storage", "backup", "snapshot", "task_history"),
)
def test_direct_action_scope_refuses_ambiguous_enabled_owners(monkeypatch, action_name):
    module, captured = _load_endpoint_scope(monkeypatch, backend_ids={1: 101, 2: 202})
    cluster = SimpleNamespace(pk=41, name="shared-cluster")
    endpoint_a = SimpleNamespace(pk=1, name="pve-a", enabled=True)
    endpoint_b = SimpleNamespace(pk=2, name="pve-b", enabled=True)
    module.ProxmoxCluster.objects = _TrackingQuerySet(
        [
            _tracking_row(pk=1, cluster=cluster, endpoint=endpoint_a),
            _tracking_row(pk=2, cluster=cluster, endpoint=endpoint_b),
        ]
    )

    scope, cluster_name, error = module.resolve_target_proxmox_endpoint_scope(
        _scope_target(action_name, cluster, endpoint_a),
        prefer_storage=action_name == "backup",
    )

    assert scope is None
    assert cluster_name is None
    assert "more than one enabled" in str(error).lower()
    assert captured["resolved"] == []


@pytest.mark.parametrize(
    "action_name", ("storage", "backup", "snapshot", "task_history")
)
def test_direct_action_scope_refuses_missing_tracking(monkeypatch, action_name):
    module, captured = _load_endpoint_scope(monkeypatch, backend_ids={})
    cluster = SimpleNamespace(pk=41, name="untracked-cluster")
    module.ProxmoxCluster.objects = _TrackingQuerySet([])

    endpoint = SimpleNamespace(pk=1, name="pve-a", enabled=True)
    scope, cluster_name, error = module.resolve_target_proxmox_endpoint_scope(
        _scope_target(action_name, cluster, endpoint),
        prefer_storage=action_name == "backup",
    )

    assert scope is None
    assert cluster_name is None
    assert "not linked" in str(error).lower()
    assert captured["resolved"] == []


def _load_current_sync_now_init():
    """Load the real shared response helpers against the current test stubs."""
    spec = importlib.util.spec_from_file_location(
        "_sync_now_response_under_test",
        REPO_ROOT / "netbox_proxbox" / "views" / "sync_now" / "__init__.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_sync_now_init(monkeypatch):
    _install_action_stubs(
        monkeypatch,
        resolver_name="_resolve_vm_backup_batch_params",
        resolver_result={"error": "unused"},
    )
    load_plugin_module(
        "netbox_proxbox.views.sync_now.backup",
        monkeypatch=monkeypatch,
    )
    return _load_current_sync_now_init()


def test_shared_response_handler_treats_http_200_error_payload_as_failure(monkeypatch):
    module = _load_sync_now_init(monkeypatch)
    response = module._handle_sync_response(
        SimpleNamespace(),
        {"error": "No Proxmox session matches this object."},
        200,
        [],
        "Backup 'backup/vol-100'",
        "/plugins/proxbox/backup/17/",
    )

    assert response.url == "/plugins/proxbox/backup/17/"
    assert module.messages.calls == [
        (
            "error",
            "Failed to sync backup 'backup/vol-100': "
            "No Proxmox session matches this object.",
        )
    ]


def test_shared_branch_precondition_returns_actionable_503_style_error(monkeypatch):
    """The shared guard translates refusal without touching backend transport."""
    module = _load_sync_now_init(monkeypatch)
    lifecycle = sys.modules["netbox_proxbox.services.branch_lifecycle"]

    def refuse():
        raise lifecycle.BranchingUnavailableError(
            "Proxbox sync refused: branching_enabled=True requires netbox-branching."
        )

    lifecycle.require_branch_isolation_or_raise = refuse
    schema_id, response = module._branch_isolation_precondition(
        SimpleNamespace(),
        "Cluster 'pve'",
        "/plugins/proxbox/clusters/1/",
    )

    assert schema_id is None
    assert response.url == "/plugins/proxbox/clusters/1/"
    assert module.messages.calls == [
        (
            "error",
            "Failed to sync cluster 'pve': Proxbox sync refused: "
            "branching_enabled=True requires netbox-branching.",
        )
    ]


def test_shared_branch_precondition_returns_409_without_active_ready_branch(
    monkeypatch,
):
    """Enabled isolation requires an active READY schema for request writes."""
    module = _load_sync_now_init(monkeypatch)
    lifecycle = sys.modules["netbox_proxbox.services.branch_lifecycle"]

    def require_active(decision):
        del decision
        raise lifecycle.ActiveBranchRequiredError(
            "Proxbox sync refused: branch isolation is enabled, but this request "
            "has no active READY branch schema; activate a branch or disable "
            "branch isolation."
        )

    lifecycle.require_active_branch_schema_id = require_active
    schema_id, response = module._branch_isolation_precondition(
        SimpleNamespace(),
        "Cluster 'pve'",
        "/plugins/proxbox/clusters/1/",
    )

    assert schema_id is None
    assert response.status_code == 409
    assert "activate a branch or disable branch isolation" in response.content
