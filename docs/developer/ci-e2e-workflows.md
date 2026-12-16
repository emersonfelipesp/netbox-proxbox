# CI and E2E Workflows

This page documents the developer-facing GitHub Actions surface for
`netbox-proxbox`: the fast CI checks, the Docker E2E stack, docs automation, and
the staged TestPyPI/PyPI release pipeline.

## Workflow Map

| Workflow | Trigger | Purpose |
|---|---|---|
| `.github/workflows/ci.yml` | Main/develop push and pull request | Runs lint, type checks, compile checks, and the complete mocked pytest matrix. Core CI complete requires every original producer. NetBox-dependent Django tests skip here. |
| `.github/workflows/django-tests.yml` | Main/develop push, version tag, pull request and manual dispatch | Provisions real NetBox 4.5.x, 4.6.x, and 4.7.x source trees plus PostgreSQL and Redis, then runs seven public NetBox-backed compatibility rows, including the PDM override and all-companion profile. Django matrix complete requires the entire public matrix. The OpenBao companion suite is a separate private exact-commit release gate. The workflow hard-fails a missing harness and independently enforces at least 85% branch coverage for `services.endpoint_autoconfiguration` and `api.serializers.resource_views`; aggregate coverage cannot let either module mask the other. |
| `.github/workflows/e2e-docker.yml` | Pull request, manual, scheduled, reusable workflow call | Builds a real NetBox stack with the plugin, rqworker, proxbox-api `0.0.36.post1`, PostgreSQL, Redis, and a mocked Proxmox API. The harness relies on typed sync-state sidecars and does not call the removed backend custom-field creation route. |
| `.github/workflows/publish-testpypi.yml` | `v*rc*` tag push or RC-only manual dispatch (TestPyPI); GitHub Release published (PyPI) | Promotes the exact linked Gitea artifacts. Each isolated upload job checks out the exact source SHA before its locked publisher sync. Official PyPI releases require the already-pushed, package-verified final tag and `gh release create --verify-tag`; plain non-RC tag pushes do not trigger publishing. |
| `.github/workflows/docs.yml` | Main/develop push and pull request | Runs the strict MkDocs build. Only push events deploy the site; pull requests do not publish Pages. |
| `.github/workflows/page-coverage.yml` | Develop push, reusable call and pull-request events | Validates pages before integration into main or develop and preserves the existing merged-PR validation. It does not publish Pages. |
| `.github/workflows/docs-screenshots.yml` | Manual dispatch, `v*` tag push | Refreshes committed UI screenshots used by the docs site. A manual run may commit refreshed screenshots to its selected branch. A tag run checks out the immutable tag and never commits screenshots to a branch, but it still publishes the built documentation site to GitHub Pages. |
| `.github/workflows/nightly-contracts.yml` | Schedule / manual dispatch | Checks cross-repo contracts that must stay aligned with `proxbox-api`. |

## Complete checks and public source promotion

Core and Django quality run once for feature pull requests, while main/develop
pushes retain independent validation. Their existing version-tag and manual
events remain unchanged. Only superseded pull-request work cancels; main and
integration pushes finish independently. Core CI complete requires every
original lint, type, compile, package and mocked-test producer. Django matrix
complete requires all seven public compatibility cells with their unchanged
profiles, dependency locks, source pins and test commands. The OpenBao
real-Django suite runs separately against the exact release commit with its
reviewed dependency pins.

E2E selection complete is emitted for every pull request. A checked three-dot
Git diff applies the original path list:

```text
netbox_proxbox/**
tests/e2e/**
tests/test_backend_key_adoption*.py
.github/workflows/e2e-docker.yml
scripts/e2e_*.py
tests/test_e2e_*.py
```

The classifier uses NUL-delimited names and disables rename detection so a
selected deletion or rename to an unrelated destination still runs E2E. A
successful unrelated-path selection skips only the expensive prerequisite and
matrix graph. Matching changes retain the original prerequisite admission and
complete dynamic matrix, including the existing experimental Rust allowance.
Invalid or failed selection, missing output, failed admission and incomplete or
failed mandatory producers fail the completion check. Non-PR events retain the
original selected graph. Page Coverage now also validates open main pull
requests; its reusable and merged-PR events remain unchanged, and only
superseded live pull-request work cancels.

