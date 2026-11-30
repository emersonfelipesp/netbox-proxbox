"""Tests for the live job SSE stream used by the Proxbox job detail page."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def job_stream_module(monkeypatch):
    """Load the job stream view with lightweight Django/NetBox stubs."""
    repo_root = Path(__file__).resolve().parents[1]

    django_module = types.ModuleType("django")
    django_http = types.ModuleType("django.http")

    class Http404(Exception):
        pass

    class HttpRequest:
        pass

    class StreamingHttpResponse:
        def __init__(
            self,
            streaming_content=None,
            status: int = 200,
            content_type=None,
            headers=None,
        ):
            self.streaming_content = streaming_content
            self.status_code = status
            self.content_type = content_type
            self.headers = headers or {}

    class View:
        pass

    class HttpResponse:
        def __init__(self, content=b"", status: int = 200):
            self.content = content
            self.status_code = status

    class HttpResponseForbidden(HttpResponse):
        def __init__(self, content=b""):
            super().__init__(content, status=403)

    django_http.Http404 = Http404
    django_http.HttpResponse = HttpResponse
    django_http.HttpResponseForbidden = HttpResponseForbidden
    django_http.HttpRequest = HttpRequest
    django_http.StreamingHttpResponse = StreamingHttpResponse
    django_views = types.ModuleType("django.views")
    django_views.View = View
    django_views_decorators = types.ModuleType("django.views.decorators")
    django_views_decorators_csrf = types.ModuleType("django.views.decorators.csrf")
    django_views_decorators_csrf.csrf_exempt = lambda func: func
    django_utils = types.ModuleType("django.utils")
    django_utils_decorators = types.ModuleType("django.utils.decorators")
    django_utils_decorators.method_decorator = lambda decorator, name=None: (
        lambda obj: obj
    )
    django_db = types.ModuleType("django.db")
    django_db.close_old_connections = lambda: None

    netbox_module = types.ModuleType("netbox")
    netbox_jobs = types.ModuleType("netbox.jobs")

    class _EmptyJobQuerySet:
        def restrict(self, user, action="view"):
            return self

        def filter(self, **kwargs):
            return SimpleNamespace(first=lambda: None)

    class Job:
        objects = _EmptyJobQuerySet()

    netbox_jobs.Job = Job
    netbox_module.jobs = netbox_jobs

    utilities_module = types.ModuleType("utilities")
    utilities_views = types.ModuleType("utilities.views")

    class ConditionalLoginRequiredMixin:
        def dispatch(self, request, *args, **kwargs):
            return ("dispatched", request.user)

    netbox_api = types.ModuleType("netbox.api")
    netbox_api_authentication = types.ModuleType("netbox.api.authentication")

    class AuthenticationFailed(Exception):
        pass

    class TokenAuthentication:
        result = None
        calls = []

        def authenticate(self, request):
            TokenAuthentication.calls.append(request)
            if isinstance(TokenAuthentication.result, Exception):
                raise TokenAuthentication.result
            return TokenAuthentication.result

    netbox_api_authentication.TokenAuthentication = TokenAuthentication
    netbox_api.authentication = netbox_api_authentication
    rest_framework = types.ModuleType("rest_framework")
    rest_framework_exceptions = types.ModuleType("rest_framework.exceptions")
    rest_framework_exceptions.AuthenticationFailed = AuthenticationFailed

    utilities_views.ConditionalLoginRequiredMixin = ConditionalLoginRequiredMixin
    utilities_module.views = utilities_views

    core_module = types.ModuleType("core")
    core_choices = types.ModuleType("core.choices")

    class JobStatusChoices:
        STATUS_PENDING = "pending"
        STATUS_SCHEDULED = "scheduled"
        STATUS_RUNNING = "running"
        STATUS_COMPLETED = "completed"
        STATUS_ERRORED = "errored"
        STATUS_FAILED = "failed"
        ENQUEUED_STATE_CHOICES = (STATUS_PENDING, STATUS_SCHEDULED, STATUS_RUNNING)
        TERMINAL_STATE_CHOICES = (STATUS_COMPLETED, STATUS_ERRORED, STATUS_FAILED)

    core_choices.JobStatusChoices = JobStatusChoices
    core_module.choices = core_choices

    nbp_root = types.ModuleType("netbox_proxbox")
    nbp_root.__path__ = [str(repo_root / "netbox_proxbox")]
    nbp_views = types.ModuleType("netbox_proxbox.views")
    nbp_views.__path__ = [str(repo_root / "netbox_proxbox" / "views")]
    nbp_jobs = types.ModuleType("netbox_proxbox.jobs")
    nbp_jobs.SyncTypeChoices = SimpleNamespace(
        ALL="all",
        BACKUP_ROUTINES="backup-routines",
        REPLICATIONS="replications",
        TASK_HISTORY="task-history",
        DEVICES="devices",
        STORAGE="storage",
        VIRTUAL_MACHINES="virtual-machines",
        VIRTUAL_MACHINES_DISKS="vm-disks",
        VIRTUAL_MACHINES_BACKUPS="vm-backups",
        VIRTUAL_MACHINES_SNAPSHOTS="vm-snapshots",
        NETWORK_INTERFACES="network-interfaces",
        VM_INTERFACES="vm-interfaces",
        IP_ADDRESSES="ip-addresses",
    )

    def is_proxbox_sync_job(job):
        data = getattr(job, "data", None)
        if isinstance(data, dict) and "proxbox_sync" in data:
            return True
        queue_name = getattr(job, "queue_name", None) or ""
        if queue_name == "netbox-proxbox":
            return True
        name = str(getattr(job, "name", None) or "").strip()
        return name == "Proxbox Sync" and queue_name in {
            "",
            "default",
            "netbox-proxbox",
        }

    nbp_jobs.is_proxbox_sync_job = is_proxbox_sync_job
    nbp_jobs.proxbox_sync_params_from_job = lambda job: {
        "sync_types": ["devices"],
        "proxmox_endpoint_ids": [],
        "netbox_endpoint_ids": [],
        "netbox_vm_ids": [],
        "batch_object_type": None,
        "batch_object_ids": [],
    }
    nbp_jobs.expanded_sync_stages = lambda types: ["devices"]
    nbp_jobs.normalize_sync_types = lambda selected: selected
    nbp_jobs._sync_stream_path = lambda sync_type: f"dcim/{sync_type}/create/stream"
    nbp_jobs._VM_SCOPED_PATH_TEMPLATES = {}
    nbp_jobs._use_guest_agent_interface_name_setting = lambda: True
    nbp_jobs._proxbox_fetch_max_concurrency_setting = lambda: 8
    nbp_jobs._ignore_ipv6_link_local_addresses_setting = lambda: True
    nbp_jobs._primary_ip_preference_setting = lambda: "ipv4"
    nbp_services = types.ModuleType("netbox_proxbox.services")
    nbp_services.__path__ = [str(repo_root / "netbox_proxbox" / "services")]
    nbp_services.run_sync_stream = lambda *args, **kwargs: (
        {"stream": True, "response": {"ok": True, "message": "done"}},
        200,
    )

    monkeypatch.setitem(sys.modules, "django", django_module)
    monkeypatch.setitem(sys.modules, "django.http", django_http)
    monkeypatch.setitem(sys.modules, "django.views", django_views)
    monkeypatch.setitem(sys.modules, "django.views.decorators", django_views_decorators)
    monkeypatch.setitem(
        sys.modules, "django.views.decorators.csrf", django_views_decorators_csrf
    )
    monkeypatch.setitem(sys.modules, "django.utils", django_utils)
    monkeypatch.setitem(sys.modules, "django.utils.decorators", django_utils_decorators)
    monkeypatch.setitem(sys.modules, "django.db", django_db)
    monkeypatch.setitem(sys.modules, "netbox", netbox_module)
    monkeypatch.setitem(sys.modules, "netbox.jobs", netbox_jobs)
    monkeypatch.setitem(sys.modules, "netbox.api", netbox_api)
    monkeypatch.setitem(
        sys.modules, "netbox.api.authentication", netbox_api_authentication
    )
    monkeypatch.setitem(sys.modules, "rest_framework", rest_framework)
    monkeypatch.setitem(
        sys.modules, "rest_framework.exceptions", rest_framework_exceptions
    )
    monkeypatch.setitem(sys.modules, "utilities", utilities_module)
    monkeypatch.setitem(sys.modules, "utilities.views", utilities_views)
    monkeypatch.setitem(sys.modules, "core", core_module)
    monkeypatch.setitem(sys.modules, "core.choices", core_choices)
    monkeypatch.setitem(sys.modules, "netbox_proxbox", nbp_root)
    monkeypatch.setitem(sys.modules, "netbox_proxbox.views", nbp_views)
    monkeypatch.setitem(sys.modules, "netbox_proxbox.jobs", nbp_jobs)
    monkeypatch.setitem(sys.modules, "netbox_proxbox.services", nbp_services)

    sys.modules.pop("netbox_proxbox.views.job_stream", None)
    spec = importlib.util.spec_from_file_location(
        "netbox_proxbox.views.job_stream",
        repo_root / "netbox_proxbox" / "views" / "job_stream.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["netbox_proxbox.views.job_stream"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "job_data",
    [
        None,
        "",
        "not-json",
        "null",
        "[]",
        "1",
        [],
        1,
        {"proxbox_sync": None},
        {"proxbox_sync": []},
    ],
)
def test_sync_ownership_helpers_normalize_non_mapping_job_data(
    job_stream_module, job_data
):
    """Ownership helpers must treat every non-object data shape as empty."""
    saved_fields = []
    job = SimpleNamespace(
        data=job_data,
        save=lambda **kwargs: saved_fields.append(kwargs),
    )

    assert job_stream_module._get_sync_ownership(job) is None
    job_stream_module._release_sync_ownership(job, "rq_job")
    assert saved_fields == []

    assert job_stream_module._claim_sync_ownership(job, "observer") is True
    assert job.data["proxbox_sync"]["sync_owner"] == "observer"
    assert saved_fields == [{"update_fields": ["data"]}]


def test_job_stream_survives_initial_null_data_and_reports_later_success(
    job_stream_module,
):
    """A fresh job may expose null data before its persisted metadata appears."""
    refresh_state = {"calls": 0}

    def refresh() -> None:
        refresh_state["calls"] += 1
        if refresh_state["calls"] == 2:
            job.data = {"proxbox_sync": {"sync_owner": "rq_job"}}
        if refresh_state["calls"] == 3:
            job.status = "completed"

    job = SimpleNamespace(
        pk=62,
        name="Custom operator sync",
        queue_name="other",
        status="running",
        data=None,
        save=lambda **kwargs: None,
        refresh_from_db=refresh,
        log_entries=[],
    )

    chunks = list(job_stream_module.JobStreamSSEView()._stream_job_events(job))

    assert refresh_state["calls"] == 3
    assert not any("event: error" in chunk for chunk in chunks)
    assert any(
        "event: complete" in chunk
        and '"ok": true' in chunk
        and "Job finished with status completed" in chunk
        for chunk in chunks
    )


def test_observable_job_classification_grace_is_bounded(job_stream_module, monkeypatch):
    """An unrelated enqueued job must not hold a stream beyond the grace budget."""
    monotonic_values = iter([0.0, 1.0])
    monkeypatch.setattr(
        job_stream_module.time, "monotonic", lambda: next(monotonic_values)
    )
    refresh_state = {"calls": 0}
    job = SimpleNamespace(
        status="running",
        data=None,
        refresh_from_db=lambda: refresh_state.__setitem__(
            "calls", refresh_state["calls"] + 1
        ),
    )

    assert job_stream_module._wait_for_observable_job(
        job, lambda candidate: False, timeout=0.5, poll_interval=0
    ) == (False, False)
    assert refresh_state["calls"] == 1


def test_observable_job_classification_grace_is_interruptible(job_stream_module):
    """Closing a stream must interrupt metadata classification immediately."""
    refresh_state = {"calls": 0}
    stop_event = job_stream_module.threading.Event()
    stop_event.set()
    job = SimpleNamespace(
        status="running",
        data=None,
        refresh_from_db=lambda: refresh_state.__setitem__(
            "calls", refresh_state["calls"] + 1
        ),
    )

    assert job_stream_module._wait_for_observable_job(
        job,
        lambda candidate: False,
        timeout=1,
        poll_interval=0.1,
        stop_event=stop_event,
    ) == (False, False)
    assert refresh_state["calls"] == 1


@pytest.mark.parametrize(
    ("terminal_status", "expected_ok"),
    [("completed", True), ("failed", False)],
)
def test_job_stream_replays_logs_when_classification_refresh_is_terminal(
    job_stream_module, terminal_status, expected_ok
):
    """Metadata and terminal logs may appear together during classification."""
    refresh_state = {"calls": 0}

    def refresh() -> None:
        refresh_state["calls"] += 1
        job.data = {"proxbox_sync": {"sync_owner": "rq_job"}}
        job.status = terminal_status
        job.log_entries = [
            {"message": f"classification final detail: {terminal_status}"},
            {
                "message": (
                    '[proxbox-stream] item_progress: {"phase":"devices",'
                    f'"status":"{terminal_status}"}}'
                )
            },
            {
                "message": (
                    '[proxbox-stream] complete: {"ok":false,'
                    '"message":"backend terminal frame"}'
                )
            },
        ]

    job = SimpleNamespace(
        pk=64,
        name="Custom operator sync",
        queue_name="other",
        status="scheduled",
        data=None,
        save=lambda **kwargs: None,
        refresh_from_db=refresh,
        log_entries=[],
    )

    chunks = list(job_stream_module.JobStreamSSEView()._stream_job_events(job))

    assert refresh_state["calls"] == 1
    assert sum("event: complete" in chunk for chunk in chunks) == 1
    complete_index = next(
        index for index, chunk in enumerate(chunks) if "event: complete" in chunk
    )
    assert any(
        index < complete_index
        and "event: message" in chunk
        and f"classification final detail: {terminal_status}" in chunk
        for index, chunk in enumerate(chunks)
    )
    assert any(
        index < complete_index
        and "event: item_progress" in chunk
        and f'"status": "{terminal_status}"' in chunk
        for index, chunk in enumerate(chunks)
    )
    assert any(
        "event: complete" in chunk and f'"ok": {str(expected_ok).lower()}' in chunk
        for chunk in chunks
    )


@pytest.mark.parametrize(
    ("terminal_status", "expected_ok"),
    [("completed", True), ("failed", False)],
)
def test_job_stream_reports_queued_job_that_finishes_before_running(
    job_stream_module, terminal_status, expected_ok
):
    """A queued job may finish before polling observes the running state."""
    refresh_state = {"calls": 0}

    def refresh() -> None:
        refresh_state["calls"] += 1
        if refresh_state["calls"] == 2:
            job.status = terminal_status

    job = SimpleNamespace(
        pk=63,
        name="Proxbox Sync",
        queue_name="default",
        status="scheduled",
        data={"proxbox_sync": {"sync_owner": "rq_job"}},
        save=lambda **kwargs: None,
        refresh_from_db=refresh,
        log_entries=[
            {"message": f"ordinary final detail: {terminal_status}"},
            {
                "message": (
                    '[proxbox-stream] item_progress: {"phase":"devices",'
                    f'"status":"{terminal_status}"}}'
                )
            },
            {
                "message": (
                    '[proxbox-stream] complete: {"ok":false,'
                    '"message":"backend terminal frame"}'
                )
            },
        ],
    )

    chunks = list(job_stream_module.JobStreamSSEView()._stream_job_events(job))

    assert refresh_state["calls"] == 2
    assert sum("event: complete" in chunk for chunk in chunks) == 1
    complete_index = next(
        index for index, chunk in enumerate(chunks) if "event: complete" in chunk
    )
    assert any(
        index < complete_index
        and "event: message" in chunk
        and f"ordinary final detail: {terminal_status}" in chunk
        for index, chunk in enumerate(chunks)
    )
    assert any(
        index < complete_index
        and "event: item_progress" in chunk
        and f'"status": "{terminal_status}"' in chunk
        for index, chunk in enumerate(chunks)
    )
    assert not any(
        "event: complete" in chunk and '"status": "waiting"' in chunk
        for chunk in chunks
    )
    assert any(
        "event: complete" in chunk
        and f'"ok": {str(expected_ok).lower()}' in chunk
        and f"Job finished with status {terminal_status}" in chunk
        for chunk in chunks
    )


def test_job_stream_forwards_backend_message_frames(job_stream_module, monkeypatch):
    """The SSE stream should decode persisted proxbox-stream log entries."""
    module = job_stream_module

    log_entries = [
        {
            "message": '[proxbox-stream] discovery: {"event":"discovery","phase":"devices","count":1}',
        },
        {
            "message": '[proxbox-stream] item_progress: {"event":"item_progress","phase":"devices","status":"completed","progress":{"current":1,"total":1}}',
        },
    ]

    status_state = {"calls": 0}

    def refresh():
        status_state["calls"] += 1
        if status_state["calls"] >= 2:
            job.status = "completed"

    def save(**kwargs):
        return None

    job = SimpleNamespace(
        pk=54,
        status="running",
        data={"proxbox_sync": {"params": {}}},
        save=save,
        refresh_from_db=refresh,
        log_entries=log_entries,
    )
    view = module.JobStreamSSEView()
    chunks = list(view._stream_job_events(job))

    assert any(
        "event: discovery" in chunk and '"phase": "devices"' in chunk
        for chunk in chunks
    )
    assert any(
        "event: item_progress" in chunk and '"current": 1' in chunk for chunk in chunks
    )
    assert any("event: complete" in chunk and '"ok": true' in chunk for chunk in chunks)


def test_job_stream_renders_percent_style_templates_from_log_entries(job_stream_module):
    """Live stream should render percent-style templates when args are persisted."""
    module = job_stream_module

    log_entries = [
        {
            "message": "Starting stage: %s (%s)",
            "args": ["devices", "dcim/devices/create/stream"],
        },
        {
            "message": "Stage completed: %s (HTTP %s)",
            "args": ["devices", 200],
        },
    ]

    status_state = {"calls": 0}

    def refresh():
        status_state["calls"] += 1
        if status_state["calls"] >= 2:
            job.status = "completed"

    job = SimpleNamespace(
        pk=57,
        status="running",
        data={"proxbox_sync": {"params": {}}},
        save=lambda **kwargs: None,
        refresh_from_db=refresh,
        log_entries=log_entries,
    )
    view = module.JobStreamSSEView()
    chunks = list(view._stream_job_events(job))

    assert any(
        "event: message" in chunk
        and "Starting stage: devices (dcim/devices/create/stream)" in chunk
        for chunk in chunks
    )
    assert any(
        "event: message" in chunk and "Stage completed: devices (HTTP 200)" in chunk
        for chunk in chunks
    )
    assert not any("Starting stage: %s (%s)" in chunk for chunk in chunks)
    assert not any("Stage completed: %s (HTTP %s)" in chunk for chunk in chunks)


def test_job_stream_does_not_execute_backend_sync(job_stream_module, monkeypatch):
    """Observer stream must never call backend sync executors directly."""
    module = job_stream_module
    services_mod = sys.modules["netbox_proxbox.services"]

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Observer stream must not call run_sync_stream")

    monkeypatch.setattr(services_mod, "run_sync_stream", fail_if_called)

    job = SimpleNamespace(
        pk=56,
        status="completed",
        data={"proxbox_sync": {"params": {}}},
        save=lambda **kwargs: None,
        refresh_from_db=lambda: None,
        log_entries=[],
    )
    view = module.JobStreamSSEView()
    chunks = list(view._stream_job_events(job))

    assert any(
        "event: step" in chunk and "already completed" in chunk for chunk in chunks
    )
    assert any("event: complete" in chunk and '"ok": true' in chunk for chunk in chunks)


def test_job_stream_reports_queued_waiting_state_instead_of_failure(
    job_stream_module, monkeypatch
):
    """Queued jobs should stay in a waiting state if the worker has not started yet."""
    module = job_stream_module
    services_mod = sys.modules["netbox_proxbox.services"]

    def fail_if_called(*args, **kwargs):
        raise AssertionError(
            "Backend sync should not start while the job is still queued"
        )

    monkeypatch.setattr(
        module, "_wait_for_job_status", lambda *args, **kwargs: "scheduled"
    )
    monkeypatch.setattr(services_mod, "run_sync_stream", fail_if_called)

    job = SimpleNamespace(
        pk=55,
        status="scheduled",
        data={"proxbox_sync": {"params": {}}},
        save=lambda **kwargs: None,
        refresh_from_db=lambda: None,
    )
    view = module.JobStreamSSEView()
    chunks = list(view._stream_job_events(job))

    assert any(
        "event: step" in chunk and "waiting for a worker" in chunk for chunk in chunks
    )
    assert any(
        "event: complete" in chunk and '"status": "waiting"' in chunk
        for chunk in chunks
    )
    assert any(
        "event: complete" in chunk and '"ok": false' in chunk for chunk in chunks
    )


def test_job_stream_response_disables_proxy_buffering(job_stream_module, monkeypatch):
    """The reverse proxy must flush heartbeats so disconnects reach Gunicorn."""
    module = job_stream_module
    job = SimpleNamespace(pk=58)
    monkeypatch.setattr(
        module.JobModel, "objects", _RestrictRecordingManager({58: job})
    )
    request = module.HttpRequest()
    request.user = SimpleNamespace(is_authenticated=True)

    response = module.JobStreamSSEView().get(request, job.pk)

    assert response.content_type == "text/event-stream"
    assert response.headers["Cache-Control"] == "no-cache, no-transform"
    assert response.headers["X-Accel-Buffering"] == "no"


def test_idle_job_stream_heartbeat_releases_producer_on_close(
    job_stream_module, monkeypatch
):
    """An idle disconnected stream must release its request and producer threads."""
    module = job_stream_module
    monkeypatch.setattr(module, "JOB_STREAM_HEARTBEAT_INTERVAL", 0.01)
    created_threads = []
    real_thread = module.threading.Thread

    def recording_thread(*args, **kwargs):
        thread = real_thread(*args, **kwargs)
        created_threads.append(thread)
        return thread

    monkeypatch.setattr(module.threading, "Thread", recording_thread)

    job = SimpleNamespace(
        pk=59,
        status="running",
        data={"proxbox_sync": {"params": {}}},
        save=lambda **kwargs: None,
        refresh_from_db=lambda: None,
        log_entries=[],
    )
    stream = module.JobStreamSSEView()._stream_job_events(job)

    assert "event: step" in next(stream)
    assert next(stream) == module.JOB_STREAM_HEARTBEAT
    stream.close()

    assert len(created_threads) == 1
    created_threads[0].join(timeout=0.5)
    assert not created_threads[0].is_alive()


def test_queued_job_status_wait_is_interruptible(job_stream_module):
    """Closing a queued-job stream must not leave its producer asleep for 60s."""
    module = job_stream_module
    stop_event = module.threading.Event()
    refresh_started = module.threading.Event()
    result = []

    job = SimpleNamespace(
        pk=60,
        status="scheduled",
        refresh_from_db=refresh_started.set,
    )
    waiter = module.threading.Thread(
        target=lambda: result.append(
            module._wait_for_job_status(
                job,
                "running",
                timeout=60,
                poll_interval=60,
                stop_event=stop_event,
            )
        )
    )
    waiter.start()

    assert refresh_started.wait(timeout=0.5)
    stop_event.set()
    waiter.join(timeout=0.5)

    assert not waiter.is_alive()
    assert result == ["scheduled"]


class _RestrictRecordingManager:
    """Job manager stub that applies a per-user visibility map like restrict()."""

    def __init__(self, visible_jobs, *, denied_users=()):
        self.visible_jobs = visible_jobs
        self.denied_users = denied_users
        self.restrict_calls = []
        self.unrestricted_filter_calls = 0

    def restrict(self, user, action="view"):
        self.restrict_calls.append((user, action))
        visible = {} if user in self.denied_users else self.visible_jobs
        return SimpleNamespace(
            filter=lambda pk: SimpleNamespace(first=lambda: visible.get(pk))
        )

    def filter(self, **kwargs):
        self.unrestricted_filter_calls += 1
        return SimpleNamespace(first=lambda: self.visible_jobs.get(kwargs.get("pk")))


def test_job_stream_view_enforces_netbox_login_required(job_stream_module):
    """The view must carry NetBox's LOGIN_REQUIRED mixin ahead of View."""
    module = job_stream_module
    mro = module.JobStreamSSEView.__mro__

    assert module.TokenAuthenticatedStreamMixin in mro
    assert module.ConditionalLoginRequiredMixin in mro
    assert mro.index(module.TokenAuthenticatedStreamMixin) < mro.index(
        module.ConditionalLoginRequiredMixin
    )
    assert mro.index(module.ConditionalLoginRequiredMixin) < mro.index(module.View)


