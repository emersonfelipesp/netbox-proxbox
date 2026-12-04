"""Shared value filtering for server-rendered Proxbox rows."""

from __future__ import annotations


def has_display_value(value: object) -> bool:
    """Return whether a value represents recorded UI data.

    ``False`` and numeric zero are recorded values. Nulls, blank strings, and
    empty collections are not.
    """
    if value is None:
        return False
    if isinstance(value, (str, bytes, list, tuple, dict, set, frozenset)):
        return bool(value)
    return True


def populated_rows(
    rows: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Return only rows whose ``value`` contains recorded data."""
    return [row for row in rows if has_display_value(row.get("value"))]
