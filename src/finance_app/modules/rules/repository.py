"""Persistence helpers for the rules feature."""

from collections.abc import Mapping, MutableSequence, Sequence
from typing import Any

from sqlalchemy import delete, func, insert, select, update

from finance_app.core.category_sql import category_assignment_condition
from finance_app.core.constants import TRANSACTION_KIND_EXPENSE
from finance_app.core.money import quantize_money
from finance_app.database.tables import (
    categories as categories_table,
)
from finance_app.database.tables import (
    category_rules as category_rules_table,
)
from finance_app.database.tables import normalize_name_key
from finance_app.database.tables import (
    transactions as transactions_table,
)
from finance_app.modules.categories.repository import (
    normalize_optional_merchant_id,
    normalize_rule_direction,
    resolve_category_id,
)
from finance_app.modules.categories.service import create_category
from finance_app.modules.categories.sources import TransactionCategoryState
from finance_app.modules.categories.taxonomy import set_rule_tags
from finance_app.modules.merchants.repository import get_or_create_merchant_for_name
from finance_app.modules.rules.queries import resolve_rule_account_id


def ensure_import_category(
    conn: Any,
    category: str,
    existing_categories: set[str],
    created_categories: MutableSequence[str],
) -> None:
    """Ensure import category."""
    if category in existing_categories:
        return

    create_category(conn, category)
    existing_categories.add(category)
    created_categories.append(category)


def insert_imported_rule(conn: Any, rule: Mapping[str, Any]) -> int:
    """Handle insert imported rule."""
    merchant_id = get_or_create_rule_merchant_id(conn, rule)
    account_id = resolve_rule_account_id(conn, rule, require_existing=True)
    values = {
        "account_id": account_id,
        "merchant_id": merchant_id,
        "keyword": rule["keyword"],
        "category": rule["category"],
        "category_id": resolve_category_id(conn, rule["category"]),
        "amount_min": quantize_money(rule["amount_min"]),
        "amount_max": quantize_money(rule["amount_max"]),
        "direction": normalize_rule_direction(rule.get("direction")),
        "source": rule["source"],
        "ai_approved": int(rule.get("ai_approved") or 0),
    }
    if rule.get("created_at"):
        values["created_at"] = rule["created_at"]

    result = conn.execute(insert(category_rules_table).values(**values))
    rule_id = result.inserted_primary_key[0]
    set_rule_tags(conn, rule_id, rule.get("tags", []))
    return rule_id


def get_or_create_rule_merchant_id(conn: Any, rule: Mapping[str, Any]) -> int | None:
    """Resolve a rule merchant ID, creating its normalized name when needed."""
    merchant_id = normalize_optional_merchant_id(rule.get("merchant_id"))
    if merchant_id is not None:
        return merchant_id

    merchant_name = str(rule.get("merchant_name") or "").strip()
    if not merchant_name:
        return None

    merchant = get_or_create_merchant_for_name(conn, merchant_name)
    return merchant["id"] if merchant else None


def rule_snapshots_equal(left: Sequence[Mapping[str, Any]], right: Sequence[Mapping[str, Any]]) -> bool:
    """Build snapshots equal."""
    columns = (
        "id",
        "account_id",
        "merchant_id",
        "keyword",
        "category",
        "category_id",
        "amount_min",
        "amount_max",
        "direction",
        "source",
        "ai_approved",
        "created_at",
    )
    return [tuple(rule[column] for column in columns) + (tuple(rule.get("tags") or []),) for rule in left] == [
        tuple(rule[column] for column in columns) + (tuple(rule.get("tags") or []),) for rule in right
    ]


