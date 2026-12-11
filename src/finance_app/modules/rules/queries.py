"""Read-side SQL helpers for rule matching and previews.

These helpers narrow candidate transaction rows with SQLAlchemy Core before
the pure rule engine applies final matching semantics.
"""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import and_, false, func, or_, select

from finance_app.core.builtin_taxonomy import is_income_category_name
from finance_app.core.category_sql import transaction_category_label_expression
from finance_app.core.constants import CATEGORY_RULE_DIRECTION_CREDIT, CATEGORY_RULE_DIRECTION_DEBIT
from finance_app.core.money import quantize_money
from finance_app.database.tables import accounts as accounts_table
from finance_app.database.tables import categories as categories_table
from finance_app.database.tables import category_rules as category_rules_table
from finance_app.database.tables import merchants as merchants_table
from finance_app.database.tables import normalize_name_key
from finance_app.database.tables import transactions as transactions_table
from finance_app.modules.categories.repository import (
    normalize_optional_account_id,
    normalize_optional_merchant_id,
    normalize_rule_direction,
)
from finance_app.modules.categories.taxonomy import get_rule_tags_by_rule_id
from finance_app.modules.merchants.normalization import normalize_merchant_description
from finance_app.modules.merchants.queries import find_merchant_by_name
from finance_app.modules.merchants.sql_filters import (
    description_matches_any_candidate,
    merchant_description_candidates,
)
from finance_app.modules.rules.engine import rule_direction


def existing_category_names(conn: Any) -> set[str]:
    """Return existing category names."""
    return {row["name"] for row in conn.execute(select(categories_table.c.name)).mappings().fetchall()}


def resolve_rule_account_id(conn: Any, rule: Mapping[str, Any], require_existing: bool = False) -> int | None:
    """Resolve an imported or snapshotted rule to an optional account ID.

    When ``require_existing`` is true, an explicit account name must already
    exist. Import code uses this strict path so a misspelled account cannot
    silently turn an account-scoped rule into a broad rule.
    """
    account_id = normalize_optional_account_id(rule.get("account_id"))
    if account_id is not None:
        return account_id

    account_name = str(rule.get("account_name") or "").strip()
    if not account_name:
        return None

    row = (
        conn.execute(select(accounts_table.c.id).where(accounts_table.c.name_key == normalize_name_key(account_name)))
        .mappings()
        .fetchone()
    )
    if row:
        return row["id"]
    if require_existing:
        raise ValueError(f"Account {account_name!r} was not found.")
    return None


def find_rule_merchant_id(conn: Any, rule: Mapping[str, Any]) -> int | None:
    """Resolve a rule merchant by its ID or existing normalized name."""
    merchant_id = normalize_optional_merchant_id(rule.get("merchant_id"))
    if merchant_id is not None:
        return merchant_id
    merchant_name = str(rule.get("merchant_name") or "").strip()
    if not merchant_name:
        return None
    merchant = find_merchant_by_name(conn, merchant_name)
    return int(merchant["id"]) if merchant else None


def category_rule_exists(conn: Any, rule: Mapping[str, Any]) -> bool:
    """Return whether a rule with the same merchant, account, and bounds exists."""
    merchant_id = find_rule_merchant_id(conn, rule)
    account_id = resolve_rule_account_id(conn, rule)
    if rule.get("merchant_name") and merchant_id is None:
        return False
    if rule.get("account_name") and account_id is None:
        return False

    amount_min = quantize_money(rule.get("amount_min"))
    amount_max = quantize_money(rule.get("amount_max"))
    direction = normalize_rule_direction(rule.get("direction"))
    scope_condition = (
        category_rules_table.c.merchant_id == merchant_id
        if merchant_id is not None
        else and_(category_rules_table.c.merchant_id.is_(None), category_rules_table.c.keyword == rule["keyword"])
    )
    amount_min_condition = (
        category_rules_table.c.amount_min.is_(None)
        if amount_min is None
        else category_rules_table.c.amount_min == amount_min
    )
    amount_max_condition = (
        category_rules_table.c.amount_max.is_(None)
        if amount_max is None
        else category_rules_table.c.amount_max == amount_max
    )
    account_condition = (
        category_rules_table.c.account_id.is_(None)
        if account_id is None
        else category_rules_table.c.account_id == account_id
    )
    return (
        conn.execute(
            select(category_rules_table.c.id)
            .where(
                scope_condition,
                account_condition,
                category_rules_table.c.direction == direction,
                amount_min_condition,
                amount_max_condition,
            )
            .limit(1)
        ).fetchone()
        is not None
    )


