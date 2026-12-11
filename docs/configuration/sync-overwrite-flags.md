# Sync Overwrite Flags

Proxbox decides whether each NetBox object's existing field values are
overwritten on every sync, or preserved once they exist. This is controlled by
27 boolean **overwrite** flags grouped by resource. They live in two places:

- The **plugin singleton** (`ProxboxPluginSettings`) — the global default for
  every endpoint that does not override the flag.
- The **per-Proxmox-endpoint** record (`ProxmoxEndpoint`) — each flag is a
  nullable boolean that can either *inherit* (`NULL`) or *override* the global
  value with `True` / `False`.

When the plugin sends a sync request to the FastAPI backend, it flattens the
*resolved* 27 flags into the query string. The backend (`SyncOverwriteFlags`
in `proxbox-api`) reads those raw query parameters authoritatively and
translates each `False` into a corresponding key being dropped from the
`patchable_fields` allowlist used by `rest_reconcile_async`.

## The 27 flags

| Group | Flags |
|-------|-------|
| **Device** | `overwrite_device_role`, `overwrite_device_type`, `overwrite_device_tags`, `overwrite_device_status`, `overwrite_device_description`, `overwrite_device_custom_fields` |
| **Virtual Machine** | `overwrite_vm_role`, `overwrite_vm_type`, `overwrite_vm_platform`, `overwrite_vm_tags`, `overwrite_vm_proxmox_tags`, `overwrite_vm_description`, `overwrite_vm_custom_fields`, `overwrite_vm_cloudinit` |
| **Cluster** | `overwrite_cluster_tags`, `overwrite_cluster_description`, `overwrite_cluster_custom_fields` |
| **Node Interface** | `overwrite_node_interface_tags`, `overwrite_node_interface_custom_fields` |
| **Storage** | `overwrite_storage_tags` |
| **VM Interface** | `overwrite_vm_interface_tags`, `overwrite_vm_interface_custom_fields` |
| **IP Address** | `overwrite_ip_status`, `overwrite_ip_tags`, `overwrite_ip_custom_fields`, `overwrite_ip_address_dns_name` |
| **VLAN** | `overwrite_vlan` |

The canonical list of names lives in `netbox_proxbox/constants.py::OVERWRITE_FIELDS`
and a copy is committed in `contracts/overwrite_flags.json`. The same list is
mirrored by the backend; CI on both repositories fails if the two drift.

## Tri-state inheritance

Each per-endpoint flag accepts three values:

| Endpoint value | Effective behavior |
|----------------|--------------------|
| `True` | Always overwrite the field on this endpoint, regardless of the global. |
| `False` | Never overwrite the field on this endpoint, regardless of the global. |
| Unset / `NULL` | Fall back to the global value from `ProxboxPluginSettings`. |

Resolution is implemented by `ProxmoxEndpoint.effective_overwrites()` and the
caller-side `effective_overwrites_for_endpoint(proxmox_endpoint_id)` helper in
`sync_params.py`.

All overwrite flags default to `True` except `overwrite_vm_platform`, which
defaults to `False`. `overwrite_vlan` also defaults to `False`. Proxbox
historically did not own platform on existing VMs, so upgrades preserve
operator-managed NetBox platform assignments. An endpoint whose
`overwrite_vm_platform` value is `NULL` inherits that global `False` until an
operator explicitly enables the global setting or selects **Yes** for that
endpoint. Platform is still populated when a VM is first created.

VLAN synchronization is also create-only by default. When `overwrite_vlan` is
disabled, sync links an existing VLAN that has the same VID without changing
its name, status, or tags. Sync still creates the VLAN when it is missing.
When `overwrite_vlan` is enabled, sync renames an existing VLAN to
`VLAN <vid>`, sets its status to active, and replaces its tags.

## Where to set them

- **Global defaults:** *Plugins → Proxbox → Plugin Settings*. The page renders
  one checkbox per flag.
- **Per-endpoint overrides:** open a Proxmox endpoint, click the **Settings**
  tab, then select the **Sync Overwrite** sub-tab. Each flag renders as
  tri-state Yes / No / — (inherit). Empty leaves the global value in effect;
  choose Yes or No to override. (The Settings page groups per-endpoint overrides
  into **Connection**, **Sync Modes**, **Sync Overwrite**, and **Tenant
  Assignment** sub-tabs; if a save is rejected for a validation error, the page
  automatically opens the sub-tab holding the offending field.)

