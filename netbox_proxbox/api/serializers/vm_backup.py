"""API serializer for VM backup records synced from Proxmox."""

from __future__ import annotations

from collections.abc import Mapping

from netbox.api.fields import ChoiceField
from netbox.api.serializers import NetBoxModelSerializer
from rest_framework import serializers
from virtualization.api.serializers_.nested import NestedVirtualMachineSerializer

from netbox_proxbox.api.serializers.storage import NestedProxmoxStorageSerializer
from netbox_proxbox.backup_subtype import normalize_backup_subtype
from netbox_proxbox.choices import (
    ProxmoxBackupFormatChoices,
    ProxmoxBackupSubtypeChoices,
)
from netbox_proxbox.models import VMBackup


class VMBackupSerializer(NetBoxModelSerializer):
    """Full representation of a Proxmox VM backup stored in NetBox."""

    url = serializers.HyperlinkedIdentityField(
        view_name="plugins-api:netbox_proxbox-api:vmbackup-detail",
    )
    proxmox_storage = NestedProxmoxStorageSerializer(required=False, allow_null=True)
    virtual_machine = NestedVirtualMachineSerializer()
    subtype = ChoiceField(
        choices=ProxmoxBackupSubtypeChoices, required=False, allow_null=True
    )
    format = ChoiceField(
        choices=ProxmoxBackupFormatChoices, required=False, allow_null=True
    )

    def to_internal_value(self, data: object) -> object:
        """Normalize ``subtype`` before the choice field validates it."""
        if isinstance(data, Mapping) and "subtype" in data:
            data = data.copy()
            data["subtype"] = normalize_backup_subtype(data["subtype"])
        return super().to_internal_value(data)

    class Meta:
        model = VMBackup
        fields = (
            "id",
            "url",
            "display",
            "proxmox_storage",
            "virtual_machine",
            "storage",
            "subtype",
            "format",
            "creation_time",
            "size",
            "notes",
            "volume_id",
            "vmid",
            "used",
            "encrypted",
            "verification_state",
            "verification_upid",
            "tags",
            "custom_fields",
            "created",
            "last_updated",
        )
        brief_fields = (
            "id",
            "url",
            "display",
            "proxmox_storage",
            "storage",
            "creation_time",
        )
