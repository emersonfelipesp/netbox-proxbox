# `netbox_proxbox.static.netbox_proxbox.js`

> **Repository destination guardrail:** This guide inherits the hard rule in
> the repository-root `CLAUDE.md`. EdgeUno and the local EdgeUno vendor
> submodule are read-only reference sources, never change destinations. All
> development writes must target only the canonical Emerson repository;
> approved public promotion may target only
> `https://github.com/emersonfelipesp/netbox-proxbox.git`. Never mutate EdgeUno
> issues, PRs, branches, commits, tags, releases, packages, mirrors, or
> deployments, and never configure EdgeUno as a writable remote, upstream,
> fallback, or PR base.

This directory contains the plugin's browser-side JavaScript.

## Files And Ownership

- [`common.js`](./common.js): shared helpers used across plugin pages, including badge state, tooltip setup, and CSRF token retrieval.
- [`device.js`](./device.js): client behavior for device/node sync views.
- [`endpoint-status.js`](./endpoint-status.js): periodic refresh for keepalive/status badges across dashboard and list pages.
- [`home.js`](./home.js): home dashboard interactions and card/status updates. It initializes websocket support when enabled, refreshes keepalive status badges, and hydrates Proxmox cards with cluster metadata and inline warning/error messages.
- [`job_live_panel.js`](./job_live_panel.js): live job progress panel rendering for the home page — polls job status and updates the summary panel in place.
- [`job_log_view.js`](./job_log_view.js): browser rendering helpers for the streamed Proxbox job log payloads shown on Job detail pages.
- [`logs.js`](./logs.js): browser behavior for the backend logs page.
- [`polling.js`](./polling.js): server-side WebSocket bridge helpers. `startSync(kind)` starts a sync with a CSRF-protected `POST /plugins/proxbox/websocket/<kind>` (the server also requires `core.add_job` and view permission on the worker's FastAPI endpoint) and returns the opaque message cursor plus an optional backend-correlated `run_id`; a 409 means a sync is already running (the server runs one sync kind at a time) or the worker changed. `poll(kind, {cursor, run_id, maxIdlePolls})` reads buffered messages with `GET ...?json_response=true&after=<cursor>`, follows the `X-Proxbox-Next-Cursor` header, keeps polling through empty pages, and ignores frames without the exact run id when correlation is active. Legacy polling accepts only frames without a `run_id`; a run-matched `sync-run` control record switches a dispatch-downgraded page to that legacy predicate, while a terminal failed `sync-run` record reports bridge trust loss through `onError`. A correlated full update completes only on its `full-update` aggregate terminal and reports `status: "failed"` through `onError`; a legacy full update still completes on the `virtual_machine` terminal. Cursor resets/gaps, non-2xx responses, and `maxIdlePolls` consecutive empty polls are errors. Cursors are `<process-generation>.<sequence>` and only valid within one NetBox worker process; the server resets a foreign cursor (`X-Proxbox-Cursor-Reset`) and flags evicted messages (`X-Proxbox-Cursor-Gap`). GET never starts a sync and never removes messages for other users, so never add a state change to the GET path. Behaviour is pinned under Node by `tests/test_polling_js_behaviour.py`.
- [`proxmox-endpoint-form.js`](./proxmox-endpoint-form.js): progressive disclosure for the Proxmox endpoint add/edit form. Shows the SSH credential section only for `API + SSH`, the template-build option only with `Allow Proxmox-side writes`, and service monitoring only with both. It hides with the `d-none` class (never `disabled`), keeps any section with an error or a checked option visible, sets `form.noValidate` whenever the endpoint is API only or anything is hidden, re-evaluating on every `change` event (a hidden control's required/min/max would otherwise block submission invisibly; the server validates instead), and exports `computeVisibility` for the Node test `tests/test_proxmox_endpoint_form_js.py`.
- [`ssh-credential-fields.js`](./ssh-credential-fields.js): field-level disclosure for the shared SSH credential controls, loaded by `proxmoxendpoint_ssh_settings.html` and, after `proxmox-endpoint-form.js`, by `proxmoxendpoint_edit.html`. It shows only the fields that apply to the selected credential source, storage, and authentication method (the table is in `docs/configuration/proxmox-endpoint-form.md`). It hides the NetBox `.row` with `d-none` and never disables a control, keeps a row with an error visible, and keeps a value the server acts on visible (a checked clear checkbox, a selected application service or OpenBao credential). It empties a typed password or private key when its row is hidden, so an unseen secret is never submitted; an empty secret input preserves the stored value. It only ever sets `form.noValidate = true` (when a hidden control fails constraint validation), so it composes with the section script that owns that flag. An unknown source shows everything. Do not replace it with NetBox's `HTMXSelect` re-render: that sends the form with `hx-get`, which would put a typed secret in the query string. Behaviour is pinned under Node by `tests/test_ssh_credential_fields_js.py`.
- [`sync.js`](./sync.js): shared DOM/SSE helpers used by sync pages and backend stream consumers.
- [`table.js`](./table.js): table-specific dynamic behavior.
- [`virtual_machine.js`](./virtual_machine.js): client behavior for VM sync views.
- [`vm_console.js`](./vm_console.js): standalone Console-tab lifecycle for noVNC and terminal sessions. It requests a fresh one-use relay session for every connection attempt, validates the minimal response, bounds automatic retries, implements Proxmox terminal framing, and disposes every transport and input handler on disconnect or page exit. It must never accept a non-WSS relay or expose backend/Proxmox credentials.
- [`websocket.js`](./websocket.js): browser integration for backend WebSocket message streaming. Provides `onSyncEnd(listener)` and `notifySyncEnd(syncObject)` hooks.

## Dependencies

- Inbound: page templates include these scripts.
- Outbound: plugin routes in `urls.py`, especially sync, keepalive, card, log, and `websocket/<message>` endpoints.

## Notes

- Treat these files as coupled to both template markup and the JSON shapes returned by the sync/status views.
- Any change to polling cadence, response shape, or DOM hooks usually requires touching both JS and template files.
- Job-triggering sync actions are submitted by native forms in templates (`data-sync-url`); progress/logs are followed on NetBox background job pages, while `home.js` focuses on dashboard hydration and badge refreshes.

## Links

- Parent: [`../CLAUDE.md`](../CLAUDE.md)

`connection-authority.js` owns the explicit endpoint review and approval panel.
GET displays only target metadata. PUT sends only the displayed fingerprint
and CSRF token after a human click. Page load sends no request and keeps the
approval state that the server rendered; it never resets the badge and never
enables approval before an explicit review. Failed requests clear review state; stale
fingerprints require a new review. Render text with `textContent` and preserve
the protected API's permission and exact-target authority. Remote NetBox
targets require and display the non-secret `token_identity`; Proxmox target
payloads remain backward-compatible without that field.
