# Testing

The FinScope test suite is organized by layer and uses strict pytest markers.
The default pytest configuration runs tests in parallel with pytest-xdist,
collects tests only from [tests/](../tests/), skips coverage by default for
speed, excludes `optional` tests, and treats warnings as errors.
An autouse network guard blocks socket connections in every test; external
integrations such as LLM providers must be exercised through injected fakes.
The optional MySQL lane deliberately permits connections to its disposable
database server.

See [Writing and documenting tests](../tests/README.md) for naming, templates,
fixtures, assertions, and test-layer selection. [Functional test coverage](test-coverage.md)
maps features and business rules to assertions and records known gaps. Line and
branch coverage, mutation results, and live AI accuracy measure different
properties; none substitutes for that behavior-level evidence.

## Run the suite

Full suite:

<details open>
<summary>Windows PowerShell</summary>

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
.\.venv\Scripts\python.exe -B -m pytest
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
set "PYTHONDONTWRITEBYTECODE=1"
.venv\Scripts\python.exe -B -m pytest
```

</details>

<details>
<summary>macOS</summary>

```bash
export PYTHONDONTWRITEBYTECODE=1
.venv/bin/python -B -m pytest
```

</details>

<details>
<summary>Linux</summary>

```bash
export PYTHONDONTWRITEBYTECODE=1
.venv/bin/python -B -m pytest
```

</details>

By layer, during local iteration:

<details open>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python.exe -B -m pytest -m unit
.\.venv\Scripts\python.exe -B -m pytest -m integration
.\.venv\Scripts\python.exe -B -m pytest -m route
.\.venv\Scripts\python.exe -B -m pytest -m smoke
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
.venv\Scripts\python.exe -B -m pytest -m unit
.venv\Scripts\python.exe -B -m pytest -m integration
.venv\Scripts\python.exe -B -m pytest -m route
.venv\Scripts\python.exe -B -m pytest -m smoke
```

</details>

<details>
<summary>macOS</summary>

```bash
.venv/bin/python -B -m pytest -m unit
.venv/bin/python -B -m pytest -m integration
.venv/bin/python -B -m pytest -m route
.venv/bin/python -B -m pytest -m smoke
```

</details>

<details>
<summary>Linux</summary>

```bash
.venv/bin/python -B -m pytest -m unit
.venv/bin/python -B -m pytest -m integration
.venv/bin/python -B -m pytest -m route
.venv/bin/python -B -m pytest -m smoke
```

</details>

Other useful selections:

<details open>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python.exe -B -m pytest -m "not slow"
.\.venv\Scripts\python.exe -B -m pytest -m "db and not smoke"
.\.venv\Scripts\python.exe -B -m pytest tests\unit\test_merchant_normalization.py
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
.venv\Scripts\python.exe -B -m pytest -m "not slow"
.venv\Scripts\python.exe -B -m pytest -m "db and not smoke"
.venv\Scripts\python.exe -B -m pytest tests\unit\test_merchant_normalization.py
```

</details>

<details>
<summary>macOS</summary>

```bash
.venv/bin/python -B -m pytest -m "not slow"
.venv/bin/python -B -m pytest -m "db and not smoke"
.venv/bin/python -B -m pytest tests/unit/test_merchant_normalization.py
```

</details>

<details>
<summary>Linux</summary>

```bash
.venv/bin/python -B -m pytest -m "not slow"
.venv/bin/python -B -m pytest -m "db and not smoke"
.venv/bin/python -B -m pytest tests/unit/test_merchant_normalization.py
```

</details>

Coverage and warning gates:

Warnings are always test failures. Run coverage deliberately when needed:

Coverage is scoped to production Python (`finance_app`) in `pyproject.toml`;
test files must not inflate the result. The commands below retain the existing
93 percent **line coverage** gate. For a separate branch diagnostic, run:

```powershell
.\.venv\Scripts\python.exe -B -m pytest --cov=finance_app --cov-branch --cov-report=term-missing
```

With `--cov-branch`, the `Cover` column combines statements and branch exits;
it is not directly comparable to the line-only gate. Prioritize uncovered
financial, authorization, privacy, rollback, and job-lifecycle decisions rather
than chasing a uniform percentage in presenters or defensive display fallbacks.
Python coverage does not measure browser JavaScript: frontend runtime tests
execute DOM behavior, formatting and escaping separately through Vitest.

<details open>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python.exe -B -m pytest --cov=finance_app --cov-report=term-missing --cov-fail-under=93
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
.venv\Scripts\python.exe -B -m pytest --cov=finance_app --cov-report=term-missing --cov-fail-under=93
```

