# Operating the local application

[Setup and tests](runbook.md) · [Storage measurements](performance.md) · [Design](design.md)

## Startup and troubleshooting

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
- No live deletion has been enabled. Separate migration, maintenance and web roles before hosting. The transaction-local marker prevents accidental deletion but is not a privilege boundary against a database owner.

## CI and portability

The [CI definition](../.github/workflows/ci.yml) targets Ubuntu with ephemeral PostgreSQL 18 on loopback, read-only repository permissions, a disposable database password, locked Python and npm installs, whitespace, Alembic drift, tests, strict TypeScript and production build. It skips hosted services, UCI downloads and benchmarks. The whitespace step checks the checkout's last change. Local YAML parsing cannot verify the Actions runner, Linux native wheels, service mapping or action resolution. Check the first authorized run before claiming Linux support.

For a Linux shell, use the CI commands from their indicated working directories. Supply `DQP_MODE`, `DQP_ORIGIN`, `DQP_DB_HOST`, `DQP_DB_PORT`, `DQP_DB_NAME`, `DQP_DB_USER` and `POSTGRES_PASSWORD` via the environment. Run `alembic upgrade head` and `alembic check` from backend. The Windows launcher, mirror paths and local evaluation cache are development conveniences. The backend and worker use portable Python entry points.

## Future zero-cost demonstration

**Verified fallback:** the local Docker database, API, worker and web application. No remote resources have been provisioned. A free public demo is conditional on card-free access, service terms, capacity and an actual deployment rehearsal.

| Component | Feasibility and remaining work |
|---|---|
| React | Build static assets with npm. Serve the output at the same HTTPS origin as the API. Proxy only the intended routes. Replace the local API documentation URL and environment badge before hosting. Keep Vite for development. |
| API and worker | [Render Free](https://render.com/docs/free) lists 750 instance hours per workspace per month, idle sleep after 15 minutes, about a minute to wake, ephemeral files and no dedicated free background worker. [Free web compute](https://render.com/docs/compute-plans) is 0.1 CPU and 512 MB. A supervised worker alongside the API while awake needs platform permission, memory checks and cold-start tests. Jobs pause during suspension. |
| PostgreSQL | Render's free database expires after 30 days. [Neon Free](https://neon.com/pricing) lists card-free access, 1 GB storage, 100 CU-hours monthly and 5 GB egress per project. Continuous polling at 0.25 CU would consume 180 CU-hours in 30 days. Verify version, TLS, connections and current quotas. Reduce idle polling, wake on work and rescan unfinished jobs on startup. Budget for indexes, revisions, findings, backups and cleanup. |
| Session and safety | Use production mode, one exact HTTPS origin, Secure host-only cookies, verified database TLS, trusted proxy settings, redacted logs and rate limits for anonymous workspace creation. Cap request and response concurrency, set storage alarms and test restore procedures. Keep credentials outside images and Git. |
| Reliability | Run migrations once, supervise both processes, stop accepting claims before shutdown and exercise interruption on the host. Size leases and browser timeouts against measured cold starts. The local IQR benchmark does not establish combined web and forest memory under a 512 MB limit. Test the full 10,000-row case or restrict optional analysis explicitly. |

Do not depend on free-tier uptime or unlimited retention. Quota exhaustion, abuse controls or provider changes can suspend service. Keep the local demonstration working regardless of hosting choice.
