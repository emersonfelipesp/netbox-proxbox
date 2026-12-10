# Version 0.0.34.post1

## Summary

Version `0.0.34.post1` makes the Proxmox endpoint SSH credential controls show
only the fields that apply to the current selection. It changes one static
script and two templates. There is no database migration, no API change, and
no backend change. The pairing with proxbox-api `0.0.34` and proxmox-sdk
`0.0.16.post3` is unchanged.

## SSH credential fields follow the selection

The endpoint **SSH** tab and the endpoint add and edit form previously showed
every SSH credential input at the same time. They now show only the fields
that apply to the selected credential source, credential storage, and
authentication method.

| Field | Shown when |
|---|---|
| SSH credential source, SSH port, pinned host-key fingerprint | Always |
| Application service, SSH credential storage | Source is **SSH credential on an application service** |
| Existing OpenBao credential | That source, with storage **OpenBao — select existing credential** |
| SSH username, SSH authentication method | Source is not **Reuse endpoint username/password** |
| SSH password | Authentication method is **Password**, unless an existing OpenBao credential supplies the secret |
| SSH private key | Authentication method is **SSH private key**, unless an existing OpenBao credential supplies the secret |
| Clear stored SSH password / private key | Source is not **Reuse endpoint username/password** |

These rules keep the form safe:

- A field is hidden, not disabled. Server-side validation is unchanged and
  stays authoritative.
- A field with a validation error stays visible.
- A checked clear option, a selected application service, and a selected
  OpenBao credential stay visible, because the server acts on them.
- A password or private key that you typed is emptied when its field is
  hidden, so a secret that you can no longer see is not saved. An empty secret
  field keeps the stored value.
- Every field is shown when JavaScript is unavailable or the credential source
  is not recognized.

See [Proxmox endpoint form](../configuration/proxmox-endpoint-form.md).

## Release process changes

This release also includes repository workflow changes that do not affect the
installed plugin: the production branch now moves only by a fast-forward of the
integration branch, and the continuous integration refuses a pull request that
targets the production branch.

## Upgrade

Install netbox-proxbox `0.0.34.post1` and run the normal `collectstatic` step,
because the release adds a static script. Then restart NetBox. No migration
runs. proxbox-api `0.0.34` stays the required backend; no backend upgrade is
necessary.

## Compatibility

| NetBox | netbox-proxbox | proxbox-api | netbox-sdk (backend internal, REST only) | proxmox-sdk |
|---|---|---|---|---|
| 4.5.8-4.7.0 GA | v0.0.34.post1 | v0.0.34 | v0.0.13 | v0.0.16.post3 |

The supported NetBox range remains `4.5.8` through `4.7.99`. Python 3.13 or
later is required, as in `0.0.34`.
