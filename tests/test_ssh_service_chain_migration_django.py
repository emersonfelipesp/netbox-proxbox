"""Disposable-database coverage for the consolidated release migration."""

from __future__ import annotations

from importlib import import_module
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tests.netbox_test_paths import netbox_source_roots


REPO_ROOT = Path(__file__).resolve().parents[1]
for candidate in (REPO_ROOT, *netbox_source_roots(REPO_ROOT)):
    candidate_string = str(candidate)
    if candidate.exists() and candidate_string not in sys.path:
        sys.path.insert(0, candidate_string)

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
    pytest.skip("Django is unavailable.", allow_module_level=True)

if not hasattr(django, "__path__"):
    pytest.skip("The mocked suite does not provide Django.", allow_module_level=True)

os.environ.setdefault("NETBOX_CONFIGURATION", "tests.netbox_test_configuration")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "netbox.settings")

try:
    django.setup()
except Exception as exc:  # pragma: no cover - external harness availability
    if _REQUIRE_DJANGO:
        raise
    pytest.skip(
        f"NetBox test environment is unavailable: {exc}", allow_module_level=True
    )

import django.db.models.deletion  # noqa: E402
from django.db import connection, migrations, models, router  # noqa: E402
from django.db.migrations.executor import MigrationExecutor  # noqa: E402
from django.db.migrations.recorder import MigrationRecorder  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from netbox_proxbox.migrations import (  # noqa: E402
    _idempotent_ops as idempotent_ops,
)
from tests.django_database_names import disposable_database_name  # noqa: E402
from tests.django_support import (  # noqa: E402
    ExactTargetMigrationLoader,
    ForwardOnlyMigrationTestCase,
)


