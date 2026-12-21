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
