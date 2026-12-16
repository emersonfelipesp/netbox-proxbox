# Compatibility Matrix

> `proxbox-api` is a separately deployed backend service, not a Python package dependency.
> `netbox-proxbox` communicates with it over REST, SSE, and WebSocket.

## NetBox support tiers

Declared once in [`netbox_proxbox/compat.py`](netbox_proxbox/compat.py) and
vendored byte-identically across the whole Proxbox plugin stack
(`netbox-proxbox`, `netbox-ceph`, `netbox-packer`, `netbox-pbs`, `netbox-pdm`):

| Tier | NetBox range | Constant | Behaviour |
|---|---|---|---|
| Stable | `4.5.8` – `4.7.99` | `STABLE_MIN_NETBOX_VERSION` / `STABLE_MAX_NETBOX_VERSION` | Admitted silently. CI exercises NetBox 4.5.8, 4.5.10, 4.6.0, 4.6.6, and 4.7.0; the rest of the 4.7 patch series up to 4.7.99 (for example 4.7.2) is admitted by the numeric gate without a dedicated CI cell. |
| Experimental | NetBox 4.7.0 pre-release builds within the declared loader range | Advisory warning via system check `netbox_proxbox.W001`; not a GA support promise. |

`PluginConfig.min_version` is `4.5.8` and `PluginConfig.max_version` is
`4.7.99`, so every NetBox 4.7 patch release (4.7.0, 4.7.2, and later; only 4.7.0 has a dedicated CI cell) is admitted without a plugin update. Official NetBox 4.7 GA is stable, so an operator can upgrade
NetBox without changing plugin configuration or database state. Pre-release
builds are outside the GA promise and receive an advisory warning.

The official NetBox 4.5.x container images use Python 3.12 and cannot install
the current plugin, which requires Python 3.13 or later. NetBox 4.5.8 through
4.5.10 remain supported on Python 3.13 or later and are covered by the
real-NetBox Django matrix. Container end-to-end coverage uses NetBox 4.6 and
4.7 images.

Anything below `4.5.8` or above `4.7.99` is refused by NetBox's own plugin
version gate. The pre-release advisory is silenceable through the
`silence_netbox_compatibility_warning` key in this plugin's `PLUGINS_CONFIG`
entry.

On a NetBox pre-release, the advisory looks like this:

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

It is a warning, never an error, so it cannot block NetBox from starting.
Silence it only on evaluation installs: quieting it does not change the fact
that the release is unsupported upstream and has no guaranteed upgrade path to
GA. Set the key in this plugin's `PLUGINS_CONFIG` entry:

```python
PLUGINS_CONFIG = {
    "netbox_proxbox": {"silence_netbox_compatibility_warning": True},
}
```

Django's own `SILENCED_SYSTEM_CHECKS` is not read from `configuration.py`
(NetBox imports an explicit list of settings), so use the `PLUGINS_CONFIG` key.

> **The current source contract applies to the next published package.** Older
> artifacts retain their historical ceiling; install the GA-capable package
> before upgrading a production NetBox instance.

### Upgrading to NetBox 4.7 means upgrading the whole plugin stack

A Proxbox-family plugin left at the old `4.6.99` ceiling does **not** stop
NetBox from starting. `netbox/settings.py` catches `IncompatiblePluginError`,
emits a Python `warnings.warn`, and **skips that plugin** — NetBox comes up
without it.

That is easy to miss and worth stating plainly, because the quiet failure is
the dangerous one. `warnings.warn` does not reach the application log in a
normal production deployment, so the visible symptom is not an error but an
*absence*: the plugin's navigation entries, views, REST API routes, and
background jobs are simply gone, and anything that depended on them fails later
and further away. A health probe against NetBox itself still returns 200.

So before upgrading to NetBox 4.7, upgrade **every** installed Proxbox-family
plugin to a GA-capable release, and afterwards verify each one is actually
registered rather than trusting that NetBox started:

