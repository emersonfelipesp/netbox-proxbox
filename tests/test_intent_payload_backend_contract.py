"""Pin the intent payload keys against the proxbox-api apply schema.

proxbox-api does not reject a payload key it does not know. A key the plugin
misnames is therefore a field that never reaches Proxmox, and the update still
reports that nothing needed changing. That happened to memory and to the LXC
name. These tests fail when a builder emits a key the backend does not define.

The field sets are transcribed from ``VMIntentPayload`` and
``LXCIntentPayload`` in ``proxbox_api/routes/intent/schemas.py``. They are
written out by hand so they cannot drift with the builders under test. When
the backend schema gains or loses a field, change them here in the same
release that changes the pairing.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _intent_golden_capture import load_intent_module  # noqa: E402
from _intent_golden_fixtures import CASES  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
APPLY_JOB_PATH = REPO_ROOT / "netbox_proxbox" / "intent" / "apply_job.py"

# Fields every published proxbox-api release with intent support defines.
BACKEND_BASE_QEMU_FIELDS = frozenset(
    {
        "vmid",
        "node",
        "name",
        "cores",
        "memory_mib",
        "storage",
        "disks",
        "nics",
        "tags",
        "cloud_init",
        "template_vmid",
    }
)
BACKEND_BASE_LXC_FIELDS = frozenset(
    {
        "vmid",
        "node",
        "hostname",
        "cores",
        "memory_mib",
        "storage",
        "disks",
        "nics",
        "tags",
        "cloud_init",
        "ostemplate",
        "password",
    }
)
# Fields the backend added together with this contract fix. A backend that
# predates them ignores them; it does not fail.
BACKEND_QEMU_FIELDS = BACKEND_BASE_QEMU_FIELDS | {"description", "iso", "disk_gb"}
BACKEND_LXC_FIELDS = BACKEND_BASE_LXC_FIELDS | {
    "description",
    "swap",
    "rootfs",
    "disk_gb",
}
# Identity and sizing must work against every backend release, so these keys
# must come from the base field sets.
QEMU_CORE_KEYS = {"vmid", "node", "name", "cores", "memory_mib", "tags"}
LXC_CORE_KEYS = {"vmid", "node", "hostname", "cores", "memory_mib", "tags"}


@pytest.fixture(scope="module")
def payload():
    return load_intent_module("payload")


@pytest.mark.parametrize("case", sorted(CASES))
def test_qemu_payload_keys_are_backend_fields(payload, case):
    keys = set(payload.build_vm_payload(CASES[case]))

    assert keys <= BACKEND_QEMU_FIELDS, sorted(keys - BACKEND_QEMU_FIELDS)
    assert QEMU_CORE_KEYS <= keys
    assert QEMU_CORE_KEYS <= BACKEND_BASE_QEMU_FIELDS


@pytest.mark.parametrize("case", sorted(CASES))
def test_lxc_payload_keys_are_backend_fields(payload, case):
    keys = set(payload.build_lxc_payload(CASES[case]))

    assert keys <= BACKEND_LXC_FIELDS, sorted(keys - BACKEND_LXC_FIELDS)
    assert LXC_CORE_KEYS <= keys
    assert LXC_CORE_KEYS <= BACKEND_BASE_LXC_FIELDS


def test_memory_and_lxc_name_use_the_backend_field_names(payload):
    qemu = payload.build_vm_payload(CASES["full_qemu"])
    lxc = payload.build_lxc_payload(CASES["full_lxc"])

    assert qemu["memory_mib"] == 8192
    assert "memory" not in qemu
    assert lxc["hostname"] == "ct-full"
    assert lxc["memory_mib"] == 2048
    assert "memory" not in lxc
    assert "name" not in lxc


def test_update_delta_without_previous_state_follows_the_given_kind(payload):
    """The apply job has no previous state; ``kind`` must pick the builder."""
    lxc = payload.build_update_delta(CASES["full_lxc"], {}, "lxc")
    qemu = payload.build_update_delta(CASES["full_lxc"], {}, "qemu")

    assert set(lxc) <= BACKEND_LXC_FIELDS
    assert lxc["hostname"] == "ct-full"
    assert lxc["swap"] == 512
    assert "name" not in lxc
    assert "hostname" not in qemu
    assert qemu["name"] == "ct-full"


def test_given_kind_wins_over_the_previous_state_kind(payload):
    delta = payload.build_update_delta(CASES["full_lxc"], {"kind": "qemu"}, "lxc")

    assert "hostname" in delta


def test_apply_job_passes_the_classified_kind_to_build_update_delta():
    tree = ast.parse(APPLY_JOB_PATH.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "build_update_delta"
    ]

    assert len(calls) == 1
    arguments = calls[0].args
    assert len(arguments) == 3, "build_update_delta(vm, prev_state, kind) expected"
    assert isinstance(arguments[2], ast.Name)
    assert arguments[2].id == "kind"


@pytest.mark.parametrize(
    ("invalid_payload", "message"),
    [
        ({"vmid": None, "node": "pve-a"}, "no valid Proxmox VMID"),
        ({"vmid": 101, "node": None}, "no target Proxmox node"),
    ],
)
def test_apply_identity_refuses_missing_vmid_or_node(payload, invalid_payload, message):
    with pytest.raises(ValueError, match=message):
        payload.validate_apply_identity(
            invalid_payload, SimpleNamespace(name="guest-a", pk=1)
        )


def test_apply_job_validates_identity_immediately_before_both_vm_calls():
    tree = ast.parse(APPLY_JOB_PATH.read_text(encoding="utf-8"))
    run = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "run"
    )
    names = [
        node.func.id
        for node in ast.walk(run)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    ]

    assert names.count("validate_apply_identity") == 2
