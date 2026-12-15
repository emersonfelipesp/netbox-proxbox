# Version 0.0.34.post2

## Summary

Version `0.0.34.post2` shows the stored connection-target approval state on
Proxmox and remote NetBox endpoint detail pages. It also adds a default-off
**Overwrite VLAN** setting, a nullable per-endpoint override, and migration
`0112_overwrite_vlan`. The release pairs with proxbox-api `0.0.36`, which is
required for VLAN overwrite behavior.

## Stored connection approval is visible

The connection-target approval panel previously rendered **Not reviewed** after
each page load even when the current target had a valid stored approval. The
approval was stored correctly, but the display made operators review the same
target again.

The Proxmox and remote NetBox endpoint detail pages now render one of three
stored states:

- **Approved** means the current target matches the stored approval. The panel
  shows the approved target details and hides the security notice.
- **Approval outdated** means the target changed after approval. The current
  target must be reviewed and approved before credentials can be sent.
- **Not reviewed** means no approval is stored.

Loading the page does not send a request or approve a target. Approval still
requires an explicit review and the existing permission checks.

## Proxmox permission denials are easier to diagnose

Sync jobs and endpoint views now identify a Proxmox permission denial when the
backend reports that `GET cluster/status` received HTTP 403 Forbidden. The Sync
Jobs list marks the affected job, and the job detail page explains which
cluster-read permission to check before a retry.

The diagnostic preserves the original job name and stored error. It also keeps
request URLs and untrusted upstream response text out of the displayed error.
Older jobs with the structured denial format receive the same diagnostic.

## Overwrite VLAN is opt-in

The global `overwrite_vlan` setting defaults to `False`. Each Proxmox endpoint
also has a nullable override, so it can inherit the global value or explicitly
enable or disable VLAN updates.

When the resolved value is false, synchronization keeps existing VLAN names and
links records without updating them. When it is true, the paired backend may
update an existing VLAN to match Proxmox. The option has an effect only with a
backend that supports the contract; this release requires proxbox-api `0.0.36`.

Migration `0112_overwrite_vlan` adds two columns: the default-off global setting
and the nullable per-endpoint override. It is the only new migration since
`0.0.34.post1`.

## Upgrade

1. Deploy proxbox-api `0.0.36` and verify it before upgrading the plugin.
2. Install netbox-proxbox `0.0.34.post2`.
3. Run `manage.py migrate`.
4. Run the normal `collectstatic` step.
5. Restart every NetBox application and worker process.

The backend continues to use `proxmox-sdk 0.0.16.post3` and
`netbox-sdk 0.0.13`.

## Compatibility

| NetBox | netbox-proxbox | proxbox-api | netbox-sdk (backend internal, REST only) | proxmox-sdk |
|---|---|---|---|---|
| 4.5.8-4.7.0 GA | v0.0.34.post2 | v0.0.36 | v0.0.13 | v0.0.16.post3 |

The supported NetBox range remains `4.5.8` through `4.7.99`. Python 3.13 or
later is required. The OpenBao real-Django companion suite runs outside public
CI against the exact release commit with its reviewed dependency pins.
