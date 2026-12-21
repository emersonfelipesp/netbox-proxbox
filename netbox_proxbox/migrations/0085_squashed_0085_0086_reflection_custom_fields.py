"""Dependency-safe replacement for the reflection custom-field cutover."""

from __future__ import annotations

from importlib import import_module

from django.db import migrations


_vm_reflection = import_module(
    "netbox_proxbox.migrations.0085_remove_vm_reflection_custom_fields"
)
_other_reflection = import_module(
    "netbox_proxbox.migrations.0086_remove_other_reflection_custom_fields"
)


class Migration(migrations.Migration):
    replaces = [
        ("netbox_proxbox", "0085_remove_vm_reflection_custom_fields"),
        ("netbox_proxbox", "0086_remove_other_reflection_custom_fields"),
    ]

    dependencies = [
        # NetBox's process-wide delete and search-index receivers use current
        # models while these historical data operations delete CustomField
        # rows. Fresh and targeted installs must create those current columns
        # before the receivers run. The replaced migrations intentionally keep
        # their published graph for partially applied existing installations.
        ("dcim", "0242_ltree_paths"),
        ("extras", "0144_customfield_status"),
        ("netbox_proxbox", "0084_proxboxpluginsettings_console_url"),
    ]

    operations = [
        migrations.RunPython(
            _vm_reflection.remove_vm_reflection_custom_fields,
            reverse_code=_vm_reflection.restore_vm_reflection_custom_fields,
        ),
        migrations.RemoveField(
            model_name="proxboxpluginsettings",
            name="custom_fields_enabled",
        ),
        migrations.RunPython(
            _other_reflection.remove_other_reflection_custom_fields,
            reverse_code=_other_reflection.restore_other_reflection_custom_fields,
        ),
    ]
