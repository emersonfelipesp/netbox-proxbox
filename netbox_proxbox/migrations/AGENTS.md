# `netbox_proxbox.migrations`

> **Repository destination guardrail:** This guide inherits the hard rule in
> the repository-root `CLAUDE.md`. EdgeUno and the local EdgeUno vendor
> submodule are read-only reference sources, never change destinations. All
> development writes must target exactly
> canonical Emerson Gitea remote from feature-workflow; approved
> public promotion may target only
> `https://github.com/emersonfelipesp/netbox-proxbox.git`. Never mutate EdgeUno
> issues, PRs, branches, commits, tags, releases, packages, mirrors, or
> deployments, and never configure EdgeUno as a writable remote, upstream,
> fallback, or PR base.

This directory contains Django schema migrations for the plugin models.

## Idempotent additive operations (post-0036)

Additive schema operations in the post-``0036_add_overwrite_vm_type`` chain,
including migration ``0082``, are wrapped through the helpers in
[`_idempotent_ops.py`](./_idempotent_ops.py) — ``add_field_idempotent()``
for ``AddField`` and ``create_model_idempotent()`` for ``CreateModel``.
Each helper returns a ``SeparateDatabaseAndState`` subclass whose custom
``database_operations`` introspect the live schema and only invoke the actual
schema change when the target column or table is missing. The wrapper passes
Django's already-rendered migration states to that operation. Do not reconstruct
a ``ProjectState`` from the live registry: doing so once per field renders the
complete NetBox model graph repeatedly and makes fresh installations needlessly
slow. The ``state_operations`` keep the original ``AddField`` / ``CreateModel``
verbatim so Django's project state, serializer parity, and
``makemigrations --check`` output match the non-idempotent original. Forward
and reverse database operations honor Django's migration router before any
schema introspection or DDL. Reverse handling is conservative by default and
leaves idempotent additive columns in
place because the helper cannot know whether a partial legacy install owned an
existing column. An unpublished release consolidation may pass
``remove_on_reverse=True`` only for fields whose ownership and clean downgrade
contract are explicit; every other destructive removal belongs to a later
retirement migration.

Use these helpers for every new additive migration in this chain. Both
``0037_v0_0_15_release`` and ``0038_v0_0_16_release`` declare
``replaces = [...]`` covering every deleted migration from their
respective release branches; databases that fully applied the old
lineage are marked applied without re-running operations.

This combined policy (``replaces`` + idempotent ops) makes the chain
safe to run against:

