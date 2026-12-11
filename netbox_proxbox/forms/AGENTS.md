# `netbox_proxbox.forms`

> **Repository destination guardrail:** This guide inherits the hard rule in
> the repository-root `CLAUDE.md`. EdgeUno and the local EdgeUno vendor
> submodule are read-only reference sources, never change destinations. All
> development writes must target exactly
> canonical Emerson Gitea remote from feature-workflow; approved
> public promotion may target only
> `https://github.com/emersonfelipesp/netbox-proxbox.git`. Never mutate EdgeUno
> issues, PRs, branches, commits, tags, releases, packages, mirrors, or
> deployments, and never configure EdgeUno as a writable remote, upstream,
> fallback, or PR base.

This directory contains Django/NetBox forms for plugin models, plugin settings, and the filter forms used by list views.

Primary-secret preservation uses the submitted token selection after explicit
clears, while reads still use the instance's original credential backend. An
absent unselected counterpart is optional; an existing unresolved reference is
not. Preserve `request_user` through the shared SSH form initializer so OpenBao
reads and writes retain the initiating actor. Expected storage failures become
field errors or false readiness, never uncaught form-validation exceptions.

API-only main-form edits explicitly reject selected service-secret clears before
save. Ordinary API-only edits preserve that owner. Dedicated clears and full SSH
credential flows retain their existing authorization and transaction boundaries.
Cloud Image node validation uses the submitted source's actual model SSH host;
service credentials use the endpoint IP even with a configured domain.

## Files And Ownership

- [`data_protection.py`](./data_protection.py): combined calendar filters for
  Proxmox clusters and nodes, API-driven NetBox virtual-machine selection, date
  boundaries with NetBox's `DatePicker`, and the four event-kind toggles.
- [`__init__.py`](./__init__.py): re-exports all concrete form classes.
- [`proxmox.py`](./proxmox.py): create/edit and filter forms for
  `ProxmoxEndpoint`, including the **Write access (opt-in)** fieldset's broad
  `allow_writes` gate and separate default-off
  `allow_packer_template_builds` capability.
- [`netbox.py`](./netbox.py): create/edit and filter forms for `NetBoxEndpoint`, including local validation for token version selection.
- [`fastapi.py`](./fastapi.py): create/edit and filter forms for `FastAPIEndpoint`, including WebSocket and backend token fields.
- [`backup_routine.py`](./backup_routine.py): create/edit and filter forms for `BackupRoutine`.
- [`replication.py`](./replication.py): create/edit and filter forms for `Replication`.
- [`schedule_sync.py`](./schedule_sync.py): scheduling form for `ProxboxSyncJob` and quick-schedule defaults.
- [`ssh_credential.py`](./ssh_credential.py): per-node SSH credential create/edit
  and filter forms, including write-only password/private-key inputs and
  encryption-before-model-validation handling.
- [`settings.py`](./settings.py): plugin settings form
  (`ProxboxPluginSettings` singleton), write-only verified key-rotation form,
  and family-selective destructive-reset form with acknowledgement plus exact
  typed confirmation. Ordinary encryption controls are disabled while
  ciphertext exists. The retired external browser-console handoff is not a plugin
  setting; the standalone console uses the configured FastAPI endpoint and the
  server-side trust boundary documented in
  `../../docs/features/browser-console.md`.
  The constant-driven overwrite fields include the default-off
  `overwrite_vm_platform` opt-in; per-endpoint forms render the same field as a
  nullable boolean so blank continues to mean inherit.
  The default-off `overwrite_vlan` flag uses the same global checkbox and
  per-endpoint nullable override in a separate VLAN group.
- [`storage.py`](./storage.py): create/edit and filter forms for `ProxmoxStorage`.
- [`vm_backup.py`](./vm_backup.py): create/edit and filter forms for `VMBackup`.
- [`vm_snapshot.py`](./vm_snapshot.py): create/edit and filter forms for `VMSnapshot`.
- [`vm_task_history.py`](./vm_task_history.py): create/edit and filter forms for `VMTaskHistory`.
- [`widgets.py`](./widgets.py): custom widgets used by forms, including bootstrap checkbox styles.

