"""Contract: pytest-django is disabled for the mocked suite ONLY.

Two pytest jobs run in CI and they need opposite things from pytest-django:

* ``.github/workflows/ci.yml`` runs the **mocked** suite against the
  Django/NetBox stubs in ``tests/conftest.py``. Those stubs register ``django``
  as a plain **module**, not a package, so pytest-django's
  ``pytest_collection_modifyitems`` hook — which unconditionally runs
  ``from django.test import TestCase, TransactionTestCase`` — raises
  ``ModuleNotFoundError: No module named 'django.test'; 'django' is not a
  package`` and aborts the whole run with an INTERNALERROR. That job therefore
  passes ``-p no:django``.

* ``.github/workflows/django-tests.yml`` runs the NetBox-backed subset against a
  **real** Django and genuinely needs pytest-django — it passes ``--ds``,
  ``--reuse-db`` and ``--create-db``.

So the disable must stay **per-invocation**. Putting ``-p no:django`` in
``[tool.pytest.ini_options] addopts`` disables the plugin for *both* jobs and
makes those flags "unrecognized arguments" in the NetBox-backed job. This module
pins that split so the fix cannot be "simplified" back into a global option.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
import pathlib
import re
import tomllib

import pytest

from tests.django_database_names import (
    POSTGRES_IDENTIFIER_LIMIT,
    disposable_database_name,
    make_run_nonce,
    parse_disposable_database_name,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
PYPROJECT = REPO_ROOT / "pyproject.toml"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
DJANGO_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "django-tests.yml"
PRE_COMMIT_CONFIG = REPO_ROOT / ".pre-commit-config.yaml"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish-testpypi.yml"
NIGHTLY_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "nightly-contracts.yml"
GITEA_PUBLISH_WORKFLOW = REPO_ROOT / ".gitea" / "workflows" / "publish-gitea.yml"
TRACEABILITY_DOC = REPO_ROOT / "docs" / "developer" / "endpoint-autoconfiguration.md"
CI_WORKFLOW_DOC = REPO_ROOT / "docs" / "developer" / "ci-e2e-workflows.md"
MKDOCS = REPO_ROOT / "mkdocs.yml"
NETBOX_TEST_CONFIG = REPO_ROOT / "tests" / "netbox_test_configuration.py"
PRIVATE_OPENBAO_DJANGO_SUITES = frozenset(
    {
        "test_openbao_assignments_django.py",
        "test_openbao_cloudinit_django.py",
        "test_openbao_node_assignments_django.py",
        "test_openbao_setup_django.py",
        "test_openbao_single_secret_django.py",
        "test_ssh_service_chain_openbao_django.py",
    }
)


def test_disposable_database_names_differ_between_harness_instances():
    """Concurrent harnesses must never target each other's PostgreSQL databases."""

    first_nonce = make_run_nonce()
    second_nonce = make_run_nonce()
    first_name = disposable_database_name("test", "same-test", run_nonce=first_nonce)
    second_name = disposable_database_name("test", "same-test", run_nonce=second_nonce)

    assert first_nonce != second_nonce
    assert first_name != second_name
    assert len(first_name) <= POSTGRES_IDENTIFIER_LIMIT
    assert len(second_name) <= POSTGRES_IDENTIFIER_LIMIT


def test_disposable_database_names_bind_the_xdist_worker():
    """Workers remain isolated even if their PID and random token are identical."""

    first_nonce = make_run_nonce(
        process_id=1234,
        worker_id="gw0",
        random_token="fixed-token",
    )
    second_nonce = make_run_nonce(
        process_id=1234,
        worker_id="gw1",
        random_token="fixed-token",
    )

    assert first_nonce != second_nonce


def test_disposable_database_name_encodes_utc_start_and_owner_pid():
    """A dead run remains attributable after its Python process disappears."""

    started_at = datetime(2026, 9, 15, 12, 34, 56, tzinfo=UTC)
    run_nonce = make_run_nonce(
        process_id=1234,
        worker_id="gw0",
        random_token="fixed-token",
        started_at=started_at,
    )
    database_name = disposable_database_name(
        "foundation",
        "floor-0064",
        run_nonce=run_nonce,
    )
    parsed = parse_disposable_database_name(database_name)

    assert parsed is not None
    assert parsed.run_nonce == run_nonce
    assert parsed.process_id == 1234
    assert parsed.started_minute == started_at.replace(second=0)
    assert parsed.role == "foundation"
    assert len(database_name) <= POSTGRES_IDENTIFIER_LIMIT


def test_mocked_suite_disables_pytest_django():
    """ci.yml's mocked run must pass -p no:django, or collection aborts."""
    workflow = CI_WORKFLOW.read_text()
    run_lines = [
        line for line in workflow.splitlines() if re.search(r"\bpytest\b", line)
    ]

    assert run_lines, "expected a pytest invocation in ci.yml"
    assert any("-p no:django" in line for line in run_lines), (
        "ci.yml must run the mocked suite with `-p no:django`; without it "
        "pytest-django's collection hook imports django.test against the "
        "conftest stub and aborts with an INTERNALERROR before any test runs"
    )