def snapshot_category_rules(conn: Any) -> list[dict[str, Any]]:
    """Return all category rules as ordered import/undo snapshots."""
    rows = [
        dict(row)
        for row in conn.execute(
            select(
                category_rules_table.c.id,
                category_rules_table.c.account_id,
                accounts_table.c.name.label("account_name"),
                category_rules_table.c.merchant_id,
                merchants_table.c.merchant_key.label("merchant_name"),
                category_rules_table.c.keyword,
                category_rules_table.c.category,
                category_rules_table.c.category_id,
                category_rules_table.c.amount_min,
                category_rules_table.c.amount_max,
                category_rules_table.c.direction,
                category_rules_table.c.source,
                category_rules_table.c.ai_approved,
                category_rules_table.c.created_at,
            )
            .select_from(
                category_rules_table.outerjoin(
                    accounts_table,
                    accounts_table.c.id == category_rules_table.c.account_id,
                ).outerjoin(
                    merchants_table,
                    merchants_table.c.id == category_rules_table.c.merchant_id,
                )
            )
            .order_by(category_rules_table.c.id)
        )
        .mappings()
        .fetchall()
    ]
    tags_by_rule_id = get_rule_tags_by_rule_id(conn, [row["id"] for row in rows])
    for row in rows:
        row["tags"] = tags_by_rule_id.get(row["id"], [])
    return [rule_snapshot(row) for row in rows]


def snapshot_rule_by_id(conn: Any, rule_id: int) -> dict[str, Any] | None:
    """Return one category rule as an import/undo snapshot."""
    row = (
        conn.execute(
            select(
                category_rules_table.c.id,
                category_rules_table.c.account_id,
                accounts_table.c.name.label("account_name"),
                category_rules_table.c.merchant_id,
                merchants_table.c.merchant_key.label("merchant_name"),
                category_rules_table.c.keyword,
                category_rules_table.c.category,
                category_rules_table.c.category_id,
                category_rules_table.c.amount_min,
                category_rules_table.c.amount_max,
                category_rules_table.c.direction,
                category_rules_table.c.source,
                category_rules_table.c.ai_approved,
                category_rules_table.c.created_at,
            )
            .select_from(
                category_rules_table.outerjoin(
                    accounts_table,
                    accounts_table.c.id == category_rules_table.c.account_id,
                ).outerjoin(
                    merchants_table,
                    merchants_table.c.id == category_rules_table.c.merchant_id,
                )
            )
            .where(category_rules_table.c.id == rule_id)
        )
        .mappings()
        .fetchone()
    )
    if not row:
        return None
    snapshot = dict(row)
    snapshot["tags"] = get_rule_tags_by_rule_id(conn, [rule_id]).get(rule_id, [])
    return rule_snapshot(snapshot)


def rule_snapshot(row: Mapping[str, Any]) -> dict[str, Any]:
    """Shape one rule row as a stable import/undo snapshot."""
    return {
        "id": row["id"],
        "account_id": row.get("account_id"),
        "account_name": row.get("account_name"),
        "merchant_id": row.get("merchant_id"),
        "merchant_name": row.get("merchant_name"),
        "keyword": row["keyword"],
        "category": row["category"],
        "category_id": row.get("category_id"),
        "amount_min": quantize_money(row["amount_min"]),
        "amount_max": quantize_money(row["amount_max"]),
        "direction": normalize_rule_direction(row.get("direction")),
        "source": row["source"],
        "ai_approved": row.get("ai_approved", 0),
        "created_at": row["created_at"],
        "tags": list(row.get("tags") or []),
    }


def snapshot_transaction_rule_refs(conn: Any) -> list[dict[str, Any]]:
    """Return transaction-to-rule references ordered by transaction ID."""
    rows = (
        conn.execute(
            select(
                transactions_table.c.id.label("transaction_id"),
                transactions_table.c.category_rule_id,
            )
            .where(transactions_table.c.category_rule_id.is_not(None))
            .order_by(transactions_table.c.id)
        )
        .mappings()
        .fetchall()
    )
    return [{"transaction_id": row["transaction_id"], "category_rule_id": row["category_rule_id"]} for row in rows]


