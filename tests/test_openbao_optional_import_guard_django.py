"""Runtime guard: Legacy Fernet storage works with every OpenBao module absent.

OpenBao is an optional companion. With Legacy Fernet storage effective
(explicit, or Automatic without netbox-openbao enabled), every secret owner and
the sync backend-key chain must work even when ``netbox_openbao`` and every
``netbox_proxbox.integrations.openbao*`` module cannot be imported. This
reproduces the reported failure, where a sync job died with
``No module named 'netbox_proxbox.integrations.openbao_single'`` although Legacy
Fernet was selected.

The modules are purged from ``sys.modules`` (so a cached import cannot hide a
regression) and a meta-path finder makes any new import raise
``ModuleNotFoundError``. The static complement that every CI lane runs is
``test_openbao_optional_import_guard.py``.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import importlib.abc
import sys

from cryptography.fernet import Fernet
import pytest

from tests.test_proxmox_endpoint_allowed_tenants import _require_harness

pytestmark = pytest.mark.django_db

_PARENT = "netbox_proxbox.integrations"


def _blocked(name: str) -> bool:
    return (
        name == "netbox_openbao"
        or name.startswith("netbox_openbao.")
        or name.startswith(f"{_PARENT}.openbao")
    )


class _OpenBaoBlocker(importlib.abc.MetaPathFinder):
    def __init__(self) -> None:
        self.attempts: list[str] = []

    def find_spec(self, fullname, path=None, target=None):  # noqa: ANN001, ANN201
        if _blocked(fullname):
            self.attempts.append(fullname)
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None


@contextmanager
def openbao_modules_unavailable() -> Iterator[_OpenBaoBlocker]:
    """Make every OpenBao module unimportable for the duration of the block."""
    saved_modules = {name: mod for name, mod in sys.modules.items() if _blocked(name)}
    parent = sys.modules.get(_PARENT)
    saved_attrs = {
        attr: getattr(parent, attr)
        for attr in list(vars(parent) if parent is not None else ())
        if attr.startswith("openbao")
    }
    for name in saved_modules:
        del sys.modules[name]
    for attr in saved_attrs:
        delattr(parent, attr)
    blocker = _OpenBaoBlocker()
    sys.meta_path.insert(0, blocker)
    try:
        yield blocker
    finally:
        sys.meta_path.remove(blocker)
        for name in [name for name in sys.modules if _blocked(name)]:
            del sys.modules[name]
        sys.modules.update(saved_modules)
        for attr, value in saved_attrs.items():
            setattr(parent, attr, value)


@pytest.fixture
def legacy_key(pytestconfig, request):
    _require_harness(pytestconfig)
    request.getfixturevalue("db")
    settings = request.getfixturevalue("settings")
    from netbox_proxbox.models import ProxboxPluginSettings

    settings.PLUGINS = [p for p in settings.PLUGINS if p != "netbox_openbao"]
    ProxboxPluginSettings.objects.all().delete()
    configuration = ProxboxPluginSettings.get_solo()
    key = Fernet.generate_key().decode("ascii")
    configuration.encryption_key = key
    configuration.credential_storage_backend = request.param
    configuration.save()
    return key


LEGACY_SELECTIONS = pytest.mark.parametrize(
    "legacy_key", ["legacy_encrypted", ""], indirect=True, ids=["explicit", "auto"]
)


def test_blocker_reproduces_the_reported_failure(pytestconfig, request) -> None:
    """The harness itself must raise exactly what the operator saw."""
    _require_harness(pytestconfig)
    with openbao_modules_unavailable() as blocker:
        with pytest.raises(ModuleNotFoundError, match="openbao_single"):
            from netbox_proxbox.integrations.openbao_single import (  # noqa: F401
                owner_uses_openbao_storage,
            )
    assert blocker.attempts == [f"{_PARENT}.openbao_single"]
    from netbox_proxbox.integrations import openbao_single

    assert openbao_single.owner_uses_openbao_storage


@LEGACY_SELECTIONS
def test_single_secret_owners_round_trip_without_openbao(legacy_key) -> None:
    from netbox_proxbox.models import FastAPIEndpoint, PBSEndpoint, PDMEndpoint
    from netbox_proxbox.models.firecracker import FirecrackerHost

    with openbao_modules_unavailable() as blocker:
        backend = FastAPIEndpoint(name="legacy-backend")
        backend.token = "backend-key"
        assert backend.token == "backend-key"
        assert backend.token_enc and backend.token_enc != "backend-key"
        assert backend.credential_encryption_state == "Configured"

        for model in (PBSEndpoint, PDMEndpoint):
            owner = model(name=f"legacy-{model._meta.model_name}")
            owner.token_secret = "api-secret"
            assert owner.token_secret == "api-secret"
            assert owner.credential_encryption_state == "Configured"

        host = FirecrackerHost(name="legacy-host")
        host.set_agent_token("agent-token", key=legacy_key)
        assert host.get_agent_token(key=legacy_key) == "agent-token"
        assert host.agent_token == "agent-token"
        assert host.token_configured is True
        assert host.credential_encryption_state == "Configured"
    assert blocker.attempts == []


@LEGACY_SELECTIONS
def test_proxmox_endpoint_secrets_round_trip_without_openbao(legacy_key) -> None:
    from netbox_proxbox.models import ProxmoxEndpoint

    endpoint = ProxmoxEndpoint.objects.create(
        name="legacy-endpoint", username="root@pam", enabled=False
    )
    with openbao_modules_unavailable() as blocker:
        endpoint.password = "api-password"
        endpoint.token_value = "api-token"
        endpoint.set_ssh_password("ssh-password", key=legacy_key)
        endpoint.set_ssh_private_key("ssh-key", key=legacy_key)
        assert endpoint.password == "api-password"
        assert endpoint.token_value == "api-token"
        assert endpoint.get_ssh_password(key=legacy_key) == "ssh-password"
        assert endpoint.get_ssh_private_key(key=legacy_key) == "ssh-key"
        from netbox_proxbox.credential_storage import (
            resolve_endpoint_api_credentials,
        )

        assert resolve_endpoint_api_credentials(endpoint) == {
            "password": "api-password",
            "token_value": "api-token",
        }
        assert endpoint.has_ssh_password and endpoint.has_ssh_private_key
        assert endpoint.credential_encryption_state == "Configured"
        endpoint.purge_openbao_credentials()
    assert blocker.attempts == []

    # ORM persistence runs the OpenBao reference and downgrade guards that
    # ready() installs at startup; a missing guard module fails loudly there,
    # not at sync time. Persist normally, then re-read with OpenBao blocked.
    endpoint.save()
    endpoint.refresh_from_db()
    with openbao_modules_unavailable() as blocker:
        assert endpoint.password == "api-password"
        assert endpoint.token_value == "api-token"
        assert endpoint.get_ssh_password(key=legacy_key) == "ssh-password"
    assert blocker.attempts == []
    endpoint.delete()
    assert not ProxmoxEndpoint.objects.filter(name="legacy-endpoint").exists()


@LEGACY_SELECTIONS
def test_ssh_and_cloudinit_owners_without_openbao(legacy_key) -> None:
    from django.core.exceptions import ValidationError

    from netbox_proxbox.models import (
        NodeSSHCredential,
        ProxmoxEndpoint,
        ProxmoxNode,
        ServiceSSHCredential,
    )
    from netbox_proxbox.models.vm_cloudinit import ProxmoxVMCloudInit

    endpoint = ProxmoxEndpoint(name="legacy-node-endpoint", enabled=False)
    with openbao_modules_unavailable() as blocker:
        node_credential = NodeSSHCredential(
            node=ProxmoxNode(name="pve1", endpoint=endpoint), username="root"
        )
        node_credential.set_password("node-password", key=legacy_key)
        node_credential.set_private_key("node-key", key=legacy_key)
        assert node_credential.get_password(key=legacy_key) == "node-password"
        assert node_credential.get_private_key(key=legacy_key) == "node-key"
        assert node_credential.has_password and node_credential.has_private_key
        assert node_credential.credential_encryption_state == "Configured"

        service_credential = ServiceSSHCredential(
            username="root", storage_backend="legacy_encrypted"
        )
        service_credential.set_password("svc-password", key=legacy_key)
        assert service_credential.get_password(key=legacy_key) == "svc-password"

        cloudinit = ProxmoxVMCloudInit()
        assert cloudinit.password_configured is False
        assert cloudinit.private_key_configured is False
        with pytest.raises(ValidationError, match="require OpenBao storage"):
            cloudinit.set_password("vm-password")
        with pytest.raises(ValidationError, match="external in legacy storage"):
            cloudinit.get_private_key()
    assert blocker.attempts == []


@LEGACY_SELECTIONS
def test_sync_backend_auth_headers_resolve_without_openbao(
    legacy_key, monkeypatch
) -> None:
    """The exact call that failed in the report: building backend headers."""
    from netbox_proxbox.models import FastAPIEndpoint
    from netbox_proxbox.services import backend_key_adoption
    from netbox_proxbox.utils import get_backend_auth_headers

    backend = FastAPIEndpoint(name="legacy-sync-backend")
    backend.token = "sync-key"
    monkeypatch.setattr(
        backend_key_adoption, "backend_key_runtime_is_trusted", lambda _e: True
    )
    with openbao_modules_unavailable() as blocker:
        assert get_backend_auth_headers(backend) == {"X-Proxbox-API-Key": "sync-key"}
    assert blocker.attempts == []
