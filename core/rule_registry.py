"""Rule registry: type-aware, name-aware, column-aware value generation.

No LLM, network call or cloud service is involved. Rules are ordinary Python
functions combined with Faker providers and NumPy distributions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable

from faker import Faker

from .schema_models import ColumnDef, ColumnKind, DatabaseSchema, TableSchema
from .statistical_generator import StatisticalGenerator


@dataclass
class RuleContext:
    table: TableSchema
    column: ColumnDef
    schema: DatabaseSchema
    stats: StatisticalGenerator
    fake: Faker
    partial_row: dict[str, Any]
    attempt: int = 0

    @property
    def name(self) -> str:
        return self.column.name.lower()

    def matches(self, pattern: str) -> bool:
        return re.search(pattern, self.name) is not None


@dataclass
class GenerationRule:
    name: str
    priority: int
    matcher: Callable[[RuleContext], bool]
    producer: Callable[[RuleContext], Any]


def _clip(value: str, ctx: RuleContext) -> str:
    limit = ctx.column.max_length
    if limit and len(value) > limit:
        return value[:limit]
    return value


STATUS_CHOICES: dict[str, tuple[list[str], list[float]]] = {
    "orders": (["pending", "paid", "shipped", "delivered", "cancelled"], [2, 3, 2, 3, 1]),
    "appointments": (["scheduled", "completed", "cancelled"], [3, 4, 1]),
}


def _status(ctx: RuleContext) -> str:
    if "payment" in ctx.name:
        choices, weights = ["paid", "pending", "failed", "refunded"], [4, 2, 1, 1]
    elif ctx.table.name.lower() in STATUS_CHOICES:
        choices, weights = STATUS_CHOICES[ctx.table.name.lower()]
    else:
        choices, weights = ["active", "inactive", "pending", "completed"], [4, 2, 2, 2]
    return ctx.stats.weighted(choices, weights)


def _date_years_ago(ctx: RuleContext, years_min: int, years_max: int) -> date:
    today = date.today()
    start = today - timedelta(days=365 * years_max)
    end = today - timedelta(days=365 * years_min)
    return ctx.stats.date_between(start, end)


def _recent_date(ctx: RuleContext, days: int = 365) -> date:
    today = date.today()
    return ctx.stats.date_between(today - timedelta(days=days), today)


def _recent_datetime(ctx: RuleContext, days: int = 365) -> datetime:
    now = datetime.now().replace(microsecond=0)
    return ctx.stats.datetime_between(now - timedelta(days=days), now)


def build_default_rules() -> list[GenerationRule]:
    """Return the built-in rule set, ordered by descending priority."""

    def boolean_rule(ctx: RuleContext) -> bool:
        return ctx.stats.boolean(0.7)

    def email_rule(ctx: RuleContext) -> str:
        value = ctx.fake.email()
        if ctx.attempt:
            value = value.replace("@", f"+{ctx.attempt}@", 1)
        return _clip(value, ctx)

    def phone_rule(ctx: RuleContext) -> str:
        return _clip(ctx.fake.phone_number(), ctx)

    def address_rule(ctx: RuleContext) -> str:
        return _clip(ctx.fake.address().replace("\n", ", "), ctx)

    def city_rule(ctx: RuleContext) -> str:
        return _clip(ctx.fake.city(), ctx)

    def country_rule(ctx: RuleContext) -> str:
        return _clip(ctx.fake.country(), ctx)

    def age_rule(ctx: RuleContext) -> int:
        return ctx.stats.normal_integer(38, 14, 1, 99)

    def birth_date_rule(ctx: RuleContext) -> date:
        return _date_years_ago(ctx, 18, 80)

    def created_rule(ctx: RuleContext) -> date | datetime:
        return _recent_date(ctx, 900) if ctx.column.kind == ColumnKind.DATE else _recent_datetime(ctx, 900)

    def order_date_rule(ctx: RuleContext) -> date | datetime:
        return _recent_date(ctx, 180) if ctx.column.kind == ColumnKind.DATE else _recent_datetime(ctx, 180)

    def shipping_date_rule(ctx: RuleContext) -> date | datetime:
        if ctx.column.kind == ColumnKind.DATE:
            return _recent_date(ctx, 180) + timedelta(days=ctx.stats.integer(1, 7))
        return _recent_datetime(ctx, 180) + timedelta(days=ctx.stats.integer(1, 7))

    def price_rule(ctx: RuleContext) -> float:
        value = ctx.stats.decimal(5, 950, 2)
        if ctx.stats.boolean(0.12):
            value = round(value, 2)
        return value

    def quantity_rule(ctx: RuleContext) -> int:
        return ctx.stats.integer(1, 25)

    def name_rule(ctx: RuleContext) -> str:
        lowered = ctx.name
        if "medication" in lowered or "drug" in lowered:
            value = f"{ctx.fake.word().capitalize()} {ctx.fake.word()}"
        elif "specialty" in lowered:
            value = ctx.stats.weighted(
                ["Cardiology", "Dermatology", "Pediatrics", "Orthopedics", "General Medicine"]
            )
        elif "product" in lowered:
            value = f"{ctx.fake.word().capitalize()} {ctx.fake.word()}"
        elif "first" in lowered:
            value = ctx.fake.first_name()
        elif "last" in lowered:
            value = ctx.fake.last_name()
        elif "user" in lowered:
            value = ctx.fake.user_name()
        else:
            value = ctx.fake.name()
        return _clip(value, ctx)

    def text_rule(ctx: RuleContext) -> str:
        limit = ctx.column.max_length or 250
        if limit <= 12:
            return _clip(ctx.fake.word(), ctx)
        if limit <= 60:
            return _clip(ctx.fake.sentence(nb_words=6), ctx)
        return _clip(ctx.fake.paragraph(nb_sentences=2), ctx)

    def sku_rule(ctx: RuleContext) -> str:
        value = f"SKU-{ctx.stats.integer(10000, 99999)}-{ctx.attempt}"
        return _clip(value, ctx)

    def url_rule(ctx: RuleContext) -> str:
        return _clip(ctx.fake.url(), ctx)

    def gender_rule(ctx: RuleContext) -> str:
        return ctx.stats.weighted(["male", "female", "other"], [45, 45, 10])

    def integer_rule(ctx: RuleContext) -> int:
        return ctx.stats.integer(0, 100)

    def decimal_rule(ctx: RuleContext) -> float:
        return ctx.stats.decimal(0, 100, 2)

    def date_rule(ctx: RuleContext) -> date:
        return _recent_date(ctx, 900)

    def datetime_rule(ctx: RuleContext) -> datetime:
        return _recent_datetime(ctx, 900)

    def time_rule(ctx: RuleContext) -> str:
        return ctx.stats.random_time().strftime("%H:%M:%S")

    def blob_rule(ctx: RuleContext) -> bytes:
        return ctx.fake.binary(8)

    return [
        GenerationRule("boolean", 100, lambda c: c.column.kind == ColumnKind.BOOLEAN or bool(re.match(r"^(is_|has_|can_)", c.name)), boolean_rule),
        GenerationRule("email", 95, lambda c: "email" in c.name, email_rule),
        GenerationRule("phone", 94, lambda c: bool(re.search(r"phone|mobile|tel", c.name)), phone_rule),
        GenerationRule("url", 93, lambda c: bool(re.search(r"url|website|link", c.name)), url_rule),
        GenerationRule("username", 92, lambda c: bool(re.search(r"user_?name|login", c.name)), lambda c: _clip(c.fake.user_name(), c)),
        GenerationRule("address", 91, lambda c: "address" in c.name, address_rule),
        GenerationRule("city", 90, lambda c: "city" in c.name, city_rule),
        GenerationRule("country", 89, lambda c: "country" in c.name, country_rule),
        GenerationRule("age", 88, lambda c: bool(re.search(r"\bage\b", c.name)), age_rule),
        GenerationRule("birth_date", 87, lambda c: bool(re.search(r"birth|dob", c.name)), birth_date_rule),
        GenerationRule("status", 86, lambda c: bool(re.search(r"status|state", c.name)), _status),
        GenerationRule("gender", 85, lambda c: "gender" in c.name, gender_rule),
        GenerationRule("sku", 84, lambda c: bool(re.search(r"sku|code", c.name)), sku_rule),
        GenerationRule("price", 83, lambda c: bool(re.search(r"price|amount|cost|salary|total|fee", c.name)), price_rule),
        GenerationRule("quantity", 82, lambda c: bool(re.search(r"quantity|stock|count|qty", c.name)), quantity_rule),
        GenerationRule("shipping_date", 81, lambda c: bool(re.search(r"ship|deliver", c.name)), shipping_date_rule),
        GenerationRule("order_date", 80, lambda c: bool(re.search(r"order_date|appointment_date|prescribed_date|visit_date", c.name)), order_date_rule),
        GenerationRule("created_at", 79, lambda c: bool(re.search(r"created|registered|registration|updated|_at$", c.name)), created_rule),
        GenerationRule("name", 78, lambda c: bool(re.search(r"name|title|specialty|subject", c.name)), name_rule),
        GenerationRule("description", 77, lambda c: bool(re.search(r"description|notes?|text|symptom|diagnosis|bio", c.name)), text_rule),
        GenerationRule("type-integer", 50, lambda c: c.column.kind == ColumnKind.INTEGER, integer_rule),
        GenerationRule("type-decimal", 49, lambda c: c.column.kind == ColumnKind.DECIMAL, decimal_rule),
        GenerationRule("type-date", 48, lambda c: c.column.kind == ColumnKind.DATE, date_rule),
        GenerationRule("type-datetime", 47, lambda c: c.column.kind == ColumnKind.DATETIME, datetime_rule),
        GenerationRule("type-time", 46, lambda c: c.column.kind == ColumnKind.TIME, time_rule),
        GenerationRule("type-blob", 45, lambda c: c.column.kind == ColumnKind.BLOB, blob_rule),
        GenerationRule("type-text", 40, lambda c: c.column.kind in (ColumnKind.TEXT, ColumnKind.UNKNOWN), text_rule),
    ]


class RuleRegistry:
    """Selects and applies the highest-priority matching rule."""

    def __init__(self, rules: list[GenerationRule] | None = None) -> None:
        self.rules = rules if rules is not None else build_default_rules()
        self.rules.sort(key=lambda rule: rule.priority, reverse=True)

    def generate(self, ctx: RuleContext) -> Any:
        for rule in self.rules:
            if rule.matcher(ctx):
                return rule.producer(ctx)
        return None

    def describe(self) -> list[str]:
        return [f"{rule.priority}: {rule.name}" for rule in self.rules]
