"""UI contracts for editable intent values and safe detail rendering."""

from __future__ import annotations

import ast
import html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "netbox_proxbox"
FORM = ROOT / "forms" / "vm_intent.py"
CARD = ROOT / "templates" / "netbox_proxbox" / "inc" / "vm_proxmox_intent_card.html"


def test_apply_managed_stamps_are_not_in_the_operator_form():
    module = ast.parse(FORM.read_text(encoding="utf-8"))
    form_class = next(
        node
        for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "ProxmoxVMIntentForm"
    )
    meta = next(
        node
        for node in form_class.body
        if isinstance(node, ast.ClassDef) and node.name == "Meta"
    )
    fields_assignment = next(
        node
        for node in meta.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "fields"
            for target in node.targets
        )
    )
    fields = set(ast.literal_eval(fields_assignment.value))

    assert "intent_state" not in fields
    assert "last_apply_run_id" not in fields
    assert {
        "target_node",
        "target_storage",
        "iso",
        "template_vmid",
        "swap",
        "rootfs",
        "ostemplate",
        "cloud_init_user",
        "cloud_init_ssh_keys",
        "cloud_init_user_data",
        "cloud_init_network",
    } <= fields


def test_user_data_is_rendered_through_django_autoescape_not_safe_markup():
    source = CARD.read_text(encoding="utf-8")
    payload = '<script>alert("intent-xss")</script>'

    assert "{{ intent.cloud_init_user_data }}" in source
    assert "intent.cloud_init_user_data|safe" not in source
    assert "mark_safe" not in source
    assert html.escape(payload) == (
        "&lt;script&gt;alert(&quot;intent-xss&quot;)&lt;/script&gt;"
    )


def _template_content_module() -> ast.Module:
    path = (
        Path(__file__).resolve().parents[1] / "netbox_proxbox" / "template_content.py"
    )
    return ast.parse(path.read_text(encoding="utf-8"))


def _template_content_function(name: str) -> ast.FunctionDef:
    return next(
        node
        for node in ast.walk(_template_content_module())
        if isinstance(node, ast.FunctionDef) and node.name == name
    )


def test_set_intent_button_is_gated_on_vm_not_existing_in_proxmox():
    """The add button belongs to the new-VM workflow; the edit button does not."""
    branches = [
        node
        for node in ast.walk(_template_content_module())
        if isinstance(node, ast.If)
        and "proxmoxvmintent_edit" in ast.unparse(node.body)
        and node.orelse
        and "Set Proxmox intent" in ast.unparse(node.orelse)
    ]
    assert len(branches) == 1
    edit_condition = ast.unparse(branches[0].test)
    add_branch = branches[0].orelse[0]
    assert isinstance(add_branch, ast.If)
    add_condition = ast.unparse(add_branch.test)

    assert "_intent_can_be_set(obj)" in add_condition
    assert "_intent_can_be_set" not in edit_condition


def test_set_intent_gate_fails_closed_and_uses_the_canonical_resolver():
    gate = _template_content_function("_intent_can_be_set")
    guarded = next(node for node in gate.body if isinstance(node, ast.Try))

    assert [ast.unparse(node) for node in guarded.body] == [
        "if vm_exists_in_proxmox(vm):\n    return False"
    ]
    assert len(guarded.handlers) == 1
    handler = guarded.handlers[0]
    assert ast.unparse(handler.type) == "Exception"
    assert [ast.unparse(node) for node in handler.body] == ["return False"]
    # After the reflection check, the workflow is offered only when the
    # virtual machine has no cluster or sits in a cluster Proxbox manages.
    assert ast.unparse(gate.body[-1]) == (
        "return cluster_id is None or is_proxbox_cluster_id(cluster_id)"
    )
