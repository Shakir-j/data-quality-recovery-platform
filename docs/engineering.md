# Engineering log

## Completion-based roadmap

| # | Deliverable | Evidence required |
|---|---|---|
| 1 | Safe foundation | Isolated dependencies, Git checks, runtime tests and Docker prerequisites |
| 2 | Connected application | Browser, API, ownership and database connectivity |
| 3 | First CSV round trip | Stable identities, restart-safe commits, export and early deployment compatibility check |
| 4 | Validation | Frozen schema and known malformed-record outcomes |
| 5 | Reconciliation | Cross-group duplicates, conflicts and exact accounting |
| 6 | Recovery | Crash, lost acknowledgement, concurrent retry and stale-worker tests |
| 7 | Corrections | Traceable revision changes and safe selective reprocessing |
| 8 | JSON intake | Individual and grouped API submissions with equivalent rule semantics |
| 9 | Advisory analysis | Reproducible baseline comparisons and isolated analytical failures |
| 10 | Browser integration | Accessible full workflow including recovery and export |
| 11 | Hardening | Access isolation, retention and measured performance |
| 12 | Release preparation | Reproducible setup, CI preparation, demo rehearsal and documentation |

Milestones 1 and 2 are approved. Milestone 3 is implemented and awaiting independent review. Milestones 4–12 are planned. A local 100,000-record run remains a measurement target.

### Version-control checkpoints

After testing and approval, group completed changes into coherent local commits within the authorized scope. Verify the repository boundary, local author and committer, and required account checks before committing. Review the staged files and diff for sensitive data and generated artifacts. Verify the resulting history and working tree. Remote operations and deployment require separate approval.

## Milestone 3 · Local CSV ingestion and recovery