def rule_reference_count(conn: Any, rule_ids: int | Iterable[object]) -> int:
    """Count transactions referencing any supplied category rule."""
    if isinstance(rule_ids, int):
        rule_ids = [rule_ids]
    normalized_ids = [rule_id for rule_id in rule_ids if rule_id is not None]
    if not normalized_ids:
        return 0
    return conn.execute(
        select(func.count().label("count"))
        .select_from(transactions_table)
        .where(transactions_table.c.category_rule_id.in_(normalized_ids))
    ).scalar_one()


def fetch_rule_preview_candidates(conn: Any, rule: Mapping[str, Any], keyword: str) -> Any:
    """Return active transaction candidates for a rule preview."""
    return (
        conn.execute(
            select(
                transactions_table.c.id,
                transactions_table.c.merchant_id,
                transactions_table.c.tx_date,
                transactions_table.c.description,
                transactions_table.c.amount,
                transaction_category_label_expression(None).label("category"),
            )
            .where(rule_sql_candidate_condition(conn, rule, keyword))
            .order_by(transactions_table.c.tx_date.desc(), transactions_table.c.id.desc())
        )
        .mappings()
        .fetchall()
    )


def active_transaction_rows(
    conn: Any,
    include_category_state: bool = False,
    rules: Sequence[Mapping[str, Any]] | None = None,
) -> Any:
    """Return non-ignored transaction rows used by rule application workflows."""
    columns: list[Any] = [
        transactions_table.c.id,
        transactions_table.c.account_id,
        transactions_table.c.description,
        transactions_table.c.amount,
        transactions_table.c.merchant_id,
        transactions_table.c.transaction_kind,
    ]
    if include_category_state:
        category_label = transaction_category_label_expression(None)
        columns.extend(
            [
                category_label.label("category"),
                transactions_table.c.category_id,
                transactions_table.c.needs_review,
                transactions_table.c.category_source,
                transactions_table.c.category_confidence,
                transactions_table.c.category_rule_id,
                transactions_table.c.category_metadata,
                transactions_table.c.categorized_at,
                transactions_table.c.reviewed_at,
            ]
        )

    conditions: list[Any] = [transactions_table.c.ignored == 0]
    if rules is not None:
        conditions.append(any_rule_sql_candidate_condition(conn, rules))

    return conn.execute(select(*columns).where(*conditions)).mappings().fetchall()


def any_rule_sql_candidate_condition(conn: Any, rules: Sequence[Mapping[str, Any]]) -> Any:
    """Return a SQL predicate for transactions that may match any rule."""
    conditions: list[Any] = []
    for rule in rules:
        keyword = normalize_merchant_description(rule["keyword"])
        condition = rule_sql_candidate_condition(conn, rule, keyword, include_ignored=False)
        if condition is not None:
            conditions.append(condition)

    return or_(*conditions) if conditions else false()


def rule_sql_candidate_condition(
    conn: Any,
    rule: Mapping[str, Any],
    keyword: str,
    include_ignored: bool = True,
) -> Any:
    """Return simple SQL predicates that narrow rule matching candidates."""
    conditions: list[Any] = []
    if include_ignored:
        conditions.append(transactions_table.c.ignored == 0)

    rule_merchant_id = rule["merchant_id"] if "merchant_id" in rule.keys() else rule.get("merchant_id")
    if rule_merchant_id is not None:
        conditions.append(transactions_table.c.merchant_id == int(rule_merchant_id))
    else:
        candidates = merchant_description_candidates(conn, keyword)
        conditions.append(description_matches_any_candidate(transactions_table.c.description, candidates))

    if is_income_category_name(rule["category"]):
        conditions.append(transactions_table.c.amount < 0)

    rule_account_id = rule["account_id"] if "account_id" in rule.keys() else rule.get("account_id")
    if rule_account_id is not None:
        conditions.append(transactions_table.c.account_id == int(rule_account_id))

    direction = rule_direction(rule)
    if direction == CATEGORY_RULE_DIRECTION_DEBIT:
        conditions.append(transactions_table.c.amount >= 0)
    elif direction == CATEGORY_RULE_DIRECTION_CREDIT:
        conditions.append(transactions_table.c.amount < 0)

    amount_min = rule["amount_min"] if "amount_min" in rule.keys() else None
    amount_max = rule["amount_max"] if "amount_max" in rule.keys() else None
    if amount_min is not None:
        conditions.append(transactions_table.c.amount >= amount_min)
    if amount_max is not None:
        conditions.append(transactions_table.c.amount <= amount_max)

    return and_(*conditions)