def test_job_stream_resolves_job_through_view_permission(
    job_stream_module, monkeypatch
):
    """The job lookup must apply the user's core.view_job object permission."""
    module = job_stream_module
    manager = _RestrictRecordingManager({7: SimpleNamespace(pk=7)})
    monkeypatch.setattr(module.JobModel, "objects", manager)
    user = SimpleNamespace(is_authenticated=True)
    request = module.HttpRequest()
    request.user = user

    response = module.JobStreamSSEView().get(request, 7)

    assert response.content_type == "text/event-stream"
    assert manager.restrict_calls == [(user, "view")]
    assert manager.unrestricted_filter_calls == 0


def test_job_stream_hides_jobs_the_user_cannot_view(job_stream_module, monkeypatch):
    """A job outside the user's view permission must look exactly like a missing job."""
    module = job_stream_module
    denied_user = SimpleNamespace(is_authenticated=False)
    manager = _RestrictRecordingManager(
        {7: SimpleNamespace(pk=7)}, denied_users=(denied_user,)
    )
    monkeypatch.setattr(module.JobModel, "objects", manager)
    request = module.HttpRequest()
    request.user = denied_user

    with pytest.raises(module.Http404) as denied:
        module.JobStreamSSEView().get(request, 7)
    with pytest.raises(module.Http404) as missing:
        module.JobStreamSSEView().get(request, 999)

    assert str(denied.value) == str(missing.value)
    assert manager.unrestricted_filter_calls == 0


