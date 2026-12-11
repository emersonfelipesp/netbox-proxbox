# Model Guide

The current schema tip is migration `0112_overwrite_vlan`. It adds the
default-off global `overwrite_vlan` setting and the nullable per-endpoint
override. It follows migration `0111_sdn_fabric_type_openfabric`, which adds
the `openfabric` choice to `ProxmoxSdnFabric.fabric_type` and changes no column
or row. It follows `0110_legacy_field_visibility_and_session_concurrency`, which changes the
visibility of surviving legacy Proxbox custom fields to `if-set` and adds the
`session_acquire_concurrency` plugin setting. It follows
`0109_guest_uid_identity`, which follows
`0108_v0_0_31_schema_validation` and adds Proxmox VE 9.3 guest and cluster UID
identity. Migration `0107_v0_0_30_release` consolidates the three unpublished
development migrations for native cluster binding,
endpoint-owned SSH services, and Cloud Image SSH binding. A staging installation
that applied the former development `0107_endpoint_native_cluster_binding` keeps
that ignored orphan recorder row while the release migration adopts its schema.
SSH secret APIs require the same fresh sensitive-data grant in addition to
API-token authentication, HTTPS, object visibility, and provider permissions.
New ObjectChange snapshots redact settings keys, credential material,
ciphertext, and provider references through a shared registry. Historical
snapshots are unchanged. Proxmox and NetBox endpoint target edits invalidate
`approved_connection_target_fingerprint`; credential payloads require exact
approval before resolution and again before transmission. Review the target
with GET and approve its fingerprint with PUT on the endpoint's
`connection-authority` API action. Approval requires sensitive-data access and
independent view/change access. Migration `0104_security_hardening`
leaves existing approvals blank. FastAPI target changes additionally require
sensitive authority before its existing authentication/adoption flow; disabled
backend target edits remain drafts.


Models own persisted invariants. Validate security-sensitive combinations both
at the model boundary and in the API or form accepting them. Keep help text
public, vendor-neutral, and free of deployment-specific assumptions.

Never store plaintext credentials. Use the established encrypted-field helpers,
mark encrypted fields before writes, and preserve recovery-state behavior.
References to records outside this plugin must be opaque identifiers unless the
target is a declared public dependency with a stable Django model contract.

Secret accessors decide storage through `netbox_proxbox.credential_storage`
before any OpenBao import, and import `integrations.openbao*` only inside the
OpenBao branch (an `if <uses_openbao_storage>:` body or after an
`if not <uses_openbao_storage>: return/raise` exit). Legacy Fernet must work
with every OpenBao module absent; `tests/test_openbao_optional_import_guard.py`
rejects any other shape.

Required OpenBao secret resolvers remain fail-loud. SSH reuse readiness catches
expected `ValidationError` and `EncryptionError` and reports false; model clean
attaches storage failures to the credential-source field. Endpoint list
serialization and monitoring eligibility must not reveal credentials or fail
because a referenced secret is unavailable.

## Files And Ownership

- [`__init__.py`](./__init__.py): re-exports all plugin model classes and shared model helpers.
- [`base.py`](./base.py): shared endpoint base classes and common validators/properties.
- [`proxmox_endpoint.py`](./proxmox_endpoint.py): Proxmox endpoint model.
- [`proxmox_endpoint_service.py`](./proxmox_endpoint_service.py): endpoint-owned
  application services, including protocol, ports, and bound IP addresses.
- [`service_ssh_credential.py`](./service_ssh_credential.py): one-to-one SSH
  credential metadata and selected-backend material references for an endpoint
  application service.