</details>

<details>
<summary>macOS</summary>

```bash
.venv/bin/python -B -m pytest --cov=finance_app --cov-report=term-missing --cov-fail-under=93
```

</details>

<details>
<summary>Linux</summary>

```bash
.venv/bin/python -B -m pytest --cov=finance_app --cov-report=term-missing --cov-fail-under=93
```

</details>

## Optional test lanes

The default suite stays fast and SQLite-backed. Slower or environment-specific
checks live under [tests/optional/](../tests/optional/) and must be marked
`optional` plus a capability marker such as `mysql` or `mutation`. Use this
pattern for live backend checks, mutation testing, or future long-running gates
that should be run deliberately rather than on every local edit.

Live MySQL coverage requires a server URL with permission to create and drop
temporary databases. The configured database name is used only as a safe prefix;
each test creates a disposable database with a unique suffix and drops it during
teardown.

<details open>
<summary>Windows PowerShell</summary>

```powershell
$env:FINSCOPE_TEST_MYSQL_URL = "mysql+pymysql://root:password@127.0.0.1:3306/finscope_test?charset=utf8mb4"
.\.venv\Scripts\python.exe -B -m pytest -n 0 -m "optional and mysql"
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
set "FINSCOPE_TEST_MYSQL_URL=mysql+pymysql://root:password@127.0.0.1:3306/finscope_test?charset=utf8mb4"
.venv\Scripts\python.exe -B -m pytest -n 0 -m "optional and mysql"
```

</details>

<details>
<summary>macOS</summary>

```bash
export FINSCOPE_TEST_MYSQL_URL="mysql+pymysql://root:password@127.0.0.1:3306/finscope_test?charset=utf8mb4"
.venv/bin/python -B -m pytest -n 0 -m "optional and mysql"
```

</details>

<details>
<summary>Linux</summary>

```bash
export FINSCOPE_TEST_MYSQL_URL="mysql+pymysql://root:password@127.0.0.1:3306/finscope_test?charset=utf8mb4"
.venv/bin/python -B -m pytest -n 0 -m "optional and mysql"
```

</details>

GitHub Actions keeps the normal quality and test jobs on every push and pull
request. The optional MySQL job runs only from manual workflow dispatches and
the scheduled weekly workflow.

### AI categorization oracle

FinScope includes an on-demand AI categorization oracle for locally labeled
transaction samples under `runtime/llm_eval/`. It is a diagnostic quality gate,
not part of pytest or CI, because live mode can call the configured AI provider
and uses local private finance data.

Validation is offline and safe to run at any time:

<details open>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python.exe -B tools\llm_categorization_eval.py --input runtime\llm_eval\llm_categorization_oracle.xlsx
```

</details>

Live provider scoring requires the explicit `--live` flag. Use `--mode cold`
for taxonomy-only new-account behavior, `--mode rules` for rule evidence,
`--mode full` for the realistic prompt context with rule and historical
evidence, or `--mode all` for the ablation suite. Live runs write JSON and
Markdown reports beside the oracle workbook unless output paths are provided.

<details>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python.exe -B tools\llm_categorization_eval.py --input runtime\llm_eval\llm_categorization_oracle.xlsx --live --mode full
.\.venv\Scripts\python.exe -B tools\llm_categorization_eval.py --input runtime\llm_eval\llm_categorization_oracle.xlsx --live --mode all
```

</details>

### Rule-engine mutation experiment