class SSHServiceChainMigrationTest(ForwardOnlyMigrationTestCase):
    """Prove clean, staging, rollback, and reapply migration paths."""

    migrate_from = (
        "netbox_proxbox",
        "0106_device_sync_scope_and_netbox_token_approval",
    )
    migration_floor = migrate_from
    migrate_to = ("netbox_proxbox", "0107_v0_0_30_release")
    legacy_migration_name = "0107_endpoint_native_cluster_binding"
    schema_tables = (
        "netbox_proxbox_proxmoxendpoint",
        "netbox_proxbox_proxmoxendpointservice",
        "netbox_proxbox_proxmoxendpointservice_ipaddresses",
        "netbox_proxbox_servicesshcredential",
    )

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        fresh_leaf_database = disposable_database_name(
            "test", f"{cls.__module__}.{cls.__qualname__}.fresh-leaf"
        )
        cls._create_database(fresh_leaf_database, template=cls._template_database)
        cls._switch_default_database(fresh_leaf_database)
        try:
            executor = MigrationExecutor(connection)
            current_leaf = cls._current_plugin_leaf(executor)
            cls._migrate_with_post_migrate(
                executor,
                cls._migration_targets(executor, current_leaf),
            )
            cls.fresh_leaf_schema = cls._schema_signature()
        finally:
            cls._switch_default_database(cls._primary_database)
            cls._drop_database(fresh_leaf_database)

    @classmethod
    def _current_plugin_leaf(cls, executor: MigrationExecutor) -> tuple[str, str]:
        plugin_leaves = tuple(executor.loader.graph.leaf_nodes(cls.migrate_to[0]))
        if len(plugin_leaves) != 1:
            raise AssertionError(
                f"Expected one current plugin leaf, found {plugin_leaves!r}"
            )
        return plugin_leaves[0]

    @classmethod
    def _schema_signature(cls) -> tuple:
        with connection.cursor() as cursor:
            existing = set(connection.introspection.table_names(cursor))
            signatures = []
            for table in cls.schema_tables:
                if table not in existing:
                    signatures.append((table, None, None))
                    continue
                columns = tuple(
                    sorted(
                        (column.name, column.type_code, column.null_ok)
                        for column in connection.introspection.get_table_description(
                            cursor, table
                        )
                    )
                )
                constraints = connection.introspection.get_constraints(cursor, table)
                normalized = tuple(
                    sorted(
                        (
                            name,
                            tuple(details.get("columns") or ()),
                            bool(details.get("primary_key")),
                            bool(details.get("unique")),
                            bool(details.get("index")),
                            tuple(details["foreign_key"])
                            if details.get("foreign_key")
                            else None,
                            bool(details.get("check")),
                        )
                        for name, details in constraints.items()
                    )
                )
                signatures.append((table, columns, normalized))
        return tuple(signatures)

    def _continue_to_current_leaf(self) -> None:
        """Advance the historical release state to the graph's current leaf."""

        executor = MigrationExecutor(connection)
        self._migrate_to(self._current_plugin_leaf(executor))

    @staticmethod
    def _legacy_cluster_operation() -> migrations.AddField:
        return migrations.AddField(
            model_name="proxmoxendpoint",
            name="netbox_cluster",
            field=models.OneToOneField(
                to="virtualization.cluster",
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="proxbox_endpoint",
                null=True,
                blank=True,
                editable=False,
                help_text=(
                    "Native NetBox cluster owned by this endpoint's synchronization."
                ),
            ),
        )

    def _apply_legacy_cluster_schema(self):
        executor = MigrationExecutor(connection)
        targets = self._migration_targets(executor, self.migrate_from)
        before = executor.loader.project_state(targets)
        after = before.clone()
        operation = self._legacy_cluster_operation()
        operation.state_forwards("netbox_proxbox", after)
        with connection.schema_editor() as schema_editor:
            operation.database_forwards("netbox_proxbox", schema_editor, before, after)
        MigrationRecorder(connection).record_applied(
            "netbox_proxbox", self.legacy_migration_name
        )
        return after.apps

    def _assert_release_columns_absent_after_reverse(self) -> None:
        endpoint_table = "netbox_proxbox_proxmoxendpoint"
        with connection.cursor() as cursor:
            tables = set(connection.introspection.table_names(cursor))
            columns = {
                column.name
                for column in connection.introspection.get_table_description(
                    cursor, endpoint_table
                )
            }
        self.assertIn("netbox_cluster_id", columns)
        self.assertNotIn("ssh_service_id", columns)
        self.assertNotIn("cloud_image_ssh_target_node", columns)
        self.assertNotIn("cloud_image_ssh_identity_file", columns)
        self.assertNotIn("cloud_image_ssh_binding_fingerprint", columns)
        self.assertNotIn("netbox_proxbox_proxmoxendpointservice", tables)
        self.assertNotIn("netbox_proxbox_proxmoxendpointservice_ipaddresses", tables)
        self.assertNotIn("netbox_proxbox_servicesshcredential", tables)

    def _assert_endpoint_service_fk(self) -> None:
        constraints = connection.introspection.get_constraints(
            connection.cursor(), "netbox_proxbox_proxmoxendpoint"
        )
        foreign_keys = {
            details["foreign_key"]
            for details in constraints.values()
            if details.get("columns") == ["ssh_service_id"]
        }
        self.assertIn(("netbox_proxbox_proxmoxendpointservice", "id"), foreign_keys)

    def test_forward_reverse_reapply_restores_the_foreign_key(self) -> None:
        apps_before = self._migrate_to(self.migrate_from)
        EndpointBefore = apps_before.get_model("netbox_proxbox", "ProxmoxEndpoint")
        endpoint = EndpointBefore.objects.create(name="ssh-chain-migration")

        apps_after = self._migrate_to(self.migrate_to)
        EndpointAfter = apps_after.get_model("netbox_proxbox", "ProxmoxEndpoint")
        ServiceAfter = apps_after.get_model("netbox_proxbox", "ProxmoxEndpointService")
        service = ServiceAfter.objects.create(
            endpoint_id=endpoint.pk,
            name="ssh",
            protocol="tcp",
            ports=[22],
        )
        EndpointAfter.objects.filter(pk=endpoint.pk).update(ssh_service_id=service.pk)
        self._assert_endpoint_service_fk()

        apps_rollback = self._migrate_to(self.migrate_from)
        EndpointRollback = apps_rollback.get_model("netbox_proxbox", "ProxmoxEndpoint")
        self.assertNotIn(
            "ssh_service",
            {field.name for field in EndpointRollback._meta.get_fields()},
        )
        self._assert_release_columns_absent_after_reverse()

        apps_reapplied = self._migrate_to(self.migrate_to)
        EndpointReapplied = apps_reapplied.get_model(
            "netbox_proxbox", "ProxmoxEndpoint"
        )
        ServiceReapplied = apps_reapplied.get_model(
            "netbox_proxbox", "ProxmoxEndpointService"
        )
        self.assertIsNone(EndpointReapplied.objects.get(pk=endpoint.pk).ssh_service_id)
        replacement = ServiceReapplied.objects.create(
            endpoint_id=endpoint.pk,
            name="ssh",
            protocol="tcp",
            ports=[22],
        )
        EndpointReapplied.objects.filter(pk=endpoint.pk).update(
            ssh_service_id=replacement.pk
        )
        self._assert_endpoint_service_fk()
        self._continue_to_current_leaf()
        self.assertEqual(self._schema_signature(), self.fresh_leaf_schema)

    def test_staging_legacy_schema_converges_to_fresh_leaf(self) -> None:
        apps_before = self._migrate_to(self.migrate_from)
        Endpoint = apps_before.get_model("netbox_proxbox", "ProxmoxEndpoint")
        Tracking = apps_before.get_model("netbox_proxbox", "ProxmoxCluster")
        Native = apps_before.get_model("virtualization", "Cluster")
        NativeType = apps_before.get_model("virtualization", "ClusterType")
        native_type = NativeType.objects.create(
            name="staging-migration", slug="staging-migration"
        )
        endpoint = Endpoint.objects.create(name="staging-endpoint")
        cluster = Native.objects.create(name="staging-cluster", type=native_type)
        Tracking.objects.create(
            endpoint_id=endpoint.pk,
            netbox_cluster_id=cluster.pk,
            name="staging-evidence",
        )

        legacy_apps = self._apply_legacy_cluster_schema()
        release_migration = import_module(
            "netbox_proxbox.migrations.0107_v0_0_30_release"
        )
        release_migration.backfill_cluster_bindings(
            legacy_apps, SimpleNamespace(connection=connection)
        )
        LegacyEndpoint = legacy_apps.get_model("netbox_proxbox", "ProxmoxEndpoint")
        self.assertEqual(
            LegacyEndpoint.objects.get(pk=endpoint.pk).netbox_cluster_id,
            cluster.pk,
        )

        migrated = self._migrate_to(self.migrate_to)
        MigratedEndpoint = migrated.get_model("netbox_proxbox", "ProxmoxEndpoint")
        self.assertEqual(
            MigratedEndpoint.objects.get(pk=endpoint.pk).netbox_cluster_id,
            cluster.pk,
        )
        applied_names = set(
            MigrationRecorder(connection)
            .migration_qs.filter(app="netbox_proxbox")
            .values_list("name", flat=True)
        )
        self.assertIn(self.legacy_migration_name, applied_names)
        self.assertIn(self.migrate_to[1], applied_names)
        self._continue_to_current_leaf()
        self.assertEqual(self._schema_signature(), self.fresh_leaf_schema)

    def test_clean_0106_upgrade_matches_empty_database_leaf(self) -> None:
        self._migrate_to(self.migrate_to)
        self._continue_to_current_leaf()
        self.assertEqual(self._schema_signature(), self.fresh_leaf_schema)

    def test_leaf_schema_comparison_detects_and_recovers_from_drift(self) -> None:
        self._migrate_to(self.migrate_to)
        self._continue_to_current_leaf()
        table = connection.ops.quote_name("netbox_proxbox_proxmoxendpoint")
        column = connection.ops.quote_name("_schema_drift_probe")
        try:
            with connection.cursor() as cursor:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} integer")
            self._continue_to_current_leaf()
            with self.assertRaises(AssertionError):
                self.assertEqual(self._schema_signature(), self.fresh_leaf_schema)
        finally:
            with connection.cursor() as cursor:
                cursor.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        self._continue_to_current_leaf()
        self.assertEqual(self._schema_signature(), self.fresh_leaf_schema)

    def test_failed_table_creation_rolls_back_and_retry_matches_fresh_leaf(
        self,
    ) -> None:
        before_signature = self._schema_signature()
        executor = MigrationExecutor(connection)
        migration = executor.loader.get_migration(*self.migrate_to)
        create_service = next(
            operation
            for operation in migration.operations
            if any(
                isinstance(state_operation, migrations.CreateModel)
                and state_operation.name == "ProxmoxEndpointService"
                for state_operation in operation.state_operations
            )
        )
        create_operation = create_service.database_operations[0]
        original = create_operation.database_forwards

        def fail_after_table_creation(
            app_label, schema_editor, from_state, to_state
        ) -> None:
            original(app_label, schema_editor, from_state, to_state)
            tables = set(schema_editor.connection.introspection.table_names())
            self.assertIn("netbox_proxbox_proxmoxendpointservice", tables)
            self.assertIn("netbox_proxbox_proxmoxendpointservice_ipaddresses", tables)
            raise RuntimeError("injected failure after table creation")

        create_operation.database_forwards = fail_after_table_creation
        try:
            with self.assertRaisesRegex(
                RuntimeError, "injected failure after table creation"
            ):
                executor.migrate(self._migration_targets(executor, self.migrate_to))
        finally:
            create_operation.database_forwards = original

        self.assertFalse(
            MigrationRecorder(connection)
            .migration_qs.filter(app=self.migrate_to[0], name=self.migrate_to[1])
            .exists()
        )
        self.assertEqual(self._schema_signature(), before_signature)
        self._migrate_to(self.migrate_to)
        self._continue_to_current_leaf()
        self.assertEqual(self._schema_signature(), self.fresh_leaf_schema)

    def test_reverse_tolerates_missing_autogenerated_m2m_table(self) -> None:
        apps_after = self._migrate_to(self.migrate_to)
        Service = apps_after.get_model("netbox_proxbox", "ProxmoxEndpointService")
        through = Service._meta.get_field("ipaddresses").remote_field.through
        with connection.schema_editor() as schema_editor:
            schema_editor.delete_model(through)
        with connection.cursor() as cursor:
            tables = set(connection.introspection.table_names(cursor))
        self.assertIn("netbox_proxbox_proxmoxendpointservice", tables)
        self.assertNotIn(through._meta.db_table, tables)

        self._migrate_to(self.migrate_from)
        self._assert_release_columns_absent_after_reverse()
        self._migrate_to(self.migrate_to)
        self._continue_to_current_leaf()
        self.assertEqual(self._schema_signature(), self.fresh_leaf_schema)

    def test_recorded_0085_upgrades_while_later_core_migrations_are_pending(
        self,
    ) -> None:
        upgrade_database = disposable_database_name("test", f"{self.id()}.0085")
        self._switch_default_database("postgres")
        self._create_database(upgrade_database)
        self._switch_default_database(upgrade_database)
        try:
            executor = MigrationExecutor(connection)
            executor.loader = ExactTargetMigrationLoader(
                connection,
                exact_targets={
                    ("netbox_proxbox", "0085_remove_vm_reflection_custom_fields")
                },
            )
            executor.migrate(
                [("netbox_proxbox", "0085_remove_vm_reflection_custom_fields")]
            )
            recorder = MigrationRecorder(connection)
            self.assertTrue(
                recorder.migration_qs.filter(
                    app="netbox_proxbox",
                    name="0085_remove_vm_reflection_custom_fields",
                ).exists()
            )
            self.assertFalse(
                recorder.migration_qs.filter(
                    app="dcim", name="0242_ltree_paths"
                ).exists()
            )
            self.assertFalse(
                recorder.migration_qs.filter(
                    app="extras", name="0144_customfield_status"
                ).exists()
            )

            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
        finally:
            self._switch_default_database(self._migration_database)
            self._drop_database(upgrade_database)


