# Local processing experiment

[Reproduction script](../backend/benchmark.py) · [Recovery contract](design.md#recovery-contract)

The application supports **10,000 logical records and 4 MiB** per import. The largest run changed the row ceiling in a separate Python process and its disposable database schema only. A single 100,000-row CSV produced 400 checkpoints. The running application, its schema constraints and its byte limit stayed unchanged.

## Measurements

One run per size on Windows 11, Core i5-12500H, 16 GB RAM, PostgreSQL 18 in Docker Desktop. The in-process FastAPI test client and worker share a Python process. Times in seconds. No browser, network transfer to an external host, polling delays or synthetic data generation in the total.

| Rows | Parse + store | Validation | Matching | Publish | Worker | Resume to finish | Total | Rows/s | Peak MiB |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | .063 | .012 | .058 | .238 | .374 | .169 | .484 | 2,066 | 146.75 |
| 10,000 | .063 | .113 | .661 | 1.674 | 2.642 | 1.435 | 2.758 | 3,626 | 148.90 |
| 100,000 | .169 | 1.100 | 7.864 | 14.804 | 25.135 | 14.097 | 25.343 | 3,946 | 137.38 |

| Rows | Input bytes | Table/index growth, bytes | CPU s | Longest publish s | Accepted CSV s | Optional analysis s |
|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 10,987 | 704,512 | .266 | .101 | .030 | .465 |
| 10,000 | 119,720 | 4,513,792 | 1.844 | .091 | .098 | .450 |
| 100,000 | 1,297,000 | 41,926,656 | 16.172 | .091 | .776 | Skipped |

Total covers upload through worker completion, including configuration, queueing and simulated interruption. The worker includes replay, validation, matching, publication and other overhead. **Resume overlaps the worker time** and includes all remaining processing. CPU covers the Python process during the total. Export and analysis are additional. The one eligible measure exercises IQR only. Peak working set includes these additional stages and imports of libraries, excludes PostgreSQL and browser memory and varies with process initialization. The largest run skipped analysis. Storage counts relations and indexes in the test schema, excluding WAL and global database overhead.

## What was verified

Each file starts with 50% unique accepted orders. The remainder references the first half or fails a positive amount rule. The harness interrupts after a real halfway commit and ages the lease in the isolated schema. Attempt two reclaims it. This simulates lease loss without waiting 15 seconds. The [separate process experiment](engineering.md#milestone-6--recovery) covers an actual worker exit.

Every run checked 50% accepted, 12.5% duplicates with equivalent decimals, 12.5% conflicts, 25% invalid, one finding per invalid row and the accepted CSV row count. At 100,000 that means 50,000 accepted, 12,500 duplicates, 12,500 conflicts and 25,000 invalid. These are narrow records and one worker. Wide strings, many rules, concurrent downloads and remote latency can dominate other workloads.

## Engineering decisions

Publication cost 14.8 of 25.1 worker seconds at the largest size. Each group requires a workspace lock, lease check, constrained inserts and a guarded update. An exploratory 10,000-row comparison of SQLAlchemy batched INSERT RETURNING took 1.80 s in publication versus 1.64 s originally. Single timings are noisy and provided no reason to retain the change. Keep the atomic 250-row boundary. Profile server-side insert and index work before considering staging or COPY.

Revision one reads use the original key directly. Later revisions retain the sparse version query. Group matching probes the accepted-key index and verifies exact values. CSV encoding now writes UTF-8 incrementally to a byte buffer. Downloads still verify totals before delivery and occupy memory until sent. Two concurrent exports per API process limit multiplication. No speedup or hard memory guarantee is inferred. The UI pages results and limits each method to 50 examples.

## Reproduce

Use the [local setup](runbook.md#reproduce-in-a-fresh-location), start the project database and run from the repository root. Start with 1,000. Check CPU, free memory and storage before substituting 10000 or 100000. Use one process per size. The harness requires the local project database, creates a randomly named schema, commits real groups and drops only that schema on exit.

```powershell
python -B -c "import dev; dev.run(dev.PYTHON, '-B', 'benchmark.py', '1000', cwd=dev.BACKEND, env=dev.backend_env())"
```

## Version 2 Phase 4

### Pipeline reference

Fresh runs before changing dashboard reads and rendering, using the same laptop and interruption harness. Times are seconds. Each repeated column reports its own median except peak memory, which reports the highest observed process working set. Resume overlaps processing. Accepted CSV generation is outside total. Larger runs skipped analysis. The original single observations above are historical context. These timings do not establish a processing speedup.

| Rows | Runs | Ingest | Validate | Match | Publish | Resume | CSV | Total | Total range | Rows/s | Peak MiB | DB growth B |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 3 | 0.0971 | 0.0057 | 0.0413 | 0.142 | 0.1282 | 0.0211 | 0.3714 | 0.3484–0.3956 | 2692 | 147.5 | 704512 |
| 10,000 | 3 | 0.112 | 0.057 | 0.5121 | 1.3656 | 1.1182 | 0.0807 | 2.2102 | 2.089–2.2624 | 4525 | 150.27 | 4513792 |
| 25,000 | 1 | 0.1476 | 0.173 | 1.543 | 4.018 | 3.6195 | 0.2054 | 6.2091 | — | 4026 | 131.8 | 10657792 |
| 50,000 | 1 | 0.1796 | 0.3705 | 3.8741 | 8.921 | 7.9045 | 0.3992 | 13.968 | — | 3580 | 134.86 | 21184512 |
| 100,000 | 1 | 0.2269 | 0.6663 | 7.582 | 14.8435 | 12.5572 | 0.7048 | 24.4188 | — | 4095 | 138.07 | 41926656 |

All nine trials resumed on attempt two and passed outcome and accepted export count checks. At 100,000 rows the Python process used 10.625 CPU seconds during processing. Database publication accounted for about 61% of wall time. Matching took another 31%. Changing checkpoint size or removing indexes risks more replay or slower reference lookup. Keep 250-row commits and exact equality verification until a controlled alternative demonstrates a net benefit.

**Supported capacity stays at 10,000 records, 4 MiB and 64 fields.** Synthetic narrow files in disposable schemas cannot establish memory, contention, worst-case findings, browser or revision costs for larger inputs. Database growth excludes WAL. Peaks exclude Docker and the browser. The 16 GB test machine does not establish an 8 GB guarantee. Keep 200 rows per repair batch and 100 approvals per import including reversals.

### Application measurements

The [workflow profiler](../backend/profile_workflows.py) uses four synthetic deliveries. Times in milliseconds are minimum / median / maximum of seven in-process GETs. Statement counts include ownership verification. Payloads are uncompressed response bytes after the changes. These exclude browser rendering and real network latency.

| Request | Before | After | SQL before → after | Bytes |
|---|---|---|---|---:|
| Dashboard history | 11.50 / 12.63 / 16.52 | 8.31 / 9.05 / 10.66 | 3 → 2 | 1,753 |
| History with worker signal, now the default dashboard request | unavailable | 10.32 / 11.00 / 14.08 | — → 2 | 1,788 |
| Dataset history | 12.82 / 14.07 / 16.41 | 13.06 / 13.32 / 15.93 | 3 → 3 | — |
| Suggestions | 18.17 / 19.02 / 25.90 | 19.85 / 21.67 / 26.04 | 4 → 4 | 53,373 |

The original history response used 1,493 bytes. The worker signal shares the history request. One 120-row preview and approval took 34.32 and 65.67 ms before, 36.58 and 67.65 ms after. Suggestions and batch actions show no speedup. No evidence justified new indexes or a cache with revision invalidation risk.

[Scale test](../frontend/tests/Scale.test.tsx) with 200 collapsed candidates and one mocked request in both runs. Mounted elements before/after selecting the group fell from 1,028/1,429 to 54/55. One happy-dom load/select observation went from 72/50 to 35/3 ms. The regression guards element count and requests, without imposing a machine-dependent timing threshold. These are component observations, excluding browser paint.

| Windows Vite asset | Phase 3 local kB (gzip) | Phase 4 initial kB (gzip) | Phase 4 deferred kB (gzip) |
|---|---:|---:|---:|
| JS | 340.04 (102.06) | 331.28 (101.14) | 27.78 (6.66) |
| CSS | 38.97 (8.07) | 48.53 (11.79) | 1.06 (0.49) |

Loading benchmark evidence on demand reduced initial JS. The responsive styles increased initial JS plus CSS by 2.80 kB compressed. Total assets grow further when opening Benchmarks. Small SVG plots and labelled bars avoid loading a general chart runtime for these views.

**Published comparison.** [Phase 3 Linux Actions build](https://github.com/Shakir-j/data-quality-recovery-platform/actions/runs/51425265896/job/158903889092) reported CSS **37.80 / 9.32 kB** raw/gzip. The earlier 38.97 / 8.07 observation was local. The final Phase 5 Windows build again differs from Linux for CSS (48.53 / 11.79). Keep build environments separate. The precise cause of the CSS differences was not isolated.

| Linux asset in kB (gzip) | Phase 3 Actions | Phase 5 Docker initial | Phase 5 deferred |
|---|---:|---:|---:|
| JS | 340.04 (102.06) | 331.61 (101.26) | 27.78 (6.66) |
| CSS | 37.80 (9.32) | 47.37 (11.53) | 1.06 (0.49) |

Initial Linux JS plus CSS grew 1.41 kB compressed between these builds. Docker and Actions are different Linux environments.

From the repository root, run the following separately with the local database available. For the second command, choose a single size from the table and check free resources first. Never change the application limit. Each process uses its own temporary schema.

```powershell
python -B -c "import dev; dev.run(dev.PYTHON,'-B','profile_workflows.py',cwd=dev.BACKEND,env=dev.backend_env())"
python -B -c "import dev; dev.run(dev.PYTHON,'-B','-c','from benchmark import trial; trial(1000)',cwd=dev.BACKEND,env=dev.backend_env())"
```

## Hosted container rehearsal

One local Linux app container, 0.1 CPU, 512 MiB RAM, no swap, no public network. The client and TLS PostgreSQL 18 ran outside its cgroup. A temporary CA validated the server name. A mismatched IP failed. PostgreSQL reported TLS 1.3. The app ran as UID 10001 with a restricted SQL login on port 9018.

- Uploaded 10,000 synthetic rows with a unique code, varied amounts, units and two markets. After observing 4,250 committed rows, requested a restart. The stored checkpoint reached 4,750. Attempt two completed with 10,000 accepted export rows. Client wait was 42.88 seconds after start acknowledgement, including restart and polling.
- Global IQR, contextual IQR and Isolation Forest on that revision completed in 31.0 seconds of client wait. Post-restart cgroup memory peak was 346,841,088 bytes (330.8 MiB), zero OOM kills. The previous container instance had a separate counter. Both web role connections remained idle for at least 161 seconds after the workload.
- The final image, after moving wakeup to transaction commit, reused the disposable database. Verified static assets, liveness, readiness, cookie attributes, a new 133-row import, 120 approved and reversed repairs, accepted CSV counts 1 / 121 / 1 for R1–R3, an insufficient-data analysis and foreign workspace denial. The first probe preceded socket binding. Wait for the readiness result before starting acceptance.

These measurements describe a local rehearsal. The [independent hosted review](engineering.md#independent-hosted-acceptance) subsequently exercised the public HTTPS application. It did not measure sustained concurrency, cold-start distributions, worst-case 64-field workloads or hosted storage growth. See the [deployment guide](release.md).

## Startup import check

During closeout, one offline import check used the existing Linux release image with 0.1 CPU, 512 MiB, no swap, a read-only filesystem and no network. From inside the Python process, importing the release module took 18.99 seconds. Importing through the API and worker modules took **34.50 seconds cumulative**, with 114.7 MiB peak process RSS. Polars was loaded. NumPy, scikit-learn and the detection module were still unloaded. The image user could load CA certificates from `/etc/ssl/certs/ca-certificates.crt`.

This diagnostic excluded database access, TLS negotiation, server binding, traffic and model fitting. It measured module imports once, not an end-to-end cold start. It cannot establish why the hosted gateway returned 502. See [startup diagnostics](operations.md#startup-and-gateway-errors).
