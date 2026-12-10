"""Behaviour and wiring tests for the SSH credential field disclosure script.

The script is driven under Node with a minimal fake DOM. Node is a required CI
tool, so a missing binary fails rather than skips. The expected visibility
matrix is written out by hand from the operator contract in
``docs/configuration/proxmox-endpoint-form.md``; it is never derived from the
script under test.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = REPO_ROOT / "netbox_proxbox"
SCRIPT_NAME = "netbox_proxbox/js/ssh-credential-fields.js"
SCRIPT = PACKAGE / "static" / SCRIPT_NAME
TEMPLATES = PACKAGE / "templates" / "netbox_proxbox"

# Field key -> DOM id of its control, as rendered by the Django form.
FIELD_IDS = {
    "service": "id_ssh_service",
    "storage": "id_ssh_storage",
    "openbaoCredential": "id_openbao_credential",
    "username": "id_ssh_username",
    "authMethod": "id_ssh_auth_method",
    "password": "id_ssh_password",
    "privateKey": "id_ssh_private_key",
    "clearPassword": "id_clear_ssh_password",
    "clearPrivateKey": "id_clear_ssh_private_key",
}
ALL_FIELDS = frozenset(FIELD_IDS)

_HARNESS = r"""
const { computeVisibility, sync } = require(process.argv[1]);
const scenario = JSON.parse(process.argv[2]);
const fieldIds = JSON.parse(process.argv[3]);

function makeRow(hasErrorClass, hasErrorChild) {
  const names = new Set(hasErrorClass ? ["has-errors"] : []);
  return {
    classList: {
      toggle(name, force) { if (force) names.add(name); else names.delete(name); },
      contains: (name) => names.has(name),
    },
    querySelector: () => (hasErrorChild ? {} : null),
  };
}

const form = { noValidate: false };
const elements = {};
const rows = {};

function control(id, state, row) {
  return {
    value: state.value || "",
    checked: Boolean(state.checked),
    willValidate: true,
    checkValidity: () => !state.invalid,
    closest: (selector) => (selector === "form" ? form : row),
  };
}

elements.id_ssh_credential_source = control(
  "id_ssh_credential_source", { value: scenario.source }, makeRow(false, false)
);
for (const [key, id] of Object.entries(fieldIds)) {
  const state = (scenario.fields || {})[key] || {};
  rows[key] = makeRow(Boolean(state.errorClass), Boolean(state.errorChild));
  elements[id] = control(id, state, rows[key]);
}
elements.id_ssh_storage.value = scenario.storage || "";
elements.id_ssh_auth_method.value = scenario.authMethod || "";
for (const id of scenario.omit || []) delete elements[id];

sync({ getElementById: (id) => elements[id] || null });

