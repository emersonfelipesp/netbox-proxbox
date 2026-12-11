# `tests`

`test_e2e_prerequisites.py` preserves the complete scheduled and PR matrix
products and tests selected-source admission, exact package and image identity,
missing prerequisites, selected-index refusal, package-mode Python-only runtime
selection, explicit PyO3/Rust refusal, release-call compatibility, and output
publication only after all checks pass. `test_e2e_readiness.py` tests immediate terminal-container
refusal, independent required services, slow valid startup, shared deadlines,
HTTP classification, and complete failure diagnostics. These tests use fake I/O;
they do not establish a live published artifact or a full Docker E2E result.

`test_operational_permissions_django.py` is the real-NetBox contract for the
grantable `run_proxmox_action` action. It uses constrained ObjectPermissions to
prove exact endpoint scope across operational verbs, firewall actions, tags,
template builds, and create-instance, and verifies read-only versus
write-enabled API tokens without backend network calls.
The same suite plus `test_operational_target.py`, `test_operational_views.py`,
`test_api_proxmox_tags.py`, and `test_firewall_write_helpers.py` pin distinct
NetBox/backend endpoint IDs, a colliding unauthorized backend ID, exact preview
scope, response-identity refusal, and the disabled-endpoint no-I/O gate.
Mocked callers path-load the dependency-light production predicate through
`operational_security_support.py`; their endpoint querysets are test doubles,
but the authorization decision itself is never mirrored.

SSH secret APIs require the same fresh sensitive-data grant in addition to
API-token authentication, HTTPS, object visibility, and provider permissions.
New ObjectChange snapshots redact settings keys, credential material,
ciphertext, and provider references through a shared registry. Historical
snapshots are unchanged. Proxmox and NetBox endpoint target edits invalidate
`approved_connection_target_fingerprint`; credential payloads require exact
approval before resolution and again before transmission. Review the target
with GET and approve its fingerprint with PUT on the endpoint's
`connection-authority` API action. Approval requires sensitive-data access and
independent view/change access. Migration `0104_security_hardening`
leaves existing approvals blank. FastAPI target changes additionally require
sensitive authority before its existing authentication/adoption flow; disabled
backend target edits remain drafts.
Migration `0106_device_sync_scope_and_netbox_token_approval` adds nullable
device raw endpoint scope without backfilling historical rows and clears
existing remote NetBox approvals for explicit token-bound reapproval. Its real
migration suite proves rows with and without endpoint FKs stay null, Proxmox
approvals are unchanged, rollback succeeds, and reapplication is safe.
`test_device_sync_state_ownership_django.py` owns the PostgreSQL row-lock and
REST conflict contract for device endpoint claims: NULL-to-ID and same-ID are
allowed; a committed different ID and a conflicting create return the stable
`endpoint_ownership_conflict` HTTP 409; two concurrent claims yield one winner.
It also proves successful claims record the locked pre-state, post-state, and
submitted changelog message, while rejected claims record no ObjectChange.

`test_changelog_secret_redaction_django.py` exercises native NetBox
snapshot and ObjectChange creation without database I/O. Only relation and
configuration I/O are replaced; concrete-field serialization and both change
snapshots remain native. The pure registry and adversarial connection-authority
suites complement that coverage. Database migration, concurrent approval, and
full ObjectPermission SQL remain real-matrix responsibilities.

`test_background_tasks.py` pins the strict, default-off
`sync_node_interfaces` plugin option. `test_sync_params_flag_flattening.py`
proves that its reader fails closed and that staged requests always forward a
literal `"true"` or `"false"` value.


`test_background_tasks.py` executes strict boolean configuration validation and
the real startup launcher across server, worker, and management-command roles.
The background-task cases in `test_jobs.py` execute conditional registration and
the actual monitor handle override, proving that disabled stock schedules drain
without polling while enabled and user-owned jobs retain core handling. These
mocked tests do not replace real NetBox/PostgreSQL/RQ runtime acceptance.
Failure injection after the durable suppression write covers start and terminate
failures followed by retry, preserving unrelated metadata and refusing malformed
markers before core polling or recurrence. An orphan object type is not an
unscoped automatic timer.

`test_openbao_credential_integration.py` pins conditional automatic storage,
explicit-choice precedence, required-secret failure and material validation, and
API authentication selection. `test_openbao_optionality_django.py` exercises real
Fernet round trips for all four endpoint secrets, the blank settings form and
serializer, forward migration preservation, and backend/export single-method
compatibility. It is enumerated in the real-Django workflow; the mocked suite
intentionally skips database assertions. Backend identity/transport tests use a
narrow storage-adapter stand-in; model validation explicitly reloads the real
adapter so transport stubs cannot suppress its checks.

The real optionality suite also covers endpoint-list serialization with missing,
deleted, and denied secrets; SSH reuse 422/503 responses; failed-then-healthy
monitoring scheduling; token-pair repairs; original-store preservation after
clears; actor propagation; and missing-address form errors. These caller tests
complement helper coverage and must remain in the native Django lane.

Native encryption-recovery fixtures must cover both optional PBS registry states
even in the all-companions profile: simulate an absent app through the registry,
use the migrated companion-owned settings row when enabled, and use an isolated
disposable dormant-table fixture when absent. Create and drop that table only
when the test owns it; never replace or drop an existing companion table.
System-check tests require database access because enabled companions may query
their models.

It also proves that netbox-openbao is optional: migration 0105 resets the
historical implicit `openbao` setting only without references; Automatic
endpoint creation encrypts with Fernet; new explicit OpenBao selections are
refused while the companion is absent; W106 reports an unservable selection; a
pip-installed but unregistered package (simulated by a poisoned
`netbox_openbao.models` module) is never imported; the Settings page renders
every required field and turns a storage-switch refusal into a field error;
endpoint deletion, including queryset deletion, works without the companion and
refuses remaining references; and narrow endpoint forms report storage errors as
non-field errors.

`test_openbao_optional_import_guard.py` (mocked suite) and
`test_openbao_optional_import_guard_django.py` (real-Django matrix) keep
OpenBao optional forever. The static guard parses every model module and rejects
an `integrations.openbao*` or `netbox_openbao` import that is not reached only
after an OpenBao storage decision; it is mutation-tested against the pre-fix
`FastAPIEndpoint.token` shape and pins the neutral owner and reference-field
lists against the provider specs. The runtime guard purges and blocks every
OpenBao module, then round-trips each secret owner and builds the sync backend
auth headers under explicit and Automatic Legacy selection. ORM `save()` and
`delete()` run outside the blocker: they pass through the OpenBao reference and
downgrade guards that `ready()` installs at startup, which must stay
unconditional and fail loudly at startup if their module is missing.

`test_openbao_node_assignments_django.py` is the real-provider complement for
node SSH material. It covers selected password/key-pair create and rotation,
the exact primary `login` assignment to a linked `dcim.Device`, deferred
assignment for unlinked nodes, link/relink/unlink reconciliation, foreign
primary conflict rollback, immutable UUID references, actor and provider
failure rollback, fail-closed OpenBao reads without Fernet fallback, owner
deletion cleanup, shared-credential assignment isolation, authenticated UI and
REST transaction ordering/actor propagation for edit, delete, bulk, and node
link paths, raw/bulk/cascade/downgrade guards, provider-removal diagnostics,
secret-free readiness and Ansible selectors, authenticated hardware-consumer
resolution, traceback redaction, and migration `0100` state/data round trips.

`test_openbao_single_secret_contracts.py` and
`test_openbao_single_secret_django.py` cover the typed single-secret owner
contract for FastAPI, PBS, PDM, and Firecracker host tokens. Keep the
`api-token` type, `api`/`agent` purposes, idempotent migration `0101`,
write-only inputs, provider transaction boundary, fail-closed reads, assignment
reconciliation, shared-safe deletion, and downgrade refusal aligned across the
source and exact-provider lanes.

`test_openbao_cloudinit_contracts.py` and
`test_openbao_cloudinit_django.py` cover migration 0102, write-only password
and private-key inputs, VM `login` assignments, `ssh_pwauth` primary selection,
strict provider resolution, legacy-reference preservation, provider-first API
transaction ordering, authenticated permissions, CAS/concurrent rotation,
rollback/retry, shared-safe cleanup, provider absence, traceback redaction,
VM reassignment, authenticated bulk mutation, and raw/bulk/cascade/downgrade
guards. The migration test reverses and reapplies 0102 without losing UUID or
legacy-reference data. Public SSH-key reflection and intent fields must remain
outside every provider payload.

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

This directory contains the plugin's pytest test suite.

`test_sensitive_data_policy.py` executes the shared authorization policy and
all three export helpers against synthetic storage and provider I/O. It checks
the full active/authenticated/superuser/flag matrix, fresh revocation decisions,
no sensitive property reads on safe or denied paths, actual provider actor
propagation, provider-denial no-fallback behavior, and NetBox v1/v2 compatibility.
The selection tests execute the actual export mixin with storage-only queryset
fakes. They require the initiating actor's view restriction before selection,
reject mixed visible/hidden or malformed IDs, combine GET and POST selections,
and retain filter and ordering behavior. These tests do not replace the real
database-backed ObjectPermission assertions.
`test_proxmox_export_view.py` is its real-NetBox complement for all three endpoint
families. It covers constrained ObjectPermission rows, every export format,
forged token inputs, mixed selections rejected before serialization, CSRF,
default-off grants, superuser-only grant CRUD, and secret-free readiness.
Runtime key checks are additive to settings-row visibility, including absent and
mismatched object constraints, unavailable storage, and flag revocation. The
native no-database cases exercise the real helper with storage replaced; they
do not evaluate actual ObjectPermission SQL.
Keep it explicitly selected in the native matrix. Mocked-suite skips are not
database or permission evidence.

The branch activation and lifecycle tests use unit-level fakes modeled on the
installed `netbox-branching` `1.2.0-beta1` API, including its no-change merge
remaining in `READY`. Real Django/PostgreSQL integration with
`netbox-branching` installed is tracked separately under #328 and is not claimed
by these tests.

The standalone browser console is covered by `test_vm_console_server.py`, `test_vm_console_frontend.py`, the real-Django detail-view and migration suites, and the complete regression suite. Keep restricted VM and endpoint-object authorization, typed QEMU/LXC identity, exact proxbox-api affinity, HTTPS/WSS and opaque-token validation, response allowlisting, terminal framing, noVNC runtime integrity, bounded retries, deterministic cleanup, migration `0095`, and the absence of external-management or Proxmox credentials aligned with `../docs/features/browser-console.md`. Historical migration `0084` remains immutable; no current test should require the retired settings or template-extension handoff.

`test_proxmox_endpoint_allowed_tenants.py` keeps its source contracts in the
mocked suite and runs its database filter/serializer checks in the explicitly
enumerated real-Django matrix. Its fixture requires the active pytest-django
plugin, not merely importable modules: other mocked tests can leave Django
registry stubs in `sys.modules`. With `NETBOX_PROXBOX_REQUIRE_DJANGO=1`, a disabled
plugin is a failure. In the real lane, missing dependencies and broken Django
setup must fail rather than silently skip the database checks.
The tenant fixture explicitly selects legacy encrypted storage with a test-only
key in the isolated database, covering both fixture and serializer-created
endpoints without requiring an OpenBao deployment for tenant behavior.

## Files And Ownership

- `test_data_protection_calendar.py` and `test_pve_calendar_event.py` path-load
  the pure calendar and schedule modules without bootstrapping Django. They
  cover month/week boundaries, overflow, preserved query parameters, schedule
  grammar, fail-open handling, and hostile input.
- `test_data_protection_views.py` pins the view, URL, navigation, template,
  permission, and no-script source contracts. Its real-NetBox complement,
  `test_data_protection_views_django.py`, renders all four list pages and the
  combined page with real model rows and calendar navigation.
- `test_object_scope.py` and `test_object_scope_django.py` pin that every
  Proxbox surface on a core NetBox model appears only on an object related to
  Proxbox. The mocked file path-loads `netbox_proxbox/object_scope.py`, replaces
  only its model lookups, and covers each evidence branch, the fail-closed path,
  and the per-instance cache. Its `EXPECTED_CORE_TABS` matrix is transcribed
  from the views: a new tab registered on a core model fails the suite until it
  is listed with its `visible` condition, and a separate test requires the
  scanner to find all ten tabs so the matrix cannot pass vacuously. The
  real-NetBox file renders the cluster and virtual-machine detail pages for an
  object another source owns and for a Proxbox-managed one, and evaluates the
  rule against real rows for every evidence source. Keep it enumerated in
  `.github/workflows/django-tests.yml`. `test_template_content_sync_now.py`
  stubs the scope module with a switch (`harness.scope`) and covers the
  virtual-machine Sync Now and Set Proxmox intent gates plus the rule that a
  card row without a value is omitted.
- `test_bulk_vm_delete_django.py` renders the core cluster Virtual Machines tab,
  requires its selected-row delete control to target the core VM bulk-delete
  endpoint, and submits a real multi-VM deletion while proving same-cluster and
  other-cluster rows remain. This guards the compatibility adapter that replaces
  NetBox 4.5–4.7's misplaced single-object `DeleteObject` action with
  `BulkDelete`; do not weaken it to a source-string assertion.