The first public checkpoint is [bc68518](https://github.com/Shakir-j/data-quality-recovery-platform/commit/bc68518781c4b1495ed2740ec416cedd9296cf01). The CSV implementation is local pending separate publication approval. See the [workflow, API and reproduction commands](../README.md).

### Decisions and trade-offs

- Read raw CSV over the existing same-origin proxy. Bound both the advertised length and received body. Allow two uploads at a time with a 30-second body timeout. The preflight checks the entire bounded file so the preview has an exact denominator. It returns just the first eight logical records. The worker parses the original again to keep recovery deterministic. This trades some CPU for simple replay. The 4 MiB source and bounded export can reside in memory. This is unsuitable for unlimited streams.
- Revision `0002_csv` adds `imports`, `input_chunks`, `idempotency_keys`, `jobs` and `record_versions`. The database prevents updates and deletes of the source and draft metadata. Original chunks are at most 256 KiB. Retention needs a deliberate privileged cleanup design in a later migration.
- Serialize draft creation per workspace. Atomically save the original, frozen dialect, processor version, SHA-256 fingerprints and upload receipt. Same key and request resolve to the same import. Check the receipt before applying quota limits. Start is a second intentional transaction. The single job row is the confirmation, avoiding a second status flag that could disagree. History sorts by creation time then UUID descending.
- Claim a queued or abandoned job with a short row lock. Check the source and configuration digests, then replay logical CSV records to the durable checkpoint. A quoted newline stays inside its record. Polars measures field counts and empty strings in groups of 250 without numeric type inference. Each outcome is keyed by import, one-based ordinal and initial revision. Composite foreign keys bind rows to a workspace.
- Lock workspace before job when publishing. Require active ownership, current attempt, current checkpoint and a live lease. Insert outcomes, update both counters and advance the checkpoint in one transaction. A lost acknowledgement can lead to recomputation. Only one attempt can commit the group. Lease expiry is 15 seconds with up to five claims. Completion requires all records accounted for. Failed and incomplete exports are blocked.
- The API reports field-count mismatches separately. It preserves empty values, leading zeros, repeated rows and raw formula-like text. Export quotes all cells and prefixes risky cells, including headers, with an apostrophe. Spreadsheet import settings can still change interpretation. This release performs no business validation or ML.
- The current deployment needs a persistent PostgreSQL database and a running worker. A sleeping host can delay queued work. No hosting provider or remote runtime was tested.

### Review findings and fixes

- Python's strict CSV reader still permits stray quotes in unquoted fields. A bounded check now enforces field quoting and rejects ambiguous records. Invalid inputs remain separate test cases, outside the demonstration file.
- The original launcher stopped all servers when any child exited. The worker now has a separate restart budget, leaving the dashboard available during recovery. Slow request bodies can no longer occupy upload slots indefinitely.
- The first full rerun had one flaky history test. PostgreSQL now() is constant inside the outer test transaction. Two uploads tied on creation time and the test assumed insertion order. The revised test checks both pages using the explicit descending UUID tie-breaker.
- A database constraint injected in an isolated schema forced a checkpoint update failure. The preceding record inserts rolled back. A second failure at receipt creation rolled back both metadata and input bytes. Revoking access before publication also blocked the write.

### Verification

- Final run passed 41 Pytest cases and 13 Vitest cases, strict TypeScript, production build, Python lock and dependency checks, npm dependency tree, all 17 frontend input comparisons and Alembic drift checking. Integration schemas rolled back with zero remaining. Repeated startup succeeded against PostgreSQL 18.7.
- Browser verification covered file selection, eight preview rows, queued and completed states, 100 processed rows, zero field-count mismatches, the download event, pagination to 000021, reload and history. Inspected mobile upload, history and results at 390 × 844. No browser warnings or errors appeared during the check. Component tests cover invalid drops, retry, incomplete states and error feedback.
- Through the running Vite proxy, two concurrent uploads with one key returned 201 and 200. Concurrent start requests produced a single job on attempt one. The parsed export matched the header and all 100 source rows. The live database interruption regression also passed.
- One transactional test replayed 603 records with multiline fields and rejected a stale writer. The separate workload check stopped a dedicated child with exit code 72 after a real commit at 250 of 1,000. Export was blocked until completion. After lease expiry, attempt two matched every ordinal, field, empty count and structural outcome of the reference plus all 43,341 CSV export bytes.

### Measured local workloads

| Logical records | Bytes | Upload + queue | Worker | Process CPU time | Processed | Wrong width |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 3,699 | 0.047 s | 0.071 s | 0.078 s | 95 | 5 |
| 1,000 | 37,905 | 0.044 s | 0.153 s | 0.125 s | 956 | 44 |
| 10,000 | 388,547 | 0.067 s | 1.250 s | 1.047 s | 9,565 | 435 |

These single runs use a local test client, real PostgreSQL and deliberately short records every 23 rows. They exclude network, browser and polling latency. The sampled benchmark Python process tree peaked at 257 MiB. Database size grew from 9,934,527 bytes after migration to 12,850,879 bytes after the benchmark. The later running snapshot showed about 3.79 GiB of free RAM, 163.5 GiB free on C, 29% system CPU, 34 MiB for PostgreSQL at 0.12% CPU, 90 MiB for the worker, 96 MiB for FastAPI and 105 MiB for Vite. These are observations on local synthetic data, not capacity guarantees.

## 2026-12-17 · Milestone 2 connected application

The [Windows runbook](../README.md) covers startup, shutdown, checks and restart after sleep. This milestone is local only. Further work requires independent review and approval.

### Decisions and lessons

- The browser uses relative `/api/v1` requests. Vite forwards them to FastAPI over loopback. Only PostgreSQL runs in Docker. This reuses the isolated Python and Node environments. The SQLAlchemy pool allows three connections, checks them on checkout and bounds waits. Liveness measures process response. Readiness checks the database, exact Alembic revision and workspace column access. Update the expected revision with future migrations.
- Reviewed Alembic revision `0001_workspace` creates one domain table. Each temporary workspace has a UUID, unique 32-byte SHA-256 digest, active or revoked state and timezone-aware creation, activity and expiry timestamps. A check enforces positive lifetime and an index supports expiry searches. The database clock enforces a fixed 24-hour lifetime. Resuming updates activity without extending access. `alembic_version` tracks schema history.
- A workspace ID identifies a row. Only a valid random 256-bit cookie grants access. The API looks up its digest and checks status and expiry on every protected request. A supplied ID can only narrow access. Invalid cookies are cleared. Requests without a cookie cannot clear someone else's session. POST creates or resumes, GET reads and DELETE revokes. Logs contain request IDs, methods, route templates and status, without cookie values, query strings or passwords.
- The host-only HttpOnly cookie uses SameSite Strict. Local HTTP is limited to loopback. Production settings require HTTPS and a Secure `__Host-` cookie. Changes require the exact UI origin and a custom header. See OWASP guidance on [session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) and [CSRF](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html). Deployment would still require a restricted runtime database role, retention and abuse controls. Cookies are shared across tabs and ports on the same host. Use synthetic data only.

### Problems and fixes

- The development copy could drift after edits. The runner now refreshes changed and new inputs and stops on obsolete mirrored files or a changed lock. Each npm check compares both trees. Source remains authoritative in OneDrive. A live CSS change reached the browser and all 15 input files matched.
- A generic icon rule overrode the desktop visibility rule, displaying two navigation buttons. Scoped the mobile selector and verified the desktop and mobile layouts again. Escape closes the mobile drawer and restores focus.
- Creating a row can succeed even when a browser rejects the cookie. The dashboard verifies the first cookie with GET before displaying Connected. A regression test checks the cookie error. A refused API connection produces a 502 at the proxy. A storage interruption returns a sanitized 503 from FastAPI. The UI distinguishes them and supports retry.

### Verified results

| Check | Observation |
|---|---|
| PostgreSQL | Official postgres:18 ran 18.7. Compose published only 127.0.0.1:55432. Named volume mounted at /var/lib/postgresql with data in 18/docker. Repeated upgrade succeeded and Alembic found no drift. |
| Pytest | 8 passed including both foundation tests. Each integration test creates a random schema in an outer transaction. Application commits use savepoints. Rollback removed the entire test schema. Verified zero residual test schemas. Cases cover health before and after migration, real connectivity, ownership, digests, expiry, revocation, cookies, origin and custom header. |
| Frontend | 7 Vitest tests passed including Recharts. Controlled transport responses exercised loading, refresh, failures, retry, cookie rejection and session controls. Strict TypeScript and production build passed. The real browser and live restart check separately exercised the actual proxy. |
| Live restart | Two runs passed. With db stopped, live returned 200 and readiness and authenticated session reads returned 503. Once restarted, the same cookie returned identical workspace data. Revocation returned 204 and replay returned 401. The full stop command also released all three listening ports. |
| Browser | Inspected desktop and 390 × 844 mobile. Verified reload, offline feedback, successful retry to the original workspace, keyboard focus, session confirmation and a new ID. No warnings or errors in the checked browser console. Main HTML, source modules, SVGs, both health routes, docs and OpenAPI returned 200 in normal operation. |
| Resources | Before setup, free RAM was 4.86 GiB, CPU 26% and C drive free 164.83 GiB. At restart, free RAM was 5.01 GiB, CPU 29% and C drive free 162.51 GiB. The 2.32 GiB difference includes other machine activity. Docker reported an image size of 704 MB. Desktop and backend processes totalled 477 MiB, WSL 497 MiB, PostgreSQL 30.9 MiB at 0.04% CPU, Python API 94.6 MiB and Vite 128.6 MiB. Both servers sampled near 0% CPU when idle. Container memory overlaps WSL. Snapshots do not measure peak load. |
| Safeguards | Repository-local and effective author and committer matched the approved identity. No GitHub authentication, commit, remote, deployment, pruning or system setting changes. |

Expired and revoked rows remain until a later retention milestone. The optional restart test leaves a revoked workspace per run. The frontend build was checked locally. Public hosting and ingestion are outside this milestone.

## 2026-12-17 · Milestone 1 complete

The restart cleared the WSL 2 blocker. No system settings were changed during verification.

| Post-restart check | Observed result |
|---|---|
| Windows virtualization | Hypervisor present. Live WSL kernel query returned `6.18.58.1-microsoft-standard-WSL2`. The Docker distribution ran under version 2. |
| Docker Desktop 4.103.0 | Initial idle and desktop status readings differed. A second check showed running. `docker version` returned Windows client and Linux server 29.10.2 on the local Desktop pipe. |
| Compose 5.8.1 | Offline validation passed for `postgres:18`, the named volume at `/var/lib/postgresql`, health check and no published ports. Docker reported zero images, containers, volumes and build cache. Database connectivity remains untested by design. |
| Repository | Verified local name and email and both effective author and committer identities. No commits or remotes. GitHub authentication remains unverified until needed. |
| Python 3.14.5 | Ten direct imports resolved inside the private environment, 36 installed distributions passed dependency checks, the lock was current and both runtime tests passed. |
| Frontend | Dependency tree, TypeScript check and one React/Recharts test passed. Both npm scripts verified all six source inputs first. |
| Resource snapshot | C drive had 164.8 GiB free. About 4.2 GiB RAM was free, CPU load was 15%, WSL working set was 1,575 MiB, and Docker Desktop plus backend working sets totalled about 508 MiB. These are point-in-time observations. |

**Stale-copy prevention.** The old checklist covered five named files and could overlook new tests. The npm scripts now compare the repository and private copy recursively before running. A deliberately mismatched package manifest stopped verification, then the refreshed copy passed. Run the guarded commands from the repository as documented in the README.

## 2026-12-16 · Initial Milestone 1 setup

At initial setup, a pending restart blocked WSL 2. No containers or database were started.

### Decisions and interview lessons

- Initialized the local main branch with repository-only author settings. Verified both effective Git identities. Git identity and GitHub authentication are separate checks. No remote or commit was created during Milestone 1.
- Reused installed CPython 3.14.5 via uv because the plain Python command selects 3.13. Locked Python 3.14 and Node 24 dependencies. Kept over 18,000 generated files in a dedicated directory outside OneDrive. A lockfile makes resolution repeatable while an isolated environment prevents packages leaking between projects.
- Node 24.13.0 is below the Node 24.15.0 minimum of jsdom 31.3.0. Chose Vitest's supported happy-dom 21.0.4 environment. Strict dependency resolution, TypeScript and a chart rendering test passed without changing Node. A DOM emulator still requires later real-browser checks.
- Docker's first per-user install failed its Virtual Machine Platform check while WSL was being enabled. The same signed installer succeeded after the feature registered. A pending Windows restart prevents WSL runtime confirmation. Recheck WSL after restart before considering firmware changes.

### Verification evidence

| Check | Result |
|---|---|
| Python lock consistency, isolated imports of all ten direct requirements, uv pip check | Passed with Python 3.14.5 and 36 installed distributions |
| Pytest | 2 passed, Polars → NumPy → scikit-learn and SQLAlchemy → Psycopg 3 loading |
| Frontend | Locked npm ci, dependency tree, matching source hashes, strict TypeScript and one Vitest React/Recharts test passed |
| Linux x64 glibc | uv and npm dependency dry runs passed. Linux execution remains unverified |
| Docker 29.10.2 and Compose 5.8.1 | Configuration and image reference validated offline. No image pulled |
| WSL 3.0.5.0, default mode 2 | Installed, runtime blocked pending restart and recheck |
| Database connection, migrations, app tests, ML performance and hosting | Outside milestone 1 |

The post-restart checks above supersede the initial runtime blocker.