- [`netbox_endpoint.py`](./netbox_endpoint.py): remote NetBox endpoint model.
- [`fastapi_endpoint.py`](./fastapi_endpoint.py): ProxBox backend endpoint model.
- [`proxmox_cluster.py`](./proxmox_cluster.py): discovered Proxmox cluster model linked to endpoint and NetBox cluster data.
- [`proxmox_node.py`](./proxmox_node.py): discovered Proxmox node model linked to endpoint and NetBox device data.
- [`proxmox_metrics.py`](./proxmox_metrics.py): Proxmox cluster metrics metadata with persisted `influx`, `pull`, or `reconciled` source policy and a plugin-owned Fernet-encrypted InfluxDB query token.
- [`plugin_settings.py`](./plugin_settings.py): singleton plugin settings model. It does not carry an external console URL; migration `0095` retires that handoff setting. The standalone console resolves an enabled `FastAPIEndpoint` server-side as documented in `../../docs/features/browser-console.md`.
- [`storage.py`](./storage.py): `ProxmoxStorage` model and `ProxmoxStorageVirtualDisk` relation model.
- [`guest_vm_interface.py`](./guest_vm_interface.py): guest-agent OS interfaces and address links for dual VM interface sync.
- [`sync_state.py`](./sync_state.py): typed sidecar models for the legacy
  Proxbox custom-field payload, keyed one-to-one to NetBox core objects.
- [`backup_routine.py`](./backup_routine.py): backup routine inventory model.
- [`branch_intent.py`](./branch_intent.py): default-off intent safety gates keyed
  by a soft `netbox_branching.Branch` primary-key and schema-ID reference.
- [`replication.py`](./replication.py): replication inventory model.
- [`vm_backup.py`](./vm_backup.py): `VMBackup` model.
- [`vm_snapshot.py`](./vm_snapshot.py): `VMSnapshot` model.
- [`vm_task_history.py`](./vm_task_history.py): `VMTaskHistory` model.

## Main Models

- `ProxboxSensitiveDataAccess`: a one-to-one extension of `AUTH_USER_MODEL` with
  a default-off `can_access_sensitive_data` flag. Only active superusers may
  manage its API. It grants no object visibility, provider rights, endpoint
  changes, or infrastructure operations. Disclosure policy reads grants afresh.
- `EndpointBase`: shared endpoint identity and URL-building fields.
- `ProxmoxEndpoint`: stores Proxmox API connection settings, credentials, mode, and version metadata. Its `open_console_proxmoxendpoint` custom permission is the endpoint-object authorization boundary for the standalone browser console; it does not imply any write capability. Its default-off `allow_packer_template_builds` field is a narrow capability subordinate to endpoint `enabled` and `allow_writes`; it authorizes only netbox-packer Cloud-Init template-image creation, and only the effective three-gate result is propagated to proxbox-api for an independent final-boundary check. `effective_connection_tuning()` owns the nullable endpoint timeout/retry/back-off contract: endpoint values win when not `None` (including zero retries/back-off), otherwise the matching `ProxboxPluginSettings` value is returned, and all three outputs are concrete typed values. The model also carries `pushed_credential_fingerprint` (migration 0074) — the Proxmox twin of the `NetBoxEndpoint` field below, under a distinct HMAC salt so the two namespaces can never compare equal. It lets the preflight's soft push budget detect a secret rotated *in place* (invisible on the wire: `ProxmoxEndpointPublic` withholds `password`/`token_name`/`token_value`) and re-push instead of skipping. Unlike the NetBox twin it fails **toward pushing**: an empty or stale fingerprint costs one extra push, never a blocked run. Written by the push itself with `queryset.update()`, never `save()`, because the model's `post_save` handler re-pushes to the backend. `iana_timezone` is read-only discovered state populated best-effort through proxbox-api's generated node-time route; its writer also uses `queryset.update()` so refresh cannot re-enter that signal.
- `ProxmoxEndpointService`: stores a layer-four application service whose parent
  is a `ProxmoxEndpoint`. Its SSH use binds the endpoint IP and TCP port without
  relying on core `ipam.Service`, whose supported parents do not include a
  Proxmox endpoint or cluster.
