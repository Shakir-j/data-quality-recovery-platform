# Local setup, examples and API

[Project overview](../README.md) · [Operations and retention](operations.md) · [Benchmark](performance.md)

## Start and stop on Windows

Start Docker Desktop with the local Linux engine. Open PowerShell in the repository root. The launcher requires Python 3.12 or later and uses the project's private Python 3.14 environment and Node 24 dependencies. For a new installation, [prepare the dependencies first](#reproduce-in-a-fresh-location).

```powershell
python dev.py start
```

Keep this terminal open. Startup waits for the database, upgrades the schema to the current Alembic revision and launches FastAPI, one worker and Vite. Use **[http://127.0.0.1:5173/](http://127.0.0.1:5173/)** exactly. The application checks that browser origin for changes.

- [Backend liveness](http://127.0.0.1:8000/api/v1/health/live) should return `{"status":"live"}`.
- [Database readiness](http://127.0.0.1:8000/api/v1/health/ready) should return `{"status":"ready"}`.
- [API documentation](http://127.0.0.1:8000/docs) and [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) describe the routes. Use the dashboard for session changes. The docs origin is different and the UI needs the custom request header.

To stop the application and its database, run in a second PowerShell at the repository root.

```powershell
python dev.py stop
```

The named volume is retained. Ctrl+C in the foreground runner stops the web servers and worker, leaving the database running. After a reboot, start Docker Desktop and run the start command again. After sleep, try Refresh first. If the servers are still running but unresponsive, run stop followed by start. Never remove the volume to fix a connection issue. If a port is occupied by another application, leave it alone.

### Upgrading an existing workspace

Stop the old launcher before upgrading. Keep the named database volume and its matching private `db.env`. The current launcher publishes PostgreSQL only on `127.0.0.1:45432` and runs migrations through [0009_repairs](../backend/migrations/versions/0009_repairs.py) before starting the API and worker. Compose may recreate the database container to apply the port change. The monitoring migration adds three empty tables. Upgrading never runs cleanup. For populated databases, back up the volume before migration and verify readiness afterward.

On a fresh machine, follow the [setup steps](#reproduce-in-a-fresh-location). The launcher generates its own database password for a new volume. No credentials or private files from another installation are required.

## Review the workspace

1. Open **Operations**. Check API, database and worker separately. A stale or unavailable worker signal calls for a launcher check. Keep the original job and inspect its progress before retrying. The API can still serve results while processing is delayed. Mean and p95 appear only after five and twenty timed completions respectively.
2. For a short [orders rehearsal](#monitor-recurring-orders), use only files 2, 4 and 5 in a new dataset. Importing JSON into the template library only makes rules available. On the first CSV, save inferred defaults to see the confirmation guard. Return to editing without confirming, copy **Orders · v1**, then save again. Verify the key and amount minimum before processing each file. Check **Incoming quality** for 100% → 60% → 100% acceptance and 80% validation pass on the middle delivery. Inspect the grouped warnings and field profiles.
3. In [repairs](#review-and-reverse-repairs), enter **133** in **Record number** and use **Find across pages**. Select the match, then **Reset filters**. Expect one selected in the 120-row group. **Show selected** checks scope across pages. Method, column, issue and state filters operate within the displayed page or lookup. Review the entire preview before approval. Leaving the import or reloading loses unsaved selections.
4. Follow the [variety demonstration](#review-a-missing-variety) for a single ML suggestion. Open **Benchmarks** separately. Change datasets and measures, then check the exact table values. These experiments never read live imports.

## Explore advisory analysis

1. Open **New import**, choose CSV or JSON and **Load synthetic example** for the selected format. Upload and preview 103 orders. Keep the suggested types. Under **Choose business key columns** select only `order_id`. Save, review and confirm. Expect 100 accepted, one duplicate, one conflict and one invalid record.
2. Open **Anomaly analysis** and choose **Run analysis**. Contextual IQR flags #10 (amount 4800.00) and #22 (weight 96.50). Expand a record to inspect its comparison range. Switch to Isolation Forest to see an additional #71 in the original revision. Flags are advisory. They do not change validation, matching, corrections or downloads.
3. Inspect record 1 under **Records & corrections**. Replace the blank order_id with `D2000`, preview and approve. The new revision has 101 accepted and no invalid records. Run analysis again to use this population. **Accepted CSV** contains the current accepted rows. **Reconciliation JSON** includes all outcomes and references.

Analysis needs a completed reconciliation import, 40 accepted records and a sufficiently varied numeric measure. Only the current revision contributes to dashboard totals. The dashboard counts flags from each scored import's primary method once. The same row can appear in several method views. Each view shows up to 50 highest-scoring flags. Review [feature selection and recovery](design.md#advisory-analysis) and [measured results and UCI attribution](evaluation.md).

## Try a CSV import

1. Open the dashboard. Select **New import** and drop or choose [orders-100.csv](../data/samples/orders-100.csv). The synthetic data includes quoted commas, quotes, blank values, padded IDs and a multiline note.
2. Choose **Upload & preview**. Expect eight preview rows, 100 logical data records and eight columns. The first ID is `000001`. Reload or open the draft from history to verify it is already saved.
3. Keep the suggestions, choose **Save & review schema** and check the column types. **Edit schema** returns to the draft. Choose **Confirm & start processing** to freeze the settings. Expect 100 accepted records and zero findings. Small jobs may finish before the first poll.
4. Page through the results and choose **Accepted CSV**. All cells are quoted. Formula-like prefixes get an apostrophe, including in headers. Raw values stay unchanged in storage. Import identifier columns as text to avoid spreadsheet conversion.
5. Reload to confirm history persists. A separate private browser session should see its own empty workspace. Ending a session revokes access. Data remains stored until an operator runs [retention](operations.md#retention).

## Reproduce the reconciliation demo

A **required field** must contain a value. A **business key** determines which rows describe the same entity. Every key component is mandatory. In this demo all three fields are required, but only `order_id` identifies an order. A changed customer or amount under that ID creates a conflict.

1. Choose **New import**, select [reconciliation-demo.csv](../data/samples/reconciliation-demo.csv) and choose **Upload & preview**. Set all three columns to required. Keep **order_id** and **customer** as String and **amount** as Decimal. Under **Rules for amount**, set **Minimum** to `0` and enable **Exclusive minimum**.
2. Select **Choose business key columns** and select only **order_id**. Multiple selected columns form one composite key. A missing component fails validation. Save, review the identity policy and confirm processing.
3. Expect 12 rows and two findings. Ten rows pass validation (83.33%). Five are accepted (41.67%), three duplicates (25%), two conflicts (16.67%) and two invalid (16.67%). Percentages are rounded independently.
4. Filter the records and inspect the references. Accepted rows are 1, 2, 6, 8 and 10. Duplicates point from 3 to 1, 7 to 2 and 11 to 10. The original strings `700.0` and `700.00` compare equally. Conflicts change amount on 4 versus 1 and customer on 9 versus 6. Follow the link to the accepted record. Invalid row 5 has a negative amount and row 12 lacks a customer. Row 5 cannot block row 8.
5. Open **Results & export** to revisit completed imports. Compare the four CSV files with the filters. **Reconciliation JSON** includes every original row and direct references. **Findings JSON** covers invalid records. Use JSON to recover original strings when CSV formula protection adds an apostrophe.
6. Upload a fresh copy with the same validation rules and leave full-record matching selected. Expect 7 accepted (58.33%), 3 duplicates, 0 conflicts and 2 invalid. Rows 4 and 9 now qualify for acceptance. The prior import does not participate.

[Focused test fixtures](../backend/tests/test_reconciliation.py) cover composite boundaries, missing components, multiple issues, forced hash collisions and matches across processing groups.

## Review and reverse repairs

Use a fresh import for this exercise. All files are synthetic.

1. Open **Rule templates → Import template JSON**. Choose [repair-rules.json](../data/samples/repair-rules.json) once per workspace.
2. In **New import**, choose [repair-orders.csv](../data/samples/repair-orders.csv) and **Upload & preview**. Under **Use a rule template**, select **Order repairs · v1**, then **Apply rules to draft**. Keep the rules as supplied. Only `order_id` is a business key. Check the city vocabulary, positive decimal, year-first date and region equality. Save, review and confirm processing.
3. R1 has 133 rows, one accepted and 132 invalid with 132 findings. **Repairs → Review repair suggestions** shows 129 suggestions and three manual cases. #9 has two competing cities, #10 lacks an amount and #11 has an ambiguous separator. Check #4–8 for case, spaces, decimal precision, date and trusted equality. No rows start selected.
4. Expand the spelling group starting at #2. Select only #2 and #3. Preview a duplicate and a conflict against #1. Discard the preview and deselect both. Editing a replacement requires a new preview. Dismissing a suggestion skips it locally. Use **Records & corrections** for manual edits.
5. **Select group (120)** for `chennai` → `Chennai`, preview and approve. R2 has 121 accepted, 12 invalid and 12 findings. Expand R2 in **Correction history**, preview reversal and confirm. Reload. R3 restores the R1 totals and both receipts remain visible.
6. Approve #12 alone (spelling group starting at #2). Then approve #13 alone (date group starting at #7). R5 has two accepted, one duplicate, 130 invalid and 130 findings. Previewing reversal of R4 must be blocked because #13 references #12. If you approved #13 first, #12 references #13 instead. Either way, reverse R5 first to release the reference.

Alternatively, approving all 129 suggestions together on a fresh import gives 127 accepted, two duplicates, one conflict and three invalid with three findings. #13 matches #12 within the same approval. Whole-group reversal can safely remove both together.

## Review a missing variety

For the optional public demo, prepare the [verified Dry Bean cache](transfer.md#reproduce-on-windows) once before starting the development API. If already running without the cache, wait for active work to finish, run `python dev.py stop` and then `python dev.py start`. Ordinary repairs and **Benchmark evidence** work without the archive.

1. Under **Rule templates**, use **Import template JSON** with [bean-rules.json](../data/samples/bean-rules.json) once per workspace. Reuse **Dry Bean · v1** afterwards.
2. Choose **New import**, CSV and [bean-demo.csv](../data/samples/bean-demo.csv). Use **Upload & preview**, **Use a rule template**, **Dry Bean · v1**, **Apply rules to draft**, **Save & review schema**, then **Confirm & start processing**. All 24 rows lack a required variety.
3. Open **Repairs** and **Review repair suggestions**. Expect 12 suggestions and 12 manual cases. If no ML suggestions appear, check the cache and use the original file and exact rules. Avoid spreadsheet resaves.
4. Find record **3** using **Find across pages**, select only #3 and check DERMASON with SIRA as the alternative. For this demonstration, use **Preview selected (1)** and approve. R2 has 1 accepted and 23 invalid records. Use **Preview reversal** for R2 and **Confirm reversal**. R3 has 24 invalid records again.
5. Open **Benchmarks** and change **Benchmark dataset**. The displayed populations come from offline experiments and do not change when you approve a repair.

## Try JSON and corrections

1. Select **New import → JSON**. Upload [corrections-demo.json](../data/samples/corrections-demo.json) or paste its contents. The [CSV equivalent](../data/samples/corrections-demo.csv) uses a blank customer for JSON null. Set all fields required, `order_id` and `customer` to String, `amount` to Decimal with exclusive minimum 0, and only `order_id` as the key. Save, review and confirm.
2. Inspect row 5, choose **Correct record**, select customer, enter `C` and preview. **Discard** leaves revision 1 intact. Repeat and approve. Preview and approve each remaining edit in the table.

| Revision | Action | Accepted | Duplicates | Conflicts | Invalid | Findings |
|---|---|---:|---:|---:|---:|---:|
| 1 | Import | 3 | 1 | 1 | 2 | 2 |
| 2 | #5 customer → `C` | 4 | 1 | 1 | 1 | 1 |
| 3 | #1 amount → `10.0` matches #2 | 4 | 2 | 1 | 0 | 0 |
| 4 | #4 order_id → `0005` | 5 | 2 | 0 | 0 | 0 |

Reload and check **Correction history** and **Uploaded values** on #5. Its original customer is still null. Both duplicates point to #2. Only invalid or conflicting rows with a reliable field mapping can change. An approval can leave a row invalid. Accepted rows and duplicates stay protected. Each import allows 100 approvals including batches and reversals.

## Reproduce the validation demo

Upload [validation-issues.csv](../data/samples/validation-issues.csv) using **New import** and **Upload & preview**. Override the suggestions as follows. Open **Rules for** each column to set advanced options. Leave fields optional unless specified, with inclusive bounds, case-sensitive matching, no markers and no trimming unless specified.

To reproduce the type-change check, search for **quantity**. Leave the suggested Decimal selected, set **Minimum** to `1`, then change **Selected type** to Integer. Collapse the rules and check **Minimum ≥ 1**. Clear the search. The editor reports incompatible settings and requires you to repair or remove incompatible comparisons. Verify the saved rules again under **Review schema** before starting.

| Column | Type and settings |
|---|---|
| id | String, digits, required |
| customer | String, required, trim outer whitespace |
| quantity | Integer, minimum 1 |
| price | Decimal, minimum 0, precision 6, scale 2 |
| start, end | Date, YYYY-MM-DD |
| status | String, allowed values `Open` and `Closed` on separate lines |
| subtotal, tax, total | Decimal |
| notes | String |

Use **Add comparison** twice in this order. Set target **end** to **≥** operand **start**, then target **total** to **Equals sum of** operands **subtotal** and **tax**. Save, review, confirm and start. To change frozen settings, upload a fresh copy.

Expect **10 records, 2 accepted, 8 invalid, 11 findings, 20% pass**. The first field is an identifier. Record numbers count logical data rows after the header, including the multiline first row.

For a control run, upload a fresh copy with the same settings except for a blank quantity minimum. Expect 10 findings and two on record 2. Its other errors keep the pass rate at 20%. Existing frozen imports retain the rules originally confirmed.

| Record | Expected evidence |
|---|---|
| 1, 10 | Accepted. Padded IDs, quoted multiline text and exact 0.10 + 0.20 = 0.30 survive. |
| 2 | REQUIRED on customer, MINIMUM on quantity and INVALID_DATE on start (February 30). |
| 3, 4 | INVALID_INTEGER on quantity (1.5), then INVALID_DECIMAL on price (free). |
| 5 | SCALE on price (4.125) and NOT_ALLOWED on status (Pending). |
| 6 | INVALID_DATE on start (04/05/2026 is outside the selected format). |
| 7, 8 | GE fails for end before start, then SUM fails for 6.00 instead of 5.50. |
| 9 | WIDTH only. The final field is absent. |

Inspect record 2 under **Invalid only**. Filter findings by the start date format error for records 2 and 6. The column profile shows three affected start dates including the comparison. **Accepted CSV** contains IDs 0001 and 0010. **Invalid CSV** contains records 2–9 in source order, including the short row. CSV protects `-1` and `=2+2` with an apostrophe. **Findings JSON** contains eight original records with 11 rule references, unescaped field values after JSON decoding, and the summary dictionary. Treat these downloads as sensitive.

Repeat with [validation-clean.csv](../data/samples/validation-clean.csv) and the same rules. Expect 2 accepted records, 100% pass, a header-only invalid CSV and an empty report records array. The hand-written expectations in [the integration tests](../backend/tests/test_schema_api.py) also cover the orders sample.

## Recovery and retry safety

Open **Recovery & findings** for interrupted, retried or failed jobs, invalid records, conflicts and revised imports. Open **Dashboard** for all imports. Progress counts committed records. Recovery is automatic. Do not submit a second copy to retry an interrupted job.

- Each job has up to five attempts. A temporary failure can schedule a retry after 2, 4, 8 or 16 seconds. A lost worker becomes replaceable after 15 seconds without renewal. Delays depend on worker and database availability.
- **Recovering** means a later attempt is running. **Recovered** means it completed. **Failed** is terminal. Review the reason and start a new import after fixing the problem. Only complete imports expose results and exports.

### Reproduce a worker interruption

With the project database running, open another PowerShell in the repository root and run `python dev.py recovery-demo`. This uses the built frontend on a separate loopback port, a separate session cookie and a disposable PostgreSQL schema. Keep the terminal open. Use only the generated synthetic file.

1. Open [the temporary demo](http://127.0.0.1:5174/) in a fresh private window. Choose **New import** and select `%LOCALAPPDATA%\Shakir\DataQualityPlatform\recovery-demo.csv`. Upload and preview. Require all three fields. Choose String for order_id and customer, Decimal for amount with exclusive minimum 0, and order_id alone as the business key. Save, review and confirm.
2. Check **Queued** at 0 of 1,000. Press Enter in the demo terminal. A dedicated worker exits after committing 250. Wait about 15 seconds for **Interrupted** on attempt 1. Verify there are no exports. Reopen the import from **Recovery & findings**.
3. Press Enter again. Expect **Recovered** on attempt 2, 1,000 saved, 700 validation passes, 400 accepted, 150 duplicates, 150 conflicts, 300 invalid and 300 findings. Under **Duplicates only**, inspect 251 → 1. Under **Conflicts only**, inspect 252 → 250 with the amount highlighted.
4. Capture the interrupted progress, recovered summary and comparison for review. Close the demo tab and press Enter once more to release the temporary schema. The generated CSV stays in the private project folder. The normal launcher uses port 5173 and needs no manual intervention.

## Input contract and limits

- Use plain UTF-8 CSV with optional BOM, a comma separator and a unique, nonblank header. Header comparison ignores surrounding spaces and case. Use double quotes for commas and line breaks. Escape a quote by doubling it.
- Each file is limited to 4 MiB, 10,000 data records, 64 fields per record, 128 characters per column name, 4,096 per field and 32,768 per logical record including line endings. At most two uploads run concurrently per API process. The body must arrive within 30 seconds. A workspace accepts up to 20 drafts or 16 MiB of original input, whichever comes first.
- Empty files, header-only files, unsupported encodings, ambiguous quotes, binary controls and limit violations fail the upload. Blank lines and wrong-width records get their own ordinals and are quarantined with WIDTH. Review them in **Invalid only**. Historical jobs retain **Mismatches only** and exclude those records from the processed CSV. Empty strings in correctly sized rows are kept.
- Each upload saves a draft. A fresh selection creates a new submission. Retrying the same selection reuses its key. If a response is lost, check history before selecting the file again. Confirming a draft twice cannot enqueue a second job.
- On recovery the worker verifies source bytes, settings, frozen rules and the saved prefix before continuing in 250-record groups. The launcher can restart a crashed worker process up to three times. This budget is separate from job attempts.

- JSON accepts one flat UTF-8 object or a nonempty array of flat objects. The first object defines exact names and order. Later objects can omit or reorder fields. Unknown names, duplicate names after trimming and case folding, nested values and non-finite numbers fail intake. Use plain numbers up to 38 digits without exponents. Quote identifiers such as `"001"`. The same file, field and row limits apply, with 32,768 characters per raw object.
- Omitted, null and empty string values count as missing. Record detail and JSON reports distinguish their source types. CSV represents all three as blank. Boolean values become `true` or `false`. Numbers keep their spelling. Approved text replacements use the type marker `replacement` on JSON rows.

## Import API

The [interactive schema](http://127.0.0.1:8000/docs) includes existing session and health routes. All import routes require a live workspace cookie. Mutations also require the configured origin and `X-DQP-Request: 1`.

The browser supplies the displayed `workspace_id` on history, upload and session deletion. This optional precondition only narrows cookie access. A different live workspace returns 412. Reload before continuing if another tab changed the session. When both upload slots are occupied, `503 UPLOAD_BUSY` means retry the current selection. A separate two-download limit per API process returns `503 EXPORT_BUSY`. Retry the same revision after two seconds. Schema and correction requests require uncompressed JSON, with a 128 KiB limit and a 10-second body timeout.

| Under `/api/v1/imports` | Purpose |
|---|---|
| POST collection with `?filename=orders.csv` | Raw `text/csv` body and UUID `Idempotency-Key`. Returns the saved preview. After file name, type and size checks, a saved key with different bytes or filename returns 409 before CSV parsing. |
| POST `/json?filename=orders.json` | Raw `application/json` object or array, same retry rules as CSV. Defaults to `records.json`. |
| GET collection | History in descending creation order. Add `completed_only=true` for results or `recovery_only=true` for recovery and findings. Use `limit` and `offset` for pages of up to 50 items. |
| GET `/{id}` | File metadata, preview, SHA-256, job status, attempt and committed counts. |
| GET `/{id}/schema` | Draft sample, suggestions and reasons, saved config, digest and frozen flag. Frozen responses omit suggestions. |
| PUT `/{id}/schema` | JSON with `config_digest` (explicit null on first save) and `config`. Returns expanded settings and their digest. Limit 128 KiB and 10 seconds. |
| POST `/{id}/start?config_digest=…` | Freeze the reviewed digest. A repeat returns the same job (202). Historical drafts omit the digest. |
| GET `/{id}/summary` | Validation and reconciliation counts and percentages, per-column arrays and rule dictionary. |
| GET `/{id}/results` | Completed rows. Filter `outcome` by `accepted`, `duplicate`, `conflict` or `invalid`. Historical validation uses `valid` or `invalid`. Older clients retain `rejected_only=true`. |
| GET `/{id}/results/{ordinal}` | One-based record, effective fields, outcome and issues. Corrected rows include `uploaded`. Matches include the accepted reference (`original`), `related_ordinal`, `related_valid_from`, `reason` and zero-based `differences`. |
| GET `/{id}/findings` | Invalid records with issue IDs. Filter by one observed ID using e.g. `rule=c4.INVALID_DATE`. The filtered response shows just that issue. |
| GET `/{id}/export` | Use `kind` of `accepted` (default), `duplicate`, `conflict`, `invalid`, `findings` or `reconciliation`. Earlier validation supports `valid` (default), `invalid` and `findings`. Omit kind for historical structural CSV. |
| POST `/{id}/corrections/preview` | Send `{"revision":1,"ordinal":5,"changes":[{"column":1,"value":"C"}]}` for the seven-row example. Review the returned fields, issues, outcome and reference. |
| POST `/{id}/corrections/approve` | After approval, send the same proposal with its returned `preview_digest` and a fresh UUID `Idempotency-Key` header. Retry an uncertain submission unchanged with that key. Reload and preview again after a stale revision error. |
| GET `/{id}/corrections` | Receipts newest first with timestamp, count, origin and reversal links. Single edits include before and after fields. |
| GET `/{id}/repairs?revision=1&offset=0` | Next 200 unresolved rows with evidence or a reason to investigate. |
| POST `/{id}/repairs/preview` | Send current revision and `edits` with ordinal, column, token and proposed text value per record. For reversal send e.g. `{"revision":2,"reverse":2}` instead. |
| POST `/{id}/repairs/approve` | Same body plus preview_digest and a new Idempotency-Key header, as for manual approvals. Retry unchanged. |
| GET `/{id}/repairs/history/{revision}` | Changes, outcomes and match references for every member of one receipt. |
| POST `/{id}/analysis?revision=N` | Queue advisory analysis once for the current completed revision. Repeated submissions return the existing state. Only a failed run can restart, with `&retry_generation=G` matching its generation. |
| GET `/{id}/analysis?revision=N` | Poll the requested revision for status and generation. Completed runs include a report or an insufficient-data explanation. Corrections cancel unfinished older runs. |

Pin the same `revision=N` on summary, results, record detail, findings, history of corrections and exports for consistent reads across requests. Omission selects the latest revision at request time. Exports return `X-Import-Revision`. Use revision 1 for the original results.

For new drafts `config.business_key` contains zero-based column indices. Omit it or send `[]` for full-row matching, `[0]` for the first column or `[0,1]` for a composite. The summary counts `valid` as all validation passes, including duplicates and conflicts. See [reconciliation](design.md#reconciliation) for the accounting rules.

A first save for a one-column file could send `{"config_digest":null,"config":{"columns":[{"name":"quantity","kind":"integer","minimum":"1"}],"comparisons":[]}}`. Use header order and zero-based column indices in comparisons, e.g. `{"op":"ge","columns":[5,4]}` for the validation sample. See [rule semantics and limits](design.md#validation-contract).

Results and findings accept `limit` (1–50) and `offset` (from zero). A findings page counts affected records. Missing sessions return 401, blocked origins 403, inaccessible imports 404, timeouts 408, stale or frozen changes and premature results 409, oversized requests 413 and invalid schemas or filters 422. Reload before editing a stale draft. Never retry a configuration overwrite blindly.

### Programmatic JSON example

Run this Python example against the local launcher. It keeps the session cookie in memory. Review the saved configuration before starting a real import. For a retry, reuse the original filename, bytes and submission key.

```python
import http.cookiejar, json, time, urllib.request, uuid

origin = "http://127.0.0.1:5173"
client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def call(path, method="GET", body=None, key=None):
    headers = {"Origin": origin, "X-DQP-Request": "1", "Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = key
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    req = urllib.request.Request(origin + "/api/v1/" + path, data, headers, method=method)
    with client.open(req, timeout=10) as reply:
        return json.load(reply)

call("session", "POST")
key = str(uuid.uuid4())
raw = b'{"id":"001","amount":-10.00,"paid":true}'
path = "imports/" + call("imports/json?filename=single-demo.json", "POST", raw, key)["id"]
config = {"columns": [{"name":"id","kind":"string"},
                      {"name":"amount","kind":"decimal","minimum":"0"},
                      {"name":"paid","kind":"boolean","format":"true/false"}], "business_key":[0]}
saved = call(path + "/schema", "PUT", {"config_digest": None, "config": config})
call(path + "/start?config_digest=" + saved["config_digest"], "POST")
for _ in range(40):
    status = call(path)["status"]
    if status == "completed":
        print(call(path + "/export?kind=reconciliation&revision=1")["summary"]["invalid"])  # 1
        break
    if status == "failed":
        raise RuntimeError("Inspect the job error")
    time.sleep(0.5)
else:
    raise TimeoutError("Resume polling the saved import")
```

## Automated checks

```powershell
python dev.py test
```

This starts the project database if needed, runs Pytest against isolated schemas, checks TypeScript, runs Vitest and builds the private frontend. Most backend tests roll back a transaction. Process and concurrency tests use actual commits in disposable schemas. The database stays running. Use `python dev.py web` for the frontend alone, `python dev.py db` to start just PostgreSQL, `python dev.py migrate` to apply migrations to it and `python dev.py api-test` for backend tests with the database up.

With the full application running and no other work in progress, the optional integration check goes through the real Vite proxy. It creates a disposable workspace, stops and restarts only the Compose db service, checks 200/503 responses and verifies the same workspace survives. It revokes the test session, leaving its revoked row in the development database.

```powershell
python -B verify_stack.py --restart-db
```

### Reproduce the recovery measurement

With the database running, the [reconciliation restart experiment](../backend/check_restart.py) compares two 1,000-record imports in a temporary schema, including all six exports. The command waits for real lease expiry. See [measured results](engineering.md#milestone-6--recovery).

```powershell
python -B -c "import dev; dev.run(dev.PYTHON, '-B', 'check_restart.py', cwd=dev.BACKEND, env=dev.backend_env())"
```

### Earlier structural workload measurement

Run only when the normal launcher is stopped. This check uses the real project database and creates four synthetic imports in a new workspace. It revokes the session afterward. The records remain stored. Timings include a local test client and exclude browser, network and polling delays.

```powershell
python dev.py db
python dev.py migrate
python dev.py benchmark
```

The check exits a dedicated child after its first committed group. It waits for lease expiry, resumes with the same worker code and compares every ordinal, value, outcome and export byte with an uninterrupted run. Start the normal app afterward or run the stop command.

## Local isolation

- Edit this repository only. The launcher keeps dependencies, generated builds, the frontend copy and private `db.env` in a project directory under `%LOCALAPPDATA%`. Run `python -B -c "import dev; print(dev.DEPS)"` to locate it. Cloud sync can include ignored files. Keep secrets outside this repository and never paste expanded Compose configuration into logs.
- The first start creates a random local password. Keep that file with the existing volume. Restore the original private file if it is missing. The local database uses the development bootstrap role on `127.0.0.1:45432`. The `dataqualityplatform_database` volume mounts at [the PostgreSQL 18 parent directory](https://hub.docker.com/_/postgres).
- The runner checks frontend inputs once per second and copies additions and edits to the mirror. Tests and builds also compare all inputs with [check-source.mjs](../frontend/check-source.mjs). A rename, deletion, unexpected input or changed lock stops the workflow for review. Check the reported paths before refreshing a private copy. No automatic deletion. Restart for Python changes.
- Use only local Git identity settings. Keep this development configuration private and local.

## Reproduce in a fresh location

Start in the repository root on Windows with Docker Desktop running its Linux engine. Use a standard 64-bit Python 3.14 interpreter, uv, Node 24 LTS (24.13.0 or later in the 24.x series) and npm 11. The commands below are for a **new** dependency directory. Run them only for a fresh setup. Do not run npm ci in an unrelated or existing dependency folder.

```powershell
$ErrorActionPreference = 'Stop'
$deps = python -B -c "import dev; print(dev.DEPS)"
if ($LASTEXITCODE -or !$deps) { throw 'Cannot locate the private dependency directory.' }
if (Test-Path -LiteralPath $deps) { throw 'Use the existing verification steps above.' }
$web = Join-Path $deps 'frontend'
New-Item -ItemType Directory -Path $web | Out-Null
Copy-Item -LiteralPath frontend\package.json,frontend\package-lock.json -Destination $web
$previous = $env:UV_PROJECT_ENVIRONMENT
try {
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $deps 'python'
    uv --no-config --no-python-downloads sync --directory backend --locked --python 3.14 --no-build
    if ($LASTEXITCODE) { throw 'Python setup failed' }
} finally {
    $env:UV_PROJECT_ENVIRONMENT = $previous
}
npm.cmd ci --prefix $web --ignore-scripts --engine-strict --strict-peer-deps --no-audit --no-fund
if ($LASTEXITCODE) { throw 'Frontend setup failed' }
```

Use [uv locked sync](https://docs.astral.sh/uv/concepts/projects/sync/) and npm ci to consume the reviewed dependency versions. The initial setup requires network access for packages and the official `postgres:18` image. Run `python dev.py start` to provision the database, apply migrations through `0009_repairs`, synchronize frontend sources and start the services. Follow [the JSON and correction demo](#try-json-and-corrections) to check the complete workflow.

## Monitor recurring orders

Use the synthetic files in [data/samples](../data/samples/). Allow five import slots in one workspace. Open **Rule templates** and import [monitor-rules.json](../data/samples/monitor-rules.json). Under **Datasets**, create **Daily orders**. For each CSV below, choose **Add import → Choose file → Upload & preview**. Use **Use a rule template → Orders · v1 → Apply rules to draft** for files 1, 2, 4 and 5. Check that only `order_id` is the business key. **Save & review schema**, confirm, wait for completion and choose **View dataset history**.

| File | Expected evidence |
|---|---|
| [1 · Baseline](../data/samples/monitor-1-baseline.csv) | 100 accepted. No earlier match. Export this baseline to try portable comparison. |
| [2 · Healthy](../data/samples/monitor-2-healthy.csv) | 102 accepted. No warnings against 1. |
| [3 · Schema change](../data/samples/monitor-3-schema.csv) | Missing required region, possible rename to regions, added channel and three incompatible amounts. Copy is blocked. For this demonstration, review the new names manually, set amount to Decimal, keep the other fields as String, then save and confirm. Expect three invalid rows and schema-only comparison with 2. |
| [4 · Drop](../data/samples/monitor-4-drop.csv) | Explicitly select Orders v1 again. The comparable baseline is 2. Of 60 rows, 36 are accepted, 12 duplicate and 12 invalid. Pass is 80%, acceptance 60% and missing 12/180. Check volume, region mix and amount median. |
| [5 · Recovery](../data/samples/monitor-5-recovery.csv) | 100 accepted. A distribution shift back from 4 can still trigger a warning. Select 1 as baseline to confirm a return to normal. |

Change **Source trend** and expand **Field profiles**. For a portable comparison choose **Load exported baseline** and supply the file from 1. A later workspace must use the exact same dataset name and contract. To version rules, edit a compatible draft, save and review, select **Save rules as a template**, then explicitly save under the existing name. For an independent copy, expand the version in the library and duplicate it under a new name.