def update_transaction_state(
    conn: Any,
    transaction_id: int,
    state: TransactionCategoryState,
    transaction_kind: str,
) -> None:
    """Persist a rule-assigned transaction category state."""
    conn.execute(
        update(transactions_table)
        .where(transactions_table.c.id == transaction_id)
        .values(
            category=state.category,
            category_id=(
                state.category_id if state.category_id is not None else resolve_category_id(conn, state.category)
            ),
            needs_review=0,
            category_source=state.assignment.category_source,
            category_confidence=state.assignment.category_confidence,
            category_rule_id=state.assignment.category_rule_id,
            category_metadata=state.assignment.category_metadata,
            categorized_at=state.assignment.categorized_at,
            reviewed_at=state.assignment.reviewed_at,
            transaction_kind=transaction_kind,
        )
    )


def restore_rule_change(conn: Any, change: Mapping[str, Any]) -> Any:
    """Restore one transaction if it still has the state written by a rule job."""
    old_category_id = change.get("old_category_id")
    if old_category_id is None:
        old_category_id = resolve_category_id(conn, change["old_category"])

    return conn.execute(
        update(transactions_table)
        .where(
            transactions_table.c.id == change["transaction_id"],
            nullable_equals(transactions_table.c.category, change["new_category"]),
            transactions_table.c.needs_review == change["new_needs_review"],
            transactions_table.c.category_source == change["new_category_source"],
            nullable_equals(transactions_table.c.category_rule_id, change["new_category_rule_id"]),
            nullable_equals(transactions_table.c.category_metadata, change["new_category_metadata"]),
            transactions_table.c.categorized_at == change["new_categorized_at"],
        )
        .values(
            category=change["old_category"],
            category_id=old_category_id,
            needs_review=change["old_needs_review"],
            category_source=change["old_category_source"],
            category_confidence=change["old_category_confidence"],
            category_rule_id=change["old_category_rule_id"],
            category_metadata=change["old_category_metadata"],
            categorized_at=change["old_categorized_at"],
            reviewed_at=change["old_reviewed_at"],
            transaction_kind=change.get("old_transaction_kind", TRANSACTION_KIND_EXPENSE),
        ),
    )


def nullable_equals(column: Any, value: object) -> Any:
    """Return a SQLAlchemy condition that treats None as SQL NULL equality."""
    return column.is_(None) if value is None else column == value


def restore_category_rules(conn: Any, rules: Sequence[Mapping[str, Any]]) -> None:
    """Restore category rules."""
    for rule in rules:
        category_id = rule.get("category_id")
        if category_id is None:
            category_id = resolve_category_id(conn, rule["category"])

        conn.execute(
            insert(category_rules_table).values(
                id=rule["id"],
                account_id=rule.get("account_id"),
                merchant_id=rule["merchant_id"],
                keyword=rule["keyword"],
                category=rule["category"],
                category_id=category_id,
                amount_min=rule["amount_min"],
                amount_max=rule["amount_max"],
                direction=normalize_rule_direction(rule.get("direction")),
                source=rule["source"],
                ai_approved=int(rule.get("ai_approved") or 0),
                created_at=rule["created_at"],
            )
        )
        set_rule_tags(conn, rule["id"], rule.get("tags", []))


def remove_imported_categories(conn: Any, categories: Sequence[str]) -> int:
    """Remove imported categories."""
    removed = 0

    for category in categories:
        category_row = (
            conn.execute(
                select(categories_table.c.id).where(categories_table.c.name_key == normalize_name_key(category))
            )
            .mappings()
            .fetchone()
        )
        if category_row is None:
            continue

        transaction_count = conn.execute(
            select(func.count().label("count"))
            .select_from(transactions_table)
            .where(category_assignment_condition(transactions_table, category_row["id"], category))
        ).scalar_one()
        rule_count = conn.execute(
            select(func.count().label("count"))
            .select_from(category_rules_table)
            .where(category_assignment_condition(category_rules_table, category_row["id"], category))
        ).scalar_one()
        if transaction_count or rule_count:
            continue

        result = conn.execute(delete(categories_table).where(categories_table.c.id == category_row["id"]))
        removed += result.rowcount or 0

    return removed