- `ServiceSSHCredential`: stores one SSH username/auth selection per endpoint
  application service. Fernet ciphertext and OpenBao UUID references are
  mutually exclusive, and accessors resolve only the selected backend. OpenBao
  reads require reveal scope plus the exact enabled `console` assignment;
  supported deletion removes authorized assignments but preserves shared
  credentials, while raw cascades refuse remaining provider state.
- `NetBoxEndpoint`: stores the remote NetBox API target and either v1 token or v2 key/secret credentials. Also carries `pushed_credential_fingerprint` (migration 0073) — a keyed HMAC-SHA256 digest of the credentials the last **successful** push handed proxbox-api. It is **not** a credential and must never be treated as one: `salted_hmac` keys the digest off NetBox's `SECRET_KEY`, so it is non-reversible and meaningless outside this install. It exists because `NetBoxEndpointResponse` withholds `token`/`token_key`, leaving an in-place token rotation invisible to any comparison against what the backend returns; the sync-job preflight reads it through `views/backend_sync.py::netbox_push_credentials_unchanged()`. Written by the push itself with `queryset.update()`, never `save()`, because the model's `post_save` handler re-pushes to the backend. An **empty** value means "credentials changed" (fail-closed), so nothing should back-fill it.
- `FastAPIEndpoint`: stores the ProxBox backend HTTP/WebSocket target and its
  selected-backend token plus the credential-free
  `backend_key_target_fingerprint` that durably binds the token to the exact
  canonical HTTP/fallback-IP/WebSocket/TLS target. Disabled new rows may remain
  intentionally keyless. If stored ciphertext is undecryptable, only an
  explicitly assigned replacement may proceed; it must authenticate against the
  exact enabled target through the normal adoption flow before persistence.
- `PBSEndpoint`: stores Proxmox Backup Server connection settings and a selected-backend API token for companion inventory/status paths.
- `PDMEndpoint`: stores Proxmox Datacenter Manager connection settings, a selected-backend API token, and declared PVE/PBS federation links.
- `ProxboxPluginSettings`: owns the plugin-at-rest Fernet key. Its redact-all
  `save()` rejects ordinary key clearing/replacement while any encrypted family
  contains ciphertext using the same settings-row and deterministic PostgreSQL
  table-lock protocol as verified rotation. Startup-installed guards also reject
  key writes through both default/base-manager `QuerySet.update()`,
  `bulk_update()`, and conflict-upsert paths. Its custom
  `reset_encrypted_secrets` permission gates the separately destructive recovery
  view. Verified rotation bypasses the queryset guard only through one exact
  settings-locked internal permit.
- `ProxmoxCluster`: stores synchronized cluster metadata and relationships to the source endpoint and NetBox cluster.
- `ProxmoxCluster.proxmox_cluster_uid` stores Proxmox VE 9.3 `cluster-id`
  separately from the legacy `cluster_id`. The VM sidecar stores that value
  with `proxmox_vm_uid`; their unique non-empty pair is proxbox-api's primary
  guest identity. Legacy `(endpoint, vmid, type)` remains the fallback, and
  name suffixing is unchanged.
- `ProxmoxNode`: stores synchronized hypervisor nodes and their relationships to the source endpoint and NetBox device.
- `ProxmoxMetricsInfluxDB`: stores the InfluxDB URL, organization, bucket, TLS
  flag, enabled state, and plugin-owned Fernet ciphertext for a Proxmox cluster.
  `query_token_enc` is an internal field; the write-only UI/API input encrypts
  through `ProxboxPluginSettings.encryption_key`, while display
  and `serialize_object()` expose only configured/state flags. The backend query
  proxy decrypts only for an authenticated `proxbox-api` request. Database
  checks require every enabled row to retain a nonempty query ciphertext and a
  credential-free HTTPS URL. Migration 0092 clears legacy external references,
  disables affected mappings, and requires credential re-entry.
