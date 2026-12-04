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

CORE_MODEL_LABELS = frozenset(
    {
        "core.job",
        "dcim.device",
        "dcim.devicerole",
        "dcim.devicetype",
        "dcim.interface",
        "dcim.manufacturer",
        "dcim.site",
        "ipam.ipaddress",
        "ipam.vlan",
        "virtualization.cluster",
        "virtualization.clustergroup",
        "virtualization.clustertype",
        "virtualization.virtualdisk",
        "virtualization.virtualmachine",
        "virtualization.vminterface",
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

# (file, extension, hook) -> (exact models expression, required gate expressions).
EXPECTED_CORE_TEMPLATE_HOOKS = {
    ("template_content.py", "ProxboxJobTemplateExtension", "alerts"): (
        "['core.job']",
        ("is_proxbox_sync_job(obj)",),
    ),
    ("template_content.py", "ProxboxJobTemplateExtension", "buttons"): (
        "['core.job']",
        ("is_proxbox_sync_job(obj)",),
    ),
    ("template_content.py", "ProxboxJobTemplateExtension", "left_page"): (
        "['core.job']",
        ("is_proxbox_sync_job(obj)", "if context is None"),
    ),
    ("template_content.py", "ProxboxVirtualMachineTemplateExtension", "left_page"): (
        "['virtualization.virtualmachine']",
        ("_vm_card_rows", "if not rows"),
    ),
    ("template_content.py", "ProxboxVirtualMachineTemplateExtension", "buttons"): (
        "['virtualization.virtualmachine']",
        (
            "_intent_can_be_set(obj)",
            "is_proxbox_virtual_machine(obj)",
            "resolve_vm_endpoint_context(obj)",
        ),
    ),
    ("template_content.py", "ProxboxVirtualMachineTemplateExtension", "right_page"): (
        "['virtualization.virtualmachine']",
        ("restrict(user, 'view')", "if intent is None", "if not rows"),
    ),
    ("template_content.py", "ProxboxSyncStateTemplateExtension", "left_page"): (
        "list(_SYNC_STATE_CARD_FIELD_SPECS)",
        ("if sync_state is None", "if not rows"),
    ),
    ("template_content.py", "ProxmoxClusterTemplateExtension", "buttons"): (
        "['virtualization.cluster']",
        ("permission_enqueue_proxbox_sync()", "self.tracking_attr"),
    ),
    ("template_content.py", "ProxmoxClusterTemplateExtension", "left_page"): (
        "['virtualization.cluster']",
        ("filter(netbox_cluster_id=self.context['object'].pk)", "if endpoint is None"),
    ),
    ("template_content.py", "ProxmoxNodeTemplateExtension", "buttons"): (
        "['dcim.device']",
        ("permission_enqueue_proxbox_sync()", "self.tracking_attr"),
    ),
    (
        "template_content.py",
        "ProxboxIPAddressServicesTemplateExtension",
        "right_page",
    ): (
        "['ipam.ipaddress']",
        ("filter(ipaddresses=ip_address)", "if not services"),
    ),
}


class _Switches:
    """Recorded evidence lookups standing in for the plugin model queries."""

    def __init__(self) -> None:
        self.branch: dict[int, list[object]] = {}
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

    def branch_evidence(
        self, branch_id: int, branch_schema_id: str
    ) -> tuple[object, ...]:
        return self._checks(
            "branch",
            branch_id,
            self.branch,
        )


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
    module._branch_evidence = switches.branch_evidence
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


@pytest.mark.parametrize("position", [0, 1])
def test_each_branch_evidence_source_marks_it_related(scope, position) -> None:
    outcomes = [False, False]
    outcomes[position] = True
    scope.switches.branch[7] = outcomes

    branch = SimpleNamespace(pk=7, schema_id="schema-7")

    assert scope.module.is_proxbox_branch(branch) is True


def test_branch_without_evidence_or_identity_is_unrelated(scope) -> None:
    scope.switches.branch[7] = [False, False]

    assert (
        scope.module.is_proxbox_branch(SimpleNamespace(pk=7, schema_id="schema-7"))
        is False
    )
    assert scope.module.is_proxbox_branch(SimpleNamespace(pk=7, schema_id="")) is False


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


def _registration_model(call: ast.Call) -> str | None:
    name = getattr(call.func, "id", getattr(call.func, "attr", ""))
    if name != "register_model_view" or not call.args:
        return None
    target = call.args[0]
    if isinstance(target, ast.Constant) and isinstance(target.value, str):
        return target.value.rsplit(".", 1)[-1].title().replace("_", "")
    return getattr(target, "id", getattr(target, "attr", None))


def _view_tab(
    node: ast.ClassDef,
    classes: dict[str, ast.ClassDef],
    seen: frozenset[str] = frozenset(),
) -> ast.Call | None:
    if node.name in seen:
        return None
    for statement in node.body:
        targets = statement.targets if isinstance(statement, ast.Assign) else ()
        if isinstance(statement, ast.AnnAssign):
            targets = (statement.target,)
        value = getattr(statement, "value", None)
        if any(getattr(target, "id", "") == "tab" for target in targets) and isinstance(
            value, ast.Call
        ):
            return value
    for base in node.bases:
        base_node = classes.get(getattr(base, "id", getattr(base, "attr", "")))
        if base_node is not None:
            tab = _view_tab(base_node, classes, seen | {node.name})
            if tab is not None:
                return tab
    return None


def _call_form_registrations(tree: ast.Module) -> dict[str, str]:
    registrations: dict[str, str] = {}
    for statement in tree.body:
        if not isinstance(statement, ast.Expr) or not isinstance(
            statement.value, ast.Call
        ):
            continue
        outer = statement.value
        if not isinstance(outer.func, ast.Call):
            continue
        model = _registration_model(outer.func)
        if (
            model is None
            or len(outer.args) != 1
            or not isinstance(outer.args[0], ast.Name)
        ):
            continue
        registrations[outer.args[0].id] = model
    return registrations


def _class_registration_model(
    node: ast.ClassDef, call_forms: dict[str, str]
) -> str | None:
    models = []
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call):
            model = _registration_model(decorator)
            if model is not None:
                models.append(model)
    if node.name in call_forms:
        models.append(call_forms[node.name])
    if len(set(models)) > 1:
        raise AssertionError(f"ambiguous register_model_view forms for {node.name}")
    return models[0] if models else None


def _assert_registration_forms_are_known(tree: ast.Module) -> None:
    recognized: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            recognized.update(
                id(decorator)
                for decorator in node.decorator_list
                if isinstance(decorator, ast.Call)
                and _registration_model(decorator) is not None
            )
    for statement in tree.body:
        if (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Call)
            and isinstance(statement.value.func, ast.Call)
            and _registration_model(statement.value.func) is not None
        ):
            recognized.add(id(statement.value.func))
    unknown = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and _registration_model(node) is not None
        and id(node) not in recognized
    ]
    if unknown:
        raise AssertionError(
            "unrecognized register_model_view form: "
            + ", ".join(ast.unparse(node) for node in unknown)
        )


