# Version 0.0.34

## Summary

Version `0.0.34` raises the minimum supported Python version to 3.13, supports
current dependency releases, accepts the OpenFabric SDN fabric protocol, and
pairs netbox-proxbox with proxbox-api `0.0.34` and proxmox-sdk
`0.0.16.post3`.

The release includes one migration, `0111_sdn_fabric_type_openfabric`. It is a
state-only migration that updates the accepted SDN fabric choices without
changing the database schema.

## Python and dependency compatibility

Python 3.13 is now the minimum supported Python version for the main package
and every separately packaged repository component. Development, lock
generation, continuous integration, and repository-owned runtimes use Python
3.13.

Fernet key handling now coerces key input for compatibility with current
cryptography releases. The paired backend supports the current OpenTelemetry
range and no longer needs the temporary OpenTelemetry upper constraints used
with the preceding backend release.

## OpenFabric SDN fabrics

The plugin accepts `openfabric` as an SDN fabric protocol. Existing fabric
records are unchanged. Migration `0111_sdn_fabric_type_openfabric` updates
only Django's migration state because the database column already stores the
choice as text.

## Paired backend corrections

proxbox-api `0.0.34` corrects the following contracts used by the plugin:

- The encryption status endpoint returns the versioned attestation required
  before plugin key rotation can proceed.
- SDN fabric synchronization imports fabrics, including OpenFabric.
- Single-guest backup synchronization sends subtype values accepted by the
  plugin.
- Replication job types are validated.
- The firewall IP set entry route places a CIDR key in the correct path.

The plugin's backend route, filter, request, response, and firewall field
contracts were compared with the published proxbox-api `0.0.34` source. No
functional plugin change was required for those contracts.

## Release candidates

The release candidates were `0.0.34rc1`, `0.0.34rc2`, and `0.0.34rc3`; none
changed runtime behavior. `rc2` made the end-to-end prerequisite admission
select the plugin artifact for the Python 3.13 floor. `rc3` limited the
container end-to-end matrix to NetBox images that run Python 3.13 or later.

## Upgrade

Install proxbox-api `0.0.34` first, then install netbox-proxbox `0.0.34`. Run
`manage.py migrate` and the normal `collectstatic` step, then restart every
deployment-owned NetBox application and worker process. The single migration
is state-only and changes no database schema.

## Compatibility

| NetBox | netbox-proxbox | proxbox-api | netbox-sdk (backend internal, REST only) | proxmox-sdk |
|---|---|---|---|---|
| 4.5.8-4.7.0 GA | v0.0.34 | v0.0.34 | v0.0.13 | v0.0.16.post3 |

The supported NetBox range remains `4.5.8` through `4.7.99`.

### NetBox 4.5 container runtime

The official NetBox 4.5.x container images run Python 3.12 and therefore cannot
install this release, which requires Python 3.13 or later. NetBox 4.5.8 through
4.5.10 remain supported when installed with Python 3.13 or later. The container
end-to-end suite covers the official NetBox 4.6 and 4.7 images, while the
real-NetBox Django matrix continues to cover NetBox 4.5 on Python 3.13.