- `ProxmoxStorage`: stores Proxmox storage inventory synchronized from the
  backend. Its comma-separated `nodes` membership is a `TextField`; Proxmox
  estates with many or long node names must never be truncated to 255
  characters at the model, form, serializer, or database boundary. Because
  NetBox auto-generates a plain `CharFilter` for `TextField`, `filtersets.py`
  explicitly declares `nodes = MultiValueCharFilter()` to preserve the former
  repeated-query and OpenAPI contract.
- `ProxmoxStorageVirtualDisk`: links storage rows to virtual disks.
- `GuestVMInterface`: stores guest-agent OS interface names (for example `ens18`) for a NetBox `VirtualMachine`, mapped **one-to-one** (`OneToOneField`, `SET_NULL`) to the canonical core `VMInterface` (for example `net0`) by MAC. `SET_NULL` (not `CASCADE`) so deleting/recreating the core interface during churn preserves the guest OS inventory row and only clears the link; `vm_interface` is nullable for agent-only interfaces with no matching Proxmox NIC.
- `GuestVMInterfaceAddress`: links a guest OS interface to an existing core `ipam.IPAddress`; it never duplicates IP rows and protects referenced IPs from deletion. `clean()` enforces that the linked IP is the **same object** assigned to the mapped core `VMInterface` (or, for agent-only guests, at least on the same VM) so a bad ID/privileged user can never cross-link a foreign VM's IP.
- `ProxboxSyncStateBase`: abstract base for the custom-field migration
  sidecars. It stores the mirrored source timestamp in
  `proxmox_last_updated` and the backend run identifier in `last_run_id`;
  `last_updated` remains the inherited NetBox row timestamp for change
  tracking and API ETags where the NetBox platform supports them.
- `ProxboxVirtualMachineSyncState`, `ProxboxDeviceSyncState`,
  `ProxboxClusterSyncState`, `ProxboxIPAddressSyncState`,
  `ProxboxInterfaceSyncState`, `ProxboxVLANSyncState`,
  `ProxboxClusterGroupSyncState`, `ProxboxVirtualDiskSyncState`,
  `ProxboxVMInterfaceSyncState`, `ProxboxDeviceRoleSyncState`,
  `ProxboxDeviceTypeSyncState`, `ProxboxManufacturerSyncState`,
  `ProxboxSiteSyncState`, and `ProxboxClusterTypeSyncState`: additive typed
  typed replacements for the 42 legacy reflection custom fields formerly
  written across 14 NetBox core object types. VM/device sidecars reuse existing
  `ProxmoxEndpoint`, `ProxmoxNode`, and `ProxmoxCluster` rows as nullable FKs,
  with text/raw fallback columns for unresolved legacy values. Legacy
  `proxmox_endpoint_id` is stored as `proxmox_endpoint_raw_id` and never
  treated as a plugin `ProxmoxEndpoint` primary key; legacy
  `proxmox_cluster_id` is stored as `proxmox_cluster_raw_id` to avoid
  colliding with the `proxmox_cluster` FK attname. Legacy virtual-disk storage
  and VM-interface bridge JSON values preserve unresolved numeric IDs in
  `proxbox_storage_raw_id` / `proxbox_bridge_raw_id` and malformed or
  non-numeric payloads in `proxbox_storage_raw_value` /
  `proxbox_bridge_raw_value`. The VM sidecar also owns
  `proxmox_last_synced_role_id`, a nullable scalar DeviceRole primary-key
  snapshot. It intentionally is not a foreign key: deleting a role must not
  erase the evidence used to distinguish a sync-managed value from an operator
  edit. proxbox-api reads this typed value first and persists it only after a
  successful VM reconcile.
- `ProxmoxVMIntent`: operator-owned desired state linked one-to-one to a core
  `VirtualMachine`. It stores target node/storage, ISO or template placement,
  LXC swap/rootfs/template values, and cloud-init input. `intent_state` and
  `last_apply_run_id` are apply-job-managed stamps and are excluded from the
  operator form and writable API fields. An existing row belongs to its parent
  VM for its lifetime; both the form and API serializer reject reassignment.
  Desired `target_node` must never be used as the reflected current node for
  deletion authorization.
