"""Utilities for materializing temporary nullable foreign keys used in cycles."""

from __future__ import annotations

from typing import Any, Iterable


def materialize_deferred_updates(
    records: dict[str, list[dict[str, Any]]],
    deferred_updates: Iterable[Any],
) -> dict[str, list[dict[str, Any]]]:
    """Return copied rows with deferred FK values applied.

    Generation temporarily leaves nullable FK columns empty so cyclic tables can
    be inserted in SQLite. Exports and UI previews need the final logical rows.
    Each update must identify exactly one row by its primary key; ambiguity or a
    missing target is an error rather than a silent partial export.
    """
    materialized = {
        table: [dict(row) for row in rows]
        for table, rows in records.items()
    }
    for update in deferred_updates:
        table_name = update.table
        rows = materialized.get(table_name, [])
        matches = [
            row for row in rows
            if row.get(update.primary_key_column) == update.primary_key_value
        ]
        if len(matches) != 1:
            raise ValueError(
                "تعذر تطبيق تحديث مفتاح خارجي مؤجل بأمان: "
                f"{table_name}.{update.primary_key_column}="
                f"{update.primary_key_value!r} طابق {len(matches)} سجلًا بدل سجل واحد."
            )
        if update.column not in matches[0]:
            raise ValueError(
                f"عمود التحديث المؤجل غير موجود: {table_name}.{update.column}."
            )
        matches[0][update.column] = update.value
    return materialized
