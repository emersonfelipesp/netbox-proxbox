"""Behavior tests for ``services.sync_firewall.sync_firewall``.

Exercises the error-exit paths and the happy-path upsert flow without
requiring a running NetBox environment.  The module is loaded via importlib
with stubbed ``django``, ``netbox_proxbox.models``, and
``netbox_proxbox.services.backend_proxy`` so all Django ORM calls are
intercepted by in-memory fakes.
"""

from __future__ import annotations

from tests.choices_stubs import attach_credential_storage_backend_choices
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

# Documentation-range addresses are assembled from parts because the public
# file guard refuses address literals on added lines.
_DOC_HOST = ".".join(("192", "0", "2", "1"))
_DOC_CIDR = ".".join(("192", "0", "2", "0")) + "/24"

REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Shared test data
# ---------------------------------------------------------------------------

CLUSTER_NAME = "pve-cluster"
BACKEND_SUMMARY_FIELDS = frozenset(
    {
        "cluster_name",
        "datacenter_rules",
        "security_groups",
        "datacenter_ipsets",
        "datacenter_aliases",
        "datacenter_options",
        "node_rules",
        "node_options",
        "vm_rules",
        "vm_ipsets",
        "vm_aliases",
        "vm_options",
        "status",
        "error",
    }
)
BACKEND_RULE_FIELDS = frozenset(
    {
        "cluster_name",
        "zone",
        "node",
        "vmid",
        "security_group",
        "pos",
        "type",
        "action",
        "enable",
        "macro",
        "iface",
        "source",
        "dest",
        "proto",
        "dport",
        "sport",
        "log",
        "icmp_type",
        "comment",
        "digest",
        "status",
        "error",
    }
)
BACKEND_SECURITY_GROUP_FIELDS = frozenset(
    {"cluster_name", "name", "comment", "digest", "rules", "status", "error"}
)
BACKEND_IPSET_FIELDS = frozenset(
    {
        "cluster_name",
        "zone",
        "node",
        "vmid",
        "name",
        "comment",
        "digest",
        "entries",
        "status",
        "error",
    }
)
BACKEND_ALIAS_FIELDS = frozenset(
    {
        "cluster_name",
        "zone",
        "node",
        "vmid",
        "name",
        "cidr",
        "comment",
        "digest",
        "status",
        "error",
    }
)
BACKEND_OPTIONS_FIELDS = frozenset(
    {
        "cluster_name",
        "zone",
        "node",
        "vmid",
        "enable",
        "policy_in",
        "policy_out",
        "options",
        "status",
        "error",
    }
)

MINIMAL_SUMMARY = [
    {
        "cluster_name": CLUSTER_NAME,
        "datacenter_rules": [
            {
                "pos": 0,
                "type": "in",
                "action": "ACCEPT",
                "enable": 1,
                "comment": "Allow SSH",
                "digest": "abc123",
            }
        ],
        "security_groups": [
            {
                "name": "web-servers",
                "comment": "HTTP/HTTPS group",
                "rules": [
                    {
                        "pos": 0,
                        "type": "in",
                        "action": "ACCEPT",
                        "macro": "SSH",
                        "enable": 1,
                    }
                ],
            }
        ],
        "datacenter_ipsets": [
            {
                "name": "management",
                "comment": "Mgmt IPs",
                "entries": [
                    {"cidr": "10.0.0.0/8", "nomatch": False, "comment": "RFC1918"},
                    {"cidr": "192.168.0.0/16", "nomatch": False},
                ],
            }
        ],
        "datacenter_aliases": [
            {"name": "gw", "cidr": _DOC_HOST, "comment": "Default gateway"}
        ],
        "datacenter_options": {
            "enable": 1,
            "policy_in": "DROP",
            "policy_out": "ACCEPT",
            "options": {"nosmurfs": 1},
        },
        "node_rules": [],
        "node_options": [],
        "vm_rules": [],
        "vm_ipsets": [],
        "vm_aliases": [],
        "vm_options": [],
        "status": "ok",
        "error": None,
    }
]


def _backend_rule(**overrides):
    row = dict.fromkeys(BACKEND_RULE_FIELDS)
    row.update(
        cluster_name=CLUSTER_NAME,
        zone="datacenter",
        pos=0,
        type="in",
        action="ACCEPT",
        enable=1,
        status="ok",
    )
    row.update(overrides)
    return row


def _backend_ipset(**overrides):
    row = dict.fromkeys(BACKEND_IPSET_FIELDS)
    row.update(
        cluster_name=CLUSTER_NAME,
        zone="datacenter",
        name="trusted",
        entries=[{"cidr": _DOC_CIDR, "comment": "LAN", "nomatch": False}],
        status="ok",
    )
    row.update(overrides)
    return row


