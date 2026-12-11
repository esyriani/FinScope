"""Read-side account query helpers.

Provides small SQLAlchemy Core lookups for account selectors shared by
analytics and rule-management pages. Callers pass an active Core connection and
own the surrounding transaction.
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Connection as CoreConnection

from finance_app.database.tables import accounts as accounts_table
from finance_app.database.tables import normalize_name_key


def require_core_connection(conn: object) -> None:
    """Validate that an account lookup caller passed a Core connection."""
    if not isinstance(conn, CoreConnection):
        raise TypeError("Account repository helpers require a SQLAlchemy Core connection.")


def normalize_account_name(value: object) -> str:
    """Return the persisted account display name for submitted input."""
    return str(value or "").strip() or "Personal"


def account_row_by_name_key(conn: CoreConnection, account_key: str) -> Any:
    """Return an account row by generated normalized name key."""
    return (
        conn.execute(
            select(
                accounts_table.c.id,
                accounts_table.c.name,
                accounts_table.c.account_type,
                accounts_table.c.paid_from_account_id,
            ).where(accounts_table.c.name_key == account_key)
        )
        .mappings()
        .fetchone()
    )


def find_account_by_name(conn: CoreConnection, name: object) -> Any:
    """Return an existing account row by normalized display name."""
    require_core_connection(conn)
    return account_row_by_name_key(conn, normalize_name_key(normalize_account_name(name)))


def list_account_options(conn: Any) -> list[dict[str, Any]]:
    """Return account rows for filter and scope controls ordered by display name."""
    return [
        dict(row)
        for row in conn.execute(
            select(
                accounts_table.c.id,
                accounts_table.c.name,
                accounts_table.c.account_type,
            ).order_by(func.lower(accounts_table.c.name), accounts_table.c.name)
        )
        .mappings()
        .fetchall()
    ]