```bash
python manage.py shell -c "from django.apps import apps; print([p for p in ('netbox_proxbox','netbox_pbs','netbox_pdm','netbox_ceph','netbox_packer') if apps.is_installed(p)])"
```

Older NetBox 4.5/4.6 installations remain supported by the same package.

### netbox-branching compatibility and branch-isolation safety

`netboxlabs-netbox-branching` declares `max_version = "4.6.99"` (checked
through `1.0.3`), so on NetBox 4.7 **NetBox skips those releases** — the package stays
importable, but its Django app is absent from `INSTALLED_APPS` and its models
and schemas do not exist. Production uses `1.2.0-beta1`, which loads on NetBox
`4.7.0`. Upstream labels `1.2.0-beta1` as testing-only and promises no upgrade
path; the real integration cell is tracked with issue #328.

If you use branch-isolated sync (`branching_enabled = True`), install a
`netbox-branching` release compatible with the active NetBox version and verify
that `apps.is_installed("netbox_branching")` is true. The availability detector
requires the loaded app rather than an importable package. A sync configured for
isolation now fails closed on netbox-proxbox's `ProxboxSyncJob.run()`, individual
Sync Now actions, the create-instance request, and the `pxb sync run`
management-command path when the app was skipped, is missing, cannot import, or
the setting cannot be read safely. These paths stop before backend transport
instead of silently reconciling against `main`. When isolation is enabled,
request handlers also require an active branch that is freshly `READY` and has
a usable `schema_id`; otherwise they return HTTP 409 and direct the operator to
activate a branch or disable branch isolation. They never auto-create branches.
A job also refuses a provisioned `READY` branch without a usable `schema_id`,
and its local ORM reconciliation phases run with that branch activated before
the schema-scoped backend stages. Ownership is claimed before the branching
settings snapshot or audit write. The provisioned branch ID, name, and schema ID
are persisted before backend authentication. Branch status is refreshed and
required to remain `READY` immediately before every activation and before
merge. Each completed cluster/node, firewall, datacenter, or VM-template phase
is checkpointed before the next phase or SSE starts. An SSE exception
checkpoints the accumulated local evidence again before it is re-raised. A
failed local phase fails the job before merge, leaving the branch open with a
recorded disposition. After merge, the wrapper verifies the returned status. On
`1.2.0-beta1`, a no-change `Branch.merge()` returns while the branch remains
`READY`; Proxbox confirms that `get_unmerged_changes()` is empty, leaves the
branch open, and records `no_changes_left_open` with its branch ID and name.
Operators archive empty branches through the netbox-branching UI. A `READY`
branch that still has changes is also left open. The job data and log name
isolation failures and direct the operator to install a compatible release or
set `branching_enabled=False` explicitly.

`branching_enabled_settings()` continues to raise on an unavailable configured
boundary so future callers default to the safe behavior. The companion plugins
do not all call this wrapper or enforce the same entry-point ordering today;
their adoption is tracked separately in each companion repository.

Installations that do not use branching are unaffected.

**GA evidence.** The required real-NetBox Django matrix retains the 4.5 and 4.6
cells for backward compatibility and adds exact NetBox `v4.7.0` at commit
`5f06007e4c9bacc93ce17c1e645fc1143d60df3d`. Every cell checks the checked-out
commit, final `release.yaml` metadata, and upstream requirements checksum before
installing a reviewed Python 3.13/Linux lock with artifact hashes and an
explicit PyPI first-index policy.

Current source compatibility: netbox-proxbox 0.0.34.post3 requires proxbox-api 0.0.36.post1 (the latest backend release; the latest netbox-proxbox and proxbox-api releases are always paired), with proxmox-sdk 0.0.16.post3 and netbox-sdk 0.0.13. The netbox-sdk version is proxbox-api's REST dependency only and does not provide the semantic MCP bridge.