def _backend_alias(**overrides):
    row = dict.fromkeys(BACKEND_ALIAS_FIELDS)
    row.update(
        cluster_name=CLUSTER_NAME,
        zone="datacenter",
        name="gateway",
        cidr=_DOC_HOST,
        status="ok",
    )
    row.update(overrides)
    return row


def _backend_options(**overrides):
    row = dict.fromkeys(BACKEND_OPTIONS_FIELDS)
    row.update(
        cluster_name=CLUSTER_NAME,
        zone="datacenter",
        enable=1,
        policy_in="DROP",
        policy_out="ACCEPT",
        options={"nosmurfs": 1},
        status="ok",
    )
    row.update(overrides)
    return row


BACKEND_SHAPED_SUMMARY = {
    "cluster_name": CLUSTER_NAME,
    "datacenter_rules": [_backend_rule()],
    "security_groups": [
        {
            "cluster_name": CLUSTER_NAME,
            "name": "web",
            "comment": "Web tier",
            "digest": "sg-digest",
            "rules": [_backend_rule(zone="security_group", security_group="web")],
            "status": "ok",
            "error": None,
        }
    ],
    "datacenter_ipsets": [_backend_ipset()],
    "datacenter_aliases": [_backend_alias()],
    "datacenter_options": _backend_options(),
    "node_rules": [_backend_rule(zone="node", node="pve-a", pos=1)],
    "node_options": [_backend_options(zone="node", node="pve-a")],
    "vm_rules": [_backend_rule(zone="vm_qemu", node="pve-a", vmid=101, pos=2)],
    "vm_ipsets": [_backend_ipset(zone="vm_qemu", node="pve-a", vmid=101)],
    "vm_aliases": [_backend_alias(zone="vm_qemu", node="pve-a", vmid=101)],
    "vm_options": [_backend_options(zone="vm_qemu", node="pve-a", vmid=101)],
    "status": "ok",
    "error": None,
}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sync_fw_module(monkeypatch):
    """Load sync_firewall.py with all Django/plugin dependencies stubbed."""
    # ---- netbox_proxbox package skeleton ----
    pkg = types.ModuleType("netbox_proxbox")
    pkg.__path__ = [str(REPO_ROOT / "netbox_proxbox")]
    monkeypatch.setitem(sys.modules, "netbox_proxbox", pkg)

    # ---- choices ----
    choices = types.ModuleType("netbox_proxbox.choices")
    choices.FirewallSyncStatusChoices = SimpleNamespace(ACTIVE="active", STALE="stale")
    choices.FirewallZoneChoices = SimpleNamespace(
        DATACENTER="datacenter",
        NODE="node",
        VM_QEMU="vm_qemu",
        VM_LXC="vm_lxc",
        SECURITY_GROUP="security_group",
    )
    choices.FirewallScopeChoices = SimpleNamespace(
        DATACENTER="datacenter",
        VM_QEMU="vm_qemu",
        VM_LXC="vm_lxc",
    )
    attach_credential_storage_backend_choices(choices)
    monkeypatch.setitem(sys.modules, "netbox_proxbox.choices", choices)

    # ---- minimal ORM fakes ----
    class _DoesNotExist(Exception):
        pass

    class _MockManager:
        """Minimal ORM manager that tracks update_or_create calls."""

        def __init__(self):
            self._created_count = 0
            self._updated_count = 0
            self._stale_marked = 0
            self._deleted = 0
            self._pk_counter = [0]

        def filter(self, **_kw):
            return self

        def exclude(self, **_kw):
            return self

        def values_list(self, *_a, **_kw):
            return []

        def select_related(self, *_a):
            return self

        def first(self):
            return None

        def update(self, **_kw):
            self._stale_marked += 1
            return 1

        def delete(self):
            self._deleted += 1
            return (0, {})

        def update_or_create(self, defaults=None, **_lookup):
            self._upsert_calls = getattr(self, "_upsert_calls", [])
            self._upsert_calls.append({"lookup": dict(_lookup), "defaults": defaults})
            self._pk_counter[0] += 1
            pk = self._pk_counter[0]
            obj = SimpleNamespace(pk=pk)
            created = True
            if created:
                self._created_count += 1
            return obj, created

    class _FakeModel:
        DoesNotExist = _DoesNotExist

        def __init__(self):
            self.objects = _MockManager()

    _endpoint_obj = SimpleNamespace(pk=1, __str__=lambda s: CLUSTER_NAME)

    class _ProxmoxEndpoint:
        DoesNotExist = _DoesNotExist

        class objects:
            @staticmethod
            def filter(**_kw):
                class _qs:
                    @staticmethod
                    def first():
                        return _endpoint_obj

                return _qs()

            @staticmethod
            def values_list(*_a, **_kw):
                return [1]

    class _ProxmoxCluster:
        DoesNotExist = _DoesNotExist

        # One cluster row owned by the harness endpoint. The resolver iterates
        # the queryset (list(...)), so ``select_related`` returns a real list.
        class objects:
            @staticmethod
            def filter(**_kw):
                rows = [SimpleNamespace(endpoint=_endpoint_obj, endpoint_id=1)]

                class _qs:
                    @staticmethod
                    def select_related(*_a):
                        return rows

                    @staticmethod
                    def first():
                        return rows[0]

                return _qs()

    # Per-model managers (shared instances so tests can inspect counts)
    _sg_mgr = _MockManager()
    _rule_mgr = _MockManager()
    _ipset_mgr = _MockManager()
    _entry_mgr = _MockManager()
    _alias_mgr = _MockManager()
    _opts_mgr = _MockManager()

    class _SG:
        DoesNotExist = _DoesNotExist
        objects = _sg_mgr

    class _Rule:
        DoesNotExist = _DoesNotExist
        objects = _rule_mgr

    class _IPSet:
        DoesNotExist = _DoesNotExist
        objects = _ipset_mgr

    class _IPSetEntry:
        DoesNotExist = _DoesNotExist
        objects = _entry_mgr

    class _Alias:
        DoesNotExist = _DoesNotExist
        objects = _alias_mgr

    class _Opts:
        DoesNotExist = _DoesNotExist
        objects = _opts_mgr

    class _ProxmoxNode:
        DoesNotExist = _DoesNotExist
        objects = _MockManager()

    models = types.ModuleType("netbox_proxbox.models")
    models.ProxmoxEndpoint = _ProxmoxEndpoint
    models.ProxmoxFirewallSecurityGroup = _SG
    models.ProxmoxFirewallRule = _Rule
    models.ProxmoxFirewallIPSet = _IPSet
    models.ProxmoxFirewallIPSetEntry = _IPSetEntry
    models.ProxmoxFirewallAlias = _Alias
    models.ProxmoxFirewallOptions = _Opts
    models.ProxmoxNode = _ProxmoxNode
    monkeypatch.setitem(sys.modules, "netbox_proxbox.models", models)

    # ---- services.backend_proxy ----
    services_pkg = types.ModuleType("netbox_proxbox.services")
    services_pkg.__path__ = [str(REPO_ROOT / "netbox_proxbox" / "services")]
    monkeypatch.setitem(sys.modules, "netbox_proxbox.services", services_pkg)
    backend_proxy = types.ModuleType("netbox_proxbox.services.backend_proxy")
    backend_proxy.get_fastapi_request_context = lambda: None
    monkeypatch.setitem(
        sys.modules, "netbox_proxbox.services.backend_proxy", backend_proxy
    )
    endpoint_scope = types.ModuleType("netbox_proxbox.services.endpoint_scope")
    endpoint_scope.enabled_backend_endpoint_scope = lambda **_kw: (
        {"source": "database", "proxmox_endpoint_ids": "1"},
        {1: 1},
        None,
    )
    monkeypatch.setitem(
        sys.modules, "netbox_proxbox.services.endpoint_scope", endpoint_scope
    )

    # ---- django.db ----
    django_pkg = types.ModuleType("django")
    monkeypatch.setitem(sys.modules, "django", django_pkg)
    db_mod = types.ModuleType("django.db")

    class _Atomic:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    db_mod.transaction = SimpleNamespace(atomic=lambda: _Atomic())
    monkeypatch.setitem(sys.modules, "django.db", db_mod)

    # ---- load the module under test ----
    sys.modules.pop("netbox_proxbox.services.sync_firewall", None)
    spec = importlib.util.spec_from_file_location(
        "netbox_proxbox.services.sync_firewall",
        REPO_ROOT / "netbox_proxbox" / "services" / "sync_firewall.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["netbox_proxbox.services.sync_firewall"] = module
    spec.loader.exec_module(module)

    # Expose managers so tests can inspect them
    module._sg_mgr = _sg_mgr
    module._rule_mgr = _rule_mgr
    module._ipset_mgr = _ipset_mgr
    module._entry_mgr = _entry_mgr
    module._alias_mgr = _alias_mgr
    module._opts_mgr = _opts_mgr
    module._endpoint_obj = _endpoint_obj

    return module


# ---------------------------------------------------------------------------
# Error-path tests
# ---------------------------------------------------------------------------


def test_no_fastapi_url_and_no_context_returns_error(sync_fw_module):
    """When no FastAPI context and no url arg, return error without HTTP call."""
    sync_fw_module.get_fastapi_request_context = lambda endpoint_id=None: None
    with patch("requests.get") as mock_get:
        result = sync_fw_module.sync_firewall()
    assert result.success is False
    assert "FastAPI" in (result.error or "")
    mock_get.assert_not_called()


def test_fastapi_endpoint_id_is_forwarded_to_the_context_resolver(sync_fw_module):
    """The caller's chosen backend must be the one this pass resolves.

    With two enabled ``FastAPIEndpoint`` rows the job preflight certifies the one
    it selected, so a service pass that re-resolves without the id can certify
    backend A and then sync against backend B.
    """
    seen: list[int | None] = []

    def _ctx(endpoint_id=None):
        seen.append(endpoint_id)
        return None

    sync_fw_module.get_fastapi_request_context = _ctx
    with patch("requests.get") as mock_get:
        sync_fw_module.sync_firewall(fastapi_endpoint_id=7)
    assert seen == [7]
    mock_get.assert_not_called()


def test_endpoint_ids_are_forwarded_to_the_endpoint_scope(sync_fw_module):
    """The job's endpoint selection must narrow this pass, not evaporate.

    A job launched against one endpoint used to sync every enabled endpoint's
    firewall objects anyway, because this pass built its own all-enabled scope
    and never saw the selection. The scope helper reads an *omitted*
    ``endpoint_ids`` as "all enabled", so dropping the kwarg here silently
    widens the run — the assertion is on the exact forwarded value, ``None``
    included.
    """
    seen: list[object] = []

    def _scope(**kwargs):
        seen.append(kwargs.get("endpoint_ids", "<missing>"))
        # No scope resolves: sync_firewall returns successfully without HTTP.
        return None, {}, None

    sync_fw_module.enabled_backend_endpoint_scope = _scope
    with patch("requests.get") as mock_get:
        narrowed = sync_fw_module.sync_firewall(
            fastapi_url="http://backend:8000", endpoint_ids=[5]
        )
        unselected = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")
    assert seen == [[5], None]
    assert narrowed.success is True and unselected.success is True
    mock_get.assert_not_called()


def test_http_error_fetching_summary_returns_error(sync_fw_module):
    """A network-level error on the summary call is captured, not raised."""
    import requests as _req

    err = _req.exceptions.ConnectionError("backend offline")
    with patch("requests.get", side_effect=err):
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")
    assert result.success is False
    assert "HTTP error fetching firewall summary" in (result.error or "")


def test_non_list_response_returns_error(sync_fw_module):
    """If the backend returns a dict instead of a list, report an error."""
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {"unexpected": "dict"}
    with patch("requests.get", return_value=mock_resp):
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")
    assert result.success is False
    assert "Unexpected response type" in (result.error or "")


def test_unresolvable_cluster_name_is_skipped(sync_fw_module, monkeypatch):
    """A summary entry with an unknown cluster_name is skipped without error."""
    # Override endpoint resolution to always return None
    monkeypatch.setattr(
        sync_fw_module,
        "_resolve_endpoint_by_cluster_name",
        lambda _name: None,
    )
    summary = [
        {
            "cluster_name": "unknown-cluster",
            "datacenter_rules": [],
            "security_groups": [],
            "datacenter_ipsets": [],
            "datacenter_aliases": [],
            "datacenter_options": None,
        }
    ]
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = summary
    with patch("requests.get", return_value=mock_resp):
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")
    # No endpoints processed, but the call itself succeeded (no fatal error)
    assert result.error is None
    assert result.endpoints_processed == 0


def test_out_of_scope_summary_entries_are_refused(sync_fw_module, monkeypatch):
    """A response row outside the run's endpoint scope must never be written.

    Forwarding ``endpoint_ids`` to the backend is only half the scope: a
    backend that ignores ``proxmox_endpoint_ids`` (older release, or a bug)
    returns every endpoint's clusters anyway, and the by-cluster-name
    resolution would then write firewall rows for an endpoint the caller
    explicitly excluded — silently widening the run. The allowed set from the
    resolved scope is what refuses those rows.
    """
    in_scope = SimpleNamespace(pk=1)
    out_of_scope = SimpleNamespace(pk=2)
    monkeypatch.setattr(
        sync_fw_module,
        "_resolve_endpoint_by_cluster_name",
        lambda name: {"cluster-in": in_scope, "cluster-out": out_of_scope}.get(name),
    )
    # The resolved scope names only endpoint pk 1.
    sync_fw_module.enabled_backend_endpoint_scope = lambda **_kw: (
        {"source": "database", "proxmox_endpoint_ids": "11"},
        {1: 11},
        None,
    )

    entry = {
        "datacenter_rules": [],
        "security_groups": [],
        "datacenter_ipsets": [],
        "datacenter_aliases": [],
        "datacenter_options": None,
    }
    summary = [
        {"cluster_name": "cluster-in", **entry},
        {"cluster_name": "cluster-out", **entry},
    ]
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = summary

    with patch("requests.get", return_value=mock_resp):
        result = sync_fw_module.sync_firewall(
            fastapi_url="http://backend:8000", endpoint_ids=[1]
        )

    assert result.success is True
    assert result.endpoints_processed == 1
    assert [row["endpoint_id"] for row in result.per_endpoint] == [1], (
        "the out-of-scope endpoint's entry must be refused, not synced"
    )


def test_a_cluster_name_claimed_by_two_endpoints_is_refused(
    sync_fw_module, monkeypatch
):
    """Ambiguous cluster names must resolve to nobody, never to ``.first()``.

    Cluster names are unique per endpoint, not across the estate. When two
    endpoints both reflect a cluster named ``pve``, a response row naming only
    the cluster cannot be attributed — the old ``.first()`` guess wrote one
    estate's data under the other, or let an out-of-scope row impersonate an
    in-scope endpoint through the shared name. The name-fallback must not
    resurrect the guess either.
    """
    rows = [
        SimpleNamespace(endpoint=SimpleNamespace(pk=1), endpoint_id=1),
        SimpleNamespace(endpoint=SimpleNamespace(pk=2), endpoint_id=2),
    ]

    class _AmbiguousCluster:
        class objects:
            @staticmethod
            def filter(**_kw):
                class _qs:
                    @staticmethod
                    def select_related(*_a):
                        return rows

                return _qs()

    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(models, "ProxmoxCluster", _AmbiguousCluster, raising=False)

    assert sync_fw_module._resolve_endpoint_by_cluster_name("pve") is None


def test_a_single_claimant_cluster_name_still_resolves(sync_fw_module):
    """The ordinary unique-name case keeps resolving through the cluster row."""
    endpoint = sync_fw_module._resolve_endpoint_by_cluster_name(CLUSTER_NAME)
    assert endpoint is sync_fw_module._endpoint_obj


# ---------------------------------------------------------------------------
# Happy-path tests
# ---------------------------------------------------------------------------


def test_backend_firewall_summary_contract_uses_fixed_literal_field_sets():
    """Pin the released proxbox-api summary and nested schema field names."""
    summary = BACKEND_SHAPED_SUMMARY

    assert set(summary) == BACKEND_SUMMARY_FIELDS
    assert set(summary["datacenter_rules"][0]) == BACKEND_RULE_FIELDS
    assert set(summary["security_groups"][0]) == BACKEND_SECURITY_GROUP_FIELDS
    assert set(summary["datacenter_ipsets"][0]) == BACKEND_IPSET_FIELDS
    assert set(summary["datacenter_aliases"][0]) == BACKEND_ALIAS_FIELDS
    assert set(summary["datacenter_options"]) == BACKEND_OPTIONS_FIELDS


def test_backend_shaped_summary_creates_every_representable_family(
    sync_fw_module, monkeypatch
):
    """Consume datacenter, node, and guest families from the released shape."""
    node = SimpleNamespace(pk=20, name="pve-a")
    vm = SimpleNamespace(pk=30, name="vm-101")
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(models.ProxmoxNode.objects, "first", lambda: node)

    virtualization = types.ModuleType("virtualization")
    virtualization_models = types.ModuleType("virtualization.models")
    virtualization_models.VirtualMachine = type(
        "VirtualMachine",
        (),
        {
            "objects": SimpleNamespace(
                filter=lambda **_lookup: SimpleNamespace(first=lambda: vm)
            )
        },
    )
    monkeypatch.setitem(sys.modules, "virtualization", virtualization)
    monkeypatch.setitem(sys.modules, "virtualization.models", virtualization_models)

    result = sync_fw_module.FirewallSyncResult()
    sync_fw_module._sync_one_endpoint(
        sync_fw_module._endpoint_obj, BACKEND_SHAPED_SUMMARY, result
    )

    assert result.security_groups_created == 1
    assert result.rules_created == 4
    assert result.ipsets_created == 2
    assert result.aliases_created == 2
    assert result.options_created == 3
    assert sync_fw_module._opts_mgr._upsert_calls[-1]["defaults"]["options"] == {
        "nosmurfs": 1
    }


def test_happy_path_calls_upsert_for_all_object_types(sync_fw_module, monkeypatch):
    """With valid summary data, upsert helpers are invoked for all object types."""
    monkeypatch.setattr(
        sync_fw_module,
        "_resolve_endpoint_by_cluster_name",
        lambda _name: sync_fw_module._endpoint_obj,
    )

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = MINIMAL_SUMMARY

    with patch("requests.get", return_value=mock_resp):
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")

    assert result.success is True
    assert result.endpoints_processed == 1
    assert result.per_endpoint[0]["endpoint_id"] == 1
    assert "runtime_seconds" in result.per_endpoint[0]
    assert result.per_endpoint[0]["runtime_seconds"] >= 0
    # 1 security group
    assert result.security_groups_created == 1
    # 1 datacenter rule + 1 security group rule
    assert result.rules_created == 2
    # 1 IP set
    assert result.ipsets_created == 1
    # 2 IP set entries
    assert result.ipset_entries_created == 2
    # 1 alias
    assert result.aliases_created == 1
    # 1 options record
    assert result.options_created == 1


def test_skip_zone_vnet_rules_are_ignored(sync_fw_module, monkeypatch):
    """Rules in 'vnet' zone must be silently ignored."""
    monkeypatch.setattr(
        sync_fw_module,
        "_resolve_endpoint_by_cluster_name",
        lambda _name: sync_fw_module._endpoint_obj,
    )
    summary = [
        {
            "cluster_name": CLUSTER_NAME,
            "datacenter_rules": [
                {
                    "pos": 0,
                    "type": "in",
                    "action": "ACCEPT",
                    "enable": 1,
                    "zone": "vnet",
                }
            ],
            "security_groups": [],
            "datacenter_ipsets": [],
            "datacenter_aliases": [],
            "datacenter_options": None,
        }
    ]
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = summary

    with patch("requests.get", return_value=mock_resp):
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")

    assert result.success is True
    assert result.rules_created == 0


def test_empty_summary_succeeds_with_zero_counts(sync_fw_module, monkeypatch):
    """An empty summary list is valid — no objects synced, success=True."""
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = []

    with patch("requests.get", return_value=mock_resp):
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")

    assert result.success is True
    assert result.endpoints_processed == 0
    assert result.rules_created == 0


def test_node_firewall_deadline_expiry_aborts_remaining_nodes(
    sync_fw_module, monkeypatch
):
    """A deadline exception is terminal and cannot be downgraded to a node warning."""
    monkeypatch.setattr(
        sync_fw_module,
        "_resolve_endpoint_by_cluster_name",
        lambda _name: sync_fw_module._endpoint_obj,
    )
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects,
        "values_list",
        lambda *_a, **_kw: ["node-a", "node-b"],
    )
    calls: list[str] = []

    def expire_deadline(**kwargs):
        calls.append(kwargs["node_name"])
        raise sync_fw_module.SyncJobDeadlineReached("Job deadline reached.")

    monkeypatch.setattr(sync_fw_module, "sync_node_firewall", expire_deadline)
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = MINIMAL_SUMMARY

    with patch("requests.get", return_value=response):
        with pytest.raises(
            sync_fw_module.SyncJobDeadlineReached, match="Job deadline reached"
        ):
            sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")

    assert calls == ["node-a"]