* Clean v0.0.15+ installs (helpers no-op the existence check, then run
  Django's normal schema add).
* Reporter-style partial-legacy installs (helpers skip the columns or
  tables the legacy lineage already added, then run the rest).
* Fully-applied legacy installs (``replaces`` short-circuits the squash;
  helpers never run).

See [`_idempotent_ops.py`](./_idempotent_ops.py) for the wrapper
contract and issue #454 for the bug history.

## Contents

- **0001–0008:** Historical chain for the original VM resource and endpoint models.
- **0009_squashed_post_v006b2_to_v008:** Squashed migration that replaces the pre-squash `0009`-`0008` branch and introduces the VM backup and snapshot era.
- **0010_squashed_plugin_settings_and_storage:** Squashed migration for plugin settings and storage tables.
- **0012_fix_missing_storage_tables:** Repair migration for partially upgraded installs that were missing storage or task-history tables.
- **0013_proxmoxstorage_cluster_foreignkey:** Converts `ProxmoxStorage.cluster` from a string to a foreign key to `virtualization.Cluster`.
- **0014_alter_proxmoxstorage_options_and_more:** Updates `ProxmoxStorage` ordering and uniqueness after the foreign-key change.
- **0015_alter_vmbackup_unique_together_alter_vmbackup_vmid_and_more:** Final cleanup for `VMBackup`, `VMSnapshot`, and `VMTaskHistory` field/state alignment.
- **0016_proxmox_cluster_node_models:** Adds the current `ProxmoxCluster` and `ProxmoxNode` models.
- **0017_proxboxpluginsettings_ignore_ipv6_link_local:** Adds the plugin setting for IPv6 link-local handling.
- **0018_proxmoxcluster_tags_proxmoxnode_tags_and_more:** Adds tag fields and related model updates for clusters and nodes.
- **0019_backup_routine:** Adds the backup routine model and related relations.
- **0020_replication:** Adds the replication model and related relations.
- **0021_backuproutine_tags_replication_tags_and_more:** Adds tag fields to backup routine and replication models.
- **0022_squashed_populate_fastapi_tokens_to_convert_unique_together_to_constraints:** Squashed migration combining:
  - Populate FastAPI endpoint tokens for existing rows
  - Add SSRF protection settings (4 fields)
  - Add backend log file path configuration
  - Add operational settings (8 fields: concurrent requests, retries, caching, batching, VM concurrency, custom field delays)
  - Convert `unique_together` to named `UniqueConstraint` for ProxmoxStorage, ProxmoxStorageVirtualDisk, VMBackup, and VMSnapshot
  - Replaces original migrations 0022-0026 for databases that applied them individually

## Squashing and Upgrades

- The squashed migrations list `replaces = [...]` so Django treats databases that already applied the old individual migrations as up to date without re-running operations.
- There is no `0011` migration file in this checkout; the chain jumps from `0010` to `0012`.
- **0022_squashed_*** (v0.0.11+): Consolidates five individual migrations (0022-0026) into one. The `replaces` list allows existing databases that applied the old chain to recognize this as a replacement and skip re-running those operations.
- **0023** (v0.0.11+): Adds `encryption_key` to `ProxboxPluginSettings`. Databases that have not yet run this migration will return HTTP 500 on `GET /api/plugins/proxbox/settings/` because the ORM always selects all model columns. Run `manage.py migrate netbox_proxbox` to apply.
- **0024** (v0.0.11+): Adds `endpoint` FK, `status` field, and `raw_config` JSON field to `Replication`; adds choice sets for replication status and job type.
- **0025** (v0.0.11+): Adds new fields to `ProxmoxStorage` (extended storage-type columns for NFS, CIFS, Ceph, PBS, and filesystem backends).
- **0026** (v0.0.11+): Converts `VMBackup.encrypted` from `BooleanField` to `CharField` — stores the encryption fingerprint string instead of a simple flag.
- **0027** (v0.0.11+): Converts `VMTaskHistory.pstart` from `IntegerField` to `BigIntegerField` to accommodate large kernel start-time values.
- **0028** (v0.0.11+): Makes `FastAPIEndpoint.websocket_port` nullable with `default=None`. A data migration resets existing rows where `websocket_port=8800` (the old hardcoded default) to `NULL` so the URL-builder falls back to the HTTP port.
- **0029** (v0.0.11+): Adds `primary_ip_preference` (`CharField`, choices `ipv4`/`ipv6`, default `ipv4`) to `ProxboxPluginSettings`. Controls which IP family Proxbox selects as the VM primary IP. Databases missing this migration will return HTTP 500 on `GET /plugins/proxbox/settings/` because the ORM selects all model columns. Run `manage.py migrate netbox_proxbox` to apply.
- **0084**: Historical migration that added the optional `ProxboxPluginSettings.console_url` HTTPS-origin field for the former external handoff. Do not edit it; migration `0095` retires the field.
- **0095**: Removes the former external `console_url` handoff setting and adds the `open_console_proxmoxendpoint` custom permission used by the standalone NetBox Console tab. See `../../docs/features/browser-console.md`.
- **0109**: Adds optional Proxmox VE 9.3 guest `uid` and cluster `cluster-id`
  fields. The VM sidecar has a conditional unique constraint on the non-empty
  cluster/guest UID pair. All columns are additive and existing rows remain
  blank for compatibility.
- **0038_v0_0_16_release** (v0.0.16+): Manually-constructed squash of migrations 0038–0047 (11 files, including the 0044 fork pair). Replaces: `0038_intent_permissions`, `0039_intent_custom_fields`, `0040_apply_job_full`, `0041_deletion_request_full`, `0042_pluginsettings_self_approve`, `0043_pluginsettings_warn_plaintext`, `0044_cloud_image_template`, `0044_overwrite_vm_proxmox_tags`, `0045_proxmoxendpoint_environment`, `0046_pluginsettings_embed_description_metadata`, `0047_legacy_lineage_schema_repair`. The repair RunPython from 0047 is omitted — all tables and columns are already covered by the idempotent ops in the squash.
- If an install was partially upgraded into the post-squash branch, use the repair migration chain in this directory rather than hand-editing `django_migrations`.

## Dependencies

`0094_automatic_credential_storage_default` follows the metrics source-mode
migration and changes the settings field default
to blank (automatic), preserving every existing row and explicit choice. The
historical `0083` state retains its original explicit OpenBao default; fresh
installations reach conditional runtime resolution only after applying `0094`.
Neither migration selects Fernet as a fallback for an explicitly configured
OpenBao deployment, and the forward change does not move credential material.

- Inbound: Django migration runner uses these files during install and upgrade.
- Outbound: each migration depends on the historical state of `netbox_proxbox.models` and relevant NetBox app migrations (see `dependencies` in each file).

## Historical migration tests

Real-Django migration tests use `tests.django_support.ForwardOnlyMigrationTestCase`.
It discovers the earliest floor required by the collected migration-test classes
and creates one empty disposable suite foundation. A single executor run migrates
every dependency application to its leaf while stopping Proxbox at the earliest
selected floor. After the executor returns, the helper reproduces Django's
`migrate` command lifecycle: it clears delayed apps, re-renders real apps, and
emits `post_migrate` for every installed app with the returned historical
`ProjectState` and migration plan. The foundation therefore contains the content
types and auth permissions present after a real fresh installation at that floor.
NetBox's current `ObjectType` signal ignores the supplied historical registry,
and `ObjectType` inherits from `ContentType`; the helper therefore removes only
Proxbox content types whose models are absent from the returned historical state
after signal delivery. This prevents current-code `ObjectType` parents from
leaking later content types into the floor. Each class clones the clean
foundation, advances Proxbox to its own floor, emits the same historical
`post_migrate` lifecycle, applies the same boundary cleanup, and retains the
resulting database as a template. Each test then clones its class template with
PostgreSQL's database-template operation.

The helper temporarily rebinds Django's `default` database alias to each clone
after closing both the previous connection and psycopg pool, then restores the
pytest-django database before the following test runs. Closing the pool is
mandatory: otherwise it can return a connection whose database name predates
the alias rebind. The default-alias choice preserves the behavior of historical
RunPython operations that follow the schema editor's connection. Because every
write occurs in a disposable clone, this test base does not flush the untouched
shared database during teardown.

All rows in a migration test, including related NetBox objects and content types,
must be created, read, and updated through models from the target
`MigrationExecutor.loader.project_state(...).apps` registry. Live model instances
must not cross a historical model relation. A test may reverse a migration before
0092 only when its isolated class floor is also before 0092 and that database has
never applied 0092. Migration 0092 remains irreversible, and neither a test nor
cleanup may reverse the shared pytest-django database past it. Class-template
reuse avoids repeating the full dependency migration for every historical test;
the current measured v4.7.0 runtime is recorded in `tests/CLAUDE.md`.

## Release Timeline

- **v0.0.10** (and earlier): Migrations 0001-0021 (21 files)
- **v0.0.11**: Migrations 0001-0021, 0022_squashed, 0023-0029 (28 files on disk — no 0011)
  - 0022_squashed adds 5 changes (FastAPI tokens, SSRF settings, backend logging, operational settings, constraint conversion) consolidated into one squashed migration
  - 0023 adds `encryption_key` to `ProxboxPluginSettings`
  - 0024 extends `Replication` with `endpoint`, `status`, and `raw_config`
  - 0025 adds extended storage-type fields to `ProxmoxStorage`
  - 0026 converts `VMBackup.encrypted` from BooleanField to CharField
  - 0027 converts `VMTaskHistory.pstart` to BigIntegerField
  - 0028 makes `FastAPIEndpoint.websocket_port` nullable (resets legacy 8800 default to NULL)
  - 0029 adds `primary_ip_preference` to `ProxboxPluginSettings`
- **v0.0.16**: Migrations 0001-0021, 0022_squashed, 0023-0029, 0030-0037, 0038_v0_0_16_release (squashed), 0048+ (on-disk chain has no 0011, no 0038–0047 individual files)
  - 0030-0036: incremental v0.0.12–v0.0.15 pre-release fields (VMTaskHistory status, ProxmoxEndpoint site/tenant/timeout, ProxboxPluginSettings controlled/overwrite fields)
  - 0037_v0_0_15_release: manually-constructed squash of the full v0.0.15 and develop branch delta (20 replaced migrations)
  - 0038_v0_0_16_release: manually-constructed squash of the full v0.0.16 intent/apply/deletion/cloud-image delta (11 replaced migrations)
- **v0.0.18** (current): same chain as v0.0.16 plus `0039_squashed_0039_0042_pve_9_2_firewall_sdn` (replaces individual 0039–0042; no `replaces = [...]` attribute per post-squash policy)
  - 0039_squashed_0039_0042_pve_9_2_firewall_sdn: manually-constructed squash of migrations 0039 (PVE firewall models), 0040 (endpoint `enabled` field + PBS/PDM gap fix), 0041 (SDN/datacenter models + `ProxmoxNode.location`), and 0042 (SDN prefix list constraint rename). Uses idempotent `create_model_idempotent` / `add_field_idempotent` helpers throughout. Constraint rename is handled by a `_fix_sdn_prefix_list_constraint` RunPython that inspects `information_schema.table_constraints` and is safe for all three DB states: fresh install, partial upgrade, and fully-upgraded.
  - 0045_repair_pbs_pdm_endpoint_enabled: database-only repair for v0.0.18 installs where the released individual `0040_endpoint_enabled` migration added `enabled` to Proxmox/NetBox/FastAPI endpoints but omitted `PBSEndpoint` and `PDMEndpoint`. This migration adds the missing columns idempotently when those tables already exist.
- **0059_cloud_customer_network_settings**: additive `ProxboxPluginSettings` fields for the operator-designated cloud-customer Prefix ID, bridge, VLAN tag, gateway, and lock flag. Uses `add_field_idempotent`; estate-specific values are populated by the `ensure_cloud_customer_network` management command, not by migration defaults or data migration.
- **0073_netboxendpoint_pushed_credential_fingerprint**: additive
  `NetBoxEndpoint.pushed_credential_fingerprint` (blank `CharField`) holding a
  keyed HMAC-SHA256 digest of the credentials the last **successful** push handed
  proxbox-api. Never a secret: `salted_hmac` keys off NetBox's `SECRET_KEY`, so
  the value is non-reversible and not comparable across installs. No data
  migration and no default beyond `""` — an empty fingerprint deliberately reads
  as "credentials changed" (see `views/CLAUDE.md`), so the upgrade window is
  fail-closed rather than back-filled with a guess. The writer catches
  `DatabaseError`, so a deployment that has not applied this migration yet logs a
  warning instead of failing the push.
- **0074_proxmoxendpoint_pushed_credential_fingerprint**: the Proxmox twin of
  0073 — additive `ProxmoxEndpoint.pushed_credential_fingerprint` (blank
  `CharField`, `add_field_idempotent`) recording the keyed HMAC-SHA256 digest of
  the credentials (`password`/`token_name`/`token_value`) the last successful
  push handed proxbox-api, under a **distinct salt** from the NetBox
  fingerprint. Consumed by the preflight's soft push budget: a rotated-in-place
  secret is invisible on the wire (`ProxmoxEndpointPublic` withholds the
  credential fields), so only this local receipt can tell a no-op refresh from a
  push that delivers a new secret. Empty reads as "push again" (one bounded
  extra request), never as a blocked run; the writer catches `DatabaseError`, so
  an unapplied migration degrades to the previous always-push behavior.
- **0075_fastapi_backend_key_target_fingerprint**: adds the internal SHA-256
  target fingerprint used to bind an encrypted FastAPI key to its primary and
  fallback HTTP authorities, TLS policy, and WebSocket policy. Existing rows
  intentionally remain blank and fail closed until the retained key is
  authenticated against the exact persisted target by commit-safe startup
  auto-configuration or an operator runs `proxbox_fix_tokens --fix`. Never add
  a data migration that silently fingerprints legacy rows; a mutable related
  `IPAddress` must be probed and authenticated under the same frozen target
  snapshot before trust is recorded.
- **0076_pluginsettings_hardware_discovery_sync_nic_macs**: additive,
  default-off `ProxboxPluginSettings.hardware_discovery_sync_nic_macs` feature
  gate. It uses `add_field_idempotent()` and deliberately has no data migration,
  so installations that already enabled hardware discovery do not begin native
  physical-NIC MAC writes during upgrade.
- **0077_ceph_runtime_timing_settings**: additive, idempotent DecimalFields on
  `ProxboxPluginSettings` for Ceph task timeout, polling interval, and durable
  operation lease. Existing rows receive safe defaults (`300.00`, `1.00`, and
  `360.00`); model and migration validators preserve the backend's bounded
  timing contract without an estate-specific data migration. The real-Django
  migration test applies 0076 → 0077 against an existing settings row and
  verifies all three defaults before discarding its isolated database clone.
- **0078_sync_state_last_synced_role**: adds the nullable, scalar
  `ProxboxVirtualMachineSyncState.proxmox_last_synced_role_id` ownership
  snapshot with `add_field_idempotent()`. Its retry-safe data migration copies
  only positive signed-bigint IDs from the deprecated same-named VM custom
  field, uses the migration connection alias plus bounded 500-row bulk batches,
  creates a sidecar when needed, never overwrites an existing typed value, and
  leaves legacy data intact for rollback compatibility.
- **0079_storage_nodes_text**: widens `ProxmoxStorage.nodes` from a
  255-character column to `TextField` so a complete comma-separated membership
  list survives large Proxmox estates. The database operation is expand-only:
  reversing restores historical Django state but deliberately leaves the
  PostgreSQL `text` column in place, because narrowing after a long value exists
  would block rollback or require destructive truncation. Forward, rollback,
  and reapply preserve existing and newly long values. This number can collide
  with sibling feature branches and is intentionally renumbered only at merge;
  its real-Django test discovers the sole current plugin leaf and that leaf's
  direct plugin parent dynamically instead of pinning a numbered edge.
- **0080_metrics_influxdb_secret_ref_constraints** (the metrics-security leaf)
  blanks non-conforming InfluxDB URL/token
  metadata, disables rows missing a safe URL or required query-token reference,
  appends a persistent remediation marker to comments, and masks matching fields
  in historical `core.ObjectChange` snapshots before installing database checks.
  Those historical checks durably require every enabled row to retain a
  credential-free HTTP(S) URL and nonempty exact query-token reference while
  leaving the writer reference optional. The new 0092 migration replaces that
  external-reference contract with plugin-owned HTTPS/query-token storage. Its
  destructive scrub, quarantine, marker, and audit
  masking are intentionally not reversed; rollback removes only the checks. Its
  real-Django test discovers the plugin leaf and its sole in-app parent from the
  migration graph, so a merge-time renumber changes only the migration file.
- **0081_encrypted_secret_reset_permission**: updates
  `ProxboxPluginSettings.Meta.permissions` with the separate
  `reset_encrypted_secrets` destructive-recovery permission. It changes no
  ciphertext and performs no data migration. It was developed in parallel with
  the #295/#297 branches as a colliding 0079 and renumbered to 0081 (dependency
  `0080_metrics_influxdb_secret_ref_constraints`) at merge time. Tests find
  this migration by operation content rather than its number.
