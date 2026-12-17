# AI-Powered Data Quality and Recovery Platform

The current local application connects a React dashboard to FastAPI and PostgreSQL 18. It opens an isolated 24-hour workspace, displays its ID and lifetime, checks connectivity and lets you end the session. History is empty.

**Planned capabilities** include CSV and JSON ingestion, validation, duplicate detection, recovery, machine learning and export. The corresponding workflows are unavailable in this release.

[Design and integrity rules](docs/design.md) · [Engineering log and milestones](docs/engineering.md)

## Start and stop on Windows

Start Docker Desktop with the local Linux engine. Open PowerShell in the repository root. The launcher requires Python 3.12 or later and uses the project's private Python 3.14 environment and Node 24 dependencies. For a new installation, [prepare the dependencies first](#reproduce-in-a-fresh-location).

```powershell
python dev.py start
```

Keep this terminal open. Startup waits for the database, upgrades the schema to the current Alembic revision and launches the API and Vite. Use **[http://127.0.0.1:5173/](http://127.0.0.1:5173/)** exactly. The application checks that browser origin for changes.

- [Backend liveness](http://127.0.0.1:8000/api/v1/health/live) should return `{"status":"live"}`.
- [Database readiness](http://127.0.0.1:8000/api/v1/health/ready) should return `{"status":"ready"}`.
- [API documentation](http://127.0.0.1:8000/docs) and [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) describe the routes. Use the dashboard for session changes. The docs origin is different and the UI needs the custom request header.

To stop the application and its database, run in a second PowerShell at the repository root.

```powershell
python dev.py stop
```

The named volume is retained. Ctrl+C in the foreground runner stops the web servers only. After a reboot, start Docker Desktop and run the start command again. After sleep, try Refresh first. If the servers are still running but unresponsive, run stop followed by start. Never remove the volume to fix a connection issue. If a port is occupied by another application, leave it alone.

## Manual verification

1. Open the dashboard. Expect Connected, No imports yet, a workspace ID and local timestamps. Reload. The same ID should return within the 24-hour lifetime.
2. Open the same URL in a separate private browser session. Expect a different ID. Ordinary tabs in one browser profile share cookies.
3. End the **test** session, confirm and start a new one. Its ID changes. Refresh the original browser and verify its ID is unchanged.
4. On a narrow screen open the menu and press Escape. Focus should return to the menu button. The four future areas remain disabled.
5. Run the automated checks below. The restart check deliberately interrupts local database access. During a longer interruption, Refresh shows an error. Use Try again once readiness recovers.

## Automated checks

```powershell
python dev.py test
```

This starts the project database if needed, runs Pytest against fresh transactional schemas, checks TypeScript, runs Vitest and builds the private frontend. It leaves the database running. Use `python dev.py web` for the frontend alone, `python dev.py db` to start just PostgreSQL, `python dev.py migrate` to apply migrations to it and `python dev.py api-test` for backend tests with the database up.

With the full application running and no other work in progress, the optional integration check goes through the real Vite proxy. It creates a disposable workspace, stops and restarts only the Compose db service, checks 200/503 responses and verifies the same workspace survives. It revokes the test session, leaving its revoked row in the development database.

```powershell
python -B verify_stack.py --restart-db
```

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
