"""Add the default-off VLAN overwrite gate and endpoint override."""

from django.db import migrations, models
from django.utils.translation import gettext_lazy as _

from netbox_proxbox.migrations._idempotent_ops import add_field_idempotent


class Migration(migrations.Migration):
    dependencies = [("netbox_proxbox", "0111_sdn_fabric_type_openfabric")]

    operations = [
        add_field_idempotent(
            "proxboxpluginsettings",
            "overwrite_vlan",
            models.BooleanField(
                default=False,
                help_text=_(
                    "When enabled, sync renames an existing NetBox VLAN to `VLAN <vid>`, "
                    "sets its status to active, and replaces its tags. When disabled "
                    "(the default), sync only links an existing VLAN, and still creates "
                    "a VLAN when none exists."
                ),
                verbose_name=_("Overwrite VLAN"),
            ),
        ),
        add_field_idempotent(
            "proxmoxendpoint",
            "overwrite_vlan",
            models.BooleanField(
                blank=True,
                help_text=_(
                    "Per-endpoint override for the global Proxbox setting. "
                    "Leave blank to inherit."
                ),
                null=True,
                verbose_name=_("Overwrite VLAN"),
            ),
        ),
    ]
