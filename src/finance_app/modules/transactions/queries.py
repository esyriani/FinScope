"""SQLAlchemy Core query helpers for the transactions feature."""

from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import case, func, select

from finance_app.core.category_sql import transaction_category_join_condition, transaction_category_label_expression
from finance_app.core.money import money_to_float
from finance_app.database.tables import (
    accounts as accounts_table,
)
from finance_app.database.tables import (
    categories as categories_table,
)
from finance_app.database.tables import (
    transaction_tags as transaction_tags_table,
)
from finance_app.database.tables import (
    transactions as transactions_table,
)


def transaction_list_select() -> Any:
    """Return the shared transaction list projection."""
    return select(
        transactions_table.c.id,
        transactions_table.c.tx_date,
        transactions_table.c.description,
        transactions_table.c.amount,
        transaction_category_label_expression(None).label("category"),
        transactions_table.c.category_source,
        transactions_table.c.category_confidence,
        transactions_table.c.category_rule_id,
        transactions_table.c.reviewed_at,
        transactions_table.c.needs_review,
        transactions_table.c.ignored,
        transactions_table.c.transaction_kind,
        transactions_table.c.description.label("full_description"),
        accounts_table.c.name.label("account_name"),
    ).select_from(
        transactions_table.outerjoin(
            accounts_table,
            accounts_table.c.id == transactions_table.c.account_id,
        )
    )


def get_transaction_for_category_update(conn: Any, transaction_id: int) -> dict[str, Any] | None:
    """Return transaction fields needed to apply a manual category update."""
    row = (
        conn.execute(
            select(
                transactions_table.c.id,
                transactions_table.c.merchant_id,
                transactions_table.c.description,
                transactions_table.c.amount,
            ).where(transactions_table.c.id == transaction_id)
        )
        .mappings()
        .fetchone()
    )
    if row is None:
        return None
    transaction = dict(row)
    transaction["amount"] = money_to_float(transaction["amount"])
    return transaction


def get_transaction_for_ai_categorization(conn: Any, transaction_id: int) -> dict[str, Any] | None:
    """Return transaction fields needed for a one-off AI categorization."""
    row = (
        conn.execute(
            select(
                transactions_table.c.id,
                transactions_table.c.statement_id,
                transactions_table.c.account_id,
                transactions_table.c.merchant_id,
                transactions_table.c.tx_date,
                transactions_table.c.description,
                transactions_table.c.amount,
                transactions_table.c.category.label("stored_category"),
                transaction_category_label_expression(None).label("category"),
                transactions_table.c.category_id,
                transactions_table.c.needs_review,
                transactions_table.c.category_source,
                transactions_table.c.category_confidence,
                transactions_table.c.category_rule_id,
                transactions_table.c.category_metadata,
                transactions_table.c.categorized_at,
                transactions_table.c.reviewed_at,
                transactions_table.c.ignored,
                transactions_table.c.transaction_kind,
                accounts_table.c.name.label("account_name"),
                accounts_table.c.account_type.label("account_type"),
            )
            .select_from(
                transactions_table.outerjoin(
                    accounts_table,
                    accounts_table.c.id == transactions_table.c.account_id,
                )
            )
            .where(transactions_table.c.id == transaction_id)
        )
        .mappings()
        .fetchone()
    )
    if row is None:
        return None
    transaction = dict(row)
    transaction["amount"] = money_to_float(transaction["amount"])
    return transaction


def get_transaction_tag_ids(conn: Any, transaction_id: object) -> list[int]:
    """Return sorted tag IDs currently assigned to a transaction."""
    return [
        int(tag_id)
        for tag_id in conn.execute(
            select(transaction_tags_table.c.tag_id)
            .where(transaction_tags_table.c.transaction_id == transaction_id)
            .order_by(transaction_tags_table.c.tag_id)
        ).scalars()
    ]


def get_transaction_tag_ids_by_id(conn: Any, transaction_ids: Iterable[object]) -> dict[int, list[int]]:
    """Return sorted transaction tag IDs keyed by transaction ID."""
    ids = normalized_transaction_ids(transaction_ids)
    if not ids:
        return {}
    result: dict[int, list[int]] = {transaction_id: [] for transaction_id in ids}
    rows = (
        conn.execute(
            select(transaction_tags_table.c.transaction_id, transaction_tags_table.c.tag_id)
            .where(transaction_tags_table.c.transaction_id.in_(ids))
            .order_by(transaction_tags_table.c.transaction_id, transaction_tags_table.c.tag_id)
        )
        .mappings()
        .fetchall()
    )
    for row in rows:
        result.setdefault(int(row["transaction_id"]), []).append(int(row["tag_id"]))
    return result


def normalized_transaction_ids(transaction_ids: Iterable[object] | None) -> list[int]:
    """Return de-duplicated positive transaction IDs preserving input order."""
    ids: list[int] = []
    seen: set[int] = set()
    for value in transaction_ids or ():
        try:
            transaction_id = int(str(value))
        except (TypeError, ValueError):
            continue
        if transaction_id <= 0 or transaction_id in seen:
            continue
        seen.add(transaction_id)
        ids.append(transaction_id)
    return ids


