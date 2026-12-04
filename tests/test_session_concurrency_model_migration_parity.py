"""Keep ``session_acquire_concurrency`` identical in the model and migration 0110.

Migration ``0110_legacy_field_visibility_and_session_concurrency`` adds the
column with a database default. When the model field omits an option that the
migration records, Django reports a pending ``AlterField`` on every deploy and
a strict migration check fails. This suite compares the two definitions from
source, so it runs without a configured Django application registry.
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE_PATH = Path(__file__).resolve().parents[1] / "netbox_proxbox"
MODEL_PATH = PACKAGE_PATH / "models" / "plugin_settings.py"
MIGRATION_PATH = (
    PACKAGE_PATH
    / "migrations"
    / "0110_legacy_field_visibility_and_session_concurrency.py"
)
FIELD_NAME = "session_acquire_concurrency"

# Options that change the migration state. Translated text is compared by its
# literal content, because the model wraps it in a lazy translation call.
STATE_OPTIONS = ("default", "db_default", "validators")
TEXT_OPTIONS = ("verbose_name", "help_text")


def _keywords(call: ast.Call) -> dict[str, ast.expr]:
    return {keyword.arg: keyword.value for keyword in call.keywords if keyword.arg}


def _model_field() -> ast.Call:
    tree = ast.parse(MODEL_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and any(getattr(target, "id", "") == FIELD_NAME for target in node.targets)
            and isinstance(node.value, ast.Call)
        ):
            return node.value
    raise AssertionError(f"model field {FIELD_NAME} was not found")


def _migration_field() -> ast.Call:
    """Return the field of the operation that adds the column.

    The migration adds the column through ``add_field_idempotent``, which names
    the column in ``field_name``; a plain ``AddField`` names it in ``name``.
    """
    tree = ast.parse(MIGRATION_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        keywords = _keywords(node)
        name = keywords.get("field_name", keywords.get("name"))
        field = keywords.get("field")
        if (
            isinstance(name, ast.Constant)
            and name.value == FIELD_NAME
            and isinstance(field, ast.Call)
        ):
            return field
    raise AssertionError(f"migration operation for {FIELD_NAME} was not found")


def _literal_text(node: ast.expr) -> str:
    """Return the text of a literal, a translation call, or joined literals."""
    if isinstance(node, ast.Call) and node.args:
        return _literal_text(node.args[0])
    value = ast.literal_eval(node)
    assert isinstance(value, str)
    return value


def test_field_type_matches_the_migration():
    model, migration = _model_field(), _migration_field()

    assert getattr(model.func, "attr", None) == getattr(migration.func, "attr", None)


def test_state_options_match_the_migration():
    model, migration = _keywords(_model_field()), _keywords(_migration_field())

    for option in STATE_OPTIONS:
        assert option in migration, option
        assert option in model, f"model field omits {option}"
        assert ast.unparse(model[option]) == ast.unparse(migration[option]), option


def test_text_options_match_the_migration():
    model, migration = _keywords(_model_field()), _keywords(_migration_field())

    for option in TEXT_OPTIONS:
        assert _literal_text(model[option]) == _literal_text(migration[option]), option


def test_no_option_exists_on_one_side_only():
    model, migration = _keywords(_model_field()), _keywords(_migration_field())

    assert set(model) == set(migration)
