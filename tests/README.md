# Writing and documenting tests

Automated tests are executable specifications. Their documentation explains the
behavior and its rationale without repeating the setup, execution, or assertions.
This is the authoritative guide for test authors. See [Testing](../docs/testing.md)
for infrastructure, execution, coverage reporting, and diagnostic lanes, and
[Functional test coverage](../docs/test-coverage.md) for evidence by feature and
business rule.

## Test suite layout

Tests are organized by the layer they primarily exercise:

- [unit/](unit/): isolated helpers, parsers, presenters, and pure domain logic.
- [integration/](integration/): database-backed workflows, repositories, services, and cross-module behavior.
- [routes/](routes/): Flask route/controller tests using the test client.
- [smoke/](smoke/): high-value happy-path workflows across routes, background jobs, and persistence.
- [optional/](optional/): opt-in environment-specific or long-running checks excluded from default pytest runs.
- [frontend/](frontend/): Vitest/jsdom browser-behavior tests for first-party static JavaScript.
- [mutation/](mutation/): on-demand Cosmic Ray configurations selecting existing tests; not another default pytest suite.
- [support/](support/): shared test helpers for CSRF setup, database row factories, background job capture, and deterministic LLM stubs.

These classifications describe different dimensions. Unit and integration describe
scope; route and frontend identify boundaries; smoke describes workflow purpose;
optional describes execution policy; mutation assesses test effectiveness. The
directories and existing markers remain the operational selections. Do not add
positive, negative, boundary, security, or regression markers for documentation.

Smoke workflows run through Flask test clients and process-local workers. Frontend
tests use jsdom. Neither provides full browser-based end-to-end validation.