- **0092_proxmox_metrics_plugin_credentials** replaces the external metrics
  token-reference columns with plugin-owned Fernet ciphertext. It clears legacy
  references, disables affected mappings, masks historical ObjectChange values,
  preserves only safe endpoint metadata, and requires operators to enter new
  credentials. The forward scrub is intentionally irreversible; rollback can
  restore schema state but cannot recreate discarded references.
- **0098_proxmoxendpoint_iana_timezone** adds the blank, non-editable
  `ProxmoxEndpoint.iana_timezone` discovery field. It has no data migration:
  sync preflight fills it best-effort from proxbox-api after node inventory is
  available, and blank remains the explicit unknown state.
- **0082_proxmoxendpoint_allow_packer_template_builds**: adds the idempotent,
  default-off `ProxmoxEndpoint.allow_packer_template_builds` capability and the
  default-false, non-editable
  `packer_template_builds_backend_authorized` confirmation field. It has no
  permissive backfill: existing endpoints remain unable to create netbox-packer
  template images until an operator enables the narrow gate in addition to
  `allow_writes`, while the confirmation field records only later successful
  proxbox-api pushes and blocks deletion after a failed revocation.

## Hierarchy backends: never assume django-mptt columns

NetBox 4.7 migrated nested group models — `dcim.DeviceRole` among them — from
django-mptt to PostgreSQL `ltree`, **dropping `tree_id`, `lft`, `rght`, and
`level`**. There, `path` is maintained by per-table triggers and must not be
written from Python, and `sort_path` carries a default plus its own trigger.

