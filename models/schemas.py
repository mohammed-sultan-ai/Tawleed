"""Predefined SQL templates and their optional, configurable business rules."""

from __future__ import annotations

from pathlib import Path
from typing import Any

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

MEDICAL_CLINIC_SQL = (_TEMPLATE_DIR / "medical_clinic.sql").read_text(encoding="utf-8")
ECOMMERCE_SQL = (_TEMPLATE_DIR / "ecommerce.sql").read_text(encoding="utf-8")

# Rules are template-specific and are never assumed for arbitrary user schemas.
MEDICAL_BUSINESS_RULES: dict[str, Any] = {
    "date_follows_parent": [
        {
            "table": "prescriptions",
            "column": "prescribed_date",
            "via_fk": "patient_id",
            "parent_column": "registration_date",
            "offset_days": [0, 45],
        },
        {
            "table": "appointments",
            "column": "appointment_date",
            "via_fk": "patient_id",
            "parent_column": "registration_date",
            "offset_days": [1, 90],
        },
    ]
}

ECOMMERCE_BUSINESS_RULES: dict[str, Any] = {
    "date_follows_parent": [
        {
            "table": "orders",
            "column": "shipping_date",
            "self_column": "order_date",
            "offset_days": [1, 7],
        }
    ],
    "copy_from_parent": [
        {
            "table": "order_items",
            "column": "unit_price",
            "via_fk": "product_id",
            "parent_column": "price",
        }
    ],
}

TEMPLATES: dict[str, dict[str, Any]] = {
    "medical_clinic": {
        "label": "قاعدة بيانات عيادة طبية",
        "description": "مرضى، أطباء، وصفات ومواعيد مع علاقات ومفاتيح خارجية.",
        "sql": MEDICAL_CLINIC_SQL,
        "business_rules": MEDICAL_BUSINESS_RULES,
    },
    "ecommerce": {
        "label": "قاعدة بيانات تجارة إلكترونية",
        "description": "عملاء، منتجات، طلبات وعناصر طلبات مع قيود UNIQUE وCHECK.",
        "sql": ECOMMERCE_SQL,
        "business_rules": ECOMMERCE_BUSINESS_RULES,
    },
}


def load_template_sql(key: str) -> str:
    return TEMPLATES[key]["sql"]


def business_rules_for(key: str) -> dict[str, Any]:
    return TEMPLATES.get(key, {}).get("business_rules", {})
