# Release guide · single-instance public demonstration

**Status** — Rehearsed locally with a disposable TLS database. No hosted service has been provisioned. Use only public or synthetic records. Keep Windows development on the [existing launcher](runbook.md#start-and-stop-on-windows). The following cloud steps are for a separately approved release.

## Cost and architecture

Use one [Render Free web service](https://render.com/docs/free) with the [Dockerfile](../Dockerfile) and a separate [Neon Free project](https://neon.com/docs/introduction/plans) in a nearby region. The API serves the Vite build and a single in-process worker thread executes queued jobs. There is no separate worker service, persistent disk, external model API, uptime ping or scheduled cleanup. The container expects provider HTTPS termination and one port.

- [Render Free compute](https://render.com/docs/compute-plans) provides 0.1 CPU and 512 MB. Free web services sleep after 15 minutes without inbound traffic, share 750 hours per workspace monthly and can restart unexpectedly. Bandwidth and build limits apply. Unusually high outbound traffic, including external database access, can lead to suspension. Work pauses during sleep. Cold starts can take about a minute.
- [Neon Free](https://neon.com/pricing) currently includes 100 CU-hours, 1 GB storage and 5 GB egress per project. Use the smallest compute and [five-minute scale to zero](https://neon.com/docs/introduction/scale-to-zero). Continuous use at 0.25 CU would consume about 180 CU-hours in 30 days. Monitor both dashboards. Check allowances before launch and stop if a card, paid plan or overage commitment is required.
- This is a low-traffic portfolio demo. Keep the verified local installation available if account checks, service terms or quotas prevent a free launch. No availability or concurrency guarantee is established.

## Accounts and database

1. Use your own browser profile. Create or sign in to a [Neon account](https://console.neon.tech/) and [Render account](https://dashboard.render.com/). Verify email, select Free on Neon and a Hobby workspace on Render. Leave payment methods unset. Avoid connecting a shared GitHub profile.
2. Once authorized, create a dedicated empty [PostgreSQL 18](https://neon.com/docs/postgresql/postgres-version-support) project on Neon. In **Connect**, disable connection pooling and note the direct host, port, database, owner and password privately. Use a dedicated project without unrelated tables. Do not transfer development data.
3. From the repository root, build the approved revision with `docker build -t dqp-release .`. Prepare a temporary private operator environment file outside the repository and any sync folder. Use the variable names below with the owner role **only for migration**. A placeholder HTTPS origin such as `https://review.invalid` suffices for migration. Never put passwords in shell arguments, build arguments, screenshots or Git. Keep access to Docker and its metadata private.
4. Back up any existing database first. Set `$operatorFile` to that private file's path in PowerShell and run `docker run --rm --env-file "$operatorFile" dqp-release python -m app.release migrate`. This explicit transaction takes an advisory lock, upgrades to head, checks drift and validates readiness. It requires PostgreSQL 18. An error aborts startup. Inspect the environment, TLS trust and revision before retrying. The web command performs no DDL.
5. In the Neon SQL editor as owner, create a separate login using SQL rather than an administrator role. Use a unique password supplied privately in the provider interface. The example assumes this dedicated database contains only the platform tables. Repeat grants after adding tables. Keep schema ownership and cleanup permissions away from the runtime role.

```sql
CREATE ROLE dqp_web LOGIN;
GRANT USAGE ON SCHEMA public TO dqp_web;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO dqp_web;
REVOKE INSERT, UPDATE ON alembic_version FROM dqp_web;
```

Set or reset the login password securely before use. Do not grant the web role owner membership or DELETE. Keep the operator file away from the web service. Use the separate [retention procedure](operations.md#retention) with operator credentials. A dry run in the image uses `python -m app.retention`. Destructive cleanup requires a backup and explicit approval.

## Render configuration

After publication and separate deployment approval, select **New → Web Service → Public Git Repository** on [Render](https://render.com/docs/web-services). Use the public [repository](https://github.com/Shakir-j/data-quality-recovery-platform), branch `main`, Docker runtime, repository root, `./Dockerfile`, Free compute and one instance. Leave Docker command empty. Use manual deploys. Do not create a separate background worker. Choose a service name and verify the actual assigned HTTPS hostname before submitting any data. If Render adds a suffix, update the exact origin and redeploy. Keep only the primary host.

| Variable | Production value |
|---|---|
| DQP_MODE | `production` (image default) |
| DQP_ORIGIN | Exact public HTTPS origin, lowercase with no path or trailing slash |
| DQP_DB_HOST | Direct PostgreSQL hostname without scheme, port or pooler suffix |
| DQP_DB_PORT | `5432` |
| DQP_DB_NAME | Dedicated database name |
| DQP_DB_USER | Restricted login, e.g. `dqp_web` |
| POSTGRES_PASSWORD | Restricted login password in the service secret settings |
| PORT | Supplied by Render. Default 10000. Binds to 0.0.0.0 inside the container |

Do not supply a connection URL, disable TLS, forward owner credentials, or set Vite secrets. PostgreSQL uses [verify-full and system roots](https://neon.com/docs/connect/connect-securely). Only the disposable rehearsal supplied a private test CA through PGSSLROOTCERT. Use a direct host for transactions, advisory locks and session options. The shared SQL pool has three connections with no overflow, pre-ping and a four-minute recycle on checkout.

## Verification and recovery

- Set the [health check](https://render.com/docs/health-checks) to `/api/v1/health/live`. It checks the API and worker loop without touching PostgreSQL. Wait for startup. Verify `/api/v1/health/ready` manually for schema access. Repeated database readiness probes prevent idle sleep.
- Check HTTPS, the exact origin and secure host-only cookie. Open Operations, submit the synthetic example, approve a correction, download the accepted CSV and confirm a separate browser session cannot access it. Check that a host restart resumes unfinished work. Verify the Operations page, actual peak memory, TLS, logs, storage and compute use before sharing the URL.
- Graceful termination stops new claims, bounds request draining and waits up to 12 seconds for the worker. An interrupted transaction rolls back. On restart, import leases expire after 15 seconds and analysis leases after 90 seconds. The next attempt checks ownership and committed progress. Avoid resubmitting pending files. A dead worker or a stalled loop beyond 120 seconds fails liveness.
- Hosted admission limits cover 20 new sessions per ten minutes, 1,000 retained workspaces, 200,000 retained source rows and a 600 MB database-size check on new imports. These are shared safeguards, not storage reservations. Revisions, findings and provider overhead still grow. Monitor usage before reaching limits. Anonymous public abuse protection, load tests and restore drills remain necessary for wider use.
- Session access expires after 24 hours. Data remains until approved manual cleanup. Do not upload confidential information. The hosted demo supports deterministic repairs and lazy CPU-based anomaly scoring. Extra Trees variety predictions require the local pinned Dry Bean archive. Offline benchmark results remain available in both builds.
- On failure, suspend traffic, inspect redacted startup messages, verify host and runtime grants, and restore the last compatible image only if the schema permits it. Do not automatically downgrade, purge, reset or retry migrations against a different database.

See [local rehearsal evidence](performance.md#hosted-container-rehearsal) and [project safeguards](design.md#version-2-workspace-and-diagnostics).
