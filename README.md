# Proxbox

**Your Proxmox infrastructure, always documented in NetBox.**

Proxbox connects [Proxmox VE](https://www.proxmox.com/) to
[NetBox](https://netboxlabs.com/), so your source of truth always matches what
is actually running. Clusters, nodes, virtual machines, containers, storage,
backups, and IP addresses appear in NetBox automatically, with no spreadsheets,
no manual data entry, and no drift.

Proxbox is free and open source.

![Proxbox home page](docs/assets/screenshots/home.png)

## The problem

Teams that run Proxmox and NetBox usually keep the two in sync by hand. Someone
creates a VM in Proxmox and forgets to record it in NetBox. A container is
migrated, an IP changes, a backup job is added, and the documentation falls
behind. Over time nobody trusts the inventory, audits take days, and
troubleshooting starts with "is this even still running?"

## The solution

Proxbox reads your Proxmox environment and keeps NetBox up to date for you:

- **Accurate inventory, automatically.** Every cluster, node, VM, and LXC
  container in Proxmox shows up in NetBox with its status, resources, network
  interfaces, and IP addresses.
- **One place to see everything.** Storage, snapshots, backups, backup
  schedules, and replication jobs sit next to the rest of your network and data
  center documentation.
- **Data protection at a glance.** A calendar view shows when backups,
  snapshots, and replications run across all your clusters.
- **Sync on your schedule.** Run a full update with one click, or schedule
  recurring syncs (for example, every night) through NetBox's job system.
- **Multiple clusters, one view.** Connect as many Proxmox clusters and
  standalone nodes as you need.
- **Browser console.** Open a VM or container console directly from NetBox,
  with permissions controlled by NetBox and no Proxmox credentials exposed to the
  browser.
- **Safe by design.** Credentials are encrypted, destructive actions require
  explicit approval, and a disabled endpoint never receives a connection.

## Who it is for

- **Infrastructure and platform teams** who want NetBox to be a trustworthy
  source of truth for their virtualization layer.
- **Hosting and cloud providers** running Proxmox for customers, who need an
  accurate, auditable view of every tenant workload.
- **Network and operations teams** who use NetBox for automation and need
  virtual machine data they can rely on.

## How it works

Proxbox has two parts:

1. **The Proxbox plugin** runs inside NetBox and provides the pages, data
   models, and sync jobs.
2. **The Proxbox API backend** ([proxbox-api](https://github.com/emersonfelipesp/proxbox-api))
   is a small service that talks to Proxmox on the plugin's behalf.

![How Proxbox works](docs/assets/netbox-proxbox-architecture.svg)

You add your Proxmox clusters in the NetBox interface, click **Full Update**,
and watch your inventory fill in.

## Extend it with companion plugins

Install only what you need:

| Plugin | What it adds |
|--------|--------------|
| [netbox-pbs](https://github.com/emersonfelipesp/netbox-pbs) | Proxmox Backup Server inventory and backup management |
| [netbox-pdm](https://github.com/emersonfelipesp/netbox-pdm) | Proxmox Datacenter Manager inventory |
| [netbox-ceph](https://github.com/emersonfelipesp/netbox-ceph) | Ceph storage cluster inventory |
| [netbox-packer](https://github.com/emersonfelipesp/netbox-packer) | VM template image builds with HashiCorp Packer |
| [netbox-rpc](https://github.com/emersonfelipesp/netbox-rpc) | Audited operations on Proxmox hosts |

See [Companion Plugins](https://emersonfelipesp.github.io/netbox-proxbox/companion-plugins/)
for details.

## Requirements

- NetBox 4.5.8 through 4.7.99 (certified up to NetBox 4.7.0)
- Python 3.13 or later
- Proxmox VE 7, 8, or 9
- The Proxbox API backend, deployed as a separate service

## Get started

1. Install the plugin in your NetBox environment:

   ```bash
   source /opt/netbox/venv/bin/activate
   pip install netbox-proxbox
   ```

2. Add `"netbox_proxbox"` to `PLUGINS` in your NetBox `configuration.py`, then
   apply migrations and restart NetBox:

   ```bash
   cd /opt/netbox/netbox
   python3 manage.py migrate netbox_proxbox
   python3 manage.py collectstatic --no-input
   sudo systemctl restart netbox netbox-rq
   ```

3. Start the Proxbox API backend:

   ```bash
   docker run -d --name proxbox-api -p 8800:8000 emersonfelipesp/proxbox-api:latest
   ```

4. In NetBox, open **Plugins > Proxbox**, add your Proxmox, NetBox, and Proxbox
   API endpoints, and click **Full Update**.

Using NetBox Docker, or want a disposable test environment? Follow the
[Installation Guide](https://emersonfelipesp.github.io/netbox-proxbox/installation/).

## Documentation

Everything else lives in the full documentation at
[emersonfelipesp.github.io/netbox-proxbox](https://emersonfelipesp.github.io/netbox-proxbox/):

- [Installation Guide](https://emersonfelipesp.github.io/netbox-proxbox/installation/)
- [Backend Setup](https://emersonfelipesp.github.io/netbox-proxbox/installation/backend-setup/)
- [Scheduled Sync and Troubleshooting](https://emersonfelipesp.github.io/netbox-proxbox/features/scheduled-sync/)
- [Release Notes](https://emersonfelipesp.github.io/netbox-proxbox/release-notes/)
- [Compatibility Matrix](COMPATIBILITY.md)

## Community and support

- Questions and ideas: [GitHub Discussions](https://github.com/orgs/emersonfelipesp/discussions)
- Contributing: see [DEVELOP.md](./DEVELOP.md)
- If Proxbox saves you time, consider
  [sponsoring the project](https://github.com/sponsors/emersonfelipesp).