Feature, fix, release-preparation, and CI changes use reviewed squash pull
requests into `develop`. Strict public protection must use genuine exact-candidate results for Core CI complete, Django matrix
complete, E2E selection complete, Page Coverage and the original strict docs
build, with their actual emitted check identities bound to GitHub Actions.
Local summaries alone cannot authorize integration or replace canonical native
checks. These public results remain non-security evidence.

After CI is green on the exact `develop` commit, run
`python3 scripts/check_promotion_source.py verify-fast-forward <main-sha> <develop-sha>`
and push that exact commit to `main` without force. Pull requests into `main`
are not accepted, and the branches are identical after promotion. Release tags
are created on that commit, and final tag promotion still requires
`develop == main`. A forced branch update is never a release step. Once strict
public checks are installed, the legacy direct-main mirror workflow registration
must remain disabled. A CI-only integration must not publish Pages,
packages, release assets or container images. Temporarily pause only the
original docs writer around its main event, then restore its original state
after complete quality outcomes and proof that the event is processed with no
active writer. Do not replay that event or dispatch a Pages publication. Other
writer controls and their separate publication authorization remain unchanged.

## E2E prerequisite admission and readiness

The Docker E2E workflow admits shared inputs before it expands the matrix.
The full schedule retains 144 rows: 3 installation sources, 8 NetBox images,
2 backend runtimes, and 3 Proxmox services. Pull requests retain 24 rows with
the Python backend and PVE mock. Explicit supported input selections retain
their selected axes; invalid selections fail instead of selecting another mode.

The prerequisite job checks only installation sources used by the event.
Local-only plugin tests do not require a published plugin release. PyPI and
TestPyPI plugin modes require the exact source version at the selected index.
The container compatibility mode keeps its published-package behavior and
resolves the latest PyPI version once. Each published plugin selection becomes
a direct artifact URL with its published SHA-256 digest. Backend package modes
use the same selected-index rule and support only the Python runtime that those
packages ship. An explicit `pyo3-rust` or `both` request in a package mode is
refused before registry access; it never becomes a Python run or an image run.
Metadata transport refusals identify the package, selected version or latest
selection, and index on stderr. Successful stdout remains JSON, and failed
admission publishes no matrix or input output fields.
A missing package or image blocks matrix execution. Package installation never
falls back to a different backend image or package index.

Shared image admission resolves Linux amd64 manifests for the selected NetBox,
backend, mock, PostgreSQL, Redis, and package-build images. Matrix jobs consume
the admitted digests. Single-manifest platform checks use that captured digest,
not a second lookup of a moving tag. Explicit development mode uses one admitted backend
source SHA. This admission verifies direct inputs; it does not certify every
transitive dependency or replace the integration tests. A later registry or
network failure remains a failure and never selects substitute bytes.

Readiness checks inspect every required container before HTTP probes. An
exited, dead, paused, unknown, missing, or unhealthy container fails immediately
with state and container logs. Created, running, and restarting containers keep
their startup opportunity under a monotonic deadline: 60 seconds for database
health, 1200 seconds for NetBox, and 180 seconds for each remaining HTTP service.
Every inspection, HTTP request, and sleep consumes that deadline. A successful
probe is accepted only if it completes before the shared deadline. HTTP probes
ignore ambient proxies and do not follow redirects. Only the disposable PVE
mock probe permits its self-signed certificate.

The documentation-screenshot workflow uses the same readiness helper and the
same budgets: 1200 seconds for NetBox and 180 seconds each for the Proxmox mock
and proxbox-api. Its NetBox container migrates an empty database on every run,
which takes six to more than eight minutes on hosted runners; a fixed
iteration loop of about eight minutes failed on final release tags.

The helpers are `scripts/e2e_prerequisites.py` and
`scripts/e2e_readiness.py`. Their focused tests use fake registry, Docker,
HTTP, and clock boundaries. The public E2E result remains non-security evidence.
No Gitea consumer or trusted Django workflow pin changes with this admission.

The E2E Docker, page-coverage, documentation-screenshot, and release-validation
defaults are aligned on proxbox-api `0.0.36.post1`. E2E uses the exact published image
by default for workflow calls, pull requests, schedules, and manual dispatches;
building GitHub `main` is an explicit `dependency_mode: dev` opt-in. Page
coverage keeps the immutable NetBox 4.7.0 GA image, so its page and sync checks
exercise the current supported pair instead of combining NetBox 4.7.0 with a
backend certified only through NetBox 4.6.6.