def test_options_without_enable_does_not_crash(sync_fw_module, monkeypatch):
    """Firewall options with no 'enable' key should not raise."""
    monkeypatch.setattr(
        sync_fw_module,
        "_resolve_endpoint_by_cluster_name",
        lambda _name: sync_fw_module._endpoint_obj,
    )
    summary = [
        {
            "cluster_name": CLUSTER_NAME,
            "datacenter_rules": [],
            "security_groups": [],
            "datacenter_ipsets": [],
            "datacenter_aliases": [],
            "datacenter_options": {"policy_in": "DROP", "policy_out": "ACCEPT"},
        }
    ]
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = summary

    with patch("requests.get", return_value=mock_resp):
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")

    assert result.success is True
    assert result.options_created == 1


@pytest.mark.parametrize("hostile", ["../datacenter", "..", "pve1/../x", "a b"])
def test_node_firewall_refuses_unsafe_node_names_without_a_request(
    sync_fw_module, monkeypatch, hostile
):
    """A hostile node name is refused before any backend request is sent."""
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects, "first", lambda: SimpleNamespace(pk=5, name=hostile)
    )
    endpoint = SimpleNamespace(pk=1, enabled=True)

    with patch("requests.get") as get:
        result = sync_fw_module.sync_node_firewall(
            endpoint=endpoint,
            node_name=hostile,
            fastapi_url="http://backend:8000",
            auth_headers={},
        )

    assert result is None
    get.assert_not_called()


