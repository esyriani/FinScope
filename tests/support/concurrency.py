"""Shared real-connection contention scenarios for disposable databases.

Exercise allocation, owner-access and statement-claim boundaries against a
caller-supplied disposable SQLite or MySQL engine. SQLAlchemy events coordinate
overlapping transactions without replacing repository locks or queries.
"""

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from decimal import Decimal
from functools import partial
from threading import Event, local

import pytest
from flask import Flask
from sqlalchemy import delete, event, select
from sqlalchemy.sql.dml import Insert, Update

from finance_app.database import engine as engine_module
from finance_app.database.tables import audit_log, reimbursement_allocations, statements, transactions, users
from finance_app.modules.auth import service as auth_service
from finance_app.modules.reimbursements.service import ReimbursementAllocationError, create_reimbursement_allocation
from finance_app.modules.upload.repository import (
    claim_statement_import,
    reset_statement_import_state,
    update_statement_import_state,
)
from tests.support.database import TestDataFactory


def run_overlapping_writes(engine, first_operation, second_operation, contested_table):
    """Hold the first commit until an independent contender attempts real write SQL."""
    context = local()
    first_ready, second_writing, release_commit = Event(), Event(), Event()
    connection_ids = {"first": set(), "second": set()}

    def hold_commit(conn):
        """Keep the first writer's changes uncommitted until the contender blocks."""
        del conn
        if getattr(context, "role", None) == "first":
            first_ready.set()
            assert release_commit.wait(10), "The first writer was not released."

    def observe_sql(conn, cursor, statement, parameters, execution, executemany):
        """Observe actual writer connections and the contender's mutation boundary."""
        del cursor, statement, parameters, executemany
        role = getattr(context, "role", None)
        if role not in connection_ids:
            return
        connection_ids[role].add(id(conn.connection.driver_connection))
        compiled = execution.compiled
        if role == "second" and compiled is not None:
            sql = compiled.statement
            if isinstance(sql, (Insert, Update)) and sql.table is contested_table:
                second_writing.set()

    def run(role, operation):
        """Associate engine events with a writer without replacing its SQL."""
        context.role = role
        return operation()

    event.listen(engine, "commit", hold_commit)
    event.listen(engine, "before_cursor_execute", observe_sql)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(run, "first", first_operation)
            try:
                assert first_ready.wait(10), "The first writer did not reach commit."
                second = executor.submit(run, "second", second_operation)
                assert second_writing.wait(10), "The contender did not attempt its write."
                with pytest.raises(FutureTimeoutError):
                    second.result(timeout=0.25)
            finally:
                release_commit.set()
            results = first.result(timeout=10), second.result(timeout=10)
    finally:
        event.remove(engine, "commit", hold_commit)
        event.remove(engine, "before_cursor_execute", observe_sql)
    assert len(connection_ids["first"]) == len(connection_ids["second"]) == 1
    assert connection_ids["first"].isdisjoint(connection_ids["second"])
    return results


def assert_competing_owner_changes(engine, operation):
    """Only one bootstrap or handoff may succeed; stale actors cannot replace its winner."""
    with engine.begin() as conn:
        conn.execute(delete(audit_log))
        conn.execute(delete(users))
    if operation == "bootstrap":
        first_call = partial(auth_service.bootstrap_owner, "first_owner", "OwnerPass123!", "OwnerPass123!")
        second_call = partial(auth_service.bootstrap_owner, "second_owner", "OwnerPass123!", "OwnerPass123!")
        expected_audit = "owner_bootstrap"
    else:
        with engine.connect() as conn:
            factory = TestDataFactory(conn)
            owner_id = factory.user(username="original_owner", role="owner")
            first_target = factory.user(username="first_target")
            second_target = factory.user(username="second_target")
        first_call = partial(auth_service.hand_off_ownership, owner_id, first_target)
        application = Flask("ownership-contention")
        engine_module.register_core_db(application)

        def second_call():
            """Model a stale request snapshot loaded before ownership changed."""
            with application.test_request_context():
                with engine_module.db_core_connection() as conn:
                    assert conn.execute(select(users.c.role).where(users.c.id == owner_id)).scalar_one() == "owner"
                return auth_service.hand_off_ownership(owner_id, second_target)

        expected_audit = "ownership_handoff"

    def rejected_contender():
        """Return the domain rejection while allowing an unexpected success to be inspected."""
        try:
            return second_call()
        except ValueError as exc:
            return exc

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(engine_module, "get_database_engine", lambda: engine)
        winner, rejected = run_overlapping_writes(engine, first_call, rejected_contender, users)
    assert isinstance(rejected, ValueError), f"The competing {operation} unexpectedly succeeded: {rejected}"
    assert "owner" in str(rejected).lower()
    with engine.connect() as conn:
        owner_rows = conn.execute(select(users).where(users.c.role == "owner")).mappings().all()
        assert [(row["id"], row["is_active"]) for row in owner_rows] == [(winner["id"], 1)]
        events = conn.execute(select(audit_log).where(audit_log.c.action == expected_audit)).mappings().all()
        assert len(events) == 1
        if operation == "bootstrap":
            assert conn.execute(select(users.c.username)).scalars().all() == ["first_owner"]
        else:
            roles = dict(conn.execute(select(users.c.id, users.c.role)).all())
            assert roles == {owner_id: "viewer", first_target: "owner", second_target: "editor"}
            assert events[0]["details"] == f"from_user_id={owner_id};to_user_id={first_target}"