FinScope includes on-demand Cosmic Ray profiles for selected domain and workflow
boundaries. The original rule-engine experiment mutates only
[src/finance_app/modules/rules/engine.py](../src/finance_app/modules/rules/engine.py)
and runs the existing rule-engine focused tests from
[tests/mutation/cosmic-ray-rules-engine.toml](../tests/mutation/cosmic-ray-rules-engine.toml). This campaign
is a diagnostic tool for test-suite analysis, not a CI gate.

Activate the development virtual environment before running Cosmic Ray so the
`cosmic-ray` command itself resolves to the project install. The config invokes
[tools/cosmic_ray_rule_engine_tests.py](../tools/cosmic_ray_rule_engine_tests.py),
which locates the repo virtualenv and runs the focused pytest selection.
Session databases and dumps should stay under `runtime/mutation/`, which is not
committed.

<details open>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\Activate.ps1
cosmic-ray baseline tests/mutation/cosmic-ray-rules-engine.toml
New-Item -ItemType Directory -Force -Path runtime\mutation | Out-Null
cosmic-ray init --force tests/mutation/cosmic-ray-rules-engine.toml runtime\mutation\rules-engine.sqlite
cosmic-ray exec tests/mutation/cosmic-ray-rules-engine.toml runtime\mutation\rules-engine.sqlite
cosmic-ray dump runtime\mutation\rules-engine.sqlite > runtime\mutation\rules-engine-dump.jsonl
python tools\cosmic_ray_summary.py runtime\mutation\rules-engine-dump.jsonl
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
.venv\Scripts\activate.bat
cosmic-ray baseline tests/mutation/cosmic-ray-rules-engine.toml
if not exist runtime\mutation mkdir runtime\mutation
cosmic-ray init --force tests/mutation/cosmic-ray-rules-engine.toml runtime\mutation\rules-engine.sqlite
cosmic-ray exec tests/mutation/cosmic-ray-rules-engine.toml runtime\mutation\rules-engine.sqlite
cosmic-ray dump runtime\mutation\rules-engine.sqlite > runtime\mutation\rules-engine-dump.jsonl
python tools\cosmic_ray_summary.py runtime\mutation\rules-engine-dump.jsonl
```

</details>

<details>
<summary>macOS</summary>

```bash
source .venv/bin/activate
cosmic-ray baseline tests/mutation/cosmic-ray-rules-engine.toml
mkdir -p runtime/mutation
cosmic-ray init --force tests/mutation/cosmic-ray-rules-engine.toml runtime/mutation/rules-engine.sqlite
cosmic-ray exec tests/mutation/cosmic-ray-rules-engine.toml runtime/mutation/rules-engine.sqlite
cosmic-ray dump runtime/mutation/rules-engine.sqlite > runtime/mutation/rules-engine-dump.jsonl
python tools/cosmic_ray_summary.py runtime/mutation/rules-engine-dump.jsonl
```

</details>

<details>
<summary>Linux</summary>

```bash
source .venv/bin/activate
cosmic-ray baseline tests/mutation/cosmic-ray-rules-engine.toml
mkdir -p runtime/mutation
cosmic-ray init --force tests/mutation/cosmic-ray-rules-engine.toml runtime/mutation/rules-engine.sqlite
cosmic-ray exec tests/mutation/cosmic-ray-rules-engine.toml runtime/mutation/rules-engine.sqlite
cosmic-ray dump runtime/mutation/rules-engine.sqlite > runtime/mutation/rules-engine-dump.jsonl
python tools/cosmic_ray_summary.py runtime/mutation/rules-engine-dump.jsonl
```

</details>

### Focused feature mutation profiles

The focused profiles `transaction-backup`, `transaction-approval`, and
`dashboard-scope` cover backup CSV restoration and duplicate handling,
approval state and confidence thresholds, and Dashboard classification filters.
Their configurations are under `tests/mutation/cosmic-ray-<profile>.toml` and
use two pytest-xdist workers. Baseline tests can be run without mutation:

```powershell
.\.venv\Scripts\python.exe -B tools/cosmic_ray_profile_tests.py transaction-backup --workers 2
.\.venv\Scripts\python.exe -B tools/cosmic_ray_profile_tests.py transaction-approval --workers 2
.\.venv\Scripts\python.exe -B tools/cosmic_ray_profile_tests.py dashboard-scope --workers 2
```

Additional configurations select financial reporting, analytics, reimbursement,
review, categorization, import, normalization, and statistical tests. Consult
[tests/mutation/](../tests/mutation/) and the profile registry in
[tools/cosmic_ray_profile_tests.py](../tools/cosmic_ray_profile_tests.py) for the
current targets and exact selections. These configurations are not collected
pytest cases; the `mutation` marker remains reserved for a future optional
pytest-backed lane.

Run Cosmic Ray only in an isolated source copy with the development virtualenv
on `PATH`, not in the checkout serving a running FinScope instance. Include
uncommitted source changes in that copy, but exclude runtime data, local
configuration, secrets, and `.git`. Store session databases, selected-mutant
manifests, diffs, and outputs under the ignored `runtime/mutation/` directory.
For bounded diagnostic runs, report the selection method and number of mutants
actually executed; do not present a sampled score as exhaustive feature coverage.
Review surviving mutants for real assertion gaps, equivalent behavior, and
out-of-scope code before interpreting the results.

## Code quality checks

Install the developer tools before running formatter, linter, or type-checker
commands. Frontend checks require Node.js 20+ with npm:

<details open>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm ci
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm ci
```