The TestPyPI netbox-proxbox candidate selects the intended stable proxbox-api
`0.0.36.post1` from PyPI. Verify its actual availability and qualification before
running publication; source defaults establish no registry result. This remains
PyPI backend evidence, not TestPyPI backend evidence. Repository
variables are equality-checked configuration: when no explicit
`proxbox_api_version` input is supplied, release preparation fails closed unless
the resolved value equals the checked-in `0.0.36.post1` default. This prevents a stale
variable from silently validating a release against an older backend. A
different coordinated candidate pairing requires the existing explicit manual
workflow input.

## Authenticated Exact-Commit Matrix Bootstrap

Issue #300 adds `scripts/wait_for_github_django_matrix.py` as a reviewed
target-branch artifact. This bootstrap must not enable a Gitea consumer. No
private pre-merge or deployment workflow calls it yet, and its presence does
not promote the public Django matrix to trusted evidence.

### Trust boundary

The public matrix is **non-security evidence** while the candidate commit owns
the installed plugin package and its tests. Pinning the workflow prevents a
candidate from replacing `django-tests.yml` with a no-op success, but it cannot
prevent candidate package or test code from changing its own behavior. A
future **base-pinned external supervisor** is required before a matrix result
can become security-critical evidence. That supervisor must execute the waiter
from an immutable reviewed target-branch checkout, never from the candidate
checkout.

The supervisor supplies the expected short candidate branch, full lowercase
40-character SHA, positive GitHub run ID via `--expected-run-id`, and positive
run-attempt number via `--expected-run-attempt`. Both members of that trusted
pair are mandatory. A UTC `YYYY-MM-DDTHH:MM:SSZ` creation-time floor via
`--not-before` is an optional additional bound, never a standalone selector.
The waiter accepts only a completed successful `push` attempt whose
repository, head repository, branch, SHA, head-commit ID, workflow ID, workflow
API URL, and exact bare workflow path `.github/workflows/django-tests.yml` all
match. GitHub's workflow-run response returns that path without a branch suffix, so
branch provenance is deliberately bound through the separately checked
`head_branch` and run name. The pinned workflow's GitHub-generated run name
must contain the exact `refs/heads/<branch>` and SHA, removing the ambiguity
when a tag shares a branch name and commit. A tag push, pull-request run,
same-SHA run from another branch, or run of another workflow is rejected.
Before polling, the waiter reads
`.github/workflows/django-tests.yml` at that exact SHA and requires GitHub's Git
blob identity to equal the reviewed `PINNED_WORKFLOW_BLOB_SHA` constant.
Workflow and pin changes follow a mandatory two-step review. A workflow change
must land first with this pin unchanged, so candidate code cannot authorize
itself. A separate reviewed pull request may then update
`PINNED_WORKFLOW_BLOB_SHA` only after reviewers independently verify the landed
workflow blob and the exact expected job set. Never update the workflow and its
authorizing digest in the same change. The waiter continues to require exact
digest equality; the deliberate mismatch between those two steps is fail-closed,
not a defect.

Discovery polls only
`/repos/{owner}/{repo}/actions/runs/{run_id}/attempts/{attempt}` from the
outset. HTTP 404 is treated as a not-yet-visible state and retried only within
the shared deadline and request cap. The waiter never lists filtered workflow
runs, so a crowded first page or a run flood cannot displace the trusted pair.
Every returned response must match the pinned ID and attempt before its status
is considered. A prior successful attempt of the same run cannot satisfy a
newer pinned attempt.

### Credential and network boundary

The credential must be a short-lived, base-owned GitHub App user access token
(`ghu_…`). Preferred ingress is `GH_MATRIX_READ_TOKEN_FILE`, set to a regular
file that denies all group and other permissions (for example mode `0600` or
`0400`) and is readable only by the waiter. The waiter reads and strips that
file without placing the token value into `os.environ`. `GH_MATRIX_READ_TOKEN`
remains a fallback and the file wins when both variables are set. The
authenticated user must be the repository owner, and the token must expose
exactly one accessible app installation. The waiter exhausts installation
pagination before accepting it; any second installation, including one for an
unrelated private owner, is over-scope and is rejected. The sole installation
must belong to the repository owner and select only
`emersonfelipesp/netbox-proxbox` with exact repository `Actions: read`,
`Contents: read`, and the implicit `Metadata: read` permission. This token form
is deliberate: its authenticated-user installation response exposes the app's
permissions, allowing the waiter to reject an under- or over-scoped token
instead of treating public anonymous API access as proof of authorization.

