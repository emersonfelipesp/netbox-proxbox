"""Forms for plugin-level ProxBox settings."""

import json
import re
from decimal import Decimal
from pathlib import PurePosixPath
from django import forms

try:
    from django.views.decorators.debug import sensitive_variables
except ImportError:  # pragma: no cover - stubbed Django in focused tests

    def sensitive_variables(*_variables: str):  # type: ignore[no-redef]
        """Fallback no-op decorator when Django's debug helpers are absent."""
        return lambda function: function


from dcim.models import DeviceRole
from utilities.forms.fields import DynamicModelChoiceField

from netbox_proxbox.choices import (
    CredentialStorageBackendChoices,
    SyncModeChoices,
    VMInterfaceSyncStrategyChoices,
)
from netbox_proxbox.constants import (
    OVERWRITE_DEFAULTS,
    OVERWRITE_FIELDS,
    SYNC_JOB_TIMEOUT_DEFAULT,
    SYNC_JOB_TIMEOUT_MAX,
    SYNC_JOB_TIMEOUT_MIN,
    SYNC_MODE_FIELDS,
)
from netbox_proxbox.forms.widgets import BootstrapCheckboxFormMixin
from netbox_proxbox.models.plugin_settings import (
    BRANCH_ON_CONFLICT_CHOICES,
    CEPH_POLL_INTERVAL_TIMEOUT_ERROR,
    DEFAULT_BACKEND_LOG_FILE_PATH,
    NETBOX_TO_PROXMOX_TYPED_PHRASE,
    RECONCILIATION_ENGINE_CHOICES,
)
from netbox_proxbox.validators import validate_global_node_device_name_template


def _sync_mode_choice_options(
    *, include_inherit: bool = False
) -> tuple[tuple[str, str], ...]:
    choices = tuple(
        (value, str(label)) for value, label, _color in SyncModeChoices.CHOICES
    )
    if include_inherit:
        return (("", "Inherit global setting"), *choices)
    return choices


def _parse_tenant_regex_rules(
    raw: object,
    *,
    allow_none: bool,
) -> list[dict] | None:
    """Validate and normalize tenant regex rules.

    When ``allow_none`` is True, empty/whitespace input returns ``None``
    (the per-endpoint "inherit" sentinel). Otherwise empty input returns
    ``[]`` (the global "no rules configured" state).

    Each rule must be an object with non-empty string ``pattern`` and
    ``tenant_slug``. ``pattern`` must compile as a regex. ``tenant_slug``
    must reference an existing ``tenancy.Tenant``. ``label`` is optional.
    Duplicate patterns are rejected.
    """
    if isinstance(raw, list):
        rules = raw
    else:
        text = (raw or "").strip() if isinstance(raw, str) else ""
        if not text:
            return None if allow_none else []
        try:
            rules = json.loads(text)
        except json.JSONDecodeError as exc:
            raise forms.ValidationError(f"Invalid JSON: {exc}") from exc

    if not isinstance(rules, list):
        raise forms.ValidationError("Expected a JSON list of rule objects.")
    if allow_none and rules == []:
        # Explicit "override with empty" stays as [], distinct from None.
        return []

    from tenancy.models import Tenant

    errors: list[str] = []
    cleaned: list[dict] = []
    seen: set[str] = set()
    for i, rule in enumerate(rules, start=1):
        if not isinstance(rule, dict):
            errors.append(f"Rule #{i}: must be an object.")
            continue
        pattern = rule.get("pattern")
        slug = rule.get("tenant_slug")
        if not isinstance(pattern, str) or not pattern:
            errors.append(f"Rule #{i}: 'pattern' must be a non-empty string.")
            continue
        if not isinstance(slug, str) or not slug:
            errors.append(f"Rule #{i}: 'tenant_slug' must be a non-empty string.")
            continue
        try:
            re.compile(pattern)
        except re.error as exc:
            errors.append(f"Rule #{i}: invalid regex {pattern!r} — {exc}.")
            continue
        rule_ok = True
        if not Tenant.objects.filter(slug=slug).exists():
            errors.append(f"Rule #{i}: tenant slug '{slug}' does not exist.")
            rule_ok = False
        if pattern in seen:
            errors.append(f"Rule #{i}: duplicate pattern '{pattern}'.")
            rule_ok = False
        seen.add(pattern)
        if rule_ok:
            entry: dict = {"pattern": pattern, "tenant_slug": slug}
            label = rule.get("label")
            if isinstance(label, str) and label:
                entry["label"] = label
            cleaned.append(entry)
    if errors:
        raise forms.ValidationError(errors)
    return cleaned


def _resolve_current_storage_backend(
    explicit: object | None,
    initial: dict[str, object],
) -> str:
    """Return the stored storage selection the settings form was opened with."""
    if explicit is None:
        explicit = initial.get("credential_storage_backend")
    return str(explicit or "")