class _DenyingRouter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str | None]] = []

    def allow_migrate(self, db: str, app_label: str, **hints: object) -> bool | None:
        model = hints.get("model")
        model_name = getattr(getattr(model, "_meta", None), "model_name", None)
        self.calls.append((db, app_label, model_name))
        if app_label == idempotent_ops.APP_LABEL:
            return False
        return None


class _NoSchemaAccessConnection:
    alias = "default"

    def cursor(self):
        raise AssertionError("a denying router must prevent schema introspection")


class _NoSchemaAccessEditor:
    connection = _NoSchemaAccessConnection()

    def __getattr__(self, name: str):
        raise AssertionError(f"a denying router must prevent schema DDL: {name}")


def _add_field_router_case():
    state = ProjectState()
    migrations.CreateModel(
        name="RouterProbe",
        fields=[("id", models.AutoField(primary_key=True))],
    ).state_forwards(idempotent_ops.APP_LABEL, state)
    operation = idempotent_ops.add_field_idempotent(
        "routerprobe",
        "denied_value",
        models.IntegerField(default=0),
        remove_on_reverse=True,
    )
    return operation, state, "denied_value"


def _create_model_router_case():
    operation = idempotent_ops.create_model_idempotent(
        name="RouterProbe",
        fields=[("id", models.AutoField(primary_key=True))],
    )
    return operation, ProjectState(), "id"


