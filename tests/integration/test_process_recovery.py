"""Real worker termination, durable startup repair, and safe workflow retries.

Use file-backed SQLite fixtures and disposable Python children. The network
guard is installed in each child, and provider behavior remains deterministic.
"""

from decimal import Decimal

import pytest
from sqlalchemy import select, update
from tests.support.database import statement_type_id_for_parser
from tests.support.jobs import clear_background_jobs, wait_for_all_background_jobs, wait_for_background_job
from tests.support.llm import LLMRequestStub, llm_response_scenario, llm_result
from tests.support.recovery_worker import interrupted_worker
from tests.support.upload import queue_statement_import_attempt

from finance_app.background import repository as job_repository
from finance_app.background import runner
from finance_app.database.connection import init_core_db
from finance_app.database.runtime_repair import INTERRUPTED_STATEMENT_IMPORT_ERROR
from finance_app.database.tables import accounts, background_job_events, statements, transactions
from finance_app.modules.categories import llm
from finance_app.modules.upload.ai_workflow import categorize_statement_unknown_transactions_job
from finance_app.modules.upload.workflow import import_statement_transactions_job


@pytest.fixture(autouse=True)
def isolated_recovery_jobs():
    """Join retry workers and release process-local job records around each scenario."""
    clear_background_jobs()
    yield
    wait_for_all_background_jobs()
    clear_background_jobs()


@pytest.mark.parametrize("mode", ["import", "reprocess"])
def test_terminated_statement_worker_rolls_back_and_retries_after_restart(core_conn, data_factory, tmp_path, mode):
    """Killing an importer mid-insert preserves the prior ledger and permits a clean retry.

    Dependencies:
        A real child process is killed while a SQLAlchemy insert is uncommitted.
        Reprocess also deletes the previous ledger rows inside that transaction;
        those rows must return after termination before startup repair runs.
    """
    raw_text = "Date,Description,Amount\n2026-01-02,Recovery market,-12.34\n2026-01-03,Recovery cafe,-23.45\n"
    statement_id = data_factory.statement(
        statement_type_id=statement_type_id_for_parser(core_conn, "bank_account"),
        raw_text=raw_text,
        extension="csv",
    )
    if mode == "reprocess":
        data_factory.transaction(statement_id=statement_id, description="Prior ledger row", amount=Decimal("9.87"))
    before = core_conn.execute(select(transactions).order_by(transactions.c.id)).mappings().all()
    account_id = core_conn.execute(select(statements.c.account_id).where(statements.c.id == statement_id)).scalar_one()
    token = queue_statement_import_attempt(core_conn, statement_id)

    with interrupted_worker(tmp_path, str(core_conn.engine.url), mode, statement_id, token) as checkpoint:
        assert checkpoint["stage"] == "uncommitted-insert"
        assert checkpoint["inserted_rows"] == 1
        interrupted_id = checkpoint["job_id"]
        assert job_repository.get_job(core_conn, interrupted_id)["status"] == "running"
        core_conn.rollback()

    assert core_conn.execute(select(transactions).order_by(transactions.c.id)).mappings().all() == before
    assert (
        core_conn.execute(select(statements.c.import_status).where(statements.c.id == statement_id)).scalar_one()
        == "running"
    )
    core_conn.rollback()
    init_core_db(core_conn.engine)
    failed_statement = core_conn.execute(select(statements).where(statements.c.id == statement_id)).mappings().one()
    assert failed_statement["import_status"] == "failed"
    assert failed_statement["import_error"] == INTERRUPTED_STATEMENT_IMPORT_ERROR
    assert failed_statement["import_finished_at"] is not None
    failed_job = job_repository.get_job(core_conn, interrupted_id)
    assert failed_job["status"] == "failed"
    assert failed_job["undo_status"] == "unavailable"
    assert "restarted" in failed_job["error"]
    assert core_conn.execute(
        select(background_job_events).where(background_job_events.c.job_id == interrupted_id)
    ).first()
    token = queue_statement_import_attempt(core_conn, statement_id)
    retry_id = runner.submit_background_job(
        "Retry recovered statement",
        import_statement_transactions_job,
        statement_id,
        account_id,
        "bank_account",
        "csv",
        raw_text,
        token,
        replace_existing_transactions=mode == "reprocess",
    )
    completed = wait_for_background_job(retry_id)

    assert "Added 2 transactions" in completed["result"]
    assert job_repository.get_job(core_conn, retry_id)["status"] == "completed"
    rows = core_conn.execute(select(transactions).order_by(transactions.c.tx_date)).mappings().all()
    assert [(row["description"], row["amount"]) for row in rows] == [
        ("Recovery market", Decimal("12.34")),
        ("Recovery cafe", Decimal("23.45")),
    ]
    assert len({row["fingerprint"] for row in rows}) == 2
    assert (
        core_conn.execute(select(statements.c.import_status).where(statements.c.id == statement_id)).scalar_one()
        == "completed"
    )


def test_terminated_provider_request_preserves_unknown_rows_and_retries_after_restart(
    core_conn, data_factory, tmp_path, monkeypatch
):
    """A killed in-flight provider request leaves the ledger unchanged and safely retryable."""
    statement_id = data_factory.statement()
    transaction_id = data_factory.transaction(statement_id=statement_id, description="Recovery unknown merchant")
    before = core_conn.execute(select(transactions)).mappings().all()
    core_conn.commit()

    with interrupted_worker(tmp_path, str(core_conn.engine.url), "ai-request", statement_id) as checkpoint:
        assert checkpoint["stage"] == "provider-request"
        interrupted_id = checkpoint["job_id"]
        assert job_repository.get_job(core_conn, interrupted_id)["status"] == "running"
        core_conn.execute(update(accounts).values(name="Account writable during provider request"))
        core_conn.commit()

    assert core_conn.execute(select(transactions)).mappings().all() == before
    core_conn.rollback()
    init_core_db(core_conn.engine)
    assert job_repository.get_job(core_conn, interrupted_id)["status"] == "failed"
    core_conn.rollback()
    request = LLMRequestStub(llm_response_scenario(llm_result("Food", 0.96)))
    monkeypatch.setattr(llm, "request_llm_categories", request)
    retry_id = runner.submit_background_job(
        "Retry recovered AI request", categorize_statement_unknown_transactions_job, statement_id
    )
    completed = wait_for_background_job(retry_id)

    assert completed["status"] == "completed"
    assert len(request.calls) == 1
    rows = core_conn.execute(select(transactions)).mappings().all()
    assert len(rows) == 1
    assert rows[0]["id"] == transaction_id
    assert rows[0]["category"] == "Food"
    assert rows[0]["category_source"] == "ai"
    assert rows[0]["needs_review"] == 0
