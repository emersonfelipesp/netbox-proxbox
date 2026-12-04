"""Contracts for omitting empty Proxbox UI rows and panels."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "ui_rows_under_test", ROOT / "netbox_proxbox/ui_rows.py"
)
assert SPEC and SPEC.loader
UI_ROWS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(UI_ROWS)


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_populated_rows_omits_empty_values_but_keeps_false_and_zero() -> None:
    rows = [
        {"label": "none", "value": None},
        {"label": "blank", "value": ""},
        {"label": "list", "value": []},
        {"label": "dict", "value": {}},
        {"label": "zero", "value": 0},
        {"label": "false", "value": False},
        {"label": "text", "value": "recorded"},
    ]

    assert [row["label"] for row in UI_ROWS.populated_rows(rows)] == [
        "zero",
        "false",
        "text",
    ]


def test_python_builders_filter_rows_before_rendering() -> None:
    for relative in (
        "netbox_proxbox/views/vm_config.py",
        "netbox_proxbox/views/vm_ha.py",
        "netbox_proxbox/views/vm_cloudinit.py",
    ):
        assert "populated_rows(rows)" in _read(relative), relative

    template_content = _read("netbox_proxbox/template_content.py")
    assert "_vm_card_rows" in template_content
    assert "_intent_card_rows" in template_content
    assert "_job_runtime_context" in template_content
    assert "_application_service_rows" in template_content


def test_cluster_summary_uses_only_the_explicit_endpoint_relation() -> None:
    source = _read("netbox_proxbox/views/cluster.py")

    assert "Q(netbox_cluster=instance)" in source
    assert "Q(proxmox_clusters__netbox_cluster=instance)" in source
    assert "name=instance.name" not in source


def test_changed_templates_render_only_pre_filtered_rows_or_nonempty_sections() -> None:
    loop_templates = {
        "netbox_proxbox/templates/netbox_proxbox/cluster/cluster_summary.html": "summary_rows",
        "netbox_proxbox/templates/netbox_proxbox/inc/vm_proxmox_card.html": "rows",
        "netbox_proxbox/templates/netbox_proxbox/inc/vm_proxmox_intent_card.html": "rows",
        "netbox_proxbox/templates/netbox_proxbox/vm_proxmox_config.html": "config_rows",
        "netbox_proxbox/templates/netbox_proxbox/vm_proxmox_ha.html": "ha_rows",
        "netbox_proxbox/templates/netbox_proxbox/vm_proxmox_cloudinit.html": "cloudinit_rows",
        "netbox_proxbox/templates/netbox_proxbox/inc/job_runtime_panel.html": "summary_rows",
        "netbox_proxbox/templates/netbox_proxbox/inc/ip_address_application_services.html": "service_rows",
    }
    for relative, rows in loop_templates.items():
        source = _read(relative)
        assert f"for row in {rows}" in source, relative
        assert "|safe" not in source, relative

    assert "Not configured" not in _read(
        "netbox_proxbox/templates/netbox_proxbox/cluster/cluster_summary.html"
    )
    assert "Stored SSH keys" not in _read(
        "netbox_proxbox/templates/netbox_proxbox/inc/vm_proxmox_card.html"
    )