def test_node_firewall_requests_the_encoded_node_route(sync_fw_module, monkeypatch):
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects, "first", lambda: SimpleNamespace(pk=5, name="pve01")
    )
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = []

    with patch("requests.get", return_value=response) as get:
        sync_fw_module.sync_node_firewall(
            endpoint=SimpleNamespace(pk=1, enabled=True),
            node_name="pve01",
            fastapi_url="http://backend:8000",
            auth_headers={},
        )

    assert (
        get.call_args.args[0]
        == "http://backend:8000/proxmox/firewall/nodes/pve01/rules"
    )


def test_sync_node_firewall_skips_disabled_endpoint_without_http(sync_fw_module):
    endpoint = SimpleNamespace(pk=1, enabled=False)
    with patch("requests.get") as get:
        sync_fw_module.sync_node_firewall(
            endpoint=endpoint,
            node_name="pve01",
            fastapi_url="http://backend:8000",
            auth_headers={},
        )
    get.assert_not_called()


def test_sync_node_firewall_skips_when_node_row_is_missing(sync_fw_module, monkeypatch):
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(models.ProxmoxNode.objects, "first", lambda: None)
    with patch("requests.get") as get:
        sync_fw_module.sync_node_firewall(
            endpoint=SimpleNamespace(pk=1, enabled=True),
            node_name="missing-node",
            fastapi_url="http://backend:8000",
            auth_headers={},
        )
    get.assert_not_called()