def transaction_ai_original_state(row: Mapping[str, Any], tag_ids: Iterable[object]) -> dict[str, Any]:
    """Return the compact row state used to validate a later AI suggestion apply."""
    return {
        "category": state_text(row.get("category")),
        "stored_category": state_text(row.get("stored_category")),
        "category_id": state_int_or_none(row.get("category_id")),
        "needs_review": state_bool_int(row.get("needs_review")),
        "category_source": state_text(row.get("category_source")),
        "category_confidence": row.get("category_confidence"),
        "category_rule_id": state_int_or_none(row.get("category_rule_id")),
        "categorized_at": state_text(row.get("categorized_at")),
        "reviewed_at": state_text(row.get("reviewed_at")),
        "ignored": state_bool_int(row.get("ignored")),
        "transaction_kind": state_text(row.get("transaction_kind")),
        "tag_ids": state_int_list(tag_ids),
    }


def state_text(value: object) -> str | None:
    """Return a stable JSON-safe text value for optimistic state fields."""
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    return str(value)


def state_int_or_none(value: object) -> int | None:
    """Return an integer state value or ``None``."""
    if value in (None, ""):
        return None
    return int(str(value))


def state_int_list(values: Iterable[object]) -> list[int]:
    """Return sorted integer state values, skipping invalid entries."""
    result: set[int] = set()
    for value in values:
        try:
            parsed = state_int_or_none(value)
        except (TypeError, ValueError):
            continue
        if parsed is not None:
            result.add(parsed)
    return sorted(result)


def state_bool_int(value: object) -> int:
    """Return a persisted boolean state value as 0 or 1."""
    return 1 if str(value).strip().lower() in {"1", "true", "yes", "on"} else 0


def get_transactions_for_recategorization(conn: Any, transaction_ids: Iterable[object]) -> list[dict[str, Any]]:
    """Return selected transaction rows needed by the categorization workflow."""
    ids = normalized_transaction_ids(transaction_ids)
    if not ids:
        return []

    row_order = case(
        *((transactions_table.c.id == transaction_id, index) for index, transaction_id in enumerate(ids)),
        else_=len(ids),
    )
    rows = (
        conn.execute(
            select(
                transactions_table.c.id,
                transactions_table.c.account_id,
                transactions_table.c.tx_date,
                transactions_table.c.merchant_id,
                transactions_table.c.description,
                transactions_table.c.amount,
                transactions_table.c.category.label("stored_category"),
                transaction_category_label_expression(None).label("category"),
                transactions_table.c.category_id,
                transactions_table.c.needs_review,
                transactions_table.c.category_source,
                transactions_table.c.category_confidence,
                transactions_table.c.category_rule_id,
                transactions_table.c.categorized_at,
                transactions_table.c.reviewed_at,
                transactions_table.c.ignored,
                transactions_table.c.transaction_kind,
            )
            .where(transactions_table.c.id.in_(ids))
            .order_by(row_order)
        )
        .mappings()
        .fetchall()
    )
    tag_ids_by_transaction = get_transaction_tag_ids_by_id(conn, (row["id"] for row in rows))
    transactions = []
    for row in rows:
        transaction = dict(row)
        transaction["original_state"] = transaction_ai_original_state(
            transaction,
            tag_ids_by_transaction.get(int(transaction["id"]), []),
        )
        transaction["amount"] = money_to_float(transaction["amount"])
        transactions.append(transaction)
    return transactions


def count_transactions(conn: Any, filters: Iterable[Any]) -> int:
    """Count transactions."""
    return conn.execute(
        select(func.count())
        .select_from(
            transactions_table.outerjoin(
                accounts_table,
                accounts_table.c.id == transactions_table.c.account_id,
            )
        )
        .where(*filters)
    ).scalar_one()


def fetch_transactions(
    conn: Any,
    filters: Iterable[Any],
    sort_expression: Any,
    direction: str,
    page_size: int,
    offset: int,
) -> Any:
    """Fetch transactions."""
    sort_order = sort_expression.desc() if direction == "desc" else sort_expression.asc()
    return (
        conn.execute(
            transaction_list_select()
            .where(*filters)
            .order_by(sort_order, transactions_table.c.id.desc())
            .limit(page_size)
            .offset(offset)
        )
        .mappings()
        .fetchall()
    )


def fetch_distinct_categories(conn: Any) -> Any:
    """Fetch distinct categories."""
    return conn.execute(distinct_categories_select()).mappings().fetchall()


def distinct_categories_select() -> Any:
    """Return the transaction category filter option query."""
    category_label = transaction_category_label_expression(
        None,
        joined_category_name=categories_table.c.name,
    )
    return (
        select(category_label.label("category"))
        .select_from(
            transactions_table.outerjoin(
                categories_table,
                transaction_category_join_condition(),
            )
        )
        .where(category_label.is_not(None))
        .distinct()
        .order_by(category_label)
    )
