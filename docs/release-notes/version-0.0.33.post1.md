# Version 0.0.33.post1

## Summary

This maintenance release pairs netbox-proxbox `0.0.33.post1` with
proxbox-api `0.0.33.post1`. Deploy and qualify the backend before installing
the plugin.

The paired backend adds the typed Proxmox ISO download route
`POST /cloud/storage/download-url` and tolerates offline cluster nodes during
node-interface synchronization. The plugin secures its job progress stream and
raises dependency security floors. There is no database migration.

## Proxmox ISO download route

proxbox-api `0.0.33.post1` adds
`POST /cloud/storage/download-url`. The route reads this plugin's existing
`storage_download_allowed_hosts` setting, which was added in `0.0.33`.

The setting is an exact-hostname allowlist. An empty list disables downloads.
Only trusted vendor hosts should be configured, and the existing HTTPS port
`443` restriction remains in force.

## Node-interface synchronization

The proxbox-api post-release tolerates offline cluster nodes during
node-interface synchronization. An offline node no longer prevents the
remaining available node-interface inventory from synchronizing.

## Job progress stream security

The job progress stream at `/plugins/proxbox/jobs/<pk>/stream/` now requires
the `core.view_job` object permission, matching the NetBox job API. Invalid API
tokens are refused, `LOGIN_REQUIRED` is enforced, and jobs the caller cannot
view return HTTP 404.

This release also raises dependency security floors included in the current
source.

## Database migrations

There is no migration in this release. The plugin migration directory is
unchanged from `0.0.33`, and `0109_guest_uid_identity` remains the schema tip.

## Upgrade

1. Deploy and qualify proxbox-api `0.0.33.post1`.
2. Install netbox-proxbox `0.0.33.post1`.
3. Run the normal `collectstatic` command and restart every deployment-owned
   NetBox application and worker process.

Running the normal migration command is safe, but this release has no new
migration to apply.

## Compatibility

| NetBox | netbox-proxbox | proxbox-api | proxbox-api internal netbox-sdk (REST only) | proxmox-sdk |
|---|---|---|---|---|
| 4.5.8-4.7.0 GA | v0.0.33.post1 | v0.0.33.post1 | v0.0.13 | v0.0.16.post1 |

The supported NetBox range remains `4.5.8` through `4.7.99`.