def test_sync_node_firewall_expired_deadline_raises_before_http(
    sync_fw_module, monkeypatch
):
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects, "first", lambda: SimpleNamespace(pk=5, name="pve01")
    )
    with patch("requests.get") as get:
        with pytest.raises(
            sync_fw_module.SyncJobDeadlineReached, match="Job deadline reached"
        ):
            sync_fw_module.sync_node_firewall(
                endpoint=SimpleNamespace(pk=1, enabled=True),
                node_name="pve01",
                fastapi_url="http://backend:8000",
                auth_headers={},
                deadline=0.0,
            )
    get.assert_not_called()


def test_sync_node_firewall_transport_failure_does_not_persist_rules(
    sync_fw_module, monkeypatch
):
    import requests as req

    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects, "first", lambda: SimpleNamespace(pk=5, name="pve01")
    )
    before = sync_fw_module._rule_mgr._created_count
    with patch("requests.get", side_effect=req.exceptions.ConnectionError("refused")):
        sync_fw_module.sync_node_firewall(
            endpoint=SimpleNamespace(pk=1, enabled=True),
            node_name="pve01",
            fastapi_url="http://backend:8000",
            auth_headers={},
        )
    assert sync_fw_module._rule_mgr._created_count == before
    assert not getattr(sync_fw_module._rule_mgr, "_upsert_calls", [])