`_v0_0_15_release_data.py::seed_default_vm_roles` used to aggregate
`Max("tree_id")` and pass all four MPTT columns as `get_or_create` defaults
unconditionally. On NetBox 4.7 that raised
`FieldError: Cannot resolve keyword 'tree_id' into field` while applying
`0037_v0_0_15_release`, so a **fresh install could not run `manage.py migrate`
at all** — the failure is invisible on 4.5/4.6 and on any database that had
already applied 0037.

The fix keys off the historical model's concrete field set
(`_model_has_mptt_columns()`), which is the only trustworthy signal inside a
data migration: the model there is rebuilt from migration state, not imported,
so there is no version string to branch on. A **partial** MPTT field set is
deliberately treated as non-MPTT — half-migrated state must not produce a create
referencing a column that is already gone.

Apply the same rule to any future data migration that touches a NetBox nested
group model (`DeviceRole`, `Region`, `SiteGroup`, `Location`, `TenantGroup`,
`RackRole`, wireless LAN groups, …): supply hierarchy bookkeeping only after
confirming the columns exist, and never write `path`. Guarded by
`tests/test_seed_default_vm_roles_hierarchy.py`, which drives the callable with
fake historical models for both generations.

## Notes

- Review this directory before changing model fields or uniqueness rules.
- The squashed 0022 migration handles PostgreSQL constraint removal safely using `DROP CONSTRAINT IF EXISTS` and explicit constraint naming.
- Sync-state migrations 0065/0066 must keep NetBox's inherited
  `last_updated` as the auto-managed row timestamp and store source timestamps
  in `proxmox_last_updated`. Raw legacy backend IDs must use non-FK-attname
  fields such as `proxmox_endpoint_raw_id` and `proxmox_cluster_raw_id`; do not
  resolve proxbox-api database IDs as plugin model primary keys during backfill.