- `ProxboxBranchIntent`: stores the per-branch `apply_to_proxmox` and
  `apply_destroy_confirmed` safety gates without importing or depending on the
  optional branching model. Both default to false. Runtime readers must use the
  shared resolver, which also returns false when the companion is disabled, the
  branch is deleted, the intent row is absent, or a lookup fails.
- `BackupRoutine`: stores backup routine inventory for NetBox-backed ProxBox sync.
- `Replication`: stores replication job inventory for NetBox-backed ProxBox sync.
- `VMBackup`: stores backup inventory for NetBox virtual machines.
- `VMSnapshot`: stores snapshot inventory for NetBox virtual machines.
- `VMTaskHistory`: stores VM task history records linked to NetBox virtual machines.
- `ProxmoxVMCloudInit`: mirrors public cloud-init configuration and stores
  create-time intent. Under OpenBao, its password and private-key UUIDs refer to
  credentials assigned to the parent VM for `login`; `ssh_pwauth` selects the
  primary credential. Its public SSH-key fields are never provider material.
- `ProxmoxServiceCollection`, `ProxmoxServiceSample`, and
  `ProxmoxServiceStatus`: store asynchronous netbox-rpc systemctl service
  collection history, raw per-run samples, and latest projected service state
  for opt-in Proxmox endpoint service monitoring. The systemd `id` property is
  stored as `service_id` to avoid colliding with the NetBox row primary key.
- `ProxboxPluginSettings`: singleton settings for plugin runtime behavior.
  Physical-NIC MAC reflection is controlled by
  `hardware_discovery_sync_nic_macs=False` in addition to the
  `hardware_discovery_enabled` master flag, so upgrades remain write-neutral
  until an operator explicitly enables the MAC behavior in the UI.

## Dependencies

`ProxboxPluginSettings.credential_storage_backend` uses a blank automatic default.
The integration resolver selects OpenBao only when `netbox_openbao` is enabled;
explicit endpoint and persisted plugin selections remain authoritative. Required
OpenBao secret access raises a secret-safe endpoint/reference-field error instead
of returning empty material. Backend payloads and exports use the shared API
credential selector to avoid resolving an absent, unselected authentication method.
FastAPI, PBS, PDM, and Firecracker host token writes use the shared typed
single-secret transaction. It preserves explicit legacy Fernet behavior,
creates `api-token` assignments with the declared `api` or `agent` purpose,
and never migrates material merely because the effective backend changes.
VM cloud-init uses the same transaction, actor, permission, CAS, rollback, and
guard primitives for its password/keypair pair. Selected OpenBao never resolves
through the legacy `credential_reference_id`; explicit legacy mode preserves
that opaque reference unchanged.

All writes that can change
`ProxboxPluginSettings.credential_storage_backend` must acquire the settings
singleton row lock before their final provider-reference and assignment checks
and retain it through persistence. Keep the provider transaction lock order:
the settings singleton precedes every owner, assignment, and credential row.
The order among those downstream rows varies by transaction family. Do not
introduce a guard that locks any downstream row before the settings singleton.
Material writers must revalidate the effective backend from that locked settings
row and their locked owner graph before any provider or assignment write.
Settings querysets must resolve and retain the write-router alias for the lock,
final guards, and persistence; conflict upserts may not update the storage field.
The supported endpoint delete removes its assignments before `pre_delete`;
assignment-only state still present at that signal is an unsupported delete and
must be refused. Supported cleanup also removes assignment-only state from an
explicitly legacy endpoint while preserving assignments for other owners.

- Inbound: forms, tables, filtersets, views, serializers, and migrations all rely on these model definitions.
- Outbound: NetBox core model base classes plus related objects in `dcim`, `ipam`, `users`, and `virtualization`.

## Notes

