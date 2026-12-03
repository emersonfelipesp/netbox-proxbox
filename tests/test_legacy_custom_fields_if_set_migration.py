"""Test migration 0110 without bootstrapping Django."""

from __future__ import annotations

import importlib.util
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "netbox_proxbox"
    / "migrations"
    / "0110_legacy_field_visibility_and_session_concurrency.py"
)
HISTORICALLY_HIDDEN_NAMES = {
    "proxbox_intent_state",
    "proxbox_last_apply_run_id",
    "proxmox_last_synced_role_id",
}


def _install_django_migrations_stub() -> None:
    django = sys.modules.setdefault("django", types.ModuleType("django"))
    django_core = types.ModuleType("django.core")
    validators = types.ModuleType("django.core.validators")
    django_db = sys.modules.setdefault("django.db", types.ModuleType("django.db"))
    migrations = types.ModuleType("django.db.migrations")
    models = types.ModuleType("django.db.models")

    class _Validator:
        def __init__(self, limit_value: int) -> None:
            self.limit_value = limit_value

    class PositiveSmallIntegerField:
        def __init__(self, **kwargs: Any) -> None:
            self.options = kwargs

    class Migration:
        dependencies: list[tuple[str, str]] = []
        operations: list[Any] = []

    class RunPython:
        noop = staticmethod(lambda _apps, _schema_editor: None)

        def __init__(self, code: Any, reverse_code: Any = None) -> None:
            self.code = code
            self.reverse_code = reverse_code

    migrations.Migration = Migration
    migrations.RunPython = RunPython
    models.PositiveSmallIntegerField = PositiveSmallIntegerField
    validators.MaxValueValidator = _Validator
    validators.MinValueValidator = _Validator
    sys.modules["django.core"] = django_core
    sys.modules["django.core.validators"] = validators
    sys.modules["django.db.migrations"] = migrations
    sys.modules["django.db.models"] = models
    django.core = django_core
    django_core.validators = validators
    django.db = django_db
    django_db.migrations = migrations
    django_db.models = models

    idempotent_ops = types.ModuleType("netbox_proxbox.migrations._idempotent_ops")

    def add_field_idempotent(**kwargs: Any) -> Any:
        return types.SimpleNamespace(**kwargs)

    idempotent_ops.add_field_idempotent = add_field_idempotent
    sys.modules["netbox_proxbox.migrations._idempotent_ops"] = idempotent_ops


@pytest.fixture
def migration() -> Any:
    _install_django_migrations_stub()
    spec = importlib.util.spec_from_file_location("migration_0110", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _CustomField:
    def __init__(self, pk: int, name: str, type_: str, ui_visible: str) -> None:
        self.pk = pk
        self.name = name
        self.type = type_
        self.ui_visible = ui_visible


class _QuerySet:
    def __init__(self, rows: list[_CustomField]) -> None:
        self.rows = rows

    def __iter__(self) -> Iterator[_CustomField]:
        return iter(self.rows)

    def update(self, **values: str) -> int:
        for row in self.rows:
            for field, value in values.items():
                setattr(row, field, value)
        return len(self.rows)


class _Manager:
    def __init__(self, rows: list[_CustomField]) -> None:
        self.rows = rows
        self.aliases: list[str] = []

    def using(self, alias: str) -> _Manager:
        self.aliases.append(alias)
        return self

    def filter(self, **criteria: Any) -> _QuerySet:
        rows = self.rows
        if "name__in" in criteria:
            rows = [row for row in rows if row.name in criteria["name__in"]]
        if "ui_visible" in criteria:
            rows = [row for row in rows if row.ui_visible == criteria["ui_visible"]]
        if "pk" in criteria:
            rows = [row for row in rows if row.pk == criteria["pk"]]
        return _QuerySet(rows)


class _Apps:
    def __init__(self, rows: list[_CustomField]) -> None:
        self.manager = _Manager(rows)

    def get_model(self, app_label: str, model_name: str) -> type:
        assert (app_label, model_name) == ("extras", "CustomField")
        return type("CustomField", (), {"objects": self.manager})


class _SchemaEditor:
    class connection:
        alias = "migration-db"


def _run(migration: Any, rows: list[_CustomField]) -> _Apps:
    apps = _Apps(rows)
    migration.set_legacy_custom_fields_if_set(apps, _SchemaEditor())
    return apps


def test_owned_always_field_becomes_if_set(migration: Any) -> None:
    field = _CustomField(1, "proxmox_vm_id", "integer", "always")

    apps = _run(migration, [field])

    assert field.ui_visible == "if-set"
    assert apps.manager.aliases == ["migration-db"]


def test_owned_hidden_field_stays_hidden(migration: Any) -> None:
    field = _CustomField(1, "proxmox_vm_id", "integer", "hidden")

    _run(migration, [field])

    assert field.ui_visible == "hidden"


def test_same_name_field_with_different_type_is_untouched(migration: Any) -> None:
    field = _CustomField(1, "proxmox_vm_id", "text", "always")

    _run(migration, [field])

    assert field.ui_visible == "always"


def test_unrelated_operator_field_is_untouched(migration: Any) -> None:
    field = _CustomField(1, "operator_field", "integer", "always")

    _run(migration, [field])

    assert field.ui_visible == "always"


def test_table_excludes_every_historically_hidden_name(migration: Any) -> None:
    assert HISTORICALLY_HIDDEN_NAMES.isdisjoint(migration.LEGACY_CUSTOM_FIELD_TYPES)


def test_reverse_is_noop(migration: Any) -> None:
    operation = migration.Migration.operations[0]
    field = _CustomField(1, "proxmox_vm_id", "integer", "if-set")

    result = operation.reverse_code(_Apps([field]), _SchemaEditor())

    assert result is None
    assert field.ui_visible == "if-set"


def test_session_concurrency_field_uses_idempotent_add(migration: Any) -> None:
    operation = migration.Migration.operations[1]

    assert operation.model_name == "proxboxpluginsettings"
    assert operation.field_name == "session_acquire_concurrency"
    assert operation.field.options["default"] == 8
    assert operation.field.options["db_default"] == 8
    assert [
        validator.limit_value for validator in operation.field.options["validators"]
    ] == [1, 64]