- Migration 0066 is the original per-object backfill body. Do not replace it
  with a batched helper or mark it `atomic = False`; already-applied migration
  bodies must remain immutable after staging/prod rollout.
- Storage/bridge sync-state relation conversion is split across 0067-0069.
  0067 is additive schema only and retry-safe, 0068 is non-atomic data
  conversion that can rerun after a mid-migration failure, and 0068's reverse
  must copy preserved raw values or raw/FK IDs back into the legacy JSON columns
  before 0067 removes the new columns. 0068 must not materialize full target PK
  sets; it should resolve only referenced raw IDs in bounded batches. 0069 is
  the guarded atomic cleanup/promotion to final field names and must refuse to
  drop legacy JSON columns if unresolved values were not preserved first.
- Migration 0085 removes exactly the twelve VM-only reflection custom fields,
  strips those exact keys from historical `VirtualMachine.custom_field_data`,
  and removes `ProxboxPluginSettings.custom_fields_enabled`. Its reverse uses
  the explicit definition table in the migration and rebinds each definition
  to `virtualization.virtualmachine`. Do not broaden its name tuple to shared,
  intent, branch, netbox-packer, or netbox-proxy custom fields.
- Migration 0085 has one recorded immutability exception: its reverse path was
  corrected to create bindings through the historical many-to-many through model
  instead of the live relation descriptor. A later migration cannot repair code
  that runs while 0085 itself is being reversed. The correction restores the
  same custom-field definitions and object-type binding rows, changes no schema,
  leaves the forward path unchanged, and does not affect already-applied
  databases.