def assert_competing_statement_claims(engine, operation):
    """Duplicate or stale workers cannot replace the winning import attempt's metadata."""
    with engine.connect() as conn:
        statement_id = TestDataFactory(conn).statement(import_status="failed")
        assert update_statement_import_state(conn, statement_id, "failed", import_token="original-token")
        if operation == "duplicate":
            assert reset_statement_import_state(conn, statement_id, "original-token")
        conn.commit()

    def first_writer():
        """Claim the queued attempt or queue its replacement before committing."""
        with engine.begin() as conn:
            if operation == "duplicate":
                return claim_statement_import(conn, statement_id, "original-token", "2026-12-01T12:00:00Z")
            return reset_statement_import_state(conn, statement_id, "replacement-token")

    def contender():
        """Attempt to claim the same token from a separate transaction."""
        with engine.begin() as conn:
            return claim_statement_import(conn, statement_id, "original-token", "2026-12-01T13:00:00Z")

    assert run_overlapping_writes(engine, first_writer, contender, statements) == (True, False)
    with engine.begin() as conn:
        row = conn.execute(select(statements).where(statements.c.id == statement_id)).mappings().one()
        assert row["import_error"] is None
        assert row["import_finished_at"] is None
        assert row["imported_count"] == 0
        if operation == "duplicate":
            assert row["import_status"] == "running"
            assert row["import_token"] == "original-token"
            assert row["import_started_at"] == "2026-12-01T12:00:00Z"
        else:
            assert row["import_status"] == "queued"
            assert row["import_token"] == "replacement-token"
            assert row["import_started_at"] is None
            assert claim_statement_import(conn, statement_id, "replacement-token", "2026-12-01T14:00:00Z")


def assert_competing_reimbursement_allocations(engine, shared_balance):
    """Keep competing allocations within a shared credit or expense balance.

    The first service call holds its real transaction just before commit while
    an independent connection attempts the conflicting write. The contender
    must wait, then observe the committed 70.00 allocation and reject 40.00
    against the remaining 30.00. An exact remaining-balance retry must succeed.
    """
    with engine.connect() as conn:
        factory = TestDataFactory(conn)
        expense_ids = [
            factory.transactions.create(amount=Decimal("100.00"), category="Travel", transaction_kind="expense")
            for _ in range(2 if shared_balance == "reimbursement" else 1)
        ]
        credit_ids = [
            factory.transactions.create(amount=Decimal("-100.00"), category="Reimbursement", transaction_kind="income")
            for _ in range(2 if shared_balance == "expense" else 1)
        ]
    first_pair = (credit_ids[0], expense_ids[0])
    second_pair = (credit_ids[-1], expense_ids[-1])

    def first_writer():
        """Create the first allocation without an artificial enclosing savepoint."""
        with engine.connect() as conn:
            return create_reimbursement_allocation(*first_pair, Decimal("70.00"), conn=conn)

    def second_writer():
        """Run the competing service call and retain the domain rejection."""
        with engine.connect() as conn:
            with pytest.raises(ReimbursementAllocationError) as rejected:
                create_reimbursement_allocation(*second_pair, Decimal("40.00"), conn=conn)
            return str(rejected.value)

    first_result, second_error = run_overlapping_writes(engine, first_writer, second_writer, transactions)
    assert first_result.amount == Decimal("70.00")
    expected_message = (
        "reimbursement amount still unmatched"
        if shared_balance == "reimbursement"
        else "expense amount still to reimburse"
    )
    assert expected_message in second_error
    with engine.connect() as conn:
        rows = conn.execute(select(reimbursement_allocations)).mappings().all()
        assert [
            (row["reimbursement_transaction_id"], row["expense_transaction_id"], row["amount"]) for row in rows
        ] == [(*first_pair, Decimal("70.00"))]
        conn.rollback()
        retried = create_reimbursement_allocation(*second_pair, Decimal("30.00"), conn=conn)
        assert retried.amount == Decimal("30.00")
        assert (
            retried.reimbursement_remaining if shared_balance == "reimbursement" else retried.expense_remaining
        ) == Decimal("0.00")
