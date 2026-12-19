# Approved product and engineering decisions

Milestones 1–6 are approved. The local application provides session-isolated CSV drafts, durable processing jobs, checkpoint recovery, schema review, validation, quarantine, reconciliation and export. See [the engineering log](engineering.md) for evidence. Milestones 7–12 remain planned.

## Planned scope

An analyst or application submits structured data, investigates problems, recovers interrupted work, approves corrections and exports reconciled results. The [MedPlat ingestion challenge](https://github.com/CodeForGoodTech/C4GT/issues/544) inspired this independent prototype. Its multi-source streaming and multiple destination acceptance criteria are outside our initial scope.

Support generic bounded CSV and individual or grouped flat JSON submissions. Use attributed public bike-sharing data and controlled synthetic business records. Accept valid records and quarantine invalid or conflicting records only where parsing is reliable. Never claim a latency or delivery guarantee without measurements.

Defer upload resumption, fuzzy matching, continuous streaming, full rollback, advanced reporting and connector infrastructure. Schema drift, richer profiles, historical comparisons, bulk previews and one public feed are optional.

## Planned design

- One Python codebase shared by FastAPI/Uvicorn and a separately running worker. Start with one active worker. PostgreSQL 18 stores bounded original bytes, jobs and business state. Compose provides local isolation. Avoid dependence on continuous cloud execution or temporary local cloud files.
- React, TypeScript, Vite, Tailwind and Recharts support history, new import, details, recovery and results. Use server pagination, revision-bound exports and bounded polling. Enforce ownership on the server for every access. Isolate temporary visitors and scope API credentials to each workspace.
- Pydantic validates requests. Detect duplicate JSON keys before ordinary mapping conversion. Preserve original bytes, exact decimal representations and identifiers. Use the Python CSV parser for quoted logical records and Polars for bounded column processing. Reject ambiguity that destroys record boundaries.
- Current relations include workspaces, imports, input_chunks, idempotency_keys, import_configs, jobs, record_versions and findings. SQLAlchemy uses Psycopg 3 and incremental Alembic migrations. The job holds its current attempt and lease timestamp. Separate attempt history is deferred until an audit requirement justifies it. Corrections and analysis remain planned.

## Current CSV implementation

An upload is a durable draft. The draft, immutable bytes and upload receipt share a transaction. Confirmation creates the single job. Its existence defines submission, so there is no independent submitted flag that can disagree with the queue. A preview has no job. One worker normally claims one import at a time. PostgreSQL keeps the current attempt, progress and counts on the job. The API derives interruption from an expired lease. Each committed group stores original field strings and one outcome per ordinal. Correction revisions remain future work.

## Recovery contract

**Transitions.** Confirmation creates one queued job per import. A short PostgreSQL `FOR UPDATE SKIP LOCKED` transaction claims a queued, expired or retry-eligible job in an active workspace. It increments the attempt, clears the previous error and sets running. Only the job is locked during claim. A completed or failed job cannot be reclaimed. Repeated confirmation returns the existing job. There is no manual retry endpoint.

**Ownership.** The attempt number is a fencing token. The worker needs the matching workspace, import, attempt, frozen digest, checkpoint, running status and an unexpired 15-second lease to change progress. Use database time. Renew on group commit and at cooperative checks during replay and group processing after five seconds of work. A single long blocking operation can still lose its lease. A late worker must abandon its result. Expired running jobs appear interrupted even before a replacement arrives.

**Atomicity.** Compute outside write transactions. Publication locks workspace before job, writes versions, links, findings and counts, then advances progress and renews the lease or marks completion. Recheck ownership and workspace lifetime at the final update. An unsuccessful check rolls back the group. Failure writes use the same workspace-first order and fencing. A heartbeat updates only its job.

**Retries.** Connection loss, timeouts, serialization failures, deadlocks and selected temporary PostgreSQL errors can interrupt a job. Use the existing interrupted status, attempt and timestamp for 2, 4, 8 and 16 second minimum delays. The fifth unsuccessful attempt is terminal. Incompatible input or configuration, inconsistent progress and non-retryable errors fail closed. If storage is unavailable, the service backs off from one to 30 seconds between failed polls. It can reclaim an abandoned attempt when the lease expires. Process restarts and job attempts have separate budgets.

**Uncertain commits.** After an ambiguous write failure, read the durable job in a fresh transaction. An exact match on identity, attempt, digest, end checkpoint and expected state confirms publication, including final completion. Otherwise an error update can touch only the previous checkpoint under live ownership. If verification and error recording are unavailable, allow lease expiry. On reclaim check committed outcome counts and ordinal continuity, finding totals, source, parser and frozen configuration. Replay logical CSV records through the checkpoint and reconstruct prior accepted candidates from PostgreSQL. These checks detect inconsistent progress. They do not audit every stored field against administrative tampering.

**Guarantee.** Execution is at least once for retried work. Within a completed import each ordinal has exactly one persisted initial version and its counters advance once. This relies on transactional storage, constraints and guarded updates. It does not guarantee successful completion during indefinite outages or delivery to an external destination.

## Validation contract

**Interpretation.** The parser counts logical data records, so a quoted newline does not move the next record number. Suggestions consider the first 200 records, skip wrong widths and empty cells, and show up to three distinct examples per column. All populated examples must parse. Uncertain dates, obvious identifier labels, leading zeros, long or fixed-width distinct integers, 0/1 ambiguity, sparse evidence and mixed types favor text. This heuristic can miss identifiers. Review it on every import. The original bytes and original field strings stay independent of typed comparisons.

| Setting | Meaning |
|---|---|
| Missing | Optionally trim outer whitespace for checks. Empty text or one of up to eight exact, case-sensitive markers counts as missing. Only required missing values fail. Optional missing values skip other checks. |
| String | Length in Unicode code points up to 4,096. Optional ASCII digits or ASCII alphanumeric format. Up to 32 allowed values. Matching is exact or uses Unicode case folding. Markers and list entries are nonempty, at most 128 characters each. |
| Integer, decimal | Optional sign, ASCII digits, optional decimal fraction for decimals only. Up to 38 digits in the original number. No grouping, exponent, rounding or binary floats. Decimal precision limits significant digits including trailing fractional zeros. Scale limits written fractional places. These are maxima, so precision 6 and scale 2 allow 123456 or 1234.56. |
| Boolean | Pick true/false, yes/no or 1/0. Letter case is ignored. Inference suggests only the first pair. |
| Date, date and time | Real calendar dates in YYYY-MM-DD, DD/MM/YYYY or MM/DD/YYYY, one format per column. Time requires YYYY-MM-DD followed by T or one space and HH:mm:ss. Wall time only, no fractional seconds, offset or timezone conversion. |
| Bounds | Numeric or temporal minimum and maximum in the selected format, inclusive by default. Each may be exclusive. A positive quantity can use an exclusive minimum of zero. |
| Comparisons | Up to eight. Use distinct indices, target first. Equality uses interpreted values of like types or mixed numbers. Category case folding affects list membership only. Order numbers or matching temporal types. A sum compares the target to 2–8 numeric components with 90-digit decimal arithmetic. Missing or failing fields skip dependent comparisons. |

The server rejects unsupported combinations, reversed or empty bounds, duplicate comparisons and impossible ordering cycles. It does not solve every possible combination of sums, ranges and categories. Pydantic checks configuration once per load. A reusable validator compiles bounds, allowed sets and explanations. Polars measures widths and literal empty counts in groups. Python applies exact business rules to each row. A wrong width produces only `row.WIDTH`. Ambiguous record boundaries reject the file.

**Editing.** A type change retains required status, trim and missing markers. Integer and Decimal share exact whole-number boundaries and their inclusive or exclusive flags. Integer conversion strips only an all-zero fractional suffix and reports the notation change. Fractional limits are removed with an explanation, never rounded. Incompatible type-specific options are reported beside the column and during the same review session. Changing a date format clears its bounds with a warning to avoid reinterpreting ambiguous dates. Comparisons remain editable and incompatible ones block saving. Review the displayed saved configuration before starting. Notices are transient.

**Confirmation.** A draft saves expanded settings in `import_configs`. SHA-256 covers compact sorted-key JSON of the parser contract and configuration including ordered columns, markers, rules and normalization. An update compares the current digest or explicit null under the workspace lock. The start transaction checks the submitted digest and binds it to the only job. The foreign key and triggers protect that binding. New rules require another import. The parser settings fingerprint and processor compatibility check protect replay separately. Historical `structure-v1` jobs have a null config digest and retain processed/wrong_width outcomes. Historical `validation-v1` keeps its valid/invalid split and digest. New imports use `reconciliation-v1`. Never change the meaning of a frozen rule ID without a compatible processor or migration.

**Publication.** On each claim verify immutable bytes, parser settings, header and frozen configuration. Replay logical records through the checkpoint. Publish at most 250 records, their issue arrays, profile changes, counters and checkpoint in one transaction guarded by workspace, attempt, lease and expected checkpoint. Lease expiry after 15 seconds permits another claim, with five attempts maximum. A lost owner cannot advance progress. Interrupted groups roll back. Completed groups stay visible to recovery. Only complete jobs expose results and downloads.

**Metrics.** Total equals valid plus invalid. Pass percentage is 100 × valid / total rounded to two decimal places. Any finding quarantines that record logically. Missing includes optional values in correctly sized rows. Invalid by column counts a record once for each affected column including comparison participants. Width errors have no column assignment. Findings count every occurrence by rule, so neither column counts nor rule counts are additive record counts.

**Storage and bounds.** Alembic `0003_validation` adds the configuration, nullable job digest and profile, version outcomes and the findings relation. Foreign keys bind each array to its import, workspace and record version. The outcome index supports ordered filters. A PostgreSQL GIN index supports issue membership. One key such as `c2.MINIMUM` or `x1.SUM` points into the summary dictionary by zero-based column or comparison index. Joined pages avoid a query per record. The dictionary is reconstructed from the frozen schema. The [API and example](../README.md#csv-api) explain how to resolve the keys.

One field can fail at most three checks together, such as range, precision and scale. A conservative ceiling is 64 × 3 + 8 = 200 IDs per row, 50,000 per group and two million per 10,000-row file. The database rejects oversized arrays. No failures are dropped. A findings page holds at most 50 rows. Downloads read batches and buffer one complete response for count verification, so large concurrent downloads can multiply memory use. The findings report retains raw invalid values, CSV applies spreadsheet protection and a short invalid row stays short. Storage growth and expired data need retention controls before public use.

## Reconciliation

Required fields enforce presence. Only selected key columns determine business identity. A required non-key field still participates in full-row equality. With no key, two valid rows must match across every typed field to count as duplicates.

**Identity.** A workspace submission key makes an upload retry safe. Import ID and one-based logical ordinal identify the source record. The optional business key identifies an entity inside that import alone. The expanded configuration includes an ordered array of distinct column indices, empty for full-record matching. This array participates in the digest, stale-save check and freeze. Historical configurations omit the field from stored JSON to preserve existing digests.

**Exact comparison.** Keep original cells. Apply only confirmed trimming, then map empty strings and configured missing markers to null. A missing key component gives one MISSING_KEY finding even if also required. Wrong-width rows retain WIDTH alone. For valid rows, tag each scalar by type. Keep strings exact, including case and leading zeros. Allowed-value case settings affect validation only. Compare parsed Booleans, ISO dates and timestamps, and exact numeric text with fractional trailing zeros removed and signed zero represented by zero. There is no floating-point conversion or rounding. Serialize the typed key tuple as a UTF-8 JSON array, preserving field boundaries. In full-record mode the tuple covers all columns.

**Selection.** The [matcher](../backend/app/reconciliation.py) excludes invalid rows first. For each group of at most 250, collect requested keys and SHA-256 fingerprints. After the first group, issue at most one streamed SELECT for those fingerprints, scoped to the workspace, import, revision 1 and committed ordinals. In ascending ordinal order retain just the first accepted row for each requested **exact** key. Even a fingerprint collision must pass this equality check. Walk the new rows in order, using the same map for earlier rows in this group.

| Condition in order | Outcome | Reference |
|---|---|---|
| Any finding | invalid | None |
| Equal key and entire typed row | duplicate | First accepted, EXACT_MATCH |
| Equal business key but different typed row | conflict | First accepted, KEY_CONFLICT |
| Otherwise | accepted | None, insert into map |

A second copy of a conflict still differs from its accepted reference. It remains a conflict. Full-record matching cannot produce conflicts. For inspection, recompute differing column indices from the frozen schema and original cells. The four CSV exports retain source order and spreadsheet protection. Reconciliation JSON contains original values, outcomes, version numbers, reasons and direct links. The findings report remains independent.

**Durability.** Migration `0004_reconciliation` adds a partial B-tree on (import_id, match_hash) for accepted rows, a 32-byte fingerprint on each validation pass for new imports, link columns and two job counters. A composite foreign key targets (import_id, ordinal, valid_from, outcome). Checks require an earlier ordinal, the same revision and an accepted target for duplicates and conflicts, with absent links otherwise. Existing import/workspace constraints enforce tenant consistency. This prevents chains, cycles and ineligible targets. The worker determines semantic equality. Correction revisions need a separate design review before these constraints change.

**Accounting and replay.** Under the existing workspace, lease, attempt and checkpoint checks, one transaction publishes rows, hashes, references, findings, profile, counters and progress. A failed group leaves the prior checkpoint intact. A retry rebuilds its map from durable accepted rows after checking source and settings. A process-local set alone would lose cross-group state after restart and cannot supply original versions for comparison.

- Checkpoint = processed + rejected. At completion it equals the total.
- Processed = validation passes = accepted + duplicates + conflicts. The database bounds the two nonnegative counters by processed. Accepted is derived by subtraction.
- Rejected = invalid. Count all distinct rule failures separately. Pass and each outcome percentage use total records as denominator, rounded independently to two decimals.

**Cost.** For N rows, group size B, row width W in bytes and C returned candidates across all groups, expected application work is O((N + C) × W) with average constant-time dictionary probes after hashing. The matcher uses O(B × W) memory plus the existing bounded input. Exports separately buffer a response. PostgreSQL may use logarithmic B-tree probes per distinct fingerprint plus row retrieval and sorting, or choose a scan. Extreme collisions can return all earlier accepted rows per group, O(N²/B) candidate rows. Streaming bounds retained memory and exact comparison prevents false matches. See [measured behavior](engineering.md#milestone-5--reconciliation).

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