- `0085_squashed_0085_0086_reflection_custom_fields` is the fresh-install
  replacement for migrations 0085 and 0086. It declares dependencies on
  `dcim.0242_ltree_paths` and `extras.0144_customfield_status` because NetBox's
  process-wide custom-field delete and search-index receivers use those current
  columns while the historical data operations run. The original migrations
  retain their published dependency graph so a database that recorded only
  0085 before those core leaves can continue through 0086 and then converge on
  the replacement. Keep both original modules: the replacement deliberately
  reuses their historical data functions so their exact forward and reverse
  behavior remains identical.
- Migration 0086 removes exactly the remaining thirty reflection custom fields
  and strips those keys, in bounded batches, from Device, Interface,
  Manufacturer, Site, DeviceRole, DeviceType, IPAddress, VLAN, Cluster,
  ClusterGroup, ClusterType, VirtualMachine, VirtualDisk, and VMInterface JSON.
  It does not backfill data. Its reverse restores the full canonical definition
  table and every available original content-type binding. At that historical
  boundary, `proxmox_node` and `proxmox_storage` survive
  because the intent pipeline still reads them as CREATE placement inputs;
  migration 0088 owns their later retirement. Other intent, branch,
  netbox-packer, and netbox-proxy fields remain out of scope for 0086.
- Migration 0087 removes the six hardware-discovery reflection custom fields
  that 0086 skipped: `hardware_chassis_manufacturer`,
  `hardware_chassis_product`, `hardware_chassis_serial`, `nic_duplex`,
  `nic_link`, and `nic_speed_gbps`. 0086's ownership check compares a field's
  label against its own definition table, and proxbox-api's inventory reconcile
  had rewritten all six -- not merely recased: `Chassis product name` became
  `Chassis Product`, and the chassis-manufacturer description moved from
  `dmidecode -t 1` to `-t 3`. The check failed closed, correctly, since it
  cannot tell a changed field from somebody else's.
- **0087's real guard is emptiness, not provenance.** This project's own two
  writers disagree about label and description, so neither is an ownership
  signal; and NetBox records no provenance at all -- there is no owner column,
  every attribute an operator can reach is mutable, and `ui_editable="hidden"`
  stops the edit form but not the REST API, so a hidden field can still be
  where an integration keeps data. Data **type** plus `ui_editable="hidden"`
  therefore only selects candidates. Any field holding a value anywhere keeps
  its definition, its bindings and its values, whoever wrote it. Deletion is
  reached only for a field of our type, not operator-editable, and empty
  everywhere. Do not weaken this to a shape check; shape cannot distinguish our
  field from an operator's, and emptiness makes that distinction unnecessary.
- **Only `None` and `""` are blank.** `custom_field_data` is raw JSON, so an
  integration can leave a list or an object in a field NetBox declares as text.
  An empty one of those is still something somebody stored, and an unexpected
  shape reads as data rather than absence. Do not extend the blank set.
- **The check runs three times, because one pass is a race.** The opening scan
  is an early exit, not the authority: the definitions are then locked with
  `select_for_update()` for the rest of the transaction so their metadata
  cannot be repurposed between check and delete, the scan is repeated under
  that lock, and `_strip_values` re-tests each key as it removes it so a value
  that landed in between is not lost. Removing any of the three reopens the
  window.
