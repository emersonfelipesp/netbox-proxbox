# Proxbox

Proxbox is a NetBox plugin that synchronizes Proxmox infrastructure data into NetBox. It keeps your DCIM up-to-date with real Proxmox clusters, nodes, virtual machines, containers, backups, and Firecracker micro-VM inventory.

![netbox-proxbox architecture](docs/assets/netbox-proxbox-architecture.svg)

## What It Does

Proxbox discovers and syncs the following from Proxmox into NetBox:

- **Clusters and Nodes** — Proxmox cluster name, mode (cluster/standalone), quorum status, node count, and Proxmox VE version. Each node includes online status, IP address, CPU usage, memory usage, and uptime at sync time. Optionally link to NetBox Cluster and Device objects.
- **Virtual Machines** — VM status, resources, and configuration
- **Standalone browser console** — a permission-gated Console tab on synchronized NetBox virtual machines, with QEMU noVNC/terminal and LXC terminal access relayed through proxbox-api without another management UI or browser-visible Proxmox credentials
- **Containers (LXC)** — Container details and settings
- **Firecracker Cloud inventory** — Host pools, host-agent VMs, image templates, and provisioned micro-VMs exposed separately from QEMU/LXC
- **VM Snapshots** — Point-in-time snapshots for recovery
- **VM Backups** — Backup jobs and restore points
- **Storage** — Datastores and storage content
- **Network Interfaces and IPs** — Proxmox NICs (`net0`, `net1`) as core NetBox VM interfaces, optional guest-OS interfaces (`ens18`, `eth0`) as plugin `GuestVMInterface` rows, and IP addresses assigned to VMs and containers
- **Backup Routines** — Backup job definitions from Proxmox
- **Replications** — Replication job status and configuration
- **Data Protection Calendar** — Month and ISO-week views for backups,
  snapshots, replications, and routines, with a combined permission-aware page
  and cluster, node, virtual-machine, date-range, and event-kind filters
- **Opt-in service monitoring** — Proxmox endpoint systemd service state collected through the optional `netbox-rpc` procedure `os.linux.proxmox.show_systemctl_services`

> **Note:** All metrics (CPU, memory, uptime, etc.) are captured as point-in-time snapshots at sync time, not continuous monitoring.

Sync runs on-demand from the NetBox UI or scheduled automatically via NetBox's job system.

Backend API keys are adopted fail-closed without making the token field
mandatory. The exact URL/IP, port, and TLS policy saved in the NetBox UI is the
automatic-discovery allowlist: the plugin probes only that configured target,
never follows redirects, reuses an encrypted key only after the target accepts
it, and generates a key only for an empty backend's one-time bootstrap. With no
endpoint row, discovery is bounded to `PLUGINS_CONFIG` and same-site names
derived from NetBox's trusted public origin; it never scans the network. An
initialized backend whose key is not locally recoverable remains fail-closed
and pending. Disabled endpoint rows make no network calls. Operators can still
submit a key explicitly for manual rotation or recovery.

## Additional Optional Plugins

Proxbox can be extended with standalone companion plugins. Install only the
plugins you need; `netbox-proxbox` remains the base plugin and must be enabled
before any companion plugin. The Ceph, PBS, and PDM inventory companions
declare `netbox-proxbox>=0.0.25.post2,<0.1.0`; `netbox-packer` and `netbox-rpc`
follow the same operational conventions without declaring that package floor.
`netbox-rpc` is an *operational* companion: when it is installed,
netbox-proxbox can run audited SSH procedures against Proxmox hosts (for
example installing the proxbox-api cloud-image-build SSH key on a node, or
collecting systemd service status for an endpoint) through the netbox-rpc engine
instead of handling SSH itself. The integration is a soft dependency — see
`netbox_proxbox/integrations/rpc.py`.

A companion package being present in the virtual environment does not enable
its Django app. Proxbox registers branching signals and PDM URL overrides only
when `netbox_branching` or `netbox_pdm`, respectively, is listed in `PLUGINS`;
installed-but-disabled companions therefore remain inert. Once a companion is
enabled, its imports are mandatory and startup fails if the installation is
broken. Encryption recovery is the one fail-closed maintenance exception:
netbox-pbs older than `0.0.1.post1` may start so its migrations can run, but
recovery and key mutation remain blocked until its encrypted-field schema is
upgraded.

