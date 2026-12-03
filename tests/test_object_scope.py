"""Scope rule for Proxbox surfaces on core NetBox objects.

Two contracts are pinned here.

* ``netbox_proxbox/object_scope.py`` decides whether a core cluster or virtual
  machine is related to Proxbox. Each evidence branch, the fail-closed path,
  and the per-instance cache are exercised against the production module,
  loaded by path with its model lookups replaced by recorded switches.
* Every tab the plugin registers on a core NetBox model carries a ``visible``
  condition. The expected set is a fixed matrix transcribed from the views, so
  a new tab on a core model fails this suite until it is added here with its
  condition. NetBox renders a registered tab on every object of the model, so
  a tab without a condition also appears on objects another source owns.
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

PACKAGE_PATH = Path(__file__).resolve().parents[1] / "netbox_proxbox"
MODULE_PATH = PACKAGE_PATH / "object_scope.py"

# Core NetBox models the plugin registers views on. A view registered on any
# of them with a ``ViewTab`` must appear in ``EXPECTED_CORE_TABS``.
CORE_MODELS = frozenset(
    {
        "Cluster",
        "ClusterGroup",
        "ClusterType",
        "Device",
        "DeviceRole",
        "Interface",
        "IPAddress",
        "Job",
        "Prefix",
        "Site",
        "VirtualDisk",
        "VirtualMachine",
        "VLAN",
        "VMInterface",
    }
)

VM_ROWS = "virtual_machine_tab_visible(lambda obj: {model}.objects.filter(virtual_machine=obj))"

# (view file, view class) -> (core model, tab label, exact ``visible`` source).
EXPECTED_CORE_TABS = {
    ("views/cluster.py", "ClusterStoragesTabView"): (
        "Cluster",
        "Storages",
        "cluster_tab_visible",
    ),
    ("views/cluster.py", "ClusterSummaryTabView"): (
        "Cluster",
        "Proxmox Summary",
        "cluster_tab_visible",
    ),
    ("views/replication.py", "ReplicationTabView"): (
        "VirtualMachine",
        "Replications",
        VM_ROWS.format(model="Replication"),
    ),
    ("views/vm_backup.py", "VMBackupTabView"): (
        "VirtualMachine",
        "Backups",
        VM_ROWS.format(model="VMBackup"),
    ),
    ("views/vm_cloudinit.py", "ProxmoxVMCloudInitTabView"): (
        "VirtualMachine",
        "Cloud-init",
        VM_ROWS.format(model="ProxmoxVMCloudInit"),
    ),
    ("views/vm_config.py", "ProxmoxVMConfigTabView"): (
        "VirtualMachine",
        "Proxmox Config",
        "virtual_machine_tab_visible()",
    ),
    ("views/vm_console.py", "ProxboxVMConsoleTabView"): (
        "VirtualMachine",
        "Console",
        "virtual_machine_tab_visible()",
    ),
    ("views/vm_ha.py", "ProxmoxVMHATabView"): (
        "VirtualMachine",
        "HA",
        "virtual_machine_tab_visible()",
    ),
    ("views/vm_snapshot.py", "VMSnapshotTabView"): (
        "VirtualMachine",
        "Snapshots",
        VM_ROWS.format(model="VMSnapshot"),
    ),
    ("views/vm_task_history.py", "VMTaskHistoryTabView"): (
        "VirtualMachine",
        "Task History",
        VM_ROWS.format(model="VMTaskHistory"),
    ),
}


class _Switches:
    """Recorded evidence lookups standing in for the plugin model queries."""

    def __init__(self) -> None:
        self.cluster: dict[int, list[object]] = {}
        self.virtual_machine: dict[int, list[object]] = {}
        self.calls: list[tuple[str, int]] = []

    def _checks(self, kind: str, key: int, table: dict[int, list[object]]):
        self.calls.append((kind, key))

        def make(outcome: object):
            def check() -> bool:
                if isinstance(outcome, Exception):
                    raise outcome
                return bool(outcome)

            return check

        return tuple(make(outcome) for outcome in table.get(key, [False]))

    def cluster_evidence(self, cluster_id: int):
        return self._checks("cluster", cluster_id, self.cluster)

    def virtual_machine_evidence(self, vm_id: int):
        return self._checks("vm", vm_id, self.virtual_machine)


@pytest.fixture
def scope():
    """Load the production module with its model lookups replaced."""
    spec = importlib.util.spec_from_file_location(
        "object_scope_under_test", MODULE_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    switches = _Switches()
    module._cluster_evidence = switches.cluster_evidence
    module._virtual_machine_evidence = switches.virtual_machine_evidence
    return SimpleNamespace(module=module, switches=switches)


def _vm(pk: object, cluster_id: object = None) -> SimpleNamespace:
    return SimpleNamespace(pk=pk, cluster_id=cluster_id)


@pytest.mark.parametrize("position", [0, 1, 2, 3])
def test_each_cluster_evidence_source_marks_the_cluster_related(scope, position):
    outcomes = [False, False, False, False]
    outcomes[position] = True
    scope.switches.cluster[7] = outcomes

    assert scope.module.is_proxbox_cluster(SimpleNamespace(pk=7)) is True


def test_cluster_without_evidence_is_unrelated(scope):
    scope.switches.cluster[7] = [False, False, False, False]

    assert scope.module.is_proxbox_cluster(SimpleNamespace(pk=7)) is False
    assert scope.module.cluster_tab_visible(SimpleNamespace(pk=7)) is False


@pytest.mark.parametrize("pk", [None, 0, -3, "", "abc", True, object()])
def test_unsaved_or_malformed_cluster_identity_is_unrelated(scope, pk):
    assert scope.module.is_proxbox_cluster_id(pk) is False
    assert scope.switches.calls == []


def test_missing_cluster_object_is_unrelated(scope):
    assert scope.module.is_proxbox_cluster(None) is False
    assert scope.module.is_proxbox_virtual_machine(None) is False


def test_unreadable_cluster_lookup_fails_closed(scope):
    scope.switches.cluster[7] = [RuntimeError("database unavailable")] * 4

    assert scope.module.is_proxbox_cluster(SimpleNamespace(pk=7)) is False


def test_unreadable_lookup_does_not_mask_later_evidence(scope):
    scope.switches.cluster[7] = [RuntimeError("one relation unreadable"), True]

    assert scope.module.is_proxbox_cluster(SimpleNamespace(pk=7)) is True


def test_evidence_builder_failure_fails_closed(scope):
    def broken(_identity: int):
        raise ImportError("models are not importable")

    scope.module._cluster_evidence = broken
    scope.module._virtual_machine_evidence = broken

    assert scope.module.is_proxbox_cluster(SimpleNamespace(pk=7)) is False
    assert scope.module.is_proxbox_virtual_machine(_vm(9, cluster_id=7)) is False


@pytest.mark.parametrize("position", [0, 1, 2])
def test_each_virtual_machine_evidence_source_marks_it_related(scope, position):
    outcomes = [False, False, False]
    outcomes[position] = True
    scope.switches.virtual_machine[9] = outcomes

    assert scope.module.is_proxbox_virtual_machine(_vm(9)) is True
    # Direct evidence answers the question without consulting the cluster.
    assert ("cluster", 4) not in scope.switches.calls


def test_virtual_machine_in_a_proxbox_cluster_is_related(scope):
    scope.switches.cluster[4] = [True]

    assert scope.module.is_proxbox_virtual_machine(_vm(9, cluster_id=4)) is True


def test_virtual_machine_in_a_foreign_cluster_is_unrelated(scope):
    """The reported case: a guest of a cluster another source imported."""
    scope.switches.cluster[4] = [False, False, False, False]

    assert scope.module.is_proxbox_virtual_machine(_vm(9, cluster_id=4)) is False


def test_virtual_machine_without_cluster_or_evidence_is_unrelated(scope):
    assert scope.module.is_proxbox_virtual_machine(_vm(9)) is False


def test_answer_is_computed_once_per_instance(scope):
    """NetBox asks every registered tab about the same instance on one page."""
    scope.switches.virtual_machine[9] = [True]
    vm = _vm(9)

    assert [scope.module.is_proxbox_virtual_machine(vm) for _ in range(5)] == [True] * 5
    assert scope.switches.calls == [("vm", 9)]

    scope.switches.cluster[7] = [False]
    cluster = SimpleNamespace(pk=7)
    assert [scope.module.is_proxbox_cluster(cluster) for _ in range(5)] == [False] * 5
    assert scope.switches.calls == [("vm", 9), ("cluster", 7)]


def test_a_different_instance_is_evaluated_again(scope):
    scope.switches.virtual_machine[9] = [False]
    assert scope.module.is_proxbox_virtual_machine(_vm(9)) is False

    scope.switches.virtual_machine[9] = [True]
    assert scope.module.is_proxbox_virtual_machine(_vm(9)) is True


class _Rows:
    def __init__(self, outcome: object) -> None:
        self.outcome = outcome

    def exists(self) -> bool:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return bool(self.outcome)


@pytest.mark.parametrize(
    ("related", "child_rows", "expected"),
    [
        (True, None, True),
        (False, None, False),
        (False, False, False),
        (False, True, True),
        (False, RuntimeError("unreadable"), False),
        (True, RuntimeError("never consulted"), True),
    ],
)
def test_virtual_machine_tab_visibility(scope, related, child_rows, expected):
    """A row-listing tab also stays visible while its own rows exist."""
    scope.switches.virtual_machine[9] = [related]
    factory = scope.module.virtual_machine_tab_visible
    visible = factory() if child_rows is None else factory(lambda vm: _Rows(child_rows))

    assert visible(_vm(9)) is expected


def _decorator_model(decorator: ast.expr) -> str | None:
    if not isinstance(decorator, ast.Call):
        return None
    name = getattr(decorator.func, "id", getattr(decorator.func, "attr", ""))
    if name != "register_model_view" or not decorator.args:
        return None
    target = decorator.args[0]
    return getattr(target, "id", getattr(target, "attr", None))


def _view_tab(node: ast.ClassDef) -> ast.Call | None:
    for statement in node.body:
        if (
            isinstance(statement, ast.Assign)
            and any(getattr(target, "id", "") == "tab" for target in statement.targets)
            and isinstance(statement.value, ast.Call)
        ):
            return statement.value
    return None


def _registered_core_tabs() -> dict[tuple[str, str], tuple[str, str, str | None]]:
    found: dict[tuple[str, str], tuple[str, str, str | None]] = {}
    for path in sorted(PACKAGE_PATH.rglob("*.py")):
        relative = path.relative_to(PACKAGE_PATH)
        if relative.parts[0] in {"migrations", "tests"}:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            tab = _view_tab(node)
            if tab is None:
                continue
            for decorator in node.decorator_list:
                model = _decorator_model(decorator)
                if model not in CORE_MODELS:
                    continue
                keywords = {keyword.arg: keyword.value for keyword in tab.keywords}
                label = ast.literal_eval(keywords["label"])
                visible = keywords.get("visible")
                found[(relative.as_posix(), node.name)] = (
                    model,
                    label,
                    None if visible is None else ast.unparse(visible),
                )
    return found


def test_scan_finds_the_core_model_tabs():
    """The scanner must see the tabs, or the matrix below proves nothing."""
    found = _registered_core_tabs()

    assert len(found) == 10
    assert {model for model, _label, _visible in found.values()} == {
        "Cluster",
        "VirtualMachine",
    }


def test_every_core_model_tab_carries_its_scope_condition():
    assert _registered_core_tabs() == EXPECTED_CORE_TABS


def test_views_import_the_scope_helper_they_use():
    """A ``visible`` expression must resolve to the shared scope module."""
    for relative, _view in EXPECTED_CORE_TABS:
        source = (PACKAGE_PATH / relative).read_text(encoding="utf-8")
        assert "from netbox_proxbox.object_scope import" in source, relative