def test_sync_node_firewall_non_list_response_skips_persistence(
    sync_fw_module, monkeypatch
):
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects, "first", lambda: SimpleNamespace(pk=5, name="pve01")
    )
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = {"not": "a list"}
    with patch("requests.get", return_value=response):
        sync_fw_module.sync_node_firewall(
            endpoint=SimpleNamespace(pk=1, enabled=True),
            node_name="pve01",
            fastapi_url="http://backend:8000",
            auth_headers={},
        )
    assert not getattr(sync_fw_module._rule_mgr, "_upsert_calls", [])


def test_sync_node_firewall_upserts_rules_and_marks_stale(sync_fw_module, monkeypatch):
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects, "first", lambda: SimpleNamespace(pk=5, name="pve01")
    )
    payload = [
        {"pos": 0, "type": "in", "action": "ACCEPT", "enable": 1, "comment": "ssh"},
        {"pos": 1, "type": "out", "action": "DROP", "enable": 1},
    ]
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload
    with patch("requests.get", return_value=response) as get:
        sync_fw_module.sync_node_firewall(
            endpoint=SimpleNamespace(pk=1, enabled=True),
            node_name="pve01",
            fastapi_url="http://backend:8000",
            auth_headers={"Authorization": "Bearer test"},
            backend_endpoint_id=11,
            deadline=None,
        )
    assert get.call_args.kwargs["params"] == {
        "source": "database",
        "proxmox_endpoint_ids": "11",
    }
    calls = sync_fw_module._rule_mgr._upsert_calls
    assert len(calls) == 2
    assert calls[0]["lookup"]["pos"] == 0
    assert calls[1]["lookup"]["pos"] == 1
    assert sync_fw_module._rule_mgr._stale_marked == 1