| Package | NetBox plugin | What it adds |
|---------|---------------|--------------|
| [`netbox-pdm`](https://github.com/emersonfelipesp/netbox-pdm) | `netbox_pdm` | Inventories Proxmox Datacenter Manager endpoints and the PVE/PBS remotes managed by PDM. It links PDM remotes back to Proxbox Proxmox endpoints and, when installed, `netbox-pbs` backup servers. |
| [`netbox-pbs`](https://github.com/emersonfelipesp/netbox-pbs) | `netbox_pbs` | Synchronizes PBS directly, manages selected PBS configuration, and links backups to NetBox and Proxbox inventory; proxbox-api handles its Proxmox deployment and backup operations. |
| [`netbox-ceph`](https://github.com/emersonfelipesp/netbox-ceph) | `netbox_ceph` | Adds read-only Ceph cluster inventory for Proxmox-managed Ceph: clusters, daemons, OSDs, pools, filesystems, CRUSH rules, flags, and health checks. |
| [`netbox-packer`](https://github.com/emersonfelipesp/netbox-packer) | `netbox_packer` | Tracks HashiCorp Packer image definitions and build execution records for Proxmox VM templates and image-factory workflows. |
| [`netbox-rpc`](https://github.com/emersonfelipesp/netbox-rpc) | `netbox_rpc` | Audited SSH/RPC procedure engine. netbox-proxbox optionally uses it to install SSH keys on Proxmox hosts and to collect Proxmox endpoint systemd service status via `netbox_proxbox.integrations.rpc`. |

Cloud-Init template-image creation through `netbox-packer` is a separately
authorized endpoint capability. The selected `ProxmoxEndpoint` must be enabled
with both `allow_writes=True` and the default-off
`allow_packer_template_builds=True`; the latter grants only netbox-packer
template builds. The Templates-tab action remains disabled until both gates
pass, and the narrow value is pushed to proxbox-api for enforcement at its
final write boundary only when the endpoint is also enabled and the broad gate
is open. Disabling the endpoint or either gate revokes that backend capability;
the endpoint detail page displays the explicit narrow assertion for audit. The
save-time push runs only after the NetBox transaction commits and records the
last backend-confirmed grant. Endpoint deletion remains blocked after an
unsuccessful revocation until proxbox-api confirms the grant is false. The two
template-build REST actions also require `core.run_proxmox_action`, recheck all
three endpoint gates before backend access, and translate the NetBox primary key
to proxbox-api's independent endpoint ID.

For a standard NetBox virtualenv install, activate the NetBox environment and
install the packages you want:

```bash
source /opt/netbox/venv/bin/activate
pip install 'netbox-pbs>=0.0.1.post1' netbox-pdm netbox-ceph netbox-packer
```

Enable the selected plugins in `netbox/netbox/configuration.py`. Keep
`netbox_proxbox` first. If you enable `netbox_pdm`, enable `netbox_pbs` before
it because PDM can link to PBS server records.

```python
PLUGINS = [
    "netbox_proxbox",
    "netbox_pbs",
    "netbox_pdm",
    "netbox_ceph",
    "netbox_packer",
]
```

Run migrations for the selected plugins, preserving the same order:

```bash
cd /opt/netbox/netbox
python3 manage.py migrate netbox_proxbox
python3 manage.py migrate netbox_pbs
python3 manage.py migrate netbox_pdm
python3 manage.py migrate netbox_ceph
python3 manage.py migrate netbox_packer
python3 manage.py collectstatic --no-input
sudo systemctl restart netbox netbox-rq
```

For `netbox-docker`, add the selected packages to `plugin_requirements.txt`,
enable the matching plugin module names in `configuration/plugins.py`, rebuild,
and run migrations:

```txt
netbox-pbs
netbox-pdm
netbox-ceph
netbox-packer
```

```bash
docker compose build
docker compose up -d
docker compose exec netbox /opt/netbox/netbox/manage.py migrate
```

Full companion-plugin details live under
[docs/companion-plugins/](./docs/companion-plugins/).

The [audited Proxmox write integration plan](./docs/companion-plugins/audited-proxmox-writes.md)
details the target Proxbox → RPC → OpenBao workflow, trust boundaries, secret and
operation matrices, procedure output chaining, migration and installation
runbook. It distinguishes existing integration from planned runtime enforcement;
publishing the plan does not enable mandatory RPC writes.

### Endpoint Enablement

Endpoint records are inventory/configuration objects even when disabled. For
`ProxmoxEndpoint`, `NetBoxEndpoint`, `FastAPIEndpoint`, `PBSEndpoint`,
`PDMEndpoint`, and companion endpoint objects that expose an `enabled` field,
`enabled=False` is a hard operational gate: netbox-proxbox keeps the row visible
in UI/API output, but status checks, backend registration, OpenAPI fetches,
sync scopes, keepalive probes, and startup/signal pushes must return before any
proxbox-api or remote-service connection attempt.

The Proxmox Endpoints list shows the `Enabled` column by default. Operators can
select multiple rows and use **Enable Selected** or **Disable Selected** to
toggle the local `ProxmoxEndpoint.enabled` flag in bulk; those list actions do
not call proxbox-api or Proxmox.

Disabled Proxmox endpoints render as a gray **Disabled** status badge on the
list, detail page, and dashboard card. These UI surfaces do not attach live
status polling metadata for disabled rows, so the browser does not repaint an
administratively disabled endpoint as a red error.

### Proxmox Endpoint Service Monitoring

Service monitoring is opt-in per `ProxmoxEndpoint`. An endpoint is eligible only
when `allow_writes=True`, `access_methods="api_ssh"`, and the endpoint has a
complete registered SSH credential. Collection is agentless from the Proxbox
plugin perspective: netbox-proxbox creates a `netbox-rpc` `RPCExecution` for the
read-only procedure `os.linux.proxmox.show_systemctl_services` with params
`{proxmox_endpoint_id, units}` and assigned object set to the endpoint. The RPC
backend uses the endpoint's own SSH credential; netbox-proxbox does not open SSH
sockets or run shell commands itself.

Execution is asynchronous. Phase 1 queues the RPC job and records a pending
`ProxmoxServiceCollection`. Phase 2 runs from the periodic service-monitoring
tick and from the endpoint **Services** tab render path: completed executions are
projected into raw `ProxmoxServiceSample` rows, latest `ProxmoxServiceStatus`
rows, and endpoint heartbeat fields. A `reachable=false` RPC result is recorded
as an unreachable node outcome, not as a projection error.

### Cloud Portal Endpoint Allowlists

`ProxmoxEndpoint.allowed_tenants` controls which Proxmox endpoint rows are
eligible for tenant-scoped API callers. An empty allow-list means the
endpoint stays in the default/global pool. A non-empty allow-list pins that
endpoint to the listed tenants.

The paired API consumer contract is intentionally asymmetric: if a tenant has
no explicit endpoint grants, it may still see global/default endpoints; once
that tenant matches any explicitly granted endpoint, the backend hides the
global pool and returns only the explicit matches. Use this to pin a tenant
such as Confitec to a single cluster without changing the default pool for
other tenants.

## Maintenance hardening notes

- **Primary endpoint secrets are encrypted at rest.** `ProxmoxEndpoint.password`,
  `ProxmoxEndpoint.token_value`, `FastAPIEndpoint.token`,
  `PBSEndpoint.token_secret`, and `PDMEndpoint.token_secret` now write through
  Fernet-encrypted `*_enc` database columns. The upgrade migration encrypts
  existing values and creates `ProxboxPluginSettings.encryption_key` if it was
  blank, so new endpoint saves do not persist those primary secrets in
  plaintext columns.
- **Encryption-key recovery is atomic and companion-aware.** The Settings page
  verifies every registered ciphertext before rotating the shared plugin key,
  or lets separately authorized operators selectively clear unrecoverable
  families after explicit destructive confirmation. When netbox-pbs is
  installed, its encrypted fallback proxbox-api key participates in the same
  rotation and reset; an unloaded companion's dormant table ciphertext plus
  missing installed companion models/tables block recovery rather than silently
  orphaning ciphertext. Registered model saves lock the
  settings row before validating ciphertext and persistence, while recovery
  locks all registered PostgreSQL tables; together these reject a writer that
  prepared ciphertext with the superseded key. Rotation also requires every
  configured proxbox-api target to return the paired versioned attestation that
  its active independent key decrypts every backend ciphertext; legacy
  source-only responses stay blocked so the plugin-key fallback cannot strand
  backend SQLite credentials. Every attempt writes a
  secret-free NetBox changelog event, and reset disables affected endpoints (or
  marks Firecracker hosts offline) until credentials are re-entered and the
  operator explicitly restores service.
- **Dual VM interface sync.** The plugin model surface supports the new
  `guest_os_model` strategy: keep Proxmox-side NICs as core
  `virtualization.VMInterface` rows named `net0`/`net1`, and store guest-agent
  OS names such as `ens18` in `GuestVMInterface`. `GuestVMInterfaceAddress`
  links those guest interfaces to the same core `ipam.IPAddress` rows already
  assigned to the core VM interface. The older `use_guest_agent_interface_name`
  flag is deprecated and only applies when `vm_interface_sync_strategy` is set
  to `legacy_rename`.
- **Operator repair path.** If Proxbox custom fields or bootstrap setup vanish
  after an upgrade, use **Repair / Rebuild Proxbox sync-state**. It has its own
  page at `/plugins/proxbox/sync-state/`, reached from the **Repair / Rebuild
  sync-state** link in the Proxbox Home page footer (it is intentionally kept
  out of the navigation menu). It queues a normal full sync job and shows
  `GET /extras/bootstrap-status` output
  for troubleshooting. See
  [Recovering / Regenerating Proxbox Data](docs/operations/recovering-proxbox-data.md).

## What's New in v0.0.34.post1

The Proxmox endpoint **SSH** tab and the endpoint add and edit form now show
only the SSH credential fields that apply to the selected credential source,
storage, and authentication method. For example, the password field appears
only for password authentication and the private-key field only for key
authentication. A field with a validation error and a value the server acts on
always stay visible, and a typed secret is emptied when its field is hidden.
Server-side validation is unchanged. There is no new database migration and no
backend change; run `collectstatic` after the upgrade.

Current source compatibility: netbox-proxbox 0.0.34.post1 requires proxbox-api 0.0.34 (the latest backend release; the latest netbox-proxbox and proxbox-api releases are always paired), with proxmox-sdk 0.0.16.post3 and netbox-sdk 0.0.13.

[Release Notes - v0.0.34.post1](docs/release-notes/version-0.0.34.post1.md).

## What's New in v0.0.34

Version `0.0.34` raises the minimum supported Python version to 3.13 and keeps
the plugin compatible with current dependency releases, including Fernet key
coercion for current cryptography and the current OpenTelemetry range. The
plugin now accepts the OpenFabric SDN fabric protocol. Its only migration,
`0111_sdn_fabric_type_openfabric`, changes migration state without changing the
database schema.

This release pairs with proxbox-api `0.0.34`. The backend now returns the
versioned encryption-status attestation required by plugin key rotation,
synchronizes SDN fabrics including OpenFabric, accepts the subtype values used
by single-guest backup synchronization, validates replication job types, and
uses the correct firewall IP set entry path for a CIDR key. Install proxbox-api
`0.0.34` first, then install netbox-proxbox `0.0.34`, run migrations and
`collectstatic`, and restart every NetBox application and worker process.


The official NetBox 4.5.x container images use Python 3.12 and cannot install
the current release. NetBox 4.5.8 through 4.5.10 remain supported on Python
3.13 or later through the real-NetBox Django matrix; container end-to-end
coverage uses the official NetBox 4.6 and 4.7 images.

[Release Notes - v0.0.34](docs/release-notes/version-0.0.34.md).

## What's New in v0.0.33.post7

This release replaces `0.0.33.post6`, which could not load its URL
configuration and must not be installed. It carries the same changes with
that defect corrected. The release is the result of a complete review of the plugin
user interface and of every call between the plugin and proxbox-api
`0.0.33.post3`. The remaining Proxbox surfaces on unrelated objects are
scoped: the **Set Proxmox intent** button, the branch intent card, and the
**Delete Selected** action on the cluster virtual machines tab appear only on
objects related to Proxbox. Cards and tabs omit every row without a value.
The firewall synchronization reads the keys that the backend returns, the
guest IP set entry update uses the correct URL, and the backend logs page
works through plugin relay views that keep the backend key on the server.
There is no new database migration and no backend change.

Release compatibility: netbox-proxbox 0.0.33.post7 requires proxbox-api 0.0.33.post3, with proxmox-sdk 0.0.16.post1 and netbox-sdk 0.0.13. Deploy proxbox-api 0.0.33.post3 before the plugin.

[Release Notes - v0.0.33.post7](docs/release-notes/version-0.0.33.post7.md).

## What's New in v0.0.33.post6

> Version `0.0.33.post6` is withdrawn. Install `0.0.33.post7`.

This maintenance release is the result of a complete review of the plugin
user interface and of every call between the plugin and proxbox-api
`0.0.33.post3`. The remaining Proxbox surfaces on unrelated objects are
scoped: the **Set Proxmox intent** button, the branch intent card, and the
**Delete Selected** action on the cluster virtual machines tab appear only on
objects related to Proxbox. Cards and tabs omit every row without a value.
The firewall synchronization reads the keys that the backend returns, the
guest IP set entry update uses the correct URL, and the backend logs page
works through plugin relay views that keep the backend key on the server.
There is no new database migration and no backend change.

[Release Notes - v0.0.33.post6](docs/release-notes/version-0.0.33.post6.md).

## What's New in v0.0.33.post5

This maintenance release removes the remaining differences between the plugin
and the proxbox-api `0.0.33.post3` contract. The template build request and
response match the backend models, firewall options previews and node option
writes use the backend field set, and the OpenBao SSH fallback sends a
recorded host fingerprint or stops. The plugin settings field
`session_acquire_concurrency` now declares the database default that
migration `0110` records, so Django no longer reports a pending model change
after an upgrade. There is no new database migration and no backend change.

[Release Notes - v0.0.33.post5](docs/release-notes/version-0.0.33.post5.md).

## What's New in v0.0.33.post4

This maintenance release shows every Proxbox tab, button, and panel on a core
NetBox object only when that object is related to Proxbox. A cluster or
virtual machine that another source owns no longer shows the Proxbox tabs.
Rows and legacy custom fields without a value are not displayed. The release
also aligns the plugin with the proxbox-api contract: intent payload keys, the
session concurrency setting, and the operator name on every Proxmox write.
There is one database migration, `0110`.

Release compatibility: netbox-proxbox 0.0.33.post4 requires proxbox-api 0.0.33.post3, with proxmox-sdk 0.0.16.post1 and netbox-sdk 0.0.13. Deploy proxbox-api 0.0.33.post3 before the plugin.

[Release Notes - v0.0.33.post4](docs/release-notes/version-0.0.33.post4.md).

## What's New in v0.0.33.post3

This maintenance release makes OpenBao credential storage strictly optional.
With Legacy Fernet-encrypted local storage selected, credential reads and
writes and every synchronization run no longer import any OpenBao integration
code, so a missing or broken OpenBao integration module can no longer fail a
sync with `No module named 'netbox_proxbox.integrations.openbao_single'`.
Storage selection is unchanged, and installations that use OpenBao keep the
same behavior. There is no database migration.

Release compatibility: netbox-proxbox 0.0.33.post3 requires proxbox-api 0.0.33.post2, with proxmox-sdk 0.0.16.post1 and netbox-sdk 0.0.13. Deploy proxbox-api 0.0.33.post2 before the plugin.

[Release Notes - v0.0.33.post3](docs/release-notes/version-0.0.33.post3.md).

## What's New in v0.0.33.post2

This maintenance release pairs the plugin with proxbox-api `0.0.33.post2`.
The backend restores the single-cluster **Sync** action when proxbox-api runs
as a standalone service (Docker or Compose); every such sync previously failed
with HTTP 400 `Could not import PLUGINS CONFIG from configuration.py`. The
plugin code is unchanged and there is no database migration.

Release compatibility: netbox-proxbox 0.0.33.post2 requires proxbox-api 0.0.33.post2, with proxmox-sdk 0.0.16.post1 and netbox-sdk 0.0.13. Deploy proxbox-api 0.0.33.post2 before the plugin.

[Release Notes - v0.0.33.post2](docs/release-notes/version-0.0.33.post2.md).

## What's New in v0.0.33.post1

This maintenance release pairs the plugin with proxbox-api `0.0.33.post1`.
The backend adds the typed Proxmox ISO download route and tolerates offline
cluster nodes during node-interface sync. The plugin secures job progress
streams with the same object permission as the NetBox job API and raises
dependency security floors. There is no database migration.

Release compatibility: netbox-proxbox 0.0.33.post1 requires proxbox-api 0.0.33.post1, with proxmox-sdk 0.0.16.post1 and netbox-sdk 0.0.13. Deploy proxbox-api 0.0.33.post1 before the plugin.

[Release Notes - v0.0.33.post1](docs/release-notes/version-0.0.33.post1.md).

## What's New in v0.0.33

This release candidate establishes stable Proxmox VE 9.3 guest UID identity.
Migration `0109_guest_uid_identity` adds `proxmox_vm_uid` and
`proxmox_cluster_uid` to VM sync state and `proxmox_cluster_uid` to the tracked
Proxmox cluster model. The UID pair is the primary guest identity when present;
the legacy endpoint, VMID, and guest-type chain remains the fallback. Existing
name-collision and `duplicate_name_resolved` behavior is unchanged.

Release compatibility: netbox-proxbox 0.0.33 requires proxbox-api 0.0.33, with proxmox-sdk 0.0.16.post1 and netbox-sdk 0.0.13. Deploy proxbox-api 0.0.33 before the plugin.

[Release Notes - v0.0.33](docs/release-notes/version-0.0.33.md).

## What's New in v0.0.32.post2

This maintenance release pairs the plugin with proxbox-api `0.0.32`, whose
cloud-provisioning contract adds the `talos` product type. It also improves
documentation-screenshot readiness checks and repairs cluster tracking for
multi-endpoint installations upgraded from older releases. There is no
database migration.

Current source compatibility: netbox-proxbox 0.0.32.post2 requires proxbox-api 0.0.32 (the latest backend release; the latest netbox-proxbox and proxbox-api releases are always paired).

[Release Notes - v0.0.32.post2](docs/release-notes/version-0.0.32.post2.md).

## What's New in v0.0.32.post1

This maintenance release aligns node inventory routes, sync-state repair, and
the command-line client with proxbox-api `0.0.31`. The backend pairing remains
unchanged.

Release compatibility: netbox-proxbox 0.0.32.post1 requires proxbox-api 0.0.31.

[Release Notes - v0.0.32.post1](docs/release-notes/version-0.0.32.post1.md).

## What's New in v0.0.32

This release makes release validation match the artifacts that proxbox-api
actually publishes. Package-index validation runs the Python runtime from the
selected package and refuses explicit PyO3/Rust requests instead of silently
running Python. A narrow advisory published-image row still exercises the paired
backend's PyO3/Rust image; its result does not gate publication. The supported pairing remains proxbox-api `0.0.31`.

Release compatibility: netbox-proxbox 0.0.32 requires proxbox-api 0.0.31.

[Release Notes - v0.0.32](docs/release-notes/version-0.0.32.md).

## What's New in v0.0.32rc1

This maintenance candidate makes public end-to-end validation admit the
selected package, source, and immutable image prerequisites once before the
matrix expands. It refuses unavailable inputs instead of substituting another
backend runtime, and it stops on terminal or unhealthy services while keeping
slow valid startups inside the existing deadlines. Plugin runtime behavior,
models, migrations, and dependencies are unchanged from `0.0.31`. The supported
backend pairing moves to proxbox-api `0.0.31`.

The staged candidate pairs netbox-proxbox 0.0.32rc1 with proxbox-api 0.0.31.

[Release Notes - v0.0.32](docs/release-notes/version-0.0.32.md).

## What's New in v0.0.31

This release adds protected native NetBox cluster binding for Proxmox endpoints,
endpoint-owned SSH application services with local Fernet or optional
netbox-openbao credential storage, and verified Cloud Image SSH bindings with
durable management receipts. It also includes integration fixes and the
`0107_v0_0_30_release` and `0108_v0_0_31_schema_validation` migrations. Deploy
proxbox-api `0.0.29` before upgrading the plugin. See
[Release Notes - v0.0.31](docs/release-notes/version-0.0.31.md).

## What's New in v0.0.31rc2

This candidate activates the exact intended backend pairing and normal workflow
defaults without changing application behavior, migration 0108 or its validator.
Current source compatibility: netbox-proxbox 0.0.31rc2 requires proxbox-api 0.0.29 or later (the release that adds endpoint-owned cluster bindings).

The exact intended pairing for this candidate is netbox-proxbox 0.0.31rc2 with proxbox-api 0.0.29. These source labels and defaults do not establish package or image availability. Publish and qualify the required backend first, then qualify this candidate through the normal release and deployment gates.

## What's New in v0.0.31rc1

This candidate adds fail-closed physical schema validation in a new 0108
migration after the immutable 0.0.30 candidate. A failed validation leaves the
prior 0107 transaction recorded and preserves its data for reviewed recovery.
See [Release Notes - v0.0.31](docs/release-notes/version-0.0.31.md).

## What's New in v0.0.30rc1

This release candidate adds protected native NetBox cluster binding,
endpoint-owned SSH application services, and verified Cloud Image SSH bindings
with durable ownership receipts. It requires the proxbox-api release that adds
endpoint-owned cluster bindings, which must be released and deployed before the
plugin. See [Release Notes - v0.0.30](docs/release-notes/version-0.0.30.md) for
features, fixes, migration behavior, permissions, and upgrade guidance.

## What's New in v0.0.29.post6

This maintenance release gives paginated guest interface address and
synchronization job lists deterministic ordering and fixes checkbox rendering
on the settings, recovery, and data-protection pages. It adds no migration and
pairs with `proxbox-api 0.0.27.post4`; the plugin and backend may be upgraded in
either order.
See [Release Notes - v0.0.29.post6](docs/release-notes/version-0.0.29.post6.md)
for upgrade guidance.

## What's New in v0.0.29.post5

This maintenance release scopes HA and operational actions to the owning
endpoint, adds grantable endpoint action permissions and capture-only operation,
correlates WebSocket completion with backend runs, and makes device ownership
claims and remote NetBox approval token-aware. It includes migration
`0106_device_sync_scope_and_netbox_token_approval` and pairs with
`proxbox-api 0.0.27.post3`.
See [Release Notes - v0.0.29.post5](docs/release-notes/version-0.0.29.post5.md)
for upgrade guidance.

## What's New in v0.0.29.post4

This maintenance release stops requiring SSH credentials for API-only Proxmox
endpoints and makes the endpoint form show write-enabled and SSH settings only
when they apply. It adds no migration.
See [Release Notes - v0.0.29.post4](docs/release-notes/version-0.0.29.post4.md)
for upgrade guidance.

## What's New in v0.0.29.post3

This maintenance release admits every NetBox 4.7 patch release (the plugin
ceiling is `4.7.99`) and makes the OCI testing appliance image install exactly
the plugin version named by its release. It adds no migration.
See [Release Notes - v0.0.29.post3](docs/release-notes/version-0.0.29.post3.md),
[v0.0.29.post3](docs/release-notes/version-0.0.29.post3.md), and
[v0.0.29.post1](docs/release-notes/version-0.0.29.post1.md) for upgrade guidance.

## What's New in v0.0.29

The documented released runtime pairing for version 0.0.29 remains netbox-proxbox 0.0.29.post6 <-> proxbox-api 0.0.27.post4 <-> proxmox-sdk 0.0.15 <-> netbox-sdk 0.0.13. This historical pairing does not satisfy the endpoint-owned cluster binding required by 0.0.31rc1.

Version 0.0.29 is the preceding security-hardening release:

- **Sensitive data:** credential export, SSH secret reads, and the settings
  runtime key require an active superuser or an explicit per-user
  sensitive-data grant.
- **Connection-target approval:** credentials are sent only to an endpoint
  target that was explicitly approved; editing the target clears approval.
- **Scoped reads:** plugin settings reads require view permission, and HA data
  covers only the Proxmox endpoints the caller may view.
- **Safer actions:** HA arm/disarm requires the grantable `run_proxmox_action`
  action, and the WebSocket sync route starts work only on an authorized,
  CSRF-protected POST.
- **Input validation:** Proxmox node, storage, guest type, VM ID, and firewall
  identifiers are validated before they reach backend request paths.
- **Secure defaults:** new endpoints default to HTTPS and TLS verification, and
  new encryption keys must be canonical Fernet keys.
- **Dependencies:** raised security floors for Django, oauthlib, PyJWT,
  social-auth-core, urllib3, and virtualenv.

Upgrade notes and the single migration `0104_security_hardening` are described
in [Release Notes - v0.0.29](docs/release-notes/version-0.0.29.md).

## What's New in v0.0.27.post1

Backend-runtime pairing: netbox-proxbox 0.0.27.post1 <-> proxbox-api 0.0.23.post3 <-> proxmox-sdk 0.0.15 <-> netbox-sdk 0.0.13. This netbox-sdk version is proxbox-api's REST dependency only and does not provide the semantic MCP bridge.

The current released runtime pairing for this release line is
`proxbox-api 0.0.23.post3`, `proxmox-sdk 0.0.15`, and `netbox-sdk 0.0.13`.

RC15 paired with `proxbox-api 0.0.23.post1` and failed the real-stack Page
Coverage gate because the expected backup inventory record was missing. RC16
pairs with post2, which restores that record, but its next Page Coverage run
failed because the mock returned no list-shaped node network response. RC17
keeps the post2 pairing and supplies Proxmox-compatible `{"data": [...]}`
network envelopes for `pve01`, `pve02`, and `pve03`. RC17 then passed Page
Coverage and the TestPyPI suites but failed every Docker E2E cell before
container startup because the backend-selection script imported the
uninstalled `packaging` module. RC18 retains the same backend pairing and
installs that dependency before selection.

- **Docker E2E backend selection restored.** Every Docker E2E matrix cell now
  installs `packaging` before the backend-selection script runs, so validation
  can reach container startup instead of failing during workflow setup.
- **Release-candidate validation complete.** RC18 passed Page Coverage,
  TestPyPI validation on Python 3.12 and 3.13, and all 66 Docker E2E cells.

- **Node network synchronization restored in the real-stack gate.** The
  disposable Proxmox OpenAPI mock now returns list-shaped network data for all
  three fixture nodes, matching the Proxmox API contract consumed by
  proxbox-api while retaining the released `0.0.23.post2` runtime pairing.

- **Backup synchronization restored in the real-stack gate.** Page Coverage now
  runs against `proxbox-api 0.0.23.post2`, which hydrates typed virtual-machine
  identity before filtering backup records so the expected backup inventory is
  present and verified.

- **Verified virtual-machine identity in release validation.** Page Coverage
  resolves each expected Proxmox VMID through the typed sync-state API, rejects
  incomplete, malformed, ambiguous, or ignored-filter responses, and verifies
  the linked NetBox virtual machine before evaluating synchronized relations.
- **Canonical sync redirect validation.** Release validation accepts the real
  Proxbox home redirect, rejects ambiguous redirect and identifier forms, and
  verifies every polled Core Job resource against the authoritative response
  header ID.
- **Authoritative E2E sync-job correlation.** Successful Proxbox sync enqueue
  responses expose the exact NetBox Core Job ID, and release validation polls
  only that record under one monotonic deadline. This prevents cache-update
  child jobs or concurrent same-name syncs from hiding or impersonating the
  triggered job.
- **Mock-safe endpoint transport budget.** Disposable Page Coverage and Docker
  E2E endpoints use an explicit 60-second Proxmox request timeout with one
  bounded retry, avoiding hosted mock-server timeouts without changing
  production endpoint defaults.
- **Deterministic mock-backed synchronization.** Disposable Page Coverage and
  Docker E2E stacks cap Proxmox fetch concurrency at one through the supported
  plugin settings API, preventing the lightweight mock server from dropping
  simultaneous VM configuration requests without changing production defaults.
- **Working REST credential-storage override.** The Proxmox endpoint API now
  accepts the existing `credential_storage_backend` field, allowing disposable
  validation stacks to select `legacy_encrypted` storage without changing the
  production OpenBao default.
- **Reliable disposable-stack validation.** The Page Coverage fixture selects
  local encrypted credential storage on its singleton settings before creating
  endpoint credentials, so the fixture remains self-contained while production
  defaults stay unchanged.
- **Locked public release validation.** Runs release metadata checks with the
  virtual environment created from the pinned publish dependency group, so
  TestPyPI and PyPI validation use the same deterministic toolchain.
- **Proxbox OCI testing appliance.** Builds a digest-pinned official NetBox image with dynamically resolved stable netbox-proxbox and proxbox-api releases, automatic plugin configuration, localhost backend communication, persistent services under `/sbin/init`, and direct `manage.py createsuperuser` administration for Proxmox OCI-to-LXC testing.
- **Virtual machines list search and filtering.** The Proxbox virtual machines page now uses NetBox's `VirtualMachineFilterSet`, exposes Results and Filters tabs, and keeps sync actions and pagination aligned with the API list view.
- **Actionable console recovery.** Console failures now distinguish a healthy backend API from missing or invalid synchronized NetBox endpoint and node relations, provide stable diagnostic codes and exact remedies, and offer the existing full synchronization repair only to authorized operators with an explicit estate-wide scope warning.
- **Feature retention.** Retains the browser-console handoff, Proxmox metrics, and human-only soft-deleted VM purge surface from earlier `0.0.26.post` releases.

Full notes: [Release Notes - v0.0.27.post1](docs/release-notes/version-0.0.27.post1.md).

## What's New in v0.0.26.post2

Current backend-runtime pairing: netbox-proxbox 0.0.26.post2 <-> proxbox-api 0.0.21.post6 <-> proxmox-sdk 0.0.13 <-> netbox-sdk 0.0.10. This netbox-sdk version is proxbox-api's REST dependency only and does not provide the semantic MCP bridge.

Paired with backend: `proxbox-api 0.0.21.post6`.

- **Production browser console handoff.** NetBox virtual-machine detail pages
  now compose the console extension through NetBox's supported `buttons()`
  hook and open the corresponding QEMU or LXC guest detail in a new tab;
  the operator then selects the Console tab. See the complete configuration,
  visibility, URL-construction, security, and test guide in
  [`docs/features/browser-console.md`](docs/features/browser-console.md).
- **Proxmox metrics.** Adds the independently configured InfluxDB metrics UI,
  API, settings, and architecture documentation.
- **Audited cleanup.** Adds the human-only page for reviewing and purging
  soft-deleted Proxbox VM inventory while preserving operator controls.

Full notes: [Release Notes - v0.0.26.post2](docs/release-notes/version-0.0.26.post2.md).

## What's New in v0.0.23.post1

Backend-runtime pairing: netbox-proxbox 0.0.23.post1 <-> proxbox-api (guest-VM-interface writer build / next release) <-> proxmox-sdk 0.0.12 <-> netbox-sdk 0.0.10.

Paired with backend: guest-VM-interface writer build / next release.

- **Universal guest OS interface model default.** `vm_interface_sync_strategy=guest_os_model` is now the default for existing installs as well as new installs; migration `0060` supersedes the `0.0.23` upgrade backfill that kept configured installs on `legacy_rename`.
- **Upgrade behavior change.** Proxmox NICs stay as `net0`/`net1` core `VMInterface` rows, guest-agent names such as `ens18` are stored in `GuestVMInterface`, and operators who want the old renaming behavior can re-select `legacy_rename` in plugin settings.

Full notes: [Release Notes - v0.0.23.post1](docs/release-notes/version-0.0.23.post1.md).

## What's New in v0.0.23

Backend-runtime pairing: netbox-proxbox 0.0.23 <-> proxbox-api (guest-VM-interface writer build / next release) <-> proxmox-sdk 0.0.12 <-> netbox-sdk 0.0.10.

Paired with backend: guest-VM-interface writer build / next release.

- **Dual VM interface sync.** Proxmox NICs stay as core `VMInterface` rows named `net0`/`net1`, while guest-agent OS interfaces such as `ens18` are stored in `GuestVMInterface` rows.
- **Shared IP ownership.** `GuestVMInterfaceAddress` links guest interfaces to the same core `ipam.IPAddress` objects already assigned to the mapped core VM interface.
- **Strategy control.** `vm_interface_sync_strategy=guest_os_model` is the new default for fresh installs; existing configured installs are backfilled to `legacy_rename` during migration `0059` so upgrades do not silently rename interfaces differently. This 0.0.23 upgrade backfill is superseded by v0.0.23.post1.

Full notes: [Release Notes - v0.0.23](docs/release-notes/version-0.0.23.md).

## What's New in v0.0.22

Backend-runtime pairing: netbox-proxbox 0.0.22 <-> proxbox-api 0.0.19.post5 <-> proxmox-sdk 0.0.12 <-> netbox-sdk 0.0.10.

Paired with backend [`proxbox-api 0.0.19.post5`](https://github.com/emersonfelipesp/proxbox-api).

- **Per-endpoint access methods.** Proxmox endpoints now expose API-only vs API+SSH transport selection, with the selected `access_methods` value sent to the backend registration payload so backend SSH paths can enforce the same gate.
- **Endpoint operator controls.** The form includes the Proxmox-side write-permission toggle, SSH credential-source selection, and a **Fetch host key** flow for pinned SSH fingerprints.
- **Inventory and API coverage.** This release includes tenant allowlists, bulk endpoint enablement, PDM endpoint sync, SDN inventory, Firecracker serializer hardening, and REST coverage for PBS/PDM endpoints plus read-only DeletionRequest and ProxmoxApplyJob audit endpoints.
- **Certification refresh.** NetBox compatibility remains `4.5.8` through `4.6.99`, now validated through NetBox `v4.6.4`.

Full notes: [Release Notes - v0.0.22](docs/release-notes/version-0.0.22.md).

## What's New in v0.0.21

Paired with backend [`proxbox-api 0.0.18.post5`](https://github.com/emersonfelipesp/proxbox-api).

- **Sync-mode filtering at source.** Per-record VM and VM-template filtering is enforced by the paired backend through `sync_mode_vm` and `sync_mode_vm_template` query params, so disabled modes no longer create dependent NetBox objects for skipped VMs.
- **Batch and stream hardening.** VM sync uses two-phase batch processing, isolates per-VM dispatch failures, matches interface-dense guest aliases by name, and emits partial-failure stream frames for operator visibility.
- **Backend SDK pairing.** This release pairs with `proxmox-sdk 0.0.12` and `netbox-sdk 0.0.10` only through the separate proxbox-api REST runtime.

Full notes: [Release Notes - v0.0.21](docs/release-notes/version-0.0.21.md).

## What's New in v0.0.20.post3

Paired with backend [`proxbox-api 0.0.17.post1`](https://github.com/emersonfelipesp/proxbox-api).

- **Disabled endpoints never connect.** Endpoint-like rows with `enabled=False` remain visible as inventory/configuration records, but Proxbox status, keepalive, backend registration, OpenAPI, sync, startup, signal, PBS, PDM, and companion endpoint paths now return before any proxbox-api or remote-service connection attempt.
- **Maintenance guardrails.** LLM and developer docs now describe the all-endpoint enabled-field invariant, and the regression suite covers PBSEndpoint/PDMEndpoint shared `EndpointBase.enabled` behavior plus shared guard wiring.

Full notes: [Release Notes - v0.0.20.post3](docs/release-notes/version-0.0.20.post3.md).

## What's New in v0.0.20.post2

Paired with backend [`proxbox-api 0.0.17.post1`](https://github.com/emersonfelipesp/proxbox-api).

- **Latest Sync Jobs on the homepage.** The plugin homepage now includes a read-only table with the five latest Proxbox sync jobs and a **View all sync jobs** button after the additional plugin endpoint cards.

Full notes: [Release Notes - v0.0.20.post2](docs/release-notes/version-0.0.20.post2.md).

## What's New in v0.0.20.post1

Paired with backend [`proxbox-api 0.0.17.post1`](https://github.com/emersonfelipesp/proxbox-api).

- **VM-template sync job wiring.** `ProxboxSyncJob` now calls the existing `sync_vm_templates()` stage, so `ProxmoxVMTemplate` inventory is populated during full/scheduled syncs instead of staying empty.

Full notes: [Release Notes - v0.0.20.post1](docs/release-notes/version-0.0.20.post1.md).

## What's New in v0.0.20

Paired with backend [`proxbox-api 0.0.17`](https://github.com/emersonfelipesp/proxbox-api).

- **IP-address ownership safety.** The paired backend prevents VM-interface IP sync from taking over an address that already belongs to another interface.
- **Interface-batch settings persistence.** `interface_batch_size` and `interface_batch_delay_ms` entered on the plugin Settings page now persist to the database.

Full notes: [Release Notes - v0.0.20](docs/release-notes/version-0.0.20.md).

## What's New in v0.0.19

Paired with backend [`proxbox-api 0.0.16`](https://github.com/emersonfelipesp/proxbox-api).

- **Historical FastAPI endpoint token drift fix (superseded).** v0.0.19 added an explicit-token recovery path for proxbox-api key rotation. Current code replaces its former bootstrap bypass with the fail-closed adoption boundary described above.
- **Canonical FastAPI trust boundary.** Direct-model and REST paths validate the backend authority before any request, reject URL injection syntax, bracket IPv6 literals, preserve omitted secret ciphertext, and treat disabled WebSocket/storage consumers as absolute no-network paths.
- **PBS/PDM `host` compatibility property.** `PBSEndpoint` and `PDMEndpoint` now expose a `host` property bridging the field-name difference with proxbox-api's SQLite column.
- **PBS/PDM `timeout_seconds` compatibility property.** Both models now expose a `timeout_seconds` property to match the proxbox-api SQLite column name.

Full notes: [Release Notes — v0.0.19](docs/release-notes/version-0.0.19.md).

## What's New in v0.0.18

Paired with backend [`proxbox-api 0.0.14`](https://github.com/emersonfelipesp/proxbox-api).

- **Full PVE 9.2 support.** New models for SDN fabrics, route maps, prefix lists, and custom datacenter CPU models, plus automated sync services. Completed per-node firewall sync. HA arm/disarm action views. `ProxmoxNode.location` field.

Full notes: [Release Notes — v0.0.18](https://emersonfelipesp.github.io/netbox-proxbox/release-notes/version-0.0.18/).

## Compatibility Matrix

| NetBox | netbox-proxbox | proxbox-api | proxbox-api internal netbox-sdk (REST only) | proxmox-sdk |
|--------|----------------|-------------|------------|-------------|
| 4.5.8-4.7.0 GA | v0.0.34.post1 | v0.0.34 | v0.0.13 | v0.0.16.post3 |
| 4.5.8-4.7.0 GA | v0.0.33.post7 | v0.0.33.post3 | v0.0.13 | v0.0.16.post1 |
| 4.5.8-4.7.0 GA | v0.0.33.post1 | v0.0.33.post1 | v0.0.13 | v0.0.16.post1 |
| 4.5.8-4.7.0 GA | v0.0.33 | v0.0.33 | v0.0.13 | v0.0.16.post1 |
| 4.5.8-4.7.0 GA | v0.0.32.post2 | v0.0.32 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.32 | v0.0.31 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.32rc2 | v0.0.31 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.32rc1 | v0.0.31 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.31 | v0.0.29 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.31rc2 | v0.0.29 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.31rc1 | proxbox-api 0.0.29 or later (the release that adds endpoint-owned cluster bindings) | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.30rc1 | proxbox-api 0.0.29 or later (the release that adds endpoint-owned cluster bindings) | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.29.post6 | v0.0.27.post4 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.29.post5 | v0.0.27.post3 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.29 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27 | v0.0.23.post2 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc18 | v0.0.23.post2 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc17 | v0.0.23.post2 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc16 | v0.0.23.post2 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc15 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc14 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc13 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc12 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc11 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc10 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| 4.5.8-4.7.0 GA | v0.0.27rc9 | v0.0.22.post1 | v0.0.13 | v0.0.13 |
| 4.5.8-4.7.0 GA | v0.0.27rc8 | v0.0.22.post1 | v0.0.13 | v0.0.13 |
| 4.5.8-4.7.0 GA | v0.0.27rc7 | v0.0.22.post1 | v0.0.13 | v0.0.13 |
| 4.5.8-4.7.0 GA | v0.0.27rc4 | v0.0.22.post1 | v0.0.13 | v0.0.13 |
| >=4.5.8 | v0.0.23.post1 | guest-VM-interface writer build / next release | v0.0.10 | v0.0.12 |
| >=4.5.8 | v0.0.23 | guest-VM-interface writer build / next release | v0.0.10 | v0.0.12 |
| >=4.5.8 | v0.0.22 | v0.0.19.post5 | v0.0.10 | v0.0.12 |
| >=4.5.8 | v0.0.21 | v0.0.18.post5 | v0.0.10 | v0.0.12 |
| >=4.5.8 | v0.0.20.post3 | v0.0.17.post1 | v0.0.9.post1 | v0.0.11.post1 |
| >=4.5.8 | v0.0.20.post2 | v0.0.17.post1 | v0.0.9.post1 | v0.0.11.post1 |
| >=4.5.8 | v0.0.20.post1 | v0.0.17.post1 | v0.0.9.post1 | v0.0.11.post1 |
| >=4.5.8 | v0.0.20 | v0.0.17 | v0.0.8.post1 | v0.0.11 |
| >=4.5.8 | v0.0.19 | v0.0.16 | v0.0.8.post1 | v0.0.9 |
| >=4.5.8 | v0.0.18.post1 | v0.0.14 | v0.0.8.post1 | v0.0.3.post1 |
| >=4.5.8 | v0.0.18 | v0.0.14 | v0.0.8.post1 | v0.0.3.post1 |
| >=4.5.8 | v0.0.17 | v0.0.13 | v0.0.8.post1 | v0.0.3.post1 |

See [COMPATIBILITY.md](COMPATIBILITY.md) for the full version compatibility table.

### NetBox support tiers

`netbox-proxbox` declares two NetBox support tiers, defined once in
[`netbox_proxbox/compat.py`](netbox_proxbox/compat.py) and shared verbatim
across the whole Proxbox plugin stack:

| Tier | NetBox range | What it means |
|---|---|---|
| **Stable** | `4.5.8` – `4.7.99` | Admitted silently. CI exercises v4.5.8, v4.5.10, v4.6.0, v4.6.6, and v4.7.0 GA. |
| **Experimental** | NetBox 4.7.x pre-release builds within the declared loader range | Loads for evaluation and warns once at startup; this is not a GA support promise. |

The GA support needs **no configuration at all** — no setting, opt-in flag, or
install step. NetBox 4.7.x pre-release builds within the declared loader range
are evaluation-only and emit an advisory warning. The existing 4.5/4.6 installs use the same package and can be
upgraded to NetBox 4.7 without changing plugin configuration or database state.

```
WARNINGS:
?: (netbox_proxbox.W001) Proxbox is running on NetBox 4.7.0-beta2, which is
   supported on an experimental basis only. Certified support covers NetBox
   4.5.8 through 4.7.99. NetBox 4.7.0-beta2 is also an upstream pre-release:
   upstream does not support pre-releases in production and does not guarantee
   an upgrade path from a pre-release to the final release. Use it for
   evaluation on disposable data only.
   HINT: The plugin itself is operational on this release; this is a maturity
   notice, not a plugin fault. Do not treat it as clearance to run a NetBox
   pre-release in production — that restriction is upstream's, and silencing
   this notice does not lift it. On an evaluation install you can quiet it with
   PLUGINS_CONFIG['netbox_proxbox']['silence_netbox_compatibility_warning'] = True.
```

It is a warning, never an error — it cannot block NetBox from starting.

**Silencing is for evaluation installs only.** The
notice above is the only thing telling you the release is unsupported upstream
and has no guaranteed upgrade path to GA; quieting it does not change either
fact. It does not admit a later prerelease or GA build.

**To silence it**, set the key in this plugin's `PLUGINS_CONFIG` entry:

```python
PLUGINS_CONFIG = {
    "netbox_proxbox": {"silence_netbox_compatibility_warning": True},
}
```

That silences both the system check and the startup log line.

> Django's own `SILENCED_SYSTEM_CHECKS` is honoured too, but **not from
> `configuration.py`** — NetBox's `settings.py` imports an explicit list of
> named settings and that one is not on it, so setting it there has no effect.
> It only applies through NetBox's `local_settings.py` hatch, which upstream
> labels unsupported. Use the `PLUGINS_CONFIG` key above.

NetBox releases below `4.5.8` and above `4.7.99` are refused by NetBox's stock
plugin version gate. Pre-release builds receive an advisory warning; exact GA
source and dependency provenance are verified by the CI matrix.

> **Upgrading to NetBox 4.7 means upgrading the whole plugin stack.** A
> Proxbox-family plugin left at the old `4.6.99` ceiling does not stop NetBox
> from starting — `settings.py` catches the incompatibility, warns, and
> **silently skips that plugin**. The symptom is an absence (missing views, API
> routes and jobs), not an error, and a health probe against NetBox still
> passes. Upgrade `netbox-proxbox`, `netbox-ceph`, `netbox-packer`,
> `netbox-pbs` and `netbox-pdm` together, then confirm each is registered with
> `apps.is_installed(...)`. On 4.5.8–4.6.x, mixed versions remain fine.

> **On upgrades.** Keep all installed Proxbox-family plugins on GA-capable
> releases before upgrading NetBox. The 4.5.8 floor remains supported, while
> the declared ceiling is now `4.7.99`.

## Requirements

- NetBox 4.5.8 through 4.7.99, including official v4.7.0 GA
- Verified with NetBox v4.5.8 through v4.5.10, v4.6.0 through v4.6.6, and
  exact v4.7.0 commit `5f06007e4c9bacc93ce17c1e645fc1143d60df3d`; the source
  matrix verifies release metadata and installs commit-bound, hash-checked
  Python 3.13/Linux dependency locks
- Python 3.13+
- Proxmox VE 7.x, 8.x, or 9.x (PVE 9 requires `VM.GuestAgent.Audit` on the API role; see "Troubleshooting" below for the PVE 9 auth checklist)
- Proxbox API backend as a separately deployed service (see below)

## Quick Start

Choose the installation path that matches your NetBox deployment:

- **Standard NetBox install (venv on host):** follow steps below.
- **NetBox Docker install (`netbox-docker`):** use the Docker-specific workflow in [Installing the Plugin in Docker-Based NetBox Deployments](./docs/installation/3-installing-plugin-docker.md).
- **Disposable Proxmox VE test LXC:** use the [validated all-in-one OCI testing appliance](./docs/installation/proxmox-oci-appliance.md), which bundles NetBox, the latest stable PyPI plugin, proxbox-api, PostgreSQL, and Redis and includes an immutable reference for reproducible Proxmox pulls.

1. **Install the plugin** into your NetBox virtual environment (host/venv deployment):

   ```bash
   cd /opt/netbox/netbox
   git clone https://github.com/emersonfelipesp/netbox-proxbox.git
   source /opt/netbox/venv/bin/activate
   pip install -e ./netbox-proxbox
   ```

2. **Enable the plugin** in `netbox/netbox/configuration.py`:

   ```python
   PLUGINS = ["netbox_proxbox"]
   ```

3. **Run migrations and collect static files:**

   ```bash
   python3 manage.py migrate netbox_proxbox
   python3 manage.py collectstatic --no-input
   sudo systemctl restart netbox
   ```

4. **Install the Proxbox API backend:**

   ```bash
   mkdir -p /opt/proxbox-api
   cd /opt/proxbox-api
   python3 -m venv venv
   source venv/bin/activate
   pip install proxbox-api
   uvicorn proxbox_api.main:app --host 0.0.0.0 --port 8800
   ```

   Or use Docker (the published image runs **nginx** on port **8000** inside the container, in front of **uvicorn**):

   ```bash
   docker run -d --name proxbox-api -p 8800:8000 emersonfelipesp/proxbox-api:latest
   ```

   **HTTPS with mkcert (optional):** the backend also publishes **`emersonfelipesp/proxbox-api:latest-mkcert`** (and `:<version>-mkcert`). **nginx** terminates **TLS** there (mkcert certs) on **`PORT`** (default **8000**); add more certificate names or IPs with **`MKCERT_EXTRA_NAMES`** (comma- or space-separated). Example:

   ```bash
   docker run -d --name proxbox-api-tls \
     -p 8800:8000 \
     -e MKCERT_EXTRA_NAMES='proxbox.backend.local' \
     emersonfelipesp/proxbox-api:latest-mkcert
   ```

   Point your NetBox **ProxBox API** endpoint at `https://<host>:8800` (or your mapped port). Trust the mkcert root on clients if needed; see the [proxbox-api README](https://github.com/emersonfelipesp/proxbox-api/blob/main/README.md) for build flags, `CAROOT`, and details.

5. **Configure endpoints in NetBox:**

   - Go to **Plugins > Proxbox**
   - Create a **Proxmox API** endpoint (your Proxmox host URL and token).
     The Proxmox user/token must hold a role with `Datastore.Audit`,
     `Sys.Audit`, `VM.Audit`, `VM.Monitor`, **and `VM.GuestAgent.Audit`**.
     `VM.GuestAgent.Audit` is required on Proxmox VE >= 9 for the backend to
     pull VM IPs through the QEMU guest agent — without it, VMs sync but
     their IP addresses are missing from NetBox. See the proxbox-api docs
     [Required Proxmox role privileges](https://github.com/emersonfelipesp/proxbox-api/blob/main/docs/getting-started/configuration.md#required-proxmox-role-privileges)
     for the `pveum role add` command.
   - Create a **NetBox API** endpoint (your NetBox URL and token)
   - Create a **ProxBox API** endpoint (the backend from step 4)

6. **Run your first sync:**

    Click **Full Update** on the Proxbox home page. Progress appears in real-time.

## NetBox Docker Install Option

If your NetBox runs with `netbox-community/netbox-docker`, install the plugin through the Docker plugin files in your NetBox Docker project:

1. Add plugin requirements to `plugin_requirements.txt` (PyPI or Git):

   ```txt
   netbox-proxbox
   # or
   # netbox-proxbox @ git+https://github.com/emersonfelipesp/netbox-proxbox.git
   ```

2. Enable the plugin in `configuration/plugins.py`:

   ```python
   PLUGINS = ["netbox_proxbox"]
   ```

3. Rebuild and restart NetBox:

   ```bash
   docker compose build
   docker compose up -d
   ```

4. Run migrations in the NetBox container:

   ```bash
   docker compose exec netbox /opt/netbox/netbox/manage.py migrate
   ```

For complete Docker installation instructions, validation checks, and Git/source install examples, see [docs/installation/3-installing-plugin-docker.md](./docs/installation/3-installing-plugin-docker.md).

## Scheduled Sync

Proxbox sync jobs run on NetBox's **`default`** RQ queue. A standard NetBox installation already ships a `netbox-rq` systemd service that runs:

```
manage.py rqworker high default low
```

Check whether it is running before doing anything else:

```bash
sudo systemctl status netbox-rq
```

If it is **active (running)**, you have nothing extra to configure — Proxbox jobs will be picked up automatically.

If the service is **inactive or missing**, enable it:

```bash
sudo systemctl enable --now netbox-rq
```

The unit file is provided by NetBox at `contrib/netbox-rq.service` in the NetBox repository. If you need to create it manually, copy it from there and run:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now netbox-rq
```

> **Upgrading from an older Proxbox release?** Jobs used to be enqueued on the `netbox_proxbox.sync` queue. The stock `netbox-rq` service does not listen to that queue, so old-style jobs will not run. New jobs always use `default` and are picked up without any changes.

Disabled `ProxmoxEndpoint` rows are hard-excluded from operational reads and
sync jobs. The scheduler, CLI sync command, dashboard cards, keepalive checks,
HA/storage/firewall/SDN/datacenter live reads, backend endpoint preflight, and
stale scheduled job parameters all filter to `enabled=True` before contacting
proxbox-api or Proxmox. To pause a production endpoint, set **Enabled** to
false; the row remains visible in the API and UI but no connection attempt is
made for that endpoint.

### Schedule a sync

1. In NetBox, go to **Proxbox > Schedule Sync**.
2. Choose one or more sync types (**All**, Devices, VMs, Storage, etc.).
3. Optionally set a **Schedule at** time and a **Recurs every** interval in minutes (e.g. `1440` for daily).
4. Click **Schedule**.

Track job status under **Proxbox > Sync Jobs** or **Operations > Background Jobs**.

### Job timeout

Proxbox sync jobs default to a **7200-second (2-hour) RQ wall-clock limit**. NetBox's default `RQ_DEFAULT_TIMEOUT` is only 300 s, which would kill long syncs. If valid synchronization runs take longer than two hours, open **Proxbox > Settings** and increase **Synchronization job timeout (seconds)**. The setting accepts 3600–604800 seconds and applies only to jobs enqueued after it is saved; already-running jobs retain their original RQ timeout.

### Troubleshooting

| Symptom | Likely cause | Fix |
|---------|-------------|-----|
| Job stays **`pending`** | No RQ worker running, or worker not listening to `default` queue | Start/restart `manage.py rqworker` |
| Job stays **`running`** for a long time | Proxbox API is still syncing or stream is slow | Check the job **Log** tab; wait or inspect the backend |
| Job **`errored: JobTimeoutException`** | RQ wall-clock limit exceeded | Increase **Synchronization job timeout (seconds)** under **Proxbox > Settings**, then enqueue a new job |
| Disabled endpoint still appears in `/api/plugins/proxbox/endpoints/proxmox/` | Expected API behavior; disabled rows remain inventory records | Leave it disabled to prevent all connection attempts. Re-enable only when the endpoint should participate in cards, checks, and sync jobs again. |
| VM IP addresses stay empty after upgrade | The separate `proxbox-api` backend is too old, is on the v0.0.13/v0.0.14 agent-flag warning window, existing VMs still lack `proxmox_vm_id`, or the Proxmox role lacks guest-agent privileges | Check the FastAPI card warning on the Proxbox home page. Run `proxbox-api >= 0.0.13` at minimum; if the warning references PR #156, install a backend build containing that fix or the next fixed backend release. Then run **Full Update** so existing VMs get `proxmox_vm_id` before the IP-address stage runs. For PVE 9, also confirm `VM.GuestAgent.Audit`. |
| **HTTP 401 Authentication failed!** against Proxmox VE 9.x | A stale stored token is overriding fresh password credentials, or the role is missing PVE 9 permissions | On the Proxmox endpoint edit page, tick **"Clear stored API token on save"** (and/or **"Clear stored password on save"**) to wipe the unused secret. The form rejects rows that end up with neither a password nor a complete `(token name, token value)` pair. Confirm the role on Proxmox grants `Datastore.Audit`, `Sys.Audit`, `VM.Audit`, and on PVE 9 also `VM.GuestAgent.Audit`. The plugin now surfaces the upstream PVE 9 error message in the UI instead of `"Unknown error."`, which makes "no such realm" / "expired token" / "missing privilege" failures self-diagnosing. |

#### Switching credentials cleanly (PVE 9 friendly)

The Proxmox endpoint edit form preserves the stored password and token value
when you submit blank masked fields — that is intentional for partial edits.
When you genuinely want to **switch** auth modes (for example, password → token
or vice versa, or rotate a leaked secret), tick the matching **"Clear
stored …"** checkbox so the unused credential is wiped on save. Clearing the
token always clears **both** `token name` and `token value` together so the row
never persists in a half-token state.

## Documentation

Full documentation is available at [emersonfelipesp.github.io/netbox-proxbox](https://emersonfelipesp.github.io/netbox-proxbox/).

Key pages:

- [Installation Guide](https://emersonfelipesp.github.io/netbox-proxbox/installation/2-installing-plugin-git/)
- [Backend Setup](https://emersonfelipesp.github.io/netbox-proxbox/installation/backend-setup/)
- [Endpoint Auto-Configuration](https://emersonfelipesp.github.io/netbox-proxbox/developer/endpoint-autoconfiguration/)
- [Scheduled Sync](https://emersonfelipesp.github.io/netbox-proxbox/features/scheduled-sync/)
- [REST API](https://emersonfelipesp.github.io/netbox-proxbox/api/)
- [Semantic MCP bridge](https://emersonfelipesp.github.io/netbox-proxbox/api/semantic-mcp-bridge/)
- [Certification Evidence](https://emersonfelipesp.github.io/netbox-proxbox/certification/)
- [Application Packet](https://emersonfelipesp.github.io/netbox-proxbox/application-packet/)

## Community

- GitHub Discussions: https://github.com/orgs/emersonfelipesp/discussions

## LLM Agent Safety

> **Before any destruction-adjacent operation, read `AGENTS.md` §"LLM Agent Safety Guardrails".**

Proxbox protects VM destruction behind a five-lock chain. LLM agents **MUST NOT**:
- Autonomously set `apply_destroy_confirmed=True`
- Submit the confirmation phrase `"allow-edit-and-add-actions"` on a user's behalf
- Approve a `DeletionRequest` as the same user who created it (`self_approve_allowed=False`)

The `DeletionRequest` REST endpoint (`/api/plugins/proxbox/deletion-requests/`) is read-only — enforced by `netbox_proxbox/api/views.py::DeletionRequestViewSet.http_method_names = ["get", "head", "options"]`. Pinned by `tests/test_static_guardrails.py`.

The plugin contains a read-only semantic producer manifest for a future
compatible netbox-sdk bridge. No
released SDK identity is activated yet: the checked activation artifact remains
blocked, so the API root omits `mcp` and `/api/plugins/proxbox/mcp/` returns 503
until one exact immutable SDK passes the paired CI vectors. The future
bridge exposes sync-job listing and guarded scheduling through the existing DRF
endpoint; the plugin does not run a separate MCP server or store a second
credential.
Scheduling is advertised as destructive because reconciliation can remove
stale NetBox inventory records, not because it deletes Proxmox infrastructure.
Once activated, agents use netbox-sdk's generic `plugin_list_tools` and
`plugin_call_tool` envelope; the descriptor names are not standalone MCP tools.
Bridge v1 accepts
13 explicit concrete `sync_stages`, an optional fail-closed Proxmox endpoint
scope, strict RFC 3339 scheduling, and an exactly-one-unit bounded `recurrence`.
It does not expose the legacy REST `netbox_endpoint_ids` scope. The MCP
mutation opt-in is server-wide, not per tool, and ambiguous write outcomes must
never be auto-retried. Integer JSON endpoint-ID literals retain the full signed
64-bit range, while integral float/Decimal forms normalize only through
`9007199254740991` to prevent rounded identity. The complete discovery flow,
executable examples, error handling, compatibility policy, and agent checklist are in the
[Semantic MCP Bridge guide](https://emersonfelipesp.github.io/netbox-proxbox/api/semantic-mcp-bridge/).

## Contributing

See [DEVELOP.md](./DEVELOP.md) for development setup and contribution guidelines.

Gitea pull-request CI runs the quality/mocked suite before strict docs/package
validation on the shared capacity-bounded Python runner. One repository-wide
concurrency group covers all refs without auto-cancelling protected or immutable
evidence. Both jobs require at least 384 MiB free and print the measured and
required KiB before environment creation. That floor is based on a 195,498 KiB
locked quality environment plus the 42,021 KiB source tree, leaving 155,697 KiB
of measured residual capacity before transient operations. The hosted preflight
reports the exact available capacity; serialization and cacheless operation
bound the remaining pressure. Both jobs set `UV_NO_CACHE=1` and always
remove environments, tool caches, output trees, and generated bytecode. Quality
installs the locked `test`, `dev`, and `cli` optional extras with `--no-dev`;
the serialized docs job owns the separate MkDocs `dev` and exact packaging
`publish` dependency groups and builds without an isolated floating tool
environment. Keep those scopes separate so concurrent caches, duplicate docs
dependencies, or floating package tools cannot exhaust or drift on the runner.
Each job also scrubs those paths before use; stale generated-state symlinks are
removed without traversal and fail that run closed, protecting reused workspaces
from redirected writes or stale package evidence.

## Support the Project

If Proxbox has been useful for you, consider supporting the project on GitHub Sponsors:

[Sponsor Me!](https://github.com/sponsors/emersonfelipesp)
