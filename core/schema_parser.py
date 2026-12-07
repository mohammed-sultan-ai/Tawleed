"""SQL DDL parsing with SQLGlot.

Unsupported SQL features are reported explicitly and never silently ignored.
"""

from __future__ import annotations

import re
from typing import Any

import sqlglot
from sqlglot import exp

from .schema_models import (
    CheckConstraint,
    ColumnDef,
    ColumnKind,
    DatabaseSchema,
    ForeignKey,
    PrimaryKey,
    TableSchema,
    UniqueConstraint,
)

_QUOTES = "`\"'[] "


def _ident(name: str) -> str:
    """Return a clean identifier from a possibly quoted/qualified SQL name."""
    value = str(name).strip()
    if "." in value:
        value = value.split(".")[-1]
    return value.strip(_QUOTES)


def _node_name(node: Any) -> str:
    if isinstance(node, exp.Table):
        return _ident(node.name)
    if isinstance(node, exp.Column):
        return _ident(node.name)
    if isinstance(node, exp.Identifier):
        return _ident(node.this)
    return _ident(getattr(node, "this", node))


def _sql(node: Any) -> str:
    try:
        return node.sql(dialect="sqlite")
    except Exception:  # pragma: no cover - defensive for unusual AST nodes
        return str(node)


def _classify_type(sql_type: str) -> ColumnKind:
    t = sql_type.lower()
    if any(token in t for token in ("bool",)):
        return ColumnKind.BOOLEAN
    if any(token in t for token in ("timestamp", "datetime")):
        return ColumnKind.DATETIME
    if "date" in t:
        return ColumnKind.DATE
    if "time" in t:
        return ColumnKind.TIME
    if any(token in t for token in ("int", "serial")):
        return ColumnKind.INTEGER
    if any(token in t for token in ("decimal", "numeric", "real", "double", "float", "money")):
        return ColumnKind.DECIMAL
    if any(token in t for token in ("char", "text", "clob", "string", "enum")):
        return ColumnKind.TEXT
    if any(token in t for token in ("blob", "binary", "bytes")):
        return ColumnKind.BLOB
    return ColumnKind.UNKNOWN


def _max_length(sql_type: str) -> int | None:
    match = re.search(r"\(\s*(\d+)\s*(?:,|\))", sql_type)
    return int(match.group(1)) if match else None


def _strip_constraint_name(text: str) -> tuple[str | None, str]:
    match = re.match(r"^\s*CONSTRAINT\s+([`\"\[\]\w]+)\s+(.*)$", text, flags=re.I | re.S)
    if not match:
        return None, text.strip()
    return _ident(match.group(1)), match.group(2).strip()


def _split_name_list(text: str) -> list[str]:
    return [_ident(part) for part in text.split(",") if part.strip()]


def _check_columns(expression: str, available: list[str]) -> list[str]:
    tokens = {token.lower() for token in re.findall(r"\b\w+\b", expression)}
    return [name for name in available if name.lower() in tokens]


def _referential_action(text: str, action: str) -> str | None:
    match = re.search(rf"\bON\s+{action}\s+(CASCADE|RESTRICT|SET\s+NULL|NO\s+ACTION|SET\s+DEFAULT)", text, re.I)
    return re.sub(r"\s+", " ", match.group(1)).upper() if match else None


def _parse_references(text: str, column: str, name: str | None = None) -> ForeignKey | None:
    match = re.search(r"\bREFERENCES\s+([`\"\[\]\w.]+)\s*(?:\(([^)]*)\))?", text, flags=re.I | re.S)
    if not match:
        return None
    return ForeignKey(
        column=_ident(column),
        referenced_table=_ident(match.group(1)),
        referenced_column=_ident(match.group(2)) if match.group(2) else "",
        on_delete=_referential_action(text, "DELETE"),
        on_update=_referential_action(text, "UPDATE"),
        name=name,
    )


def _parse_inline_constraints(
    text: str,
    column: str,
    table: TableSchema,
    pk_columns: list[str],
) -> None:
    col = table.column(column)
    if col is None:
        return
    upper = text.upper()
    if "NOT NULL" in upper:
        col.nullable = False
    if "PRIMARY KEY" in upper:
        col.is_primary_key = True
        col.nullable = False
        if column not in pk_columns:
            pk_columns.append(column)
    if "AUTOINCREMENT" in upper or "AUTO_INCREMENT" in upper:
        col.is_autoincrement = True
    if re.search(r"\bUNIQUE\b", upper):
        col.unique = True
    default = re.search(r"\bDEFAULT\s+(.+)$", text, flags=re.I | re.S)
    if default:
        col.default = default.group(1).strip().rstrip(";").strip()
    check = re.search(r"\bCHECK\s*\((.*)\)", text, flags=re.I | re.S)
    if check:
        expression = check.group(1).strip()
        col.check_expressions.append(expression)
        table.check_constraints.append(
            CheckConstraint(expression=expression, columns=_check_columns(expression, table.column_names))
        )
    fk = _parse_references(text, column)
    if fk:
        col.foreign_key = fk
        table.foreign_keys.append(fk)
    if "GENERATED" in upper or "COLLATE" in upper:
        table_checks = table.check_constraints
        _ = table_checks  # keep the AST simple; explicitly flag below via caller


