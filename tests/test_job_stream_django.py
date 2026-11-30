"""Real Django response-lifecycle coverage for the Proxbox job SSE stream."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tests.netbox_test_paths import netbox_source_roots


REPO_ROOT = Path(__file__).resolve().parents[1]
NETBOX_ROOTS = netbox_source_roots(REPO_ROOT)
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_REQUIRE_DJANGO = os.environ.get("NETBOX_PROXBOX_REQUIRE_DJANGO", "").lower() in (
    "1",
    "true",
    "yes",
)

try:
    import django
except ModuleNotFoundError:
    if _REQUIRE_DJANGO:
        raise
    pytest.skip(
        "Django/NetBox test dependencies are not installed in this environment.",
        allow_module_level=True,
    )

if not hasattr(django, "__path__"):
    pytest.skip(
        "The mocked suite does not provide a real Django package.",
        allow_module_level=True,
    )

for candidate_path in NETBOX_ROOTS:
    candidate_string = str(candidate_path)
    if candidate_path.exists() and candidate_string not in sys.path:
        sys.path.insert(0, candidate_string)

os.environ.setdefault("NETBOX_CONFIGURATION", "tests.netbox_test_configuration")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "netbox.settings")

try:
    django.setup()
except Exception as exc:  # pragma: no cover - external test harness availability
    if _REQUIRE_DJANGO:
        raise
    pytest.skip(
        f"NetBox test environment is not available: {exc}",
        allow_module_level=True,
    )

from uuid import uuid4  # noqa: E402

from django.contrib.auth import get_user_model  # noqa: E402
from django.contrib.auth.models import AnonymousUser  # noqa: E402
from django.contrib.contenttypes.models import ContentType  # noqa: E402
from django.core.signals import request_finished  # noqa: E402
from django.db import close_old_connections  # noqa: E402
from django.http import HttpRequest  # noqa: E402
from django.test import TestCase, override_settings  # noqa: E402
from django.urls import reverse  # noqa: E402
from users.models import ObjectPermission  # noqa: E402

from netbox_proxbox.views import job_stream as job_stream_module  # noqa: E402
from tests.django_support import make_api_token, make_user  # noqa: E402


@pytest.mark.django_db
def test_streaming_response_close_releases_job_observer_producer() -> None:
    """Django response.close() must close the generator Gunicorn iterates."""
    created_threads = []
    real_thread = job_stream_module.threading.Thread

    def recording_thread(*args, **kwargs):
        thread = real_thread(*args, **kwargs)
        created_threads.append(thread)
        return thread

    job = SimpleNamespace(
        pk=61,
        status="running",
        data={"proxbox_sync": {"params": {}}},
        save=lambda **kwargs: None,
        refresh_from_db=lambda: None,
        log_entries=[],
    )
    queryset = SimpleNamespace(first=lambda: job)
    restricted = SimpleNamespace(filter=lambda **kwargs: queryset)
    request = HttpRequest()
    request.user = AnonymousUser()

    with (
        patch.object(
            job_stream_module.JobModel.objects, "restrict", return_value=restricted
        ),
        patch.object(job_stream_module, "JOB_STREAM_HEARTBEAT_INTERVAL", 0.01),
        patch.object(job_stream_module.threading, "Thread", recording_thread),
    ):
        response = job_stream_module.JobStreamSSEView().get(request, job.pk)
        response_iterator = iter(response.streaming_content)

        assert b"event: step" in next(response_iterator)
        assert next(response_iterator) == b": keep-alive\n\n"
        response.close()

    assert response.closed
    assert len(created_threads) == 1
    created_threads[0].join(timeout=0.5)
    assert not created_threads[0].is_alive()


class JobStreamAccessControlTest(TestCase):
    """The job SSE stream must apply the same access rules as the job detail page."""

    @classmethod
    def setUpTestData(cls) -> None:
        cls.visible_job = job_stream_module.JobModel.objects.create(
            name="visible proxbox sync",
            job_id=uuid4(),
            status="completed",
            data={"proxbox_sync": {"params": {}}},
        )
        cls.hidden_job = job_stream_module.JobModel.objects.create(
            name="hidden proxbox sync",
            job_id=uuid4(),
            status="completed",
            data={"proxbox_sync": {"params": {}}},
        )
        user_model = get_user_model()
        cls.no_permission_user = user_model.objects.create_user(
            username="job-stream-no-permission"
        )
        cls.constrained_user = user_model.objects.create_user(
            username="job-stream-constrained"
        )
        permission = ObjectPermission.objects.create(
            name="Job stream constrained job view",
            actions=["view"],
            constraints={"name": "visible proxbox sync"},
        )
        permission.object_types.add(
            ContentType.objects.get_for_model(job_stream_module.JobModel)
        )
        permission.users.add(cls.constrained_user)
        cls.superuser = make_user("job-stream-superuser", is_superuser=True)

    @staticmethod
    def _stream_url(job) -> str:
        return reverse("plugins:netbox_proxbox:job_stream", kwargs={"pk": job.pk})

    @staticmethod
    def _close_inside_test_transaction(response) -> None:
        """Close like Django's test client, without dropping the test connection.

        ``response.close()`` sends ``request_finished``, whose
        ``close_old_connections`` receiver would close the connection that holds
        the TestCase transaction.
        """
        request_finished.disconnect(close_old_connections)
        try:
            response.close()
        finally:
            request_finished.connect(close_old_connections)

    def _get(self, job, **headers):
        response = self.client.get(self._stream_url(job), **headers)
        self.addCleanup(self._close_inside_test_transaction, response)
        return response

    @override_settings(LOGIN_REQUIRED=True)
    def test_anonymous_request_is_sent_to_login_when_login_required(self) -> None:
        response = self._get(self.visible_job)

        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(response.get("Content-Type"), "text/event-stream")

    @override_settings(LOGIN_REQUIRED=False, EXEMPT_VIEW_PERMISSIONS=[])
    def test_anonymous_request_without_exempt_job_view_gets_404(self) -> None:
        response = self._get(self.visible_job)

        self.assertEqual(response.status_code, 404)

    @override_settings(LOGIN_REQUIRED=True)
    def test_user_without_job_view_permission_gets_404(self) -> None:
        self.client.force_login(self.no_permission_user)

        response = self._get(self.visible_job)

        self.assertEqual(response.status_code, 404)

    @override_settings(LOGIN_REQUIRED=True)
    def test_object_permission_constraints_limit_streamable_jobs(self) -> None:
        self.client.force_login(self.constrained_user)

        allowed = self._get(self.visible_job)
        denied = self._get(self.hidden_job)

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed["Content-Type"], "text/event-stream")
        self.assertEqual(denied.status_code, 404)

    @override_settings(LOGIN_REQUIRED=True)
    def test_superuser_receives_event_stream(self) -> None:
        self.client.force_login(self.superuser)

        response = self._get(self.visible_job)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.streaming)

    def _assert_token_streams_only_permitted_jobs(self) -> None:
        _token, headers = make_api_token(self.constrained_user)

        allowed = self._get(self.visible_job, **headers)
        denied = self._get(self.hidden_job, **headers)

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed["Content-Type"], "text/event-stream")
        self.assertEqual(denied.status_code, 404)

    @override_settings(LOGIN_REQUIRED=True)
    def test_api_token_streams_permitted_jobs_when_login_required(self) -> None:
        self._assert_token_streams_only_permitted_jobs()

    @override_settings(LOGIN_REQUIRED=False, EXEMPT_VIEW_PERMISSIONS=[])
    def test_api_token_streams_permitted_jobs_without_login_required(self) -> None:
        self._assert_token_streams_only_permitted_jobs()

    @override_settings(LOGIN_REQUIRED=True)
    def test_invalid_api_token_is_refused(self) -> None:
        _token, headers = make_api_token(self.superuser)
        headers["HTTP_AUTHORIZATION"] = headers["HTTP_AUTHORIZATION"] + "tampered"

        response = self._get(self.visible_job, **headers)

        self.assertEqual(response.status_code, 403)
