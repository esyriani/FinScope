"""Disposable child-process checkpoints for real interruption tests.

The parent supplies an isolated database through environment settings and kills
this process at an uncommitted statement insert or a fake provider request.
No production process or external provider is contacted.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from subprocess import PIPE, Popen
from unittest.mock import patch

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.sql.dml import Insert

from finance_app.background import runner
from finance_app.database.engine import get_database_engine
from finance_app.database.tables import statements, transactions
from finance_app.modules.categories import llm
from finance_app.modules.upload.ai_workflow import categorize_statement_unknown_transactions_job
from finance_app.modules.upload.workflow import import_statement_transactions_job
from tests.support.network import install_network_guard


@contextmanager
def interrupted_worker(tmp_path, database_url, mode, statement_id, import_token=""):
    """Kill and join an isolated child after it reports a real workflow checkpoint."""
    config_path = tmp_path / "recovery-config.ini"
    config_path.write_text("[api_keys]\nopenai_api_key =\n", encoding="utf-8")
    environment = {
        **os.environ,
        "FINANCE_CONFIG_FILE": str(config_path),
        "FINANCE_DATABASE_URL": database_url,
        "OPENAI_API_KEY": "",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    command = [sys.executable, "-B", "-m", "tests.support.recovery_worker", mode, str(statement_id), import_token]
    with Popen(
        command,
        cwd=Path(__file__).resolve().parents[2],
        env=environment,
        stdin=PIPE,
        stdout=PIPE,
        stderr=PIPE,
        text=True,
    ) as process:
        with ThreadPoolExecutor(max_workers=1) as reader:
            ready = reader.submit(process.stdout.readline)
            try:
                line = ready.result(timeout=15)
                assert line, f"Recovery worker exited before its checkpoint: {process.stderr.read()}"
                checkpoint = json.loads(line)
                assert process.poll() is None
                yield checkpoint
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
        assert process.returncode != 0, "The worker must be terminated rather than completing normally."


def pause_at_checkpoint(**details):
    """Notify the parent only after the real worker reached the intended boundary."""
    print(json.dumps({"job_id": runner.current_job_id(), **details}), flush=True)
    sys.stdin.readline()
    raise RuntimeError("The parent must terminate the checkpointed worker.")


def pause_after_transaction_insert(conn, cursor, statement, parameters, context, executemany):
    """Hold the first imported ledger row inside its live uncommitted transaction."""
    del cursor, statement, parameters, executemany
    compiled = context.compiled
    if compiled is not None and isinstance(compiled.statement, Insert) and compiled.statement.table is transactions:
        count = conn.execute(select(func.count()).select_from(transactions)).scalar_one()
        pause_at_checkpoint(stage="uncommitted-insert", inserted_rows=count)


def paused_provider_request(*args):
    """Block instead of calling an AI provider after the real preparation phase."""
    del args
    pause_at_checkpoint(stage="provider-request")


def main():
    """Run one background workflow until the parent forcibly terminates this process."""
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("import", "reprocess", "ai-request"))
    parser.add_argument("statement_id", type=int)
    parser.add_argument("import_token")
    args = parser.parse_args()
    with pytest.MonkeyPatch.context() as monkeypatch:
        install_network_guard(monkeypatch)
        engine = get_database_engine()
        if args.mode == "ai-request":
            with patch.object(llm, "request_llm_categories", paused_provider_request):
                job_id = runner.submit_background_job(
                    "Recovery AI request", categorize_statement_unknown_transactions_job, args.statement_id
                )
                runner.active_job_records()[0]["_future"].result(timeout=60)
        else:
            with engine.connect() as conn:
                statement = (
                    conn.execute(select(statements).where(statements.c.id == args.statement_id)).mappings().one()
                )
            event.listen(engine, "after_cursor_execute", pause_after_transaction_insert)
            job_id = runner.submit_background_job(
                "Recovery statement import",
                import_statement_transactions_job,
                args.statement_id,
                statement["account_id"],
                "bank_account",
                "csv",
                statement["raw_text"],
                args.import_token,
                replace_existing_transactions=args.mode == "reprocess",
            )
            runner.active_job_records()[0]["_future"].result(timeout=60)
        raise AssertionError(f"Recovery job unexpectedly completed: {job_id}")


if __name__ == "__main__":
    main()
