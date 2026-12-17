# Approved product and engineering decisions

The local application provides session-isolated CSV drafts, durable processing jobs, checkpoint recovery, structural outcomes and CSV export alongside the dashboard and health checks. See [the engineering log](engineering.md) for verification results. The following sections describe the intended product and its design requirements, including work planned for future milestones.

## Planned scope

An analyst or application submits structured data, investigates problems, recovers interrupted work, approves corrections and exports reconciled results. The [MedPlat ingestion challenge](https://github.com/CodeForGoodTech/C4GT/issues/544) inspired this independent prototype. Its multi-source streaming and multiple destination acceptance criteria are outside our initial scope.

Support generic bounded CSV and individual or grouped flat JSON submissions. Use attributed public bike-sharing data and controlled synthetic business records. Accept valid records and quarantine invalid or conflicting records only where parsing is reliable. Never claim a latency or delivery guarantee without measurements.

Defer upload resumption, fuzzy matching, continuous streaming, full rollback, advanced reporting and connector infrastructure. Schema drift, richer profiles, historical comparisons, bulk previews and one public feed are optional.

## Planned design

- One Python codebase shared by FastAPI/Uvicorn and a separately running worker. Start with one active worker. PostgreSQL 18 stores bounded original bytes, jobs and business state. Compose provides local isolation. Avoid dependence on continuous cloud execution or temporary local cloud files.
- React, TypeScript, Vite, Tailwind and Recharts support history, new import, details, recovery and results. Use server pagination, revision-bound exports and bounded polling. Enforce ownership on the server for every access. Isolate temporary visitors and scope API credentials to each workspace.
- Pydantic validates requests. Detect duplicate JSON keys before ordinary mapping conversion. Preserve original bytes, exact decimal representations and identifiers. Use the Python CSV parser for quoted logical records and Polars for bounded column processing. Reject ambiguity that destroys record boundaries.
- Planned relations are workspaces, imports, input_chunks, idempotency_keys, jobs, job_attempts, record_versions, findings, corrections, analysis_runs and processing_events. Use SQLAlchemy with Psycopg 3 and incremental reviewed Alembic migrations. Milestone 3 adds imports, input_chunks, idempotency_keys, jobs and record_versions to the existing workspaces and Alembic tracker. Attempt numbering lives on the job until the later recovery milestone.

## Current CSV implementation

An upload is a durable draft. The draft, immutable bytes and upload receipt share a transaction. Confirmation creates the single job. Its existence defines submission, so there is no independent submitted flag that can disagree with the queue. A preview has no job. One worker normally claims one import at a time. PostgreSQL keeps the current attempt, progress and counts on the job. The API derives interruption from an expired lease. Each committed group stores original field strings and one structural outcome per ordinal. Validation and correction revisions remain future work.

## Correctness rules for the full design

1. Persist the complete immutable submission before acknowledgement. Verify its fingerprint and frozen configuration on recovery. Use the configuration digest for optimistic configuration updates and retain processor compatibility separately.
2. A source identity is the import plus logical ordinal. Keep it stable across retries and sparse correction versions. Business identity is configurable. Compare canonical values after fingerprint lookup. Detect duplicates across groups within one import. Separate intentional reimports by new submission keys.
3. Authenticate and authorize first. Resolve the workspace, operation, key and request fingerprint before mutable revision checks. Replay matching receipts, reject changed requests under the same key, and store new acknowledgements atomically with their effects.
4. Lock only needed resources in order from workspace to receipt, import, job and ordered records. Discover candidates without holding job locks before the parent import lock. Heartbeats lock only their job. Verify lease, generation, owner, revision and checkpoint before publishing. Compute outside transactions. Retry transient failures within bounds and inspect durable state after uncertain commits.
5. Persist each group's outcomes, findings and contiguous checkpoint atomically. Replay from original logical boundaries when needed. Compare recovered identities, values, classifications, references and findings against an uninterrupted run.
6. Classify invalid first, then exact duplicate, then same-key conflict, otherwise accepted. Every reliably parsed record has one primary outcome per published revision. Count findings separately. A broken file cannot publish completed results.
7. Use composite foreign keys for tenant and import consistency. A duplicate or conflict references the accepted version by import, ordinal and valid-from revision. Enforce target eligibility and non-overlapping version intervals. Protect accepted records. Only approved corrections may create revised outcomes. Recheck dependent rules and publish revision and reconciliation together.
8. Permit one active job per import. Allow explicit cancellation of analysis for corrections, invalidate stale workers and bound retries. Stale or failed analyses cannot change validation outcomes. Cleanup must honor active work and a bounded recovery grace period. Allow only authorized, complete, revision-consistent exports. Document spreadsheet formula risks.

## Planned evaluation of anomaly detection

Fit once per appropriate reference population, score consistently and publish results only for the matching revision. Exclude identifiers. Compare IQR and contextual thresholds with Isolation Forest and optionally Local Outlier Factor. Provide evidence for review and leave corrections to people.

Separate inspection from evaluation. Use time-ordered train, validation and held-out partitions, reproducible injections preserving cross-column relationships, legitimate unusual cases and equal review budgets. Compare precision, recall, F1, average precision, Precision@K, time and peak memory. Report synthetic and natural evidence separately. Adopt the best supported method.
