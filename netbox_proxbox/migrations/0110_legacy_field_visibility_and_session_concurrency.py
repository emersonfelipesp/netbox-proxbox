"""Update legacy field visibility and add session acquisition concurrency."""

from __future__ import annotations

from typing import Any

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models

from netbox_proxbox.migrations._idempotent_ops import add_field_idempotent


# Transcribed from _v0_0_15_release_data.py, _v0_0_16_release_data.py, and
# migrations 0085, 0086, 0087, 0089, and 0091. Historically hidden fields are
# intentionally absent.
LEGACY_CUSTOM_FIELD_TYPES = {
    "apply_destroy_confirmed": "boolean",
    "apply_to_proxmox": "boolean",
    "cloud_init_network": "longtext",
    "cloud_init_ssh_keys": "longtext",
    "cloud_init_user": "text",
    "cloud_init_user_data": "longtext",
    "hardware_chassis_manufacturer": "text",
    "hardware_chassis_product": "text",
    "hardware_chassis_serial": "text",
    "nic_duplex": "text",
    "nic_link": "boolean",
    "nic_speed_gbps": "integer",
    "proxbox_bridge": "object",
    "proxbox_last_run_id": "text",
    "proxbox_storage_id": "object",
    "proxmox_cluster": "text",
    "proxmox_cluster_id": "integer",
    "proxmox_cluster_name": "text",
    "proxmox_cluster_status": "text",
    "proxmox_cpu_type": "text",
    "proxmox_device_names": "text",
    "proxmox_disk": "text",
    "proxmox_endpoint_id": "integer",
    "proxmox_interface": "text",
    "proxmox_interfaces": "text",
    "proxmox_ip_addresses": "text",
    "proxmox_iso": "text",
    "proxmox_last_updated": "datetime",
    "proxmox_link": "url",
    "proxmox_mac": "text",
    "proxmox_migration_duration": "integer",
    "proxmox_migration_type": "text",
    "proxmox_node": "text",
    "proxmox_notes": "text",
    "proxmox_os": "text",
    "proxmox_qemu_agent": "boolean",
    "proxmox_search_domain": "text",
    "proxmox_start_at_boot": "boolean",
    "proxmox_status": "text",
    "proxmox_storage": "text",
    "proxmox_storage_ids": "text",
    "proxmox_storage_names": "text",
    "proxmox_tags": "text",
    "proxmox_tcp_states": "text",
    "proxmox_template_vmid": "integer",
    "proxmox_unprivileged_container": "boolean",
    "proxmox_uptime": "integer",
    "proxmox_vlan_id": "integer",
    "proxmox_vm_id": "integer",
    "proxmox_vm_type": "text",
    "proxmox_vmid": "text",
}


def set_legacy_custom_fields_if_set(apps: Any, schema_editor: Any) -> None:
    """Change only type-matching legacy Proxbox fields that remain always visible."""
    CustomField = apps.get_model("extras", "CustomField")
    db_alias = schema_editor.connection.alias
    manager = CustomField.objects.using(db_alias)
    fields = manager.filter(
        name__in=LEGACY_CUSTOM_FIELD_TYPES,
        ui_visible="always",
    )

    for custom_field in fields:
        if LEGACY_CUSTOM_FIELD_TYPES[custom_field.name] != custom_field.type:
            continue
        manager.filter(pk=custom_field.pk).update(ui_visible="if-set")


class Migration(migrations.Migration):
    dependencies = [
        ("extras", "0134_owner"),
        ("netbox_proxbox", "0109_guest_uid_identity"),
    ]

    operations = [
        migrations.RunPython(
            set_legacy_custom_fields_if_set,
            reverse_code=migrations.RunPython.noop,
        ),
        add_field_idempotent(
            model_name="proxboxpluginsettings",
            field_name="session_acquire_concurrency",
            field=models.PositiveSmallIntegerField(
                db_default=8,
                default=8,
                help_text=(
                    "Maximum concurrent Proxmox session opens during partial "
                    "multi-endpoint acquisition."
                ),
                validators=[MinValueValidator(1), MaxValueValidator(64)],
                verbose_name="Session acquire concurrency",
            ),
        ),
    ]
