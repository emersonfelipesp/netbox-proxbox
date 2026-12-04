"""Every view that the URL configuration names must exist where it is looked up.

The mocked suite loads view modules one at a time and does not import
``netbox_proxbox.urls`` against the real ``views`` package. A view that is
used in ``urls.py`` and not exported from the package or its module fails only
when NetBox imports the URL configuration. These tests find that statically.
"""

from __future__ import annotations

import ast
from pathlib import Path


PACKAGE = Path(__file__).resolve().parents[1] / "netbox_proxbox"


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _bound_names(tree: ast.Module) -> set[str]:
    """Return the names that module-level statements bind."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom | ast.Import):
            for alias in node.names:
                assert alias.name != "*", "star imports cannot be checked statically"
                names.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(
                target.id for target in node.targets if isinstance(target, ast.Name)
            )
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _module_path(dotted: str) -> Path:
    relative = Path(*dotted.split(".")[1:])
    package_init = PACKAGE / relative / "__init__.py"
    return package_init if package_init.is_file() else PACKAGE / f"{relative}.py"


def _is_submodule(source: Path, name: str) -> bool:
    """Return whether ``name`` is a module or package beside a package init."""
    if source.name != "__init__.py":
        return False
    return (source.parent / f"{name}.py").is_file() or (
        source.parent / name / "__init__.py"
    ).is_file()


def test_every_views_attribute_used_by_urls_is_exported() -> None:
    urls = _parse(PACKAGE / "urls.py")
    used = {
        node.attr
        for node in ast.walk(urls)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "views"
    }
    exported = _bound_names(_parse(PACKAGE / "views" / "__init__.py"))

    assert used, "the URL configuration no longer uses the views package"
    assert sorted(used - exported) == []


def test_every_name_urls_imports_from_the_plugin_exists() -> None:
    urls = _parse(PACKAGE / "urls.py")
    missing: list[str] = []
    for node in urls.body:
        if not isinstance(node, ast.ImportFrom) or node.level:
            continue
        if not (node.module or "").startswith("netbox_proxbox."):
            continue
        source = _module_path(node.module)
        available = _bound_names(_parse(source))
        missing.extend(
            f"{node.module}.{alias.name}"
            for alias in node.names
            if alias.name not in available and not _is_submodule(source, alias.name)
        )

    assert missing == []