- Migration 0087's reverse carries the full production metadata --
  `ui_visible`, `ui_editable`, `weight`, `filter_logic`, `required`,
  `search_weight`, `group_name` -- and uses `get_or_create` so an
  operator-owned definition is never rewritten. It re-attaches the canonical
  binding only to a row it created or to one that is ours **and still
  empty**: forward leaves no record of what it skipped, and a populated
  field of our exact shape whose binding an operator had already removed is
  indistinguishable from one forward released, so rebinding it would expose
  that data as a Proxbox field. A row forward released is empty by
  construction and still gets its binding back. Like 0085
  and 0086, forward strips `custom_field_data` keys without journaling them, so
  values do not come back on reverse; with the emptiness gate there is nothing
  to journal. On this estate that was also confirmed directly -- all 44
  production devices and 1,459 interfaces carried no value for any of the six.
  Do not edit 0086 to fix this; it is applied on staging and production, and
  its skip is safe.
- Migration `0088_proxmox_vm_intent` is an additive, idempotent schema step for
  the plugin-owned `ProxmoxVMIntent` model. The separate
  `0089_remove_vm_intent_custom_fields` migration is the only new leaf and
  depends on the additive step. It retires exactly the ten superseded intent
  definitions. Its forward and reverse use the same three-stage emptiness,
  locking, binding-release, and populated-row protections as 0087; only the
  definition table and affected object types differ. The authoritative scan and
  stripping pass also lock affected VM and device rows with
  `select_for_update()` before reading and rewriting their JSON documents, using
  bounded iterator and bulk-update batches so a concurrent unrelated
  custom-field write cannot be overwritten. Migrations 0085-0087 are immutable.
- Migration `0090_proxbox_branch_intent` adds the plugin-owned branch safety
  gates with a soft branch primary-key and schema-ID reference; it deliberately
  has no dependency on the optional `netbox_branching` app. Migration
  `0091_remove_branch_intent_custom_fields` then retires the two superseded
  Branch definitions using 0089's complete three-stage emptiness and locking
  boundary. Forward and reverse are both no-ops when the Branch content type is
  absent. Migrations 0085-0089 remain immutable.
- Migration `0096_overwrite_vm_platform` adds the default-off global VM
  platform overwrite gate and nullable per-endpoint override. It uses the
  idempotent additive-field helper so partial legacy schemas converge safely;
  `None` on an endpoint continues to mean inherit the global setting.
- Migration `0112_overwrite_vlan` adds the default-off global VLAN overwrite
  gate and nullable per-endpoint override. It depends on the current `0111`
  leaf and uses the idempotent additive-field helper without a data migration.
- Migration `0101_single_secret_owner_openbao_references` adds nullable UUID
  references for the FastAPI, PBS, and PDM API tokens and the Firecracker agent
  token. Each operation uses `add_field_idempotent`, so a partially converged
  legacy schema can be retried without destructive data movement. The migration
  does not move Fernet material or create provider assignments; backend changes
  remain explicit runtime writes.
- Migration `0102_vm_cloudinit_openbao_references` adds nullable password and
  SSH-keypair UUID references to `ProxmoxVMCloudInit` with
  `add_field_idempotent`. It performs no data or provider migration; the
  existing `credential_reference_id`, `sshkeys`, and `sshkeys_enc` values are
  preserved unchanged.
- Migration `0103_custom_fields_request_delay_help_text` rewrites the help text
  of `ProxboxPluginSettings.custom_fields_request_delay` to mark it
  compatibility-only and adds the global
  `ProxboxPluginSettings.node_device_name_template` (default `{node}`) and the
  per-endpoint blank-means-inherit `ProxmoxEndpoint.node_device_name_template`.
  It also adds `ProxboxPluginSettings.sync_job_timeout`, defaulting to 7,200
  seconds and bounded to 3,600–604,800 seconds. No data migration; existing
  devices keep their names until the next sync applies a non-default template,
  and existing installations retain the historical two-hour job limit.

- Migration `0104_security_hardening` is the consolidated 0.0.29rc1 migration
  (it consolidates the unpublished development migrations that followed the
  0.0.27.post1 boundary). It:
  - adds default-off per-user disclosure grants without automatically granting
    access to existing users;
  - adds internal, blank-by-default connection target fingerprints to Proxmox
    and NetBox endpoints, with no approval backfill and no change to historical
    ObjectChange records;
  - changes the `FastAPIEndpoint.use_https` and `ProxmoxEndpoint.verify_ssl`
    defaults to `True` (state-only; existing rows keep their values);
  - grants a view-only settings object permission to the users behind tokens
    already configured on enabled NetBox endpoints (reverse is a no-op).

- Migration `0105_reset_implicit_openbao_storage_default` resets the historical
  global `openbao` default to Automatic only when no supported owner has an
  OpenBao credential UUID reference. It never changes endpoint overrides, and
  its reverse is a no-op.
  The published 0.0.29 candidates froze 0104, so 0105 starts the next
  release boundary.

