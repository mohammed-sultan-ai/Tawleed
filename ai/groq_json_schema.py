"""Groq strict-JSON-Schema response contract, kept inline for provider compatibility."""


def _object(properties: dict, required: list[str]) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def build_analysis_json_schema() -> dict:
    string = {"type": "string"}
    boolean = {"type": "boolean"}
    strings = {"type": "array", "items": string}

    column = _object(
        {
            "name": string,
            "display_name_ar": string,
            "sql_type": {
                "type": "string",
                "enum": ["INTEGER", "REAL", "TEXT", "BOOLEAN", "DATE", "DATETIME", "TIME", "BLOB", "UNKNOWN"],
            },
            "nullable": boolean,
            "primary_key": boolean,
            "unique": boolean,
            "foreign_key_table": string,
            "foreign_key_column": string,
            "description_ar": string,
            "source": {"type": "string", "enum": ["explicit", "inferred"]},
        },
        [
            "name", "display_name_ar", "sql_type", "nullable", "primary_key", "unique",
            "foreign_key_table", "foreign_key_column", "description_ar", "source",
        ],
    )

    table = _object(
        {
            "name": string,
            "display_name_ar": string,
            "purpose_ar": string,
            "is_join_table": boolean,
            "source": {"type": "string", "enum": ["explicit", "inferred"]},
            "columns": {"type": "array", "items": column},
        },
        ["name", "display_name_ar", "purpose_ar", "is_join_table", "source", "columns"],
    )

    relationship = _object(
        {
            "source_table": string,
            "source_column": string,
            "target_table": string,
            "target_column": string,
            "cardinality": {"type": "string", "enum": ["many_to_one", "one_to_one"]},
            "description_ar": string,
            "source": {"type": "string", "enum": ["explicit", "inferred"]},
        },
        ["source_table", "source_column", "target_table", "target_column", "cardinality", "description_ar", "source"],
    )

    business_rule = _object(
        {
            "rule_type": {
                "type": "string",
                "enum": [
                    "not_negative", "positive", "date_after", "date_before_or_equal",
                    "unique_combination", "minimum_related_records", "maximum_related_records",
                    "copy_from_parent", "same_owner_relationship", "other",
                ],
            },
            "table": string,
            "column": string,
            "related_table": string,
            "related_column": string,
            "via_fk": string,
            "limit": {"type": ["integer", "null"]},
            "expression": string,
            "description_ar": string,
            "source": {"type": "string", "enum": ["explicit", "inferred"]},
        },
        ["rule_type", "table", "column", "related_table", "related_column", "via_fk", "limit", "expression", "description_ar", "source"],
    )

    edge_case = _object(
        {
            "category": {
                "type": "string",
                "enum": ["boundary", "invalid_input", "relationship", "temporal", "duplicate", "missing_data", "business_rule"],
            },
            "description_ar": string,
            "expected_behavior_ar": string,
            "is_valid": boolean,
        },
        ["category", "description_ar", "expected_behavior_ar", "is_valid"],
    )

    improvement_suggestion = _object(
        {
            "suggestion_id": string,
            "category": {"type": "string", "enum": ["integrity", "consistency", "performance", "normalization", "clarity", "other"]},
            "priority": {"type": "string", "enum": ["low", "medium", "high"]},
            "title_ar": string,
            "issue_ar": string,
            "benefit_ar": string,
            "recommendation_ar": string,
            "affected_objects": strings,
            "requires_schema_change": boolean,
        },
        ["suggestion_id", "category", "priority", "title_ar", "issue_ar", "benefit_ar", "recommendation_ar", "affected_objects", "requires_schema_change"],
    )

    source_alignment = _object(
        {
            "status": {
                "type": "string",
                "enum": ["not_applicable", "aligned", "partial_mismatch", "fundamental_mismatch", "uncertain"],
            },
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "summary_ar": string,
            "description_scope": strings,
            "sql_scope": strings,
            "differences": strings,
        },
        ["status", "confidence", "summary_ar", "description_scope", "sql_scope", "differences"],
    )

    return _object(
        {
            "system_name": {
                "type": "string",
                "description": (
                    "اسم عربي موجز وواضح للنظام مستمد من وصف المستخدم أو من أسماء الجداول عند تقديم SQL فقط. "
                    "هذا الحقل إلزامي ويجب ألا يكون فارغاً. إذا تعذر تحديد اسم أدق فاستخدم: نظام قاعدة البيانات."
                ),
            },
            "summary_ar": string,
            "source_alignment": source_alignment,
            "improvement_suggestions": {"type": "array", "items": improvement_suggestion},
            "assumptions": strings,
            "tables": {"type": "array", "items": table},
            "relationships": {"type": "array", "items": relationship},
            "business_rules": {"type": "array", "items": business_rule},
            "edge_cases": {"type": "array", "items": edge_case},
        },
        [
            "system_name", "summary_ar", "source_alignment", "improvement_suggestions", "assumptions",
            "tables", "relationships", "business_rules", "edge_cases",
        ],
    )
