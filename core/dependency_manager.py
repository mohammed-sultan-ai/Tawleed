"""Relationship and dependency management built on NetworkX."""

from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx

from .schema_models import DatabaseSchema


@dataclass
class DependencyAnalysis:
    order: list[str] = field(default_factory=list)
    cycles: list[list[str]] = field(default_factory=list)
    edges: list[tuple[str, str]] = field(default_factory=list)
    blocked_tables: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    graph: nx.DiGraph | None = None


def _canonical_table_name(schema: DatabaseSchema, name: str) -> str | None:
    target = str(name).casefold()
    return next((table_name for table_name in schema.tables if table_name.casefold() == target), None)


def _is_single_column_unique(table, column_name: str) -> bool:
    """Whether a column is a valid single-column parent key for an FK."""
    target = column_name.casefold()
    if table.primary_key and [name.casefold() for name in table.primary_key.columns] == [target]:
        return True
    column = table.column(column_name)
    if column is not None and column.unique:
        return True
    return any(
        len(constraint.columns) == 1 and constraint.columns[0].casefold() == target
        for constraint in table.unique_constraints
    )


def _audit_foreign_keys(schema: DatabaseSchema) -> tuple[set[str], list[str]]:
    """Reject FK shapes the single-column generator cannot safely represent."""
    blocked: set[str] = set()
    warnings: list[str] = []

    for child_name, child in schema.tables.items():
        seen_columns: dict[str, tuple[str, str]] = {}
        for fk in child.foreign_keys:
            local_column = child.column(fk.column)
            if local_column is None:
                blocked.add(child_name)
                warnings.append(
                    f"تم إيقاف توليد {child_name}: المفتاح الخارجي يشير إلى عمود تابع غير موجود ({fk.column})."
                )
                continue

            if fk.is_composite:
                blocked.add(child_name)
                warnings.append(
                    f"تم إيقاف توليد {child_name}: العلاقة المركبة التي تشمل {fk.column} "
                    "غير مدعومة حاليًا؛ المحرك لا يربط مكونات المفتاح المركب كوحدة واحدة."
                )
                continue

            parent_name = _canonical_table_name(schema, fk.referenced_table)
            if parent_name is None:
                blocked.add(child_name)
                warnings.append(
                    f"تم إيقاف توليد {child_name}: الجدول الأب '{fk.referenced_table}' غير موجود في المخطط."
                )
                continue

            parent = schema.tables[parent_name]
            fk.column = local_column.name
            fk.referenced_table = parent_name
            if not fk.referenced_column:
                blocked.add(child_name)
                warnings.append(
                    f"تم إيقاف توليد {child_name}.{fk.column}: لم يتم تحديد العمود المرجعي في الجدول الأب {parent_name}."
                )
                continue

            parent_column = parent.column(fk.referenced_column)
            if parent_column is None:
                blocked.add(child_name)
                warnings.append(
                    f"تم إيقاف توليد {child_name}.{fk.column}: العمود المرجعي "
                    f"{parent_name}.{fk.referenced_column} غير موجود."
                )
                continue

            fk.referenced_column = parent_column.name
            if not _is_single_column_unique(parent, parent_column.name):
                blocked.add(child_name)
                warnings.append(
                    f"تم إيقاف توليد {child_name}.{fk.column}: العمود المرجعي "
                    f"{parent_name}.{parent_column.name} ليس مفتاحًا أساسيًا أو UNIQUE منفردًا."
                )
                continue

            signature = (parent_name.casefold(), parent_column.name.casefold())
            local_key = local_column.name.casefold()
            previous = seen_columns.get(local_key)
            if previous is not None and previous != signature:
                blocked.add(child_name)
                warnings.append(
                    f"تم إيقاف توليد {child_name}: العمود {local_column.name} مرتبط بأكثر من علاقة خارجية متعارضة."
                )
                continue
            seen_columns[local_key] = signature

    return blocked, warnings


def _propagate_blocked_tables(graph: nx.DiGraph, initially_blocked: set[str]) -> set[str]:
    """Block descendants too; they cannot be generated without their parent rows."""
    blocked = set(initially_blocked)
    pending = list(initially_blocked)
    while pending:
        parent = pending.pop()
        for child in graph.successors(parent):
            if child not in blocked:
                blocked.add(child)
                pending.append(child)
    return blocked