The detail page of each endpoint shows the **resolved** value plus an
*Overridden* marker for any flag set explicitly on the endpoint.

## How the flags reach the backend

1. The plugin builds the flat query string in
   `sync_stages._build_base_query_params()`. Each backend SSE request carries
   one flat group of overwrite flags, so a sync covering multiple Proxmox
   endpoints is split into one SSE request per endpoint. If no endpoint exists
   or a helper is called without a concrete endpoint, the global singleton is
   used.
2. Every flag is serialized as `"true"` or `"false"`.
3. The backend resolves the flat query keys into `SyncOverwriteFlags` and
   passes the resolved object into the affected sync services.
4. Each service derives a `patchable_fields` allowlist from the flags and
   forwards it to `rest_reconcile_async` / `rest_bulk_reconcile_async`.
5. Reconcile drops any keys outside the allowlist from the PATCH body, so
   pre-existing NetBox values survive when the corresponding flag is `False`.

### VM role ownership is snapshot-aware

`overwrite_vm_role=False` uses stronger evidence than a blanket allowlist drop.
The typed `ProxboxVirtualMachineSyncState.proxmox_last_synced_role_id` value
records the DeviceRole last written by synchronization:

- If the current role differs from the snapshot, NetBox has been edited by an
  operator and sync preserves both the current role and the old snapshot.
- If the current role still equals the snapshot, it remains sync-managed and
  may roll forward when the configured default role changes.
- If an existing VM has no snapshot yet, the first sync records its current
  role without changing it. This makes upgrades fail safe.
- `overwrite_vm_role=True` releases a proven operator lock and writes the
  current configured role together with a new snapshot.

The snapshot is written only after successful VM reconciliation. Full/bulk,
individual, and sidecar-adoption paths all use the same decision matrix, and
the policy runs after the optional Python/Rust queue engine boundary.

## VM sync also enforces device flags

The `overwrite_device_role`, `overwrite_device_type`, and
`overwrite_device_tags` flags govern **two** different write paths in
`proxbox-api`. The bulk DCIM sync respects them, but a single VM sync also
materializes the VM's parent `Device` record — and prior to the fix shipped
in `proxbox-api 0.0.10+` (paired with `netbox-proxbox 0.0.13`+) that per-VM
path was reverting `device_type` to *Proxmox Generic Device* on every run.

If you are on `netbox-proxbox 0.0.13`+ and still see your custom `device_type`
reverting:

1. Confirm the paired `proxbox-api` build contains the `_ensure_device`
   patchable-fields fix (see issue [#342](https://github.com/emersonfelipesp/netbox-proxbox/issues/342)).
2. Set `overwrite_device_type=False` either globally (Plugins → Proxbox →
   Plugin Settings) or on the relevant Proxmox endpoint's Settings tab.
3. Re-run a sync; the device type should now persist across both bulk
   cluster syncs and per-VM syncs.

## Migration note

The flag set has grown across releases:

| Migration | Release | Flags added |
|---|---|---|
| `0035_overwrite_fields_expansion` | `0.0.13` | 16 per-endpoint overwrite columns (the original Device / VM / Cluster / Node Interface / Storage / VM Interface / IP base set). |
| `0036_add_overwrite_vm_type` | `0.0.15` | `overwrite_vm_type`. |
| `0037_v0_0_15_release` | `0.0.15` | `overwrite_vm_cloudinit`. |
| `0038_v0_0_16_release` | `0.0.16` | `overwrite_vm_proxmox_tags`. |
| `0039_pluginsettings_overwrite_ip_address_dns_name` | `0.0.15` | `overwrite_ip_address_dns_name`. |
| `0096_overwrite_vm_platform` | Next release | Default-off global `overwrite_vm_platform` plus nullable per-endpoint override. |
| `0112_overwrite_vlan` | Next release | Default-off global `overwrite_vlan` plus nullable per-endpoint override. |

When upgrading from `0.0.12` or earlier, run:

```bash
python manage.py migrate netbox_proxbox
```

Existing endpoint rows are preserved; new endpoint columns default to `NULL`
(inherit). The global platform and VLAN flags default to `False`. Existing
VLANs remain create-only unless an operator opts into VLAN updates.

## See also

- `proxbox-api` documentation: *Synchronization → Overwrite Flags* describes
  the backend schema and `patchable_fields` propagation.
- `netbox_proxbox/CLAUDE.md` *(internal)* — pre-commit checklist and source
  contracts that lock the 27 flags into REST serializers, forms, and tests.
