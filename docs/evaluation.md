# Advisory analysis evaluation

This page preserves the original orders and bike experiments. See [Version 2 cross-domain evaluation](transfer.md) for fresh held-out comparisons, independent review budgets and masked categorical repairs. The original global bike F1 is .1967. The .2792 value in that row is average precision.

## Reproduce

Run from the repository root after the [local setup](runbook.md#reproduce-in-a-fresh-location). The [script](../backend/evaluate_analysis.py) reuses the private Python environment and caches a checksum-verified archive outside Git. No GPU or web service is needed for scoring.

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

## Phase 4 review burden

Run `& $py -B backend/review_alerts.py` with the private Python path above. The [review script](../backend/review_alerts.py) reuses the archive, training prefix, seed 276 and frozen thresholds. This diagnostic uses validation only. No held-out retuning or new human labels.

| Dataset and method | Untouched alerts | Alerts after injection | Known injections in top K |
|---|---:|---:|---:|
| Orders · global | 0 | 6 | 8 / 24 |
| Orders · contextual | 5 | 23 | 19 / 24 |
| Orders · forest | 16 | 29 | 11 / 24 |
| Bikes · global | 85 | 108 | 24 / 102 |
| Bikes · contextual | 180 | 257 | 82 / 102 |
| Bikes · forest | 170 | 203 | 26 / 102 |

Threshold counts and fixed-budget rankings answer different questions. Top K can include rows below threshold. On orders, all five contextual alerts on the unmodified series were among ten deliberately legitimate large orders. The generator preserves normal pricing and weight relationships. Magnitude alone can still trigger review.

For bikes, split validation chronologically in two and inspect the strongest flagged and middle-ranked unflagged observation in each hour band. Counts show alerts / observations on untouched data. Examples use local dataset dates in 2012.

| Half · hours | Alerts | Strongest alert | Unflagged comparison |
|---|---:|---|---|
| First · 00–05 | 20 / 432 | May 20, 03h · 66 rentals | Mar 22, 04h · humidity 1.0 |
| First · 06–17 | 58 / 868 | Apr 21, 10h · 482 rentals | Apr 24, 11h · wind .3881 |
| First · 18–23 | 0 / 438 | None | May 5, 21h · 269 rentals |
| Second · 00–05 | 46 / 436 | Jul 15, 01h · 168 rentals | Jun 21, 00h · 69 rentals |
| Second · 06–17 | 54 / 870 | Jun 23, 10h · 494 rentals | Jun 7, 08h · 681 rentals |
| Second · 18–23 | 2 / 432 | Jul 4, 22h · 502 rentals | Jun 7, 22h · 228 rentals |

At 22h the training middle half was 58–144 rentals. A three-IQR upper fence of 402 explains the 502 alert and the absence of a flag at 228. At 08h the upper quartile was 431.75 with a much wider spread, so even 681 remained below its fence. Quiet-hour burden rose from 20 to 46 alerts. Season, weekday mix and demand drift are plausible explanations. No source error was confirmed. All natural examples remain unresolved.

Keep contextual IQR as the primary ranking. It surfaced the most injections at both fixed budgets, while the controls demonstrate review cost. Grouping more finely risks sparse references. Test proposed weekday or season groups on a fresh chronological split with independently adjudicated examples before changing thresholds. The interface shows the reference group, mathematical limits and checks for legitimate peaks. A negative lower fence is possible even for a nonnegative measure.
