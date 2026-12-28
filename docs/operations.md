# Operating the Data Quality and Recovery Platform

[Setup and tests](runbook.md) · [Storage measurements](performance.md) · [Design](design.md)

## Local startup and troubleshooting

- Use Windows, Python 3.14, uv, Node 24.13+ within 24.x, npm 11 and Docker Desktop with the local Linux engine. Start from the repository root. Use the private dependency directory described in the runbook. Do not copy passwords or generated dependencies between installations.
- For upgrades, stop the launcher with no active work, back up the database and keep its matching private environment file. Apply Alembic through `0009_repairs` (batch receipts and revision guards) once before starting the API and worker. The normal start command handles this. Migration 0007 adds a reverse reference index and updates the immutable-input guard. Migration 0008 adds datasets, import links and template versions without backfilling old imports. No data is removed. Test the index build on a copy before upgrading larger databases with the current five-second statement timeout.
- If startup fails, verify Docker is running, ports 45432, 8000 and 5173 are available and the existing volume still matches the password file. Restore the original credentials for an existing volume. Never reset the volume to fix authentication. A stale frontend mirror requires comparing the reported inputs before refreshing the private copy.
- If the session fails, use exactly `http://127.0.0.1:5173/`, allow cookies and check the [health routes](runbook.md#start-and-stop-on-windows). Readiness confirms database and schema access. Verify worker progress separately with a synthetic import. If processing stalls, inspect the local launcher, job attempt and checkpoint. A restarted worker can reclaim expired leases. Avoid resubmitting a queued file.
- Use synthetic data. Cookies grant temporary access for 24 hours, shared across tabs for the same host. End session revokes access. Export before expiry. Treat downloads as sensitive. Preserve CSV IDs as text and review spreadsheet imports. Use JSON for unaltered cell text.

## Retention

[Operator command](../backend/app/retention.py) · [Disposable tests](../backend/tests/test_retention.py)

With the database running, the following command runs a **read-only plan**. It prints eligible workspace and import counts without identifiers. Nothing schedules deletion. There is no cleanup API.

```powershell
python -B -c "import dev; dev.run(dev.PYTHON, '-B', '-m', 'app.retention', cwd=dev.BACKEND, env=dev.backend_env())"
```

- An active or revoked workspace becomes eligible 24 hours after its original expiry, about 48 hours after creation. Revoking earlier never shortens this grace period. A nonterminal processing or analysis job updated within the last 24 hours defers the whole workspace. Expired sessions cannot restart abandoned work.
- Only after explicit authorization and a backup, supply `--apply` to the module. The default limit is one transaction. `--limit N` accepts 1–20. Each transaction removes at most one complete import and deletes the workspace if empty. One workspace can require multiple passes. A dry run reserves nothing. Recheck the environment and plan before applying.
- The operator skips locked workspaces, locks jobs before deletion and rechecks eligibility. A busy job or database error aborts the affected transaction. Completed transactions remain durable. Re-run the plan after interruption or an uncertain acknowledgement. Zero progress can mean contention. PostgreSQL can reuse freed space after vacuum. Database and backup files need separate lifecycle management.
- No live deletion has been enabled. Keep migration and maintenance credentials separate from the hosted web role. The transaction-local marker prevents accidental deletion but is not a privilege boundary against a database owner.

## CI and portability

The [CI workflow](../.github/workflows/ci.yml) runs on Ubuntu with ephemeral PostgreSQL 18, read-only repository permissions and locked dependencies. The [published baseline](https://github.com/Shakir-j/data-quality-recovery-platform/actions/runs/51561242960) passed migration and drift checks, 225 backend tests, 70 frontend tests, strict TypeScript and the production web build. Container rehearsals and [independent hosted acceptance](engineering.md#independent-hosted-acceptance) are separate evidence.

For a Linux shell, use the CI commands from their indicated working directories. Supply `DQP_MODE`, `DQP_ORIGIN`, `DQP_DB_HOST`, `DQP_DB_PORT`, `DQP_DB_NAME`, `DQP_DB_USER` and `POSTGRES_PASSWORD` via the environment. Run `alembic upgrade head` and `alembic check` from backend. The Windows launcher, mirror paths and local evaluation cache are development conveniences. The backend and worker use portable Python entry points.

## Zero-cost demonstration

Follow the [release guide](release.md) for operator migrations, the restricted runtime role, TLS, environment variables, the separate liveness and readiness checks and provider quotas. The [Linux container rehearsal](performance.md#hosted-container-rehearsal) ran with a disposable PostgreSQL database. The [live demo](https://data-quality-recovery-platform.onrender.com/) runs on Render Free with Neon PostgreSQL 18.

The local worker uses a dedicated PostgreSQL session. It signals at most once every five seconds during normal polling, marks a claimed analysis explicitly and clears that marker on return. After 20 seconds without a signal the status is stale unless the active analysis remains inside its 90-second window. A lost session removes its signal. Hosted mode uses the supervised thread's progress clock and liveness instead. Neither signal extends a database lease.

## Startup and gateway errors

The independent browser review observed two initial HTTP 502 responses before recovery. During closeout, one read-only check of each of the home page, liveness and readiness returned HTTP 200. Render request and instance logs, memory events and Neon compute logs for the original attempts were unavailable. The source of those 502s remains unknown. The earlier deployment TLS failure was resolved separately with the [explicit CA bundle](release.md#render-configuration).

### What must happen before a request succeeds

1. [Render Free](https://render.com/docs/free) can sleep after 15 idle minutes. Waking can take about a minute. [Neon Free](https://neon.com/docs/introduction/scale-to-zero) can suspend compute independently after five minutes of inactivity. Either can add latency. A 502 alone does not identify which component was involved.
2. Before opening the port, [the entry point](../backend/app/release.py) validates production configuration and connects to PostgreSQL. It checks major version 18, Alembic head and table readability. A failed check stops startup. Only the operator migration command changes the schema. Production allows 10 seconds to connect, 5 seconds per SQL statement and 3 seconds to acquire a pooled connection. Pre-ping replaces disconnected pooled connections on checkout. It cannot retry an interrupted transaction or a failed initial startup check.
3. Uvicorn loads the application and serves on [`0.0.0.0:$PORT`](https://render.com/docs/web-services#port-binding). FastAPI starts one supervised worker thread during lifespan startup. It scans for unfinished work and waits for committed submissions when idle. Polars loads with the worker. NumPy and scikit-learn load on demand for analysis. See the [offline import measurement](performance.md#startup-import-check).
4. Render's [HTTP health check](https://render.com/docs/health-checks) expects a timely response within five seconds. Use `/api/v1/health/live` for process and worker liveness. It avoids a database query. Check `/api/v1/health/ready` manually for storage and schema access. A successful liveness check alone cannot confirm database access. The app returns 503 when these checks fail. Browser request timeouts cannot affect a gateway error before the page loads.

### If it recurs

Allow the normal wake interval, then refresh once. Avoid resubmitting a pending import. If errors persist, record UTC times, route without query parameters, HTTP status and any request ID privately. Compare Render edge events, container startup and port-binding messages, health transitions, restarts and memory pressure with Neon activation and connection errors. Check the configured CA file, direct host and role permissions if the startup verifier fails. Keep verification enabled. Do not schedule keep-alive requests or add blind startup delays.

### Launcher rollout and cold-start acceptance

The demo itself makes no backend requests. **Launch Live Application** opens a separate Pages tab. It checks live then ready, with a 12-second timeout per request including body reads and a two-minute overall deadline. Waits grow from 2 to 4 to 8 seconds, then stay at 10 seconds or shorten near the deadline. Cancellation stops active work. Retry starts a new budget. Only an HTTP 200 JSON object with exactly the expected status passes each check. Blocked cross-origin responses, gateway HTML and redirects fail closed.

1. Publish the backend and hosted tests first. Wait for CI. In the existing Render service use **Manual Deploy → Deploy latest commit** after checking the commit. Keep the Docker command, TLS, credentials, health path and Neon database unchanged. This change needs no migration.
2. Verify both public health GETs with `Origin: https://shakir-j.github.io`. Expect the matching `Access-Control-Allow-Origin` and no credential permission. Other origins and workspace routes must receive no grant. Browser origins cover the entire Pages host, so only these two public status responses are readable. Compare the startup timing log with Uvicorn's listening message.
3. Publish the launcher, preview workflow and tests. Confirm the Pages deployment succeeded before publishing the README link guidance. Keep the application CI checks enabled. If rolling back, restore the previous Pages artifact before removing the health header support.
4. Close active application tabs and allow at least 15 minutes without inbound visitor traffic. Confirm spin-down from Render events or logs where available. Avoid preliminary health checks. If another visit kept it warm, repeat the idle interval.
5. Start from the public preview, click once and time the journey. Confirm the launcher stays usable, no manual refresh is needed, and the dashboard establishes a workspace. Check Operations for a healthy worker and open New import. Capture elapsed time and any gateway IDs privately. A successful health probe alone does not pass this check.
