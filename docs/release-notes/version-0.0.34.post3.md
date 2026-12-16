# Version 0.0.34.post3

## Cluster placement during discovery

When a standalone host joins a named Proxmox cluster, discovery can generate a
new default site from the cluster name. Applying that site to an existing
NetBox cluster can exclude its hosts and stop device synchronization.

The [cluster binding action](../features/proxmox-cluster-binding.md) now uses
`default_site` only when creating a native cluster. Subsequent claims preserve
the existing scope, including an empty scope. An explicit `site` takes
precedence. If NetBox rejects the scope, the action returns HTTP 409 with
`cluster_scope_conflict`. Check the requested site and existing host placement
before retrying. Ownership checks still prevent transfers between endpoints.

## Upgrade

1. Pause synchronization. Deploy and verify proxbox-api `0.0.36.post1`.
2. Install netbox-proxbox `0.0.34.post3`. This release adds no database
   migration since `0.0.34.post2`.
3. Run the normal migration and static file collection steps. Restart all
   NetBox application and worker processes.
4. Resume synchronization. Run the affected endpoint twice and verify that
   both runs preserve the native cluster ID, site and VM relationships.

## Compatibility

| NetBox | netbox-proxbox | proxbox-api | netbox-sdk (backend internal, REST only) | proxmox-sdk |
|---|---|---|---|---|
| 4.5.8-4.7.0 GA | v0.0.34.post3 | v0.0.36.post1 | v0.0.13 | v0.0.16.post3 |

The supported NetBox range remains `4.5.8` through `4.7.99`. Python 3.13 or
later is required.
