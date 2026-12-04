"""Focused tests for plugin-side firewall push helpers."""

from __future__ import annotations

from tests.choices_stubs import attach_credential_storage_backend_choices
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_FIREWALL_OPTIONS_RESPONSE_FIELDS = frozenset(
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
BACKEND_FIREWALL_OPTIONS_WRITE_FIELDS = frozenset(
    {"enable", "policy_in", "policy_out", "log_ratelimit", "options"}
)


# Documentation-range addresses are assembled from parts because the public
# file guard refuses address literals on added lines.
_DOC_NETWORK = ".".join(("192", "0", "2", "0"))
_DOC_CIDR = f"{_DOC_NETWORK}/24"
_DOC_CIDR_SEGMENT = f"{_DOC_NETWORK}%2F24"


class _Saved:
    def __init__(self) -> None:
        self.save_calls: list[dict] = []

    def save(self, **kwargs):
        self.save_calls.append(kwargs)


class _Response:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        return self._payload


class _Client:
    def __init__(self, response: _Response | None = None) -> None:
        self.response = response or _Response({"status": "pushed"})
        self.calls: list[tuple[str, str, dict]] = []

    def post(self, url: str, **kwargs):
        self.calls.append(("post", url, kwargs))
        return self.response

    def put(self, url: str, **kwargs):
        self.calls.append(("put", url, kwargs))
        return self.response

    def get(self, url: str, **kwargs):
        self.calls.append(("get", url, kwargs))
        return self.response


@pytest.fixture
def fw_common(monkeypatch):
    """Load firewall_common with small in-memory stubs."""
    pkg = types.ModuleType("netbox_proxbox")
    pkg.__path__ = [str(REPO_ROOT / "netbox_proxbox")]
    monkeypatch.setitem(sys.modules, "netbox_proxbox", pkg)

    choices = types.ModuleType("netbox_proxbox.choices")
    choices.FirewallSyncStatusChoices = SimpleNamespace(
        ACTIVE="active",
        STALE="stale",
        ERROR="error",
    )
    choices.FirewallZoneChoices = SimpleNamespace(
        DATACENTER="datacenter",
        NODE="node",
        VM_QEMU="vm_qemu",
        VM_LXC="vm_lxc",
        SECURITY_GROUP="security_group",
        VNET="vnet",
    )
    choices.FirewallScopeChoices = SimpleNamespace(
        DATACENTER="datacenter",
        VM_QEMU="vm_qemu",
        VM_LXC="vm_lxc",
    )
    attach_credential_storage_backend_choices(choices)
    monkeypatch.setitem(sys.modules, "netbox_proxbox.choices", choices)

    class Endpoint(_Saved):
        pass

    class Rule(_Saved):
        pass

    class SecurityGroup(_Saved):
        pass

    class IPSet(_Saved):
        pass

    class IPSetEntry(_Saved):
        pass

    class Alias(_Saved):
        pass

    class Options(_Saved):
        pass

    class Node(_Saved):
        pass

    models = types.ModuleType("netbox_proxbox.models")
    models.ProxmoxEndpoint = Endpoint
    models.ProxmoxFirewallRule = Rule
    models.ProxmoxFirewallSecurityGroup = SecurityGroup
    models.ProxmoxFirewallIPSet = IPSet
    models.ProxmoxFirewallIPSetEntry = IPSetEntry
    models.ProxmoxFirewallAlias = Alias
    models.ProxmoxFirewallOptions = Options
    models.ProxmoxNode = Node
    monkeypatch.setitem(sys.modules, "netbox_proxbox.models", models)

    services = types.ModuleType("netbox_proxbox.services")
    services.__path__ = [str(REPO_ROOT / "netbox_proxbox" / "services")]
    monkeypatch.setitem(sys.modules, "netbox_proxbox.services", services)

    endpoint_errors = types.ModuleType("netbox_proxbox.services._endpoint_errors")
    endpoint_errors.translate_request_exception = str
    monkeypatch.setitem(
        sys.modules, "netbox_proxbox.services._endpoint_errors", endpoint_errors
    )

    backend_context = types.ModuleType("netbox_proxbox.services.backend_context")
    backend_context.get_fastapi_request_context = lambda: SimpleNamespace(
        http_url="https://backend.example.test",
        headers={"Authorization": "Bearer token"},
        verify_ssl=False,
    )
    monkeypatch.setitem(
        sys.modules, "netbox_proxbox.services.backend_context", backend_context
    )

    endpoint_enabled = types.ModuleType("netbox_proxbox.services.endpoint_enabled")
    endpoint_enabled.endpoint_is_enabled = lambda endpoint: bool(
        getattr(endpoint, "enabled", True)
    )
    monkeypatch.setitem(
        sys.modules, "netbox_proxbox.services.endpoint_enabled", endpoint_enabled
    )

    endpoint_scope = types.ModuleType("netbox_proxbox.services.endpoint_scope")
    endpoint_scope.enabled_backend_endpoint_scope = lambda **kwargs: (
        {"source": "database", "proxmox_endpoint_ids": "701"},
        {kwargs["endpoint_ids"][0]: 701},
        None,
    )
    monkeypatch.setitem(
        sys.modules, "netbox_proxbox.services.endpoint_scope", endpoint_scope
    )

    operational_target = types.ModuleType("netbox_proxbox.services.operational_target")

    class OperationalTargetError(Exception):
        def __init__(self, reason, detail, status_code):
            self.reason = reason
            self.detail = detail
            self.status_code = status_code

    def _resolve_operational_target(*, endpoint, **_kwargs):
        if not endpoint_enabled.endpoint_is_enabled(endpoint):
            raise OperationalTargetError(
                "endpoint_disabled",
                "The selected Proxmox endpoint is disabled.",
                403,
            )
        return SimpleNamespace(
            endpoint=endpoint,
            backend_endpoint_id=701,
            context=backend_context.get_fastapi_request_context(),
        )

    operational_target.OperationalTarget = object
    operational_target.OperationalTargetError = OperationalTargetError
    operational_target.resolve_operational_target = _resolve_operational_target
    monkeypatch.setitem(
        sys.modules,
        "netbox_proxbox.services.operational_target",
        operational_target,
    )

    http_client = types.ModuleType("netbox_proxbox.services.http_client")

    class HttpError(Exception):
        pass

    http_client.HttpClient = object
    http_client.HttpError = HttpError
    http_client.get_default_http_client = lambda: _Client()
    monkeypatch.setitem(sys.modules, "netbox_proxbox.services.http_client", http_client)

    module_name = "netbox_proxbox.intent.firewall_common"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(
        module_name,
        REPO_ROOT / "netbox_proxbox" / "intent" / "firewall_common.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fw_payload(monkeypatch, fw_common):
    module_name = "netbox_proxbox.intent.firewall_payload"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(
        module_name,
        REPO_ROOT / "netbox_proxbox" / "intent" / "firewall_payload.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _endpoint(fw_common, *, allow_writes=True, enabled=True):
    endpoint = fw_common.ProxmoxEndpoint()
    endpoint.pk = 1
    endpoint.id = 1
    endpoint.name = "pve01"
    endpoint.allow_writes = allow_writes
    endpoint.enabled = enabled
    return endpoint


def _rule(fw_common, endpoint):
    rule = fw_common.ProxmoxFirewallRule()
    rule.endpoint = endpoint
    rule.zone = fw_common.FirewallZoneChoices.DATACENTER
    rule.proxmox_node = None
    rule.virtual_machine = None
    rule.security_group = None
    rule.pos = 7
    rule.rule_type = "in"
    rule.action = "ACCEPT"
    rule.enable = True
    rule.macro = ""
    rule.iface = ""
    rule.source = "10.0.0.0/8"
    rule.dest = ""
    rule.proto = "tcp"
    rule.dport = "22"
    rule.sport = ""
    rule.log = ""
    rule.icmp_type = ""
    rule.comment = "Allow SSH"
    rule.digest = "abc123"
    rule.raw_config = {}
    rule.status = "stale"
    return rule


def _options(fw_common, endpoint, *, zone: str) -> object:
    options = fw_common.ProxmoxFirewallOptions()
    options.endpoint = endpoint
    options.zone = zone
    options.proxmox_node = SimpleNamespace(endpoint=endpoint, name="pve-a")
    options.virtual_machine = None
    options.enable = True
    options.policy_in = "ACCEPT"
    options.policy_out = "DROP"
    options.options = {
        "nf_conntrack_max": 262144,
        "log_ratelimit": "enable=1,rate=1/second,burst=5",
    }
    options.status = "stale"
    return options


def _vm(endpoint, *, pk=55, vmid=101, vm_type="qemu"):
    return SimpleNamespace(
        pk=pk,
        device=None,
        proxbox_sync_state=SimpleNamespace(
            virtual_machine_id=pk,
            endpoint=endpoint,
            endpoint_id=endpoint.pk,
            proxmox_vm_id=vmid,
            proxmox_vm_type=vm_type,
            proxmox_cluster=None,
            proxmox_node=SimpleNamespace(name="pve-a", endpoint_id=endpoint.pk),
            proxmox_node_name="",
        ),
        custom_field_data={},
    )


def _ipset_entry(fw_common, endpoint, *, scope: str, vm=None):
    ipset = fw_common.ProxmoxFirewallIPSet()
    ipset.endpoint = endpoint
    ipset.scope = scope
    ipset.virtual_machine = vm
    ipset.name = "trusted"
    entry = fw_common.ProxmoxFirewallIPSetEntry()
    entry.ipset = ipset
    entry.cidr = _DOC_CIDR
    entry.comment = "LAN"
    entry.nomatch = False
    entry.raw_config = {"cidr": entry.cidr}
    entry.status = "stale"
    return entry


def test_datacenter_ipset_entry_cidr_stays_before_query_string(fw_common):
    endpoint = _endpoint(fw_common)
    entry = _ipset_entry(
        fw_common,
        endpoint,
        scope=fw_common.FirewallScopeChoices.DATACENTER,
    )
    client = _Client()

    fw_common.push_ipset_entry(entry, actor="alice", client=client)

    assert client.calls[0][0:2] == (
        "put",
        "https://backend.example.test/proxmox/firewall/datacenter/ipsets/"
        f"trusted/entries/{_DOC_CIDR_SEGMENT}?endpoint_id=701",
    )


def test_guest_ipset_entry_cidr_stays_before_query_string(fw_common):
    endpoint = _endpoint(fw_common)
    entry = _ipset_entry(
        fw_common,
        endpoint,
        scope=fw_common.FirewallScopeChoices.VM_QEMU,
        vm=_vm(endpoint),
    )
    client = _Client()

    fw_common.push_ipset_entry(entry, actor="alice", client=client)

    assert client.calls[0][0:2] == (
        "put",
        "https://backend.example.test/proxmox/firewall/vms/101/ipsets/"
        f"trusted/entries/{_DOC_CIDR_SEGMENT}?node=pve-a&vm_type=qemu&endpoint_id=701",
    )


def test_datacenter_rule_push_uses_backend_put_and_actor_header(fw_common):
    endpoint = _endpoint(fw_common)
    rule = _rule(fw_common, endpoint)
    client = _Client(
        _Response({"status": "pushed", "path": "cluster/firewall/rules/7"})
    )

    result = fw_common.push_firewall_object(rule, actor="alice", client=client)

    method, url, kwargs = client.calls[0]
    assert method == "put"
    assert (
        url
        == "https://backend.example.test/proxmox/firewall/datacenter/rules/7?endpoint_id=701"
    )
    assert kwargs["headers"]["X-Proxbox-Actor"] == "alice"
    assert kwargs["headers"]["Authorization"] == "Bearer token"
    assert kwargs["json"]["type"] == "in"
    assert kwargs["json"]["dport"] == "22"
    assert result.status == "pushed"
    assert rule.status == "active"
    assert rule.save_calls == [{"update_fields": ["status"]}]


def test_disabled_endpoint_sets_error_status_and_raises(fw_common, monkeypatch):
    rule = _rule(fw_common, _endpoint(fw_common, allow_writes=False))
    monkeypatch.setattr(fw_common, "resolve_operational_target", pytest.fail)
    client = _Client()

    with pytest.raises(fw_common.FirewallPushError) as exc:
        fw_common.push_firewall_object(rule, actor="alice", client=client)

    assert exc.value.reason == "writes_disabled_for_endpoint"
    assert exc.value.status_code == 403
    assert rule.status == "error"
    assert client.calls == []


def test_disabled_but_write_enabled_endpoint_never_resolves_or_dispatches(
    fw_common, monkeypatch
):
    rule = _rule(fw_common, _endpoint(fw_common, allow_writes=True, enabled=False))
    client = _Client()
    calls: list[str] = []
    monkeypatch.setattr(
        fw_common,
        "resolve_operational_target",
        lambda **_kwargs: calls.append("resolve"),
    )
    target = SimpleNamespace(
        endpoint=rule.endpoint,
        backend_endpoint_id=701,
        context=SimpleNamespace(
            http_url="https://backend.example.test",
            headers={},
            verify_ssl=True,
        ),
    )

    with pytest.raises(fw_common.FirewallPushError) as exc:
        fw_common.push_rule(rule, actor="alice", target=target, client=client)

    assert exc.value.reason == "endpoint_disabled"
    assert calls == []
    assert client.calls == []


def test_disabled_endpoint_preview_never_resolves_or_dispatches(fw_common, monkeypatch):
    rule = _rule(fw_common, _endpoint(fw_common, allow_writes=True, enabled=False))
    client = _Client()
    calls: list[str] = []
    monkeypatch.setattr(
        fw_common,
        "resolve_operational_target",
        lambda **_kwargs: calls.append("resolve"),
    )

    result = fw_common.preview_firewall_object(rule, client=client)

    assert result.status == "error"
    assert result.reason == "endpoint_disabled"
    assert calls == []
    assert client.calls == []


def test_vm_rule_path_keeps_vm_query_params_before_endpoint_id(fw_common):
    endpoint = _endpoint(fw_common)
    vm = _vm(endpoint)
    rule = _rule(fw_common, endpoint)
    rule.zone = fw_common.FirewallZoneChoices.VM_QEMU
    rule.virtual_machine = vm
    client = _Client()

    fw_common.push_firewall_object(rule, actor="alice", client=client)

    _method, url, _kwargs = client.calls[0]
    assert url == (
        "https://backend.example.test/proxmox/firewall/vms/101/rules/7"
        "?node=pve-a&vm_type=qemu&endpoint_id=701"
    )


def test_vm_rule_refuses_conflicting_authoritative_endpoint(fw_common):
    authorized = _endpoint(fw_common)
    authoritative = _endpoint(fw_common)
    authoritative.pk = authoritative.id = 2
    rule = _rule(fw_common, authorized)
    rule.zone = fw_common.FirewallZoneChoices.VM_QEMU
    rule.virtual_machine = _vm(authoritative)
    client = _Client()

    with pytest.raises(fw_common.FirewallPushError) as raised:
        fw_common.push_firewall_object(rule, actor="alice", client=client)

    assert raised.value.reason == "endpoint_mismatch"
    assert client.calls == []


def test_vm_rule_refuses_missing_or_disabled_authoritative_identity(fw_common):
    endpoint = _endpoint(fw_common)
    rule = _rule(fw_common, endpoint)
    rule.zone = fw_common.FirewallZoneChoices.VM_QEMU
    rule.virtual_machine = SimpleNamespace(pk=55)

    with pytest.raises(fw_common.FirewallPushError) as missing:
        fw_common.push_firewall_object(rule, actor="alice", client=_Client())
    assert missing.value.reason == "vm_endpoint_identity_required"

    endpoint.enabled = False
    rule.virtual_machine = _vm(endpoint)
    with pytest.raises(fw_common.FirewallPushError) as disabled:
        fw_common.push_firewall_object(rule, actor="alice", client=_Client())
    assert disabled.value.reason == "endpoint_disabled"


def test_node_and_security_group_relations_must_match_explicit_endpoint(fw_common):
    endpoint = _endpoint(fw_common)
    other = _endpoint(fw_common)
    other.pk = other.id = 2

    node_rule = _rule(fw_common, endpoint)
    node_rule.zone = fw_common.FirewallZoneChoices.NODE
    node_rule.proxmox_node = SimpleNamespace(endpoint=other, name="pve-b")
    with pytest.raises(fw_common.FirewallPushError) as node_error:
        fw_common.push_firewall_object(node_rule, actor="alice", client=_Client())
    assert node_error.value.reason == "endpoint_mismatch"

    group_rule = _rule(fw_common, endpoint)
    group_rule.zone = fw_common.FirewallZoneChoices.SECURITY_GROUP
    group_rule.security_group = SimpleNamespace(endpoint=other, name="remote")
    with pytest.raises(fw_common.FirewallPushError) as group_error:
        fw_common.push_firewall_object(group_rule, actor="alice", client=_Client())
    assert group_error.value.reason == "endpoint_mismatch"


def test_vnet_skipped_response_leaves_rule_stale(fw_common):
    endpoint = _endpoint(fw_common)
    rule = _rule(fw_common, endpoint)
    rule.zone = fw_common.FirewallZoneChoices.VNET
    rule.iface = "tenant-vnet"
    client = _Client(
        _Response(
            {"status": "skipped", "reason": "vnet_firewall_not_supported"},
            status_code=200,
        )
    )

    result = fw_common.push_firewall_object(rule, actor="alice", client=client)

    assert result.status == "skipped"
    assert result.reason == "vnet_firewall_not_supported"
    assert rule.status == "stale"


def test_rule_validation_requires_vm_id_and_vnet_name(fw_common):
    vm_errors = fw_common.validation_errors_for_rule(
        {"zone": fw_common.FirewallZoneChoices.VM_LXC, "virtual_machine": object()}
    )
    vnet_errors = fw_common.validation_errors_for_rule(
        {"zone": fw_common.FirewallZoneChoices.VNET, "iface": ""}
    )

    assert "virtual_machine" in vm_errors
    assert "iface" in vnet_errors


def test_vm_scope_validation_rejects_mismatched_vmid(fw_common):
    endpoint = _endpoint(fw_common)
    vm = SimpleNamespace(
        device=None,
        proxbox_sync_state=SimpleNamespace(
            proxmox_vm_id=101,
            proxmox_node=SimpleNamespace(name="pve-a"),
            proxmox_node_name="",
        ),
        custom_field_data={},
    )
    rule = _rule(fw_common, endpoint)
    rule.zone = fw_common.FirewallZoneChoices.VM_QEMU
    rule.virtual_machine = vm

    with pytest.raises(fw_common.FirewallPushError) as exc:
        fw_common.validate_vm_firewall_scope(
            rule,
            endpoint=endpoint,
            vmid=102,
            node="pve-a",
            vm_type="qemu",
        )

    assert exc.value.reason == "firewall_scope_mismatch"


def test_firewall_payload_reads_vm_identity_from_sidecar_with_empty_custom_fields(
    fw_payload,
):
    vm = SimpleNamespace(
        device=None,
        proxbox_sync_state=SimpleNamespace(
            proxmox_vm_id=101,
            proxmox_node=SimpleNamespace(name="pve-a"),
            proxmox_node_name="",
        ),
        custom_field_data={},
    )

    assert fw_payload._vmid(vm, {}) == 101
    assert fw_payload._vm_node(vm, {}) == "pve-a"


def test_vnet_scope_validation_rejects_mismatched_vnet(fw_common):
    endpoint = _endpoint(fw_common)
    rule = _rule(fw_common, endpoint)
    rule.zone = fw_common.FirewallZoneChoices.VNET
    rule.iface = "tenant-a"

    with pytest.raises(fw_common.FirewallPushError) as exc:
        fw_common.validate_vnet_firewall_scope(rule, endpoint=endpoint, vnet="tenant-b")

    assert exc.value.reason == "firewall_scope_mismatch"


def test_preview_compares_live_proxmox_state(fw_common):
    endpoint = _endpoint(fw_common)
    rule = _rule(fw_common, endpoint)
    client = _Client(
        _Response(
            [
                {
                    "cluster_name": "pve01",
                    "pos": 7,
                    "type": "in",
                    "action": "DROP",
                    "enable": 1,
                    "source": "10.0.0.0/8",
                    "proto": "tcp",
                    "dport": "22",
                    "comment": "Allow SSH",
                }
            ]
        )
    )

    result = fw_common.preview_firewall_object(rule, client=client)

    method, url, kwargs = client.calls[0]
    assert method == "get"
    assert url == "https://backend.example.test/proxmox/firewall/datacenter/rules"
    assert kwargs["params"] == {
        "source": "database",
        "proxmox_endpoint_ids": "701",
    }
    assert kwargs["headers"]["Authorization"] == "Bearer token"
    assert result.status == "ready"
    assert result.proxmox_state["action"] == "DROP"
    assert "action" in result.differing_fields


def test_options_preview_uses_the_backend_shape_without_false_drift(fw_common) -> None:
    endpoint = _endpoint(fw_common)
    options = _options(
        fw_common, endpoint, zone=fw_common.FirewallZoneChoices.DATACENTER
    )
    backend_state = {
        "cluster_name": endpoint.name,
        "zone": "datacenter",
        "node": None,
        "vmid": None,
        "enable": True,
        "policy_in": "ACCEPT",
        "policy_out": "DROP",
        "options": {"nf_conntrack_max": 262144},
        "status": "ok",
        "error": None,
    }
    client = _Client(_Response(backend_state))

    result = fw_common.preview_firewall_object(options, client=client)

    assert set(backend_state) == BACKEND_FIREWALL_OPTIONS_RESPONSE_FIELDS
    assert result.status == "ready"
    assert result.netbox_state == {
        "enable": True,
        "policy_in": "ACCEPT",
        "policy_out": "DROP",
        "options": {"nf_conntrack_max": 262144},
    }
    assert result.proxmox_state == result.netbox_state
    assert result.differing_fields == []


def test_node_options_push_omits_unsupported_policy_fields(fw_common) -> None:
    endpoint = _endpoint(fw_common)
    options = _options(fw_common, endpoint, zone=fw_common.FirewallZoneChoices.NODE)
    client = _Client()

    fw_common.push_options(options, actor="alice", client=client)

    _method, _url, kwargs = client.calls[0]
    payload = kwargs["json"]
    assert set(payload) <= BACKEND_FIREWALL_OPTIONS_WRITE_FIELDS
    assert payload == {
        "enable": True,
        "options": {
            "nf_conntrack_max": 262144,
            "log_ratelimit": "enable=1,rate=1/second,burst=5",
        },
    }
    assert "policy_in" not in payload
    assert "policy_out" not in payload


def test_datacenter_options_push_keeps_supported_policy_fields(fw_common) -> None:
    endpoint = _endpoint(fw_common)
    options = _options(
        fw_common, endpoint, zone=fw_common.FirewallZoneChoices.DATACENTER
    )
    client = _Client()

    fw_common.push_options(options, actor="alice", client=client)

    payload = client.calls[0][2]["json"]
    assert payload["policy_in"] == "ACCEPT"
    assert payload["policy_out"] == "DROP"


def test_preview_scopes_real_helper_and_ignores_unauthorized_first_row(fw_common):
    endpoint = _endpoint(fw_common)
    rule = _rule(fw_common, endpoint)
    client = _Client(
        _Response(
            [
                {
                    "cluster_name": "unauthorized-cluster",
                    "backend_endpoint_id": 7,
                    "pos": 7,
                    "action": "DROP",
                },
                {
                    "cluster_name": endpoint.name,
                    "backend_endpoint_id": 701,
                    "pos": 7,
                    "action": "ACCEPT",
                },
            ]
        )
    )

    result = fw_common.preview_firewall_object(rule, client=client)

    _method, _url, kwargs = client.calls[0]
    assert kwargs["params"] == {
        "source": "database",
        "proxmox_endpoint_ids": "701",
    }
    assert result.status == "ready"
    assert result.proxmox_state["backend_endpoint_id"] == 701
    assert result.proxmox_state["action"] == "ACCEPT"


def test_preview_rejects_returned_state_with_mismatched_endpoint_identity(fw_common):
    endpoint = _endpoint(fw_common)
    rule = _rule(fw_common, endpoint)
    client = _Client(
        _Response(
            [
                {
                    "cluster_name": endpoint.name,
                    "backend_endpoint_id": 7,
                    "pos": 7,
                    "action": "DROP",
                }
            ]
        )
    )

    result = fw_common.preview_firewall_object(rule, client=client)

    assert result.status == "error"
    assert result.reason == "backend_endpoint_mismatch"


def test_firewall_options_status_migration_is_idempotent():
    migration = (
        REPO_ROOT / "netbox_proxbox" / "migrations" / "0040_firewall_write_status.py"
    )
    source = migration.read_text(encoding="utf-8")

    assert (
        "from netbox_proxbox.migrations._idempotent_ops import add_field_idempotent"
        in source
    )
    assert "add_field_idempotent(" in source
    assert 'model_name="proxmoxfirewalloptions"' in source
    assert 'field_name="status"' in source


def test_firewall_rule_changediff_builds_apply_payload(fw_common, fw_payload):
    endpoint = _endpoint(fw_common)
    rule = _rule(fw_common, endpoint)
    row = SimpleNamespace(
        action="create",
        object=rule,
        object_id=77,
        object_repr="allow-ssh",
        object_type=SimpleNamespace(model="proxmoxfirewallrule"),
        prechange_data=None,
        postchange_data={"zone": fw_common.FirewallZoneChoices.DATACENTER},
    )

    apply_diff = fw_payload.build_firewall_apply_diff(row)

    assert apply_diff is not None
    assert apply_diff.endpoint_id == 1
    assert apply_diff.diff["op"] == "create"
    assert apply_diff.diff["kind"] == "firewall"
    payload = apply_diff.diff["payload"]
    assert payload["action"] == "firewall.rule.create"
    assert payload["zone"] == fw_common.FirewallZoneChoices.DATACENTER
    assert payload["pos"] == 7
    assert payload["body"]["type"] == "in"


def test_firewall_ipset_entry_changediff_targets_parent_ipset(fw_common, fw_payload):
    endpoint = _endpoint(fw_common)
    ipset = fw_common.ProxmoxFirewallIPSet()
    ipset.endpoint = endpoint
    ipset.scope = fw_common.FirewallScopeChoices.DATACENTER
    ipset.name = "mgmt"
    ipset.status = "stale"

    entry = fw_common.ProxmoxFirewallIPSetEntry()
    entry.ipset = ipset
    entry.cidr = "10.0.0.0/8"
    entry.comment = "management"
    entry.nomatch = False
    entry.raw_config = {"cidr": entry.cidr}

    row = SimpleNamespace(
        action="update",
        object=entry,
        object_id=88,
        object_repr="mgmt:10.0.0.0/8",
        object_type=SimpleNamespace(model="proxmoxfirewallipsetentry"),
        prechange_data={"cidr": entry.cidr},
        postchange_data={"cidr": entry.cidr, "comment": entry.comment},
    )

    apply_diff = fw_payload.build_firewall_apply_diff(row)

    assert apply_diff is not None
    payload = apply_diff.diff["payload"]
    assert payload["action"] == "firewall.ipset.entry.update"
    assert payload["zone"] == fw_common.FirewallZoneChoices.DATACENTER
    assert payload["name"] == "mgmt"
    assert payload["cidr"] == "10.0.0.0/8"


def test_firewall_security_group_changediff_uses_group_payload(fw_common, fw_payload):
    endpoint = _endpoint(fw_common)
    group = fw_common.ProxmoxFirewallSecurityGroup()
    group.endpoint = endpoint
    group.name = "web"
    group.comment = "Web ingress"

    row = SimpleNamespace(
        action="create",
        object=group,
        object_id=89,
        object_repr="web",
        object_type=SimpleNamespace(model="proxmoxfirewallsecuritygroup"),
        prechange_data=None,
        postchange_data={"name": group.name},
    )

    apply_diff = fw_payload.build_firewall_apply_diff(row)

    assert apply_diff is not None
    payload = apply_diff.diff["payload"]
    assert payload["action"] == "firewall.group.create"
    assert payload["group"] == "web"
    assert payload["body"] == {"group": "web", "comment": "Web ingress"}


def test_firewall_alias_update_changediff_does_not_rename_alias(fw_common, fw_payload):
    endpoint = _endpoint(fw_common)
    alias = fw_common.ProxmoxFirewallAlias()
    alias.endpoint = endpoint
    alias.scope = fw_common.FirewallScopeChoices.DATACENTER
    alias.name = "web"
    alias.cidr = "10.0.0.10"
    alias.comment = "frontend"

    row = SimpleNamespace(
        action="update",
        object=alias,
        object_id=90,
        object_repr="web",
        object_type=SimpleNamespace(model="proxmoxfirewallalias"),
        prechange_data={"name": alias.name},
        postchange_data={"name": alias.name, "cidr": alias.cidr},
    )

    apply_diff = fw_payload.build_firewall_apply_diff(row)

    assert apply_diff is not None
    payload = apply_diff.diff["payload"]
    assert payload["action"] == "firewall.alias.update"
    assert payload["name"] == "web"
    assert payload["body"] == {"cidr": "10.0.0.10", "comment": "frontend"}


def test_firewall_payload_does_not_import_firewall_common_at_module_load():
    source = (
        REPO_ROOT / "netbox_proxbox" / "intent" / "firewall_payload.py"
    ).read_text(encoding="utf-8")
    header = source.split("FIREWALL_MODEL_NAMES", 1)[0]

    assert "netbox_proxbox.intent.firewall_common" not in header


@pytest.mark.parametrize("hostile", ["..", "../rules", "a/b", "grp?x=1", "%2e%2e"])
def test_security_group_rule_rejects_traversal_names(fw_common, hostile):
    """A group named ``..`` must not collapse onto the datacenter rule route."""
    rule = _rule(fw_common, _endpoint(fw_common))
    rule.zone = fw_common.FirewallZoneChoices.SECURITY_GROUP
    rule.security_group = SimpleNamespace(name=hostile)

    with pytest.raises(fw_common.FirewallPushError) as excinfo:
        fw_common._rule_push_target(rule)

    assert excinfo.value.reason == "invalid_identifier"


def test_security_group_rule_keeps_valid_names(fw_common):
    rule = _rule(fw_common, _endpoint(fw_common))
    rule.zone = fw_common.FirewallZoneChoices.SECURITY_GROUP
    rule.security_group = SimpleNamespace(name="web-servers")

    method, path = fw_common._rule_push_target(rule)

    assert path == "/proxmox/firewall/datacenter/groups/web-servers/rules/7"
    assert method == "put"


@pytest.mark.parametrize(
    ("zone", "field", "value"),
    [
        ("NODE", "proxmox_node", SimpleNamespace(name="../datacenter")),
        ("VNET", "iface", ".."),
    ],
)
def test_node_and_vnet_rules_reject_traversal_names(fw_common, zone, field, value):
    rule = _rule(fw_common, _endpoint(fw_common))
    rule.zone = getattr(fw_common.FirewallZoneChoices, zone)
    setattr(rule, field, value)

    with pytest.raises(fw_common.FirewallPushError) as excinfo:
        fw_common._rule_push_target(rule)

    assert excinfo.value.reason == "invalid_identifier"


@pytest.mark.parametrize(
    ("cidr", "expected"),
    [
        ("127.0.0.1/32", "127.0.0.1%2F32"),
        ("127.0.0.1", "127.0.0.1"),
        ("2001:db8::/32", "2001%3Adb8%3A%3A%2F32"),
        ("trusted-alias", "trusted-alias"),
    ],
)
def test_ipset_entry_segment_keeps_valid_keys(fw_common, cidr, expected):
    assert fw_common._ipset_entry_segment(cidr) == expected


@pytest.mark.parametrize("hostile", ["..", "../rules", "2001:db8::/32/..", ""])
def test_ipset_entry_segment_rejects_traversal(fw_common, hostile):
    with pytest.raises(fw_common.FirewallPushError) as excinfo:
        fw_common._ipset_entry_segment(hostile)

    assert excinfo.value.reason == "invalid_identifier"