- `conftest.py`: shared fixtures and compatibility stubs for Django/NetBox/requests so tests can run without a full NetBox install. Includes `StreamingHttpResponse` stubs and mock request helpers.
- `django_support.py`: shared real-NetBox helpers. `make_user()` creates the
  user through NetBox's restricted manager before persisting supported
  staff/superuser flags and permissions; do not pass those flags to
  `create_user()`. `make_api_token()` returns the current v1/v2-aware
  authentication header instead of assuming a legacy `Token <key>` format.
  `ForwardOnlyMigrationTestCase` discovers the earliest floor needed by the
  collected migration-test classes, creates one empty suite-foundation database,
  and migrates it normally in one executor run: dependency applications reach
  their leaves while Proxbox stops at the earliest selected floor. The helper
  then emits `post_migrate` for every installed app with the returned historical
  `ProjectState`, migration plan, `interactive=False`, and the active database
  alias, matching Django's `migrate` command. This creates the content types and
  auth permissions that a real fresh installation has. NetBox's current
  `ObjectType` signal does not consume the supplied historical registry, and its
  multi-table parent is `ContentType`; after signal delivery, the helper removes
  only Proxbox content types whose models are absent from the returned historical
  state. This prevents current-code `ObjectType` parents from leaking later
  Proxbox content types into the floor. Each test class clones that foundation
  once, advances only Proxbox to its own floor, emits `post_migrate` with that
  class-floor state, applies the same boundary cleanup, and uses the resulting
  dedicated database as a PostgreSQL template.
  Each `_migrate_to()` transition creates a fresh executor and consumes the
  historical registry from its returned `ProjectState`. Call its supported
  `clear_delayed_apps_cache()` before resolving `.apps`: migration operations
  can leave a partially rendered registry whose related model classes differ
  from the registry's own lookups. A plain state clone retains that cache.
  Do not reconstruct the same target state through the loader afterward.
  Preserve all non-plugin dependency leaves,
  target ordering, same-target registry reuse, and cached-target advancement
  only after the migration and registry resolution succeed. This does not cache
  executors, skip migrations, or change any database ownership or isolation rule.
  Each test then clones the class template with
  `CREATE DATABASE ... TEMPLATE ...`, uses the
  clone, and drops it afterward. The helper temporarily rebinds Django's
  `default` alias only after closing both its previous connection and psycopg
  pool, because a retained pooled connection keeps the old database name and
  historical RunPython operations use the schema editor's default alias;
  cleanup restores the pytest-django database and closes the connection and
  pool before Django teardown. Tests must resolve every
  model, including NetBox core relations and `ContentType`, from the target's
  historical `apps` registry and
  must never combine those models with live-registry instances. A reverse test
  for a migration before irreversible migration 0092 may move backward only in
  a class template whose floor and every applied target predate 0092. It must
  never reverse the shared pytest-django database across 0092. The shared
  database is therefore not flushed by this test base. Every disposable database
  name encodes the run's UTC start minute and PID while retaining xdist-worker and
  random entropy. Every database also has a versioned ownership comment containing
  the owner ID, host, PID, creation time, advisory-lock key, and renewable UTC
  `lease_until`. The harness holds the run's PostgreSQL advisory lock until process
  exit and renews every registered database lease once per 60 seconds with a
  15-minute expiry. It verifies the maintenance connection and ownership lock
  before creating each database. If that connection, lock, or any renewal is lost,
  the renewal thread records the failure and the next migration-test setup refuses
  to create a clone. It never continues with unprotected databases.

  Normal cleanup uses the class and process-exit registries. Harness startup and
  the standalone recovery command reclaim an exactly named and validly marked
  database only when all three conditions hold: its creation time is more than two
  hours old, its lease is expired, and its advisory lock can be acquired. The
  comment and lease are read again while holding that lock before the database is
  dropped, so a concurrent renewal closes the reclamation attempt. An unexpired
  lease remains authoritative across hosts even when the original lock connection
  has disappeared. Invalid names, obsolete or uncertain comments, young runs,
  unexpired leases, held locks, and inspection errors are left untouched with a log
  explaining why. Age, a remote hostname, a dead PID, or a free lock alone never
  authorizes a drop. Migration transitions suppress requests for the already-active
  floor and reuse one executor's loader for migration and explicit target-state
  construction, avoiding a redundant graph load without trusting the executor's
  implicit returned state.

  Stale databases can also be reclaimed without pytest after configuring the same
  NetBox Python path and database settings used by the harness:

  ```bash
  PYTHONPATH=/path/to/netbox/netbox:$PWD \
  NETBOX_CONFIGURATION=tests.netbox_test_configuration \
  DJANGO_SETTINGS_MODULE=netbox.settings \
  .venv/bin/python -m tests.django_database_reclamation --reclaim
  ```

  Set `NETBOX_TEST_DB_HOST` and `NETBOX_TEST_DB_PORT` when PostgreSQL is not on
  the test configuration's default address. After an interrupted run, first allow
  its 15-minute lease to expire. The automated command will still wait until the
  database is more than two hours old; run it then and inspect its keep/reclaim
  log. Do not edit the ownership comment or force the lease to expire. If immediate
  removal is necessary, inspect the exact database, comment, active sessions, and
  advisory lock directly before using an operator-controlled PostgreSQL command.

  **Warning: This recovery command permanently drops databases that pass all
  harness name, ownership-marker, minimum-age, expired-lease, and free-lock checks.
  PostgreSQL cannot restore them unless you have an independent backup.**

  The complete v4.7.0 selection was measured on 2026-09-15 with the workflow's
  two branch-coverage targets and `--durations=0`: pytest reported 3,658.85
  seconds (1:00:58), and the harness wall time was 3,682 seconds (1:01:22). The
  measured pytest breakdown was 946.980 seconds for initial pytest database
  setup, 854.646 seconds for the clean historical foundation migration, 677.824
  seconds for historical class setup and migration tests beyond that foundation,
  and 1,179.400 seconds for all remaining tests and fixtures. The clean
  dependency migration and the initial pytest database dominate fixed setup;
  repeated `TransactionTestCase` flushes dominate the remaining integration-test
  cost. Keep these measured components explicit when evaluating future runtime
  changes rather than replacing them with an aspirational budget.
- `django_stubs.py`: the single source of the `django.db` / `django.utils.crypto` stub pair that every path-loader of `views/backend_sync.py` installs. **Six** independent loaders exist — `conftest.py::load_plugin_module()`, `test_jobs.py::load_real_backend_sync()`, and the module loaders in `test_multi_endpoint_scoping.py`, `test_preflight_diagnosis.py`, `test_backend_sync_placement.py`, and `test_endpoint_enabled_guards.py` — and each must install the pair *itself* rather than relying on a predecessor: `test_hardware_discovery_custom_fields_migration.py` leaks a **partial** `django.db` into `sys.modules` permanently, so whichever loader runs after it would otherwise import a `django.db` with no `DatabaseError`. Exports `TEST_SECRET_KEY`, `DatabaseError`, a faithful `salted_hmac()`, `django_stub_modules(*, models_module=None)`, and `install_django_stubs(monkeypatch, *, models_module=None)`. `salted_hmac` is **implemented**, not stubbed to a constant — a constant would make every credential fingerprint compare equal, which is the exact opposite of what the fingerprint detects, and every fingerprint test would pass while testing nothing. Only those two dotted names are needed; `backend_sync.py` touches nothing else in Django at import time.
- `test_api_cluster.py`, `test_api_netbox_integration.py`, `test_api_source_contracts.py`:
  API layer, cluster serializer, and serializer contract checks.
  `test_api_netbox_integration.py` is selected explicitly in the real-Django
  matrix. It runs NetBox's REST CRUD, object-permission, ETag, bulk-operation,
  brief-response, and query-count contracts for six plugin models. It composes
  the REST mixins without the GraphQL mixin because the plugin does not register
  a GraphQL schema. Its endpoint fixtures select legacy encrypted credential
  storage with a generated test key, and `netbox_proxbox/tests/query_counts.json`
  records the required per-model list-query baselines. `test_api_source_contracts.py`
  also covers the ten non-model `APIView` classes (`HomeAPIView`,
  `DashboardAPIView`, resource views, `ScheduleSyncAPIView`,
  `BackendLogsAPIView`): class existence, base class, permission class
  assignment, HTTP methods, URL registration, API root keys, and serializer
  field contracts.
- `test_packer_endpoint_authorization_contract.py` and `test_packer_endpoint_authorization_django.py`: default-off desired/confirmed Packer policy, operator/enabled/broad/narrow truth table, divergent backend ID translation, post-commit fresh-row behavior, rollback no-call, failed-revocation deletion block, successful revocation, and stable single/bulk REST deletion conflict behavior.
- `test_mcp_bridge_contract.py`, `test_mcp_bridge_docs.py`, `test_mcp_bridge_django.py`, `validate_paired_netbox_sdk_bridge.py`, `fixtures/netbox_sdk_bridge_activation.json`, and `fixtures/proxbox_bridge_v1.json`: exact Proxbox-owned manifest snapshot/source contracts; a checked blocked activation state until an exact released SDK identity exists; an immutable paired-SDK model/argument/response gate requiring an SDK root whose complete package inventory matches the exact full commit, fixed relative module origin, bounded commit/tree/blob graph verification, explicit blob rehashing, and package bytes materialized from those verified Git blobs; required LLM/project documentation and executable generic `plugin_list_tools` / `plugin_call_tool` envelopes; plus real-Django discovery, permission-before-validation/identity/enqueue ordering, conditional authentication, destructive hints, exact 13-stage-to-internal-`all` identity, recurring hint/repair debounce integration, response envelopes, immediate/future/recurring enqueue, omitted/explicit Proxmox scope, full signed-64-bit integer-literal PK bounds, float/Decimal normalization only through `9007199254740991`, rejected unsafe rounded floats/bool/string/fraction values, rejected MCP NetBox scope and legacy fields, strict RFC 3339 including normalized-UTC month-boundary leap seconds and leap/offset overflow rejection, exactly-one-unit recurrence and per-unit persisted bounds, unknown/duplicate/nonpositive/overlong validation, and unknown/disabled endpoint fail-closed behavior. Every rejected scheduling case asserts that no ORM lookup or job enqueue occurs where applicable; a separate compatibility case pins the unadvertised legacy REST `all`, flat recurrence, timezone-less date parsing, and NetBox scope. Bridge schema version 1 identifies the generic descriptor protocol; it does not make this producer snapshot a shared SDK fixture authority.
- `test_backend_integration.py`, `test_backend_logs_view.py`, `test_job_stream.py`, `test_job_stream_django.py`, `test_run_sync_stream.py`, `test_sse_contracts.py`: backend proxy, log view, stream, and SSE behavior. `test_job_stream.py` pins the job observer's resource-lifetime contract: Nginx buffering stays disabled, idle streams emit bounded comment heartbeats, and closing the iterator stops the producer instead of leaving a Gunicorn gthread blocked indefinitely. It also exercises every invalid ownership-metadata shape—null, malformed JSON, JSON scalars, and non-dictionary nested values—and proves that a custom-named stream survives initial and repeated null `Job.data`, uses bounded production-equivalent reclassification, and reports later terminal success. Queued-job cases cover both a persistent waiting state and direct `scheduled`→`completed`/`failed` transitions; the terminal cases require ordinary and structured persisted logs before exactly one completion frame, so the observer neither waits 60 seconds for an unobserved running state nor loses the final diagnostic details. `test_job_stream_django.py` runs in the real NetBox matrix and proves Django `StreamingHttpResponse.close()` propagates to the raw generator and releases the producer—the same resource-closer path Gunicorn invokes after a failed client write. `test_run_sync_stream.py`'s **redaction** section pins that credentials cannot reach the NetBox job log through the stream error path: a failed `complete` frame echoing the pushed endpoint body is redacted **including its raw `response` mirror** (the `ok is False` branch returns `last_complete.model_dump()` verbatim, so redacting `detail` alone is not enough), `on_frame` receives redacted frame data, and `_redacted_mapping()` stays fail-closed when redaction returns a non-mapping. Three counter-tests keep redaction from becoming lossy: the **success** payload's sync counters are untouched, the rejected field's *name* and `msg` survive so the error stays diagnosable, and the two substring markers downstream code branches on (`"init_ok"` in `sync_stages.py`, the Postgres `remaining connection slots …` phrase in `sync_types.py`) still match end-to-end. The fixture `sys.modules.pop`s `netbox_proxbox.views.error_utils` so the **real** redactor loads rather than a stub. `test_stream_transport_failure_never_logs_the_raw_exception` extends the same guarantee to the *application log*: a transport exception echoing a credential produces log records free of the secret and free of `exc_info` — redacting the user-facing detail while `logger.exception` writes the raw message beside it would be no redaction at all.
- `test_github_django_matrix_waiter.py`: pure unit and source contracts for
  issue #300's reviewed, authenticated exact-commit waiter. Covers mandatory
  private-file-preferred GitHub App user authentication with an explicitly
  weaker environment fallback, exact owner/app permissions/exactly-one-
  installation/single-repository selection (including paginated over-scope
  rejection), branch/SHA/workflow/run identity (including GitHub's bare
  workflow path, other-branch and tag rejection), workflow Git-blob pinning,
  mandatory expected-run-ID/attempt discovery directly through the exact-attempt
  endpoint, bounded 404 visibility polling, first-page/run-flood isolation,
  optional not-before bounds, stale-run and prior-attempt rejection, terminal failures,
  response byte ceilings, one shared connection/read/parse/retry/poll deadline,
  403 rate-limit evidence, the hard request cap, four-gate hourly budget, and
  the documented non-security trust boundary. It uses fake urllib openers only
  and never contacts GitHub.