def test_ci_static_toolchain_is_pinned_and_markdown_is_not_python_formatted():
    """Hosted lint results must not change under an unreviewed tool release."""

    workflow = CI_WORKFLOW.read_text()
    configuration = tomllib.loads(PYPROJECT.read_text())

    assert 'pip install "ruff==0.15.10" "bandit==1.9.4"' in workflow
    assert configuration["tool"]["ruff"]["format"]["exclude"] == ["*.md"]


def test_pre_commit_mocked_suite_disables_pytest_django():
    """The local all-files gate must follow the mocked-suite invocation contract."""
    configuration = PRE_COMMIT_CONFIG.read_text()
    pytest_hook = configuration.split("- id: pytest", 1)[1]

    assert 'args: ["-p", "no:django", "tests/"]' in pytest_hook, (
        "the pre-commit pytest hook must disable pytest-django per invocation; "
        "otherwise collection imports django.test against the conftest stub"
    )


def test_release_mocked_suites_disable_pytest_django():
    """Every release-time full mocked run needs the same collection guard."""
    workflow = RELEASE_WORKFLOW.read_text()
    run_lines = [line for line in workflow.splitlines() if "uv run pytest" in line]

    assert len(run_lines) == 2, (
        "expected TestPyPI and PyPI candidate full-suite pytest invocations"
    )
    assert all("-p no:django" in line for line in run_lines), (
        "publish-testpypi.yml must disable pytest-django for every mocked "
        "full-suite run, or its release validation aborts during collection"
    )


def test_nightly_mocked_suites_disable_pytest_django():
    """Every nightly mocked run needs the same collection guard."""
    workflow = NIGHTLY_WORKFLOW.read_text()
    run_lines = [line for line in workflow.splitlines() if "pytest" in line]

    assert len(run_lines) == 2, "expected two nightly mocked pytest invocations"
    assert all("-p no:django" in line for line in run_lines)


def test_gitea_package_publish_requires_manual_main_dispatch():
    """A tag cannot invoke the credential-bearing package publisher."""
    workflow = GITEA_PUBLISH_WORKFLOW.read_text()
    trigger_block = workflow.split("jobs:", 1)[0]

    assert "workflow_dispatch:" in trigger_block
    assert "push:" not in trigger_block
    assert "create:" not in trigger_block
    assert "github.repository == 'emersonfelipesp/netbox-proxbox'" in workflow
    assert "github.ref == 'refs/heads/main'" in workflow


def test_real_django_workflow_enforces_autoconfiguration_branch_coverage():
    """Each real-Django production module must pass its own coverage gate."""
    workflow = DJANGO_WORKFLOW.read_text()

    assert "--cov=netbox_proxbox.services.endpoint_autoconfiguration" in workflow
    assert "--cov=netbox_proxbox.api.serializers.resource_views" in workflow
    assert "--cov-branch" in workflow
    assert "--cov-fail-under=0" in workflow
    assert workflow.count("--fail-under=85") == 2
    assert (
        "--include='netbox_proxbox/services/endpoint_autoconfiguration.py'" in workflow
    )
    assert "--include='netbox_proxbox/api/serializers/resource_views.py'" in workflow


def test_reviewed_workflow_matches_the_waiter_pin():
    """The approved public matrix must remain byte-bound to its verifier."""
    waiter = (REPO_ROOT / "scripts" / "wait_for_github_django_matrix.py").read_text()
    reviewed_workflow_blob = "2fb6dee62a3c51846ff3c843786a6b3ad8a95759"

    assert f'PINNED_WORKFLOW_BLOB_SHA = "{reviewed_workflow_blob}"' in waiter
    payload = DJANGO_WORKFLOW.read_bytes()
    actual_blob = hashlib.sha1(
        f"blob {len(payload)}\0".encode() + payload,
        usedforsecurity=False,
    ).hexdigest()
    assert actual_blob == reviewed_workflow_blob


def test_workflow_pin_updates_require_two_separate_reviews():
    """Workflow edits must land before a separate reviewed pin update."""
    documentation = " ".join(CI_WORKFLOW_DOC.read_text().split())
    waiter = (REPO_ROOT / "scripts" / "wait_for_github_django_matrix.py").read_text()

    assert "A workflow change must land first with this pin unchanged" in documentation
    assert "A separate reviewed pull request may then update" in documentation
    assert (
        "Never update the workflow and its authorizing digest in the same change"
        in documentation
    )
    assert "The waiter continues to require exact digest equality" in documentation
    assert "Workflow edits must land first" in waiter
    assert "only in a separate reviewed" in waiter
    assert "exact expected job set" in waiter


