"""Fixed plugin contract for proxbox-api 0.0.33.post3 template builds."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import ModuleType
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parents[1]
SERIALIZER_PATH = ROOT / "netbox_proxbox/api/serializers/pve_template.py"

BACKEND_REQUEST_FIELDS = frozenset(
    {
        "endpoint_id",
        "vmid",
        "name",
        "target_node",
        "image_url",
        "image_filename",
        "image_storage",
        "vm_storage",
        "snippets_storage",
        "snippets_dir",
        "memory_mb",
        "cores",
        "disk_size_gb",
        "bridge",
        "ciuser",
        "hostname",
        "domain",
        "node_cidr",
        "gateway",
        "nameservers",
        "search_domain",
        "os_type",
        "cpu",
        "verify_image_certificates",
        "description",
        "user_data_yaml",
        "first_boot_script",
        "product_type",
        "product_version",
        "install_qemu_guest_agent",
        "install_zabbix_agent2",
        "zabbix_server",
        "pve_version_pin",
        "debian_release",
        "provider",
        "checksum_url",
        "sha256",
        "source_tree_path",
        "source_build_command",
        "source_artifact_path",
        "execute",
        "preflight_plan_token",
        "include_sensitive_preview",
        "ssh_host",
        "ssh_user",
        "ssh_port",
        "ssh_identity_file",
        "ssh_known_host_fingerprint",
        "ssh_authorized_keys",
    }
)
BACKEND_REQUEST_REQUIRED = {name: False for name in BACKEND_REQUEST_FIELDS}
BACKEND_REQUEST_CHOICES = {
    "product_type": {
        "pve",
        "pbs",
        "pdm",
        "pfsense",
        "opnsense",
        "firecracker",
        "talos",
    },
    "provider": {
        "debian_cloud_image",
        "ubuntu_cloud_image",
        "proxmox_iso",
        "release_image",
        "source_tree",
    },
    "source_build_command": {"pfsense_memstickserial", "opnsense_dvd"},
}

BACKEND_RESPONSE_FIELDS = frozenset(
    {
        "contract_version",
        "endpoint_id",
        "target_node",
        "vmid",
        "template_vmid",
        "name",
        "status",
        "image_volid",
        "download_upid",
        "create_upid",
        "template_upid",
        "boot",
        "scsi0",
        "ide2",
        "pipeline_name",
        "product_type",
        "product_version",
        "provider",
        "recipe_digest",
        "operation_id",
        "verified",
        "recovery_required",
        "operator_instructions",
        "execution_enabled",
        "returncode",
        "execution",
        "diagnostics",
        "sensitive_preview",
    }
)
BACKEND_RESPONSE_REQUIRED = {"vmid", "name", "status"}


class _Field:
    def __init__(
        self,
        *_args: object,
        required: bool = True,
        choices: tuple[str, ...] | None = None,
        **kwargs: object,
    ) -> None:
        self.required = required
        self.choices = choices
        self.write_only = bool(kwargs.get("write_only", False))


class _SerializerMeta(type):
    def __new__(
        cls, name: str, bases: tuple[type, ...], namespace: dict[str, object]
    ) -> type:
        declared = {
            field_name: value
            for field_name, value in namespace.items()
            if isinstance(value, _Field)
        }
        created = super().__new__(cls, name, bases, namespace)
        created._declared_fields = declared
        return created


class _Serializer(_Field, metaclass=_SerializerMeta):
    _declared_fields: dict[str, _Field]

    def __init__(
        self,
        *args: object,
        data: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.initial_data = data
        self.fields = dict(self._declared_fields)
        self.validated_data: dict[str, object] = {}

    def is_valid(self, *, raise_exception: bool = False) -> bool:
        del raise_exception
        supplied = self.initial_data or {}
        unknown = set(supplied) - set(self.fields)
        if unknown:
            return False
        self.validated_data = {
            name: value for name, value in supplied.items() if name in self.fields
        }
        return True


@pytest.fixture(scope="module")
def serializer_module() -> ModuleType:
    serializers = ModuleType("rest_framework.serializers")
    serializers.Serializer = _Serializer
    for field_name in (
        "BooleanField",
        "CharField",
        "ChoiceField",
        "IntegerField",
        "ListField",
        "RegexField",
    ):
        setattr(serializers, field_name, type(field_name, (_Field,), {}))
    rest_framework = ModuleType("rest_framework")
    rest_framework.serializers = serializers
    prior = {
        name: sys.modules.get(name)
        for name in ("rest_framework", "rest_framework.serializers")
    }
    sys.modules["rest_framework"] = rest_framework
    sys.modules["rest_framework.serializers"] = serializers
    try:
        spec = importlib.util.spec_from_file_location(
            "_test_pve_template_contract", SERIALIZER_PATH
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for name, previous in prior.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous


def test_request_serializer_matches_backend_fields_required_flags_and_choices(
    serializer_module: ModuleType,
) -> None:
    serializer = serializer_module.PVETemplateBuildRequestSerializer()

    assert set(serializer.fields) == BACKEND_REQUEST_FIELDS
    assert {
        name: field.required for name, field in serializer.fields.items()
    } == BACKEND_REQUEST_REQUIRED
    assert {
        name: set(serializer.fields[name].choices or ())
        for name in BACKEND_REQUEST_CHOICES
    } == BACKEND_REQUEST_CHOICES


def test_unset_optional_request_fields_are_omitted(
    serializer_module: ModuleType,
) -> None:
    serializer = serializer_module.PVETemplateBuildRequestSerializer(data={})

    assert serializer.is_valid(raise_exception=True)
    assert serializer.validated_data == {}
    assert set(serializer.validated_data) <= BACKEND_REQUEST_FIELDS


def test_request_keeps_only_caller_supplied_backend_fields(
    serializer_module: ModuleType,
) -> None:
    serializer = serializer_module.PVETemplateBuildRequestSerializer(
        data={"vm_storage": "local-zfs", "execute": False}
    )

    assert serializer.is_valid(raise_exception=True)
    assert serializer.validated_data == {
        "vm_storage": "local-zfs",
        "execute": False,
    }
    assert "storage" not in serializer.fields


def test_sensitive_request_fields_are_write_only(
    serializer_module: ModuleType,
) -> None:
    serializer = serializer_module.PVETemplateBuildRequestSerializer()

    for name in (
        "image_url",
        "checksum_url",
        "user_data_yaml",
        "first_boot_script",
        "preflight_plan_token",
    ):
        assert serializer.fields[name].write_only is True


def test_response_serializer_matches_backend_fields_and_required_flags(
    serializer_module: ModuleType,
) -> None:
    serializer = serializer_module.PVETemplateBuildResponseSerializer()

    assert set(serializer.fields) == BACKEND_RESPONSE_FIELDS
    assert {
        name for name, field in serializer.fields.items() if field.required
    } == BACKEND_RESPONSE_REQUIRED
