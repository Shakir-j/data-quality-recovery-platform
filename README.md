# AI-Powered Data Quality and Recovery Platform

An order can pass every validation rule and still duplicate a previous order. This application helps an analyst find those differences, investigate unusual values, review suggestions, approve individual or grouped repairs and export a consistent result even after worker interruptions.

**Run locally or review the [container deployment guide](docs/release.md).** The Windows application and isolated Linux release image have been tested. Public deployment is pending. Use synthetic or public data only.

[Architecture](#how-it-works) · [Demo](#try-it-locally) · [Performance](docs/performance.md#version-2-phase-4) · [ML evaluation](docs/transfer.md) · [Engineering log](docs/engineering.md)

![Local demonstration workspace with 546 processed records, 339 accepted and 353 passing validation.](docs/phase4-dashboard.jpg)

Review template confirmation, [delivery trends](docs/phase4-trends.jpg), record lookup across repair pages and worker diagnostics. See the [mobile view](docs/phase4-mobile.jpg), [review walkthrough](docs/runbook.md#review-the-workspace) and [measured limits](docs/performance.md#version-2-phase-4).

## Technology

| Layer | Implementation |
|---|---|
| Interface | React, TypeScript, Vite, Tailwind CSS, SVG |
| API and processing | Python 3.14, FastAPI, Uvicorn, Pydantic, Polars |
| Transactions and durable jobs | PostgreSQL 18, SQLAlchemy, Psycopg, Alembic |
| Statistical and ML analysis | NumPy, scikit-learn, CPU only |
| Delivery and tests | Docker, Compose, uv, npm, pytest, Vitest, React Testing Library, GitHub Actions |

## Try it locally

For a first installation, follow the [Windows setup](docs/runbook.md#reproduce-in-a-fresh-location) with Python 3.14, uv, Node 24.13+ (24.x), npm 11 and Docker Desktop running Linux containers.

For an existing installation, start Docker Desktop and open PowerShell in the repository root. Run the start command and leave that terminal open. When finished, run the stop command in a second PowerShell window in the same directory.

| Command | Purpose |
|---|---|
| `python dev.py start` | Start PostgreSQL 18, apply migrations and launch the API, worker and browser UI |
| `python dev.py test` | Run PostgreSQL integration tests, frontend tests, strict TypeScript and the production build |
| `python dev.py stop` | Stop project services and preserve the database volume |

1. Open [the dashboard](http://127.0.0.1:5173/). Choose **New import**, select CSV or JSON, load the synthetic example and choose **Upload & preview**.
2. Select only **order_id** under **Choose business key columns**. Save, review and confirm. Expect 100 accepted, one duplicate, one conflict and one invalid row.
3. Run **Anomaly analysis**. Inspect the amount on #10 and weight on #22. Check the source and units before drawing conclusions.
4. Under **Records & corrections**, inspect #1. Replace the missing order ID with `D2000`, preview and approve. Revision 2 has 101 accepted rows. Rerun analysis or download **Accepted CSV**.

[More examples](docs/runbook.md#reproduce-the-validation-demo) · [JSON API](docs/runbook.md#programmatic-json-example) · [Worker interruption demo](docs/runbook.md#reproduce-a-worker-interruption)

## Monitor recurring deliveries

Create a named dataset to track separate CSV or JSON imports. Save reviewed rules as versioned templates, check incoming headers and sample values, and compare original quality across deliveries. Corrections appear separately. Monitoring never edits records or changes acceptance.

Try the [five-file orders walkthrough](docs/runbook.md#monitor-recurring-orders) or read the [metric definitions and thresholds](docs/design.md#version-2-monitoring). Export templates and source baselines before the temporary workspace expires. Keep downloaded files private.

## Evaluate repair suggestions

Open **Benchmarks** in the sidebar to compare rule-based repairs, missing-category predictions and alert workloads. On 2,475 masked public labels, Extra Trees offered 1,526 replacements. Six were wrong. [Try the 24-row demonstration](docs/runbook.md#review-a-missing-variety) to inspect the evidence, approve one suggestion and reverse it. Predictions are restricted to that public example. Other imports retain the existing rules.

[Methods, measurements and reproduction](docs/transfer.md) · [Aggregate results](frontend/src/benchmark.json). The sample adapts Köklü and Özkan's [UCI Dry Bean data](https://doi.org/10.24432/C50S4B) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It selects six measurements, renames fields and hides the variety.

## How it works

```mermaid
flowchart LR
    UI[React and TypeScript] -->|REST| API[FastAPI]
    API -->|Draft, schema, jobs| DB[(PostgreSQL 18)]
    DB -->|Claim and replay| W[Python worker]
    W -->|Outcomes and checkpoints| DB
    W -->|Accepted revision| ML[Statistical and ML analysis]
    ML -->|Advisory report| DB
    DB -->|Revision and findings| API
    API -->|Preview, approval, export| UI
```

- **Intake and validation.** CSV and flat JSON share a worker. Pydantic checks the schema, Polars measures row structure and Python evaluates typed constraints, exact decimals and cross-column rules. Required fields enforce presence. Business keys identify matching entities.
- **Reconciliation.** Invalid rows are quarantined. A hash narrows candidates, then exact typed comparison distinguishes duplicates from same-key conflicts. Without keys, full rows must match.
- **Recovery.** PostgreSQL commits outcomes and progress together every 250 records. A lease and attempt number fence stale workers. Retries can repeat computation without duplicating published rows.
- **Corrections.** A [repair review](docs/runbook.md#review-and-reverse-repairs) explains trusted category, format and equality suggestions. Approve up to 200 records per revision or preview a whole-receipt reversal. Active references remain protected. Exports pin a revision. CSV protects risky formula prefixes while JSON preserves original spelling.
- **Investigation.** Contextual interquartile ranges compare similar accepted records. Global ranges cover sparse groups. Scikit-learn Isolation Forest adds a multivariate view. Advisory flags never change accepted records.

The web application uses Vite, Tailwind CSS and accessible text alongside visual summaries. SQLAlchemy and Psycopg connect the API and worker to PostgreSQL. Alembic manages schema history. [Design and invariants](docs/design.md) · [Engineering decisions](docs/engineering.md)

## Evidence and limits

| Question | Local evidence |
|---|---|
| What fits in the app? | Up to 4 MiB, 10,000 rows and 64 fields per import. One 10,000-row mixed workload took a median 2.210 s across three runs with simulated interruption. |
| Can the pipeline go further? | A single isolated 100,000-row experiment with simulated lease loss took 24.419 s on the local laptop. [Workload, stage timings and scope](docs/performance.md) |
| How useful are alerts? | Contextual IQR achieved F1 of 0.809 on held-out synthetic order injections and 0.459 on injected UCI bike data. Natural bike observations have no verified error labels. [Evaluation, attribution and review burden](docs/evaluation.md) |

![Contextual analysis of a synthetic order with an unusually high amount, statistical limits and suggested checks](docs/analysis.jpg)

## Deployment and limits

The [multi-stage image](Dockerfile) serves the compiled UI and API from one HTTPS origin behind a TLS-terminating host. One supervised queue consumer wakes on commit and resumes pending work after restart. The [operator guide](docs/release.md) covers an explicit migration, verified database TLS, least-privilege credentials, health checks and shutdown. The local development launcher still uses a separate worker process.

In a disposable Linux container limited to 0.1 CPU and 512 MiB, a 10,000-row upload resumed after a restart and exported all accepted rows. Global and contextual IQR and Isolation Forest completed with a measured post-restart peak of 330.8 MiB. This single workload excludes PostgreSQL and browser memory. Concurrent public traffic, cold starts on the provider and wide worst-case inputs remain unverified. Dry Bean repair predictions require the optional local public archive.

Temporary workspaces expire after 24 hours. Use public or synthetic data. Cleanup is operator-initiated. The application requires a running worker and persistent database. Continuous streams, fuzzy record linkage and unattended repairs are outside scope. [GitHub Actions](.github/workflows/ci.yml) checks the build and tests. Public hosting remains unverified. See the [operations and zero-cost deployment assessment](docs/operations.md).

Inspired by the [C4GT MedPlat ingestion challenge](https://github.com/CodeForGoodTech/C4GT/issues/544).