- `CommonProperties` and `EndpointBase` centralize endpoint URL semantics.
- `ProxmoxEndpoint.clean()` validates SSH completeness only when
  `ssh_access_enabled` (`access_methods == api_ssh`). An API-only endpoint may
  hold partial or stale SSH fields without blocking a save; every SSH consumer
  must keep gating on `ssh_access_enabled`.
- `ProxmoxEndpoint.cloud_image_ssh_target_node` and
  `cloud_image_ssh_identity_file` are plain Cloud Image bake binding fields.
  Backend synchronization sends all six proxbox-api SSH binding values only
  when the endpoint's effective write gates are open, the binding is complete,
  and synchronized inventory verifies that every node row at the endpoint SSH
  host's normalized address has the same case-insensitive target name. The host
  is domain-first, but node addresses are IPs, so Cloud Image bake endpoints must
  use a literal IP. Identity-file paths use POSIX normalization for payload and
  currency comparison. A value push stores a SHA-256 management receipt before
  transmission, so commit-then-timeout remains managed. Managed
  bindings clear when gates close or both bake fields clear; incomplete or failed
  verification also revokes Packer. Stale approval still permits credential-free
  managed-binding revocation. Successful clears erase only the prepared receipt,
  preserving a newer concurrent receipt. Empty receipts preserve external bindings.
  Form validation skips inventory when the submitted state closes a gate, allowing
  revocation while preserving stale draft values. The binding fields participate in sensitive connection
  approval. The consolidated release migration provides database defaults on
  forward application and removes these fields on reverse.
  proxbox-api alone validates the normalized path against `PROXBOX_SSH_KEY_DIR`.
- `EndpointBase.enabled` is operational: `False` means inventory-only. Service, startup, OpenAPI, and sync code must return before any backend or remote-service connection attempt for disabled endpoint-like rows. The one signal exception is a normal disabled `ProxmoxEndpoint.save()`: after commit it may authenticate to proxbox-api solely to revoke `enabled` and `allow_packer_template_builds` on an already existing backend row; it must not contact Proxmox, create a backend row, or send endpoint credentials. `ProxmoxEndpoint.packer_template_builds_backend_authorized` records the last successfully confirmed effective narrow grant. Deletion and local-only bulk toggles stay blocked while either it or the desired narrow flag is true. Bulk enable/disable uses `queryset.update()` and remains local-only.
- `FastAPIEndpoint.websocket_url` is distinct from the backend HTTP URL and is used by `websocket_client.py`.
- `FastAPIEndpoint.save()` is the backend-key persistence boundary. New enabled
  endpoints, disabled-to-enabled transitions, connection/TLS target changes,
  and token changes must pass `prepare_backend_key_transition()` before
  `token_enc` is written. An explicitly submitted candidate is authenticated
  synchronously. When the field is blank, an existing encrypted key is reused
  or a new candidate is encrypted, and bounded authentication is scheduled
  only after commit. A disabled existing row cannot accept a replacement token
  because the hard no-connection gate prevents authenticating it.
  Security-sensitive saves lock and compare the loaded ciphertext/target
  snapshot, while explicitly non-security
  `update_fields` saves cannot widen their field set or restore stale trust
  state. Runtime HTTP and WebSocket paths recompute
  `backend_key_target_fingerprint` (including a fresh IP FK lookup) before
  exposing the key; target drift remains blocked until the exact persisted
  target has been re-authenticated.
- `NetBoxEndpoint.has_configured_token` and serializer/form validation together define the remote NetBox credential behavior.
- Primary endpoint secrets are exposed as compatibility properties and stored in
  backend-selected storage: `ProxmoxEndpoint.password_enc`,
  `ProxmoxEndpoint.token_value_enc`, `FastAPIEndpoint.token_enc`,
  `PBSEndpoint.token_secret_enc`, and `PDMEndpoint.token_secret_enc`. Use the
  public properties (`password`, `token_value`, `token`, `token_secret`) in
  service code and serializers; never add plaintext model fields for these
  secrets. With OpenBao selected, FastAPI/PBS/PDM and Firecracker host tokens
  persist only an opaque UUID reference after a confirmed provider write and
  clear the corresponding Fernet column in the same transaction.