## Dependencies

The settings form offers `Automatic (enabled plugins)` as the blank credential
storage selection. It preserves a submitted blank value instead of persisting an
unconditional OpenBao choice. The runtime resolver retains endpoint-over-plugin
precedence and never downgrades an explicit selection on provider failure.
The endpoint edit form preserves masked API secrets through the per-field
selector, so password-only and token-only OpenBao endpoints remain editable.
Explicit clear/replacement requests bypass preservation of the affected field;
remaining required or referenced secrets still fail validation when unresolved.

`settings.html` must render every required settings field, including
`openbao_policy_slug`, in its **Credential storage** card; an unrendered
required field makes the whole page unsavable. The storage choices are plain
`(value, label)` pairs because `ChoiceSet.CHOICES` carries colors. Without
netbox-openbao enabled, the settings and endpoint forms hide the OpenBao choice
unless it is the stored value, and they reject a new OpenBao selection.

- Inbound: view classes in `views/` import these forms for object edit and list pages.
- Outbound: `netbox_proxbox.models`, `netbox_proxbox.choices`, NetBox form base classes, and NetBox core models such as `IPAddress`, `Token`, and `VirtualMachine`.

## Import Forms

Each endpoint type has an `ImportForm` (e.g. `ProxmoxEndpointImportForm`, `NetBoxEndpointImportForm`, `FastAPIEndpointImportForm`) that maps CSV/JSON column names to model fields:

- **`ip_address`** uses a plain `forms.CharField` backed by `clean_ip_address()`, which calls `IPAddress.objects.get_or_create(address=raw)`. Any CIDR string not already present in IPAM is silently created at import time. This avoids validation failures when moving data between NetBox instances.
- **`ProxmoxEndpointImportForm`** also uses `CSVChoiceField` for `mode`.
- **`NetBoxEndpointImportForm`** uses `CSVModelChoiceField` for `token` (looked up by key) and `CSVChoiceField` for `token_version`.

## Notes

- Secret edit forms never decrypt a stored value merely to decide whether a
  clear/replacement control should render. They use ciphertext presence and a
  secret-free `Recovery required` state; an undecryptable existing value must
  remain replaceable/clearable without a 500 or plaintext disclosure.
- `NetBoxEndpointForm.clean()` mirrors the API serializer's credential validation and clears unused token fields depending on token version.
- NetBox v2 token secrets use PasswordInput(render_value=False), including
  validation-error responses. Blank edits preserve an existing secret only
  when the token version, key, domain, IP, port, and TLS verification identity
  are unchanged. A changed identity requires a new explicit secret input.
- Endpoint forms use `DynamicModelChoiceField` for NetBox-managed related objects.
- Both FastAPI create/edit and import forms use
  `BackendKeyAdoptionFormMixin`. It forwards the virtual token property to the
  model's shared backend-key gate only when the form is actually saved, then
  converts a secret-safe model validation failure to NetBox's clean
  `AbortRequest` path. Merely validating or previewing an import never performs
  remote bootstrap side effects, and `save(commit=False)` remains network-free.
  The token field is an explicit candidate input: blank preserves an existing
  key. Creation, enablement, and configured target changes may leave it blank
  and enter bounded auto-configuration; a non-empty candidate remains required
  when the operator is deliberately rotating the key.
- These forms define how plugin fields are presented in the NetBox UI; model constraints and the API serializers still remain the source of truth for persistence and credential rules.
- `ProxmoxVMIntentForm` is the operator edit surface for desired VM state. It
  includes all thirteen operator inputs and excludes `intent_state` and
  `last_apply_run_id`; only the apply job writes those stamps. The form rejects
  changing an existing intent's parent VM because one intent row belongs to one
  guest for its whole lifetime.
