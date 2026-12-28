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

All 12 original milestones and five Version 2 phases are complete. The [live demo](https://data-quality-recovery-platform.onrender.com/) runs on Render Free and Neon PostgreSQL 18. Earlier entries describe the evidence available at each milestone.

### Version-control checkpoints

After testing and approval, group completed changes into coherent local commits within the authorized scope. Verify the repository boundary, local author and committer, and required account checks before committing. Review the staged files and diff for sensitive data and generated artifacts. Verify the resulting history and working tree. Remote operations and deployment require separate approval.

## Interactive portfolio preview

The [GitHub Pages preview](https://shakir-j.github.io/data-quality-recovery-platform/) works while the full application sleeps. The [Pages workflow](../.github/workflows/preview.yml) tests and packages seven static files including a fallback for legacy launcher links. Only the deployment job can publish. See [GitHub's custom workflow guide](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).

The 24 synthetic orders illustrate how 22 can pass validation while only 18 are accepted. Preview and apply the unique case match on A4 to reach 23 passing and 19 accepted, then reverse it. Reloading clears changes. The incoming delivery history and held-out experiments stay fixed. No uploads, server calls or model inference occur in the preview.

Run `node --test tests/preview.test.mjs` from the repository root to check the sample, published results and launcher. The original five-file preview measured 32,505 bytes. Local and public Chrome checks on that version with backend access blocked covered widths from 320 to 1440 pixels, filters, delivery selection, keyboard approval, cancellation, reversal, reset, benchmark selection and a direct link reload.

### Optional access to a sleeping service

An independent visitor saw HTTP 502, then working health checks. The failed document stayed on screen until a refresh about 61 seconds after launch. The React bundle cannot retry when the gateway never delivered it. The original launcher redirected after two checks. That still made the first interaction depend on hosting.

**Try a repair** now goes directly to order A4. The optional [availability check](../preview/launch.mjs) runs only on request, separately from repair state. Two successful checks reveal a one-minute link. Opening it requires a click. Expiry prevents stale offers without polling. A successful check cannot guarantee the next request will succeed.

All 15 preview tests passed locally. In a loopback browser simulation, the repair could be applied and reversed during network failures, gateway errors and HTML wake responses. Recovery preserved the selected section and repaired data. The link opened a separate test tab only on request. Rechecking hid it immediately. Cancellation, legacy links and layouts from 320 to 1366 pixels were checked without production traffic.

Alembic now loads only for the migration command. NumPy and scikit-learn already load on demand. Polars stays in worker initialization to avoid charging the first import job for library loading under its lease. One offline Linux image run per version at 0.1 CPU and 512 MiB took 27.89 s before and 24.00 s after the change to import through the worker. These observations exclude TLS, database queries, traffic and service wake time. They do not establish a hosted speedup or explain the gateway failure.

Earlier backend verification covered 12 hosted/session tests, TypeScript, Vite and the Docker image. A disposable TLS PostgreSQL 18 instance rejected startup with an empty schema and passed after migration. [Cold-start acceptance](operations.md#launcher-rollout-and-cold-start-acceptance) requires a separate deployed test.

## Independent hosted acceptance

**27 December 2026 · Independent browser test supplied by the project owner.** Three synthetic imports ran on the public deployment. The first two requests returned HTTP 502. The service recovered and the browser review then found a healthy API, database and worker. [Incident notes](operations.md#startup-and-gateway-errors) distinguish these gateway responses from processing failures.

| Outcome | Records |
|---|---:|
| Accepted | 220 |
| Duplicate | 2 |
| Conflict | 2 |
| Invalid | 4 |
| **Total** | **228** |

Acceptance was **96.49%** (220/228). Validation pass rate was **98.25%** (224/228) because duplicates and conflicts passed validation. Three jobs completed with zero failed jobs and zero retries.

- Imported CSV and JSON, created and reused a versioned template, and checked validation and business-key reconciliation.
- Approved and reversed grouped repairs. Revision history persisted after refresh. The historical acceptance trend recovered from 92.31% to 100%.
- Ran contextual IQR and Isolation Forest, detected the deliberately unusual amount of 98,765 and switched benchmark datasets. This custom test value differs from the built-in sample.
- Verified all 62 expected records in the accepted CSV with zero missing or unexpected records. The reconciliation JSON export contained 103 records. These checks concern individual exports, separate from the combined workspace totals.

These results establish functional coverage for the supplied cases. They do not establish production throughput, security certification or accuracy on naturally occurring errors.

### Published verification

The [published baseline](https://github.com/Shakir-j/data-quality-recovery-platform/commit/a565de02bbc98d6f3c6372eeb91073ff1094784a) passed [295 automated tests](https://github.com/Shakir-j/data-quality-recovery-platform/actions/runs/51561242960), comprising 225 backend and 70 frontend tests. The hosted browser results above are independent of CI and [local benchmarks](performance.md). Deployment used the [explicit container CA bundle](release.md#render-configuration) with full TLS verification.

## Version 2 · Phase 5 · Release candidate

**Local verification.** 225 backend and PostgreSQL tests plus 70 frontend tests passed. Strict TypeScript, Vite build, offline dependency checks and all 40 mirrored frontend inputs passed. Alembic remained at `0009_repairs` without drift. Read-only checksums matched across 12 historical tables, including 51 imports, 15,674 record versions and 23 receipts. The Windows UI, API, database and local worker were healthy after restart. At this pre-publication checkpoint, the hosted review had yet to take place.

- Worker diagnostics previously treated a long fit as failed after 20 seconds. Claimed analysis now has a bounded busy state through the 90-second lease window. A dead thread or lost local session cannot keep reporting healthy. Tests cover busy, expired, stopped and unavailable states.
- Constant cloud polling would keep a metered database awake. The hosted worker scans on startup, drains due work and waits for an in-process event while idle. Commit hooks wake it even if the HTTP response is lost. Rollback leaves it asleep. Outstanding leases and delayed retries keep a bounded rescan active. This relies on a single web process.
- Verified TLS hostname rejection, a restricted runtime role and startup against an existing database. A premature HTTP probe failed before socket binding. Wait for health before testing. The [rehearsal](performance.md#hosted-container-rehearsal) includes an interrupted import and optional analysis. That rehearsal used no provider traffic and measured no hosted uptime.
- Reconciled the Phase 3 CSS discrepancy against the actual published Linux job. Preserve build environment and measurement scope when comparing sizes.

## Version 2 · Phase 4 · Workspace review

**Visual review accepted** for the desktop dashboard, historical trends, mobile dashboard, Operations and Benchmarks. See the [review steps](runbook.md#review-the-workspace), [decisions](design.md#version-2-workspace-and-diagnostics) and [measurements](performance.md#version-2-phase-4).

- Saving a template in the library looked like applying it. The editor now separates available, copied, changed and matching settings. The review requires deliberate consent for permissive or bypassed rules. Tests cover the guard and the difference between a key and its stored Required flag.
- Collapsing a repair group left every editor mounted. Mounting details on demand reduced the selected 200-row group from 1,429 elements to 55. Keeping choices outside those editors preserves them across filtering and record lookup. A preview includes hidden selections.
- Previous dashboard reads counted and fetched separately. The 20-import cap permits one consistent inventory after ownership verification. A real worker loop signal distinguishes an available API from an available processor. A long task can delay that signal. The server lease still decides recovery.
- Related warnings are grouped. Missing or incompatible measurements leave gaps. A statistical shift alone cannot establish worsening quality. Exact values accompany the plots. A generic utility class added an unintended outline to the outcome chart. A scoped name fixed it.
- The earlier monitoring and benchmark visualization backlogs below are addressed here. Benchmark measures and data remain fixed. Phase 3 experiments were reused. No new dependency, schema or capacity increase.

**Verification.** 221 backend/PostgreSQL and 70 frontend tests passed, including the prior 281-test foundation. Strict TypeScript, production build, lock and dependency checks passed. Alembic remained at `0009_repairs` without drift. Read-only checksums over pre-existing rows matched in all 12 data tables, excluding transient workspace sessions and newly added demonstration data.

**Automated browser rehearsal.** Three synthetic deliveries showed 100%, 60%, 100% acceptance and an 80% middle validation pass rate. Selecting #133 survived clearing the lookup. Approving 120 suggestions moved accepted rows from 1 to 121. Reversal restored 132 invalid rows. Dry Bean #3 showed DERMASON with SIRA as alternative. Approval and reversal changed invalid counts from 24 to 23 to 24. Both histories retained R2 and R3. Verified benchmark switches, live Operations, back/forward, refresh and keyboard drawer dismissal. Checked representative pages at 1920, 1366, 1280, 768, 390 and 360 CSS pixels. This is a browser sample, with no physical device, screen reader or full accessibility audit.

**Interview takeaway.** A visually collapsed panel can still allocate every input. Measure the actual DOM and SQL statements alongside timing. A fast isolated worker benchmark alone cannot justify changing a public input contract.

## Version 2 · Phase 3 · Evaluating decisions under review limits

Implemented locally for independent review. [Methods and results](transfer.md) preserve the earlier benchmark and separate controlled damage, unlabelled observations and simulated clean controls. The dashboard reads the same aggregate JSON as the report. Replaying the frozen evaluation reproduced all non-timing metrics. No new dependency or migration.

- **Partial repairs.** A correct first edit can leave another error on the same row. Track exact cell repairs and fully restored rows separately. Check missing labels independently of spelling mistakes.
- **Selection bias.** Very high precision can hide whole categories with no recommendations. Require class support, coverage and a precision lower bound. The tree suggested six wrong answers even within this narrow domain. Keep human approval and decline unsupported uploads.
- **Explanation integrity.** Identical proposed labels may have different runner-up evidence. Include the evidence in grouping and regenerate the proposal during approval. Preserve reversal when the demo archive is absent. Avoid passing user data to offline experiments.
- **Alert workload.** The adjusted forest missed the predeclared improvement threshold. Keep contextual IQR and show observed reference counts. A rare legitimate peak can trigger an alert even when every input is correct. Equal review budgets expose that cost.

**Local verification.** 218 backend tests including PostgreSQL integration and 63 frontend tests passed. Strict TypeScript, production build, dependency checks, Compose and Alembic checks passed at `0009_repairs`. Automated browser review at 1280 and 390 pixels covered the dashboard and demo. Approving #3 changed 24 invalid to 1 accepted and 23 invalid. Reversing restored 24 invalid. Live order analysis showed 50 reference observations for record #10. Checksums across 12 historical tables matched outside the new demonstration workspace. The reviewer confirmed the ML suggestions and benchmark dashboard. A subsequent read-only check found two imports matching the public sample fingerprint. In each, R2 approved DERMASON for #3 using `bean-trees-v1`. R3 reversed R2 and restored the R1 fields and all 24 invalid outcomes.

**Final review.** Verified both archive hashes, the six feature names, partition separation by vector and silhouette group, the generated fixture and equality of the dashboard snapshot with the offline result. Recalculated precision, coverage, Wilson bounds, alert counts, F1 and precision at the fixed review budget from stored counts. The 281-test result applies to unchanged implementation files. No model refit or test-set tuning.

**Phase 4 visualization backlog.** Pair precision and coverage with the number of suggestions and abstentions. Show discoveries at the same review budget alongside alert counts on untouched data. Keep live and offline populations visually distinct. Retain readable tables on narrow screens and label unverified natural alerts separately from known synthetic false positives.

## Version 2 · Phase 2 · Reviewed repairs

**Integrated verification.** 206 backend tests including PostgreSQL and 61 frontend tests passed. Strict TypeScript, the production build, source synchronization, offline dependency checks and Alembic consistency passed. The 200-row boundary test approved a full page, refused a 201-row request and rejected the old token on the next page. A separate UI check covers exhausted history. No new runtime dependencies.

**Decision.** Use [contract evidence](design.md#explainable-repairs-and-reversal) and abstain when multiple spellings fit or financial values are unknown. The [demo](runbook.md#review-and-reverse-repairs) has 129 suggestions and three manual cases. This is fixture coverage, not a recommendation accuracy estimate. Source values and historical exports remain available for the lifetime of the workspace.

**Lessons from reconciliation.** Two rows repaired separately can both appear eligible for acceptance. In one approval, the second can duplicate the first. Preview and approval now share an ordinal-ordered map of accepted keys. A second hazard is that the index retains historical acceptances after reversal. Selecting only effective versions prevents a retired anchor from attracting new duplicates. An active external reference blocks reversal even if the original change looks harmless. Tests cover both cases, a repeated request after reversal, simultaneous approvals and rollback at publication.

**Measured locally.** One timed run of `test_measured_order_group` used the in-process API test client and committed transactions in an isolated PostgreSQL schema. For 133 synthetic rows, retrieving recommendations and selecting 120 took 24.3 ms. Preview took 39.5 ms, approval 61.3 ms, reversal preview 39.2 ms and reversal approval 81.0 ms. These observations support the small synchronous workflow. They give no production latency guarantee.

**Preservation.** Before 0009, verified the private archive listing and streamed the entire SQL output without executing it. Immediately after migration, counts and checksums across all 12 non-session tables matched on pre-existing columns, including 39 imports, 13,842 versions and seven receipts. The upgrade test reads a pre-monitoring corrected export after migration. Automatic cleanup remains disabled.

**Automated browser review.** At 1280 px, imported the template and CSV, previewed the duplicate and conflict without committing them, and approved 120 category changes. At 390 px, inspected the batch and reversed it. Reload confirmed R3 restored the original totals. After separate approvals of #12 and #13, R4 reversal was refused because #13 was dependent.

**Independent acceptance.** The user verified the suggestions, duplicate and conflict previews, 120-row approval and reversal. In this run #13 was accepted in R4 and #12 became its duplicate in R5. Reversal of R4 was blocked. Both orders are correct because admission revision takes precedence over record number. Within one batch, the lower ordinal wins.

**Final review.** A spacing-only proposal for an integer such as ` -100.000 ` still failed integer validation. Check the stripped value for a zero-only fractional part first, preserving the sign and applying the full contract. Regression cases cover padded integers, significant leading zeros, nonzero fractions, range limits and decimal precision.

The focused rerun passed 24 cases, including both dependency directions, transaction rollback, concurrent submissions, workspace expiry, retention and upgrade from an earlier corrected import. This adds two cases to the previous 267-test baseline. The earlier frontend build and timing results remain applicable.

## Version 2 · Phase 1 · Data observability

**Acceptance fix · mandatory keys.** A manually selected key and an Orders v1 key both reject blank IDs, but their standalone Required flags can differ. Comparing those flags directly blocked valid comparisons. Monitoring now normalizes mandatory key fields after remapping columns, without editing the frozen schema or processing digest. The editor explains what happens when a key is removed. A membership-only change is reported under Identity. Non-key Required changes still block quality comparisons. Re-export older portable baselines from the dataset if their digest used an implicitly required key.

**Decision.** Use [immutable import membership and source comparisons](design.md#version-2-monitoring) to monitor recurring deliveries. A versioned template is copied into the existing schema review. Every run still validates one import. A correction updates its current outcome without rewriting the source trend. Joining the first approval receipt to job statistics avoids a second snapshot writer and extra recovery state. Comparing two source distributions costs a bounded scan on demand.

**Issues resolved.** A rename mixed with a new field used to lose its suggestion. A single close spelling now yields advice only. Catalog requests check the displayed workspace so another tab replacing its cookie cannot silently save rules in a different session. The first full backend run caught an independent-upload pagination regression. Restored transaction time and the UUID tie-break there. Only linked uploads use insertion time under the workspace lock. All 28 focused import and monitoring cases then passed with the original tie assertion.

**Data and UX.** Made a private local archive and checked its contents listing. Rehearsed an upgrade with a corrected revision. After migration 0008 all nine historical import-table checksums matched across 30 imports and 13,160 record versions. Alembic found no drift. Automated browser checks covered rule import, dataset creation, reuse, missing-value warnings, comparison, field profiles, incompatible headers, refresh and service restart. Checked desktop at 1280 px and mobile layout at 390 px. The [five-file sequence](runbook.md#monitor-recurring-orders) was exercised through PostgreSQL integration tests. Browser verification used files 1, 4 and 3, leaving 3 in preview. Independent recurring-orders acceptance confirmed template reuse, grouping, #5 versus #2 deterioration, #6 versus #5 recovery, distribution warnings, field profiles and the matching-contract acceptance trend of 100%, 100%, 60%, 100%.

**Local timings.** Alternated four independent and four linked 1,000-row CSV imports with three fields in an isolated PostgreSQL schema. Local TestClient medians in ms, excluding network and worker queue wait, are below. Processing includes rule save, start, direct worker execution and status read. Five history reads over four linked imports took 12.58 ms median. Five two-import comparisons took 49.23 ms median. Small samples, different cache states and scheduling noise preclude a speedup claim.

| Upload mode | Upload | Processing |
|---|---:|---:|
| Independent | 37.63 | 282.71 |
| Linked | 30.85 | 253.18 |

**Final review.** A drop from 90 rows to 63 missed the inclusive 30% threshold because 0.7 × 90 rounded down in binary floating point. Integer comparisons and exact ratios now cover volume, rates and category distance. Tests include exact thresholds and near misses. Portable uploads reject impossible outcomes and missing counts. A download test verifies the explicit R1 counter allowlist excludes raw records and later revisions. Template preview requests validate the name and version together. Profiles distinguish exactly 512 from a capped count above 512.

**Final verification.** All 185 backend and 56 frontend cases passed (241 total), including PostgreSQL integration, concurrent retry, retention, cross-workspace and revision checks. Strict TypeScript, production build, source mirror, offline dependency checks and Compose validation passed. No new service, dependency or automatic deletion process was added.

**Interview takeaway.** A processing digest identifies the exact frozen configuration. A comparison digest answers whether the validation and identity rules mean the same thing. The regression tests compare manual and template configurations, exercise reordered composite keys and verify that different ranges, non-key Required flags and business keys still prevent statistical comparisons.

A percentage-point difference measures an absolute change in rate. A relative change divides that difference by the earlier rate and is undefined at zero. Separating source quality from repair outcomes and comparing equivalent rules are prerequisites for interpreting either.

**Version 2 Phase 4 UX backlog.** Compact and group related warnings. Distinguish deterioration, recovery and neutral shifts when supported by the evidence. Improve visual hierarchy and trend charts, explain incompatible contracts more clearly and use singular or plural category labels as appropriate.

## Milestones 11–12 · Local release preparation

[Operations](operations.md) · [Stage measurements](performance.md) · [Alert review](evaluation.md#phase-4-review-burden) · [Rehearsal](runbook.md#explore-advisory-analysis)

**Retention.** Deleting child rows directly would hit the immutable-source and publication triggers. Migration 0007 keeps the guards and scopes the operator exception by expired workspace. One import is the atomic unit. The workspace lock and fresh job check prevent reclaiming live work. Disposable tests covered rollback, repeat execution, grace periods, contention, stale publications, corrections, findings and reports. The development database received a read-only plan only.

**Performance.** The 100,000-row synthetic test took 25.34 seconds with one simulated lease loss. Publication dominated. An insert variant showed no advantage, so the existing worker stayed intact. Revision-one reads skip redundant later-version checks. UTF-8 CSV output avoids a second full text copy. Verified exports still require a bounded buffer. Supported limits are unchanged.

**Product.** Quality rates divide current completed reconciliation counts by records, avoiding an average of percentages. Drafts contribute only to the import inventory. Scoring coverage accompanies advisory counts. Workflow links move keyboard focus, and evidence separates group limits from forest attribution. Rounded boundaries have an unrounded disclosure. The fixed-budget review found real review costs even for deliberately legitimate synthetic orders.

**Verification.** A fresh private Windows install resolved both locks after downloading missing packages. The migration rehearsal preserved a corrected revision's export byte for byte. Alembic reported no drift. The integrated run passed 167 backend cases initially and all 48 frontend cases, strict TypeScript and production build. One order-dependent test assumed two imports in the same PostgreSQL transaction would sort by submission time. Their timestamps tie. The stronger assertion now checks both IDs, revisions and flag counts. All six analysis tests passed on the focused rerun, bringing coverage to 168 backend and 48 frontend cases. No production code changed after the run.

Automated browser rehearsal covered 1,680, 1,366 and 390 pixel layouts, keyboard schema review, navigation, synthetic CSV processing, two advisory flags, correction of #1, fresh analysis and an accepted CSV download. Revision 2 had 101 accepted, one duplicate, one conflict and zero invalid. Approval followed review of the engineering report. The browser results above come from automated checks. Public deployment remains a separate decision.

**Preservation and resources.** Counts and sorted row checksums matched across all nine import-related tables for the 27 pre-existing imports, including 12,947 versions. No disposable schemas remained. The final snapshot showed 3.34 GiB free RAM, 162.58 GiB free disk, system CPU at 17% and PostgreSQL at 125.6 MiB and 0.09% CPU. These are post-test observations. Peak benchmark process memory is reported separately.

## Milestones 9–10 · Advisory analysis and browser integration

[Analysis design](design.md#advisory-analysis) · [Evaluation and attribution](evaluation.md) · [Browser example](runbook.md#explore-advisory-analysis)

**Why separate analysis?** A validation error breaks an agreed rule. A statistical flag identifies an unusual accepted row. Grouping both under invalid records would bias the reference population, change exports and obscure the reason for a decision. The dashboard sums mutually exclusive outcomes only across current reconciled revisions. Primary flags are shown separately, and unscored imports have no flag count.

**Model choice.** Contextual IQR led mean validation F1 and became the primary review method. On held-out bike injections its precision was 0.3182, so a long queue can contain many background observations. Isolation Forest caught more mixed weather cases while missing the quiet-hour injections. This illustrates the value of comparing at the same review budget and checking failure modes before choosing a model.

**Failure handling.** An expired worker could otherwise overwrite a new fit. A revision check alone also cannot distinguish retries on the same data. Generation, attempt and lease checks fence stale publications. Tests forced connection failures, expired leases, a late write after correction and a repeated retry. Deterministic exports remained available. Full-revision refits keep one reference population across worker checkpoints.

**Usability fixes.** A disabled details link suggested an unavailable feature. Details now appear in navigation when viewing an import. Missing and out-of-scope imports share the same guidance back to history. Following a conflict reference previously cleared the filter and page. Return navigation restores both. Grouping draft and scored rows would distort rates, so history filters leave the workspace totals unchanged.

**Verification.** 158 backend and 46 frontend tests passed, along with strict TypeScript, frontend production build and dependency checks. The additive 0006_analysis migration reached head without drift. Seven matching pre/post checksums covered 25 imports, 26 chunks, 24 jobs, 16 configurations, 12,740 versions, 51 finding rows and four correction receipts.

The automated browser walkthrough used the synthetic CSV and the order_id key. The first pass had 100 accepted, one duplicate, one conflict and one invalid record. Contextual IQR flagged #10 and #22. Isolation Forest also flagged #71. Compared #103 with #2 and returned to the filtered conflict. Approved #1 as D2000 and confirmed two primary flags over 101 accepted rows on revision 2. The browser emitted the accepted CSV download event. Reload retained the report. Checked desktop and a 390 × 844 viewport, keyboard submission, table focus, mobile navigation and search. The wide table scrolled inside its region. These checks were automated. The browser download event confirmed initiation. The walkthrough did not independently compare downloaded bytes.

**Acceptance.** The project owner reviewed the engineering report, anomaly results, desktop dashboard and mobile interface and approved both milestones for publication. The independent review covered the displayed results and interface. The end-to-end workflow evidence above comes from automation.

**Phase 4 considerations.** Review dashboard hierarchy and typography at narrow widths, improve analytical visualizations and clarify anomaly explanations. Evaluate false positives using reviewed examples of legitimate peaks and shifts in demand. See the Phase 4 review above for outcomes.

**Limits.** No calibrated probabilities, causal attribution, general proof of feature suitability or full accessibility certification. Only the top 50 examples per method are retained. One worker shares time between analysis and ingestion. The 4 MiB and 10,000-row limits remain unchanged.

## Milestones 7–8 · Corrections and JSON ingestion

See the [revision model](design.md#corrections-and-selective-reprocessing), [paired examples](runbook.md#try-json-and-corrections) and [API workflow](runbook.md#programmatic-json-example).

**Selective reprocessing.** The [PostgreSQL comparison](../backend/tests/test_corrections.py) edited three of 1,000 rows. #253 became a duplicate of #1, #252 changed keys and became accepted, and #254 changed from invalid to a conflict with #250. Only three distinct rows underwent validation. Each preview and approval evaluated both old and new values, giving 12 one-row evaluations. Accepted references were checked. Zero dependent rows required reclassification. Storage grew from 1,000 to 1,003 versions.

Three preview and approval pairs took 0.1412 s through the test client with database writes. A full in-memory pass took 0.0086 s using the same validator and canonicalization with a separate ordered map, without HTTP or database writes. All 1,000 outcomes and reference pairs matched, as did the profile and invalid count. This measures work avoided and correctness. The different timing boundaries preclude a speedup claim.

**Failure checks.** Two independent transactions racing with the same approval key got one receipt. Different proposals against the same revision produced one success and one stale response. Forcing the final job update to fail rolled back the approval, version and findings together. Retrying succeeded. Lost acknowledgements replay the original receipt. Revalidating the whole edited row catches cross-column effects while protected accepted rows keep earlier links stable.

**JSON evidence.** [Adapter tests](../backend/tests/test_json_input.py) covered numeric spelling, duplicate names, omitted properties, nulls, limits, isolation and retry. A 255-row batch resumed after 250 committed rows with a cross-group decimal match. Equivalent CSV and JSON produced matching initial counts and reconciliation rows at both revisions, apart from source types. After the same edit, summaries matched and all four CSV exports were byte-identical. Type labels preserve JSON provenance. A live client retried one upload and one approval and retrieved revision 1 invalid and revision 2 accepted with ID `001` intact.

**Verification.** The integrated suite passed 152 backend and 41 frontend tests, strict TypeScript, production build and dependency checks. The automated browser walkthrough discarded a preview and approved three changes. After reload revision 4 showed five accepted, two duplicates, zero conflicts and zero invalid records or findings. The original null remained visible. Milestones 7 and 8 were approved after review of the engineering report and automated evidence. No separate manual browser run was reported for this phase.

**Preservation.** Rehearsed `0004_reconciliation` → `0005_revisions` in isolation. Six before/after checksums matched across 23 imports, 24 chunks, 22 completed jobs, 12,728 versions including references, 48 finding rows and 14 configurations. After restart, source hashes, every original field, configuration digests and accepted targets checked out. Both live examples retained their approvals. Alembic reported no drift.

**Integration fixes.** Strict typing exposed missing edit and refresh properties in the results view. Passing them through restored the revision refresh path. After restart Windows reserved TCP ports 55363–55462. Docker could no longer bind 55432 even with no listener. Changed the project loopback port to 45432 in Compose, the launcher and isolation guards. Reused the same image and named volume. All 41 focused session, correction and JSON cases passed on the new binding, excluding the prior timing experiment. Check both listeners and Windows exclusions before diagnosing a database failure.

**Limits.** One approved row per request, at most 100 per import. Discarded proposals are transient. Flat JSON only, with the first object declaring all columns. The existing 4 MiB, 10,000-row limits, session lifetime and buffered exports still apply. No automatic correction, retention cleanup or production load claim.

## Milestone 6 · Recovery

**Acceptance.** Milestone 6 was approved after review of the engineering report covering 155 automated tests, 15 fault scenarios, a process restart experiment and browser verification. No separate manual test run was reported.

See the [recovery contract](design.md#recovery-contract), [interactive demo](runbook.md#reproduce-a-worker-interruption) and [fault tests](../backend/tests/test_recovery.py). PostgreSQL revision `0004_reconciliation` already had an interrupted state, an attempt counter and a timestamp. Reusing them avoided another queue, migration or dependency.

### Decisions and regression evidence

| Problem and cause | Decision and verification |
|---|---|
| A generic polling delay treated transient and permanent errors alike. | Schedule retries in PostgreSQL and fail permanent errors promptly. Simulated timeouts verified all four delays and exhaustion. Source, frozen digest and prefix faults failed closed. |
| A lost response could leave a committed group waiting for a lease. | Inspect durable progress before any further write. Injected acknowledgement loss after real commits at 250 and 1,000 completed on attempt one. A second simulated outage during inspection preserved the committed group for reclaim. |
| A late failure update lacked the workspace checks applied to progress. | Fence failure, renewal and publication. Two concurrent claimants yielded one replacement. The original could neither renew nor publish. Expiry during insertion and revocation prevented publication. |
| A legitimate slow attempt could expire between commits. | Renew at safe processing boundaries. Tests checked live renewal, wrong checkpoints and expired leases. No keepalive thread can hide a completely stalled operation. |
| A disconnected final transaction could leave progress uncertain. | Closed only the test connection after inserting the final group. PostgreSQL retained 750 versions and 200 findings. Six exports stayed blocked until attempt two completed. Earlier tests also inject constraint failures and check rollback. |

### Measured process restart

The [experiment](../backend/check_restart.py) used a fresh PostgreSQL schema, actual commits and dedicated Python children. A worker exited with code 72 after committing 250 of 1,000 logical records. After natural lease expiry a new process reclaimed the same import on attempt two. Test-only schema cleanup runs on normal exit. The regular database service stayed online.

| Local timing, one run | Uninterrupted | Interrupted and recovered |
|---|---:|---:|
| Worker claim and processing | 0.340 s | 0.112 + 0.237 = 0.349 s |
| Child wall time including startup and exit | 4.611 s | 3.855 + 4.176 = 8.031 s |
| Wait and observation between children | — | 15.039 s |
| Total excluding upload, schema setup and export comparison | 4.611 s | 23.070 s |

The additional 18.459 s included lease detection and a second process startup. The measured processing difference was 9 ms. This single narrow workload cannot establish a latency guarantee. A worker that is already running can avoid startup time.

Both runs yielded 400 accepted, 150 duplicates, 150 conflicts and 300 invalid with 300 findings. All ordinals, original fields, empty counts, outcomes, fingerprints, references, checkpoint, outcome counters, column profiles and summary matched. The four CSVs matched byte for byte. Both JSON reports matched after checking and excluding only their respective import IDs. Separate import timestamps and attempt numbers were outside the comparison. Record 251 matched multiline record 1 with equivalent Decimal text. Record 252 conflicted with 250.

Automated browser verification of the production frontend in an isolated demo showed queued, interrupted at 250, and recovered at 1,000. Recovery history, export gating, restored links and changed amount were checked. Component tests cover the shorter recovering state and terminal failures. Final checks passed with 116 backend and 39 frontend tests, TypeScript, Vite build, dependency checks and Alembic consistency. The original 23 imports, 22 completed jobs, 48 finding rows and checksum across 12,728 versions were preserved.

### Interview notes

- **Idempotency** means repeating the same submission or confirmation leaves one import or job. **Atomicity** means a group and its checkpoint commit together or roll back together.
- A **lease** grants temporary ownership. **Fencing** rejects stale writes using the current attempt and checkpoint even if an earlier worker returns.
- **At-least-once execution** permits repeated computation. **Exactly-once persisted effects** here means one version per logical record and one accounting update per committed group. An exhausted job can remain incomplete.
- **Restart** launches another process. **Recovery** verifies durable state and resumes unfinished work. The bounded parser rereads already committed logical records without republishing them.

## Milestone 5 · Reconciliation

**Independent acceptance.** The manual browser review confirmed 12 rows, 10 validation passes (83.33%), 5 accepted, 3 duplicates, 2 conflicts, 2 invalid and 2 findings. All three fields were required. Only `order_id` formed the business key. The review also confirmed Decimal equivalence for `700.0` and `700.00`, duplicate references and highlighted differences in conflict comparisons.

See the [design](design.md#reconciliation) and [manual demo](runbook.md#reproduce-the-reconciliation-demo). New CSV imports have exact matching within one import. The 4 MiB, 10,000-record, 64-column and 250-row group limits are unchanged.

### Decisions and defects

- **False matches and restart safety.** Concatenation makes (ab, c) indistinguishable from (a, bc). A set of digests can also misclassify collisions, loses state after restart and cannot explain a decision. Typed tuples and JSON field boundaries prevent ambiguity. PostgreSQL narrows prior candidates by SHA-256, then the worker checks exact tuples and retains the earliest accepted version. Constant-hash tests within and across groups protect this behavior. Interview lesson — a lookup index and equality serve different purposes.
- **Historical compatibility.** Nullable link fields initially changed result payloads. Omit absent links and keep regression assertions on the older processors. Storing an empty key on old definitions would also change frozen digests. Preserve absence for historical configurations and use an explicit empty array for new full-record matching. Test old jobs alongside new jobs when adding any schema field. A prior validation pass remains a pass, even where a new import would classify a duplicate.
- **Key requirements.** Checking only the required checkbox overlooked an optional Boolean selected as a mandatory key with both 0 and 1 marked missing. Validate effective requirements on save. A missing component yields MISSING_KEY once. The regression tests cover incompatible markers, key changes, stale tokens and upload replay. Treat identity as part of the data contract.
- **Partial publication.** Separate writes could advance the checkpoint without links or findings. Publish the entire group under the existing ownership and expiry guards. A 550-row test interrupted at 250, rejected a stale attempt and injected a database failure on findings in group two. Only 250 versions remained and duplicate, conflict and invalid counters were zero. Replay produced 100 findings. Four CSVs were byte-identical to uninterrupted processing and both JSON reports matched after excluding only import ID. Keep this failure injection when changing transaction boundaries.
- **Interpreting metrics.** Validation and acceptance measure different questions. Ten demo rows passed the rules, five entered the accepted dataset. Using the validation pass count as a training set size could double-count repeated observations. Retain raw rows and explain exclusions before any later analysis.

### Verification

Migration from `0003_validation` to `0004_reconciliation` preserved 17 imports, 16 completed jobs and 12,656 historic versions. The ordered checksum of original fields and outcomes stayed unchanged through the two demonstration imports. Alembic found no drift. A composite foreign key and checks rejected invalid, duplicate, conflict, self and wrong-revision targets.

103 backend and 33 frontend tests passed (136 total, previous baseline 121). This included relationships from 251 to 1, 251 to 250 and 10,000 to 1 in separate fixtures. TypeScript, source mirror checks, Vite build, offline Python lock and dependency checks and the npm dependency tree passed. The [fixtures](../backend/tests/test_reconciliation.py) include Unicode, multiline text, composite keys, repeated conflicts, missing components and multiple failures.

Live desktop runs in accepted / duplicate / conflict / invalid order gave 5 / 3 / 2 / 2 with the order ID key and 7 / 3 / 0 / 2 without a key. Inspected differences, direct navigation, invalid findings, history after reload and both historical result formats. A 390 × 844 browser viewport showed the conflict comparison and invalid row without page overflow. Four downloaded CSVs, the findings report and both reconciliation reports agreed with source rows, references and expected outcomes. CSV protection prefixed the negative amount with an apostrophe. JSON retained the original. A spacing fix in the download note was followed by another frontend test and build pass.

### Local measurements

With the project database running, execute the optional [harness](../backend/check_reconciliation.py) from the repository root.

```powershell
python -B -c "import dev; dev.run(dev.PYTHON, '-m', 'check_reconciliation', cwd=dev.BACKEND, env=dev.backend_env())"
```

One trial per case on local PostgreSQL 18, using a fresh migrated schema inside a rolled-back transaction. The client and worker shared a Python process. Each row had a String ID key, name and positive Decimal rule. Mostly unique repeats row 1 at the end. Duplicate-heavy and conflict-heavy use ten accepted keys then repeats or changed amounts. Mixed has equal quarters of all four outcomes. All 12 expected count vectors matched.

| Rows | Shape | Setup s | Worker s | Python CPU s | Growth bytes | Candidate SELECTs |
|---:|---|---:|---:|---:|---:|---:|
| 100 | Mostly unique | 0.139 | 0.068 | 0.062 | 188416 | 0 |
| 100 | Duplicates | 0.141 | 0.051 | 0.031 | 188416 | 0 |
| 100 | Conflicts | 0.128 | 0.065 | 0.031 | 188416 | 0 |
| 100 | Mixed | 0.120 | 0.069 | 0.047 | 212992 | 0 |
| 1000 | Mostly unique | 0.135 | 0.370 | 0.281 | 581632 | 3 |
| 1000 | Duplicates | 0.076 | 0.213 | 0.109 | 491520 | 3 |
| 1000 | Conflicts | 0.078 | 0.249 | 0.219 | 507904 | 3 |
| 1000 | Mixed | 0.091 | 0.250 | 0.203 | 630784 | 3 |
| 10000 | Mostly unique | 0.103 | 2.644 | 1.938 | 4349952 | 39 |
| 10000 | Duplicates | 0.130 | 2.952 | 2.031 | 3284992 | 39 |
| 10000 | Conflicts | 0.124 | 2.889 | 2.125 | 3358720 | 39 |
| 10000 | Mixed | 0.141 | 3.279 | 2.500 | 4284416 | 39 |

Setup includes upload, configuration and start. Worker wall time covers claim and processing, excluding browser and polling. CPU excludes PostgreSQL. Growth measures schema table sizes including indexes and TOAST through processing, excluding WAL. An external Windows working-set sample across the harness measured 110.4 MiB initially and 128.4 MiB peak. A separate post-run database container sample was 77.2 MiB and 5.77% CPU. These are local observations with narrow rows and transaction savepoints. They cannot predict production latency or peak concurrent memory.

After ANALYZE on the 10,000-row mostly unique case, a selective single-hash probe used `ix_accepted_match` (0.021 ms, four buffer hits). The planner may choose differently for a batch. At 40 groups only 39 candidate queries were needed. The first group starts empty. Factoring in the existing limits, streaming protects memory even if an unusually broad lookup increases database work.

## Milestone 4 · Schema and validation

[Demo and API runbook](runbook.md#reproduce-the-validation-demo) · [Validation contract and bounds](design.md#validation-contract) · [Expected results and failure injection](../backend/tests/test_schema_api.py)

### Decisions, defects and interview lessons

| Problem and consequence | Decision and trade-off | Evidence and prevention |
|---|---|---|
| The old worker required one global settings object. Replacing it for every draft would reinterpret earlier jobs. | Preserve structural mode. Bind a new job to a saved configuration digest and separately check processor compatibility. | A real older import reopened with structural results. Legacy tests recreate original settings. Keep both contracts in regression tests. |
| Concurrent tabs could overwrite a reviewed schema or queue different rules. | Compare the expected digest while holding the workspace lock, then freeze in the job transaction. This serializes short writes within a workspace. | Competing updates returned 200 and 409. Repeated starts returned 202 for one job. Test stale writes and direct database mutations. |
| A column array shared the invalid total's name. A key collision could hide one metric and overcount bad rows. | Separate the scalar invalid count, per-column affected sets and per-rule counts. Count each affected column only once per record. | Assert 2 + 8 = 10, 11 findings and the entire column vector against hand-written expectations. Keep different units separate. |
| Storing repeated explanations per field could produce millions of inserts and duplicate sensitive values. | Store one bounded array per invalid version and resolve rule IDs from the frozen configuration. This needs a stable dictionary and a membership index. | The wide workload retained all 640,000 IDs and found the last row. A separate regression checks 192 simultaneous failures on one record. Review the 200-key bound when adding rules. |
| A partial transaction could advance progress past lost findings. | Insert outcomes and arrays, merge counts and advance the checkpoint together. Replay from logical boundaries instead of resuming at physical newlines. | A forced insert failure left zero rows, no profile and checkpoint zero. Two interruptions and stale publishes reproduced the reference result. Keep failure injection isolated. |
| Comparing only the entered bounds missed empty precision domains. Checking each comparison independently missed strict cycles. | Check possible decimal coefficients at each allowed scale and compute reachability among up to eight ordering rules. Reject strict cycles while allowing equality cycles. A general constraint solver would add complexity. | Tests include decimal gaps, one-sided number and date limits, reversed duplicates and three-column cycles. Recheck representable values whenever a type changes. |
| The first CSV expectation treated a negative quantity as unescaped. A generic size error also described a schema as a CSV. | Keep spreadsheet protection and compare decoded JSON separately. Distinguish oversized schema requests from file uploads. | Downloaded CSVs protected negative and formula prefixes while JSON retained originals. A 131,073-byte schema returns 413 with a schema-specific error. |

### Verification before interruption

The migration from 0002_csv preserved the existing workspace count, nine imports, nine jobs, 12,504 record versions and the checked aggregate fingerprint. A fresh isolated PostgreSQL 18 database migrated cleanly. Concurrent configuration writes and starts were tested with real requests. The frontend passed 24 tests. The following local single runs were recorded before the interruption.

| Rows × fields | Input bytes | Upload through queue, s | Queue to observed completion, s | Database growth, bytes | Findings |
|---|---:|---:|---:|---:|---:|
| 100 × 8 | 4,833 | 0.077 | 0.904 | 32,768 | 0 |
| 1,000 × 8 | 48,033 | 0.135 | 0.499 | 360,448 | 0 |
| 10,000 × 8 | 480,033 | 0.156 | 1.888 | 2,539,520 | 0 |
| 10,000 × 64 | 1,280,502 | 0.244 | 4.810 | 28,540,928 | 640,000 |

The first three files used date ordering and sum checks. The wide case supplied text to 64 integer columns. The last filtered result was ordinal 10,000. JSON export plus local client parsing took 0.716 s. API and worker shared one logical CPU with one Polars thread. The two Python processes peaked at 108.6 and 133.6 MiB working set with cumulative CPU times of 6.09 and 2.97 seconds. The isolated database had a 0.5 CPU quota, 256 MiB memory and 16 connections. Its post-run sample was 78.84 MiB and 0.07% CPU. Database growth reflects allocation. Worker polling can dominate short runs. These observations give no production throughput guarantee.

### Verification after resuming

- Restored the existing volume and checked `0003_validation` before launching. Reopened the saved synthetic draft at a 390 × 844 browser viewport. Confirmed it, inspected affected rows and checked filtering and pagination. The desktop view showed the two valid IDs. Compared both actual CSV downloads and the JSON report against the source and independent expectations. Verified the clean fixture (2/2), orders (100/100), history after reload and the historical structural view. No physical phone test.
- Final regression after tightening configuration checks and error feedback passed **89 Pytest + 24 Vitest = 113** (baseline 46 + 17). TypeScript, source parity for 21 frontend inputs, production build, Alembic drift, offline uv lock and installed dependency checks and npm dependency tree passed. The final server-only edits affect configuration acceptance and feedback. The workload table was retained without another stress run.
- The 602-row test uses multiline values, rolls back a failed findings insert, interrupts after 250 and 500 and rejects each stale attempt. Attempt three matches every ordinal, original field, outcome, summary, CSV byte and report after excluding the intentionally different import ID. It has 301 findings.
- After reloading, the dashboard returned 200 and both health endpoints passed. All 12 jobs completed with 12,616 record versions. The three validation jobs had 104 valid and eight invalid records combined. A local idle sample measured 336.9 MiB summed working set for the launcher, app and Vite processes and about 0.05% CPU across the machine's logical processors. PostgreSQL used 74.2 MiB and 0.04% CPU. Free disk was 160.62 GiB and available RAM was 1.32 GiB. This is a shared-machine snapshot. Avoid large parallel downloads or stress runs when free memory is low.

Remaining limits include bounded CSV input, one active worker, buffered downloads, no cleanup of expired data, no proof of all combinations of business constraints and no production load or device matrix. Reconciliation and corrections are future work.

### Milestone 4 acceptance review · rule preservation

Manual testing found 10 findings instead of 11 after setting a Decimal minimum of 1 and switching to Integer. Inspection of the frozen synthetic configurations confirmed that the minimum was absent. The editor rebuilt the field with only shared settings. The engine correctly applied the saved schema. Record 2 already failed customer and date checks, so the pass percentage could not reveal this loss.

The [editor regression test](../frontend/tests/Validation.test.tsx) checks that the minimum survives the type change, appears in the review and travels in the saved configuration before confirmation. The [API tests](../backend/tests/test_schema_api.py) compare the demo with and without the minimum through worker processing and check the complete configuration against hand-written expectations.

- Reproduced the empty minimum in a failing UI test before changing the handler. Carry compatible numeric bounds as exact text to avoid rounding large integers. Show active rules while collapsed, identify incompatible settings, keep broken comparisons editable and block saving until repaired. The review opens at the heading so the user sees the rules before confirmation.
- Direct requests also exposed impossible comparisons across disjoint bounds and a required 1/0 Boolean with both values marked missing. Reject these at save time without changing historical replay. Reuse the authorized workspace and loaded definition within each request to avoid repeated database reads.
- Live checks with identical source data reproduced 10 findings without the minimum and 11 with it. The browser type-change workflow produced 11 too. All three runs had 2 valid, 8 invalid and 20% pass. Record 2 had two, three and three findings respectively. Verified per-record expectations, original fields, both CSVs, the JSON report, filtering, pagination, history and the review layout on desktop and a 390 × 844 viewport.
- The 113-test baseline grew to 121 passing tests (91 backend, 30 frontend). Regression coverage includes the full edit/save/confirm sequence, exact large bounds, fractional limits, cross-rule repair, incompatible lists and dates, empty Integer intervals, the control import and direct API rejection. TypeScript, production build, dependency and schema checks passed. The worker's record-processing path did not change, so the earlier workload measurements still apply.

**Interview lesson.** Compare the saved input contract, the engine's output and the displayed result separately. Test transitions between form states as well as final values. Track failure counts independently of affected-record counts.

## Milestone 3 · Local CSV ingestion and recovery

The first public checkpoint is [bc68518](https://github.com/Shakir-j/data-quality-recovery-platform/commit/bc68518781c4b1495ed2740ec416cedd9296cf01). See the [workflow, API and reproduction commands](runbook.md).

### 2026-12-18 · Final engineering review

The approved CSV work includes ingestion and recovery in `bd03a7e`, the interface in `fbffb38` and the corrections below. Earlier measurements describe the initial implementation.

| Severity and symptom | Cause, impact and correction | Regression check and interview lesson |
|---|---|---|
| High · A stale browser tab could target a replacement session | Tabs share cookies. History, upload and end-session requests had no way to assert which workspace was on screen. The browser now sends the displayed ID with these requests. A mismatch returns 412 without clearing the new cookie. A changed ID on refresh hides the prior view. | Two successive sessions reproduced an unexpected 200 on history. Check all three operations, an empty replacement history and a still-valid session. Keep cookie authentication independent of the optional precondition. An ID can restrict access but cannot grant it. |
| High · Expiry during publication left five outcomes | A row lock blocks concurrent revocation, but the clock can advance after the lock. The checkpoint update now also requires a live workspace. Losing that condition rolls back the entire group. | Inject expiry just after the insert in an isolated transaction. Require zero versions, checkpoint and counts. Recheck time-based conditions at the write that publishes progress. |
| Medium · Reusing a saved key with malformed changed bytes gave 422 instead of 409 | Parsing ran before checking the receipt. A retry depended on current parser rules. Check the authorized fingerprint first, parse a miss outside the transaction and check again under the workspace lock. | A parser stub fails if an identical retry reaches it. Retain the malformed conflict, quota and concurrent submission checks. Idempotency protects the effect even when a response is lost. |
| Low · Upload saturation looked like storage failure | A full two-slot semaphore shared a generic 503 error. Give it a retryable `UPLOAD_BUSY` response and preserve the selected file and submission key. | Exhaust the test semaphore, verify no draft, release a slot and retry. Exercise the message in React. Backpressure needs an actionable response. |
| Low · Short names wrapped and the table trapped vertical scrolling | Fixed table width and a 520 px height cap fought the existing pagination. Size columns to their contents with bounded wrapping and allow horizontal scrolling. Reuse the workspace timestamp format in history. | Check the sample on desktop and mobile, compare grid and document scroll dimensions and retain the date test. Test layout in a browser because a simulated DOM cannot measure it reliably. |

#### Verification evidence

- 46 Pytest and 17 Vitest cases passed, along with strict TypeScript, the production build, 17 frontend source comparisons, Alembic drift, the Python lock and dependency checks and the npm tree. Python 3.14.5 and Node 24.13.0 were used. The expiry, receipt, stale-tab and capacity tests each exposed failures before their fixes. No schema or dependency changes.
- Followed the [sample workflow](../README.md) from an empty browser workspace. Eight preview rows, eight columns, first ID `000001`, 100 processed and zero mismatches. Page two began at `000021`. History persisted on reload. All five pages matched in the API regression. No browser warnings or errors were observed. Desktop and 390 × 844 checks showed a single vertical scroll area and no document-wide horizontal overflow. The browser used the running development server and refreshed frontend. The revised Python code ran in separate test processes. A final live HTTP run rejected three stale operations, returned 201 and 200 for two simultaneous submissions, returned 409 for changed bytes and passed export and session closure.
- Parsed the actual 8,854-byte browser download and compared its header and every ordered field with the 7,235-byte source. Quoting all cells and writing CRLF reproduced every output byte. No formula guards were needed for this file. A separate five-row fixture preserved UTF-8, embedded commas, doubled quotes, a multiline value and an empty string. Both short and long rows remained visible in results and were excluded from export. Only the formula-like cell gained an apostrophe. Broken quoting failed with 422. The source chunks matched the original bytes.
- Disposable PostgreSQL 18.7 on loopback used the cached image and a new anonymous volume held across container replacement. Applied Alembic from empty, repeated the upgrade and checked for drift. Restarted the API with a queued job and started a fresh worker. The same session and export survived both a database restart and replacement on that volume. During the gap liveness returned 200 and readiness 503. Temporary services were stopped. No existing volume or job was used for interruption testing.
- Paused a worker for 19 seconds after committing 250 of 10,000 multiline records. Export returned 409. The 15-second lease expired, the API reported interruption and a second worker completed attempt two in 3.09 seconds from launch to observed completion. The first worker returned safely. Verified 10,000 distinct ordinals from 1 to 10,000 and exact parsed export equality. This exercises process suspension locally. It does not establish an automatic wake-up guarantee on hosted infrastructure.
- API and worker shared one logical CPU with single-thread numerical settings. The two process measurements were 96 MiB peak working set with 2.22 CPU seconds and 99.5 MiB with 2.98 CPU seconds. The probe did not label each process by role. These peaks are individual, and CPU times cover different lifetimes. PostgreSQL was limited to 0.5 CPU, 256 MiB, 32 MiB shared buffers and 16 connections. A single sample showed 26.74 MiB and 0.33% CPU. Three database connections included the probe. Each application engine allows three connections without overflow. Budget up to six for one API and one worker plus migration and administration headroom.
- Database size went from 8,402,623 to 10,589,887 bytes for 388,903 source bytes, about 2.09 MiB of growth including indexes and stored outcomes. Row shape, allocation and repeated data affect the ratio. No hard memory limit was imposed on Windows Python. No production capacity or ML performance claim follows from these runs.

#### Approval and runtime synchronization

After approval, the full 63-test suite, strict TypeScript, production build and migration checks passed again. All eight existing jobs were complete before the application restart. The API, worker and Vite restarted with the same running database container. A new synthetic workspace exercised the normal browser proxy, workspace preconditions and receipt replay. The worker processed three records and counted one width mismatch on the first attempt. The export preserved a quoted comma and multiline value, protected a formula and excluded the mismatched record. The test session was closed. Its four records remain in local storage under the current retention policy.

#### Early deployment checkpoint · options only

- Keep the reproducible local version as the zero-cost fallback. For a small demonstration, evaluate one same-origin web service serving the built React assets and FastAPI with a supervised worker while awake. Keep source chunks and progress in external PostgreSQL. Run Alembic once before serving. Require TLS, production origin and cookie checks, bounded pools, restart recovery and explicit storage limits. Replace local-only links and verify build and startup on Linux before release.
- [Render Free](https://render.com/docs/free) offers 750 hours per workspace per month. Idle web services sleep after 15 minutes and may take about a minute to wake. Files are ephemeral, no free dedicated background worker is listed, and free PostgreSQL expires after 30 days. [Free compute](https://render.com/docs/compute-plans) is 0.1 CPU and 512 MB. High external database traffic can trigger suspension. Test co-location, signup without a card, provider rules, network latency, cold-start timeouts and worker lease timing before relying on this option.
- [Neon Free](https://neon.com/pricing) lists card-free signup, 1 GB storage per project and monthly allowances of 100 CU-hours and 5 GB egress per project. [PostgreSQL 18 is supported](https://neon.com/docs/postgresql/postgres-version-support). [Idle compute suspends after five minutes](https://neon.com/docs/introduction/scale-to-zero). One-second queue polling prevents inactivity while running. Continuous 0.25 CU for 30 days would consume 180 CU-hours. Evaluate waking on work, scanning outstanding jobs on startup and stopping idle polling, including background dashboard requests. Expiry currently revokes access without freeing storage. Plan retention and abuse limits before public use. Defer or cap ML pending measurements.
- [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview) restricts outbound ports to 80, 443 and 8080. Standard Psycopg traffic on 5432 would need another supported route. No account, billing, provider runtime or public deployment was tested. Unattended processing during host sleep remains unproven.

**Milestone 10 backlog.** Explain unavailable navigation items and how to reach results from history. Review mobile history dates, wide-table discoverability, keyboard paging and summary metrics once their definitions are stable. Keep the navy and teal interface.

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

- The pre-review run passed 41 Pytest cases and 13 Vitest cases, strict TypeScript, production build, Python lock and dependency checks, npm dependency tree, all 17 frontend input comparisons and Alembic drift checking. Integration schemas rolled back with zero remaining. Repeated startup succeeded against PostgreSQL 18.7.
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

The [Windows runbook](runbook.md) covers startup, shutdown, checks and restart after sleep. Milestone 2 was approved after local verification.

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
| PostgreSQL | Official postgres:18 ran 18.7. The original loopback binding was superseded by 127.0.0.1:45432 in Phase 2. Named volume mounted at /var/lib/postgresql with data in 18/docker. Repeated upgrade succeeded and Alembic found no drift. |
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
