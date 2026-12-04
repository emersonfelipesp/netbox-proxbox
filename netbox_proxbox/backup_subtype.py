"""Normalize the backup ``subtype`` value that proxbox-api sends.

This module has no framework import, so the rule is testable in isolation.
The values mirror ``ProxmoxBackupSubtypeChoices``; a test keeps them equal.
"""

from __future__ import annotations


__all__ = ("BACKUP_SUBTYPE_VALUES", "normalize_backup_subtype")

BACKUP_SUBTYPE_VALUES = frozenset({"undefined", "lxc", "ct", "qemu", "vm"})

# proxbox-api sends the Proxmox content format in ``subtype`` from its
# single-VM backup sync. These two formats identify the guest type exactly.
_FORMAT_SUBTYPE_ALIASES = {"pbs-vm": "qemu", "pbs-ct": "lxc"}


def normalize_backup_subtype(value: object) -> object:
    """Return a ``subtype`` value that the choice field accepts.

    A value in the choice set is kept. A Proxmox Backup Server content format
    maps to its guest type. Any other value becomes ``undefined`` so that the
    backup row is written instead of rejected. ``None`` stays ``None``.
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in BACKUP_SUBTYPE_VALUES:
        return text
    return _FORMAT_SUBTYPE_ALIASES.get(text, "undefined")
