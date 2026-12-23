# AI-Powered Data Quality and Recovery Platform

An order can pass every validation rule and still duplicate a previous order. This application helps an analyst find those differences, investigate unusual values, review suggestions, approve individual or grouped repairs and export a consistent result even after worker interruptions.

**All 12 development milestones are complete and approved.** The application runs locally on Windows without a paid API or GPU. See the [milestone record](docs/engineering.md#completion-based-roadmap).

![Dashboard after correcting one synthetic order. All 103 pass validation, 101 are accepted and two carry advisory flags.](docs/dashboard.jpg)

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

## Version 2 · Monitor recurring deliveries

Create a named dataset to track separate CSV or JSON imports. Save reviewed rules as versioned templates, check incoming headers and sample values, and compare original quality across deliveries. Corrections appear separately. Monitoring never edits records or changes acceptance.

Try the [five-file orders walkthrough](docs/runbook.md#monitor-recurring-orders) or read the [metric definitions and thresholds](docs/design.md#version-2-monitoring). Export templates and source baselines before the temporary workspace expires. Keep downloaded files private.

## Version 2 · Evaluate repair suggestions

Open **Benchmark evidence** on the dashboard to compare rule-based repairs, missing-category predictions and alert workloads. On 2,475 masked public labels, Extra Trees offered 1,526 replacements. Six were wrong. [Try the 24-row demonstration](docs/runbook.md#review-a-missing-variety) to inspect the evidence, approve one suggestion and reverse it. Predictions are restricted to that public example. Other imports retain the existing rules.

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
| What fits in the app? | Up to 4 MiB, 10,000 rows and 64 fields per import. One 10,000-row mixed workload took 2.76 s through completion. |
| Can the pipeline go further? | A single isolated 100,000-row experiment with simulated lease loss took 25.34 s. [Workload, stage timings and scope](docs/performance.md) |
| How useful are alerts? | Contextual IQR achieved F1 of 0.809 on held-out synthetic order injections and 0.459 on injected UCI bike data. Natural bike observations have no verified error labels. [Evaluation, attribution and review burden](docs/evaluation.md) |

![Contextual analysis of a synthetic order with an unusually high amount, statistical limits and suggested checks](docs/analysis.jpg)

Temporary workspaces expire after 24 hours. Use public or synthetic data. Cleanup is operator-initiated. The application requires a running worker and persistent database. Continuous streams, fuzzy record linkage and unattended repairs are outside scope. [GitHub Actions](.github/workflows/ci.yml) checks the build and tests. Public hosting remains unverified. See the [operations and zero-cost deployment assessment](docs/operations.md).

Inspired by the [C4GT MedPlat ingestion challenge](https://github.com/CodeForGoodTech/C4GT/issues/544).
