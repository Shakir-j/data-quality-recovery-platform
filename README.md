# AI-Powered Data Quality and Recovery Platform

**Project status** — Milestones 1–6 are approved. Milestones 7–12 are pending.

The local React dashboard accepts CSV files in isolated 24-hour workspaces. FastAPI stores the source in PostgreSQL 18. A separate worker checks structure and user-confirmed validation rules, then resumes from committed progress after an interruption. Review rule failures, compare duplicates and conflicts with the first accepted record and download datasets and reports.

A record that passes validation can still be a duplicate or conflict. Historical structural and validation imports keep their original outcomes and export options. Corrections, JSON intake, machine learning and public deployment remain planned.

[Design and integrity rules](docs/design.md) · [Engineering log and milestones](docs/engineering.md)

## Start and stop on Windows

Start Docker Desktop with the local Linux engine. Open PowerShell in the repository root. The launcher requires Python 3.12 or later and uses the project's private Python 3.14 environment and Node 24 dependencies. For a new installation, [prepare the dependencies first](#reproduce-in-a-fresh-location).

```powershell
python dev.py start
```

Keep this terminal open. Startup waits for the database, upgrades the schema to the current Alembic revision and launches FastAPI, one worker and Vite. Use **[http://127.0.0.1:5173/](http://127.0.0.1:5173/)** exactly. The application checks that browser origin for changes.

- [Backend liveness](http://127.0.0.1:8000/api/v1/health/live) should return `{"status":"live"}`.
- [Database readiness](http://127.0.0.1:8000/api/v1/health/ready) should return `{"status":"ready"}`.
- [API documentation](http://127.0.0.1:8000/docs) and [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) describe the routes. Use the dashboard for session changes. The docs origin is different and the UI needs the custom request header.

To stop the application and its database, run in a second PowerShell at the repository root.

```powershell
python dev.py stop
```

The named volume is retained. Ctrl+C in the foreground runner stops the web servers and worker, leaving the database running. After a reboot, start Docker Desktop and run the start command again. After sleep, try Refresh first. If the servers are still running but unresponsive, run stop followed by start. Never remove the volume to fix a connection issue. If a port is occupied by another application, leave it alone.

## Try a CSV import

1. Open the dashboard. Select **New import** and drop or choose [orders-100.csv](data/samples/orders-100.csv). The synthetic data includes quoted commas, quotes, blank values, padded IDs and a multiline note.
2. Choose **Upload & preview**. Expect eight preview rows, 100 logical data records and eight columns. The first ID is `000001`. Reload or open the draft from history to verify it is already saved.
3. Keep the suggestions, choose **Save & review schema** and check the column types. **Edit schema** returns to the draft. Choose **Confirm & start processing** to freeze the settings. Expect 100 accepted records and zero findings. Small jobs may finish before the first poll.
4. Page through the results and choose **Accepted CSV**. All cells are quoted. Formula-like prefixes get an apostrophe, including in headers. Raw values stay unchanged in storage. Import identifier columns as text to avoid spreadsheet conversion.
5. Reload to confirm history persists. A separate private browser session should see its own empty workspace. Ending a session revokes access. Temporary data stays in the local database after expiry pending the retention milestone.

## Reproduce the reconciliation demo

A **required field** must contain a value. A **business key** determines which rows describe the same entity. Every key component is mandatory. In this demo all three fields are required, but only `order_id` identifies an order. A changed customer or amount under that ID creates a conflict.

1. Choose **New import**, select [reconciliation-demo.csv](data/samples/reconciliation-demo.csv) and choose **Upload & preview**. Set all three columns to required. Keep **order_id** and **customer** as String and **amount** as Decimal. Under **Rules for amount**, set **Minimum** to `0` and enable **Exclusive minimum**.
2. Select **Choose business key columns** and select only **order_id**. Multiple selected columns form one composite key. A missing component fails validation. Save, review the identity policy and confirm processing.
3. Expect 12 rows and two findings. Ten rows pass validation (83.33%). Five are accepted (41.67%), three duplicates (25%), two conflicts (16.67%) and two invalid (16.67%). Percentages are rounded independently.
4. Filter the records and inspect the references. Accepted rows are 1, 2, 6, 8 and 10. Duplicates point from 3 to 1, 7 to 2 and 11 to 10. The original strings `700.0` and `700.00` compare equally. Conflicts change amount on 4 versus 1 and customer on 9 versus 6. Follow the link to the accepted record. Invalid row 5 has a negative amount and row 12 lacks a customer. Row 5 cannot block row 8.
5. Open **Results & export** to revisit completed imports. Compare the four CSV files with the filters. **Reconciliation JSON** includes every original row and direct references. **Findings JSON** covers invalid records. Use JSON to recover original strings when CSV formula protection adds an apostrophe.
6. Upload a fresh copy with the same validation rules and leave full-record matching selected. Expect 7 accepted (58.33%), 3 duplicates, 0 conflicts and 2 invalid. Rows 4 and 9 now qualify for acceptance. The prior import does not participate.

[Focused test fixtures](backend/tests/test_reconciliation.py) cover composite boundaries, missing components, multiple issues, forced hash collisions and matches across processing groups.

## Reproduce the validation demo

Upload [validation-issues.csv](data/samples/validation-issues.csv) using **New import** and **Upload & preview**. Override the suggestions as follows. Open **Rules for** each column to set advanced options. Leave fields optional unless specified, with inclusive bounds, case-sensitive matching, no markers and no trimming unless specified.

To reproduce the type-change check, search for **quantity**. Leave the suggested Decimal selected, set **Minimum** to `1`, then change **Selected type** to Integer. Collapse the rules and check **Minimum ≥ 1**. Clear the search. The editor reports incompatible settings and requires you to repair or remove incompatible comparisons. Verify the saved rules again under **Review schema** before starting.

| Column | Type and settings |
|---|---|
| id | String, digits, required |
| customer | String, required, trim outer whitespace |
| quantity | Integer, minimum 1 |
| price | Decimal, minimum 0, precision 6, scale 2 |
| start, end | Date, YYYY-MM-DD |
| status | String, allowed values `Open` and `Closed` on separate lines |
| subtotal, tax, total | Decimal |
| notes | String |

Use **Add comparison** twice in this order. Set target **end** to **≥** operand **start**, then target **total** to **Equals sum of** operands **subtotal** and **tax**. Save, review, confirm and start. To change frozen settings, upload a fresh copy.

Expect **10 records, 2 accepted, 8 invalid, 11 findings, 20% pass**. The first field is an identifier. Record numbers count logical data rows after the header, including the multiline first row.

For a control run, upload a fresh copy with the same settings except for a blank quantity minimum. Expect 10 findings and two on record 2. Its other errors keep the pass rate at 20%. Existing frozen imports retain the rules originally confirmed.

| Record | Expected evidence |
|---|---|
| 1, 10 | Accepted. Padded IDs, quoted multiline text and exact 0.10 + 0.20 = 0.30 survive. |
| 2 | REQUIRED on customer, MINIMUM on quantity and INVALID_DATE on start (February 30). |
| 3, 4 | INVALID_INTEGER on quantity (1.5), then INVALID_DECIMAL on price (free). |
| 5 | SCALE on price (4.125) and NOT_ALLOWED on status (Pending). |
| 6 | INVALID_DATE on start (04/05/2026 is outside the selected format). |
| 7, 8 | GE fails for end before start, then SUM fails for 6.00 instead of 5.50. |
| 9 | WIDTH only. The final field is absent. |

Inspect record 2 under **Invalid only**. Filter findings by the start date format error for records 2 and 6. The column profile shows three affected start dates including the comparison. **Accepted CSV** contains IDs 0001 and 0010. **Invalid CSV** contains records 2–9 in source order, including the short row. CSV protects `-1` and `=2+2` with an apostrophe. **Findings JSON** contains eight original records with 11 rule references, unescaped field values after JSON decoding, and the summary dictionary. Treat these downloads as sensitive.

Repeat with [validation-clean.csv](data/samples/validation-clean.csv) and the same rules. Expect 2 accepted records, 100% pass, a header-only invalid CSV and an empty report records array. The hand-written expectations in [the integration tests](backend/tests/test_schema_api.py) also cover the orders sample.

## Recovery and retry safety

Open **Recovery & findings** for interrupted, retried or failed jobs and imports with invalid records. Open **Dashboard** for all imports. Progress counts committed records. Recovery is automatic. Do not submit a second copy to retry an interrupted job.

- Each job has up to five attempts. A temporary failure can schedule a retry after 2, 4, 8 or 16 seconds. A lost worker becomes replaceable after 15 seconds without renewal. Delays depend on worker and database availability.
- **Recovering** means a later attempt is running. **Recovered** means it completed. **Failed** is terminal. Review the reason and start a new import after fixing the problem. Only complete imports expose results and exports.

### Reproduce a worker interruption

With the project database running, open another PowerShell in the repository root and run `python dev.py recovery-demo`. This uses the built frontend on a separate loopback port, a separate session cookie and a disposable PostgreSQL schema. Keep the terminal open. Use only the generated synthetic file.

1. Open [the temporary demo](http://127.0.0.1:5174/) in a fresh private window. Choose **New import** and select `%LOCALAPPDATA%\Shakir\DataQualityPlatform\recovery-demo.csv`. Upload and preview. Require all three fields. Choose String for order_id and customer, Decimal for amount with exclusive minimum 0, and order_id alone as the business key. Save, review and confirm.
2. Check **Queued** at 0 of 1,000. Press Enter in the demo terminal. A dedicated worker exits after committing 250. Wait about 15 seconds for **Interrupted** on attempt 1. Verify there are no exports. Reopen the import from **Recovery & findings**.
3. Press Enter again. Expect **Recovered** on attempt 2, 1,000 saved, 700 validation passes, 400 accepted, 150 duplicates, 150 conflicts, 300 invalid and 300 findings. Under **Duplicates only**, inspect 251 → 1. Under **Conflicts only**, inspect 252 → 250 with the amount highlighted.
4. Capture the interrupted progress, recovered summary and comparison for review. Close the demo tab and press Enter once more to release the temporary schema. The generated CSV stays in the private project folder. The normal launcher uses port 5173 and needs no manual intervention.

## Input contract and limits

- Use plain UTF-8 CSV with optional BOM, a comma separator and a unique, nonblank header. Header comparison ignores surrounding spaces and case. Use double quotes for commas and line breaks. Escape a quote by doubling it.
- Each file is limited to 4 MiB, 10,000 data records, 64 fields per record, 128 characters per column name, 4,096 per field and 32,768 per logical record including line endings. At most two uploads run concurrently per API process. The body must arrive within 30 seconds. A workspace accepts up to 20 drafts or 16 MiB of original input, whichever comes first.
- Empty files, header-only files, unsupported encodings, ambiguous quotes, binary controls and limit violations fail the upload. Blank lines and wrong-width records get their own ordinals and are quarantined with WIDTH. Review them in **Invalid only**. Historical jobs retain **Mismatches only** and exclude those records from the processed CSV. Empty strings in correctly sized rows are kept.
- Each upload saves a draft. A fresh selection creates a new submission. Retrying the same selection reuses its key. If a response is lost, check history before selecting the file again. Confirming a draft twice cannot enqueue a second job.
- On recovery the worker verifies source bytes, settings, frozen rules and the saved prefix before continuing in 250-record groups. The launcher can restart a crashed worker process up to three times. This budget is separate from job attempts.

## CSV API

The [interactive schema](http://127.0.0.1:8000/docs) includes existing session and health routes. All import routes require a live workspace cookie. Mutations also require the configured origin and `X-DQP-Request: 1`.

The browser supplies the displayed `workspace_id` on history, upload and session deletion. This optional precondition only narrows cookie access. A different live workspace returns 412. Reload before continuing if another tab changed the session. When both upload slots are occupied, `503 UPLOAD_BUSY` means retry the current selection.

| Under `/api/v1/imports` | Purpose |
|---|---|
| POST collection with `?filename=orders.csv` | Raw `text/csv` body and UUID `Idempotency-Key`. Returns the saved preview. After file name, type and size checks, a saved key with different bytes or filename returns 409 before CSV parsing. |
| GET collection | History in descending creation order. Add `completed_only=true` for results or `recovery_only=true` for recovery and findings. Use `limit` and `offset` for pages of up to 50 items. |
| GET `/{id}` | File metadata, preview, SHA-256, job status, attempt and committed counts. |
| GET `/{id}/schema` | Draft sample, suggestions and reasons, saved config, digest and frozen flag. Frozen responses omit suggestions. |
| PUT `/{id}/schema` | JSON with `config_digest` (explicit null on first save) and `config`. Returns expanded settings and their digest. Limit 128 KiB and 10 seconds. |
| POST `/{id}/start?config_digest=…` | Freeze the reviewed digest. A repeat returns the same job (202). Historical drafts omit the digest. |
| GET `/{id}/summary` | Validation and reconciliation counts and percentages, per-column arrays and rule dictionary. |
| GET `/{id}/results` | Completed rows. Filter `outcome` by `accepted`, `duplicate`, `conflict` or `invalid`. Historical validation uses `valid` or `invalid`. Older clients retain `rejected_only=true`. |
| GET `/{id}/results/{ordinal}` | One-based record, original fields, outcome and issues. Matches include `original`, `related_ordinal`, `related_valid_from`, `reason` and zero-based `differences`. |
| GET `/{id}/findings` | Invalid records with issue IDs. Filter by one observed ID using e.g. `rule=c4.INVALID_DATE`. The filtered response shows just that issue. |
| GET `/{id}/export` | Use `kind` of `accepted` (default), `duplicate`, `conflict`, `invalid`, `findings` or `reconciliation`. Earlier validation supports `valid` (default), `invalid` and `findings`. Omit kind for historical structural CSV. |

For new drafts `config.business_key` contains zero-based column indices. Omit it or send `[]` for full-row matching, `[0]` for the first column or `[0,1]` for a composite. The summary counts `valid` as all validation passes, including duplicates and conflicts. See [reconciliation](docs/design.md#reconciliation) for the accounting rules.

A first save for a one-column file could send `{"config_digest":null,"config":{"columns":[{"name":"quantity","kind":"integer","minimum":"1"}],"comparisons":[]}}`. Use header order and zero-based column indices in comparisons, e.g. `{"op":"ge","columns":[5,4]}` for the validation sample. See [rule semantics and limits](docs/design.md#validation-contract).

Results and findings accept `limit` (1–50) and `offset` (from zero). A findings page counts affected records. Missing sessions return 401, blocked origins 403, inaccessible imports 404, timeouts 408, stale or frozen changes and premature results 409, oversized requests 413 and invalid schemas or filters 422. Reload before editing a stale draft. Never retry a configuration overwrite blindly.

## Automated checks

```powershell
python dev.py test
```

This starts the project database if needed, runs Pytest against isolated schemas, checks TypeScript, runs Vitest and builds the private frontend. Most backend tests roll back a transaction. Process and concurrency tests use actual commits in disposable schemas. The database stays running. Use `python dev.py web` for the frontend alone, `python dev.py db` to start just PostgreSQL, `python dev.py migrate` to apply migrations to it and `python dev.py api-test` for backend tests with the database up.

With the full application running and no other work in progress, the optional integration check goes through the real Vite proxy. It creates a disposable workspace, stops and restarts only the Compose db service, checks 200/503 responses and verifies the same workspace survives. It revokes the test session, leaving its revoked row in the development database.

```powershell
python -B verify_stack.py --restart-db
```

### Reproduce the recovery measurement

With the database running, the [reconciliation restart experiment](backend/check_restart.py) compares two 1,000-record imports in a temporary schema, including all six exports. The command waits for real lease expiry. See [measured results](docs/engineering.md#milestone-6--recovery).

```powershell
python -B -c "import dev; dev.run(dev.PYTHON, '-B', 'check_restart.py', cwd=dev.BACKEND, env=dev.backend_env())"
```

### Earlier structural workload measurement

Run only when the normal launcher is stopped. This check uses the real project database and creates four synthetic imports in a new workspace. It revokes the session afterward. The records remain stored. Timings include a local test client and exclude browser, network and polling delays.

```powershell
python dev.py db
python dev.py migrate
python dev.py benchmark
```

The check exits a dedicated child after its first committed group. It waits for lease expiry, resumes with the same worker code and compares every ordinal, value, outcome and export byte with an uninterrupted run. Start the normal app afterward or run the stop command.

## Local isolation

- Edit this repository only. The launcher keeps dependencies, generated builds, the frontend copy and private `db.env` in a project directory under `%LOCALAPPDATA%`. Run `python -B -c "import dev; print(dev.DEPS)"` to locate it. Cloud sync can include ignored files. Keep secrets outside this repository and never paste expanded Compose configuration into logs.
- The first start creates a random local password. Keep that file with the existing volume. Restore the original private file if it is missing. The local database uses the development bootstrap role on `127.0.0.1:55432`. The `dataqualityplatform_database` volume mounts at [the PostgreSQL 18 parent directory](https://hub.docker.com/_/postgres).
- The runner checks frontend inputs once per second and copies additions and edits to the mirror. Tests and builds also compare all inputs with [check-source.mjs](frontend/check-source.mjs). A rename, deletion, unexpected input or changed lock stops the workflow for review. Check the reported paths before refreshing a private copy. No automatic deletion. Restart for Python changes.
- Use only local Git identity settings. Keep this development configuration private and local.

## Reproduce in a fresh location

Start in the repository root on Windows with Docker Desktop running its Linux engine. Use a standard 64-bit Python 3.14 interpreter, uv, Node 24 LTS (24.13.0 or later in the 24.x series) and npm 11. The commands below are for a **new** dependency directory. Run them only for a fresh setup. Do not run npm ci in an unrelated or existing dependency folder.

```powershell
$ErrorActionPreference = 'Stop'
$deps = python -B -c "import dev; print(dev.DEPS)"
if ($LASTEXITCODE -or !$deps) { throw 'Cannot locate the private dependency directory.' }
if (Test-Path -LiteralPath $deps) { throw 'Use the existing verification steps above.' }
$web = Join-Path $deps 'frontend'
New-Item -ItemType Directory -Path $web | Out-Null
Copy-Item -LiteralPath frontend\package.json,frontend\package-lock.json -Destination $web
$previous = $env:UV_PROJECT_ENVIRONMENT
try {
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $deps 'python'
    uv --no-config --no-python-downloads sync --directory backend --locked --python 3.14 --no-build
    if ($LASTEXITCODE) { throw 'Python setup failed' }
} finally {
    $env:UV_PROJECT_ENVIRONMENT = $previous
}
npm.cmd ci --prefix $web --ignore-scripts --engine-strict --strict-peer-deps --no-audit --no-fund
if ($LASTEXITCODE) { throw 'Frontend setup failed' }
```

Use [uv locked sync](https://docs.astral.sh/uv/concepts/projects/sync/) and npm ci to consume the reviewed dependency versions. The initial setup requires network access for packages and the official `postgres:18` image. Run `python dev.py start` to provision the database, apply migrations through `0004_reconciliation`, synchronize frontend sources and start the services. Follow [the validation demo](#reproduce-the-validation-demo) to check the complete workflow.