def test_real_django_workflow_runs_pdm_object_permission_regression():
    """The PDM queryset restriction needs a PDM-enabled real-Django gate."""
    workflow = DJANGO_WORKFLOW.read_text()

    assert "tests/test_pdm_endpoint_permissions_django.py" in workflow
    assert "all_companions: true" in workflow
    assert "pdm_ref: c96b425b69677107635749860e240576e91041ee" in workflow
    assert "NETBOX_PROXBOX_TEST_ALL_COMPANIONS: " in workflow


def test_real_django_workflow_runs_sync_state_endpoint_backfill_regression():
    """The ORM corroboration test must be explicit in the real-Django command."""
    workflow = DJANGO_WORKFLOW.read_text()

    assert "tests/test_sync_state_endpoint_backfill_django.py" in workflow


def test_real_django_workflow_runs_api_netbox_integration():
    """The API integration suite must execute against real NetBox models."""
    workflow = DJANGO_WORKFLOW.read_text()

    assert "tests/test_api_netbox_integration.py" in workflow, (
        "django-tests.yml must select test_api_netbox_integration.py; the mocked "
        "suite cannot prove its NetBox serializer and model integration"
    )


def test_endpoint_autoconfiguration_traceability_is_published():
    """The security state machine and evidence must stay in the docs surface."""
    document = TRACEABILITY_DOC.read_text()

    for heading in (
        "## Trust Boundary",
        "## Credential State Machine",
        "## Operator Outcomes",
        "## Requirements-to-Tests Matrix",
        "## Coverage Gates",
    ):
        assert heading in document
    assert "test_ui_endpoint_is_the_exact_discovery_allowlist" in document
    assert "test_websocket_redirect_never_receives_the_backend_key" in document
    assert "developer/endpoint-autoconfiguration.md" in MKDOCS.read_text()


def test_local_django_harness_accepts_isolated_service_hosts():
    """Parallel/local runs must not be forced through localhost's IPv6 result."""
    configuration = NETBOX_TEST_CONFIG.read_text()

    assert 'os.environ.get("NETBOX_TEST_DB_HOST")' in configuration
    assert 'os.environ.get("NETBOX_TEST_REDIS_HOST")' in configuration


def test_disable_is_not_global():
    """The flag must not live in addopts — it would break the NetBox-backed job."""
    pyproject = PYPROJECT.read_text()
    ini_options = re.search(
        r"\[tool\.pytest\.ini_options\](.*?)(?=\n\[|\Z)", pyproject, re.S
    )

    assert ini_options, "expected [tool.pytest.ini_options] in pyproject.toml"
    # Strip comments — the section documents *why* the flag is not set here.
    settings = "\n".join(
        line
        for line in ini_options.group(1).splitlines()
        if not line.lstrip().startswith("#")
    )
    assert "no:django" not in settings, (
        "`-p no:django` must not be a global addopts entry: django-tests.yml "
        "runs against a real Django and passes --ds/--reuse-db/--create-db, "
        "which become unrecognized arguments once the plugin is disabled"
    )


@pytest.mark.parametrize("flag", ["--ds=netbox.settings", "--reuse-db", "--create-db"])
def test_netbox_backed_job_still_relies_on_pytest_django(flag):
    """Pin the flags that prove django-tests.yml needs the plugin enabled."""
    if not DJANGO_WORKFLOW.exists():  # pragma: no cover - workflow always present
        pytest.skip("django-tests.yml not present")

    workflow = DJANGO_WORKFLOW.read_text()
    assert flag in workflow, (
        f"django-tests.yml is expected to pass {flag}; if that changed, revisit "
        "whether pytest-django must stay enabled for that job"
    )
    assert "-p no:django" not in workflow, (
        "django-tests.yml must NOT disable pytest-django — it runs against a "
        "real Django and depends on the plugin's flags and fixtures"
    )


def test_every_django_suite_has_a_public_or_private_gate():
    """Every ``*_django.py`` file must have an explicit execution gate.

    These modules ``pytest.skip`` at import when Django is absent, which is
    exactly what the mocked suite provides -- so a matrix test that is not
    listed in ``django-tests.yml`` is silently inert everywhere, and the
    property it claims to guard is ungated while its file sits in the tree
    looking like coverage. That happened to the job-filter parity suite on the
    change that introduced it.
    """
    if not DJANGO_WORKFLOW.exists():
        pytest.fail("django-tests.yml is missing; the matrix cannot be verified")
    workflow = DJANGO_WORKFLOW.read_text()

    suites = sorted(p.name for p in (REPO_ROOT / "tests").glob("test_*_django.py"))
    assert suites, "no *_django.py suites found -- has the naming convention changed?"

    private = {name for name in suites if f"tests/{name}" not in workflow}
    assert private == PRIVATE_OPENBAO_DJANGO_SUITES