def _stream_request(module, *, authenticated: bool, authorization: str | None):
    request = module.HttpRequest()
    request.user = SimpleNamespace(is_authenticated=authenticated)
    request.headers = {"Authorization": authorization} if authorization else {}
    return request


def test_valid_api_token_authenticates_an_anonymous_stream_request(
    job_stream_module,
):
    """API clients authenticate with a token, as on /api/core/jobs/<pk>/."""
    module = job_stream_module
    token_user = SimpleNamespace(is_authenticated=True)
    token = object()
    module.TokenAuthentication.result = (token_user, token)
    module.TokenAuthentication.calls = []
    request = _stream_request(module, authenticated=False, authorization="Bearer x")

    outcome = module.JobStreamSSEView().dispatch(request, pk=1)

    assert outcome == ("dispatched", token_user)
    assert request.auth is token
    assert module.TokenAuthentication.calls == [request]


def test_invalid_api_token_is_refused_before_the_view_runs(job_stream_module):
    """A rejected token must not fall through to anonymous handling."""
    module = job_stream_module
    module.TokenAuthentication.result = module.AuthenticationFailed("bad")
    module.TokenAuthentication.calls = []
    request = _stream_request(module, authenticated=False, authorization="Bearer x")

    outcome = module.JobStreamSSEView().dispatch(request, pk=1)

    assert outcome.status_code == 403


def test_token_authentication_is_skipped_without_header_or_for_sessions(
    job_stream_module,
):
    """Only an anonymous request carrying a token consults token authentication."""
    module = job_stream_module
    module.TokenAuthentication.result = module.AuthenticationFailed("unused")
    module.TokenAuthentication.calls = []
    anonymous = _stream_request(module, authenticated=False, authorization=None)
    session = _stream_request(module, authenticated=True, authorization="Bearer x")

    assert module.JobStreamSSEView().dispatch(anonymous, pk=1)[0] == "dispatched"
    assert module.JobStreamSSEView().dispatch(session, pk=1)[0] == "dispatched"
    assert module.TokenAuthentication.calls == []