For development dependency setup and the full
formatter, linter, type-checker, frontend, and pytest gate, see
[Developer guide](../docs/developer-guide.md#quality-checks).

## Test guidelines

The suite should maximize confidence per test, not preserve a historical
test count. Keep or add a test when it protects meaningful behavior, a layer
boundary, a financial invariant, or a regression that a maintainer would expect
to catch locally.

Use the lowest layer that can prove the behavior:

- Unit tests cover pure helpers, presenters, parsers, validation, formatting,
  and query-building logic without database or Flask side effects.
- Integration tests cover repositories, services, database constraints,
  imports, financial calculations, transaction boundaries, and cross-module
  workflows.
- Route tests cover HTTP behavior, authentication and authorization, redirects,
  submitted payloads, JSON responses, and rendered state visible to users.
- Frontend tests execute selected browser-side JavaScript in jsdom and should
  cover dynamic DOM behavior that static source assertions cannot prove.
- Smoke tests cover critical application happy paths through Flask clients. One
  smoke test should usually replace many duplicated route-level happy-path checks.

Prefer behavior-focused assertions over copy, layout, or implementation
snapshots. Exact HTML, JavaScript, and CSS assertions should protect escaping,
asset contracts, or serialization regressions. Keep financial, security, and
destructive-workflow invariants covered at the lowest useful layer.

Keep smoke tests broad and light. They should prove that an important workflow
still reaches its happy-path outcome, while detailed route copy, exact HTML,
pagination, sorting, and cleanup assertions belong in route or integration
tests.

## Names, documentation, and readability

Each Python test needs a descriptive function name and a concise behavior
docstring. Prefer `test_<behavior>_<condition>_<expected_outcome>` as guidance,
not a grammatical rule. Keep names that already communicate the contract, such as
`test_reimbursement_allocation_rejects_non_positive_match_amount` in
[reimbursement services](integration/test_reimbursements_service.py).

Use one coherent behavior or scenario per test. Multiple assertions are useful
when they jointly establish that outcome, including response, persistence, and
absence of unintended effects. Arrange–Act–Assert should be readable through
spacing and local names; the section comments below are optional.

### Level 1: Standard automated test

Use this level by default. A Python docstring states what is verified and under
what condition, without enumerating the code below it.

```python
def test_behavior_under_specific_condition():
    """Verify the expected behavior under the relevant condition."""
    # Arrange
    ...

    # Act
    ...

    # Assert
    ...
```

For example,
`test_credit_card_import_marks_card_and_checking_payments_as_non_reportable` in
[account payment imports](integration/test_account_payment_import.py) already
explains that card payments must not count as spending or income. It does not
need an expanded template.

JavaScript tests use descriptive `describe` and `it` statements. Individual tests
do not require JSDoc. Name the observable outcome, as in
`ignores stale responses after a newer refresh wins the same target` in
[AJAX behavior](frontend/ajax-actions.test.js).

```javascript
describe("feature or component behavior", () => {
    it("produces the expected outcome under a specific condition", () => {
        // Arrange

        // Act

        // Assert
    });
});
```

### Level 2: Annotated automated test

Expand documentation only when the rationale or assumptions are non-obvious:
financial conventions, rule precedence, allocation limits, simulated concurrency,
authorization, privacy, rollback, import restoration, processing cancellation,
or architectural boundaries. Keep the first behavior sentence; all other sections
are optional. A short explanatory comment can be clearer than a longer docstring.

```python
def test_behavior_under_specific_condition():
    """Describe the behavior being verified.

    Rationale:
        Explain the business rule, invariant, or regression being protected.

    Preconditions:
        Document non-obvious conditions, if necessary.

    Dependencies:
        Explain relevant real, mocked, or simulated dependencies.

    Reference:
        Link to a requirement, design decision, documentation section, or issue.
    """
    ...
```

See `test_dashboard_and_reports_apply_same_classification_scope` in
[financial correctness](integration/test_financial_correctness.py) for shared
classification semantics and [database concurrency](integration/test_database_concurrency.py)
for the distinction between simulated competing writes and real concurrent
connections. Comments should explain why particular values or dependencies matter,
not narrate function calls. Do not populate unused sections or mechanically expand
every test.

### Level 3: Complete scenario specification

Use a separate Markdown scenario only for manual checks, acceptance requiring a
human, browser workflows without automation, or operational scenarios that cannot
be adequately explained alongside one automated test. Do not mirror every route,
integration, or smoke test in prose. Create a scenario only when there is a concrete
validation need, using this template:

```markdown
## [Scenario ID] — [Descriptive title]

**Feature:**
**Test type:**
**Priority:**
**Execution:** Manual / Automated
**Reference:**

### Objective

### Preconditions

### Environment and dependencies

### Test data

### Test procedure

| Step | Action | Expected result |
|------|--------|-----------------|
| 1    |        |                 |

### Postconditions

### Cleanup

### Automated test references
```

## Assertions and parameterized scenarios

A test oracle is the evidence that decides whether behavior is correct. Prefer
independently calculated expected amounts, explicit state transitions, exact
selected identities, and unchanged-state checks for rejected operations. Do not
derive expectations by calling the same production helper being tested. For
money, retain Decimal values through calculation; explain non-obvious expected
totals and sign conventions, using exact cents where that is the contract.

Checking that two views agree is useful but can preserve a shared mistake. The
classification-scope test above also checks independently specified totals.
Likewise, an HTTP success or flash alone does not prove a password changed or a
write committed. Check persistent effects at the appropriate lower layer.

Use parameterization when cases share one behavioral contract. Include meaningful
boundary and invalid cases when required by a behavior change; do not add cases
just to fill categories. Use descriptive `pytest.param(..., id="...")` or `ids`
when generated node IDs obscure the scenario. Keep values visible in the data;
avoid repeating them in prose. Financial classification cases in
[financial correctness](integration/test_financial_correctness.py) illustrate
scenario IDs and independently specified expected totals.

Before renaming a test or changing parameter IDs, search for its node ID in
[mutation configurations](mutation/), [profile selections](../tools/cosmic_ray_profile_tests.py),
other tooling, CI, and documentation. Update dependent selections and references.
Do not change test behavior just to standardize formatting.

## Boundaries and evidence

- Persistence tests should identify transaction, constraint, rollback, or backend
  assumptions when they are not obvious. Default database fixtures use SQLite.
  MySQL dialect compilation is evidence about SQL shape, not live MySQL behavior;
  only the opt-in live lane exercises that backend.
- Route tests protect HTTP contracts, authentication and authorization, redirects,
  CSRF, rendered semantics, and relevant stored effects. Use the named clients
  and parser-backed HTML helpers described below.
- Frontend tests should assert observable DOM changes, events, validation, and
  asynchronous outcomes with [DOM helpers](frontend/support/dom.js). Stubbed
  ECharts and downloads do not verify browser rendering or downloaded files.
- Keep deterministic rules/history decisions, prompt/request construction,
  provider parsing/validation, orchestration, failures, and privacy checks distinct
  from actual AI categorization quality. Inject collaborators from
  [LLM fakes](support/llm.py); the global network guard is intentional. The
  [AI oracle](../docs/testing.md#ai-categorization-oracle) is a separate opt-in
  evaluation and must not be invoked as part of ordinary test authoring.

Update [functional coverage](../docs/test-coverage.md) when materially new
behaviors are introduced, modified, or removed. Incidental refactoring needs no
matrix update unless references become invalid. Link representative assertions
by file and function name, without source line numbers or an inventory of every
case. Missing evidence is a gap to investigate, not a reason to duplicate a
behavior at every layer.

## Fixtures and shared helpers

Prefer helpers from [tests/support](support/) for common setup. Database helpers
use SQLAlchemy Core table metadata and work with the raw `core_conn` fixture. The
`data_factory` fixture exposes shared builders for users, accounts, statements,
transactions, rules, and tags. Do not duplicate this setup in individual tests.

For HTML route assertions, prefer parser-backed helpers from
[tests/support/html.py](support/html.py) over broad `response.data` byte checks. Use raw markup
assertions only when exact serialization is what the test is protecting.
Asset reference assertions should also use [tests/support/html.py](support/html.py) so hashed
asset checks stay parser-backed and shared across route files.

Route tests that submit forms or JSON should prefer `csrf_client` or
`anonymous_csrf_client`; those wrappers inject CSRF form fields or JSON headers
automatically. Route authorization tests should prefer the named client fixtures
for common user states: `owner_client`, `editor_client`, `viewer_client`,
`anonymous_client`, `stale_session_client`, and
`must_change_password_client`.

Route and workflow tests that assert queued background work should prefer
`capture_background_jobs` from [tests/support/jobs.py](support/jobs.py) instead of local
monkeypatch recorders.

Real allocation, owner bootstrap/handoff, and statement-claim contention scenarios use
[tests/support/concurrency.py](support/concurrency.py) with independent connections
to disposable SQLite or MySQL databases. SQLAlchemy events coordinate overlapping
writes; repository locks and validation queries remain real. Handoff contention
also exercises a request that read the former owner before the winner committed,
including MySQL repeatable-read behavior. For forced interruption,
[tests/support/recovery_worker.py](support/recovery_worker.py) runs an isolated
Python child, installs the network guard in that child, and kills and joins it at
an uncommitted insert or fake provider request. Keep process termination confined
to these fixture-owned children. The recovery tests then invoke the real database
startup path and retry through the background runner.

Frontend modal scenarios can reuse `stubBootstrapModals` from
[frontend/support/dom.js](frontend/support/dom.js). It models modal visibility and
lifecycle events; it does not prove Bootstrap focus trapping or focus restoration.
Use `loadBootstrap` from the same helper when the real bundled Bootstrap behavior
is the regression boundary. Calendar dismissal and the transaction template dropdown
tests use that bundle rather than a modal/tooltip stub; layout and screen-reader
behavior still require browser checks.

Pytest markers are assigned automatically from the directory layout. The plain
full-suite command enforces strict markers, warnings as errors, parallel
execution, collection from [tests/](./), and no coverage run.
The suite also blocks socket connections globally; LLM and other external
integration tests should inject fake clients or request functions. The optional
MySQL lane permits connections to its test server.
Live MySQL checks live in [optional/mysql](optional/mysql/) and require
`FINSCOPE_TEST_MYSQL_URL`; run them with `pytest -n 0 -m "optional and mysql"`.
Future expensive pytest-backed lanes, such as mutation-testing checks, should
also live under [optional](optional/) and use `optional` plus a narrower
capability marker.

Quality gates in [tests/unit](unit/) keep the curated structure from drifting. They
verify pytest defaults, documented layer directories, shared background-job
recorder usage in route tests, and selected architecture boundaries. File
lengths and historical test counts are not quality gates.

`presentation_app` registers the real blueprints, Jinja filters, asset helpers,
and translation helper, but does not initialize a database, authentication, or
request-time runtime settings. Use the full `app` fixture when testing those
boundaries or rendering a complete page through HTTP.

## Run selections

<details open>
<summary>Windows PowerShell</summary>

```powershell
.\.venv\Scripts\python.exe -B -m pytest
.\.venv\Scripts\python.exe -B -m pytest -m unit
.\.venv\Scripts\python.exe -B -m pytest -m integration
.\.venv\Scripts\python.exe -B -m pytest -m route
.\.venv\Scripts\python.exe -B -m pytest -m "not slow"
.\.venv\Scripts\python.exe -B -m pytest tests\smoke
.\.venv\Scripts\python.exe -B -m pytest -n 0 -m "optional and mysql"
```

</details>

<details>
<summary>Windows cmd</summary>

```bat
.venv\Scripts\python.exe -B -m pytest
.venv\Scripts\python.exe -B -m pytest -m unit
.venv\Scripts\python.exe -B -m pytest -m integration
.venv\Scripts\python.exe -B -m pytest -m route
.venv\Scripts\python.exe -B -m pytest -m "not slow"
.venv\Scripts\python.exe -B -m pytest tests\smoke
.venv\Scripts\python.exe -B -m pytest -n 0 -m "optional and mysql"
```

</details>

<details>
<summary>macOS</summary>

```bash
.venv/bin/python -B -m pytest
.venv/bin/python -B -m pytest -m unit
.venv/bin/python -B -m pytest -m integration
.venv/bin/python -B -m pytest -m route
.venv/bin/python -B -m pytest -m "not slow"
.venv/bin/python -B -m pytest tests/smoke
.venv/bin/python -B -m pytest -n 0 -m "optional and mysql"
```

</details>

<details>
<summary>Linux</summary>

```bash
.venv/bin/python -B -m pytest
.venv/bin/python -B -m pytest -m unit
.venv/bin/python -B -m pytest -m integration
.venv/bin/python -B -m pytest -m route
.venv/bin/python -B -m pytest -m "not slow"
.venv/bin/python -B -m pytest tests/smoke
.venv/bin/python -B -m pytest -n 0 -m "optional and mysql"
```

</details>

Capability markers are also added automatically:

- `db`: tests using the database fixture.
- `flask`: tests using the Flask app, request context, or test client.
- `slow`: currently applied to smoke tests.
- `optional`: opt-in tests excluded from default local and pull request runs.
- `mysql`: live MySQL runtime tests requiring `FINSCOPE_TEST_MYSQL_URL`.
- `mutation`: reserved for optional future mutation-testing checks.