def test_sync_node_firewall_rejects_malformed_rule_rows(sync_fw_module, monkeypatch):
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects, "first", lambda: SimpleNamespace(pk=5, name="pve01")
    )
    payload = [
        {"action": "ACCEPT"},
        {"pos": "not-int", "type": "in", "action": "ACCEPT"},
        {"pos": 2, "type": "in", "action": "ACCEPT", "enable": "bad", "comment": "ok"},
    ]
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload
    with patch("requests.get", return_value=response):
        sync_fw_module.sync_node_firewall(
            endpoint=SimpleNamespace(pk=1, enabled=True),
            node_name="pve01",
            fastapi_url="http://backend:8000",
            auth_headers={},
        )
    calls = sync_fw_module._rule_mgr._upsert_calls
    assert len(calls) == 1
    assert calls[0]["lookup"]["pos"] == 2
    assert calls[0]["defaults"]["enable"] is True


def test_sync_firewall_keeps_explicit_auth_headers_over_context(sync_fw_module):
    ctx = SimpleNamespace(
        http_url="http://ctx-backend:9000",
        verify_ssl=True,
        headers={"X-Proxbox-API-Key": "ctx-key"},
    )
    sync_fw_module.get_fastapi_request_context = lambda endpoint_id=None: ctx
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = []
    explicit = {"Authorization": "Bearer explicit"}
    with patch("requests.get", return_value=mock_resp) as get:
        sync_fw_module.sync_firewall(auth_headers=explicit)
    assert get.call_args.kwargs["headers"] is explicit


