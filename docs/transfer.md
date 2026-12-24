# Version 2 · Can we recover missing labels and prioritize alerts?

**Decision.** Offer Extra Trees suggestions only for the [public demonstration](runbook.md#review-a-missing-variety). Keep live anomaly scoring unchanged. The [offline benchmark snapshot](../frontend/src/benchmark.json) contains aggregate results from `transfer-v1`. These are simulated workloads. Neither public source has verified labels for naturally occurring errors.

## Reference populations

Both public datasets came from the UCI Machine Learning Repository on 2026-12-23 UTC under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [loader](../backend/experiments/sources.py) checks SHA-256 before opening a specific archive member. No private data enters the experiments.

| Population and transformation | Train / validation / held out | Purpose and limits |
|---|---|---|
| M. Köklü and İ. A. Özkan (2020), [Dry Bean](https://archive.ics.uci.edu/dataset/602/dry+bean+dataset), [DOI](https://doi.org/10.24432/C50S4B). Read 13,611 grains. Keep first occurrence per six-measurement vector, removing 68 repeats. | 8,595 / 2,473 / 2,475 | Mask the seven-class variety or corrupt values. For anomaly tests only, known variety supplies context for area, perimeter and both axes. One source cannot establish transfer to other growers or cameras. |
| L. Candanedo (2017), [Appliances Energy Prediction](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction), [DOI](https://doi.org/10.24432/C5VC8G). Check 19,735 ten-minute readings. Use Appliances, T1 and RH_1. Derive six-hour band and weekend status from date. | 11,706 / 3,888 / 3,853 | Time transfer in one house. Season and usage can change without an error. |
| Synthetic parcels, 6,000 rows over 120 days. Units drive weight and duration. Service gives context. Duration drifts, bulk probability jumps from .18 to .42 on day 90 and express is rare. | 3,600 / 1,150 / 1,150 | Known clean controls include 2.4× duration peaks every 53 rows and missing mass every 47. This is a simulation. |

Split before damage. With seed 9317, assign entire five-pixel major/minor axis cells to 60/20/20 partitions. This keeps exact duplicates and similar silhouettes together within a cell. Nearby grains can cross bin edges and there are no verified entity IDs. Split time series by ordered day at 60% and 80%, excluding a boundary day before each later partition. No future imputation, target-based features or cross-partition donors. Validation selects settings. The final test was reserved, then replayed to check reproducibility without retuning.

## What rules can fix

The [production-rule benchmark](../backend/experiments/baseline.py) shuffles each partition (9318 validation, 9319 test), assigns one scenario per row and checks the first suggestion after validation. The original public values supply the exact answers for these controlled changes. There are 225 rows per scenario on test.

| Scenario | Damaged cells detected / damaged | Exactly restored / offered |
|---|---:|---:|
| Clean | 0/0 | 0/0 |
| Outer spaces | 225/225 | 225/225 |
| Lowercase | 225/225 | 225/225 |
| Insert X | 225/225 | 156/156 |
| Delete character | 225/225 | 103/103 |
| Adjacent swap | 225/225 | 159/159 |
| Substitute X | 225/225 | 165/165 |
| Missing | 225/225 | 0/0 |
| Unsupported ?? | 225/225 | 0/0 |
| Different valid variety | 0/225 | 0/0 |
| Lowercase and padded area | 450/450 | 225/225 |

Zero offers leave precision undefined. On the held-out split, the rule engine detected 2,025/2,250 damaged rows and 2,250/2,475 damaged cells. All 1,258 proposals were exact (0 incorrect, 50.83% damaged-cell coverage). No harmful changes on 225 clean controls. The engine abstained on 992 dirty rows. Only 1,033 rows were fully restored, leaving 1,217 unresolved because a single suggestion cannot fix two cells. A different allowed variety passes the rules. Four synthetic checks also yielded zero proposals, including ambiguous Austan between Austin and Auston, a rare valid category, unsupported numeric notation and a clean value.

## Recovering a missing variety

In a **separate** task, hide one label on every grain. Do not add these counts to the mixed-error results. The prior uses training frequencies. Conditional frequencies use training deciles of area and major/minor axis ratio with at least 30 examples per cell. Extra Trees can split on the six available measures (area, perimeter, both axes, extent and solidity), learning interactions without imposing a linear boundary. The bins use less information. No label, identifier, downstream outcome or user approval is a predictor.

Use 80 trees, depth at most 18, minimum leaf 3, one worker, seed 9317. Require 30 training observations per class, finite in-range values, a .15 minimum lead over the runner-up and rule acceptance. Range checks alone cannot detect all unfamiliar combinations. Compare cutoffs .50, .70, .85, .90, .95, .98 and .99. Choose highest qualifying coverage on validation or retain the best Wilson lower bound for diagnosis only.

**Gate fixed before testing.** Require on both splits at least 100 offers, 20% coverage, a two-sided 95% Wilson precision lower bound of at least .98, plus 10 offers and .95 precision per predicted category. Require five percentage points more coverage with no precision loss against each simpler model passing those gates. None of the simpler methods qualified. Wilson bounds approximate sampling uncertainty and do not account for tuning, within-group dependence or domain shift.

| Validation tree cutoff | Correct / offered | Coverage | Precision lower bound |
|---|---:|---:|---:|
| 0.5 | 2106/2287 | 92.48% | 0.90907 |
| 0.7 | 1762/1807 | 73.07% | 0.96684 |
| 0.85 | 1267/1280 | 51.76% | 0.9827 |
| 0.9 | 1017/1024 | 41.41% | 0.98596 |
| 0.95 | 606/607 | 24.55% | 0.99073 |
| 0.98 | 5/5 | 0.20% | 0.56551 |
| 0.99 | 0/0 | 0.00% | — |

| Held-out method | Correct / offers | Precision | Coverage | Wrong | Abstained | Unresolved |
|---|---:|---:|---:|---:|---:|---:|
| Rules without an equality reference | 0/0 | — | 0% | 0 | 2,475 | 2,475 |
| Frequency (.50) | 0/0 | — | 0% | 0 | 2,475 | 2,475 |
| Conditional (.99) | 759/761 | 99.74% | 30.75% | 2 | 1,714 | 1,716 |
| Extra Trees (.85) | 1,520/1,526 | 99.61% | 61.66% | 6 | 949 | 955 |

Precision is exact matches per offer. Coverage is offers per hidden label. Unresolved counts abstentions plus wrong proposals assuming a reviewer rejects all errors. Ranking uses model scores with seeded tie breaks, independently of the application's record order. Both conditional and tree rankings found 100 correct in their first 100 offers (seeded ties). Across the full queues the tree produced 761 more correct proposals and four more mistakes in total. These differences compare counts. The methods can suggest repairs for different records. There is no evidence of time saved.

| Variety | True count | Bins correct / proposed | Trees correct / proposed |
|---|---:|---:|---:|
| SEKER | 457 | 323/324 | 357/358 |
| BARBUNYA | 249 | 26/26 | 76/76 |
| BOMBAY | 106 | 0/0 | 106/106 |
| CALI | 302 | 0/0 | 101/101 |
| HOROZ | 409 | 109/109 | 329/329 |
| SIRA | 376 | 0/0 | 163/166 |
| DERMASON | 576 | 301/302 | 388/390 |

Conditional frequencies skipped three categories despite 647/648 correct on validation. The tree passed all gates with a test lower bound of .99145. Before abstention the majority choice got just 575/2,474 in-range rows right. Unscaled multiclass Brier scores (mean summed squared error against one-hot labels, lower is better) were .83961 for prior, .19821 for bins (2,333 supported), .12539 for trees (2,474 supported). Different support limits comparisons. On validation, tree Brier was .17225 and the .8–1 bin averaged .9229 against 1,439/1,458 observed correct. Scores are rankings. The interface shows evidence and the alternative, without assigning a probability of correctness.

## How many alerts help?

The [original benchmark](evaluation.md) used chronological splits, context only for grouped IQR and a review budget equal to the number injected. Some scenarios directly changed the expected relationship with hour or channel. A raw forest cannot see that relationship. Reusing those test rows to select another model would bias the comparison.

Here each validation and test copy receives three disjoint changes, each affecting floor(1% of rows) selected among complete observations. Multiply area, appliance use or duration by four, replace the second measure with a different same-unit reading from another row, or switch context. Seeds 9327–29 and 9337–39 follow table order by domain. Training remains unchanged. Plausible switches can be statistically invisible. An injection is a known edit, even if a similar event could be legitimate.

Global IQR and raw Isolation Forest see measurements only. Contextual IQR and the residual forest share training group quartiles, falling back to global values for sparse groups (under 20 usable values) or negligible spread. IQR scores use the largest distance beyond a quartile in IQR units. Residuals subtract the quartile midpoint and divide by IQR before applying the same forest preprocessing. Skip constant and unsupported features. Forests use training median imputation, robust scaling, inverse hyperbolic sine and 80 trees with at most 256 samples each (seed 275).

Choose strict cutoffs by mean validation F1 across domains, breaking ties toward larger cutoffs. Grids were 1.5/2/3 for IQR and .55/.60/.65 for forests. Selected global 1.5, contextual 2 and both forests .60. Precision uses injected hits per alert, recall uses hits per injection, F1 is their harmonic mean and AP is average precision across score thresholds. Higher scores rank first. Precision at K uses the top floor(2%) with seeded tie order independent of labels, even below cutoff. Public background alerts measure workload only.

| Held-out method | Hits/alerts | P | R | F1 | AP | Hits/K (P@K) | Spike / pair / context hits | Untouched alerts | Fit + score ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| beans · iqr | 25/149 | 0.168 | 0.347 | 0.226 | 0.201 | 11/49 (0.224) | 24 / 1 / 0 | 125/2475 | 5.68 |
| beans · context | 51/70 | 0.729 | 0.708 | 0.718 | 0.796 | 46/49 (0.939) | 24 / 9 / 18 | 19/2475 | 26.51 |
| beans · forest | 12/186 | 0.065 | 0.167 | 0.093 | 0.071 | 1/49 (0.020) | 6 / 5 / 1 | 181/2475 | 604.83 |
| beans · residual | 33/110 | 0.300 | 0.458 | 0.363 | 0.387 | 16/49 (0.327) | 5 / 8 / 20 | 81/2475 | 606.58 |
| energy · iqr | 86/1797 | 0.048 | 0.754 | 0.090 | 0.097 | 7/77 (0.091) | 36 / 29 / 21 | 1767/3853 | 5.64 |
| energy · context | 69/1236 | 0.056 | 0.605 | 0.102 | 0.134 | 17/77 (0.221) | 31 / 22 / 16 | 1209/3853 | 38.95 |
| energy · forest | 54/1275 | 0.042 | 0.474 | 0.078 | 0.062 | 8/77 (0.104) | 23 / 15 / 16 | 1265/3853 | 660.18 |
| energy · residual | 60/1227 | 0.049 | 0.526 | 0.089 | 0.091 | 11/77 (0.143) | 29 / 16 / 15 | 1210/3853 | 719.79 |
| parcels · iqr | 23/507 | 0.045 | 0.697 | 0.085 | 0.178 | 6/23 (0.261) | 11 / 6 / 6 | 499/1150 | 2.33 |
| parcels · context | 26/62 | 0.419 | 0.788 | 0.547 | 0.719 | 20/23 (0.870) | 11 / 6 / 9 | 38/1150 | 14.03 |
| parcels · forest | 14/93 | 0.151 | 0.424 | 0.222 | 0.125 | 5/23 (0.217) | 7 / 6 / 1 | 81/1150 | 925.24 |
| parcels · residual | 25/77 | 0.325 | 0.758 | 0.455 | 0.510 | 13/23 (0.565) | 11 / 5 / 9 | 54/1150 | 713.17 |

Each scenario has 24 bean, 38 energy or 11 parcel changes. See the [snapshot](../frontend/src/benchmark.json) for top-K hits per scenario, validation grids and old cutoff comparisons. Each scenario array gives injected count, threshold hits and top-K hits.

**Decision rule.** Against the strongest validation reference (contextual IQR), require at least .02 gain in both macro F1 and macro P@K, no domain losing over .02 F1 and no more than .005 increase in clean parcel false-positive rate on both splits. Residual forest failed validation (.330/.317 versus .483/.565) and test (.302/.345 versus .456/.676). A single extreme deviation can be obvious within a tight group while random splits isolate other unusual combinations. Context helps both approaches but cannot compensate for all changes over time.

- On clean parcels the adjusted forest flagged 54/1,150 including 20/22 legitimate peaks. Contextual IQR flagged 38/1,150 including 22/22 peaks. At the existing contextual cutoff of 3, that drops to 19/1,150 including 18 peaks but loses four injection hits.
- Energy contextual alerts rose from 371/3,888 on untouched validation to 1,209/3,853 on untouched test. At cutoff 3 the test count was 233. This is compatible with drift. There is no verified natural error rate.
- Retain the existing application cutoffs 3/3/.60. Live analysis fits the current accepted revision, whereas these experiments use earlier frozen references. No threshold automatically modifies data.

## Reproduce on Windows

After [local setup](runbook.md#reproduce-in-a-fresh-location), use PowerShell in the repository root. Run only the demo command for the optional local example. Use fresh output names on repeats. The cache reuses verified archives, with no downloads by the API or routine CI.

```powershell
$deps = Join-Path $env:LOCALAPPDATA 'Shakir\DataQualityPlatform'
$py = Join-Path $deps 'python\Scripts\python.exe'
$cache = Join-Path $deps 'bench-v2'
Push-Location backend
& $py -B -m experiments.run --cache $cache --output (Join-Path $cache 'check.json')
& $py -B -m experiments.demo --cache $cache --output (Join-Path $cache 'samples')
Pop-Location
```

The [demo CSV](../data/samples/bean-demo.csv) takes the first 24 rows of a seeded validation permutation without filtering by prediction. It renames six fields and blanks variety. The 24 rows demonstrate the workflow. Their outcomes are separate from the 2,475 held-out cases used to report precision. Use its [template](../data/samples/bean-rules.json) and the unchanged CSV. Archive retrieval dates in JSON use cached file timestamps. Compare metrics separately from local timestamps and timings.

**Local run.** Python 3.14.5, NumPy 2.5.5, scikit-learn 1.10.0, one CPU worker. Cached end-to-end evaluation took 13.154 s and peaked at 20.41 MiB of traced allocations. Mixed rules took 351.41 ms on test including scenario generation. Fitting the three categorical approaches took 1,083.47 ms together and computing held-out scores took 89.18 ms before review checks. Anomaly timings cover both copies. Warm demo initialization took .448 s separately. Tracing misses some native allocations and is not process memory. These single runs do not establish throughput or laptop-wide memory requirements.