- `ProxmoxMetricsInfluxDBForm` clears the edit-page initial value whenever a
  persisted InfluxDB URL fails the model's credential-free HTTPS display check.
  Its warning asks the operator to replace the hidden value or delete the mapping;
  never repopulate the input from the raw stored value. The query token is a
  write-only input encrypted with the plugin key; blank edit inputs preserve
  existing ciphertext.
- Password and token_value fields on `ProxmoxEndpointForm` use `PasswordInput(render_value=False)` and are preserved from the stored instance when the user submits a blank value (edit-without-change UX).
- `ProxmoxEndpointForm` separates read-only configuration from write-enabled
  configuration. **Connection and credentials (read-only API access)** is always
  shown. The broad `allow_writes` gate and the separate default-off
  `allow_packer_template_builds` capability sit in **Write access (opt-in)**,
  `access_methods` in **Access methods**, the SSH fields in **SSH credential
  access (API + SSH only)**, and service monitoring in its own fieldset, so
  operators make each trust assertion explicitly in the normal add/edit form.
  `proxmoxendpoint_edit.html` plus `static/.../proxmox-endpoint-form.js` hide the
  dependent sections until they apply (CSS class only, never `disabled`, so a
  hidden field still posts; a section with an error or a checked option stays
  visible; no script means everything is visible; browser constraint validation is off while a section is hidden so a hidden required field cannot block submission).
  Inside the SSH controls, `static/.../ssh-credential-fields.js` (loaded by the
  edit form and by the SSH settings tab) shows only the fields that apply to the
  selected source, storage, and authentication method. It follows the same
  rules and additionally empties a typed password or private key when its field
  is hidden. Server validation in `ProxmoxEndpointSSHCredentialFormMixin` is
  unchanged and stays authoritative; a new SSH field needs a decision in that
  script and in `tests/test_ssh_credential_fields_js.py`.
- **API-only endpoints ignore SSH input.** When the submitted `access_methods`
  is `api`, `ProxmoxEndpointForm.clean()` skips SSH validation and drops every SSH
  field and SSH field error from `cleaned_data`/`_errors` as its last step, so SSH values can
  neither block saving nor be copied onto the instance. `ProxmoxEndpoint.clean()`
  applies the same rule through `ssh_access_enabled`. The explicit "clear stored SSH password/private key" requests are operator intent, not SSH configuration, so they survive the discard and the script keeps their section visible while checked. An API-only main-form clear is rejected when the stored source is a service credential; use its dedicated SSH credential settings. Full SSH validation runs
  again for `api_ssh`. `ProxmoxEndpointSSHSettingsForm` (the dedicated SSH tab)
  is unchanged and always validates.
- Endpoint-level browser-terminal SSH fields are shared between
  `ProxmoxEndpointForm` and `ProxmoxEndpointSSHSettingsForm` through
  `ProxmoxEndpointSSHCredentialFormMixin`. The selector
  `ssh_credential_source` chooses either dedicated encrypted SSH credentials or
  reuse of the endpoint username/password. Reuse mode requires an endpoint
  password plus a pinned SSH host-key fingerprint and ignores the dedicated
  SSH secret fields. The main endpoint form passes its final write-only password
  candidate to model validation through a transient attribute that is always
  removed after `_post_clean()`; validation never stores credentials. The same
  candidate satisfies service-monitoring validation during create or password
  replacement, while operational readiness continues to require persisted
  credential material.
- `NodeSSHCredentialForm._post_clean()` encrypts submitted write-only secrets
  before model validation, then always delegates to
  `NetBoxModelForm._post_clean()`. That delegation is required even when no tags
  are selected: NetBox populates `instance._m2m_values` there and reads it
  unconditionally while saving M2M fields. Never copy Django's hook body into
  this form or any future form override.
- The private-key field uses `_WriteOnlyTextarea`: it inherits Textarea's normal
  multiline POST extraction and field cleaning, but its render formatter always
  returns `None`. Neither an initial key nor a submitted key is placed back into
  HTML after a validation error; the operator must re-enter it. Keep this paired
  with `PasswordInput(render_value=False)` for the password field.

## Links

- Parent: [`../CLAUDE.md`](../CLAUDE.md)
