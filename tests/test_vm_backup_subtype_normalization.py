"""The backup serializer accepts every subtype value that proxbox-api sends."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "backup_subtype_under_test", ROOT / "netbox_proxbox/backup_subtype.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("received", "stored"),
    [
        ("qemu", "qemu"),
        ("lxc", "lxc"),
        ("vm", "vm"),
        ("ct", "ct"),
        ("undefined", "undefined"),
        (" QEMU ", "qemu"),
        ("pbs-vm", "qemu"),
        ("pbs-ct", "lxc"),
        ("zst", "undefined"),
        ("vma.zst", "undefined"),
        ("tar.zst", "undefined"),
        ("", "undefined"),
        (None, None),
    ],
)
def test_backup_subtype_is_normalized_to_the_choice_set(
    received: object, stored: object
) -> None:
    assert _load().normalize_backup_subtype(received) == stored


def test_values_equal_the_choice_set_declared_for_the_model() -> None:
    tree = ast.parse((ROOT / "netbox_proxbox/choices.py").read_text(encoding="utf-8"))
    choice_set = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ProxmoxBackupSubtypeChoices"
    )
    declared = {
        statement.value.value
        for statement in choice_set.body
        if isinstance(statement, ast.Assign)
        and isinstance(statement.value, ast.Constant)
        and statement.targets[0].id.startswith("BACKUP_SUBTYPE_")
    }

    assert declared == _load().BACKUP_SUBTYPE_VALUES


def test_serializer_normalizes_before_validation() -> None:
    source = (ROOT / "netbox_proxbox/api/serializers/vm_backup.py").read_text(
        encoding="utf-8"
    )

    assert 'data["subtype"] = normalize_backup_subtype(data["subtype"])' in source
    assert "return super().to_internal_value(data)" in source
