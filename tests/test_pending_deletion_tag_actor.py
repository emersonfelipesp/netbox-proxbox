"""The pending-deletion tag writes name their actor to proxbox-api.

proxbox-api reads ``X-Proxbox-Actor`` on ``PUT /intent/tag-pending-deletion``
and ``PUT /intent/untag-pending-deletion`` and records it for the Proxmox tag
write. A request without the header is recorded with no actor.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "netbox_proxbox" / "intent" / "proxmox_tags.py"
ACTOR_PATH = REPO_ROOT / "netbox_proxbox" / "utils" / "actor_header.py"


def _load_by_path(name: str, path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def tags(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Load the production helper with a recording HTTP client."""
    calls: list[dict[str, object]] = []

    def put(url: str, **kwargs: object) -> SimpleNamespace:
        calls.append({"url": url, **kwargs})
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"ok": True})

    requests_stub = types.ModuleType("requests")
    requests_stub.put = put
    monkeypatch.setitem(sys.modules, "requests", requests_stub)
    for name in ("netbox_proxbox", "netbox_proxbox.utils"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(
        sys.modules,
        "netbox_proxbox.utils.actor_header",
        _load_by_path("netbox_proxbox.utils.actor_header", ACTOR_PATH),
    )
    module = _load_by_path("proxmox_tags_under_test", MODULE_PATH)
    return SimpleNamespace(module=module, calls=calls)


ENDPOINT = {
    "http_url": "https://backend.example.test",
    "headers": {"X-Proxbox-API-Key": "secret"},
    "verify_ssl": True,
}


@pytest.mark.parametrize(
    ("function", "path"),
    [
        ("tag_pending_deletion", "/intent/tag-pending-deletion"),
        ("untag_pending_deletion", "/intent/untag-pending-deletion"),
    ],
)
def test_tag_write_names_its_actor(tags, function, path):
    result = getattr(tags.module, function)(
        ENDPOINT, vmid=101, node="pve-a", kind="qemu", actor="operator"
    )

    assert result is True
    (call,) = tags.calls
    assert call["url"] == f"https://backend.example.test{path}"
    assert call["headers"] == {
        "X-Proxbox-API-Key": "secret",
        "X-Proxbox-Actor": "operator",
    }


def test_actor_is_encoded_for_a_header(tags):
    tags.module.tag_pending_deletion(
        ENDPOINT, vmid=101, node="pve-a", kind="qemu", actor="josé\n"
    )

    assert tags.calls[0]["headers"]["X-Proxbox-Actor"] == "jos%C3%A9%0A"


def test_missing_actor_sends_no_actor_header(tags):
    tags.module.tag_pending_deletion(ENDPOINT, vmid=101, node="pve-a", kind="qemu")

    assert tags.calls[0]["headers"] == {"X-Proxbox-API-Key": "secret"}
    # The endpoint context's own header mapping is never mutated.
    assert ENDPOINT["headers"] == {"X-Proxbox-API-Key": "secret"}
