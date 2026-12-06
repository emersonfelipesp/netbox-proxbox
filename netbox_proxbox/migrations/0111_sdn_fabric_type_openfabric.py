"""Add the OpenFabric choice to the SDN fabric type field.

Proxmox VE reports ``openfabric`` and ``ospf`` as fabric protocols. The field
is a ``CharField``, so this migration changes only the recorded choice list;
it does not change the database column or any stored row.
"""

from __future__ import annotations

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("netbox_proxbox", "0110_legacy_field_visibility_and_session_concurrency"),
    ]

    operations = [
        migrations.AlterField(
            model_name="proxmoxsdnfabric",
            name="fabric_type",
            field=models.CharField(
                choices=[
                    ("wireguard", "WireGuard"),
                    ("bgp", "BGP"),
                    ("vxlan", "VXLAN"),
                    ("ospf", "OSPF"),
                    ("openfabric", "OpenFabric"),
                ],
                help_text="SDN fabric type.",
                max_length=32,
            ),
        ),
    ]
