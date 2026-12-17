# NetBox source-test dependency locks

The Django compatibility matrix checks out immutable NetBox commits and then
installs the matching lock in this directory. Each `.in` file starts from the
`requirements.txt` in the commit named by its matrix row and applies the
minimum reviewed security overrides needed for that supported lane. The
row `.txt` file is a Python 3.14/Linux x86_64 resolution with artifact hashes.
Every row also resolves `netbox-proxbox-test-py314.in`, which mirrors the
plugin runtime and test metadata. The PDM row additionally resolves the pinned
companion metadata in `netbox-pdm-3408441672bf-py314.in` and uses its distinct
composed lock.

The workflow independently verifies the checked-out commit, release metadata,
upstream `requirements.txt` checksum, reviewed `.in` checksum, and generated
lock checksum before enforcing the lock with `--require-hashes` and an explicit
PyPI first-index policy. The workflow then installs the checksum-bound local
source trees with `--no-build-isolation --no-deps` and runs `uv pip check`.
Their build backends are included in the composed lock, so dependency resolution
therefore occurs only in the reviewed composed lock, while final package
metadata consistency is mandatory. This separation preserves source
provenance without keeping known-vulnerable versions in an installable
requirements manifest.

The NetBox 4.7 OpenBao assignment cell additionally resolves
`netbox-openbao-58677ef-py314.in`, checks out the exact netbox-openbao and
netbox-rpc commits named there, verifies both source identities and pyproject
digests, and installs them with `--no-deps`. Its distinct lock is
`v4.7.0-openbao-58677ef-py314-linux-x86_64.txt`.

The security-floor regression test currently enforces these minimum versions
in every affected matrix input and lock:

| Package | Minimum safe version |
| --- | --- |
| Django | `5.2.17` on NetBox 4.5; `6.0.8` on NetBox 4.6; `6.1.1` on NetBox 4.7 |
| djangorestframework | `3.18.2` |
| mkdocs-material | `9.7.7` |
| oauthlib | `4.0.1` |
| Pillow | `13.0.0` |
| PyJWT | `2.15.0` |
| social-auth-core | `6.2.0` |
| strawberry-graphql | `0.327.2` |
| tablib | `3.10.0` |
| urllib3 | `2.8.0` |

Some advisory-covered packages are not declared by any NetBox matrix input
(`v*.in`), so the input floors above cannot govern them. The regression test also
requires every generated lock that pins one of these packages to pin it at or
above its floor, and requires the listed locks to pin it at all:

| Package | Minimum safe version | Locks that must pin it |
| --- | --- | --- |
| certifi | `2026.10.19` | every matrix lock and `uv.lock` |
| aiohttp | `3.14.4` | PDM, all-companions, and `uv.lock` |
| multidict | `6.9.1` | PDM, all-companions, and `uv.lock` |
| dnspython | `2.9.2` | every matrix lock and `uv.lock` |
| opentelemetry-api | `1.45.2` | every matrix lock and `uv.lock` |
| setuptools | `84.1.0` | PDM, all-companions, OpenBao, and `uv.lock` |
| filelock | `4.2.1` | `uv.lock` |

Pillow GHSA-654x-cwwv-5j9c (11.2.1 through 13.0.0, Arrow export with
`PILLOW_ALIGNMENT` greater than 1) has no patched release yet, so no floor can
clear it. The matrix does not use Arrow export or set `PILLOW_ALIGNMENT`. Raise
the Pillow floor when a fixed release is published.

When a security floor moves, regenerate each lock with
`--upgrade-package <package>` for the affected packages only. The existing lock
is the resolver preference, so unrelated pins do not move.

The PyJWT floor also requires a coherent authentication dependency chain in
the affected inputs: `oauthlib==4.0.1`, `social-auth-core==6.2.0`,
`social-auth-app-django==7.1.0`, `requests==2.34.2`, and `urllib3==2.8.0`.
`social-auth-app-django` 6.x requires `social-auth-core<6`, so the patched
`social-auth-core` 6.2.0 (GHSA-h2r5-x5m7-3935) requires the 7.1.0 adapter,
which accepts `social-auth-core>=6.1,<7`. Upstream NetBox still pins the
vulnerable 5.x line, so these are reviewed matrix overrides.
Regression tests require every direct `.in` declaration—not only the packages
with a published security floor—to exist in the adjacent lock and accept its
stable exact version. Direct URLs and environment markers are forbidden in
these fixed Python 3.14/Linux x86_64 inputs so every declaration is resolved
through the reviewed first-index policy and applies to the tested lane. Every
non-comment top-level install line in each generated `.txt` lock must be an
exact `name==version` index pin. Direct URLs, VCS or local-path installs, and
index or find-links directives are rejected so the generated lock cannot
silently bypass that provenance policy.

Refresh a lock when its NetBox source commit changes or a security floor is
raised. Start by copying the matching upstream `requirements.txt` into the
`.in` file, reapply every floor enforced by
`tests/test_dependency_security_floors.py`, then run the repository-pinned uv
version:

```shell
uv pip compile ci/netbox-requirements/<tag>-py314-linux-x86_64.in \
  ci/netbox-requirements/netbox-proxbox-test-py314.in \
  --generate-hashes \
  --python-version 3.14.3 \
  --python-platform x86_64-unknown-linux-gnu \
  --default-index https://pypi.org/simple \
  --index-strategy first-index \
  --output-file ci/netbox-requirements/<tag>-py314-linux-x86_64.txt
```

For the PDM row, add
`ci/netbox-requirements/netbox-pdm-3408441672bf-py314.in` and write the
distinct `v4.6.6-pdm-3408441672bf-py314-linux-x86_64.txt` output. Runtime,
test, and build-system requirements belong in the reviewed inputs. When project
or companion metadata changes, update its reviewed input and checksum before
regenerating; never let the editable install perform a second, unhashed
resolution.

Review the upstream-to-input overrides, the generated lock diff, and every
transitive change required to make the safe resolution coherent. Update the
input and lock checksums in `.github/workflows/django-tests.yml` and
`tests/test_version.py` together. The lock is CI evidence for the source
matrix, not a runtime dependency declaration for the published plugin package.

## Native mock dependency composition

The shared plugin test input includes `fastapi[standard]>=0.143.0` and Uvicorn
for the actual native mock tests. Resolve all eight current matrix profiles
with that shared input. Preserve the distinct PDM, all-companion, and OpenBao
inputs and their exact source identities. The current hash locks and workflow
checksums must be regenerated and reviewed together before executing this
changed source. This requirement does not permit copying older complete locks
or changing unrelated security pins.

The historical directory retains the Python 3.13 inputs and hash locks for
provenance. Only the Python 3.14 locks in this directory are active.
