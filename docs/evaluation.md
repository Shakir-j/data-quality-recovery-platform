# Advisory analysis evaluation

## Reproduce

Run from the repository root after the [local setup](../README.md#reproduce-in-a-fresh-location). The [script](../backend/evaluate_analysis.py) reuses the private Python environment and caches a checksum-verified archive outside Git. No GPU or web service is needed for scoring.

```powershell
$py = Join-Path $env:LOCALAPPDATA 'Shakir\DataQualityPlatform\python\Scripts\python.exe'
& $py -B backend/evaluate_analysis.py --sample
& $py -B backend/evaluate_analysis.py --held-out
```

Use `--synthetic-only` for offline orders. The first command writes a separate 1,200-row sample to `%LOCALAPPDATA%\Shakir\DataQualityPlatform\uci-hour-demo.csv`. Confirm record_id and hour as String, rentals as Integer and the three weather measures as Decimal. Use record_id as key. This sample contains natural observations only.

**Attribution.** H. Fanaee-T (2013), [Bike Sharing](https://doi.org/10.24432/C5W894), [UCI Machine Learning Repository](https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The downloaded hour.csv has 17,379 observations from 2011–12. The demo selects and renames columns, prefixes hour labels and adds a key. Evaluation changes selected observations in memory. We verify total rentals equal casual plus registered, then exclude the two summands, redundant apparent temperature and record indices. The four measures are rentals, temperature, humidity and wind speed. Hour supplies context. Weather uses the supplied normalized units.

## Design

The first 60% trains, the next 20% selects thresholds, and the last 20% is held out. Hourly timestamps are chronological and unique. Synthetic orders follow generation order with a large order every 83 positions. They model retail and bulk sales with correlated units, amount and weight. Seed 275 generates the reference series. Seeds 276 and 277 inject disjoint changes within validation and held-out copies respectively. The original training prefix stays fixed. No test row supplies fitted statistics, imputation or model parameters.

Each injection type affects 1% rounded down. Orders include amount errors, bulk-sized orders in retail with consistent units, price and weight, and unusually heavy low-unit parcels. Bike scenarios use count spikes, daytime demand during quiet night hours and high demand in windy, humid conditions. These are stress scenarios. Real-world frequencies and causes are unknown. The contextual scenarios deliberately favor methods with access to hour or channel. The forest only sees measures.

For each method we chose the threshold with the highest mean validation F1 across the two datasets. Global and contextual IQR tested 1.5, 2 and 3 times the spread beyond Q1/Q3. Forest tested 0.55, 0.60 and 0.65 on negative score_samples. The selected thresholds were 3, 3 and 0.60 with mean validation F1 of 0.3191, 0.6281 and 0.3699. Contextual IQR is the default with global fallback. Forest remains a comparison for unusual combinations. No LOF search was needed for this bounded comparison.

## Held-out injection results

Precision, recall and F1 use the frozen strict thresholds. AP is average precision. P@K ranks equal review budgets for each dataset, breaking ties by original order. K equals injected count for evaluation only. Background is the fraction of untouched rows flagged in the injected copy. Those rows act as negatives for the injection task. A natural bike alert may be legitimate.

| Data / method | Precision | Recall | F1 | AP | P@K | Background | Seconds | MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Orders · global | .8333 | .2083 | .3333 | .3605 | .3333 | .13% | .0011 | .26 |
| Orders · contextual | .8261 | .7917 | .8085 | .8805 | .8333 | .52% | .0048 | .29 |
| Orders · forest | .5185 | .5833 | .5490 | .3315 | .5000 | 1.68% | 1.2705 | 9.24 |
| Bikes · global | .1690 | .2353 | .1967 | .2792 | .2255 | 3.50% | .0019 | 1.51 |
| Bikes · contextual | .3182 | .8235 | .4590 | .8212 | .7549 | 5.33% | .0420 | 1.54 |
| Bikes · forest | .3361 | .4020 | .3661 | .3171 | .3725 | 2.40% | .4756 | 1.14 |

Orders used 2,400/800/800 with K=24. Bikes used 10,427/3,476/3,476 with K=102. Timing covers fitting and scoring both held-out copies with tracemalloc enabled. Peak traced allocations exclude some native memory. First calls can include initialization. These are single local runs.

**Untouched controls.** On original held-out orders, global/contextual/forest flagged 1/4/13 of 800. On unlabelled original bike data they flagged 120/188/82 of 3,476. These counts cannot establish fraud or natural error rates. Time drift and legitimate peaks can produce alerts. Context caught every injected quiet-hour case but only 47.1% of mixed weather cases. Forest caught 97.1% of mixed cases and none of the quiet-hour cases. Keep the two views separate. Exploratory in-app fitting uses the submitted accepted population itself, so these held-out metrics do not describe expected precision on a new upload.

**False-positive evaluation for Phase 4.** Review a sample of both flagged and unflagged observations across time periods and groups. Record confirmed problems, legitimate unusual values and unresolved cases separately. Report review burden at a fixed budget and avoid treating unreviewed observations as verified negatives.