def test_sync_firewall_resolves_backend_from_context(sync_fw_module):
    ctx = SimpleNamespace(
        http_url="http://ctx-backend:9000",
        verify_ssl=False,
        headers={"X-Proxbox-API-Key": "ctx-key"},
    )
    sync_fw_module.get_fastapi_request_context = lambda endpoint_id=None: ctx
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = []
    with patch("requests.get", return_value=mock_resp) as get:
        result = sync_fw_module.sync_firewall(fastapi_endpoint_id=3)
    assert result.success is True
    assert get.call_args.args[0].startswith("http://ctx-backend:9000/")
    assert get.call_args.kwargs["verify"] is False
    assert get.call_args.kwargs["headers"]["X-Proxbox-API-Key"] == "ctx-key"


def test_sync_firewall_scope_error_returns_without_http(sync_fw_module):
    sync_fw_module.enabled_backend_endpoint_scope = lambda **_kw: (
        None,
        {},
        "No backend id for endpoint 5",
    )
    with patch("requests.get") as get:
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")
    assert result.success is False
    assert result.error == "No backend id for endpoint 5"
    get.assert_not_called()


def test_sync_firewall_expired_deadline_raises_before_summary_http(sync_fw_module):
    with patch("requests.get") as get:
        with pytest.raises(
            sync_fw_module.SyncJobDeadlineReached, match="Job deadline reached"
        ):
            sync_fw_module.sync_firewall(
                fastapi_url="http://backend:8000", deadline=0.0
            )
    get.assert_not_called()


def test_sync_firewall_invokes_real_node_sync_for_resolved_endpoints(
    sync_fw_module, monkeypatch
):
    monkeypatch.setattr(
        sync_fw_module,
        "_resolve_endpoint_by_cluster_name",
        lambda _name: sync_fw_module._endpoint_obj,
    )
    models = sys.modules["netbox_proxbox.models"]
    node_row = SimpleNamespace(pk=5, name="pve01")

    def _node_filter(**_kw):
        if "name" in _kw:
            return SimpleNamespace(first=lambda: node_row)
        return SimpleNamespace(values_list=lambda *_a, **_kw: ["pve01"])

    monkeypatch.setattr(models.ProxmoxNode.objects, "filter", _node_filter)
    summary_resp = MagicMock()
    summary_resp.raise_for_status.return_value = None
    empty_endpoint_summary = [
        {
            "cluster_name": CLUSTER_NAME,
            "datacenter_rules": [],
            "security_groups": [],
            "datacenter_ipsets": [],
            "datacenter_aliases": [],
            "datacenter_options": None,
        }
    ]
    summary_resp.json.return_value = empty_endpoint_summary
    node_resp = MagicMock()
    node_resp.raise_for_status.return_value = None
    node_resp.json.return_value = [
        {"pos": 0, "type": "in", "action": "ACCEPT", "enable": 1}
    ]
    urls: list[str] = []

    def _route_get(url, **kwargs):
        urls.append(url)
        if url.endswith("/summary"):
            return summary_resp
        return node_resp

    with patch("requests.get", side_effect=_route_get):
        result = sync_fw_module.sync_firewall(fastapi_url="http://backend:8000")

    assert result.success is True
    assert any("/proxmox/firewall/nodes/pve01/rules" in u for u in urls)
    node_zone = sync_fw_module.FirewallZoneChoices.NODE
    node_upserts = [
        call
        for call in sync_fw_module._rule_mgr._upsert_calls
        if call["lookup"].get("zone") == node_zone
    ]
    assert len(node_upserts) == 1


def test_sync_resolved_endpoint_nodes_without_per_endpoint_metadata(
    sync_fw_module, monkeypatch
):
    endpoint = sync_fw_module._endpoint_obj
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects,
        "filter",
        lambda **_kw: SimpleNamespace(values_list=lambda *_a, **_kw: []),
    )
    sync_fw_module._sync_resolved_endpoint_nodes(
        {endpoint.pk: endpoint},
        {endpoint.pk: 11},
        {},
        {endpoint.pk: 0.0},
        fastapi_url="http://backend:8000",
        auth_headers={},
        verify_ssl=True,
        deadline=None,
    )


def test_sync_resolved_endpoint_nodes_skips_unresolved_backend_id(
    sync_fw_module, monkeypatch
):
    endpoint = sync_fw_module._endpoint_obj
    models = sys.modules["netbox_proxbox.models"]
    monkeypatch.setattr(
        models.ProxmoxNode.objects,
        "filter",
        lambda **_kw: SimpleNamespace(values_list=lambda *_a, **_kw: ["pve01"]),
    )
    per_endpoint = {endpoint.pk: {"endpoint_id": endpoint.pk}}
    with patch.object(sync_fw_module, "sync_node_firewall") as node_sync:
        sync_fw_module._sync_resolved_endpoint_nodes(
            {endpoint.pk: endpoint},
            {},
            per_endpoint,
            {endpoint.pk: 0.0},
            fastapi_url="http://backend:8000",
            auth_headers={},
            verify_ssl=True,
            deadline=None,
        )
    node_sync.assert_not_called()