def _registered_core_tabs() -> dict[tuple[str, str], tuple[str, str, str | None]]:
    found: dict[tuple[str, str], tuple[str, str, str | None]] = {}
    for path in sorted(PACKAGE_PATH.rglob("*.py")):
        relative = path.relative_to(PACKAGE_PATH)
        if relative.parts[0] in {"migrations", "tests"}:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        _assert_registration_forms_are_known(tree)
        classes = {
            node.name: node for node in tree.body if isinstance(node, ast.ClassDef)
        }
        call_forms = _call_form_registrations(tree)
        for node in classes.values():
            model = _class_registration_model(node, call_forms)
            if model not in CORE_MODELS:
                continue
            tab = _view_tab(node, classes)
            if tab is None:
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


def _class_assignment(node: ast.ClassDef, name: str) -> ast.expr | None:
    for statement in node.body:
        if isinstance(statement, ast.Assign) and any(
            getattr(target, "id", "") == name for target in statement.targets
        ):
            return statement.value
    return None


def _extension_models(expression: ast.expr) -> set[str]:
    if isinstance(expression, (ast.List, ast.Tuple)):
        return {
            element.value
            for element in expression.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        }
    if (
        isinstance(expression, ast.Call)
        and isinstance(expression.func, ast.Name)
        and expression.func.id == "list"
        and len(expression.args) == 1
        and isinstance(expression.args[0], ast.Name)
        and expression.args[0].id == "_SYNC_STATE_CARD_FIELD_SPECS"
    ):
        return set(CORE_MODEL_LABELS) - {
            "core.job",
            "virtualization.virtualmachine",
        }
    raise AssertionError(
        f"unrecognized template-extension models: {ast.unparse(expression)}"
    )


def _inherited_hook(
    node: ast.ClassDef,
    hook: str,
    classes: dict[str, ast.ClassDef],
) -> ast.FunctionDef | None:
    for statement in node.body:
        if isinstance(statement, ast.FunctionDef) and statement.name == hook:
            return statement
    for base in node.bases:
        base_node = classes.get(getattr(base, "id", getattr(base, "attr", "")))
        if base_node is not None:
            inherited = _inherited_hook(base_node, hook, classes)
            if inherited is not None:
                return inherited
    return None


def _registered_core_template_hooks() -> dict[
    tuple[str, str, str], tuple[str, tuple[str, ...]]
]:
    path = PACKAGE_PATH / "template_content.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    found: dict[tuple[str, str, str], tuple[str, tuple[str, ...]]] = {}
    for node in classes.values():
        models_expression = _class_assignment(node, "models")
        if models_expression is None:
            continue
        if not (_extension_models(models_expression) & CORE_MODEL_LABELS):
            continue
        for hook in ("alerts", "buttons", "left_page", "right_page"):
            method = _inherited_hook(node, hook, classes)
            if method is None:
                continue
            source = ast.unparse(method)
            expected = EXPECTED_CORE_TEMPLATE_HOOKS.get(
                ("template_content.py", node.name, hook)
            )
            markers = () if expected is None else expected[1]
            found[("template_content.py", node.name, hook)] = (
                ast.unparse(models_expression),
                tuple(marker for marker in markers if marker in source),
            )
    return found


def test_scan_finds_the_core_model_tabs():
    """The scanner must see the tabs, or the matrix below proves nothing."""
    found = _registered_core_tabs()

    assert set(found) == set(EXPECTED_CORE_TABS)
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


def test_every_core_template_extension_hook_has_its_exact_scope_gate() -> None:
    assert _registered_core_template_hooks() == EXPECTED_CORE_TEMPLATE_HOOKS


def test_cluster_bulk_delete_is_scoped_and_replaces_no_stock_action() -> None:
    """The only change to the core cluster tab is one appended, scoped action."""
    source = (PACKAGE_PATH / "views/cluster.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    action = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ProxboxClusterBulkDelete"
    )
    render = next(
        node
        for node in action.body
        if isinstance(node, ast.FunctionDef) and node.name == "render"
    )

    assert "is_proxbox_cluster_id(_request_cluster_id(context))" in ast.unparse(render)
    assert (
        "ClusterVirtualMachinesView.actions = (*actions, ProxboxClusterBulkDelete)"
        in source
    )
    assert "DeleteObject" not in source