@pytest.mark.parametrize(
    "case_factory",
    (_add_field_router_case, _create_model_router_case),
    ids=("add-field", "create-model"),
)
def test_idempotent_schema_forward_honors_a_denying_router(case_factory) -> None:
    operation, before, expected_field = case_factory()
    after = before.clone()
    operation.state_forwards(idempotent_ops.APP_LABEL, after)
    model = after.apps.get_model(idempotent_ops.APP_LABEL, "RouterProbe")
    assert model._meta.get_field(expected_field)
    denying_router = _DenyingRouter()

    with patch.object(router, "routers", [denying_router]):
        operation.database_forwards(
            idempotent_ops.APP_LABEL,
            _NoSchemaAccessEditor(),
            before,
            after,
        )

    assert denying_router.calls == [
        ("default", idempotent_ops.APP_LABEL, "routerprobe")
    ]


@pytest.mark.parametrize(
    "case_factory",
    (_add_field_router_case, _create_model_router_case),
    ids=("add-field", "create-model"),
)
def test_idempotent_schema_reverse_honors_a_denying_router(case_factory) -> None:
    operation, before, _expected_field = case_factory()
    after = before.clone()
    operation.state_forwards(idempotent_ops.APP_LABEL, after)
    denying_router = _DenyingRouter()

    with patch.object(router, "routers", [denying_router]):
        operation.database_backwards(
            idempotent_ops.APP_LABEL,
            _NoSchemaAccessEditor(),
            after,
            before,
        )

    assert denying_router.calls == [
        ("default", idempotent_ops.APP_LABEL, "routerprobe")
    ]


def test_reverse_field_helper_is_explicitly_selected() -> None:
    """The default retained-column policy stays unchanged for published users."""
    assert idempotent_ops.add_field_idempotent.__kwdefaults__ == {
        "preserve_default": True,
        "remove_on_reverse": False,
    }
