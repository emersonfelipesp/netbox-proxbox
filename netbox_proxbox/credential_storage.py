"""Vendor-neutral credential-storage backend resolution.

This module decides whether a secret owner uses local Fernet storage or the
optional OpenBao provider. It is the only place the Legacy Fernet read and write
paths consult before touching a secret.

Hard rule: this module must never import ``netbox_openbao`` or any
``netbox_proxbox.integrations.openbao*`` module, at load time or at call time.
OpenBao is an optional companion. When Legacy Fernet storage is effective, the
plugin must work even if every OpenBao integration module is missing or broken.
``tests/test_openbao_optional_import_guard_django.py`` enforces this by blocking
those imports and exercising every Legacy secret path.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from netbox_proxbox.models import ProxboxPluginSettings

__all__ = (
    "LEGACY_ENCRYPTED",
    "OPENBAO",
    "CLOUDINIT_LEGACY_READ_ERROR",
    "CLOUDINIT_LEGACY_WRITE_ERROR",
    "SINGLE_SECRET_OWNER_MODELS",
    "cloudinit_uses_openbao_storage",
    "effective_credential_storage_backend",
    "endpoint_uses_openbao_storage",
    "is_netbox_openbao_installed",
    "node_uses_openbao_storage",
    "plugin_settings_row",
    "resolve_endpoint_api_credentials",
    "single_secret_owner_uses_openbao_storage",
)

# Persisted ``CredentialStorageBackendChoices`` values. Kept as literals so this
# module loads without NetBox; a contract test pins them to the choice set.
OPENBAO = "openbao"
LEGACY_ENCRYPTED = "legacy_encrypted"

CLOUDINIT_LEGACY_WRITE_ERROR = (
    "Cloud-init password and private-key material require OpenBao storage. "
    "Legacy storage preserves credential_reference_id unchanged."
)
CLOUDINIT_LEGACY_READ_ERROR = (
    "Cloud-init credential material is external in legacy storage mode."
)

# Model names of the typed single-secret owners. Must match the keys of
# ``integrations.openbao_single_pending.SPECS``; a contract test pins that.
SINGLE_SECRET_OWNER_MODELS = frozenset(
    {"fastapiendpoint", "pbsendpoint", "pdmendpoint", "firecrackerhost"}
)


def is_netbox_openbao_installed() -> bool:
    """Return ``True`` when netbox-openbao is enabled in this NetBox."""
    try:
        from django.conf import settings
    except Exception:  # noqa: BLE001 - Django not ready
        return False
    return "netbox_openbao" in (getattr(settings, "PLUGINS", []) or [])


def plugin_settings_row() -> ProxboxPluginSettings | None:
    """Return the plugin settings singleton, or ``None`` before it exists."""
    from netbox_proxbox.models import ProxboxPluginSettings

    return ProxboxPluginSettings.objects.first()


def effective_credential_storage_backend(
    endpoint: Any | None = None,
    *,
    override: str | None = None,
) -> str:
    """Resolve the storage backend for *endpoint* or the plugin default.

    Explicit selections (override, endpoint, then plugin settings) never fall
    back. Automatic selects OpenBao only when netbox-openbao is enabled.
    """
    if override:
        return override
    if endpoint is not None:
        endpoint_backend = getattr(endpoint, "credential_storage_backend", "") or ""
        if endpoint_backend:
            return endpoint_backend
    settings_row = plugin_settings_row()
    if settings_row is not None:
        backend = getattr(settings_row, "credential_storage_backend", "") or ""
        if backend:
            return backend
    if is_netbox_openbao_installed():
        return OPENBAO
    return LEGACY_ENCRYPTED


def _is_openbao(backend: str) -> bool:
    return backend == OPENBAO


def endpoint_uses_openbao_storage(endpoint: Any) -> bool:
    """Return whether a Proxmox endpoint's secrets use OpenBao."""
    return _is_openbao(effective_credential_storage_backend(endpoint))


def node_uses_openbao_storage(credential: Any) -> bool:
    """Return whether a node credential follows its endpoint's OpenBao policy."""
    node = getattr(credential, "node", None)
    endpoint = getattr(node, "endpoint", None)
    return _is_openbao(effective_credential_storage_backend(endpoint))


def single_secret_owner_uses_openbao_storage(owner: Any) -> bool:
    """Return the effective plugin-wide backend for a single-secret owner."""
    model_name = getattr(getattr(owner, "_meta", None), "model_name", None)
    if model_name not in SINGLE_SECRET_OWNER_MODELS:
        raise ValueError("Unsupported single-secret credential owner.")
    return _is_openbao(effective_credential_storage_backend())


def cloudinit_uses_openbao_storage() -> bool:
    """Return the effective plugin-wide cloud-init credential backend."""
    return _is_openbao(effective_credential_storage_backend())


def resolve_endpoint_api_credentials(endpoint: Any) -> dict[str, str]:
    """Return a Proxmox endpoint's API password and token from its backend.

    Legacy Fernet reads the endpoint's local columns through its accessors;
    OpenBao delegates to the selection-aware provider resolver.
    """
    if not endpoint_uses_openbao_storage(endpoint):
        return {
            "password": getattr(endpoint, "password", "") or "",
            "token_value": getattr(endpoint, "token_value", "") or "",
        }
    from netbox_proxbox.integrations import openbao

    return openbao.resolve_endpoint_api_credentials(endpoint)