Environment fallback has a narrower guarantee. Removing
`GH_MATRIX_READ_TOKEN` from `os.environ` cannot erase the process's original
environment block: same-runner processes with proc access may still read the
token from `/proc/<pid>/environ`, and Python startup hooks run before the waiter
can remove it. File ingress avoids those environment exposures because only the
file path enters the initial environment and `main()` verifies isolated mode
before reading the file. The executable shebang enables Python isolated mode;
an explicit caller must likewise invoke a reviewed interpreter with `python
-I`.

The waiter does not spawn or shell out to another process, disables ambient
proxies and redirects, and sends requests only to its fixed
`https://api.github.com` endpoint allowlist. The waiter cannot enforce
UID/PID-namespace, same-runner process, or core-dump isolation. Those remain
external-supervisor obligations.
Its authentication preflight verifies the authenticated owner, exactly one
accessible unsuspended app installation, exact read permissions, single exact
repository selection, and authenticated rate-limit headers. Missing,
malformed, invalid, suspended, under-scoped, over-scoped, or wrong-repository
credentials fail before candidate verification begins.

The secret-injection boundary—not candidate convention—is what protects the
credential. The future supervisor must keep the token file and either ingress
variable outside every candidate checkout, container, environment, hook,
subprocess, and log. Candidate code must never run in the waiter's process, and
the waiter must never run with a candidate-controlled Python path or startup
customization.

Connection attempts, response reads, JSON parsing, transient retries,
rate-limit waits, and workflow polling all consume one 45-minute monotonic
deadline. JSON responses have a one-MiB ceiling. A 403 is retried only when
GitHub supplies `Retry-After` or an exhausted primary-rate-limit header pair;
other 403 responses fail as invalid or under-scoped authentication. Each gate
has a hard 200-request cap. Four concurrent default gates therefore reserve at
most 800 requests plus a 200-request safety margin, below the authenticated
5,000-request hourly floor; authentication refuses to start below that shared
1,000-request remaining budget.

### Bootstrap order

1. Review the complete workflow change, compute its exact Git blob, and update
   the base-owned waiter pin and static contract to that reviewed identity. The
   static test must recompute the blob and require exact equality; never derive
   or relax the pin at runtime.
2. Build a base-pinned external supervisor that obtains branch/SHA provenance
   plus the expected GitHub run-ID/attempt pair and any optional not-before
   creation time from the trusted control plane, then invokes the waiter from
   reviewed base code. Prefer provisioning the GitHub App token through a
   waiter-only private file and keep it outside every candidate process.
3. Validate the supervisor and secret boundary independently. Until this is
   complete, public matrix results remain non-security evidence.
4. Only then enable a Gitea pre-merge or deployment consumer in a separate,
   reviewed change. The consumer may rely only on the supervisor's exact-run
   verdict, never directly on a candidate-controlled workflow success.

## Django Test Database

`django-tests.yml` relies on the hardcoded `matrix.netbox` allowlist for the
NetBox checkout ref. Do not replace that with event input or any other untrusted
value.

The optional PDM cell pins a
revision that already registers its own `PDMEndpointView`, proves that identity,
then proves the Proxbox detail override replaces and renders it.

Each row installs one artifact-hashed composed dependency lock containing the
exact NetBox lane plus the plugin runtime/test metadata. The PDM row uses a
distinct lock that also includes the checksum-bound companion metadata. Only
after that lock is installed are the local plugin source trees installed with
`--no-build-isolation --no-deps`. Their reviewed build backends are already in
the composed lock, so editable builds cannot start another resolver. A final
`uv pip check` makes unsatisfied or conflicting package metadata fail every row
without permitting a second resolver pass outside the reviewed PyPI first-index
and hash policy.

The job sets `DJANGO_SETTINGS_MODULE=netbox.settings` and
`NETBOX_CONFIGURATION=tests.netbox_test_configuration`, then runs pytest with
`--ds=netbox.settings --reuse-db --create-db`. `pytest-django` creates the test
database and applies the real NetBox/plugin migrations; the job deliberately
does not use `--no-migrations` because the sync-state TestCases exercise real
tables and migration reversals. `NETBOX_PROXBOX_REQUIRE_DJANGO=1` converts a
missing dependency, failed `django.setup()`, or broken DB harness into a hard
failure instead of a module-level skip.

