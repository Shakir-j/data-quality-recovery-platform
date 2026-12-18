# AI-Powered Data Quality and Recovery Platform

**Project status** — Milestones 1–3 are complete and approved. Milestones 4–12 are pending. This repository contains the local application and its verification steps.

The local React dashboard accepts CSV files in isolated 24-hour workspaces. FastAPI stores the source in PostgreSQL 18. A separate worker checks record structure and resumes from committed progress after interruption. Users can review mismatches and export the processed rows.

**Processing is structural.** Business validation, duplicate detection, corrections, JSON intake, machine learning and public deployment remain planned. Empty fields are preserved. A successful job does not certify data quality.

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
3. Select **Start processing**. Watch the checked count and return to history at any time. Small jobs may finish before the first poll. The sample should finish with 100 processed and zero field-count mismatches.
4. Open the completed item. Page through the results and choose **Download CSV**. Import identifier columns as text in spreadsheets to avoid numeric conversion. The export includes the header and processed records in source order. All cells are quoted. Formula-like prefixes get an apostrophe, including in headers. Raw values stay unchanged in storage. Treat untrusted files as data and review spreadsheet import settings before opening them.
5. Reload to confirm history persists. A separate private browser session should see its own empty workspace. Ending a session revokes access. Temporary data stays in the local database after expiry pending the retention milestone.

## Input contract and limits

- Use plain UTF-8 CSV with optional BOM, a comma separator and a unique, nonblank header. Header comparison ignores surrounding spaces and case. Use double quotes for commas and line breaks. Escape a quote by doubling it.
- Each file is limited to 4 MiB, 10,000 data records, 64 fields per record, 128 characters per column name, 4,096 per field and 32,768 per logical record including line endings. At most two uploads run concurrently per API process. The body must arrive within 30 seconds. A workspace accepts up to 20 drafts or 16 MiB of original input, whichever comes first.
- Empty files, header-only files, unsupported encodings, ambiguous quotes, binary controls and limit violations fail the upload. Blank lines and wrong-width records get their own ordinals and are excluded from export. Use **Mismatches only** to review them and reimport a corrected file. Empty strings in correctly sized rows are kept.
- Each upload saves a draft. A fresh selection creates a new submission. Retrying the same selection reuses its key. If a response is lost, check history before selecting the file again. Confirming a draft twice cannot enqueue a second job.
- On interruption the worker rechecks source bytes and settings and resumes after the last complete 250-record group. An abandoned attempt becomes eligible for recovery after 15 seconds. The launcher restarts the worker up to three times. If progress stalls, run stop and start again. Failed imports cannot be exported.

## CSV API

The [interactive schema](http://127.0.0.1:8000/docs) includes existing session and health routes. All import routes require a live workspace cookie. Mutations also require the configured origin and `X-DQP-Request: 1`.

The browser supplies the displayed `workspace_id` on history, upload and session deletion. This optional precondition only narrows cookie access. A different live workspace returns 412. Reload before continuing if another tab changed the session. When both upload slots are occupied, `503 UPLOAD_BUSY` means retry the current selection.

| Under `/api/v1/imports` | Purpose |
|---|---|
| POST collection with `?filename=orders.csv` | Raw `text/csv` body and UUID `Idempotency-Key`. Returns the saved preview. After file name, type and size checks, a saved key with different bytes or filename returns 409 before CSV parsing. |
| GET collection | History in descending creation order. Use `limit` and `offset` for pages of up to 50 items. |
| GET `/{id}` | File metadata, preview, SHA-256, job status, attempt and committed counts. |
| POST `/{id}/start` | Confirm one durable job per draft. |
| GET `/{id}/results` | Completed records and outcomes with pagination and optional `rejected_only=true`. |
| GET `/{id}/export` | Download completed processed records. Incomplete output returns 409. |

## Automated checks

```powershell
python dev.py test
```

This starts the project database if needed, runs Pytest against fresh transactional schemas, checks TypeScript, runs Vitest and builds the private frontend. It leaves the database running. Use `python dev.py web` for the frontend alone, `python dev.py db` to start just PostgreSQL, `python dev.py migrate` to apply migrations to it and `python dev.py api-test` for backend tests with the database up.

With the full application running and no other work in progress, the optional integration check goes through the real Vite proxy. It creates a disposable workspace, stops and restarts only the Compose db service, checks 200/503 responses and verifies the same workspace survives. It revokes the test session, leaving its revoked row in the development database.

```powershell
python -B verify_stack.py --restart-db
```

### Reproduce the recovery measurement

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

Use a standard 64-bit Python 3.14 interpreter, uv, Node 24 LTS and npm 11. The commands below are for a **new** dependency directory. Run them only for a fresh setup. Do not run npm ci in an unrelated or existing dependency folder.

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

Use [uv locked sync](https://docs.astral.sh/uv/concepts/projects/sync/) and npm ci to consume the reviewed dependency versions. The start command supplies the remaining frontend sources. The initial setup requires network access for packages and the official `postgres:18` image.