- `test_outbound_redirect_policy.py`: structural (AST-scan) guard that **every** `requests.<verb>()` call in the plugin passes the literal `allow_redirects=False` — the library default follows redirects and replays credentialed headers, so one new default-following call site silently reopens the exfiltration class. Allowlist: `github.py` (unauthenticated public content). `services/http_client.py` only needs the keyword present (it forwards its own default-`False` parameter). A companion test pins that the scan still detects ≥40 call sites so the guard cannot pass vacuously.
- `test_dependency_security_floors.py`: guards the declared dependency floors that carry a security meaning, which `uv.lock` cannot protect — the lock is neither shipped in the wheel nor consulted by `pip`, so a floor admitting an advisory-covered version silently re-introduces the vulnerability on the next fresh resolve while the lockfile scanner reports nothing. Each `SECURITY_FLOORS` entry names the manifest positions that must declare it (`declared_in`), and every one is checked: `cryptography>=50.0.0` in the shipped runtime dependencies; `aiohttp` in the shipped `cli` extra and `requirements-docs.txt`; `pymdown-extensions` in `[dependency-groups].dev` and `requirements-docs.txt`; `mkdocs-material>=9.7.7` in both documentation manifests; `certifi>=2026.10.19` in `requirements-docs.txt` only (deliberately not a runtime dependency: certifi belongs to the NetBox environment, and a runtime floor would make a dependency-verifying package deploy refuse the plugin until NetBox is upgraded; every lock still pins it through `TRANSITIVE_LOCK_FLOORS`); and `multidict>=6.9.1` in the shipped `cli` extra and `requirements-docs.txt`. certifi and multidict are only transitive (through requests and aiohttp/yarl, whose ranges admit the affected releases), so pip would otherwise keep an installed vulnerable version. `pymdown-extensions` is only ever *transitive* — `mkdocs-material` asks merely for `>=10.2`, which admits both GHSA-gm37-52c6-37mw (`<=11.0.0`) and GHSA-9xwg-3r6f-jcx2 (`<=10.21.3`) — and `.github/workflows/docs.yml` installs the docs requirements with a plain `pip install -r` that reads no lockfile, so an **undeclared** package is a real exposure and the guard treats "not declared here" as a failure rather than a skip. The lock test pins the inverse mistake: a declared floor raised while `uv.lock` stays below it, which makes `uv sync --locked` inconsistent. The same module also guards every reviewed NetBox matrix `.in` and hash-locked `.txt` pair against the Django, Django REST Framework, mkdocs-material, Pillow, PyJWT, Strawberry GraphQL, and tablib advisory floors. `TRANSITIVE_LOCK_FLOORS` separately guards packages that no NetBox matrix `v*.in` input declares (certifi, aiohttp, multidict): every generated matrix lock and `uv.lock` that pins one must clear its floor (a `uv.lock` package with several environment-specific entries is judged by its lowest version, and a malformed entry fails), the locks it names must pin it at all, and `test_transitive_floor_table_covers_every_generated_matrix_lock` fails when a new `.txt` lock appears without being added to the table. Downgrade and missing-pin mutation cases prove both directions. It fails closed on opaque input directives, direct URLs, environment markers, missing or duplicate package pins, missing artifact hashes, prerelease substitutions, and any direct input requirement whose generated lock pin is absent or does not satisfy the declaration. Every non-comment top-level lock install line must be an exact index pin; direct URL, VCS, local-path, alternate-index, and find-links forms fail closed. Lane-specific authentication-chain assertions protect the coherent PyJWT, requests, social-auth-app-django, and social-auth-core pins, and mutation cases prove that a stale non-floor lock, an inactive marker, a direct-URL input substitution, a direct-URL lock substitution, and an alternate-index directive are rejected.

  **The safety assertion is structural, not a sample, and that distinction is the whole point.** An earlier version only asserted that a handful of enumerated affected versions were refused, and an adversarial review broke it by *execution*: `aiohttp>=3.13.0,!=3.14.0,!=3.14.1,!=3.14.2` refuses every sampled version, admits the patched floor, and still admits the advisory-covered 3.13.5 — so the guard passed a vulnerable manifest. `_effective_lower_bound()` now requires the specifier to *establish* a lower bound at or above the floor, and `!=` clauses deliberately do not count as one, because excluding known-bad versions one at a time is exactly the bypass. That predicate is unit-tested directly as a 12-case table (`>=`/`==`/`===`/`~=`/wildcard/multiple-ANDed-bounds, plus the exclusion-only, upper-bound-only, and empty cases returning `None`), and the demonstrated bypass has its own named regression test asserting both that it dodges the sample oracle and that the structural check rejects it. The sampled-version check is kept alongside it only because it names a real affected version in its failure message.

  There is deliberately **no** "the two manifests declare identical specifiers" test: the historical drift (`>=3.14.1` in the extra versus `>=3.12.15` in the docs requirements) is caught better by checking each manifest independently against the same fixed matrix, since raising `SECURITY_FLOORS` fails *every* affected manifest check until *every* file is bumped — whereas a string comparison also rejects safe, legitimate differences (`==3.14.5` or `~=3.14.3` against `>=3.14.3`), and a guard that fires on safe input creates pressure to weaken it.

  **An environment marker is validated, not merely tolerated** — an earlier revision claimed markers were "handled" while in fact ignoring them, and a review broke it by reproduction: `pymdown-extensions>=11.0.1; python_version < "3"` parses fine and yields a lower bound of 11.0.1, so both assertions passed, yet the marker is false on every supported interpreter — the floor was inert and `mkdocs-material`'s weaker `>=10.2` governed. `_inactive_environment()` now requires a marker to hold across **every** supported environment and reports the first counterexample otherwise, so a platform-conditional floor (`; sys_platform == "linux"`) or one that lapses on a future interpreter (`; python_version < "3.14"`) is rejected while a genuinely unconditional one is accepted. The environment matrix is **derived from `requires-python`** (its lower bound plus three minor versions, crossed with the platform axes) rather than hardcoded, so it cannot drift out of step with the project's own floor — lowering `requires-python` widens the matrix automatically, and a missing `requires-python` fails closed. The predicate has its own 8-case table, whose always-true rows deliberately use matrix-independent markers so the table tests the predicate instead of quietly becoming a second assertion about the Python floor.

  Other real pip requirement-file syntax is handled rather than assumed: trailing comments, extras, and `==`/`~=` pins judged on the version they admit, joined backslash continuations, and pip *options* such as `--index-url` ignored because they declare no requirement. Directives the line parser cannot see through are a **hard failure**: `-r`/`-c`/`--requirement`/`--constraint` pull in whole files, and `-e`/`--editable` is itself an install requirement, so an editable VCS reference to an affected version would otherwise be skipped silently. Two design constraints are deliberate and must not be relaxed. **The oracle is a fixed matrix** (`SECURITY_FLOORS`) transcribed once from the published advisories and naming concrete versions that MUST be rejected, so the assertions cannot be satisfied by whatever the manifest happens to say — a test that derived the expected floor from the manifest would assert only that the code agrees with itself. **Manifests are parsed with `tomllib` + `packaging`, never a whole-file regex**, because a regex scanning the whole document can match a decoy in an unrelated table and report a floor that is not the one in force; a false floor is worse than no guard, because it reports success. Every check **fails closed**: a missing file, unparseable manifest, absent table, absent dependency, or duplicate declaration is a FAILURE, never a `pytest.skip` — skipping is reserved for a property that legitimately does not apply (the manifest simply does not install the package), never for an inability to evaluate one. Mutation-tested in both directions: reverting either floor or the lock pin goes red, and so does deleting/emptying/corrupting any input or removing the dependency entirely, while a decoy low floor added to an unrelated extra correctly does **not** change the verdict.