Current released runtime pairing: netbox-proxbox 0.0.34.post3 <-> proxbox-api 0.0.36.post1 <-> proxmox-sdk 0.0.16.post3 <-> netbox-sdk 0.0.13. Deploy proxbox-api 0.0.36.post1 before netbox-proxbox 0.0.34.post3.

The first row declares the current released pairing. The following rows
preserve the released runtime pairing, staged candidates, and preceding
releases.

| netbox-proxbox | NetBox | Python | proxbox-api | proxbox-api internal netbox-sdk (REST only) | proxmox-sdk |
|---|---|---|---|---|---|
| v0.0.34.post3 | 4.5.8-4.7.0 GA | >=3.13 | v0.0.36.post1 | v0.0.13 | v0.0.16.post3 |
| v0.0.34.post2 | 4.5.8-4.7.0 GA | >=3.13 | v0.0.36 | v0.0.13 | v0.0.16.post3 |
| v0.0.34.post1 | 4.5.8-4.7.0 GA | >=3.13 | v0.0.34 | v0.0.13 | v0.0.16.post3 |
| v0.0.34 | 4.5.8-4.7.0 GA | >=3.13 | v0.0.34 | v0.0.13 | v0.0.16.post3 |
| v0.0.33.post7 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.33.post3 | v0.0.13 | v0.0.16.post2 |
| v0.0.33.post6 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.33.post3 | v0.0.13 | v0.0.16.post2 |
| v0.0.33.post5 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.33.post3 | v0.0.13 | v0.0.16.post2 |
| v0.0.33.post4 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.33.post3 | v0.0.13 | v0.0.16.post2 |
| v0.0.33.post3 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.33.post2 | v0.0.13 | v0.0.16.post2 |
| v0.0.33.post2 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.33.post2 | v0.0.13 | v0.0.16.post2 |
| v0.0.33.post1 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.33.post1 | v0.0.13 | v0.0.16.post1 |
| v0.0.33 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.33 | v0.0.13 | v0.0.16.post1 |
| v0.0.32.post2 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.32 | v0.0.13 | v0.0.15 |
| v0.0.32.post1 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.31 | v0.0.13 | v0.0.15 |
| v0.0.32rc2 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.31 | v0.0.13 | v0.0.15 |
| v0.0.32rc1 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.31 | v0.0.13 | v0.0.15 |
| v0.0.31 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.29 | v0.0.13 | v0.0.15 |
| v0.0.31rc2 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.29 | v0.0.13 | v0.0.15 |
| v0.0.31rc1 | 4.5.8-4.7.0 GA | >=3.12 | proxbox-api 0.0.29 or later (the release that adds endpoint-owned cluster bindings) | v0.0.13 | v0.0.15 |
| v0.0.30rc1 | 4.5.8-4.7.0 GA | >=3.12 | proxbox-api 0.0.29 or later (the release that adds endpoint-owned cluster bindings) | v0.0.13 | v0.0.15 |
| v0.0.29.post6 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.27.post4 | v0.0.13 | v0.0.15 |
| v0.0.29.post5 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.27.post3 | v0.0.13 | v0.0.15 |
| v0.0.29.post4 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.27.post3 | v0.0.13 | v0.0.15 |
| v0.0.29.post3 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| v0.0.29.post2 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| v0.0.29.post1 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| v0.0.29 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| v0.0.29rc3 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| v0.0.29rc2 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| v0.0.29rc1 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| v0.0.27.post1 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post3 | v0.0.13 | v0.0.15 |
| v0.0.27 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post2 | v0.0.13 | v0.0.15 |
| v0.0.27rc18 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post2 | v0.0.13 | v0.0.15 |
| v0.0.27rc17 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post2 | v0.0.13 | v0.0.15 |
| v0.0.27rc16 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post2 | v0.0.13 | v0.0.15 |
| v0.0.27rc15 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| v0.0.27rc14 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| v0.0.27rc13 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| v0.0.27rc12 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| v0.0.27rc11 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| v0.0.27rc10 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.23.post1 | v0.0.13 | v0.0.15 |
| v0.0.27rc9 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.22.post1 | v0.0.13 | v0.0.13 |
| v0.0.27rc8 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.22.post1 | v0.0.13 | v0.0.13 |
| v0.0.27rc7 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.22.post1 | v0.0.13 | v0.0.13 |
| v0.0.27rc4 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.22.post1 | v0.0.13 | v0.0.13 |
| v0.0.26.post1 | 4.5.8-4.7.0 GA | >=3.12 | v0.0.20 | v0.0.10 | v0.0.13 |
| v0.0.23.post2 | >=4.5.8 | >=3.12 | guest-VM-interface writer build / next release | v0.0.10 | v0.0.12 |
| v0.0.23.post1 | >=4.5.8 | >=3.12 | guest-VM-interface writer build / next release | v0.0.10 | v0.0.12 |
| v0.0.23 | >=4.5.8 | >=3.12 | guest-VM-interface writer build / next release | v0.0.10 | v0.0.12 |
| v0.0.22 | >=4.5.8 | >=3.12 | v0.0.19.post5 | v0.0.10 | v0.0.12 |
| v0.0.21 | >=4.5.8 | >=3.12 | v0.0.18.post5 | v0.0.10 | v0.0.12 |
| v0.0.20.post3 | >=4.5.8 | >=3.12 | v0.0.17.post1 | v0.0.9.post1 | v0.0.11.post1 |
| v0.0.20.post2 | >=4.5.8 | >=3.12 | v0.0.17.post1 | v0.0.9.post1 | v0.0.11.post1 |
| v0.0.20.post1 | >=4.5.8 | >=3.12 | v0.0.17.post1 | v0.0.9.post1 | v0.0.11.post1 |
| v0.0.20 | >=4.5.8 | >=3.12 | v0.0.17 | v0.0.8.post1 | v0.0.11 |
| v0.0.19 | >=4.5.8 | >=3.12 | v0.0.16 | v0.0.8.post1 | v0.0.9 |
| v0.0.18.post1 | ≥4.5.8 | ≥3.12 | v0.0.14 | v0.0.8.post1 | v0.0.3.post1 |
| v0.0.18 | ≥4.5.8 | ≥3.12 | v0.0.14 | v0.0.8.post1 | v0.0.3.post1 |
| v0.0.17 | ≥4.5.8 | ≥3.12 | v0.0.13 | v0.0.8.post1 | v0.0.3.post1 |
| v0.0.16 | ≥4.5.8 | ≥3.12 | v0.0.12 | v0.0.8.post1 | v0.0.3.post1 |
| v0.0.15.post2 | ≥4.5.8 | ≥3.12 | v0.0.11.post2 | v0.0.8.post1 | v0.0.5.post1 |
| v0.0.15.post1 | ≥4.5.8 | ≥3.12 | v0.0.11.post1 | v0.0.8.post1 | v0.0.3.post1 |
| v0.0.15 | ≥4.5.8 | ≥3.12 | v0.0.11 | v0.0.8.post1 | v0.0.3.post1 |
| v0.0.14 | ≥4.5.8 | ≥3.12 | v0.0.10.post2 | v0.0.8.post1 | v0.0.3.post1 |
| v0.0.13.post4 | ≥4.5.8 | ≥3.12 | v0.0.9.post2 | v0.0.7.post6 | v0.0.3.post1 |
| v0.0.13.post2 | ≥4.6.0-beta2 | ≥3.12 | v0.0.9.post1 | v0.0.7.post6 | v0.0.3.post1 |
| v0.0.13.post1 | ≥4.6.0-beta2 | ≥3.12 | v0.0.9 | v0.0.7.post6 | v0.0.3.post1 |
| v0.0.12 | ≥4.6.0-beta1 | ≥3.12 | v0.0.8.post1 | v0.0.7.post6 | v0.0.3.post1 |
| v0.0.11 | ≥4.5.7 | ≥3.12 | v0.0.7 | v0.0.7.post4 | v0.0.2.post2 |
