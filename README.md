# Data Quality and Recovery Platform

**[Interactive demo](https://shakir-j.github.io/data-quality-recovery-platform/)** · **[Try a repair](https://shakir-j.github.io/data-quality-recovery-platform/#repair)** · [Architecture](#architecture) · [Documentation](docs/runbook.md)

[![GitHub Actions](https://github.com/Shakir-j/data-quality-recovery-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Shakir-j/data-quality-recovery-platform/actions/workflows/ci.yml)

An order feed can arrive twice, contain a changed invoice amount or fail halfway through an import. Treating every repeated ID as a duplicate can hide a billing error. This platform validates CSV and JSON, separates identical orders from conflicts and resumes interrupted work from PostgreSQL checkpoints.

**Try a repair in your browser.** Preview the city correction for order A4, then apply it. Accepted orders rise from 18 to 19 out of 24. Reverse the repair to restore the original counts. The synthetic demo needs no account, upload or running backend.

[Optional full application](#two-minute-walkthrough) · [Run locally](#run-locally)

![Dashboard showing 546 processed records, 339 accepted, 353 passing validation and a breakdown of duplicate, conflicting and invalid records](docs/phase4-dashboard.jpg)

[Delivery trends](docs/phase4-trends.jpg) · [Mobile dashboard](docs/phase4-mobile.jpg) · [Anomaly investigation](docs/analysis.jpg)

## Two-minute walkthrough

For real processing, visit the [optional full application section](https://shakir-j.github.io/data-quality-recovery-platform/#guide) and select **Check availability**. Keep exploring the demo while the service wakes. After both checks pass, **Open live app** opens a new tab. Use public or synthetic data only. The hosted example below uses a separate 103-row sample.

1. Open **New import → CSV → Load synthetic CSV example**. Choose **Upload & preview**.
2. Keep the suggested types. Expand **Choose business key columns** and select only `order_id`. Choose **Save & review schema**, then **Confirm & start processing**.
3. Check the 103 outcomes. **100 accepted, one duplicate, one conflict and one invalid**. The duplicate and conflict both passed validation. Inspect their references to the first accepted order.
4. Choose **Run analysis**. Compare the unusual amount on record #10 with its typical range. Advisory flags leave accepted rows unchanged.
5. Under **Records & corrections**, inspect #1. Replace the blank order ID with `D2000`, preview and approve. Revision 2 has **101 accepted**. Download **Accepted CSV**.

## Engineering decisions

- **Identity and validation.** Required fields check presence. Business keys also identify matching rows. A hash narrows candidates, then exact typed comparisons distinguish equivalent decimals from changed values. Invalid rows stay in quarantine.
- **Recovery.** PostgreSQL commits each group of up to 250 outcomes with its checkpoint. Lease and attempt checks prevent an old worker from publishing after another worker takes over.
- **Human review.** Preview up to 200 [repairs](docs/runbook.md#review-and-reverse-repairs) together, including new collisions. Approval creates a revision. Reversal preserves history and checks dependent records. Exports pin a revision.
- **Monitoring.** [Versioned rules and delivery comparisons](docs/runbook.md#monitor-recurring-orders) track incoming quality separately from later corrections. Incompatible contracts leave gaps in trend lines.

## Architecture

```mermaid
flowchart TB
    subgraph Hosted["Hosted demo"]
        Browser["React in browser"] -->|HTTPS| API["Render Free · FastAPI and static build"]
        API -->|Wake after commit| Thread["Worker thread"]
        API -->|Verified TLS| Neon[("Neon PostgreSQL 18")]
        Thread -->|Jobs and checkpoints| Neon
    end
    subgraph Local["Windows development"]
        Vite["React via Vite"] -->|API proxy| Dev["FastAPI"]
        Dev -->|Imports and jobs| DB[("PostgreSQL 18 in Docker")]
        Worker["Worker process"] -->|Poll and publish| DB
    end
```

Both modes use the same validation, reconciliation and analysis code. The hosted worker scans for unfinished work at startup and waits without querying the database when idle. [Design and recovery guarantees](docs/design.md) · [Deployment guide](docs/release.md)

| Layer | Tools |
|---|---|
| Interface | React, TypeScript, Vite, Tailwind CSS, SVG |
| API and ingestion | Python 3.14, FastAPI, Uvicorn, Pydantic, Polars |
| Persistence | PostgreSQL 18, SQLAlchemy, Psycopg, Alembic |
| Analysis | NumPy, scikit-learn, contextual and global IQR, Isolation Forest |
| Build and tests | Docker, Compose, uv, npm, pytest, Vitest, React Testing Library, GitHub Actions |

## Evidence and limits

| Evidence | Result |
|---|---|
| [Independent hosted acceptance](docs/engineering.md#independent-hosted-acceptance) | Three synthetic imports, 228 records, 220 accepted, 98.25% passed validation. All three jobs completed without retries. |
| [Application CI](https://github.com/Shakir-j/data-quality-recovery-platform/actions/runs/52217826932) | 297 tests passed at `635dcaf` (227 backend and 70 frontend). Migration, strict TypeScript and production build checks passed. |
| [Interactive demo tests](tests/preview.test.mjs) | 15 tests passed locally with Node.js 24. Run `node --test tests/preview.test.mjs` to verify sample data, repairs, benchmark evidence and optional live access. |
| [Local processing benchmark](docs/performance.md#version-2-phase-4) | 10,000 rows in 2.210 seconds median across three interrupted runs. A separate 100,000-row experiment took 24.419 seconds with a temporary test limit. |
| [Local container rehearsal](docs/performance.md#hosted-container-rehearsal) | At 0.1 CPU and 512 MiB, an interrupted 10,000-row import resumed and exported all accepted rows. Post-restart app memory peaked at 330.8 MiB including analysis. |

**Application limits** are 10,000 records, 4 MiB and 64 fields per import. Local timings do not predict hosted latency. The demo can sleep or reach free-tier quotas. Workspace access expires after 24 hours. Stored data requires [operator cleanup](docs/operations.md#retention).

### What the models measure

Hosted analysis compares accepted records within a revision. Contextual IQR falls back to global ranges for sparse groups. Isolation Forest highlights unusual combinations. On [held-out controlled injections](docs/evaluation.md), contextual IQR scored F1 of 0.8085 on synthetic orders and 0.4590 on UCI bike data. Natural bike observations lack verified error labels.

**Benchmarks** shows offline results. In the [local-only Dry Bean repair demo](docs/runbook.md#review-a-missing-variety), Extra Trees offered 1,526 predictions for 2,475 masked labels. Six were wrong and 949 received no prediction. These experiments cannot establish accuracy on arbitrary uploads. [Evaluation and reproduction](docs/transfer.md) · [Aggregate results](frontend/src/benchmark.json)

The sample adapts six measurements from Köklü and Özkan’s [UCI Dry Bean dataset](https://doi.org/10.24432/C50S4B) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), renames fields and masks the variety.

## Run locally

Use Windows, Docker Desktop with Linux containers, Python 3.14, uv, Node 24.13+ within 24.x and npm 11. Clone the repository and follow the [one-time setup](docs/runbook.md#reproduce-in-a-fresh-location) to install locked dependencies outside the source tree.

From the repository root, run `python dev.py start` in PowerShell and open [the local dashboard](http://127.0.0.1:5173/). Keep that terminal open. In a second terminal, use `python dev.py test` for the [regression suite](docs/runbook.md#automated-checks) or `python dev.py stop` to stop services while retaining the database volume.

[JSON API](docs/runbook.md#programmatic-json-example) · [Worker interruption demo](docs/runbook.md#reproduce-a-worker-interruption) · [Engineering log](docs/engineering.md) · [CI workflow](.github/workflows/ci.yml)

Inspired by the [C4GT MedPlat ingestion challenge](https://github.com/CodeForGoodTech/C4GT/issues/544).