class ProxboxPluginSettingsForm(BootstrapCheckboxFormMixin, forms.Form):
    """Toggle behavior flags that affect proxbox-api sync requests."""

    use_guest_agent_interface_name = forms.BooleanField(
        required=False,
        label="Use QEMU guest-agent interface names",
        help_text=(
            "DEPRECATED (used only under the legacy_rename strategy): "
            "When enabled, synced VM interface names prefer guest-agent names "
            "when they are available."
        ),
    )
    vm_interface_sync_strategy = forms.ChoiceField(
        required=False,
        choices=tuple(
            (value, str(label))
            for value, label, _color in VMInterfaceSyncStrategyChoices.CHOICES
        ),
        initial=VMInterfaceSyncStrategyChoices.GUEST_OS_MODEL,
        label="VM interface sync strategy",
        help_text=(
            "Default guest_os_model keeps Proxmox netX NICs as core VMInterface rows "
            "and writes guest OS names to GuestVMInterface rows. legacy_rename keeps "
            "the older single-interface rename behavior."
        ),
    )
    node_device_name_template = forms.CharField(
        required=True,
        max_length=128,
        initial="{node}",
        label="Node device name template",
        help_text=(
            "NetBox Device name template for Proxmox nodes. Supported placeholders: "
            "{node}, {cluster}, {cluster_slug}, and {endpoint}."
        ),
    )

    proxbox_fetch_max_concurrency = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=64,
        initial=8,
        label="Proxmox fetch max concurrency",
        help_text=(
            "Maximum number of parallel Proxmox fetch operations per sync stage. "
            "Use lower values to reduce backend/API pressure."
        ),
    )

    ignore_ipv6_link_local_addresses = forms.BooleanField(
        required=False,
        label="Ignore IPv6 link-local addresses",
        help_text=(
            "When enabled, IPv6 link-local addresses (fe80::/64) are ignored during "
            "VM interface IP address selection. Disable only if you need link-local addresses included."
        ),
    )
    ensure_netbox_objects = forms.BooleanField(
        required=False,
        label="Ensure NetBox supporting objects on startup",
        help_text=(
            "When enabled, proxbox-api runs an idempotent NetBox-side bootstrap pass "
            "on each process startup that ensures the supporting objects the plugin "
            "requires (cluster type, device roles, manufacturer, device type, VM type, "
            "custom fields, discovery tags) exist. Disable to leave hand-curated "
            "NetBox installs untouched."
        ),
    )
    delete_orphans = forms.BooleanField(
        required=False,
        label="Delete orphan VMs",
        help_text=(
            "When enabled, full-update runs will delete Proxbox-discovered VMs "
            "that were not touched by the current sync run. Review the full-update "
            "dry-run preview before enabling in production."
        ),
    )
    primary_ip_preference = forms.ChoiceField(
        required=True,
        choices=(("ipv4", "Prefer IPv4"), ("ipv6", "Prefer IPv6")),
        initial="ipv4",
        label="Primary IP preference",
        help_text="Preferred IP family when Proxbox selects the VM primary IP.",
    )
    netbox_max_concurrent = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=32,
        initial=1,
        label="NetBox max concurrent requests",
        help_text="Maximum simultaneous in-flight requests to NetBox API. Increase carefully.",
    )
    netbox_timeout = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=3600,
        initial=120,
        label="NetBox client timeout (seconds)",
        help_text="Timeout for proxbox-api → NetBox HTTP requests.",
    )
    netbox_write_concurrency = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=64,
        initial=8,
        label="NetBox write concurrency",
        help_text="Maximum concurrent NetBox write operations (creates/updates).",
    )
    proxmox_fetch_concurrency = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=64,
        initial=8,
        label="Proxmox fetch concurrency",
        help_text="Maximum concurrent Proxmox read operations during sync.",
    )
    session_acquire_concurrency = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=64,
        initial=8,
        label="Session acquire concurrency",
        help_text=(
            "Maximum concurrent Proxmox session opens during partial "
            "multi-endpoint acquisition."
        ),
    )
    netbox_max_retries = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=20,
        initial=5,
        label="NetBox max retries",
        help_text="Maximum retry attempts for transient NetBox API failures.",
    )
    netbox_retry_delay = forms.DecimalField(
        required=True,
        min_value=0,
        max_value=60,
        initial="2.00",
        label="NetBox retry delay (seconds)",
        help_text="Base delay in seconds for exponential back-off between retries.",
    )
    netbox_get_cache_ttl = forms.DecimalField(
        required=True,
        min_value=0,
        max_value=3600,
        initial="60.00",
        label="NetBox GET cache TTL (seconds)",
        help_text="How long to cache NetBox GET responses. Set to 0 to disable caching.",
    )
    netbox_get_cache_max_entries = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=1_000_000,
        initial=4096,
        label="NetBox GET cache max entries",
        help_text="Max number of NetBox GET cache entries before LRU eviction.",
    )
    netbox_get_cache_max_bytes = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=10_737_418_240,
        initial=52_428_800,
        label="NetBox GET cache max bytes",
        help_text="Max total bytes of the NetBox GET cache (default 50 MiB).",
    )
    bulk_batch_size = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=1000,
        initial=50,
        label="Bulk batch size",
        help_text="Number of records per batch in bulk create/update operations.",
    )
    bulk_batch_delay_ms = forms.IntegerField(
        required=True,
        min_value=0,
        max_value=10000,
        initial=500,
        label="Bulk batch delay (ms)",
        help_text="Milliseconds to wait between bulk batches to avoid overwhelming NetBox.",
    )
    backup_batch_size = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=1000,
        initial=5,
        label="Backup batch size",
        help_text="Number of VM backup records processed per batch during backup sync.",
    )
    backup_batch_delay_ms = forms.IntegerField(
        required=True,
        min_value=0,
        max_value=10000,
        initial=200,
        label="Backup batch delay (ms)",
        help_text="Milliseconds to wait between backup batches.",
    )
    vm_sync_max_concurrency = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=64,
        initial=4,
        label="VM sync max concurrency",
        help_text="Maximum number of VMs synced in parallel during a full update.",
    )
    sync_job_timeout = forms.IntegerField(
        required=True,
        min_value=SYNC_JOB_TIMEOUT_MIN,
        max_value=SYNC_JOB_TIMEOUT_MAX,
        initial=SYNC_JOB_TIMEOUT_DEFAULT,
        label="Synchronization job timeout (seconds)",
        help_text=(
            "RQ wall-clock limit for a complete synchronization job. Increase this "
            "for large estates whose valid syncs exceed two hours. Applies only to "
            "jobs enqueued after the setting is saved."
        ),
    )
    interface_batch_size = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=1000,
        initial=5,
        label="Interface batch size",
        help_text=(
            "Number of VM interfaces (and their IPs, subnets, VLANs) synced per batch. "
            "Large VMs (50+ interfaces) may timeout if synced all at once; batching "
            "prevents overwhelming NetBox with concurrent API calls."
        ),
    )
    interface_batch_delay_ms = forms.IntegerField(
        required=True,
        min_value=0,
        max_value=10000,
        initial=100,
        label="Interface batch delay (ms)",
        help_text="Milliseconds to wait between interface batches to throttle NetBox load.",
    )
    reconciliation_engine = forms.ChoiceField(
        required=True,
        choices=RECONCILIATION_ENGINE_CHOICES,
        initial="python",
        label="VM reconciliation engine",
        help_text=(
            "Choose how proxbox-api builds VM operation queues. Python is the safe "
            "default; compare validates Rust parity while returning Python output; "
            "rust requires proxbox-reconcile-rs or a PyO3-enabled backend image."
        ),
    )
    reconciliation_compare_strict = forms.BooleanField(
        required=False,
        label="Strict Rust comparison",
        help_text=(
            "Only applies to compare mode. When enabled, a Rust/Python mismatch fails "
            "the sync instead of only logging the mismatch."
        ),
    )
    custom_fields_request_delay = forms.DecimalField(
        required=False,
        min_value=0,
        max_value=60,
        initial="0.00",
        label="Custom fields request delay (seconds)",
        help_text=(
            "Reserved for compatibility. Stored and exposed on the API, but neither "
            "netbox-proxbox nor proxbox-api consumes this value today; it has no effect."
        ),
    )
    backend_log_file_path = forms.CharField(
        required=True,
        max_length=255,
        initial=DEFAULT_BACKEND_LOG_FILE_PATH,
        label="Backend log file path",
        help_text=(
            "Absolute file path for proxbox-api rotated log archive output "
            "(for example /var/log/proxbox.log). Takes effect after proxbox-api restart."
        ),
    )
    debug_cache = forms.BooleanField(
        required=False,
        label="Debug cache logging",
        help_text=(
            "When enabled, proxbox-api emits verbose log entries for NetBox GET cache "
            "hits, misses, and evictions."
        ),
    )
    expose_internal_errors = forms.BooleanField(
        required=False,
        label="Expose internal errors",
        help_text=(
            "When enabled, proxbox-api includes internal exception details in HTTP error "
            "responses. Leave disabled in production."
        ),
    )
    netbox_openapi_persist = forms.BooleanField(
        required=False,
        label="Persist NetBox OpenAPI schema to disk",
        help_text=(
            "When enabled (default), proxbox-api caches the resolved NetBox OpenAPI schema "
            "on disk. Disable to run schema resolution fully in-memory and never write to "
            "the filesystem. The PROXBOX_NETBOX_OPENAPI_PERSIST environment variable "
            "overrides this setting."
        ),
    )
    parse_description_metadata = forms.BooleanField(
        required=False,
        label="Parse description metadata",
        help_text=(
            "When enabled, proxbox-api reads each Proxmox object's description for a "
            'fenced "netbox-metadata" JSON block and applies the parsed PK ids to the '
            "matching NetBox fields. Per-field overwrite_* flags still gate keys they "
            "cover. Disabled by default."
        ),
    )
    embed_description_metadata = forms.BooleanField(
        required=False,
        label="Embed description metadata",
        help_text=(
            "When enabled, intent-direction create/update writes to Proxmox append a "
            'fenced "netbox-metadata" JSON block of NetBox FK ids (role, tenant, site, '
            "platform, cluster, device) to the Proxmox object's description. Pairs "
            "with parse_description_metadata to round-trip NetBox metadata through "
            "Proxmox without drift. Disabled by default."
        ),
    )
    ssrf_protection_enabled = forms.BooleanField(
        required=False,
        label="Enable SSRF protection",
        help_text=(
            "When enabled, validates that endpoints do not point to reserved or internal IP addresses. "
            "Disable only in trusted environments."
        ),
    )
    allow_private_ips = forms.BooleanField(
        required=False,
        label="Allow private IP addresses",
        help_text=(
            "When enabled, allows endpoints with private IP addresses (10.0.0.0/8, "
            "172.16.0.0/12, 192.168.0.0/16). Recommended for on-premises deployments."
        ),
    )
    additional_allowed_ip_ranges = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "cols": 40}),
        label="Additional allowed IP CIDR ranges",
        help_text=(
            "One CIDR range per line (e.g., 10.30.0.0/16). IPs in these ranges are always allowed, "
            "regardless of other SSRF settings."
        ),
    )
    explicitly_blocked_ip_ranges = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "cols": 40}),
        label="Explicitly blocked IP CIDR ranges",
        help_text=(
            "One CIDR range per line. IPs in these ranges are always blocked, "
            "even if they match allowed ranges above."
        ),
    )
    encryption_enabled = forms.BooleanField(
        required=False,
        label="Enable credential encryption",
        help_text=(
            "Enable netbox-proxbox encryption for plugin-owned credentials stored "
            "in the NetBox database. This does not configure proxbox-api encryption."
        ),
    )
    encryption_key = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.PasswordInput(render_value=False),
        label="Encryption key",
        help_text=(
            "Fernet key for plugin-owned ciphertext in NetBox when credential "
            "storage backend is legacy encrypted. Once ciphertext exists, use "
            "the verified rotation workflow below; ordinary settings cannot "
            "clear or replace this key."
        ),
    )
    credential_storage_backend = forms.ChoiceField(
        required=False,
        choices=[("", "Automatic (enabled plugins)")]
        + [
            (value, label)
            for value, label, *_ in CredentialStorageBackendChoices.CHOICES
        ],
        label="Credential storage backend",
        help_text=(
            "Default storage for Proxmox API tokens, passwords, and SSH secrets. "
            "Automatic uses OpenBao when netbox-openbao is enabled and legacy "
            "Fernet otherwise. Explicit selections never fall back. "
            "OpenBao is recommended for Write mode."
        ),
    )
    openbao_policy_slug = forms.SlugField(
        required=True,
        max_length=100,
        initial="proxbox",
        label="OpenBao policy slug",
        help_text=(
            "Exact CredentialPolicy slug on the default OpenBao SecretEngine. "
            "No other policy is selected when it is missing."
        ),
    )
    openbao_service_username = forms.CharField(
        required=False,
        max_length=150,
        label="OpenBao service username",
        help_text=(
            "Optional NetBox user for automated OpenBao credential reveal during "
            "backend sync and background jobs."
        ),
    )

    @sensitive_variables()
    def clean_encryption_key(self) -> str:
        """Accept only canonical Fernet keys when a new key is entered."""
        from netbox_proxbox.utils.encryption import (
            EncryptionKeyInvalid,
            require_canonical_fernet_key,
        )

        value = (self.cleaned_data.get("encryption_key") or "").strip()
        if value:
            try:
                require_canonical_fernet_key(value)
            except EncryptionKeyInvalid as exc:
                raise forms.ValidationError(str(exc)) from None
        return value

    def clean_credential_storage_backend(self) -> str:
        """Reject an unavailable backend or a switch that strands OpenBao state."""
        value = str(self.cleaned_data.get("credential_storage_backend") or "")
        from netbox_proxbox.integrations.openbao import (
            validate_settings_storage_transition,
            validate_storage_backend_selection,
        )

        try:
            validate_storage_backend_selection(
                value,
                current=self._current_storage_backend,
            )
            validate_settings_storage_transition(value)
        except forms.ValidationError as exc:
            raise forms.ValidationError(exc.messages[0]) from exc
        return value

    def clean_vm_interface_sync_strategy(self) -> str:
        """Default omitted legacy settings posts to the additive strategy."""
        return (
            self.cleaned_data.get("vm_interface_sync_strategy")
            or VMInterfaceSyncStrategyChoices.GUEST_OS_MODEL
        )

    def clean_node_device_name_template(self) -> str:
        value = str(self.cleaned_data["node_device_name_template"] or "").strip()
        validate_global_node_device_name_template(value)
        return value

    proxmox_timeout = forms.IntegerField(
        required=True,
        min_value=1,
        max_value=300,
        initial=5,
        label="Proxmox API timeout (seconds)",
        help_text="Default timeout in seconds for Proxmox API requests. Individual endpoints can override this.",
    )
    proxmox_max_retries = forms.IntegerField(
        required=True,
        min_value=0,
        max_value=20,
        initial=0,
        label="Proxmox max retries",
        help_text="Default max retry attempts for transient Proxmox API failures (GET/HEAD only). Individual endpoints can override this.",
    )
    proxmox_retry_backoff = forms.DecimalField(
        required=True,
        min_value=0,
        max_value=30,
        initial="0.50",
        label="Proxmox retry back-off (seconds)",
        help_text="Default exponential back-off base delay in seconds between Proxmox retries. Individual endpoints can override this.",
    )
    ceph_task_timeout = forms.DecimalField(
        required=True,
        min_value=Decimal("1.00"),
        max_value=Decimal("3600.00"),
        initial="300.00",
        decimal_places=2,
        max_digits=6,
        label="Ceph task timeout (seconds)",
        help_text=(
            "Maximum time proxbox-api waits for a submitted Proxmox Ceph task "
            "to reach a terminal state."
        ),
    )
    ceph_task_poll_interval = forms.DecimalField(
        required=True,
        min_value=Decimal("0.10"),
        max_value=Decimal("60.00"),
        initial="1.00",
        decimal_places=2,
        max_digits=6,
        label="Ceph task polling interval (seconds)",
        help_text=(
            "Delay between proxbox-api status checks for an active Proxmox Ceph task. "
            "This interval must not exceed the task timeout."
        ),
    )
    ceph_run_lease_seconds = forms.DecimalField(
        required=True,
        min_value=Decimal("1.00"),
        max_value=Decimal("3600.00"),
        initial="360.00",
        decimal_places=2,
        max_digits=6,
        label="Ceph operation lease (seconds)",
        help_text=(
            "Durable lease duration captured when a Ceph operation run starts. "
            "proxbox-api renews it independently from provider task polling."
        ),
    )
    default_role_qemu = DynamicModelChoiceField(
        queryset=DeviceRole.objects.all(),
        required=False,
        query_params={"vm_role": "true"},
        label="Default QEMU VM role",
        help_text=(
            "Plugin-global default role applied to newly synced QEMU virtual machines. "
            "Per-endpoint and per-node overrides take precedence."
        ),
    )
    default_role_lxc = DynamicModelChoiceField(
        queryset=DeviceRole.objects.all(),
        required=False,
        query_params={"vm_role": "true"},
        label="Default LXC container role",
        help_text=(
            "Plugin-global default role applied to newly synced LXC containers. "
            "Per-endpoint and per-node overrides take precedence."
        ),
    )
    enable_tenant_name_regex = forms.BooleanField(
        required=False,
        label="Enable tenant assignment by VM-name regex",
        help_text=(
            "When enabled, sync resolves a NetBox Tenant for VMs by matching the VM "
            "name against the rules below. Disabled by default. Existing tenant "
            "assignments are never overwritten."
        ),
    )
    tenant_name_regex_rules = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 6, "cols": 60}),
        label="Tenant name regex rules (JSON)",
        help_text=(
            "JSON list of {pattern, tenant_slug, [label]} objects. First match wins; "
            "order more specific patterns first. Patterns are compiled and tenant "
            "slugs are verified on save."
        ),
    )
    enable_tenant_tag_assignment = forms.BooleanField(
        required=False,
        label="Enable tenant assignment by tags",
        help_text=(
            "When enabled, sync assigns a tenant to VMs carrying both the "
            "cloud-customer marker tag and exactly one tenant-<slug> tag. Existing "
            "tenant assignments are never overwritten."
        ),
    )
    enable_tenant_from_cluster = forms.BooleanField(
        required=False,
        label="Enable tenant assignment from cluster",
        help_text=(
            "When enabled, sync assigns a tenant to VMs from the VM cluster's tenant "
            "after regex and tag assignment leave the VM tenant empty. Existing "
            "tenant assignments are never overwritten."
        ),
    )
    cloud_network_lock_enabled = forms.BooleanField(
        required=False,
        label="Enable cloud customer network lock",
        help_text=(
            "When enabled, cloud provisioning integrations use the configured customer "
            "network as the authoritative NetBox source for instance networking."
        ),
    )
    storage_download_allowed_hosts = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "cols": 60}),
        label="Storage download allowed hosts",
        help_text=(
            "Exact trusted vendor hostnames, one per line. Downloads use HTTPS port "
            "443 only. An empty list denies every download; do not allow hosts with "
            "open redirects."
        ),
    )
    cloud_customer_prefix_id = forms.IntegerField(
        required=False,
        min_value=1,
        label="Cloud customer Prefix ID",
        help_text=(
            "NetBox IPAM Prefix primary key designated as the cloud customer network. "
            "Populate this with the ensure_cloud_customer_network management command."
        ),
    )
    cloud_customer_bridge = forms.CharField(
        required=True,
        max_length=64,
        initial="vmbr1",
        label="Cloud customer bridge",
        help_text="Proxmox bridge name used for cloud customer interfaces.",
    )
    cloud_customer_vlan_tag = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=4094,
        label="Cloud customer VLAN tag",
        help_text=(
            "VLAN tag associated with the cloud customer network. Leave blank until "
            "an operator designates the network."
        ),
    )
    cloud_customer_gateway = forms.CharField(
        required=False,
        max_length=64,
        label="Cloud customer gateway",
        help_text="Gateway address for the configured cloud customer network.",
    )
    branching_enabled = forms.BooleanField(
        required=False,
        label="Branching-enabled sync (Proxmox → NetBox)",
        help_text=(
            "When enabled, every Proxbox sync job creates a fresh netbox-branching "
            "branch, runs the sync on that branch, and merges it back into main on "
            "success. Requires netbox_branching to be installed and listed last in "
            "PLUGINS."
        ),
    )
    branch_name_prefix = forms.CharField(
        required=True,
        max_length=64,
        initial="proxbox-sync",
        label="Branch name prefix",
        help_text=(
            "Prefix used when auto-creating a NetBox branch per sync job "
            "(e.g. proxbox-sync-<job_id>-<timestamp>)."
        ),
    )
    branch_on_conflict = forms.ChoiceField(
        required=True,
        choices=BRANCH_ON_CONFLICT_CHOICES,
        initial="fail",
        label="Branch merge conflict policy",
        help_text=(
            "Policy when the auto-created sync branch reports merge conflicts. "
            "'fail' leaves the branch open and marks the job failed. 'acknowledge' "
            "retries the merge with acknowledge_conflicts=True."
        ),
    )
    netbox_to_proxmox_enabled = forms.BooleanField(
        required=False,
        label="Enable NetBox → Proxmox intent direction",
        help_text=(
            "Master flag for intent-direction writes. Off by default. Enabling this "
            "widens the trust boundary — see the warning in the docs."
        ),
    )
    hardware_discovery_enabled = forms.BooleanField(
        required=False,
        label="Enable SSH-based hardware discovery",
        help_text=(
            "Master flag for the SSH hardware-discovery pass. Off by default. When "
            "enabled, proxbox-api opens an SSH session to each ProxmoxNode that has a "
            "stored NodeSSHCredential row and reflects dmidecode/ethtool output onto "
            "the matching dcim.Device and dcim.Interface custom fields."
        ),
    )
    hardware_discovery_sync_nic_macs = forms.BooleanField(
        required=False,
        label="Sync physical NIC MAC addresses",
        help_text=(
            "Separate opt-in for native dcim.MACAddress and primary_mac_address "
            "writes on physical node interfaces. Requires hardware discovery above. "
            "Off by default, including after upgrades."
        ),
    )
    netbox_to_proxmox_typed_confirmation = forms.CharField(
        required=False,
        max_length=64,
        label="Typed confirmation phrase",
        help_text=(
            "Operators enabling NetBox → Proxmox writes must type the exact phrase "
            f"'{NETBOX_TO_PROXMOX_TYPED_PHRASE}' here. Cleared automatically when the "
            "master flag is turned off."
        ),
    )
    intent_warn_plaintext_password = forms.BooleanField(
        required=False,
        initial=True,
        label="Warn on plaintext cloud-init passwords",
        help_text=(
            "When enabled, branch merge validation warns if "
            "ProxmoxVMIntent.cloud_init_user_data "
            "contains a plaintext password line."
        ),
    )
    apply_destroy_confirmed = forms.BooleanField(
        required=False,
        label="Allow apply-destroy authorization workflow",
        help_text=(
            "Per-branch destroy master switch. Destroys still flow through a separate "
            "DeletionRequest approved by a user holding "
            "netbox_proxbox.authorize_deletion_request."
        ),
    )
    intent_apply_authorization_self_approve_allowed = forms.BooleanField(
        required=False,
        label="Allow deletion request self-approval",
        help_text=(
            "When enabled, the user who requested a Proxmox deletion may also approve "
            "the DeletionRequest. Leave disabled for four-eyes authorization."
        ),
    )
    intent_deletion_request_ttl_days = forms.IntegerField(
        required=True,
        min_value=1,
        initial=7,
        label="Deletion request TTL (days)",
        help_text=(
            "Pending DeletionRequests older than this many days are auto-rejected "
            "and the pending-deletion tag is removed from Proxmox best-effort."
        ),
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        encryption_key_configured = bool(kwargs.pop("encryption_key_configured", False))
        encryption_key_locked = bool(kwargs.pop("encryption_key_locked", False))
        current_storage_backend = kwargs.pop("current_storage_backend", None)
        super().__init__(*args, **kwargs)
        self._current_storage_backend = _resolve_current_storage_backend(
            current_storage_backend,
            self.initial,
        )
        from netbox_proxbox.integrations.openbao import (
            hide_unavailable_openbao_choice,
        )

        hide_unavailable_openbao_choice(
            self.fields["credential_storage_backend"],
            current=self._current_storage_backend,
        )
        self._encryption_key_locked = encryption_key_locked
        if encryption_key_locked:
            self.fields["encryption_enabled"].disabled = True
            self.fields["encryption_enabled"].help_text = (
                "Protected while encrypted values exist. Use verified rotation or "
                "the separately permissioned destructive reset workflow."
            )
            self.fields["encryption_key"].disabled = True
            self.initial["encryption_enabled"] = encryption_key_configured
            self.initial["encryption_key"] = ""
        sync_mode_labels = {
            "sync_mode_vm": "VM sync mode",
            "sync_mode_vm_template": "VM template sync mode",
            "sync_mode_vm_interface": "VM interface sync mode",
            "sync_mode_mac": "MAC address sync mode",
            "sync_mode_cluster": "Cluster sync mode",
            "sync_mode_node": "Node sync mode",
            "sync_mode_storage": "Storage sync mode",
            "sync_mode_sdn": "SDN sync mode",
            "sync_mode_sdn_bgp": "SDN BGP projection sync mode",
            "sync_mode_ip_address": "IP address sync mode",
        }
        sync_mode_help = {
            "sync_mode_vm": "Controls non-template VM sync.",
            "sync_mode_vm_template": "Controls Proxmox template VM sync.",
            "sync_mode_vm_interface": "Controls VM interface sync.",
            "sync_mode_mac": "Controls VM interface MAC address reconciliation.",
            "sync_mode_cluster": "Controls Proxmox cluster tracking sync.",
            "sync_mode_node": "Controls Proxmox node tracking sync.",
            "sync_mode_storage": "Controls Proxmox storage sync.",
            "sync_mode_sdn": "Controls read-only Proxmox SDN inventory and NetBox L2VPN sync.",
            "sync_mode_sdn_bgp": (
                "Controls optional netbox-bgp projection for SDN peer groups, "
                "sessions, routing policies, and prefix lists. Requires the "
                "netbox_bgp plugin to be installed."
            ),
            "sync_mode_ip_address": "Controls IP address sync from VM interfaces.",
        }
        for name in SYNC_MODE_FIELDS:
            self.fields[name] = forms.ChoiceField(
                required=True,
                choices=_sync_mode_choice_options(),
                initial=(
                    SyncModeChoices.DISABLED
                    if name in {"sync_mode_sdn", "sync_mode_sdn_bgp"}
                    else SyncModeChoices.ALWAYS
                ),
                label=sync_mode_labels[name],
                help_text=sync_mode_help[name],
            )
        for name in OVERWRITE_FIELDS:
            label = name.removeprefix("overwrite_").replace("_", " ").capitalize()
            if name == "overwrite_vm_tags":
                label = "Merge VM tags"
            elif name == "overwrite_vm_proxmox_tags":
                label = "Sync Proxmox tags"
            self.fields[name] = forms.BooleanField(
                required=False,
                initial=OVERWRITE_DEFAULTS[name],
                label=label,
                help_text=(
                    "When disabled, sync never changes this field on existing records. "
                    "It is still set when the object is first created."
                ),
            )
        self._style_checkbox_widgets()

    def clean_tenant_name_regex_rules(self) -> list[dict]:
        """Normalize tenant regex rules JSON; empty input means no rules."""
        return (
            _parse_tenant_regex_rules(
                self.cleaned_data.get("tenant_name_regex_rules"),
                allow_none=False,
            )
            or []
        )

    def clean_storage_download_allowed_hosts(self) -> list[str]:
        """Normalize the newline-separated exact-hostname allowlist."""

        # Imported lazily so lightweight form tests that stub django.core keep working.
        from django.core.exceptions import ValidationError as CoreValidationError

        from netbox_proxbox.storage_download_hosts import (
            normalize_storage_download_allowed_hosts,
        )

        value = self.cleaned_data.get("storage_download_allowed_hosts") or ""
        lines = value.splitlines() if isinstance(value, str) else list(value)
        entries = [line for line in lines if not isinstance(line, str) or line.strip()]
        try:
            return normalize_storage_download_allowed_hosts(entries)
        except CoreValidationError as exc:
            raise forms.ValidationError(exc.messages) from exc

    def clean_backend_log_file_path(self) -> str:
        """Require an absolute log file path including a filename."""
        path = (self.cleaned_data.get("backend_log_file_path") or "").strip()
        if not path:
            raise forms.ValidationError("Backend log file path is required.")
        if not PurePosixPath(path).is_absolute():
            raise forms.ValidationError(
                "Backend log file path must be absolute (for example /var/log/proxbox.log)."
            )
        if path.endswith("/"):
            raise forms.ValidationError(
                "Backend log file path must include a filename, not only a directory."
            )
        return path

    def clean(self) -> dict:
        """Cross-field validation for timing and intent-direction fields."""
        super().clean()
        timeout = self.cleaned_data.get("ceph_task_timeout")
        poll_interval = self.cleaned_data.get("ceph_task_poll_interval")
        if (
            timeout is not None
            and poll_interval is not None
            and poll_interval > timeout
        ):
            self.add_error(
                "ceph_task_poll_interval",
                forms.ValidationError(CEPH_POLL_INTERVAL_TIMEOUT_ERROR),
            )
        enabled = self.cleaned_data.get("netbox_to_proxmox_enabled")
        phrase = (
            self.cleaned_data.get("netbox_to_proxmox_typed_confirmation") or ""
        ).strip()
        if enabled:
            if phrase != NETBOX_TO_PROXMOX_TYPED_PHRASE:
                self.add_error(
                    "netbox_to_proxmox_typed_confirmation",
                    forms.ValidationError(
                        "To enable NetBox → Proxmox writes you must type the exact "
                        f"phrase '{NETBOX_TO_PROXMOX_TYPED_PHRASE}'."
                    ),
                )
        else:
            self.cleaned_data["netbox_to_proxmox_typed_confirmation"] = ""
        return self.cleaned_data


class EncryptionKeyRotationForm(BootstrapCheckboxFormMixin, forms.Form):
    """Write-only inputs for verified all-or-nothing key rotation."""

    old_key = forms.CharField(
        label="Current plugin encryption key",
        widget=forms.PasswordInput(
            render_value=False, attrs={"autocomplete": "current-password"}
        ),
    )
    new_key = forms.CharField(
        label="New plugin encryption key",
        widget=forms.PasswordInput(
            render_value=False, attrs={"autocomplete": "new-password"}
        ),
    )
    confirm_new_key = forms.CharField(
        label="Confirm new plugin encryption key",
        widget=forms.PasswordInput(
            render_value=False, attrs={"autocomplete": "new-password"}
        ),
    )

    def clean(self) -> dict[str, object]:
        """Require matching replacement-key inputs without echoing their values."""

        from netbox_proxbox.utils.encryption import is_canonical_fernet_key
        from netbox_proxbox.utils.encryption import NON_CANONICAL_KEY_MESSAGE

        super().clean()
        if self.cleaned_data.get("new_key") != self.cleaned_data.get("confirm_new_key"):
            self.add_error("confirm_new_key", "The replacement keys do not match.")
        new_key = self.cleaned_data.get("new_key")
        if new_key and not is_canonical_fernet_key(str(new_key)):
            self.add_error("new_key", NON_CANONICAL_KEY_MESSAGE)
        return self.cleaned_data


class EncryptedSecretResetForm(BootstrapCheckboxFormMixin, forms.Form):
    """Selection plus two explicit acknowledgements for destructive recovery."""

    families = forms.MultipleChoiceField(
        label="Encrypted data to reset",
        choices=(),
        widget=forms.CheckboxSelectMultiple,
    )
    acknowledge_data_loss = forms.BooleanField(
        label=(
            "I understand the selected ciphertext and its trust fingerprints will "
            "be permanently cleared."
        ),
    )
    confirmation = forms.CharField(
        label="Type the exact destructive-reset confirmation phrase to continue",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Load the central family registry only when this recovery form is used."""

        super().__init__(*args, **kwargs)
        from netbox_proxbox.services.encryption_recovery import (
            available_encrypted_field_families,
        )

        self.fields["families"].choices = tuple(
            (family.key, family.label)
            for family in available_encrypted_field_families()
        )

    def clean_confirmation(self) -> str:
        """Require the exact destructive-recovery phrase."""

        from netbox_proxbox.services.encryption_recovery import (
            RESET_CONFIRMATION_PHRASE,
        )

        value = self.cleaned_data.get("confirmation") or ""
        if value != RESET_CONFIRMATION_PHRASE:
            raise forms.ValidationError(
                f"Type the exact confirmation phrase: {RESET_CONFIRMATION_PHRASE}"
            )
        return value