- `ProxmoxEndpoint.ssh_credential_source` controls the proxbox-native endpoint
  SSH credential surface used by the browser terminal. The default
  `dedicated` mode keeps the encrypted `ssh_*_enc` behavior unchanged.
  `reuse_endpoint` mode derives `effective_ssh_username` from
  `username.split("@", 1)[0]` and treats the endpoint plaintext `password` as
  the SSH password; it still requires `ssh_host` and
  `ssh_known_host_fingerprint`. Model validation also accepts the endpoint
  form's transient pending password candidate, without persisting it, so create
  and password-rotation validation uses the same reuse rule as stored rows. Its
  validation-only monitoring check accepts that candidate during the same save;
  `service_monitoring_eligible` and runtime monitoring remain based only on
  persisted credentials.
- `ProxmoxEndpoint.service_monitoring_enabled` is gated by
  `service_monitoring_eligible`, which is true only when `allow_writes`,
  `ssh_access_enabled`, `has_ssh_terminal_credentials`, and
  `effective_rpc_enabled()` are all true (an RPC-disabled endpoint is excluded
  because each collection tick would 403 at the backend RPC gate). The
  collector creates asynchronous netbox-rpc executions; this plugin does not
  perform SSH itself.
- `ProxboxPluginSettings` is the singleton home for runtime tunables shared with the
  `proxbox-api` backend (timeouts, concurrency, batch sizes, cache limits, diagnostic
  flags). Add new tunables here rather than as fresh `PROXBOX_*` env vars on the
  backend; the backend reads them through `proxbox_api.runtime_settings.get_*` which
  resolves env > plugin settings > default. See
  [top-level `CLAUDE.md` → Plugin settings and configuration](../../CLAUDE.md) and
  migration [`0037_v0_0_15_release.py`](../migrations/0037_v0_0_15_release.py)
  for the migration shape (`SeparateDatabaseAndState` + `IF NOT EXISTS`).
- Proxmox connection defaults are `proxmox_timeout=5`,
  `proxmox_max_retries=0`, and `proxmox_retry_backoff=0.50`. Keep operator docs,
  model defaults, and backend registration payloads aligned with those values.
- `overwrite_vm_platform` is default-off on `ProxboxPluginSettings` and nullable
  on `ProxmoxEndpoint`. Endpoint `None` inherits the global value. Keep this
  field in the same canonical position in `OVERWRITE_FIELDS`, both contract
  manifests, proxbox-api's `SyncOverwriteFlags`, and the Settings UI; enabling
  it opts the sync into reconciling platform on existing VMs.
- `overwrite_vlan` is default-off on `ProxboxPluginSettings` and nullable on
  `ProxmoxEndpoint`. Endpoint `None` inherits the global value. Keep this field
  last in `OVERWRITE_FIELDS`, both contract manifests, proxbox-api's
  `SyncOverwriteFlags`, and the Settings UI because the order is a
  cross-repository contract.
- Ceph control-plane defaults are `ceph_task_timeout=300.00`,
  `ceph_task_poll_interval=1.00`, and `ceph_run_lease_seconds=360.00`.
  All three are bounded DecimalFields exposed to proxbox-api through the
  singleton settings API; model/form/serializer validation also requires the
  polling interval not to exceed the task timeout. The backend snapshots and
  normalizes them once, independently renews and persists the run lease, so do
  not replace them with mutable process-local constants.
- `ProxboxPluginSettings.vm_interface_sync_strategy` defaults to `guest_os_model`.
  This strategy keeps Proxmox config NICs as core `virtualization.VMInterface`
  rows named `net0`/`net1` and stores guest-agent names in `GuestVMInterface`.
  The `legacy_rename` strategy is retained only for the old single-interface
  rename behavior controlled by deprecated `use_guest_agent_interface_name`.
