"""Read-side merchant query helpers.

Provides bounded merchant suggestion lookups for authenticated UI autocomplete
controls. Query callers pass SQLAlchemy Core connections and receive detached
mapping rows.
"""

from typing import Any

from sqlalchemy import and_, case, func, or_, select

from finance_app.database.tables import merchants as merchants_table
from finance_app.database.tables import transactions as transactions_table
from finance_app.modules.merchants.filters import (
    merchant_search_term_groups,
    merchant_search_terms,
    parse_merchant_query,
)
from finance_app.modules.merchants.normalization import normalize_merchant


def find_merchant_by_id(conn: Any, merchant_id: object) -> Any:
    """Return a merchant row by ID, or None for an empty ID."""
    if merchant_id in (None, ""):
        return None
    return conn.execute(merchant_select().where(merchants_table.c.id == merchant_id)).mappings().fetchone()


def find_merchant_by_key(conn: Any, merchant_key: object) -> Any:
    """Return a merchant row by deterministic merchant key."""
    merchant_key = normalize_merchant(merchant_key).merchant_key
    if not merchant_key:
        return None
    return conn.execute(merchant_select_by_key(merchant_key)).mappings().fetchone()


def merchant_select_by_key(merchant_key: str) -> Any:
    """Return the shared unique-key select for one merchant key."""
    return merchant_select().where(merchants_table.c.merchant_key == merchant_key)


def merchant_select() -> Any:
    """Return the shared merchant select."""
    return select(
        merchants_table.c.id,
        merchants_table.c.merchant_key,
        merchants_table.c.created_at,
        merchants_table.c.updated_at,
    )


def find_merchant_by_name(conn: Any, merchant_name: object) -> Any:
    """Return a merchant row matching a deterministic merchant key."""
    return find_merchant_by_key(conn, merchant_name)


def fetch_merchant_suggestions(conn: Any, query: object, limit: int) -> list[dict[str, Any]]:
    """Return known merchants matching partial query text."""
    terms = merchant_search_terms(query)
    if not terms or limit <= 0:
        return []

    merchant_key = func.lower(merchants_table.c.merchant_key)
    first_term = terms[0]
    term_groups = merchant_search_term_groups(query)
    rows = (
        conn.execute(
            select(
                merchants_table.c.id,
                merchants_table.c.merchant_key,
            )
            .where(
                or_(
                    *[
                        and_(*[merchant_key.contains(term, autoescape=True) for term in term_group])
                        for term_group in term_groups
                    ]
                )
            )
            .order_by(
                case(
                    (merchant_key == first_term, 0),
                    (merchant_key.like(f"{escape_like_prefix(first_term)}%", escape="\\"), 1),
                    else_=2,
                ),
                merchant_key,
                merchants_table.c.id,
            )
            .limit(limit)
        )
        .mappings()
        .fetchall()
    )
    return [dict(row) for row in rows]


def merchant_suggestion_label(row: dict[str, Any]) -> str:
    """Return the user-facing label for one merchant suggestion row."""
    return str(row["merchant_key"])


def merchant_suggestion_payload(row: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe merchant suggestion mapping."""
    label = merchant_suggestion_label(row)
    return {
        "id": int(row["id"]),
        "label": label,
        "value": label,
    }


def normalize_suggestion_query(value: object) -> str:
    """Normalize suggestion endpoint query text."""
    return parse_merchant_query(value)


def escape_like_prefix(value: object) -> str:
    """Escape SQL LIKE wildcard characters for a prefix match."""
    return str(value).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def merchant_fallback_description_expression(transaction_table: Any = transactions_table) -> Any:
    """Return fallback grouping text only for rows without durable merchant IDs."""
    return case((transaction_table.c.merchant_id.is_(None), transaction_table.c.description), else_=None)
