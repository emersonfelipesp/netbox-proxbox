"""Contract coverage for the default-off VLAN overwrite flag."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_LAST_FIELDS = (
    "overwrite_ip_status",
    "overwrite_ip_tags",
    "overwrite_ip_custom_fields",
    "overwrite_ip_address_dns_name",
    "overwrite_vlan",
)


def _load_constants() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "_constants_for_overwrite_vlan",
        REPO_ROOT / "netbox_proxbox" / "constants.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _model_field_keywords(path: Path, model_name: str) -> dict[str, ast.expr]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == model_name
            for target in node.targets
        ):
            continue
        assert isinstance(node.value, ast.Call)
        return {keyword.arg: keyword.value for keyword in node.value.keywords}
    raise AssertionError(f"missing model field {model_name}")


def test_overwrite_vlan_is_last_in_backend_contract_order() -> None:
    fields = _load_constants().OVERWRITE_FIELDS

    assert fields[-5:] == EXPECTED_LAST_FIELDS


def test_overwrite_vlan_model_defaults_are_fixed() -> None:
    global_keywords = _model_field_keywords(
        REPO_ROOT / "netbox_proxbox/models/plugin_settings.py", "overwrite_vlan"
    )
    endpoint_keywords = _model_field_keywords(
        REPO_ROOT / "netbox_proxbox/models/proxmox_endpoint.py", "overwrite_vlan"
    )

    assert ast.literal_eval(global_keywords["default"]) is False
    assert ast.literal_eval(endpoint_keywords["null"]) is True
    assert ast.literal_eval(endpoint_keywords["blank"]) is True


def test_overwrite_vlan_migration_targets_current_leaf_and_both_models() -> None:
    migration = REPO_ROOT / "netbox_proxbox/migrations/0112_overwrite_vlan.py"
    source = ast.unparse(ast.parse(migration.read_text(encoding="utf-8")))

    assert "0111_sdn_fabric_type_openfabric" in source
    assert source.count("'overwrite_vlan'") == 2
    assert "'proxboxpluginsettings'" in source
    assert "'proxmoxendpoint'" in source