- `ProxboxClusterSyncState` is intentionally separate from `ProxmoxCluster`.
  `ProxmoxCluster` is endpoint-scoped and unique by `(endpoint, name)` with a
  nullable FK to `virtualization.Cluster`; it is not a one-to-one extension of
  NetBox's core cluster model. Keep custom-field backfill on the sidecar unless
  that cardinality changes.
- The typed sidecars are now the **standard** source of truth. Migrations
  0065/0066 created and backfilled them; the proxbox-api writer/reader switch has
  landed, so a normal sync writes and reads the sidecars and rebuilds them from
  live Proxmox data. Migration 0085 removes the twelve VM-only reflection
  custom fields and their stale core-VM JSON keys. All VM identity readers must
  use `vm_identity.py` and `ProxboxVirtualMachineSyncState`; do not restore the
  removed `custom_fields_enabled` setting or a custom-field fallback. Migration
  0086 removes the other thirty reflection definitions and stale JSON values.
  Migration 0087 finishes that removal: 0086 compares each field's label against its own definition table, and proxbox-api's inventory reconcile had rewritten the six hardware-discovery labels, so 0086 failed closed and skipped them. 0087 selects candidates by data type plus `ui_editable="hidden"` -- the two attributes both writers agree on -- and then gates the destructive step on the question that does not require guessing provenance NetBox never recorded: **a field holding a value on any row is left alone in full**, definition, bindings and values, whoever wrote it. Only `None` and the empty string count as blank, the check is repeated once the definitions are locked and again as each key is stripped, and the reverse applies it too, so neither a late writer nor a rollback can expose somebody's data as a Proxbox field.
  Detail-page cards read only `obj.proxbox_sync_state` and remain absent when no
  sidecar exists. The surviving `proxmox_node` and `proxmox_storage` custom
  fields are live CREATE-placement inputs, not reflection fallbacks.
- VM and device sidecars store proxbox-api's independent
  `proxmox_endpoint_raw_id`. Device resolution filters it exactly together with
  the cluster and node names; never replace it with a local endpoint primary
  key. Legacy null device values remain valid until authoritative sync data is
  available.
- Concurrency known limitation: on NetBox 4.5.x, sync-state sidecar REST APIs
  do not emit ETags and do not enforce `If-Match`, matching the platform
  behavior for all endpoints on that release. Optimistic concurrency is
  available on NetBox 4.6+. Automated writers should treat sidecar rows as
  proxbox-api-owned during the additive phase.
- Cloud-customer network discovery fields also live on `ProxboxPluginSettings`:
  `cloud_network_lock_enabled`, `cloud_customer_prefix_id`,
  `cloud_customer_bridge`, `cloud_customer_vlan_tag`, and
  `cloud_customer_gateway`. They are populated by the
  `ensure_cloud_customer_network` management command so proxbox-api and other
  external automation discover the designated customer network from NetBox
  instead of hardcoded estate constants.
- `ProxboxPluginSettings.storage_download_allowed_hosts` is the normalized exact
  hostname allowlist used by backend consumers for Proxmox ISO URL downloads. It
  permits only HTTPS port 443, and an empty list denies every download. Entries
  must be trusted vendor hosts without open redirects.

## Links

- Parent: [`../CLAUDE.md`](../CLAUDE.md)

Do not rewrite released schema history. Add migrations for field renames,
constraints, indexes, and retirement. Migration tests must cover upgrades as
well as fresh database construction.

`ProxmoxEndpoint.netbox_cluster` is the authoritative nullable one-to-one native
cluster mapping. `ProxmoxCluster.save()` locks the endpoint and native cluster,
validates existing claims, and cannot populate endpoint authority through ordinary
CRUD. New claims require the protected action's exact in-process pair permit.
Sidecar metadata saves lock the native parent, preserve current ownership on
stale full saves, and refuse explicit ownership reassignment. Ordinary endpoint
saves preserve their authoritative relation under the existing endpoint lock.
Native cluster deletion uses `SET_NULL`; endpoint deletion preserves the native cluster.