def _parse_table_constraint(text: str, table: TableSchema, pk_columns: list[str]) -> None:
    name, body = _strip_constraint_name(text)
    upper = body.upper()

    if upper.startswith("PRIMARY KEY"):
        match = re.search(r"PRIMARY\s+KEY\s*\(([^)]*)\)", body, flags=re.I | re.S)
        if match:
            for column in _split_name_list(match.group(1)):
                if column not in pk_columns:
                    pk_columns.append(column)
                found = table.column(column)
                if found:
                    found.is_primary_key = True
                    found.nullable = False
        return

    if upper.startswith("FOREIGN KEY"):
        match = re.search(
            r"FOREIGN\s+KEY\s*\(([^)]*)\)\s*REFERENCES\s+([`\"\[\]\w.]+)\s*\(([^)]*)\)",
            body,
            flags=re.I | re.S,
        )
        if match:
            local_cols = _split_name_list(match.group(1))
            ref_cols = _split_name_list(match.group(3))
            for index, local_col in enumerate(local_cols):
                ref_col = ref_cols[index] if index < len(ref_cols) else ""
                fk = ForeignKey(
                    column=local_col,
                    referenced_table=_ident(match.group(2)),
                    referenced_column=ref_col,
                    on_delete=_referential_action(body, "DELETE"),
                    on_update=_referential_action(body, "UPDATE"),
                    name=name,
                    is_composite=len(local_cols) > 1,
                )
                table.foreign_keys.append(fk)
                found = table.column(local_col)
                if found:
                    found.foreign_key = fk
        else:
            # REFERENCES without an explicit column list: resolved after all tables are parsed.
            match2 = re.search(
                r"FOREIGN\s+KEY\s*\(([^)]*)\)\s*REFERENCES\s+([`\"\[\]\w.]+)",
                body,
                flags=re.I | re.S,
            )
            if match2:
                for local_col in _split_name_list(match2.group(1)):
                    fk = ForeignKey(
                        column=local_col,
                        referenced_table=_ident(match2.group(2)),
                        referenced_column="",
                        on_delete=_referential_action(body, "DELETE"),
                        on_update=_referential_action(body, "UPDATE"),
                        name=name,
                        is_composite=len(_split_name_list(match2.group(1))) > 1,
                    )
                    table.foreign_keys.append(fk)
                    found = table.column(local_col)
                    if found:
                        found.foreign_key = fk
        return

    if upper.startswith("UNIQUE"):
        match = re.search(r"\bUNIQUE\s*\(([^)]*)\)", body, flags=re.I | re.S)
        if match:
            columns = _split_name_list(match.group(1))
            table.unique_constraints.append(UniqueConstraint(name=name, columns=columns))
            for column in columns:
                if len(columns) == 1:
                    found = table.column(column)
                    if found:
                        found.unique = True
        return

    if "CHECK" in upper:
        match = re.search(r"\bCHECK\s*\((.*)\)", body, flags=re.I | re.S)
        if match:
            expression = match.group(1).strip()
            table.check_constraints.append(
                CheckConstraint(name=name, expression=expression, columns=_check_columns(expression, table.column_names))
            )
            for col in table.columns:
                if col.name.lower() in {c.lower() for c in _check_columns(expression, table.column_names)}:
                    col.check_expressions.append(expression)
        return

    raise ValueError(f"Table-level constraint not recognised: {body[:120]}")


def _parse_create_table(statement: exp.Create, schema: DatabaseSchema) -> None:
    target = statement.this
    if isinstance(target, exp.Schema):
        table_name = _node_name(target.this)
        items = list(target.expressions)
    elif isinstance(target, exp.Table):
        table_name = _node_name(target)
        items = []
        schema.unsupported_features.append(f"CREATE TABLE {table_name} AS SELECT ( CTAS غير مدعوم )")
    else:
        schema.unsupported_features.append("CREATE TABLE بصيغة غير متوقعة")
        return

    table = TableSchema(name=table_name)
    pk_columns: list[str] = []
    deferred: list[str] = []

    for item in items:
        if isinstance(item, exp.ColumnDef):
            column_name = _node_name(item.this)
            kind_node = item.args.get("kind")
            sql_type = _sql(kind_node) if kind_node is not None else "TEXT"
            column = ColumnDef(
                name=column_name,
                sql_type=sql_type,
                kind=_classify_type(sql_type),
                max_length=_max_length(sql_type),
            )
            table.columns.append(column)
            for constraint in item.args.get("constraints") or []:
                text = _sql(constraint)
                _parse_inline_constraints(text, column_name, table, pk_columns)
                upper = text.upper()
                if "GENERATED" in upper or "COLLATE" in upper:
                    feature = f"{table_name}.{column_name}: {text[:100]}"
                    if feature not in deferred:
                        deferred.append(feature)
            continue

        text = _sql(item)
        try:
            _parse_table_constraint(text, table, pk_columns)
        except ValueError as exc:
            schema.unsupported_features.append(f"{table_name}: {exc}")

    for table_name_key, feature in ((table_name, f) for f in deferred):
        schema.parse_warnings.append(f"{table_name_key}: ميزة عمود غير مطبّقة بالكامل: {feature}")

    if pk_columns:
        table.primary_key = PrimaryKey(columns=pk_columns)
        for column in table.columns:
            if column.name in pk_columns:
                column.is_primary_key = True
                column.nullable = False

    if table_name in schema.tables:
        schema.parse_warnings.append(f"جدول مكرر: {table_name} — تم الاحتفاظ بالتعريف الأول")
        return

    schema.tables[table_name] = table
    try:
        schema.sqlite_ddl.append(statement.sql(dialect="sqlite"))
    except Exception as exc:  # pragma: no cover - defensive
        schema.unsupported_features.append(f"تعذّر تحويل DDL إلى SQLite: {exc}")


