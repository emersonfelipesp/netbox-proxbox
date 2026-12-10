/*
 * Field-level disclosure for the Proxmox endpoint SSH credential controls.
 *
 * The SSH settings tab and the endpoint add/edit form render the same controls.
 * Only the fields that apply to the selected credential source, storage, and
 * authentication method are shown:
 *   - Application service and storage: source is "application service".
 *   - Existing OpenBao credential: that source with "select existing" storage.
 *   - Username and authentication method: every source except "reuse endpoint".
 *   - Password or private key: the one that matches the authentication method,
 *     and neither when an existing OpenBao credential supplies the secret.
 *   - Clear checkboxes: every source except "reuse endpoint".
 * The source, port, and host-key fingerprint always stay visible.
 *
 * Rows are hidden with a CSS class, never by disabling inputs, so a hidden
 * non-secret field is still submitted unchanged and the server validates as
 * before. A row that holds a validation error always stays visible, and so does
 * a value the server acts on: a checked clear request, a selected application
 * service, or a selected OpenBao credential. A typed password or private key is
 * emptied when its row is hidden, so a secret the operator cannot see is never
 * submitted; an empty secret input means "keep the stored value". Without
 * scripting, or with an unknown source, every field stays visible.
 */
(function (root) {
  "use strict";

  var SOURCE_DEDICATED = "dedicated";
  var SOURCE_REUSE = "reuse_endpoint";
  var SOURCE_SERVICE = "service";
  var KNOWN_SOURCES = [SOURCE_DEDICATED, SOURCE_REUSE, SOURCE_SERVICE];
  var STORAGE_OPENBAO_EXISTING = "openbao_existing";
  var AUTH_KEY = "key";
  var AUTH_PASSWORD = "password";
  var HIDDEN_CLASS = "d-none";

  var SOURCE_ID = "id_ssh_credential_source";
  var STORAGE_ID = "id_ssh_storage";
  var AUTH_METHOD_ID = "id_ssh_auth_method";

  // kind: "secret" is emptied when hidden; "checkbox" and "selector" stay
  // visible while they hold a value, because the server acts on that value.
  var FIELDS = [
    { key: "service", id: "id_ssh_service", kind: "selector" },
    { key: "storage", id: STORAGE_ID, kind: "plain" },
    { key: "openbaoCredential", id: "id_openbao_credential", kind: "selector" },
    { key: "username", id: "id_ssh_username", kind: "plain" },
    { key: "authMethod", id: AUTH_METHOD_ID, kind: "plain" },
    { key: "password", id: "id_ssh_password", kind: "secret" },
    { key: "privateKey", id: "id_ssh_private_key", kind: "secret" },
    { key: "clearPassword", id: "id_clear_ssh_password", kind: "checkbox" },
    { key: "clearPrivateKey", id: "id_clear_ssh_private_key", kind: "checkbox" },
  ];

  function everything(visible) {
    var result = {};
    FIELDS.forEach(function (field) {
      result[field.key] = visible;
    });
    return result;
  }

  function computeVisibility(state) {
    if (KNOWN_SOURCES.indexOf(state.source) === -1) {
      return everything(true);
    }
    var service = state.source === SOURCE_SERVICE;
    var ownCredential = state.source !== SOURCE_REUSE;
    var existing = service && state.storage === STORAGE_OPENBAO_EXISTING;
    var typedSecret = ownCredential && !existing;
    return {
      service: service,
      storage: service,
      openbaoCredential: existing,
      username: ownCredential,
      authMethod: ownCredential,
      // An unknown method shows both inputs rather than hiding the right one.
      password: typedSecret && state.authMethod !== AUTH_KEY,
      privateKey: typedSecret && state.authMethod !== AUTH_PASSWORD,
      clearPassword: ownCredential,
      clearPrivateKey: ownCredential,
    };
  }

  function container(element, selector) {
    return element && element.closest ? element.closest(selector) : null;
  }

  function valueOf(element) {
    return element ? element.value : "";
  }

  function hasError(row) {
    return (
      row.classList.contains("has-errors") ||
      Boolean(row.querySelector(".is-invalid, .text-danger"))
    );
  }

  function holdsActedOnValue(field, element) {
    if (field.kind === "checkbox") {
      return Boolean(element.checked);
    }
    return field.kind === "selector" && Boolean(element.value);
  }

  function failsConstraint(element) {
    return Boolean(
      element.willValidate &&
        typeof element.checkValidity === "function" &&
        !element.checkValidity()
    );
  }

  // Returns true when the hidden control would block browser submission.
  function applyField(doc, field, wanted) {
    var element = doc.getElementById(field.id);
    var row = container(element, ".row");
    if (!row) {
      return false;
    }
    var show = wanted || hasError(row) || holdsActedOnValue(field, element);
    if (!show && field.kind === "secret" && element.value) {
      element.value = "";
    }
    row.classList.toggle(HIDDEN_CLASS, !show);
    return !show && failsConstraint(element);
  }

  function sync(doc) {
    var source = doc.getElementById(SOURCE_ID);
    if (!source) {
      return;
    }
    var visible = computeVisibility({
      source: source.value,
      storage: valueOf(doc.getElementById(STORAGE_ID)),
      authMethod: valueOf(doc.getElementById(AUTH_METHOD_ID)),
    });
    var blocked = false;
    FIELDS.forEach(function (field) {
      if (applyField(doc, field, visible[field.key])) {
        blocked = true;
      }
    });
    // A hidden control keeps its HTML constraints and would refuse submission
    // for a reason the operator cannot see; the server validates instead. This
    // only ever switches browser validation off, so it composes with the
    // section-level script that owns the flag on the add/edit form.
    var form = container(source, "form");
    if (form && blocked) {
      form.noValidate = true;
    }
  }

  function init(doc) {
    var run = function () {
      sync(doc);
    };
    doc.addEventListener("change", run);
    doc.addEventListener("htmx:afterSettle", run);
    if (doc.readyState === "loading") {
      doc.addEventListener("DOMContentLoaded", run);
    } else {
      run();
    }
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { computeVisibility: computeVisibility, sync: sync };
  } else if (root && root.document) {
    init(root.document);
  }
})(typeof window !== "undefined" ? window : undefined);