- Migration `0106_device_sync_scope_and_netbox_token_approval` is the single
  migration for the next release unit. It adds the device-sidecar
  `proxmox_endpoint_raw_id` with `add_field_idempotent` and deliberately leaves
  every existing device row null. Historical VM IDs cannot prove current
  backend ownership after restore, reseed, or ID reuse; reconciliation stamps
  the current ID later. The forward data step clears existing remote NetBox
  endpoint approvals so
  operators explicitly approve the new token-bound fingerprint. Proxmox
  approvals are not changed, and reverse data migration is intentionally a
  no-op.

- Migration `0107_v0_0_30_release` is the single 0.0.30 migration. It
  consolidates the unpublished development migrations
  `0107_endpoint_native_cluster_binding`, `0108_ssh_service_chain`, and
  `0109_proxmoxendpoint_cloud_image_ssh_binding`. It binds Proxmox endpoints to
  native NetBox clusters, creates the endpoint-owned
  `ProxmoxEndpointService` and `ServiceSSHCredential` tables and nullable SSH
  service foreign key, and adds the Cloud Image SSH binding fields. Forward
  operations are idempotent for staging installations that already applied the
  development 0107. The migration is atomic: all schema changes, deferred
  constraints and indexes, and the ownership backfill commit or roll back
  together. All endpoint-table DDL precedes the backfill, which flushes pending
  deferred constraint triggers before the schema editor executes its deferred
  SQL at transaction exit. Those installations keep
  its ignored orphan migration-recorder row because the release migration uses
  a distinct name.
  Reversal removes the SSH-service foreign key and tables and the Cloud Image
  fields, while retaining the physical native-cluster ownership column,
  constraint, and values. Reapplication adopts that retained ownership without
  overwriting it and recreates the cleanly reversed schema.

## Links

- Parent: [`../CLAUDE.md`](../CLAUDE.md)

## Physical postcondition for objects introduced by 0107

`_release_0107_schema.py` validates the consolidated 0107 objects from the new 0108 release migration.
Keep the shared historical `_idempotent_ops.py` schema and state contract
unchanged. The final
0108 operation drains and clears any framework-deferred SQL and validates the
historical release schema inside its own atomic PostgreSQL transaction, then
emits a secret-free pending-commit receipt. The existing 0107 backfill, trigger
flush, and original deferred DDL have already committed separately.
It must remain the last operation. Reject malformed adoption rather than
silently repairing types, nullability, unique indexes, foreign keys, service
columns, declared constraints, generated IDs, or database defaults. Nullable
ownership must support multiple unbound rows; PostgreSQL 15+ NULLS NOT DISTINCT
is incompatible, and its catalog column must never be parsed on PostgreSQL 14.
The success marker requires the following successful migration command and
commit result; it is not a commit receipt by itself. Preserve deployed migration
bytes through 0107 and the conservative ownership-column reverse contract.

Expected good keys cannot mask conflicting additional unique/check/exclusion/FK
enforcement. Inspect expression and predicate column dependencies, scoped to the
five new endpoint fields and whole release-owned tables. Preserve literal CHECK
conkey zero and actual whole-row VAR attribute zero in bounded catalog node text,
including expression, predicate, and exclusion-index representations. Ordinary
expression indkey zero and automatic table dependencies alone are not whole-row
proof. Reject uninspectable representations and preserve unrelated scalar
endpoint policies. Acquire all four historical table names in stable
order with SHARE UPDATE EXCLUSIVE locks and a transaction-local lock timeout of
at most five seconds, without relaxing a shorter existing value. Hold the locks
through atomic commit; restore the prior timeout after success and let rollback
restore it after failure. ACCESS SHARE alone does not block index creation.


## Post-candidate validation boundary

Release 0.0.31rc1 adds only `0108_v0_0_31_schema_validation` after the applied,
immutable `0107_v0_0_30_release`. Keep every numbered migration through 0107
byte- and mode-identical. The unchanged private `_release_0107_schema.py`
checks objects introduced by 0107; its marker identifies that invariant while
the actual migration executing it is 0108. It must remain 0108's last operation.
The source-bound full function audit and native qualification belong to this new
migration boundary, not a relabeling of the earlier pre-candidate experiment.

The 0107 and 0108 transactions commit separately. A failure in 0108 preserves
an already committed 0107 and leaves 0108 unrecorded. Do not claim joint rollback,
rewrite deployed history, or silently repair an unexpected schema. Reverse of
0108 is a no-op for schema/data; reapply validates again. Preserve actual recorder
and data evidence for explicit reviewed recovery. The original 0107 reverse
controls remain historical and do not prove that 0108 removes those objects.