- `test_backend_proxy_credential_binding.py`: adversarial credential-binding coverage for `backend_proxy.py` and `backend_context.py`. Pins that every credentialed JSON/SSE/stream request sends `allow_redirects=False` and treats any 3xx as a terminal 502 — closing the response unread, never dialling the `Location` target (cross-origin or HTTPS→HTTP downgrade), and never replaying the key against the IP fallback; that the 401 retry proceeds only from one freshly authenticated `BackendRequestContext` (fresh URLs **and** fresh headers together — never fresh headers on a stale URL), fails closed on `None`, and is bounded to one attempt; that `_handle_auth_registration_and_retry` refuses an endpoint-identity mismatch before resolving anything and refuses a binding that changed while the key was being authenticated; and that `utils.get_fastapi_context()` returns `None` on target-fingerprint drift — including a stale `select_related` IP row masking a changed live FK address, exercised through the **real** `backend_key_target_fingerprint()`. It also pins the WebSocket half of the context contract through the same real path: `utils.get_fastapi_context()` carries `websocket_url` and `server_websocket_url` for a WebSocket-enabled endpoint (same-authority and distinct relay authority), the real `get_fastapi_request_context(endpoint_id=...)` exposes them as typed `BackendRequestContext` fields, and the real `vm_console.resolve_console_backend()` selects a backend from an endpoint row instead of a hand-built context. `test_vm_console_server.py` separately pins that a context whose typed `websocket_url` is empty is skipped before any affinity request, even when `detail` holds a value. The same file pins that a WebSocket-disabled endpoint emits no WebSocket base and is refused by the real console resolver before any affinity request, and that a changed WebSocket host or port on an enabled endpoint is target drift that yields no context.
- `test_cards.py`, `test_dashboard.py`, `test_keepalive_status.py`: dashboard/card hydration and service status checks.
- `test_cli_contracts.py`, `test_form_and_helper_source_contracts.py`, `test_frontend_contracts.py`: CLI, form/helper, and DOM/template/view contract coverage.
- `test_jobs.py`, `test_job_cancel.py`, `test_vm_sync_now_view.py`: job queueing, cancellation, and targeted VM sync behavior. `test_jobs.py` also owns the sync-job **preflight** behavior tests — that a confirmed-empty backend or a missing/unusable FastAPI backend blocks the run before any stage, that an ambiguous or already-populated backend does not, that a NetBox with **zero enabled `NetBoxEndpoint` rows** blocks unconditionally — with stale rows deliberately present on the backend, and the test asserting `list_backend_netbox_endpoints()` is never even called — that **zero enabled `ProxmoxEndpoint` rows** produce a fail-loud `endpoint-scope` record instead of an unscoped all-backend stage request (again with stale backend rows present, asserting the SSE transport is never reached), that the happy path emits no hint (a spurious one would misattribute unrelated stage failures), that the selected `fastapi_endpoint_id` reaches both the context resolver and key registration (with two enabled backends, checking the wrong one fails a working sync), that endpoint-scope failures fail the job with a message distinguishing "No sync stage ran" from "N Proxmox endpoint(s) were skipped", that an unresolvable endpoint whose every selected stage is sync-mode-disabled is recorded as a *skip* rather than failing the job, that the selected backend pk reaches all four pre-SSE service passes (cluster/node, firewall, datacenter, VM templates), and that `PreflightResult` does not share a mutable default. Three tests cover the push budget: `PREFLIGHT_ENDPOINT_PUSH_BUDGET` cuts the loop short while still emitting a warning phase per skipped endpoint, the budget **never** skips an endpoint the backend does not already hold (skipping it would leave it without a wire id and fail the job outright), and `PREFLIGHT_ENDPOINT_PUSH_HARD_CEILING` skips even unregistered endpoints. Those tests drive a fake `time.monotonic` from the push stub itself rather than sleeping. A fourth budget test, `test_preflight_budget_never_skips_an_endpoint_whose_credentials_rotated`, pins the Proxmox credential fingerprint (migration 0074) at the job level: with every backend row held and current on the wire, an endpoint whose secret rotated after its fingerprint was recorded — and one whose fingerprint was never recorded — are both pushed despite an exhausted budget, because `ProxmoxEndpointPublic` withholds the credential fields and only the local receipt can tell a no-op refresh from a push that delivers a new secret (`_arrange_slow_push` records the held rows' fingerprints through the **real** helper for exactly this reason). The recording end has its own Proxmox twins — `test_recording_a_pushed_proxmox_fingerprint_updates_the_row_without_saving_it` and `…_survives_an_unapplied_migration` — mirroring the NetBox pair (write through `queryset.update()`, never `save()`; a missing 0074 column degrades to always-push instead of failing the push), plus `test_proxmox_and_netbox_credential_fingerprints_never_compare_equal`, which feeds both fingerprint functions identical material and pins that the distinct salts keep the two namespaces disjoint. `test_run_scopes_firewall_and_datacenter_to_the_runs_endpoints` pins that `run()` forwards `endpoint_ids_to_sync` to the firewall and datacenter passes, which used to build their own all-enabled scope and ignore the job's selection. Two attribution tests pin `proxmox_endpoint_credentials_rotated_since_last_push()`: a failed Proxmox push over credentials rotated since the last successful push names the rotation in the warning and the carried-forward hint (proxbox-api still holds the previous secret, so the endpoint's reads will fail to authenticate until a push succeeds) while staying non-fatal — and a never-vouched endpoint (no recorded fingerprint, the normal fresh state) does **not** get that claim, so the message stays meaningful on the runs where a rotation really happened. They also share `_preflight_proxmox_endpoint(pk)` / `_arrange_slow_push(..., held=…)`, which build **complete, current** backend rows rather than bare `{"name": …}` stubs — `backend_holds_proxmox_endpoint()` now means "held *and* current", so a row missing `port`/`username`/`access_methods`/`verify_ssl` reads as drifted and the budget correctly refuses to skip it, which is not the behavior those three tests are about. A further group pins the **backend-pin round trip** that keeps a *replayed* job on the same proxbox-api: `enqueue()` persists `fastapi_endpoint_id` into `job.data['proxbox_sync']['params']` (coercing `"7"` → `7` and dropping an unusable value entirely rather than storing a half-parsed pk), still forwards the kwarg to `run()`, omits the key when unpinned, and `proxbox_sync_params_from_job()` reads it back on **both** return paths — including the legacy targeted-VM name inference, which rebuilds the params from scratch. `_coerce_fastapi_endpoint_id` is parametrized directly, `True`/`False` included (a `bool` is an `int` in Python and must not become endpoint 1). Two further tests pin that the coercion happens **before** `super().enqueue()` and **again** at the top of `run()`, which is what keeps the queued RQ kwargs and `job.data` from disagreeing: `test_enqueue_never_queues_a_pin_it_refused_to_store` asserts an unusable pin appears in *neither*, and `test_run_recoerces_an_unusable_backend_pin_before_any_lookup` asserts `run()` normalises it before the preflight sees it (direct callers, and RQ payloads queued by a release predating the `enqueue()` coercion, still hand it a raw value). `True` is the sharp case both ways — it survives every guard and Django resolves `pk=True` against primary key 1. A further group pins that **a stored backend row is only trusted once it is identified**: a failed push plus a row whose **resolved connection target** — `(domain or ip_address)` plus `port` — equals this NetBox's warns "may be stale" and continues, while a row with the *same name* but a different target, the right host on a different port, a *different* domain sharing our configured IP, a blank domain at our IP while we declare one, a row reporting no port at all, or nothing but the synthetic `127.0.0.1` push fallback all block with "do not point at this NetBox". Matching by name would pass the first — the backend NetBox endpoint is a singleton updated by position and its payload name is free text. **That positional singleton is itself asserted**: `test_preflight_blocks_when_only_a_later_backend_row_is_ours` feeds a two-row listing whose *second* row is ours and pins that the run blocks anyway, with no "may … stale" warning, because a match at index 1 vouches for a row proxbox-api is not dialling while the stale row at index 0 drives the sync. `test_preflight_continues_when_backend_already_holds_an_endpoint` therefore feeds the *single* row it always claimed to. Two tests deliberately feed the *same* stored row to opposite verdicts: reached-by-address blocks a domain-configured NetBox and continues an IP-only one, because which field the backend dials is what decides identity. Two more pin fix N, that **"unknown" must not read as "ours"**: a failed push whose backend listing *also* failed blocks, unless some other enabled row pushed successfully (that push already wrote this NetBox's credentials into the singleton, so the unreadable listing has nothing left to add). **These tests call the real `backend_holds_netbox_endpoint()` / `backend_holds_proxmox_endpoint()`, installed on the fixture's fake module by `load_real_backend_sync()` — never a hand-written mirror.** That is not a style preference. The fixture used to re-implement the predicate "faithfully", and when the real helper was found to match two different domain-only NetBoxes against each other through the loopback fallback, every test still passed, because they were asserting against the copy. The defect survived six adversarial review rounds that way. `load_real_backend_sync()` path-loads `views/backend_sync.py` once against throwaway stubs (saving and restoring the eight `sys.modules` entries in a `try/finally`) and takes only the pure predicates; everything that performs HTTP is stubbed separately, so nothing there can reach the network. `test_backend_holds_netbox_endpoint_identity_contract` then states the contract directly as a 21-case table against that same real function, in five groups — positive identification, the loopback trap, a different resolved connection target, the port, and the fail-closed inputs — because the `run()`-level tests only exercise one verdict each. The fail-closed group is where the **positional singleton** is pinned: a single junk entry is `False` without raising, and *any* listing longer than one row is `False` too — including two of **our own** rows, and junk followed by ours — because the push overwrites entry `[0]` and entry `[0]` is what the backend dials, so a longer list means nothing in the response says which row wins. The table is what pins the two directions a field-by-field comparison gets wrong: a stored row blank on `domain` at our IP, or naming *another* domain at our IP, must **not** match (both dial a different service at that address), while our own row whose stored IP has since drifted **must** still match, because a row with a domain never dials its address at all. Its rows are built by `_stored_row()`, which supplies a *current* `verify_ssl`/`token_version` by default, because identity and **currency** are separate questions and that table is only asking the first one. `test_backend_holds_netbox_endpoint_currency_contract` asks the second as its own 10-case table: a `verify_ssl` or `token_version` that drifted in **either** direction is refused, whitespace-only differences are not, an *absent* `verify_ssl` or `token_version` reads as drifted (a `False` here blocks the run, so unknown must fail closed), and **currency is only ever asked of the row the backend dials** — a current duplicate sitting *behind* a drifted row does not rescue it, and neither does a current row belonging to a *different* NetBox, both now twice over since a listing longer than the positional singleton is refused before currency is asked at all. Three preflight-level tests take it end to end — a superseded TLS posture, a superseded token scheme, and a row omitting a mandatory trust field all block the run rather than warning and continuing. Four more pin the **secret** the currency check structurally cannot see, because `NetBoxEndpointResponse` withholds `token`/`token_key`: `test_preflight_blocks_when_the_stored_row_predates_an_in_place_token_rotation` (identity says "ours" and currency says "current", both correctly — and the run would still proceed on a revoked token, so the locally recorded fingerprint of the last **successful** push is the only thing left that can tell), `test_preflight_blocks_when_no_push_ever_recorded_a_credential_fingerprint` (an *empty* fingerprint reads as drifted, because unknown must fail closed; one successful push clears it permanently), and two on the writer itself — `test_recording_a_pushed_fingerprint_updates_the_row_without_saving_it` asserts it goes through `type(endpoint).objects.filter(pk=pk).update(...)` and **never** `save()`, since `NetBoxEndpoint`'s `post_save` handler re-pushes to the backend and saving from inside a push would recurse, while `test_recording_a_pushed_fingerprint_survives_an_unapplied_migration` feeds it the `ProgrammingError` an install without migration `0073` raises and asserts the push still succeeds with the fingerprint left empty (i.e. fail-closed, not fail-loud). `_arrange_preflight(..., netbox_fingerprint="current"|"stale"|"absent")` selects the three states, computing `"current"`/`"stale"` through the **real** `netbox_endpoint_credential_fingerprint()` rather than a literal — `salted_hmac` is implemented faithfully in `tests/django_stubs.py` for exactly this reason, since stubbing it to a constant would make every fingerprint compare equal and silently delete the test. Four more pin the **selected-object batch path**: it blocks with zero enabled `NetBoxEndpoint` rows and never calls `_run_batch_selected_sync` (it used to return *before* the preflight entirely), it forwards the job's `fastapi_endpoint_id` into that call, `_run_batch_selected_sync` itself passes the id to every per-object `sync_individual_with_dependencies`, and — via `_arrange_batch_storage_sync()`, shared by the last two so both assert the **whole** call dict rather than one key — it passes `netbox_branch_schema_id` as a keyword and not only inside `query_params`. That last one is not cosmetic: `_sync_dependency()` rebuilds its params from `_CONTEXT_KEYS`, which omits the branch key, so a query-param-only schema id would write the selected object to the branch and every dependency resolved off it to **main**. Those two drive `sync_stages` directly, so they need the `proxbox_sync_job_module` fixture for the `netbox.*` stubs **and** `monkeypatch.setitem` stubs for `virtualization`, `virtualization.models`, `netbox_proxbox.models`, and `netbox_proxbox.services.individual_sync` — `_run_batch_selected_sync` resolves all four lazily, at call time, so `conftest.py`'s module-level stubs do not apply. Four further tests pin that the batch path also resolves the **Proxmox** scope, which fails in the opposite direction from the branch schema: `_run_batch_selected_sync` forwards `proxmox_wire_endpoint_ids` to dependency syncs as both a query param and an argument, the full `run()` asserts the resolved scope (`"1"`) reaches `_run_batch_selected_sync`, and — the two the review round mandated — a run with **no enabled Proxmox endpoint** and a run whose enabled endpoints **resolve to no backend id** both raise `ProxboxPreflightError` with `batch_calls == []`, i.e. proxbox-api is never called. Both use `_arrange_blocked_batch()`, which deliberately leaves *stale* rows on the backend listing: those rows are exactly what makes an unscoped request dangerous, so the run must stop anyway. `test_batch_wire_endpoint_scope_narrows_rather_than_failing_on_partial_drift` pins the design decision that one drifted endpoint narrows the scope (`("11", ["2"], None, {"1": "11"})`) instead of failing the run. Five further tests pin the **per-object pinning** that narrowing alone does not give you, all built on `_arrange_batch_duplicate_identifier_sync()`: two `ProxmoxStorage` rows that are *indistinguishable to proxbox-api* — both `local-lvm` on a `cluster01` — differing only in `cluster_id`, so the two requests they produce are byte-identical apart from the endpoint scope. That is the whole point: Proxmox identifiers are unique per endpoint, not across the estate, so with the job-wide scope both endpoints can answer and one row silently gets the other estate's storage. The five cover each branch of the **four-state** owner resolution — both objects pinned to their **own** wire id rather than the job-wide `"11,22"`; an object whose owner resolves but is **absent** from the map refused with status `424` and *no* backend call appended to `calls`; an object with no reflected `ProxmoxCluster` read as *unknown* and falling back to the job scope **only where that scope names one endpoint** (`"11"`, the first-ever-sync case, which refusing would make unsyncable forever — and where falling back and pinning are the same request, so nothing is being guessed); the *same* unknown object across a **two**-endpoint scope refused with `424` saying the run "spans 2 Proxmox endpoints", since there the fallback is a guess made with identifiers that are unique only per endpoint, and its error names the single-endpoint retry that makes it recoverable; and a cluster claimed by **two** endpoints — *ambiguous*, which is **not** the same state as unknown — refused with `424` naming every claimant, because two endpoints reflecting one cluster is proof the duplicated namespace exists in this estate, so widening back to the job-wide scope would ask both and keep whichever answered (the exact defect being fixed) while picking one would be a guess about where the object lives. Collapsing ambiguous into unknown restores that widening, and the ambiguity test is what fails when someone does. `_proxmox_cluster_objects()` stubs the `.filter(…).exclude(…).values_list(…).distinct()` chain `_owner_endpoint_pks_by_cluster_id()` issues. `test_batch_selected_sync_fails_the_job_when_selected_objects_failed` pins the enclosing consequence: a `batch_result["failed"] > 0` raises rather than finishing **completed**, since every object in a selected-object run was named by an operator and there is no "partial success" reading of a list somebody typed out — and the per-object `424` refusals above would otherwise be visible only in `job.data`. It asserts both orderings that make the failure useful: `job.data` is saved *before* the raise (so the failed row still carries the per-object status and error) and the raise happens *before* the branch merge, with branching deliberately **enabled** so "the merge did not run" is an assertion about ordering rather than about branching being off. A separate 8-case parametrized table pins `_batch_object_core_cluster_id()` — that all five batch types converge on a core `virtualization.Cluster` id, that a backup prefers its *storage's* cluster (the one its own sync params are built from) while a snapshot prefers its VM's, and that an unresolvable object or unknown type returns `None` rather than guessing. **Patch `effective_sync_modes_for_endpoint` on both `jobs` and `jobs.sync_stages`** — `jobs._sync_stage_settings()` re-copies jobs.py's own reference onto `sync_stages` on every run, silently reverting a patch applied to only one of them.
- `test_preflight_diagnosis.py`: regression suite for netbox-proxbox issue #624 — a fresh install whose sync died on stage `devices` with an opaque `Error ensuring Proxbox tag`. Pins the three behaviors that turn that into a diagnosable failure: `list_backend_netbox_endpoints()`'s three-way `(rows, None)` / `(None, error)` contract, the named readiness budgets in `services/backend_auth.py` plus one-shot authentication budgets in `services/backend_key_adoption.py`, and `_is_retryable_stage_failure()` plus `preflight_hint` attribution in `sync_stages.py`. Reads both modules' constants with `ast.literal_eval` rather than importing the Django-backed authentication module and asserts the adoption state machine's bootstrap-status, authenticated-key-list, and register-key call sites use named constants via an AST walk, so a future inline literal cannot silently reintroduce a too-tight budget. `TestRetryableStageFailure` additionally pins the two marker-matching mistakes the classifier must not make: a **false positive** (HTTP 400 `"timeout must be between 1 and 300"` is a validation rejection, not a transport failure — which is why no bare single-word marker may be added) and a **false negative** (a transport cause nested in a FastAPI `detail` **list** must still retry), plus the invariant that the echoed `input` field is never scanned and that cyclic/over-deep payloads terminate on `_CAUSE_RECURSION_LIMIT`. `test_real_transport_failure_texts_are_matched` parametrizes the *verbatim* strings the transport layer emits (nginx's hyphenated `504 Gateway Time-out` body, urllib3's `HTTPConnectionPool … Read timed out`, `[Errno 111] Connection refused`, httpx's `Server disconnected without sending a response.`, glibc `EAI_AGAIN`/`EAI_NONAME` and BSD resolver errors, and an `ssl` `EOF occurred in violation of protocol`) so a marker can never be reduced to a shape that matches only the paraphrase — four of those eight were genuine misses before this test existed.
- `test_stage_failure_cause.py`: behavior coverage for issue #383's retry-history diagnosis. It proves every failed attempt is recorded with typed attribution data, the first application failure wins over later transport noise in either order, all-transport failures use the final attempt, identical details preserve the legacy single-line message, divergent details are bounded, non-retryable failures remain byte-compatible, the final error log matches the raised message, and the `init_ok` readiness diagnosis still fires.
- `test_sync_types_stage_failure.py`: direct compatibility guards for `_compose_stage_failure_message()`, preserving `_format_stage_sync_error()`'s exact PostgreSQL connection-slot guidance and exception-name suffix.
- `test_endpoint_scope.py`: behavior tests for `services/endpoint_scope.py::enabled_backend_endpoint_scope`, loaded by file path against a capturing manager and resolver stub. Pins the `endpoint_ids` narrowing contract the firewall/datacenter pre-SSE passes rely on: `None` keeps the historic all-enabled scope (no pk filter), a non-empty selection reaches the ORM as `pk__in` beside `enabled=True` and only the surviving endpoints are resolved to backend ids, and an **empty** selection — or one matching no enabled endpoint — returns `(None, {}, None)` before the ORM and the backend are consulted, because falling through would build the widest request proxbox-api accepts exactly when the caller asked for the narrowest.
- `test_multi_endpoint_scoping.py`: behavior tests for `views/backend_sync.py`'s wire-id resolution, loaded by file path (`_load_backend_sync_module`) against hand-built stubs — no NetBox bootstrap and no HTTP. Pins `proxmox_backend_name()`'s `"<name> (nb:<pk>)"` shape, the disabled-endpoint short circuits (both `sync_proxmox_endpoint_to_backend()` and `resolve_backend_endpoint_id()` return before any `requests.get`), the unregistered and list-error paths, and the batch omission behavior. Its largest group pins that **a located row must still be confirmed to dial the same service**: a row pointing at another host, one on a different port, one reporting no port at all, one matching only the *unused* stored address, and an endpoint that resolves no host itself are all refused, while an address change *under a configured domain* is correctly ignored — because a row with a domain never dials its address. `test_backend_holds_proxmox_endpoint_requires_the_row_to_be_current` states the soft-budget predicate as a table (current row held; retargeted / different port / user / transport / TLS / another endpoint all still pushed; empty **and** `None` both not-held, since a failed listing is *unknown* and unknown must never skip a push). "Current" now includes the **credentials**, which the backend row cannot report: the held case records a fingerprint through the real `proxmox_endpoint_credential_fingerprint()` first, and two further cases pin that a secret rotated in place after that recording, and a never-recorded fingerprint, both read as "push again" rather than "held". The loader's `disabled_endpoint_detail` stub takes `(endpoint, **kwargs)` — the real function's `kind=` / `action=` are keyword-only and the call site passes them, so a bare `lambda endpoint:` raises `TypeError` from inside the code under test.
- `test_individual_sync_service.py`, `test_models_cluster.py`, `test_models_overwrites.py`, `test_openapi_schema_service.py`, `test_proxmox_export_view.py`, `test_schedule_hints.py`, `test_schedule_sync_view.py`, `test_schemas.py`, `test_sync.py`, `test_sync_cluster.py`, `test_sync_now_cluster_node.py`, `test_sync_now_direct_plugin.py`, `test_utils.py`: service, model, schema, sync, overwrite-field, and utility behavior. `test_module_layout.py` pins the canonical `netbox_proxbox.utils` package import and the absence of the shadowed `utils.py` module and removed legacy sync-service modules. `test_sync_now_direct_plugin.py` covers all six registered direct actions (cluster/node/storage/backup/snapshot/task-history), including exact real-resolver query forwarding, typed-sidecar task-history VMID resolution, legacy task-history VM-type derivation/local refusal, authoritative snapshot-subtype handling and unknown-type refusal, active branch propagation, single-enabled-owner backend scoping, duplicate cluster names, disabled/ambiguous/missing ownership refusals, HTTP-200 error payload handling, and missing-context early exits. `test_individual_sync_service.py` and `test_sync_now_branch_bridge.py` both stub `get_first_fastapi_context` as `lambda **kwargs: …` and give their `fake_sync` explicit `fastapi_endpoint_id=None` **and `proxmox_endpoint_ids=None`** parameters — `sync_individual()` resolves its backend by **keyword** (`endpoint_id=`) and `sync_individual_with_dependencies()` forwards both the backend pin and the Proxmox scope recursively, so a positional-only stub silently drops them and a stub missing either parameter raises `TypeError` on the dependency call. **Every keyword `_sync_dependency()` forwards must be added to those two signatures**; the `fake_sync(*args, **kwargs)` stubs elsewhere in the same files absorb new keywords on their own.
- `test_proxmox_endpoint_tuning.py`: isolated model behavior for endpoint/global timeout, retry, and back-off resolution, including an AST contract on the actual `5` / `0` / `0.50` model defaults plus all-inherited, mixed, and explicit zero retry/back-off cases. `test_backend_sync_placement.py` pins that backend registration consumes the resolved values; `test_multi_endpoint_scoping.py` requires public backend tuning values to match before a row is current; `test_jobs.py` proves stale inherited tuning remains push-required after the soft preflight budget; and `test_sync_mode_forwarding.py` pins that only the dedicated task-history stage owns task-history discovery.
- `test_sdn_models.py`: source and migration contracts for `ProxmoxSdnFabric`, `ProxmoxSdnRouteMap`, and `ProxmoxSdnPrefixList` — model file existence, required/optional fields, `UniqueConstraint` presence, `NetBoxModel` base, `models/__init__` exports, `choices.py` `SdnFabricTypeChoices`, navigation items and URLs, views (list views, `register_model_view`), filtersets, tables, and forms. References the consolidated squash migration `0039_squashed_0039_0042_pve_9_2_firewall_sdn.py`.
- `test_datacenter_models.py`: source and migration contracts for `ProxmoxDatacenterCpuModel` — model file existence, required fields, `UniqueConstraint` presence, `NetBoxModel` base, `models/__init__` exports, navigation items and URLs, views, filtersets, tables, forms, and the `sync_datacenter` service. References the consolidated squash migration `0039_squashed_0039_0042_pve_9_2_firewall_sdn.py`.
- `test_version.py`: AST-based exact identity pin across `CURRENT_RELEASE_VERSION`, `pyproject.toml`, and `ProxboxConfig.version`, plus pins on `min_version` / `max_version` and docs-contract checks for current release metadata, backend pairing, and compatibility-table rows. Fails loudly when one drifts so docs and release notes stay aligned.
- `test_signals.py`: AST topology contract for the three `@receiver(post_save)` handlers in `netbox_proxbox/signals.py`; real-NetBox behavioral coverage lives in `test_backend_key_adoption_django.py` and proves the model defers configuration-bound discovery until transaction commit, while disabled rows and already trusted rows remain network-free. It also covers commit-safe generated first-key bootstrap, outer rollback, encrypted-key trust repair, exact UI-target allowlisting, unlisted-target rejection, and pending initialized-backend behavior.
- `test_release_workflows.py` also owns the **public-disclosure guard** (`test_public_files_name_no_private_infrastructure`): it diffs the branch against its review base and fails on any added line naming private infrastructure. The base is resolved fail-closed by `_review_base()` **per event**: a `pull_request` run uses its base branch (`PROXBOX_REVIEW_BASE`, then `gitea/<base>`, then `origin/<base>` with `<base>` = `GITHUB_BASE_REF` or `develop`); a branch `push` uses the event's `before` commit, which must exist and be an ancestor of `HEAD` (the branch ref itself is `HEAD` after the push, so a merge base against it would be empty); a tag push, `release`, `workflow_dispatch`, or `schedule` run has no branch base and skips with that reason, because the change it validates was scanned on its pull request and on the push that landed it. A missing pull-request base or a failing `git diff` **fails** the test under `CI` (or `GITHUB_ACTIONS`/`GITEA_ACTIONS`); only a local checkout without any remote may skip. The untrusted Gitea runner exports none of those markers (probe in run 24064), so the Gitea quality job sets `CI`, `GITHUB_EVENT_NAME`, `GITHUB_BASE_REF`, `GITHUB_REF`, and — for a branch push — `PROXBOX_REVIEW_BASE` from `github.event.before` explicitly; `test_gitea_quality_job_tells_the_guard_it_runs_in_ci` pins that. Both mocked-suite CI checkouts therefore use `fetch-depth: 0`, pinned by `test_mocked_suite_checkouts_fetch_the_review_base`. Added, modified, or renamed **binary** public files are refused outright — the line scanner cannot read them, and a directory name is not provenance (any bytes can be put under any path in a pull request); regenerated screenshots reach `develop` through the screenshots workflow's own `[skip ci]` push, which carries no pull request. Changed paths come from `git diff --numstat -z`, so a filename containing a tab or newline, or a rename shown as `old => new` in the human form, cannot hide a file; each text file is then diffed individually and its quoted patch header ignored. A zero-addition diff skips with a reason (identical trees, or removals only). `test_module_layout.py` pins that the removed legacy services and the shadowed `utils.py` module do not return in the source tree, and `scripts/check_dist_inventory.py` — run by both CI package builds, pinned by `test_ci_builds_run_the_dist_inventory_check` — refuses a wheel or sdist that still ships them.
- `test_pytest_django_scope.py`: workflow contracts for the mocked/real-Django
  split. It requires `-p no:django` in the local pre-commit all-files hook,
  ordinary CI, and both public-release mocked-suite invocations, keeps
  pytest-django enabled for the NetBox matrix, and forbids the overlapping
  Gitea `create` trigger so one tag produces one immutable package upload. The
  real-Django workflow separately enforces independent 85% branch-coverage
  floors for `services.endpoint_autoconfiguration` and
  `api.serializers.resource_views`; one module cannot mask the other through an
  aggregate total.
- `test_services_http_client.py`: behavior tests for `RequestsHttpClient` exception translation (`HttpConnectionError`, `HttpTimeoutError`, `HttpSslError`) and the singleton accessor; uses `unittest.mock` against `requests.get/post/put/delete`.
- `test_backend_key_adoption.py`: pure behavior and source-contract coverage for
  fail-closed backend key bootstrap/adoption, transition planning, exact auth
  header/timeout/TLS forwarding, canonical DNS/IPv4/bracketed-IPv6 authorities,
  hostile-URL rejection before HTTP, durable target fingerprints (including the
  fallback IP and WebSocket flags), typed failure classes, secret-safe errors,
  and all persistence entry points. `test_backend_key_adoption_django.py` adds
  real model/form/import/serializer/signal/view behavior, including disabled
  WebSocket/storage zero-call fences, fresh-IP drift rejection, WebSocket
  handshake/cadence/queue trust checks, redirect/proxy refusal, task
  cancellation, legacy-command adoption, and blank API-secret preservation.
  `test_jobs.py` and `test_keepalive_status.py` prove invalid runtime trust
  aborts batch/SSE work and downstream status probes. The E2E
  stack additionally creates a key through
  proxbox-api's real authenticated route, adopts it through NetBox, rejects an
  invalid replacement, and verifies the stored prior key remains usable.
  `TestEndpointAutoconfigurationHelpers` covers the remaining pure
  configuration, unsafe-origin, identity-parse, invalid-target, and combined
  orchestration branches under the real-Django import environment; together
  the file clears the workflow's 85% branch floor for
  `services.endpoint_autoconfiguration`.
- `test_views_error_utils.py`: behavior tests for `parse_requests_response_json`, `extract_backend_error_detail`, and `extract_proxmox_backend_error_detail` covering connection-refused, timeout, HTML-on-error, generic-detail-with-message, and Python-exception-append branches. Its **credential redaction** section pins that a FastAPI 422 echoing a pushed endpoint payload never prints the NetBox API `token` or the Proxmox `password`/`token_value`/`api_key` while keeping the rejected field name and message readable, that `redact_sensitive()` matches keys rather than values (so an error text mentioning a password survives), and that a self-referential payload terminates on the depth limit. Six further tests close the holes key-only matching leaves: a **scalar** `input` echoed next to a `loc` naming a credential field is redacted, header-style keys (`X-Proxbox-API-Key`, `Private-Key`, `SSH Keys`) normalize to the same markers as `api_key`, a payload nested one level past `_REDACTION_DEPTH_LIMIT` is replaced with `_REDACTED_DEEP` rather than returned raw, credentials already rendered into `msg`/`python_exception` prose are swept (including `Authorization: Bearer <jwt>`, which must lose the **token** and not merely the scheme keyword), a bare `Bearer …` with no credential-named key in front of it is swept by `_BEARER_RE`, and a transport exception carrying no response body still has its rendered text swept before it is returned.
- `test_services_sync_firewall.py`: behavior tests for `sync_firewall` against a stubbed `services.sync_firewall` module — payload parsing, per-resource counters, and the error paths (no context and no `fastapi_url`, HTTP error on the summary call). Also pins that `fastapi_endpoint_id` is forwarded to `get_fastapi_request_context(endpoint_id=…)`, so the pass resolves the backend the job selected rather than "first enabled row", and that `endpoint_ids` reaches `enabled_backend_endpoint_scope()` exactly as given (`None` included) — dropping the kwarg silently widens the run to every enabled endpoint. `test_out_of_scope_summary_entries_are_refused` pins the other half of the scope: a response row for an endpoint outside the resolved selection is refused locally, because a backend ignoring `proxmox_endpoint_ids` returns every endpoint's clusters anyway. The datacenter pass has the same forwarding pinned by AST in `test_datacenter_models.py::test_sync_datacenter_forwards_the_runs_endpoint_selection`, and the same out-of-scope refusal (upserts **and** stale marking) pinned behaviorally in `test_services_sync_datacenter.py`.
- `test_vm_identity.py`, `test_vm_type_queryset_filter.py`, `test_vm_reflection_reader_contracts.py`, and `test_vm_reflection_custom_field_removal.py` pin the VM-only typed-sidecar cutover: canonical identity resolution with empty custom-field JSON, the preserved native VM-type filter branch, absence of live reflection custom-field lookups, and migration 0085's exact deletion boundary. `test_sync_state_models.py` runs the migration forward and reverse against historical models in a forward-created isolated database, including stale JSON stripping and out-of-scope custom-field survival. `test_other_reflection_migration_behaviour.py` executes migration 0086 against all fourteen affected core types and pins the thirty-name delete boundary, idempotent stripping, complete reverse definitions/bindings, and survival of every intent/plugin-owned field. `test_hardware_remainder_migration.py` executes migration 0087 against the six hardware-discovery fields 0086's label check refused. Its fixtures carry the production shape and bindings read from the live registry rather than the migration's own table, including NetBox's null-valued keys for an unpopulated field. It pins the emptiness gate that is 0087's real guard -- a field holding a value is untouched, including under the legacy `cf_` spelling, when the value is an empty list or object, and when the only populated row is deep in the table, while a null or blank key is stale metadata -- along with the three places that gate is applied: the definitions are locked before any delete, the scan is repeated under that lock, and each key is re-tested as it is stripped, each pinned by a test that lands a write at exactly that point. It also covers a reverse that refuses to rebind a populated field of our own shape while still rebinding an empty one forward released, plus the type-and-`ui_editable` candidate check under both the legacy and production labels, survival of a repurposed same-type editable field and of a row bound to a foreign content type, persisted bulk updates, idempotent stripping, a reverse that restores the full production metadata, and a reverse that leaves a skipped row unbound and unmodified. `test_vm_intent_custom_field_migration.py` applies and reverses the 0088 intent removal against independently transcribed production shapes and pins null/blank stripping plus list/object/value survival. `test_intent_diff_union.py` pins every VM/intent operation combination, deleted-intent resolution through `original`, single dispatch, and the merge-classification and password-warning oracle. `test_vm_intent_ui_contract.py` and `test_template_content_sync_now.py` cover form stamp exclusion, autoescaped user-data markup, and populated or absent intent cards. `test_other_reflection_readers.py` pins the typed virtual-disk storage relation and rejects remaining reflection custom-field reads.
- `test_vm_intent_django.py` renders the intent card through the real Django
  template engine and proves operator-supplied user data is escaped. Keep it
  enumerated in `.github/workflows/django-tests.yml`; a mocked-suite skip is
  not execution evidence.
- `test_version.py` pins the combined NetBox 4.7 companion cell: immutable
  netbox-ceph, netbox-pbs, netbox-pdm, and netbox-packer sources; checked-out
  HEADs and reviewed pyproject digests; the composed hash-locked dependency
  artifact; editable no-dependency installation; and post-migration assertions
  that NetBox registers all five plugins without plugin system-check warnings.
  Do not replace this with import-only coverage or a mutable branch checkout.
- `test_services_sync_datacenter.py`: behavior tests for `sync_datacenter` scoping against a stubbed module loader (mirroring the `sync_firewall` harness): a CPU-model response row for an endpoint outside the run's resolved scope is refused — neither upserted nor included in stale marking — pinning the local half of the endpoint scope that query-param forwarding cannot enforce against a backend that ignores `proxmox_endpoint_ids`. Also pins that a cluster name claimed by two endpoints resolves to nobody (`_resolve_endpoint_by_cluster_name` returns `None` instead of `.first()`-guessing), the same rule the firewall harness pins on its side together with the single-claimant case still resolving.
- `test_services_backend_context.py`: AST contract for `get_fastapi_request_context` / `get_fastapi_endpoint_with_token` signatures and the three endpoint-resolution branches in `services/backend_context.py`.
- `test_views_vm_config.py`: AST contract for `ProxmoxVMConfigTabView` — `register_model_view` path/name, `ObjectView` base, `ViewTab` label/permission, and the helper extractors.
- `test_detail_view_templates.py`: fast AST/filesystem contract for every
  plugin `ObjectView` registered with `register_model_view`; validates explicit
  and default template paths without bootstrapping Django. It also pins that
  the InfluxDB detail page uses only fail-closed URL/token display properties.
- `test_detail_view_templates_django.py`: real-NetBox complement in the
  supported-version matrix. It imports the complete plugin URL surface, walks
  NetBox's populated runtime view registry, requires exact registry identifier
  and qualified-class identity for all 57 mandatory views (plus the optional
  netbox-pdm endpoint view), proves the pinned companion first registers its
  own PDM detail view and the Proxbox integration deliberately replaces it,
  resolves every plugin `ObjectView`'s actual
  template through Django's loader, and uses an authenticated Client to
  GET/render all 17 detail routes repaired by the missing-template bug. The SSH
  credential smoke also proves stored ciphertext never reaches the response.
- `test_influxdb_metrics_contract.py`: fast model/serializer/table contracts
  for InfluxDB URL and token-reference validation and fail-closed output. Its
  table harness pins both list rendering and CSV/export value extraction to
  `influx_url_display`, so malformed legacy URLs cannot bypass masking through
  the list surface. It also pins model-level change-log serialization and the
  exclusion of raw URLs from free-text search.
- `test_influxdb_metrics_django.py`: real-NetBox migration and security-surface
  coverage for metrics metadata. It discovers the plugin migration leaf and its
  parent dynamically, verifies row quarantine plus irreversible historical
  `ObjectChange` masking, proves post-migration `objects.create()` and
  `queryset.update()` cannot persist an invalid enabled URL/query-token state,
  and exercises the changelog page, core ObjectChange REST representation,
  bypass-written list search, and edit GET behavior.
- `test_metrics_reconciliation.py`: isolated behavior coverage for official
  Proxmox Influx field/tag normalization, pull payload bounds and fixed endpoint
  selection, pull-only credential isolation, deterministic exact-duplicate
  collapse, Influx conflict precedence, and partial-source responses.
- `test_pdm_endpoint_permissions_django.py`: real-NetBox permission coverage for
  the PDM detail override's discovered-remotes table, including a parent-only
  viewer and an object-constrained `PDMRemote` grant.
- `test_views_storage.py`: AST contract for the eight `ProxmoxStorage*` view classes — `__all__` membership, list-view `path=""` registration, child-tab paths/labels/permissions, the detail view's short `request_timeout`, and the explicit `MultiValueCharFilter` preserving `nodes` query/OpenAPI behavior after its `TextField` migration.
- `test_storage_content_fetch.py`: pure adversarial coverage for the storage
  content process-wide pool and streamed fetcher. Repeated page-deadline calls
  whose fake HTTP work keeps trickling prove that live workers and occupied
  slots never exceed four; separate cases pin graceful partial notices when all
  slots are occupied, active wall-clock abort of a trickling response, and the
  decoded response-size ceiling. It path-loads `views/storage_content.py` so the
  mocked suite exercises these resource-lifetime rules without NetBox/Django.
- `test_storage_nodes_capacity_django.py`: real NetBox/Django coverage proving
  storage node membership longer than 255 characters passes the model, form,
  serializer, filterset, REST list/bulk, and database boundaries unchanged. Its
  migration case discovers the storage migration and its parent dynamically,
  then exercises expand-only rollback/reapply in a forward-created isolated
  database without pinning a collision-prone migration number. Its no-database
  cases prove the live-content fan-out stays at four workers, issues no more than 64
  authenticated calls for a 5,000-node membership, respects one absolute
  deadline even when a call ignores its socket timeout, bounds late-refill HTTP
  timeouts to the remaining budget, rejects real malformed/error envelopes
  without mocked validation, and
  reports partial/truncated results explicitly in every usage-data template
  branch.
- `test_proxmox_endpoint_api_only_ssh_optional.py` (real-Django) and `test_proxmox_endpoint_form_js.py` (Node, no Django): API-only endpoints ignore SSH input. The Django file posts the reporter's shape (junk SSH username, bogus fingerprint, out-of-range port, or SSH fields absent) with `access_methods=api` and requires a valid form that stores none of it, while `api_ssh` still validates, at both the form and `ProxmoxEndpoint.clean()`. Mutation-checked: removing either gate turns four of its six cases red. The Node file copies `proxmox-endpoint-form.js` to a `.cjs` temp file (an enclosing ESM `package.json` must not change how it loads) and pins the disclosure table: SSH section only for API + SSH, template builds only with writes, monitoring only with both, and a checked option or a section holding an error is never hidden. It also pins that the script hides with a class and never disables inputs, because disabled inputs are not submitted.
- `test_ssh_credential_fields_js.py` (Node, no Django): field-level disclosure of the shared SSH credential controls by `ssh-credential-fields.js`. The expected visibility matrix per source, storage, and authentication method is written by hand from the operator documentation, never derived from the script. It also pins that an error row, a checked clear checkbox, and a selected service or OpenBao credential stay visible; that a hidden typed secret is emptied while hidden non-secret values are submitted unchanged; that browser validation is switched off only for a hidden invalid control; that an unknown source or a missing source control leaves the form untouched; and that both endpoint templates load the script, the edit form after the section script. Mutation-checked: fourteen single-line mutations of the script and the template wiring each turn it red.
- `test_proxmox_endpoint_settings_view.py`: AST contract for the Proxmox endpoint Settings tab registration, permissions, form usage, and context wiring.
- `test_endpoint_templates_tab.py`: AST/source + behavior contracts for the endpoint **Templates** tab. Covers `ProxmoxEndpointTemplatesTabView` structure (`ObjectView` base, `__all__`, `template_name`, `ViewTab` label/permission/weight, `path="templates"`, `get_extra_context` + classification helpers, wiring into `views/__init__.py`), the live-fetch source contract (`/cloud/vm/templates` with `cloud_init_only=false` + `/cloud/lxc/templates`, `get_fastapi_request_context`/`resolve_backend_endpoint_id`, cloud-init derived from `cloud_init_drives`/`cicustom`, graceful `backend_error` degradation), the `integrations/packer.py` detection + guarded add-URL helpers, template contracts (three `data-category` groups, category filter, packer create button enabled only when both endpoint write gates pass, with a working refusal tooltip), and mirrored behavior tests for cloud-init classification / byte→GiB / LXC name derivation. Pure AST/source based — no NetBox bootstrap.
- `test_packer_endpoint_authorization_contract.py`: source contracts for the
  default-off model field, idempotent migration, form/API wiring, and paired
  endpoint capability documentation.
- `test_endpoint_create_instance.py`: AST/source + local-stub behavior contracts for the Templates-tab **Create new instance** wizard. Covers the registered `create-instance` view, POST-only permission gate, `allow_writes` early exit, direct proxbox-api QEMU/LXC payload builders, cloud-init validation, VMID collision retry, actor/idempotency headers, verbatim backend 403 surfacing, template Actions columns, disabled-button tooltip, wizard steps, CSRF/fetch contract, and unsafe-JS exclusions. No real provisioning is performed.
- `test_overwrite_flags_contract.py`, `test_overwrite_vm_type_contract.py`,
  `test_overwrite_vlan_contract.py`, and
  `test_sync_params_flag_flattening.py`: contract coverage for the overwrite
  flag field set, VM type and VLAN overwrite behavior, and sync query parameter
  flattening.
- `test_vm_sync_device_flag_enforcement.py`: pins PR #342. Asserts the six `overwrite_device_*` fields are in `OVERWRITE_FIELDS` and that `_build_base_query_params` serializes per-endpoint device-flag values into the SSE query string.
- `test_settings_view_encryption.py`: tests Settings view encryption-key handling and sensitive-field behavior.
- `test_encryption_key_recovery.py`: fast AST/source/security contracts proving
  the central recovery registry exactly matches every plugin model `*_enc`
  field plus the optional netbox-pbs fallback API key, trust receipts are
  complete, dormant optional tables are recognized, rotation orders all
  verification before writes, registered writers
  share the settings-row protocol and recovery uses one quoted PostgreSQL
  table-lock protocol, reset is confirmed/atomic/non-signaling, clears only
  undecryptable selected fields, preserves healthy fields/rows, and
  operationally disables only affected rows,
  audit payloads are secret-free, key material is withheld, and
  signal/list/dashboard recovery surfaces stay fail-closed.
- `test_encryption_key_recovery_django.py`: real-NetBox coverage for the eight
  always-installed families and twelve local ciphertext fields: successful rotation,
  wrong-old-key refusal, drifted-setting repair, corrupt-value full rollback,
  proxbox-api versioned active-key/full-credential attestation, disabled-row
  zero-network rotation, and immutable target capture, model/API/form mutation
  guards, exact reset confirmation, separate permission enforcement, selective
  trust-state clearing with no save signals, usable secret-free UI, and
  encryption-error signal boundaries. It covers both default and base managers,
  direct key update/bulk-update rejection, protected conflict-upsert rejection,
  and the real key-bearing settings save frame's exception redaction. A
  PostgreSQL `TransactionTestCase` proves the table lock excludes a concurrent
  ciphertext writer and that a writer which captured old-key ciphertext cannot
  save after rotation; stale full/partial
  saves and conditional `QuerySet.update()` writers cannot resurrect reset
  credentials, trust, enabled state, or Firecracker online status; a concurrent
  conflict upsert likewise cannot undo reset quarantine, while explicit
  post-reset credential re-entry remains allowed.
  It also proves the optional netbox-pbs family is omitted only when the app and
  table are genuinely absent, dormant ciphertext blocks rotation, an installed
  but unresolved model/schema/table fails closed, cloud-init/terminal/PBS writer
  compatibility survives the guard, and settings/status/terminal exception
  reports remain secret-free. It verifies secret-free ObjectChange
  attribution/counts and is included in the Django matrix.
- `test_settings_view_hardware_discovery.py`: GET/POST handling of the
  `hardware_discovery_enabled` master flag and the separate default-off
  `hardware_discovery_sync_nic_macs` opt-in — initial population, save paths,
  missing-field fallback, and `update_fields` membership.
- `test_cloud_customer_network_settings.py`: source contracts for the five `ProxboxPluginSettings` cloud-customer network fields, migration 0059, form/API/template/view/docs wiring, and estate-agnostic migration defaults.
- `test_ceph_runtime_settings.py`: source contracts for migration 0077, bounded model/form fields, serializer/view/template wiring, documentation, environment override names, and the immutable cross-service timing contract.
- `test_ceph_runtime_settings_django.py`: real Django/DRF validation checks proving the model, form, and settings serializer accept the documented bounds, reject polling greater than timeout (including partial API updates), and apply migration 0077 to an existing row with the documented defaults. Its migration test creates an isolated database at migration 0076, advances to 0077, and drops that database without changing the shared test database's migration graph.
- `test_settings_view_ceph_runtime.py`: stubbed SettingsView GET/POST behavior proving all three Ceph timing values populate the form, persist on the singleton, and are included in `update_fields`.
- `test_node_ssh_credential_model.py`: `normalize_fingerprint` accept/reject behavior, Fernet-backed `set_password` / `get_password` and `set_private_key` / `get_private_key` round-trips, `EncryptionKeyMissing` and `DecryptionFailed` exits, and AST contract on `models/ssh_credential.py` (NetBoxModel base, required fields, `OneToOneField(ProxmoxNode)`, auth-method choices, `clean()` calling `normalize_fingerprint`).
- `test_node_ssh_credential_api.py`: `_NetBoxTokenCanViewNodeSSHCredential.has_permission()` NetBox-token permission checks, `_credential_for_node_identifier()` ProxmoxNode/NetBox-device lookup compatibility, `_metadata_payload()` redaction, AST contract on the by-node viewset (`_ProxboxDashboardPermission` for metadata, NetBox-token permission for secrets, HTTPS-required guard in non-DEBUG, 503 on missing encryption key), and `api/urls.py` route registration. Also **behavioral** coverage of `NodeHostKeyFingerprintAPIView.get` (the Terminal-tab node host-key scan) via the stub loader: `ssh_access_enabled` 403 gate, no-IP 422, no-backend 503, success forwards `host`/`port` to proxbox-api and returns the fingerprint, invalid `?port=` defaults to 22, and old-backend 404→503 downgrade. Also covers `NodeSSHCredentialSecretsAPIView._resolve_from_device_openbao()` (issue #614): a `NodeSSHCredential.DoesNotExist` on the primary lookup defers to `device_openbao_ssh_resolver.resolve_node_ssh_from_device_openbao()`, a valid `?port=` is parsed and forwarded while an invalid one is dropped to `None`, a returned payload is passed through as `200`, `None` becomes the existing `404` "no local credential" body, and a raised `PermissionDenied` becomes `403` with its message and no traceback. `_proxmox_node_for_identifier()` mirrors `_credential_for_node_identifier()`'s ProxmoxNode-PK-first, linked-device-PK-second resolution — proven with a node whose own pk (42) differs from its linked device's id (4242) so a stub that ignored the lookup field could not pass vacuously — and fails closed (`404`, "Multiple Proxmox nodes…") rather than picking one when two `ProxmoxNode` rows share one device id; the fake `_NodeQuerySet.get()` used to prove this raises real `DoesNotExist`/`MultipleObjectsReturned` semantics rather than always returning a single fixed node. **Identifier collision (round 2):** both `_credential_for_node_identifier()` and `_proxmox_node_for_identifier()` now always resolve *both* interpretations of `node_id` before returning, and `test_credential_lookup_refuses_a_pk_versus_device_id_collision()` / `test_resolve_from_device_openbao_refuses_a_pk_versus_device_id_collision()` prove that when `node_id` is simultaneously one row's own PK and a *different* row's linked-device PK, the lookup raises `_AmbiguousNodeIdentifier` (surfaced as `404`, never silently falling through to the OpenBao path) rather than preferring the PK match. The counterpart tests (`…_pk_match_wins_over_an_unrelated_multi_device_match` / `…_pk_match_wins_over_unrelated_collision`) prove the opposite is *not* broken: unrelated nodes that happen to coincidentally share this value as a device id among **themselves** (`MultipleObjectsReturned` from the device-id lookup alone) must not block an otherwise clean, unambiguous PK match — only a genuine disagreement between the two interpretations is a collision.
- Native OpenBao fixtures must model NetBox 4.7 request identity with a fresh UUID `request.id`, and must reset `current_request` in `finally`. Historical settings INSERT tests must temporarily default every physically retained non-null column that the historical model cannot name, deriving defaults from the projected migration state and dropping the temporary database defaults afterward. The by-node credential API supports a Proxmox node ID and a linked `dcim.Device` ID with collision refusal. Successful hardware credential fixtures must persist an enabled owning endpoint with `api_ssh`; disabled and API-only refusal coverage must remain intact.
- `test_device_openbao_ssh_resolver.py`: real path-loaded (not AST-only) behavior coverage for `netbox_proxbox/api/device_openbao_ssh_resolver.py` (issue #614), stubbing only `django.apps`/`django.contrib.contenttypes`/`django.core.exceptions` since every netbox-openbao model is resolved through `apps.get_model()` rather than imported at module load time. Covers the SSH-access gate (a disabled owning `ProxmoxEndpoint` denies before any lookup runs; no owning endpoint is not gated), that netbox-openbao being uninstalled or the node having no linked device both return `None` rather than raising, and that a match is revealed directly with no further fallback. `_match_openbao_endpoint()` fails closed (`PermissionDenied`, without logging any credential/material) on more than one credentialed SSH endpoint and is narrowed to exactly one by an explicit port. `_reveal_openbao_endpoint()` verifies the credential's identity with an *independent* `apps.get_model("netbox_openbao", "Credential")` lookup keyed by `endpoint.credential_id` that also requires the reverse `service_endpoints` relation back to this exact endpoint — not a trust of a possibly stale cached `endpoint.credential` — and credential type before trusting `reveal_credential_material()`'s payload; shapes password vs. keypair responses (`auth_method` mapped to the existing `"password"`/`"key"` contract, not netbox-openbao's own `credential_type` spelling); and never lets a provider exception's text escape the raised, generic `PermissionDenied`. There is no legacy-plugin fallback path in this module — see `CLAUDE.md`/`AGENTS.md` for why one is not present. **Feature detection (round 2):** `_get_openbao_model()` converts `apps.get_model()`'s `LookupError` — real Django behavior for a model an installed app doesn't define, reproduced in the fake `_FakeApps.get_model()` rather than a fictitious stand-in exception — into "not available"; `test_get_openbao_model_returns_none_for_a_missing_model`, `test_match_openbao_endpoint_returns_none_when_service_endpoint_is_undefined`, `test_resolve_node_ssh_returns_none_when_service_endpoint_is_undefined`, and `test_reveal_openbao_endpoint_returns_none_when_credential_is_undefined` cover this at each layer, against an empty `models={}` registry — exactly the shape of the pinned CI netbox-openbao revision, which predates `ServiceEndpoint` (see `docs/companion-plugins/netbox-openbao.md`). **Authorization**: the fake `Credential.objects` queryset asserts `restrict(user, "reveal")` is called before `filter()`/`first()` (an `AssertionError` if not, so a regression that drops the check cannot pass silently) and honors an explicit `authorized_users` allowlist mirroring NetBox's `RestrictedQuerySet`. An unauthenticated caller (`user=None`) is denied before any queryset call; a caller authenticated but outside the allowlist — modeling one holding only `view_nodesshcredential` — is denied; and an authorized caller succeeds, proving the gate discriminates rather than always denying or always passing.
- `test_ssh_terminal_credential.py`: **behavioral** unit tests for the extracted Terminal-tab credential validators (`netbox_proxbox/views/endpoints/ssh_terminal_credential.py`), loaded by file path against a stubbed `ssh_credential` module (no NetBox bootstrap). Covers `validate_terminal_credential` (valid password/key, auth-method inference + mismatch errors, missing username/fingerprint, non-dict, port range + non-numeric + falsy-defaults-to-22) and `one_shot_payload` (password vs private_key shape).
- `test_ssh_terminal_ui.py`: source-contract coverage of the Terminal-tab SSH credential surface — model fields, `open_ssh_terminal` permission, terminal + session view registration, per-node `ssh_ready`/`can_store_credentials` context, session-view store/one-shot handling (delegating to the extracted validator module), security gates, the credential modal template (fields, Fetch host key, Use once/Store, data-API trigger/dismiss, no `innerHTML`), and the browser JS modal logic.
- `test_node_ssh_credential_ui.py`: source contracts for the SSH credential UI CRUD routes, registered generic views, navigation entry, Settings hardware-discovery flag rendering, write-only secret form fields, and credential-specific table defaults.
- `test_node_ssh_credential_form_django.py`: real NetBox form persistence for
  password and private-key credentials, with and without tags. Pins ciphertext
  storage, auth-method/secret validation, the configured-encryption-key gate,
  the `instance._m2m_values` contract used by NetBox's M2M save chain, and
  invalid-bound/unbound HTML rendering that never echoes password or private-key
  values while retaining multiline private-key cleaning.
- `test_form_super_delegation.py`: package-wide AST guard requiring every
  `_post_clean()` form override to call `super()._post_clean()`, preserving
  NetBox's model construction, validation, and M2M preparation behavior.
- `test_hardware_discovery_custom_fields_migration.py`: migration `0049_register_hardware_discovery_cfs` registers all six custom fields with correct types, content-type bindings (`dcim.device` / `dcim.interface`), `ui_editable="hidden"`, `filter_logic="disabled"`, idempotency, unregister path, and dependency chain.
- `pure_loader.py`: the shared loader for the Django-free modules
  (`netbox_proxbox/anonymize.py`, `netbox_proxbox/views/error_utils.py`,
  `netbox_proxbox/redaction.py`). Both consumers import
  `netbox_proxbox.redaction`, which a plain `spec_from_file_location` cannot
  satisfy — resolving that sibling executes the real package `__init__` and
  needs Django, and reaching `error_utils` additionally executes
  `netbox_proxbox/views/__init__.py`. It seeds stub packages plus the
  path-loaded `redaction` module into `sys.modules` under `monkeypatch`, so the
  entries are scoped to the test. **Four** suites use it
  (`test_anonymize.py`, `test_bug_report.py`, `test_views_error_utils.py`,
  `test_redaction_vocabulary.py`); each previously carried its own copy of the
  preparation, which is the same duplication that let the two redactors drift.
- `test_redaction_vocabulary.py`: pins that **both** redactors honour the whole
  shared vocabulary. It does not compare the two modules' constants — that would
  prove only that they read the same list — but pushes every marker through
  `anonymize.Anonymizer.scrub` **and** `error_utils.redact_sensitive` /
  `redact_sensitive_text` as real input and requires the canary to die in both.
  `_REQUIRED_MARKERS` / `_REQUIRED_SCHEMES` are a **fixed oracle transcribed
  once**, because the per-marker sweeps take their parameters *from* the
  vocabulary: deleting an entry silently deletes its own test cases, and only an
  independently written list catches that. Mutation-tested in both directions —
  removing a marker or an auth scheme from `redaction.py` turns it red, and the
  scheme case fails with `error_utils` visibly leaking the token. It also
  asserts that neither module has acquired a Django import, since it loads both
  by path.
- `test_anonymize.py`: per-pattern behavior tests for `netbox_proxbox/anonymize.py` — credentials (assignment and header forms), IPv4/IPv6/MAC, URLs (host replaced, userinfo dropped, path kept), realm principals, e-mails, and FQDNs — plus the two properties the feature rests on: stable mapping across calls on one instance, and idempotence. MAC cases cover colon, six-group hyphen, three-group hyphen, and Cisco-dotted forms, require one placeholder across equivalent renderings, and pin UUID and longer hyphen/dot/colon identifier preservation, including an EUI-64-like labeled value. Overlap cases require complete IPv6/FQDN redaction before MAC matching, and labeled cases cover MAC fields whose labels end in hexadecimal characters plus all four renderings after compact `hwaddr:`/`macaddr:` fields. It also pins the three deliberate **non**-matches that keep a report readable: a wall-clock timestamp, a dotted version, and a dotted Python path in a traceback. Loads the module by path so it stays runnable without Django; if it ever needs one, the anonymizer has grown a dependency it must not have.
- `test_proxbox_job_filter_django.py`: real-database parity between `jobs.proxbox_sync_job_q()` and `jobs.is_proxbox_sync_job()`. It creates a matrix of `Job` rows (data-payload, legacy queue, default label on each allowed queue **including SQL NULL**, whitespace-padded names, targeted per-VM names, other plugins' jobs, and near misses), asks the **predicate** which are Proxbox jobs, asks the **database** the same through the `Q`, and requires the answers to be equal — the predicate is the oracle, the `Q` is under test. A companion case asserts the matrix produces both verdicts, so the parity assertion cannot pass against a `Q` matching everything or nothing. Runs in the NetBox matrix only.
- `test_sync_jobs_api_django.py`: real-database behaviour of the `sync-jobs/` endpoint. Each test states the documented rule **in Python** over the row definitions and compares that expectation against what the database returns — the rule is the oracle, the `FilterSet` is under test; deriving the expectation by calling the filter would prove only that it equals itself. The base-queryset case reuses `is_proxbox_sync_job` as its oracle, the same way the `Q` parity test does. Covers the open endpoint scope in all three jsonb states (key absent, JSON `null`, empty list), the `all`/absent sync-type rules and the legacy singular `sync_type` key, the VM scope *not* being a wildcard, `errored` matching a `completed` run that recorded an error, the inherited core filters still working, and a `cluster_id`/`node_id` resolving to no endpoint returning nothing rather than everything. `test_endpoint_ids_are_matched_as_strings_not_integers` is named for the silent failure it prevents: ids are stored as strings, so a numeric containment test matches nothing and looks plausible. Serializer cases pin that the list representation differs from the detail one by exactly `log_entries`. Runs in the NetBox matrix only — it is registered in `.github/workflows/django-tests.yml`, which is where DB-backed tests actually gate; `.gitea/workflows/ci.yml` runs only the mocked suite.
- `test_proxbox_job_list_page.py`: mocked-suite AST/source contracts for the Proxbox-only jobs page — the nav target is `plugins:netbox_proxbox:job_list` and not `core:job_list`, the route is mounted, the view is exported, the queryset is filtered, the view/table subclass core rather than reimplementing it, the bug-report column gates on `is_reportable_status`, and the list does **not** build the modal per row (it would defeat `defer("data")`). Also pins the two `Q`-translation traps the matrix test owns behaviorally: the NULL `queue_name` branch and the `\s*` whitespace tolerance that mirrors the predicate's `.strip()`.
- `test_cluster_tracking_repair_django.py`: real-NetBox regression for the
  recovery of cross-endpoint tracking links left by releases before
  endpoint-scoped cluster discovery. It builds three endpoints that each hold a
  tracking row for every cluster, linked to the matching native cluster, plus
  cluster sidecars that point at foreign rows. It reproduces both reported
  failures, then proves that one cluster/node pass per endpoint releases only
  each endpoint's own foreign links, every `sync-cluster` claim then succeeds,
  and a second pass is clean. It also covers the fail-closed cases (no live
  name match, an authority conflict, a disabled endpoint, disabled cluster
  sync), proves that no other endpoint row or native cluster is written, and
  tables the pure release plan. It is enumerated in
  `.github/workflows/django-tests.yml`.
- `test_backup_replication_views.py`: view coverage for backup routine and replication list/detail pages.
- `test_home_context.py`: tests for home page context assembly.
- `test_operator_migration_ux.py`: source-contract and pure outcome tests for
  issue #217's operator migration UX, hardened by issue #255. Pins the
  `sync-state/repair/` route, lazy `sync-state/bootstrap-status/` route,
  `RepairSyncStateView` permission stack, proxbox-api `/extras/bootstrap-status`
  and `/extras/custom-fields/reconcile` helper strings, Home/Settings template
  inclusion of the shared bootstrap-status card, nested backend response
  handling, duplicate active-job guarding, and outcome mapping without
  bootstrapping NetBox. **The reconcile is non-fatal (issue #255):**
  `test_repair_outcome_reconcile_failure_still_queues_rebuild_sync` /
  `…_reconcile_exception_still_queues_rebuild_sync` pin that an inner `ok:false`
  reconcile response or a raised reconcile still enqueues the full sync, sets
  `reconcile_warning`, and returns `status="success"` — because the sync's
  preflight is the recovery path — while
  `test_repair_outcome_enqueue_failure_after_reconcile_warning_is_fatal` keeps a
  failed *enqueue* fatal. `test_bootstrap_status_card_is_hidden_until_it_needs_attention`
  pins the template: `d-none` by default outside the dedicated repair page
  (`proxbox_repair_page` bypasses the guard), `data-can-view`, the
  `needsAttention`/`revealCard` reveal-only-on-HTTP-200-`ok:false` logic, the
  auto-check on load, and no `innerHTML`.
  `test_dedicated_repair_page_hosts_the_bootstrap_status_card` and
  `test_repair_page_is_reachable_only_from_the_home_footer` pin that the card
  moved to `sync_state_repair.html`, is gone from `home.html`/`settings.html`,
  is linked from the Home `footer_links` block, and has no `navigation.py` entry.
- `test_stack_setup.py`, `test_stack_sync_polling.py`: integration-level stack setup and sync polling behavior tests.
- `test_templatetags.py`: tests for custom Proxbox template tag helpers.
- `e2e/`: stack-oriented tests that exercise the proxbox-api and NetBox integration flow end to end.
- `test_sync_state_endpoint_backfill.py`,
  `test_sync_state_relation_resolver.py`, and
  `test_sync_state_endpoint_backfill_django.py`: pure-decision, focused-ORM,
  and real-ORM coverage for VM sync-state relation repair. They prove that the
  current-run stamp and endpoint map are insufficient without authoritative
  native-cluster ownership; missing, foreign, duplicate, and conflicting claims
  refuse every update. They also prove native-linked cluster selection, stale
  cluster-name consistency checks, device-linked node authority when the VM has
  a native device, recorded-name consistency, and cluster checks. They also pin
  the no-native-device fallback to null-node initial binding, prove that it
  never replaces an existing relation or crosses endpoints, and cover drift
  repair, idempotence, and a complete console identity from a row whose three
  relation FKs started null.
  The historical endpoint repair tests also prove locked cluster and node
  corroboration; name-only rows remaining unbound under
  `no_relation_evidence`, with their recorded cluster names retained in the
  bounded sample; token-gated exact-row operator binding of those rows; refusal
  and bounded reporting of contradicted or otherwise uncorroborated rows;
  conjunctive ownership when cluster and node relations are both present,
  including both disagreement orders; current-map ambiguity refusal; locked
  evidence revalidation; deterministic exact-PK review tokens; stale-token
  added/removed diagnostics; exact-row operator confirmations; and non-mutating
  previews. The focused tests keep
  mutation-sensitive transaction, `select_for_update()`, and
  `endpoint__isnull=True` update assertions. The Django suite is explicitly
  enumerated in `.github/workflows/django-tests.yml` and covered by
  `test_pytest_django_scope.py`. `test_jobs.py` additionally pins the job-side wrapper: an ordinary resolver exception is recorded with its class only and the job result is still persisted, while the job deadline and the worker timeout propagate and are never recorded as a resolver failure.
- `management/`: tests for Django management commands. `conftest.py` installs `django.core.management.base` and `django.contrib.auth` stubs at conftest import time so command modules can be imported without bootstrapping Django. `test_proxbox_sync.py` covers the `proxbox_sync` command — enqueue happy path, `--user` override, missing-user / missing-FastAPI / unreachable-backend errors, and `--wait` polling (terminal success and terminal failure). `test_proxbox_backfill_sync_state_endpoints.py` loads the real backfill service against focused ORM fakes and proves dry-run versus update behavior, selected FastAPI endpoint forwarding, non-zero empty resolution, fail-closed branch guarding, active-branch update plus merge behavior, strict confirmation parsing/current-map validation, required apply tokens, changed-set refusal, name-only refusal with retained sample evidence, and exact token-gated confirmed-row output. `test_ensure_cloud_customer_network.py` covers idempotent Role/VLAN/Prefix/gateway creation and settings population for `ensure_cloud_customer_network`.
- `netbox_test_configuration.py`: NetBox settings stub used during tests.

## Dependencies

- Inbound: CI pipeline and local `pytest` invocations.
- Outbound: the plugin views, JS, templates, and utility modules under `netbox_proxbox/`.

## Notes

- Tests rely heavily on compatibility stubs in `conftest.py` rather than a live NetBox database.
- When changing view, job-enqueue, or template contracts, update both the runtime code and those stubs.
- `test_frontend_contracts.py` guards against accidental regressions in public-facing attribute names and JS function signatures.
- **Wire-contract tests:** `test_sse_schema_mirror.py` validates local REST/SSE schema mirrors against `contracts/proxbox_api_sse_schema.json`. It must not import or install `proxbox-api`; the plugin and backend communicate over HTTP, not direct Python calls.
- **AST-based source contracts** (e.g. `test_version.py`, `test_signals.py`, `test_services_backend_context.py`, `test_proxmox_endpoint_settings_view.py`, `test_views_vm_config.py`, `test_views_storage.py`) parse the relevant module with `ast` and never bootstrap Django. Use this pattern when the runtime cost of starting NetBox would dominate the test value. When such a test needs a module's constant values, read them with `ast.literal_eval` — never `eval()`, which the workspace security hook rejects outright.

### Stub-loader constraints

Tests that load a plugin module by file path (`spec_from_file_location` +
`monkeypatch.setitem(sys.modules, ...)`) run it against hand-built stub modules
rather than real NetBox. Two failure modes are easy to hit and hard to read:

- **No `@dataclasses.dataclass` in a module that uses `from __future__ import
  annotations`.** Under Python 3.14, `dataclasses._is_type` resolves string
  annotations through `sys.modules[cls.__module__]`, which is `None` for a
  path-loaded module the loader never registered — so the decorator raises
  during import, far from the actual test. `jobs.py`'s `PreflightResult` is a
  plain class with `__slots__` for exactly this reason.
- **Stub the whole `netbox_proxbox.services` package, not individual
  submodules.** `jobs.py` imports `netbox_proxbox.services.branch_lifecycle`
  lazily inside `run()`, guarded only by `except ModuleNotFoundError`. A partial
  stub lets the real `services/__init__.py` execute, which drags in
  `backend_proxy.py` and raises a chain of `ImportError`s — a *different*
  exception class, so the guard does not catch it and the test fails on an
  unrelated import. `monkeypatch.setitem(sys.modules,
  "netbox_proxbox.services", services_mod)` is the established idiom; see the
  `run()`-level tests in `test_jobs.py`.
- **A new `from netbox_proxbox.sync_params import …` name must be added to the
  stub in `test_service_monitoring_scheduler.py`.** That test installs a
  hand-built `netbox_proxbox.sync_params` module listing each symbol `jobs.py`
  imports; a name missing from that list fails at *import* time with
  `ImportError: cannot import name … (unknown location)`, in a test that has
  nothing to do with the change.
- **The `proxbox_sync_job_module` fixture models a *normal* deployment: one
  enabled Proxmox endpoint that resolves to a backend wire id.** Its
  `_EndpointManager.filter()` synthesizes rows on demand — per requested pk for a
  `pk__in`/`pk` lookup, and a single default endpoint (pk 1) for an *unfiltered*
  `filter(enabled=True)` — and the fixture installs a default
  `sync_stages._resolve_wire_endpoint_ids` that maps each scoped pk to itself.
  Both defaults are load-bearing: without them every `run()`-level test lands in
  the "no enabled Proxmox endpoint" / "never resolved to a backend id" fail-loud
  branches, exercising a disabled-estate path none of them meant to test, and the
  failure surfaces as ~19 unrelated tests breaking at once. A test that wants the
  empty estate must override `models.ProxmoxEndpoint` itself (see
  `test_proxmox_endpoint_scopes_returns_no_scope_when_every_endpoint_disabled`);
  a test that wants a resolution failure re-patches `_resolve_wire_endpoint_ids`,
  which wins because test bodies run after the fixture.
- **Load a security predicate, never mirror it.** When a stubbed module needs a
  helper that decides *whether an operation may proceed* — as opposed to one
  that merely performs I/O — install the real function via a path-loader instead
  of re-implementing it on the fake module. `test_jobs.py`'s
  `load_real_backend_sync()` is the pattern: stub `netbox_proxbox`,
  `.models`, `.utils`, `.services`, `.services.endpoint_enabled`, `.views`, and
  `.views.error_utils`, `spec_from_file_location` the target, then restore every
  saved `sys.modules` entry in a `finally`. A mirror silently stops testing the
  thing it names the moment the real code changes, and the tests keep passing
  while it does.
- **Coverage:** `pyproject.toml` defines `[tool.coverage.run]` with `source = ["netbox_proxbox"]` and `branch = true`, plus `[tool.coverage.report]` with `exclude_lines` for `TYPE_CHECKING` and `pragma: no cover` markers. Mocked CI invokes `pytest --cov=netbox_proxbox`; the real-Django matrix explicitly measures both `services.endpoint_autoconfiguration` and `api.serializers.resource_views` with branch coverage and an 85% floor so bridge-v1 serializer validation cannot remain unmeasured.

## Links

- Parent: [`../CLAUDE.md`](../CLAUDE.md)

## Local mock telemetry

The public E2E Proxmox mock uses FastAPI[standard]>=0.143.0 native telemetry,
with no collector or service defaults. Set `FASTAPI_OTEL_AUTO_CONFIGURE=true` to enable automatic setup; standard
OpenTelemetry environment variables select exporters or disable signals. Preserve the script/module
entry points, route operation identities and shared VM state. Selected SDK
providers retain ownership; scoped privacy must precede caller exporters.
See `../docs/developer/proxmox-mock-local.md` and `e2e/CLAUDE.md` for controls
and the actual loopback/domain regression commands. These mock checks do not
replace the existing real-NetBox and companion-plugin compatibility gates.

`test_release_0107_schema_validation.py` tests the private release catalog and
ordered deferred-DDL boundary without a database. The real PostgreSQL
`ReleaseSchemaValidationTest` in `test_release_0108_schema_validation_django.py`
uses the existing task-owned historical-database harness to challenge malformed
ownership and adopted service schema, invalid concurrent indexes, actual physical
ownership enforcement, complete unrecorded adoption, and deferred-DDL
rollback/retry. Run it with `Production0106ValidationUpgradeTest` and the existing historical
`SSHServiceChainMigrationTest` to retain
clean, retained-owner, reverse, and reapply controls. Mocked catalog tests do not
establish a real migration result. Use immutable source and isolated local
PostgreSQL fixtures; never use a managed database or another session’s database.

Release validation controls must retain good expected constraints while adding
conflicting enforcement; sole-invalid-index tests do not cover additive schema
drift. The real migration suite includes additional NULLS NOT DISTINCT,
not-null CHECK, credential username UNIQUE, expression/predicate dependency, and
unrelated endpoint-policy controls. Independent local database connections prove
that ordinary and concurrent index DDL cannot race the receipt and that bounded
lock contention fails without recording the migration, then permits a clean retry.
Whole-row controls include an actual JSON CHECK, mixed scalar/whole-row CHECK,
functional unique expression, unique predicate, and exclusion expression. Retain
unrelated scalar-expression and function-CHECK positive controls so an automatic
table dependency cannot cause blanket rejection. The earlier JSON CHECK discriminating control remains historical evidence.
New 0108 results require their own exact source identity.


## Post-candidate validation boundary

Release 0.0.31rc1 adds only `0108_v0_0_31_schema_validation` after the applied,
immutable `0107_v0_0_30_release`. Keep every numbered migration through 0107
byte- and mode-identical. The unchanged private `_release_0107_schema.py`
checks objects introduced by 0107; its marker identifies that invariant while
the actual migration executing it is 0108. It must remain 0108's last operation.
The source-bound full function audit and native qualification belong to this new
migration boundary, not a relabeling of the earlier pre-candidate experiment.

The 0107 and 0108 transactions commit separately. A failure in 0108 preserves
an already committed 0107 and leaves 0108 unrecorded. Do not claim joint rollback,
rewrite deployed history, or silently repair an unexpected schema. Reverse of
0108 is a no-op for schema/data; reapply validates again. Preserve actual recorder
and data evidence for explicit reviewed recovery. The original 0107 reverse
controls remain historical and do not prove that 0108 removes those objects.
