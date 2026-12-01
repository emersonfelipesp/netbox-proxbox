# Version 0.0.33.post2

## Summary

This maintenance release pairs netbox-proxbox `0.0.33.post2` with
proxbox-api `0.0.33.post2`. Deploy and qualify the backend before installing
the plugin.

The paired backend restores the single-cluster **Sync** action when
proxbox-api runs as a standalone service. The plugin code is unchanged, and
there is no database migration.

## Single-cluster sync with a standalone backend

When proxbox-api ran in its own container or as a separate service, which is
the documented Docker and Compose deployment, every single-cluster **Sync**
failed with HTTP 400 and the message
`Could not import PLUGINS CONFIG from configuration.py`. The backend route
`GET /sync/individual/cluster` imported the NetBox settings module and this
plugin in its own process, where neither exists. The full update was not
affected.

proxbox-api `0.0.33.post2` removes that dependency. The route no longer
declares the unused `plugin_name` and `list_all` query parameters. This plugin
only ever sends `cluster_name`, so the plugin request is unchanged. The backend
route set and the plugin REST filters used by the backend are unchanged from
`0.0.33.post1`.

## Database migrations

There is no migration in this release. The plugin migration directory is
unchanged from `0.0.33`, and `0109_guest_uid_identity` remains the schema tip.

## Upgrade

1. Deploy and qualify proxbox-api `0.0.33.post2`.
2. Install netbox-proxbox `0.0.33.post2`.
3. Run the normal `collectstatic` command and restart every deployment-owned
   NetBox application and worker process.

Running the normal migration command is safe, but this release has no new
migration to apply.

## Compatibility

| NetBox | netbox-proxbox | proxbox-api | proxbox-api internal netbox-sdk (REST only) | proxmox-sdk |
|---|---|---|---|---|
| 4.5.8-4.7.0 GA | v0.0.33.post2 | v0.0.33.post2 | v0.0.13 | v0.0.16.post1 |

The supported NetBox range remains `4.5.8` through `4.7.99`.
