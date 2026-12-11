"""Persistence helpers for the transactions feature."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, case, exists, func, select, update

from finance_app.core.constants import (
    CATEGORY_RULE_DIRECTION_CREDIT,
    CATEGORY_RULE_DIRECTION_DEBIT,
    CATEGORY_RULE_SOURCE_MANUAL,
    CATEGORY_SOURCE_UNKNOWN,
    TRANSACTION_KIND_EXPENSE,
    TRANSACTION_KIND_INCOME,
    TRANSACTION_KIND_REFUND,
    TRANSACTION_KIND_TRANSFER,
    TRANSFER_CATEGORY,
)
from finance_app.core.money import MoneyValue, optional_money_to_decimal
from finance_app.database.tables import transaction_tags as transaction_tags_table
from finance_app.database.tables import transactions as transactions_table
from finance_app.modules.categories.repository import resolve_category_id
from finance_app.modules.categories.service import save_category_rule
from finance_app.modules.categories.sources import category_metadata_json, manual_category_assignment, utc_timestamp
from finance_app.modules.categories.taxonomy import get_transaction_tag_names, set_transaction_tags
from finance_app.modules.transactions.queries import (
    normalized_transaction_ids,
    state_bool_int,
    state_int_list,
    state_int_or_none,
)


@dataclass(frozen=True)
class ManualCategoryAssignment:
    """Represent manual category assignment."""

    updated: bool
    saved_rule_id: int | None = None
    transaction_changed: bool = False


def assign_manual_category(
    conn: Any,
    transaction_id: int,
    category: str,
    tag_names: Iterable[str] | None = None,
    rule_keyword: str | None = None,
    amount_min: MoneyValue | None = None,
    amount_max: MoneyValue | None = None,
    rule_merchant_id: object | None = None,
) -> ManualCategoryAssignment:
    """Handle a transaction category form submission.

    The transaction is marked manually verified when the submitted category or
    tags differ from the current row, or when the user saves a rule from the
    modal. Rule-only saves approve the current row without changing its existing
    category provenance.
    """
    current = (
        conn.execute(
            select(
                transactions_table.c.id,
                transactions_table.c.category,
                transactions_table.c.amount,
            ).where(transactions_table.c.id == transaction_id)
        )
        .mappings()
        .fetchone()
    )
    if current is None:
        return ManualCategoryAssignment(updated=False)

    submitted_tags = tag_names or []
    current_tags = get_transaction_tag_names(conn, transaction_id)
    transaction_changed = current["category"] != category or set(current_tags) != set(submitted_tags)

    if transaction_changed:
        metadata = manual_category_assignment()
        transaction_kind = (
            TRANSACTION_KIND_TRANSFER
            if category == TRANSFER_CATEGORY
            else case(
                (transactions_table.c.transaction_kind == TRANSACTION_KIND_REFUND, TRANSACTION_KIND_REFUND),
                (transactions_table.c.amount < 0, TRANSACTION_KIND_INCOME),
                else_=TRANSACTION_KIND_EXPENSE,
            )
        )
        conn.execute(
            update(transactions_table)
            .where(transactions_table.c.id == transaction_id)
            .values(
                category=category,
                category_id=resolve_category_id(conn, category),
                needs_review=0,
                category_source=metadata.category_source,
                category_confidence=metadata.category_confidence,
                category_rule_id=metadata.category_rule_id,
                category_metadata=metadata.category_metadata,
                categorized_at=metadata.categorized_at,
                reviewed_at=metadata.reviewed_at,
                transaction_kind=transaction_kind,
            )
        )
        set_transaction_tags(
            conn,
            transaction_id,
            submitted_tags,
            source=metadata.category_source,
            rule_id=None,
        )
    elif rule_keyword:
        conn.execute(
            update(transactions_table)
            .where(transactions_table.c.id == transaction_id)
            .values(needs_review=0, reviewed_at=utc_timestamp())
        )

    saved_rule_id = None
    if rule_keyword:
        persisted_tags = get_transaction_tag_names(conn, transaction_id)
        saved_rule_id = save_category_rule(
            conn,
            rule_keyword,
            category,
            source=CATEGORY_RULE_SOURCE_MANUAL,
            amount_min=amount_min,
            amount_max=amount_max,
            tags=persisted_tags,
            merchant_id=rule_merchant_id,
            direction=manual_rule_direction(current["amount"]),
        )
    return ManualCategoryAssignment(
        updated=True,
        saved_rule_id=saved_rule_id,
        transaction_changed=transaction_changed,
    )


def manual_rule_direction(amount: MoneyValue | None) -> str:
    """Return the signed direction for a rule saved from a transaction edit."""
    amount_value = optional_money_to_decimal(amount)
    if amount_value is not None and amount_value < 0:
        return CATEGORY_RULE_DIRECTION_CREDIT
    return CATEGORY_RULE_DIRECTION_DEBIT


def mark_transaction_verified(conn: Any, transaction_id: int, reviewed_at: str | None = None) -> bool:
    """Mark transaction verified."""
    reviewed_at = reviewed_at or utc_timestamp()
    cursor = conn.execute(
        update(transactions_table)
        .where(transactions_table.c.id == transaction_id)
        .values(needs_review=0, reviewed_at=reviewed_at)
    )
    return cursor.rowcount > 0


def mark_transactions_verified(conn: Any, transaction_ids: Iterable[object], reviewed_at: str | None = None) -> int:
    """Mark selected transactions verified and return the updated row count."""
    ids = normalized_transaction_ids(transaction_ids)
    if not ids:
        return 0

    reviewed_at = reviewed_at or utc_timestamp()
    cursor = conn.execute(
        update(transactions_table)
        .where(transactions_table.c.id.in_(ids))
        .values(needs_review=0, reviewed_at=reviewed_at)
    )
    return cursor.rowcount


def mark_transactions_for_review(conn: Any, transaction_ids: Iterable[object]) -> int:
    """Reopen active transactions without altering classification, tags, or provenance."""
    ids = normalized_transaction_ids(transaction_ids)
    if not ids:
        return 0
    result = conn.execute(
        update(transactions_table)
        .where(transactions_table.c.id.in_(ids), transactions_table.c.ignored == 0)
        .values(needs_review=1, reviewed_at=None)
    )
    return result.rowcount


def set_transaction_ignored(conn: Any, transaction_id: int, ignored: object) -> bool:
    """Set transaction ignored."""
    ignored = 1 if ignored else 0
    values = {"ignored": ignored}
    if ignored:
        values["needs_review"] = 0
    cursor = conn.execute(update(transactions_table).where(transactions_table.c.id == transaction_id).values(**values))
    return cursor.rowcount > 0


def set_transactions_ignored(conn: Any, transaction_ids: Iterable[object], ignored: object) -> int:
    """Set the ignored flag for selected transactions and return updated count."""
    ids = normalized_transaction_ids(transaction_ids)
    if not ids:
        return 0

    ignored = 1 if ignored else 0
    values = {"ignored": ignored}
    if ignored:
        values["needs_review"] = 0
    cursor = conn.execute(update(transactions_table).where(transactions_table.c.id.in_(ids)).values(**values))
    return cursor.rowcount


def apply_ai_category_update(
    conn: Any,
    transaction_id: int,
    transaction: Mapping[str, Any],
    unknown_category: str,
    expected_original_state: Mapping[str, Any],
) -> bool:
    """Persist one AI categorization result to a single transaction row.

    The update intentionally does not create or modify category rules. Callers
    pass the already-classified transaction payload produced by the LLM adapter
    and the original transaction state captured when the suggestion was made.
    """
    category = transaction.get("category") or unknown_category
    source = transaction.get("category_source") or CATEGORY_SOURCE_UNKNOWN
    rule_id = transaction.get("category_rule_id")
    cursor = conn.execute(
        update(transactions_table)
        .where(
            transactions_table.c.id == transaction_id,
            *transaction_ai_original_state_conditions(expected_original_state),
        )
        .values(
            category=category,
            category_id=resolve_category_id(conn, category),
            needs_review=1 if transaction.get("needs_review") else 0,
            category_source=source,
            category_confidence=transaction.get("category_confidence"),
            category_rule_id=rule_id,
            category_metadata=category_metadata_json(transaction.get("category_metadata")),
            categorized_at=transaction.get("categorized_at"),
            reviewed_at=transaction.get("reviewed_at"),
            transaction_kind=ai_transaction_kind(
                category,
                transaction.get("amount"),
                transaction.get("transaction_kind"),
            ),
        )
    )
    if cursor.rowcount <= 0:
        return False

    set_transaction_tags(
        conn,
        transaction_id,
        transaction.get("tags") or [],
        source=source,
        rule_id=rule_id,
    )
    return True


def transaction_ai_original_state_conditions(expected: Mapping[str, Any]) -> list[Any]:
    """Return SQL predicates proving a transaction still matches an AI state token."""
    return [
        column_matches(transactions_table.c.category, expected.get("stored_category")),
        column_matches(transactions_table.c.category_id, state_int_or_none(expected.get("category_id"))),
        column_matches(transactions_table.c.needs_review, state_bool_int(expected.get("needs_review"))),
        column_matches(transactions_table.c.category_source, expected.get("category_source")),
        column_matches(transactions_table.c.category_confidence, expected.get("category_confidence")),
        column_matches(transactions_table.c.category_rule_id, state_int_or_none(expected.get("category_rule_id"))),
        column_matches(transactions_table.c.categorized_at, expected.get("categorized_at")),
        column_matches(transactions_table.c.reviewed_at, expected.get("reviewed_at")),
        column_matches(transactions_table.c.ignored, state_bool_int(expected.get("ignored"))),
        column_matches(transactions_table.c.transaction_kind, expected.get("transaction_kind")),
        exact_transaction_tag_ids_condition(transactions_table.c.id, expected.get("tag_ids") or []),
    ]


def exact_transaction_tag_ids_condition(transaction_id_column: Any, tag_ids: Iterable[object]) -> Any:
    """Return a predicate requiring the transaction to have exactly these tags."""
    expected_tag_ids = state_int_list(tag_ids)
    tag_count = (
        select(func.count())
        .select_from(transaction_tags_table)
        .where(transaction_tags_table.c.transaction_id == transaction_id_column)
        .scalar_subquery()
    )
    no_extra_tags = ~exists(
        select(1).where(
            transaction_tags_table.c.transaction_id == transaction_id_column,
            ~transaction_tags_table.c.tag_id.in_(expected_tag_ids),
        )
    )
    if expected_tag_ids:
        return and_(tag_count == len(expected_tag_ids), no_extra_tags)
    return and_(
        tag_count == 0,
        ~exists(select(1).where(transaction_tags_table.c.transaction_id == transaction_id_column)),
    )


def column_matches(column: Any, value: object) -> Any:
    """Return a nullable equality predicate for an optimistic state field."""
    return column.is_(None) if value is None else column == value


def update_recategorized_transaction(
    conn: Any,
    transaction: Mapping[str, Any],
    unknown_category: str,
    expected_original_state: Mapping[str, Any],
) -> bool:
    """Persist one complete workflow categorization result to its transaction."""
    transaction_id = transaction["id"]
    category = transaction.get("category") or unknown_category
    source = transaction.get("category_source") or CATEGORY_SOURCE_UNKNOWN
    rule_id = transaction.get("category_rule_id")
    cursor = conn.execute(
        update(transactions_table)
        .where(
            transactions_table.c.id == transaction_id,
            *transaction_ai_original_state_conditions(expected_original_state),
        )
        .values(
            category=category,
            category_id=resolve_category_id(conn, category),
            needs_review=1 if transaction.get("needs_review") else 0,
            category_source=source,
            category_confidence=transaction.get("category_confidence"),
            category_rule_id=rule_id,
            category_metadata=category_metadata_json(transaction.get("category_metadata")),
            categorized_at=transaction.get("categorized_at"),
            reviewed_at=transaction.get("reviewed_at"),
            transaction_kind=ai_transaction_kind(
                category,
                transaction.get("amount"),
                transaction.get("transaction_kind"),
            ),
        )
    )
    if cursor.rowcount <= 0:
        return False

    set_transaction_tags(
        conn,
        transaction_id,
        transaction.get("tags") or [],
        source=source,
        rule_id=rule_id,
    )
    return True


def ai_transaction_kind(category: object, amount: MoneyValue | None, current_kind: object | None = None) -> str:
    """Return the transaction kind implied by a one-off AI category update."""
    if category == TRANSFER_CATEGORY:
        return TRANSACTION_KIND_TRANSFER
    if current_kind == TRANSACTION_KIND_REFUND:
        return TRANSACTION_KIND_REFUND
    amount_value = optional_money_to_decimal(amount)
    if amount_value is not None and amount_value < 0:
        return TRANSACTION_KIND_INCOME
    return TRANSACTION_KIND_EXPENSE
