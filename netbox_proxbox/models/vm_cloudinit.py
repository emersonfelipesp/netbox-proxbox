"""Define the read-only Proxmox cloud-init model stored alongside NetBox virtual machines."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_variables

from netbox.models import NetBoxModel

from netbox_proxbox.credential_storage import (
    CLOUDINIT_LEGACY_READ_ERROR as _CLOUDINIT_LEGACY_READ_ERROR,
    CLOUDINIT_LEGACY_WRITE_ERROR as _CLOUDINIT_LEGACY_WRITE_ERROR,
)


class ProxmoxVMCloudInit(NetBoxModel):
    """Proxmox cloud-init row mirroring ``ciuser`` / ``sshkeys`` / ``ipconfig0``.

    Populated by proxbox-api from ``qm config <vmid>`` on each sync. Read-only
    on the NetBox side; Proxmox stays the source of truth. ``sshkeys`` is
    stored decoded (newlines as ``\\n``); proxbox-api runs
    ``urllib.parse.unquote`` before writing.
    """

    virtual_machine = models.OneToOneField(
        to="virtualization.VirtualMachine",
        on_delete=models.CASCADE,
        related_name="proxmox_cloudinit",
        help_text=_("NetBox VM this cloud-init record reflects."),
    )

    ciuser = models.CharField(
        max_length=64,
        blank=True,
        help_text=_("Proxmox cloud-init user (``ciuser``)."),
    )

    sshkeys = models.TextField(
        blank=True,
        help_text=_(
            "Decoded cloud-init SSH key bundle (one key per line). "
            "Proxmox-side is URL-encoded; proxbox-api runs urllib.parse.unquote "
            "before writing this row."
        ),
    )

    ipconfig0 = models.CharField(
        max_length=255,
        blank=True,
        help_text=_(
            "Cloud-init first-NIC IP configuration string from Proxmox "
            "(e.g. ``ip=dhcp`` or ``ip=10.0.0.5/24,gw=10.0.0.1``)."
        ),
    )

    sshkeys_truncated = models.BooleanField(
        default=False,
        help_text=_(
            "True when proxbox-api truncated the ``sshkeys`` payload because "
            "the decoded blob exceeded 10 KB."
        ),
    )

    # -- Create-time cloud-init intent -------------------------------------
    # The fields below capture the cloud-init request an API client sent at
    # VM-create time. They are NOT part of proxbox-api's reflection
    # ``CLOUDINIT_PATCHABLE_FIELDS`` set, so a later ``qm config`` reflection
    # sync never overwrites them. ``is_intent`` marks rows that carry this
    # create-time intent (vs a pure post-hoc reflection row).

    is_intent = models.BooleanField(
        default=False,
        help_text=_(
            "True when this row carries the create-time cloud-init intent "
            "written by an API client (not a pure Proxmox reflection)."
        ),
    )

    hostname = models.CharField(
        max_length=255,
        blank=True,
        help_text=_("cloud-init hostname requested at create time."),
    )

    search_domain = models.CharField(
        max_length=255,
        blank=True,
        help_text=_("cloud-init DNS search domain requested at create time."),
    )

    dns_servers = models.CharField(
        max_length=255,
        blank=True,
        help_text=_(
            "cloud-init DNS nameservers requested at create time (comma-separated)."
        ),
    )

    bridge = models.CharField(
        max_length=64,
        blank=True,
        help_text=_("Proxmox bridge the primary NIC was attached to."),
    )

    vlan_tag = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text=_("VLAN tag applied to the primary NIC, if any."),
    )

    gateway = models.CharField(
        max_length=64,
        blank=True,
        help_text=_("cloud-init primary-NIC gateway requested at create time."),
    )

    ip_cidr = models.CharField(
        max_length=64,
        blank=True,
        help_text=_(
            "cloud-init primary-NIC address in CIDR form (or ``dhcp``) "
            "requested at create time."
        ),
    )

    ssh_pwauth = models.BooleanField(
        null=True,
        blank=True,
        help_text=_(
            "cloud-init ``ssh_pwauth`` (password login) requested at create "
            "time. Null when unspecified."
        ),
    )

    enable_agent = models.BooleanField(
        null=True,
        blank=True,
        help_text=_(
            "Whether the QEMU guest agent was requested at create time. "
            "Null when unspecified."
        ),
    )

    credential_reference_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        db_index=True,
        help_text=_(
            "Soft reference to an external credential record holding the "
            "encrypted cloud-init password or SSH private key for this VM."
        ),
    )

    openbao_password_credential_uuid = models.UUIDField(
        null=True,
        blank=True,
        editable=False,
        verbose_name=_("OpenBao password credential UUID"),
        help_text=_("Opaque reference to the OpenBao VM login password."),
    )

    openbao_keypair_credential_uuid = models.UUIDField(
        null=True,
        blank=True,
        editable=False,
        verbose_name=_("OpenBao keypair credential UUID"),
        help_text=_("Opaque reference to the OpenBao VM login SSH keypair."),
    )

    sshkeys_enc = models.TextField(
        blank=True,
        help_text=_(
            "Fernet-encrypted cloud-init SSH public-key bundle captured at "
            "create time. Written via the ``sshkeys_intent`` API field; never "
            "returned in the clear. The plaintext ``sshkeys`` column remains a "
            "live Proxmox reflection mirror."
        ),
    )

    last_synced = models.DateTimeField(
        auto_now=True,
        help_text=_("Time of the last cloud-init reconciliation pass."),
    )

    class Meta:
        verbose_name = _("Proxmox VM cloud-init")
        verbose_name_plural = _("Proxmox VM cloud-init records")
        ordering = ("virtual_machine",)

    def serialize_object(self, exclude=None) -> dict[str, object]:
        """Redact sensitive fields in every NetBox change-log snapshot."""
        from netbox_proxbox.models.changelog_redaction import redact_snapshot_data

        return redact_snapshot_data(
            self._meta.model_name, super().serialize_object(exclude=exclude)
        )

    def __str__(self) -> str:
        """Return the parent VM name for list displays."""
        return f"{self.virtual_machine} cloud-init"

    def get_absolute_url(self) -> str:
        """Plugin UI URL for this cloud-init record's detail page."""
        return reverse("plugins:netbox_proxbox:proxmoxvmcloudinit", args=[self.pk])

    @property
    def has_sshkeys(self) -> bool:
        """True when an encrypted create-time SSH key bundle is stored."""
        return bool(self.sshkeys_enc)

    @property
    def credential_encryption_state(self) -> str:
        """Return a secret-free state for the encrypted SSH-key intent bundle."""

        from netbox_proxbox.services.encryption_recovery import ciphertext_state

        state = ciphertext_state(self.sshkeys_enc)
        return {
            "configured": "Configured",
            "recovery_required": "Recovery required",
        }.get(state, "Not configured")

    def set_sshkeys(self, plaintext: str | None) -> None:
        """Encrypt and store the create-time SSH public-key bundle."""
        from netbox_proxbox.models.primary_secrets import encrypt_primary_secret
        from netbox_proxbox.services.encryption_recovery import (
            mark_encrypted_fields_for_write,
        )

        mark_encrypted_fields_for_write(self, "sshkeys_enc")
        self.sshkeys_enc = encrypt_primary_secret(plaintext)

    def get_sshkeys(self) -> str:
        """Decrypt the stored create-time SSH public-key bundle."""
        from netbox_proxbox.models.primary_secrets import decrypt_primary_secret

        return decrypt_primary_secret(self.sshkeys_enc) if self.sshkeys_enc else ""

    @property
    def password_configured(self) -> bool:
        """Return secret-free VM login-password readiness metadata."""
        from netbox_proxbox.credential_storage import cloudinit_uses_openbao_storage

        if not cloudinit_uses_openbao_storage():
            return self.credential_reference_id is not None
        from netbox_proxbox.integrations.openbao_cloudinit import (
            cloudinit_secret_configured,
        )

        return cloudinit_secret_configured(self, "password")

    @property
    def private_key_configured(self) -> bool:
        """Return secret-free VM login-keypair readiness metadata."""
        from netbox_proxbox.credential_storage import cloudinit_uses_openbao_storage

        if not cloudinit_uses_openbao_storage():
            return self.credential_reference_id is not None
        from netbox_proxbox.integrations.openbao_cloudinit import (
            cloudinit_secret_configured,
        )

        return cloudinit_secret_configured(self, "private_key")

    @sensitive_variables("value")
    def set_password(
        self, value: object | None, *, user: object = None, request: object = None
    ) -> None:
        """Queue a VM login password for the selected credential backend."""
        from netbox_proxbox.credential_storage import cloudinit_uses_openbao_storage

        if not cloudinit_uses_openbao_storage():
            raise ValidationError(_CLOUDINIT_LEGACY_WRITE_ERROR)
        from netbox_proxbox.integrations.openbao_cloudinit import (
            queue_cloudinit_secret,
        )

        queue_cloudinit_secret(self, "password", value, user=user, request=request)

    @sensitive_variables("value")
    def set_private_key(
        self, value: object | None, *, user: object = None, request: object = None
    ) -> None:
        """Queue a VM login keypair for the selected credential backend."""
        from netbox_proxbox.credential_storage import cloudinit_uses_openbao_storage

        if not cloudinit_uses_openbao_storage():
            raise ValidationError(_CLOUDINIT_LEGACY_WRITE_ERROR)
        from netbox_proxbox.integrations.openbao_cloudinit import (
            queue_cloudinit_secret,
        )

        queue_cloudinit_secret(self, "private_key", value, user=user, request=request)

    def get_password(self, *, user: object = None) -> str:
        """Resolve the selected OpenBao password without legacy fallback."""
        from netbox_proxbox.credential_storage import cloudinit_uses_openbao_storage

        if not cloudinit_uses_openbao_storage():
            raise ValidationError(_CLOUDINIT_LEGACY_READ_ERROR)
        from netbox_proxbox.integrations.openbao_cloudinit import (
            resolve_cloudinit_secret,
        )

        return resolve_cloudinit_secret(self, "password", user=user)

    def get_private_key(self, *, user: object = None) -> str:
        """Resolve the selected OpenBao private key without legacy fallback."""
        from netbox_proxbox.credential_storage import cloudinit_uses_openbao_storage

        if not cloudinit_uses_openbao_storage():
            raise ValidationError(_CLOUDINIT_LEGACY_READ_ERROR)
        from netbox_proxbox.integrations.openbao_cloudinit import (
            resolve_cloudinit_secret,
        )

        return resolve_cloudinit_secret(self, "private_key", user=user)