const shown = {};
const values = {};
for (const [key, id] of Object.entries(fieldIds)) {
  shown[key] = !rows[key].classList.contains("d-none");
  values[key] = elements[id] ? elements[id].value : null;
}
console.log(JSON.stringify({
  pure: computeVisibility({
    source: scenario.source,
    storage: scenario.storage || "",
    authMethod: scenario.authMethod || "",
  }),
  shown,
  values,
  noValidate: form.noValidate,
}));
"""


@pytest.fixture
def script_copy(tmp_path: Path) -> Path:
    """Copy the script as CommonJS so an enclosing ESM package cannot change it."""
    copy = tmp_path / "ssh-credential-fields.cjs"
    copy.write_text(SCRIPT.read_text())
    return copy


def _run(script: Path, **scenario: object) -> dict:
    node = shutil.which("node")
    assert node, "Node is required to run the SSH credential field script tests"
    completed = subprocess.run(
        [
            node,
            "-e",
            _HARNESS,
            str(script),
            json.dumps(scenario),
            json.dumps(FIELD_IDS),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return json.loads(completed.stdout)


def _shown(result: dict) -> set[str]:
    return {key for key, visible in result["shown"].items() if visible}


# (source, storage, auth method) -> fields the operator must see.
_OWN_CREDENTIAL = {"username", "authMethod", "clearPassword", "clearPrivateKey"}
_SERVICE_CHAIN = {"service", "storage"}
VISIBILITY_MATRIX = [
    ("dedicated", "", "password", _OWN_CREDENTIAL | {"password"}),
    ("dedicated", "", "key", _OWN_CREDENTIAL | {"privateKey"}),
    ("reuse_endpoint", "", "password", set()),
    ("reuse_endpoint", "", "key", set()),
    (
        "service",
        "legacy_encrypted",
        "password",
        _OWN_CREDENTIAL | _SERVICE_CHAIN | {"password"},
    ),
    (
        "service",
        "legacy_encrypted",
        "key",
        _OWN_CREDENTIAL | _SERVICE_CHAIN | {"privateKey"},
    ),
    (
        "service",
        "openbao_new",
        "key",
        _OWN_CREDENTIAL | _SERVICE_CHAIN | {"privateKey"},
    ),
    (
        "service",
        "openbao_existing",
        "password",
        _OWN_CREDENTIAL | _SERVICE_CHAIN | {"openbaoCredential"},
    ),
    (
        "service",
        "openbao_existing",
        "key",
        _OWN_CREDENTIAL | _SERVICE_CHAIN | {"openbaoCredential"},
    ),
    # A storage value left over from another source never changes the answer.
    ("dedicated", "openbao_existing", "key", _OWN_CREDENTIAL | {"privateKey"}),
]


@pytest.mark.parametrize(
    ("source", "storage", "auth_method", "expected"), VISIBILITY_MATRIX
)
def test_only_the_applicable_fields_are_shown(
    script_copy: Path,
    source: str,
    storage: str,
    auth_method: str,
    expected: set[str],
) -> None:
    result = _run(script_copy, source=source, storage=storage, authMethod=auth_method)
    assert _shown(result) == expected
    assert {key for key, visible in result["pure"].items() if visible} == expected


def test_matrix_names_every_field_the_script_controls(script_copy: Path) -> None:
    result = _run(script_copy, source="dedicated", authMethod="key")
    assert set(result["pure"]) == ALL_FIELDS


def test_an_unknown_source_leaves_every_field_visible(script_copy: Path) -> None:
    result = _run(script_copy, source="future_source", authMethod="password")
    assert _shown(result) == ALL_FIELDS


def test_an_unknown_auth_method_shows_both_secret_inputs(script_copy: Path) -> None:
    result = _run(script_copy, source="dedicated", authMethod="certificate")
    assert {"password", "privateKey"} <= _shown(result)


@pytest.mark.parametrize("marker", ["errorClass", "errorChild"])
def test_a_field_with_a_validation_error_is_never_hidden(
    script_copy: Path, marker: str
) -> None:
    result = _run(
        script_copy,
        source="reuse_endpoint",
        authMethod="key",
        fields={"username": {marker: True, "value": "root"}},
    )
    assert _shown(result) == {"username"}


def test_a_checked_clear_request_is_never_hidden(script_copy: Path) -> None:
    result = _run(
        script_copy,
        source="reuse_endpoint",
        authMethod="key",
        fields={"clearPassword": {"checked": True}},
    )
    assert _shown(result) == {"clearPassword"}


@pytest.mark.parametrize("field", ["service", "openbaoCredential"])
def test_a_selector_the_server_acts_on_stays_visible_while_set(
    script_copy: Path, field: str
) -> None:
    result = _run(
        script_copy,
        source="dedicated",
        authMethod="key",
        fields={field: {"value": "7"}},
    )
    assert field in _shown(result)
    assert result["values"][field] == "7"


def test_a_hidden_secret_is_emptied_so_it_is_never_submitted(script_copy: Path) -> None:
    result = _run(
        script_copy,
        source="dedicated",
        authMethod="key",
        fields={
            "password": {"value": "stale-password"},
            "privateKey": {"value": "key-material"},
        },
    )
    assert "password" not in _shown(result)
    assert result["values"]["password"] == ""
    assert result["values"]["privateKey"] == "key-material"


def test_both_secrets_are_emptied_when_an_existing_credential_supplies_them(
    script_copy: Path,
) -> None:
    result = _run(
        script_copy,
        source="service",
        storage="openbao_existing",
        authMethod="key",
        fields={
            "password": {"value": "typed"},
            "privateKey": {"value": "typed-key"},
        },
    )
    assert result["values"]["password"] == ""
    assert result["values"]["privateKey"] == ""


def test_a_secret_with_a_validation_error_keeps_its_value(script_copy: Path) -> None:
    result = _run(
        script_copy,
        source="dedicated",
        authMethod="key",
        fields={"password": {"value": "typed", "errorChild": True}},
    )
    assert "password" in _shown(result)
    assert result["values"]["password"] == "typed"


def test_hidden_non_secret_values_are_submitted_unchanged(script_copy: Path) -> None:
    result = _run(
        script_copy,
        source="reuse_endpoint",
        authMethod="password",
        storage="legacy_encrypted",
        fields={"username": {"value": "root"}},
    )
    assert "username" not in _shown(result)
    assert result["values"]["username"] == "root"
    assert result["values"]["authMethod"] == "password"
    assert result["values"]["storage"] == "legacy_encrypted"


def test_browser_validation_is_switched_off_only_for_a_hidden_invalid_control(
    script_copy: Path,
) -> None:
    hidden_invalid = _run(
        script_copy,
        source="reuse_endpoint",
        authMethod="key",
        fields={"username": {"invalid": True}},
    )
    assert hidden_invalid["noValidate"] is True

    visible_invalid = _run(
        script_copy,
        source="dedicated",
        authMethod="key",
        fields={"username": {"invalid": True}},
    )
    assert visible_invalid["noValidate"] is False

    all_valid = _run(script_copy, source="reuse_endpoint", authMethod="key")
    assert all_valid["noValidate"] is False


def test_a_missing_source_control_leaves_the_form_untouched(script_copy: Path) -> None:
    result = _run(
        script_copy,
        source="reuse_endpoint",
        authMethod="key",
        omit=["id_ssh_credential_source"],
        fields={"password": {"value": "typed"}},
    )
    assert _shown(result) == ALL_FIELDS
    assert result["values"]["password"] == "typed"


def test_absent_optional_controls_are_tolerated(script_copy: Path) -> None:
    result = _run(
        script_copy,
        source="service",
        storage="legacy_encrypted",
        authMethod="password",
        omit=[
            "id_openbao_credential",
            "id_clear_ssh_password",
            "id_clear_ssh_private_key",
        ],
    )
    assert result["shown"]["password"] is True
    assert result["shown"]["privateKey"] is False


def test_script_never_disables_a_control() -> None:
    source = SCRIPT.read_text()
    assert ".disabled" not in source
    assert "setAttribute" not in source


@pytest.mark.parametrize(
    "template_name",
    ["proxmoxendpoint_ssh_settings.html", "proxmoxendpoint_edit.html"],
)
def test_both_endpoint_forms_load_the_script(template_name: str) -> None:
    template = (TEMPLATES / template_name).read_text()
    assert "{% load static %}" in template
    assert f"<script src=\"{{% static '{SCRIPT_NAME}' %}}\"></script>" in template


def test_the_edit_form_loads_the_field_script_after_the_section_script() -> None:
    template = (TEMPLATES / "proxmoxendpoint_edit.html").read_text()
    section = template.index("netbox_proxbox/js/proxmox-endpoint-form.js")
    fields = template.index(SCRIPT_NAME)
    assert section < fields


def test_the_script_targets_the_ids_the_form_renders() -> None:
    """Every id the script looks up is a field of the shared SSH form mixin."""
    source = SCRIPT.read_text()
    form = (PACKAGE / "forms" / "proxmox.py").read_text()
    for dom_id in (*FIELD_IDS.values(), "id_ssh_credential_source"):
        assert f'"{dom_id}"' in source
        assert f'"{dom_id.removeprefix("id_")}"' in form