Migration tests that rewind only the plugin graph must create shared NetBox
rows with the current model before rewinding, then reacquire those rows through
the historical registry. Newer NetBox releases can retain non-null physical
columns that an older historical model does not expose. Additive repair
migrations must not drop columns or fields owned by an earlier migration when
reversed. Published migrations remain immutable: the matrix exercises the
forward behavior of published migration `0085`, while its historical reverse
implementation remains covered by source and isolated behavior tests rather
than being rewritten for newer app-registry class identities.

Strict API query-count baselines remain version-specific when NetBox core adds
an unavoidable query. NetBox 4.6.6 uses the `*-netbox-4-6-6` baseline keys;
other certified releases keep the common model keys. A baseline split requires
the full affected lane and adjacent supported lanes to prove that it reflects a
core query-plan difference rather than masking a plugin regression.

The ordinary CI and both release candidate-validation jobs run the mocked suite
with `-p no:django`. This is deliberately per invocation: setting it globally
would disable the plugin needed by this real-NetBox job. Local disposable
services can set `NETBOX_TEST_DB_HOST`, `NETBOX_TEST_DB_PORT`,
`NETBOX_TEST_REDIS_HOST`, and `NETBOX_TEST_REDIS_PORT`; hosted CI retains the
stock service host and ports.

The pytest coverage collection uses both real-Django modules with an aggregate
report only for visibility. Two subsequent `coverage report --include=...`
commands apply `--fail-under=85` to each module independently. Never replace
them with a single aggregate threshold.

### Semantic MCP paired-SDK activation

The Proxbox descriptor is producer-side code, but operational MCP availability
requires one exact compatible `netbox-sdk` artifact. No released SDK currently
passes that contract. `tests/fixtures/netbox_sdk_bridge_activation.json`
therefore says `blocked`, contains no invented version or commit, and the mocked
suite asserts that no workflow presents
`tests/validate_paired_netbox_sdk_bridge.py` as active evidence.

Activation is a separate reviewed change after an exact SDK release exists. It
must explicitly provision that immutable artifact, record its exact released
version and full Git commit plus `netbox_sdk/plugin_bridge.py` origin, invoke the
paired script with all identity arguments, and require the lossless endpoint-ID
and bounded RFC 3339 vectors. Ambient `PYTHONPATH`, a mutable branch, or a
candidate-supplied version claim is not identity evidence. Until then, a public
workflow success proves only the Proxbox producer contract, not MCP consumer
compatibility.

The target Gitea release-request workflow subscribes to tag `push` only, not
manual dispatch or the overlapping `create` event. Gitea emits both tag events,
and accepting both would race duplicate immutable requests. It uploads exactly
the wheel, sdist, manifest, canonical request, supervisor completion statement,
and detached signature. The separately administered locked release-control
workflow verifies that signed completion before sealing and is the sole manual
publication entry point.
`tests/test_pytest_django_scope.py` pins the target trigger contract.

## Docker E2E Stack

`e2e-docker.yml` validates the real runtime integration. The plugin is installed
inside NetBox, while the backend is always a separate HTTP service.

```mermaid
flowchart LR
    GA[GitHub Actions runner]

    subgraph Stack[Docker network: proxbox-e2e]
        NB[NetBox container\nnetbox-proxbox installed]
        RQ[NetBox rqworker]
        API[proxbox-api container]
        PM[Proxmox mock container\nproxmox-sdk image]
        PG[(PostgreSQL)]
        RD[(Redis)]
    end

    GA --> NB
    GA --> API
    GA --> PM
    NB --> PG
    NB --> RD
    RQ --> PG
    RQ --> RD
    NB -->|plugin REST/SSE calls| API
    API -->|Proxmox reads| PM
    API -->|NetBox REST writes| NB
```

The reusable inputs select what is under test:

| Input | Values | Effect |
|---|---|---|
| `install_source` | `local`, `pypi`, `testpypi`, `container`, `both` | Selects how `netbox-proxbox` is installed inside the NetBox container. |
| `dependency_mode` | `dev`, `published`, `testpypi-package`, `pypi-package` | Selects how the separate `proxbox-api` container is built or installed. Package modes support only the Python runtime. |
| `proxbox_api_version` | Version string | Pins the backend package version for TestPyPI/PyPI package-index E2E modes. |
| `proxbox_api_runtime` | `python`, `pyo3-rust`, `both` | Selects the backend reconciliation runtime. `both` is the default and doubles the matrix. |
| `netbox_image` | Full image ref | Overrides the NetBox image; default matrix covers `v4.5.8` through `v4.5.10`, `v4.6.0` through `v4.6.6`, and official `v4.7.0` GA. |
| `proxmox_service` | `pve`, `pbs`, `pdm`, `all` | Selects the proxmox-sdk mock image suffix. `all` runs the full per-service matrix. |

