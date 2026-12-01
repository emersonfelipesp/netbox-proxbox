"""Static guard: Legacy Fernet secret paths never import OpenBao code.

OpenBao is an optional companion. A sync job once failed for an operator who
had selected Legacy Fernet storage because ``FastAPIEndpoint.token`` imported
``netbox_proxbox.integrations.openbao_single`` before it checked which backend
was selected. These checks run in the mocked suite (no Django) so every CI lane
enforces the rule; the real-Django runtime complement is
``test_openbao_optional_import_guard_django.py``.

Rule enforced for every model module: an ``import`` of ``netbox_openbao`` or
``netbox_proxbox.integrations.openbao*`` inside a function must be reachable
only after an OpenBao storage decision, that is either

* inside the body of an ``if`` whose test is a positive OpenBao check, or
* after an ``if not <OpenBao check>: return ...`` early exit in the same block.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "netbox_proxbox"
MODELS = PACKAGE / "models"
NEUTRAL = PACKAGE / "credential_storage.py"

# Functions whose OpenBao import is reached only on a provider path that the
# neutral resolver cannot express as a simple ``if``. Each entry is reviewed;
# the runtime suite exercises the Legacy branch of every one of them.
REVIEWED_EXCEPTIONS = {
    # Without the companion, delete() returns through super().delete() before
    # this import unless stale provider references remain (which must refuse).
    ("proxmox_endpoint.py", "delete"),
}


def _is_openbao_module(name: str | None) -> bool:
    if not name:
        return False
    return name == "netbox_openbao" or name.startswith(
        ("netbox_openbao.", "netbox_proxbox.integrations.openbao")
    )


def _is_openbao_decision(test: ast.expr) -> bool:
    """Return whether *test* positively selects the OpenBao backend."""
    source = ast.unparse(test)
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return False
    return "uses_openbao_storage" in source or ("OPENBAO" in source and "==" in source)


def _is_negative_openbao_exit(stmt: ast.stmt) -> bool:
    """Return whether *stmt* is ``if not <OpenBao check>: return/raise``."""
    if not isinstance(stmt, ast.If) or stmt.orelse:
        return False
    test = stmt.test
    if not (isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)):
        return False
    if not _is_openbao_decision(test.operand):
        return False
    return isinstance(stmt.body[-1], (ast.Return, ast.Raise))


def _imports_openbao(stmt: ast.stmt) -> bool:
    if isinstance(stmt, ast.ImportFrom):
        return _is_openbao_module(stmt.module)
    if isinstance(stmt, ast.Import):
        return any(_is_openbao_module(alias.name) for alias in stmt.names)
    return False


def _nested_blocks(stmt: ast.stmt) -> list[list[ast.stmt]]:
    """Return the statement lists nested in a compound (non-``if``) statement."""
    blocks: list[list[ast.stmt]] = []
    for field in ("body", "orelse", "finalbody"):
        nested = getattr(stmt, field, None)
        if isinstance(nested, list) and nested and isinstance(nested[0], ast.stmt):
            blocks.append(nested)
    for handler in getattr(stmt, "handlers", None) or []:
        blocks.append(handler.body)
    return blocks


def _unguarded_imports(body: list[ast.stmt], guarded: bool) -> list[ast.stmt]:
    found: list[ast.stmt] = []
    for stmt in body:
        if _is_negative_openbao_exit(stmt):
            guarded = True
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            if not guarded and _imports_openbao(stmt):
                found.append(stmt)
        elif isinstance(stmt, ast.If):
            decided = guarded or _is_openbao_decision(stmt.test)
            found += _unguarded_imports(stmt.body, decided)
            found += _unguarded_imports(stmt.orelse, guarded)
        elif not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for block in _nested_blocks(stmt):
                found += _unguarded_imports(block, guarded)
    return found


def _violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    problems: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.col_offset == 0:
            if _is_openbao_module(node.module):
                problems.append(f"{path.name}:{node.lineno} module-level import")
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if (path.name, node.name) in REVIEWED_EXCEPTIONS:
            continue
        for stmt in _unguarded_imports(node.body, guarded=False):
            problems.append(f"{path.name}:{stmt.lineno} in {node.name}()")
    return problems


def test_model_secret_paths_import_openbao_only_after_selecting_it() -> None:
    files = sorted(MODELS.glob("*.py"))
    assert len(files) > 10, "model package not found; the guard would be vacuous"
    problems = [problem for path in files for problem in _violations(path)]
    assert problems == [], (
        "Legacy Fernet paths must decide storage through "
        "netbox_proxbox.credential_storage before importing OpenBao code:\n"
        + "\n".join(problems)
    )


def test_guard_detects_an_unguarded_import(tmp_path: Path) -> None:
    """Mutation check: the pre-fix FastAPIEndpoint.token shape must be caught."""
    sample = tmp_path / "sample.py"
    sample.write_text(
        "class FastAPIEndpoint:\n"
        "    @property\n"
        "    def token(self):\n"
        "        from netbox_proxbox.integrations.openbao_single import (\n"
        "            owner_uses_openbao_storage, resolve_single_secret)\n"
        "        if owner_uses_openbao_storage(self):\n"
        "            return resolve_single_secret(self)\n"
        "        return ''\n",
        encoding="utf-8",
    )
    assert _violations(sample) == ["sample.py:4 in token()"]


@pytest.mark.parametrize(
    "body",
    [
        # positive decision guards the import
        "    if uses_openbao_storage(self):\n"
        "        from netbox_proxbox.integrations.openbao import x\n",
        # early legacy exit guards the import
        "    if not uses_openbao_storage(self):\n"
        "        return ''\n"
        "    from netbox_proxbox.integrations.openbao import x\n",
        # explicit field comparison guards the import
        "    if self.storage_backend == Choices.OPENBAO:\n"
        "        from netbox_proxbox.integrations.openbao_service import x\n",
    ],
)
def test_guard_accepts_guarded_shapes(tmp_path: Path, body: str) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text("def accessor(self):\n" + body, encoding="utf-8")
    assert _violations(sample) == []


def test_guard_rejects_import_in_the_legacy_else_branch(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "def accessor(self):\n"
        "    if uses_openbao_storage(self):\n"
        "        return 1\n"
        "    else:\n"
        "        from netbox_proxbox.integrations.openbao import x\n",
        encoding="utf-8",
    )
    assert _violations(sample) == ["sample.py:5 in accessor()"]


def test_neutral_resolver_never_imports_openbao_code() -> None:
    tree = ast.parse(NEUTRAL.read_text(encoding="utf-8"))
    imported = [
        node.module if isinstance(node, ast.ImportFrom) else alias.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in (node.names if isinstance(node, ast.Import) else [None])
    ]
    assert imported, "credential_storage.py has no imports; parsing failed"
    assert [name for name in imported if _is_openbao_module(name)] == []


def _frozenset_literal(path: Path, name: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(getattr(t, "id", None) == name for t in node.targets)
            and isinstance(node.value, ast.Call)
        ):
            return set(ast.literal_eval(node.value.args[0]))
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", None) == name for t in node.targets
        ):
            return set(ast.literal_eval(node.value))
    raise AssertionError(f"{name} not found in {path}")


def _dict_keys(path: Path, name: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(getattr(t, "id", None) == name for t in node.targets)
            and isinstance(node.value, ast.Dict)
        ):
            return {ast.literal_eval(key) for key in node.value.keys}
    raise AssertionError(f"{name} dict not found in {path}")


def test_neutral_single_secret_owners_match_the_provider_specs() -> None:
    neutral = _frozenset_literal(NEUTRAL, "SINGLE_SECRET_OWNER_MODELS")
    specs = _dict_keys(PACKAGE / "integrations" / "openbao_single_pending.py", "SPECS")
    assert neutral == specs and len(specs) == 4


def test_endpoint_reference_fields_match_the_provider_slots() -> None:
    fields = _frozenset_literal(
        MODELS / "proxmox_endpoint.py", "OPENBAO_REFERENCE_FIELDS"
    )
    slots = _dict_keys(PACKAGE / "integrations" / "openbao_pending.py", "SLOTS")
    assert fields == slots and len(slots) == 4


def test_neutral_backend_literals_match_the_persisted_choices() -> None:
    tree = ast.parse((PACKAGE / "choices.py").read_text(encoding="utf-8"))
    choice_class = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and node.name == "CredentialStorageBackendChoices"
    )
    choices = {
        target.id: ast.literal_eval(node.value)
        for node in choice_class.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name) and target.id in {"OPENBAO", "LEGACY_ENCRYPTED"}
    }
    neutral = {
        target.id: ast.literal_eval(node.value)
        for node in ast.parse(NEUTRAL.read_text(encoding="utf-8")).body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name) and target.id in {"OPENBAO", "LEGACY_ENCRYPTED"}
    }
    assert len(choices) == 2
    assert neutral == choices