def build_graph(schema: DatabaseSchema) -> nx.DiGraph:
    """Build a parent -> child graph using case-insensitive SQL identifiers."""
    graph = nx.DiGraph()
    graph.add_nodes_from(schema.tables)
    for table in schema.tables.values():
        for fk in table.foreign_keys:
            parent_name = _canonical_table_name(schema, fk.referenced_table)
            if parent_name is not None:
                graph.add_edge(parent_name, table.name)
    return graph

def _external_indegree(node: str, members: set[str], graph: nx.DiGraph) -> int:
    return sum(1 for parent in graph.predecessors(node) if parent not in members)


def analyze_dependencies(schema: DatabaseSchema) -> DependencyAnalysis:
    graph = build_graph(schema)
    analysis = DependencyAnalysis(
        edges=list(graph.edges()),
        cycles=[list(cycle) for cycle in nx.simple_cycles(graph)],
        graph=graph,
    )

    if not graph.nodes:
        return analysis

    invalid_fk_tables, fk_warnings = _audit_foreign_keys(schema)
    analysis.blocked_tables.update(invalid_fk_tables)
    analysis.warnings.extend(fk_warnings)

    condensation = nx.condensation(graph)
    for component in nx.topological_sort(condensation):
        members = set(condensation.nodes[component]["members"])
        ordered_members = sorted(members, key=lambda node: (_external_indegree(node, members, graph), node))
        analysis.order.extend(ordered_members)

    if analysis.cycles:
        analysis.warnings.append(
            f"تم اكتشاف {len(analysis.cycles)} دورة اعتماد: {analysis.cycles}. "
            "سيتم التعامل مع الدورات التي تسمح بمفاتيح مؤقتة NULL، "
            "وإيقاف الدورات التي لا يمكن حلها بأمان."
        )

    for cycle in analysis.cycles:
        members = set(cycle)
        unsafe_reasons: list[str] = []
        for parent, child in graph.edges():
            if parent not in members or child not in members:
                continue
            child_schema = schema.tables[child]
            parent_schema = schema.tables[parent]
            for fk in child_schema.foreign_keys:
                if fk.referenced_table != parent:
                    continue
                column = child_schema.column(fk.column)
                if column is not None and not column.nullable:
                    unsafe_reasons.append(f"{child}.{fk.column} غير قابل لـ NULL (NOT NULL)")
                # DeferredUpdate currently identifies the child row by one
                # integer PK and predicts the parent's integer PK as row_index+1.
                # Do not claim a cycle is safe when either assumption is false.
                child_pk = child_schema.primary_key.columns if child_schema.primary_key else []
                parent_pk = parent_schema.primary_key.columns if parent_schema.primary_key else []
                if len(child_pk) != 1:
                    unsafe_reasons.append(f"{child} لا يملك مفتاحًا أساسيًا بسيطًا")
                else:
                    child_pk_column = child_schema.column(child_pk[0])
                    if child_pk_column is None or child_pk_column.kind.value != "integer":
                        unsafe_reasons.append(f"مفتاح {child}.{child_pk[0]} ليس INTEGER")
                if len(parent_pk) != 1:
                    unsafe_reasons.append(f"{parent} لا يملك مفتاحًا أساسيًا بسيطًا")
                else:
                    parent_pk_column = parent_schema.column(parent_pk[0])
                    if (
                        parent_pk_column is None
                        or parent_pk_column.kind.value != "integer"
                        or fk.referenced_column != parent_pk[0]
                    ):
                        unsafe_reasons.append(
                            f"{child}.{fk.column} لا يشير مباشرةً إلى المفتاح INTEGER الأساسي في {parent}"
                        )
        if unsafe_reasons:
            analysis.blocked_tables.update(members)
            reason_text = "؛ ".join(dict.fromkeys(unsafe_reasons))
            analysis.warnings.append(
                f"الدورة {cycle} لا يمكن حلها بأمان بالتحديثات المؤجلة: {reason_text}. "
                "تم إيقاف توليد هذه الجداول بدل إنشاء روابط غير مضمونة."
            )
        else:
            analysis.warnings.append(
                f"الدورة {cycle} قابلة للمعالجة: تُدرج السجلات بمفاتيح مؤقتة NULL ثم تُحدَّث بعد اكتمال الإدراج."
            )

    previously_blocked = set(analysis.blocked_tables)
    analysis.blocked_tables = _propagate_blocked_tables(graph, analysis.blocked_tables)
    newly_blocked = analysis.blocked_tables - previously_blocked
    for table_name in sorted(newly_blocked):
        analysis.warnings.append(
            f"تم إيقاف توليد {table_name} لأنه يعتمد على جدول آخر تعذّر توليده بأمان."
        )

    return analysis