</details>

<details>
<summary>macOS</summary>

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
npm ci
```

</details>

<details>
<summary>Linux</summary>

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
npm ci
```

</details>

Run the current quality checks from the repository root:

<details open>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python.exe -B -m black --check .
.\.venv\Scripts\python.exe -B -m djlint src/finance_app/templates --profile=jinja --lint
.\.venv\Scripts\python.exe -B -m ruff check .
.\.venv\Scripts\python.exe -B -m mypy
npm run lint:frontend
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
.venv\Scripts\python.exe -B -m black --check .
.venv\Scripts\python.exe -B -m djlint src/finance_app/templates --profile=jinja --lint
.venv\Scripts\python.exe -B -m ruff check .
.venv\Scripts\python.exe -B -m mypy
npm run lint:frontend
```

</details>

<details>
<summary>macOS</summary>

```bash
.venv/bin/python -B -m black --check .
.venv/bin/python -B -m djlint src/finance_app/templates --profile=jinja --lint
.venv/bin/python -B -m ruff check .
.venv/bin/python -B -m mypy
npm run lint:frontend
```

</details>

<details>
<summary>Linux</summary>

```bash
.venv/bin/python -B -m black --check .
.venv/bin/python -B -m djlint src/finance_app/templates --profile=jinja --lint
.venv/bin/python -B -m ruff check .
.venv/bin/python -B -m mypy
npm run lint:frontend
```

</details>

The same quality gates run in GitHub Actions for every push and pull request.

Mypy is configured in [pyproject.toml](../pyproject.toml) for [sitecustomize.py](../sitecustomize.py) and the production
application package. Djlint checks Jinja templates in lint-only mode. Frontend
checks are configured through npm scripts: Prettier checks formatting for
first-party static JavaScript, CSS, and frontend runtime tests; ESLint checks
browser JavaScript and the frontend tests; Stylelint checks first-party CSS; and
Vitest runs jsdom browser-behavior tests for selected static assets. Vendored
browser libraries are excluded.

## Browser acceptance checks

These targeted Level 3 checks complement jsdom and Flask-client tests. Use a
disposable database, a synthetic owner/account, and synthetic transactions only.
Keep the real Bootstrap assets. Inject a deterministic AI request fake and block
outbound provider connections; do not use a real API key. Record the browser,
viewport, language, theme, observations, and unresolved findings for each run.

| Scenario | Procedure | Expected outcome |
|---|---|---|
| Calendar day details and keyboard focus | Seed two transactions on one day and none on the next. Focus the populated day's Review button, press Enter, inspect the rows, press Escape, repeat with Close, then open the empty day. | The dialog contains only the selected day's rows and totals. Both dismissals restore focus to the trigger after Bootstrap finishes closing. The empty day shows no stale rows. |
| Transaction action dropdown | Open More actions on a synthetic transaction, close it and reopen it. Check the browser console. | The menu opens and closes, retains its accessible label, and produces no Bootstrap multiple-instance error. |
| Recurring decisions and persistence | Seed at least four prior monthly occurrences and a current occurrence. Include the pattern using All confidence. Open Details with Enter, confirm, edit the typical amount, save, reload, and reopen Details. | The decision and amount update in the modal and survive reload. The confirm control reflects the saved decision. |
| Rule impact and explicit application | Seed an unknown transaction matching a manual rule. Choose Preview applying rule, inspect old/new category and affected count, then Apply rule and inspect Transactions. | Preview shows the intended affected row without changing its current category. Application changes that row and returns to Rules. |
| AI estimate, suggestion and apply once | On a synthetic transaction with a different existing category, choose Suggest category. Wait for Review AI usage, choose Run AI against the fake, inspect the suggestion, then Apply once. | Confirmation is disabled while estimating. The suggestion dialog opens after confirmation and the original row remains unchanged until Apply once. Only the selected row changes; other occurrences retain their category. |

The 2026-12-01 check used the Codex in-app Chromium browser at its default
approximately 756 px content width, English, dark theme, a temporary SQLite
database, and a fake Food suggestion at 96% AI confidence. Calendar keyboard
opening, modal focus acquisition and populated-day rows passed; recurring
confirmation/edit/reload, rule preview/apply, and AI estimate/suggestion/apply-once
also passed. Empty-day clearing is covered by the dedicated jsdom scenario; it
was not repeated in this browser run.

The follow-up check on the same date used the same synthetic database and a
desktop viewport (approximately 1265 px wide). Calendar details now restore focus
to the originating day button after either Escape or Close completes. More
actions opens without the prior Bootstrap multiple-instance error. The toggle
retains its accessible label and native title; it no longer owns a competing
Bootstrap tooltip instance. These two findings are resolved, with regression tests
using the actual bundled Bootstrap in jsdom. Assertions for both regressions
failed before their fixes and pass afterward. Browser focus checks wait for the
complete dismissal transition before checking the returned focus.

This is a targeted acceptance run, not an automated browser suite or a complete
accessibility assessment. Screen readers, other viewport sizes, French text fit,
light theme, native file selection/downloads, PNG quality, and spreadsheet opening
still require dedicated checks.

## Markers

- `unit`: isolated helper, parser, presenter, and domain tests.
- `integration`: database-backed service, repository, and workflow tests.
- `route`: Flask route and controller tests.
- `smoke`: high-value happy-path workflow checks. Keep these broad and light;
  put detailed route copy, exact HTML, pagination, sorting, and cleanup
  assertions in route or integration tests.
- `slow`: currently applied to smoke tests.
- `optional`: opt-in tests excluded from default local and pull request runs.
- `mysql`: live MySQL runtime tests requiring `FINSCOPE_TEST_MYSQL_URL`.
- `mutation`: reserved for optional future mutation-testing checks.
- `db`: tests using the database fixture.
- `flask`: tests using Flask app, request context, or test client.

Layer and fixture-related markers are assigned by
[tests/conftest.py](../tests/conftest.py); do not add parallel documentation-only
scenario markers. These classifications describe different dimensions: unit and
integration indicate scope; route and frontend indicate boundaries; smoke is a
cross-layer workflow selection; optional is execution policy; mutation evaluates
the suite's effectiveness. Frontend tests run separately through Vitest rather
than a pytest marker. Smoke workflows use Flask clients, and jsdom simulates
selected browser behavior; neither is a real-browser E2E suite.

## Layout

- [tests/unit/](../tests/unit/)
- [tests/integration/](../tests/integration/)
- [tests/routes/](../tests/routes/)
- [tests/smoke/](../tests/smoke/)
- [tests/optional/](../tests/optional/)
- [tests/frontend/](../tests/frontend/)
- [tests/mutation/](../tests/mutation/)
- [tests/support/](../tests/support/)

See [tests/README.md](../tests/README.md) for authoring conventions and shared
helpers, and [functional coverage](test-coverage.md) for representative evidence
and limitations. This page owns execution guidance rather than duplicating those
references.