The `pyo3-rust` runtime uses the `proxbox-api` `raw-pyo3-rust` Docker target in
development mode and `<version>-pyo3-rust` Docker tags in published-image mode.
Package-index modes cannot select it because proxbox-api packages do not ship
the Rust engine. The admission gate refuses that combination instead of using a
different runtime or artifact source.
Each Rust cell asserts `PROXBOX_RECONCILIATION_ENGINE=rust` and
`rust_available()` before running sync checks.

Rust cells are advisory. The workflow sets `continue-on-error` for every
`pyo3-rust` cell, so a PyO3/Rust runtime failure is reported but does not fail
the workflow. The release validation includes one advisory row that runs the
paired backend's published PyO3/Rust image (NetBox 4.7, PVE); it never gates
TestPyPI or PyPI publication. Release qualification is the Python package
validation.

### Proxmox Service Matrix

The mock container is split by service: `emersonfelipesp/proxmox-sdk:latest-pve`,
`latest-pbs`, and `latest-pdm`. The default `proxmox_service: all` expands all
three. `pve` runs the full sync flow; `pbs` and `pdm` run stack health and
plugin-internal contract checks while skipping PVE-specific object assertions.

## Release Validation

The release workflow intentionally never reuses a consumed package version.
Failures after package upload move forward to the next `.postN` or `rcN`.

```mermaid
sequenceDiagram
    participant Tag as Version tag
    participant WF as publish-testpypi.yml
    participant TP as TestPyPI
    participant PY as PyPI
    participant E2E as e2e-docker.yml
    participant NB as NetBox container
    participant API as proxbox-api container

    Tag->>WF: vX.Y.ZrcN
    WF->>TP: Upload netbox-proxbox
    WF->>E2E: TestPyPI plugin + stable PyPI proxbox-api package + runtime=python
    E2E->>NB: Install netbox-proxbox==X.Y.Z from TestPyPI
    E2E->>API: Validate the proxbox-api Python package runtime
    WF->>E2E: TestPyPI plugin + paired published pyo3-rust image
    E2E->>API: Exercise one NetBox 4.7 PVE PyO3/Rust row
    E2E-->>WF: Package and published-image checks complete

    Tag->>WF: published GitHub Release for vX.Y.Z or vX.Y.Z.postN
    WF->>PY: Upload netbox-proxbox
    WF->>E2E: install_source=pypi/local + dependency_mode=pypi-package + runtime=python
    E2E->>NB: Install netbox-proxbox from PyPI or current checkout
    E2E->>API: Validate the proxbox-api Python package runtime
    E2E-->>WF: Candidate/final package E2E passed
```

## Developer Checklist

- Keep package version metadata synchronized across `pyproject.toml`,
  `netbox_proxbox/__init__.py`, `uv.lock`, and the Git tag.
- Use stable PyPI `proxbox-api==0.0.36.post1` for TestPyPI `netbox-proxbox` E2E.
- Use PyPI `proxbox-api` for PyPI release-candidate and final E2E.
- Keep package-mode release callers on `proxbox_api_runtime: python`. Retain the
  narrow TestPyPI candidate row that uses `dependency_mode: published` and the
  paired `pyo3-rust` image.
- Do not add `twine --skip-existing`; consumed versions are immutable and must
  be fixed forward.
- When changing sync contracts shared with the backend, run the mocked tests,
  the workflow contract tests, and a Docker E2E run before release.

The release runtime pairing is netbox-proxbox 0.0.34.post3 with proxbox-api 0.0.36.post1. Release validation deploys and qualifies that backend before the plugin.

The `0.0.32` release pairs with proxbox-api `0.0.31`. Its prerequisite job resolves the
selected package, source, and immutable image inputs once before matrix
expansion, refuses substitutions and unsupported package/runtime combinations,
and stops readiness on terminal or unhealthy required services while preserving
existing startup deadlines.