def _resolve_references(schema: DatabaseSchema) -> None:
    for table in schema.tables.values():
        for fk in table.foreign_keys:
            if fk.is_composite:
                schema.parse_warnings.append(
                    f"{table.name}.{fk.column}: العلاقة جزء من مفتاح خارجي مركب؛ لا يمكن تسطيحها إلى علاقة عمود منفرد بأمان."
                )
                continue
            parent_name = next(
                (name for name in schema.tables if name.casefold() == fk.referenced_table.casefold()),
                None,
            )
            if parent_name is not None:
                fk.referenced_table = parent_name
            parent = schema.tables.get(parent_name) if parent_name else None
            if fk.referenced_column and parent is not None:
                referenced = parent.column(fk.referenced_column)
                if referenced is not None:
                    fk.referenced_column = referenced.name
                continue
            if fk.referenced_column:
                continue
            if not parent:
                schema.parse_warnings.append(
                    f"{table.name}.{fk.column}: الجدول المرجع '{fk.referenced_table}' غير موجود في المخطط"
                )
                continue
            if parent.primary_key and len(parent.primary_key.columns) == 1:
                fk.referenced_column = parent.primary_key.columns[0]
            elif parent.primary_key and len(parent.primary_key.columns) > 1:
                schema.parse_warnings.append(
                    f"{table.name}.{fk.column}: الجدول الأب '{parent.name}' يملك مفتاحًا أساسيًا مركبًا؛ "
                    "يلزم تعريف العلاقة المركبة كاملة ولا يمكن تخمين عمود منفرد."
                )
            else:
                schema.parse_warnings.append(
                    f"{table.name}.{fk.column}: لا يوجد مفتاح أساسي منفرد في '{parent.name}' لتحديد العمود المرجعي تلقائيًا."
                )
            child = table.column(fk.column)
            if child:
                child.foreign_key = fk


def _is_create_table_statement(statement: Any) -> bool:
    """Recognize CREATE TABLE even when SQLGlot omits its default kind value.

    SQLGlot versions/dialects may represent the omitted CREATE kind as None.
    A normal CREATE TABLE with an explicit column schema is still unambiguous;
    CTAS is excluded separately and other explicit CREATE kinds remain rejected.
    """
    if not isinstance(statement, exp.Create):
        return False

    kind = statement.args.get("kind")
    kind_value = getattr(kind, "value", None) or getattr(kind, "name", None) or kind
    normalized_kind = str(kind_value or "").strip().upper()
    if normalized_kind:
        return normalized_kind == "TABLE"

    target = statement.this
    return isinstance(target, exp.Schema) and statement.args.get("as") is None


def parse_schema(sql: str, dialect: str | None = None) -> DatabaseSchema:
    """Parse SQL DDL into a :class:`DatabaseSchema` using SQLGlot."""
    schema = DatabaseSchema(source_sql=sql)
    try:
        statements = sqlglot.parse(sql, read=dialect)
    except Exception as exc:
        schema.unsupported_features.append(f"تعذّر تحليل SQL: {exc}")
        return schema

    for statement in statements:
        if statement is None:
            continue
        if _is_create_table_statement(statement):
            if statement.args.get("as") is not None:
                schema.unsupported_features.append(f"CREATE TABLE AS SELECT في {_node_name(statement.this)} غير مدعوم")
                continue
            _parse_create_table(statement, schema)
        else:
            preview = statement.sql(dialect="sqlite")[:160]
            schema.unsupported_features.append(f"عبارة SQL غير مدعومة: {preview}")

    _resolve_references(schema)
    for table in schema.tables.values():
        for column in table.columns:
            if column.kind == ColumnKind.UNKNOWN:
                schema.parse_warnings.append(
                    f"{table.name}.{column.name}: نوع '{column.sql_type}' غير مصنّف — سيُعامل كنص"
                )
    return schema
