"""Fixed-budget review of validation data only. No fitting on held-out observations."""
import csv
import io
import os
from pathlib import Path
import zipfile

import numpy as np

from evaluate_analysis import bikes, business, inject, CUTOFF, SEED, forest, quartiles


def review(name, data, dates=None):
    values, groups = data
    a, b = len(values)*3//5, len(values)*4//5
    train, original, g = values[:a], values[a:b], groups[a:b]
    changed, labels = inject(name, original, g, SEED+1)
    both = np.vstack([original, changed])
    context, low, high, _ = quartiles(train, both, groups[:a], np.tile(g, 2))
    k = int((labels > 0).sum())
    for method, scores in (("iqr", quartiles(train, both)[0].max(axis=1)),
                           ("context", context.max(axis=1)), ("forest", forest(train, both))):
        clean, altered = np.split(scores, 2)
        ranked = np.argsort(-altered, kind="stable")
        flags = clean > CUTOFF[method]
        print(name, method, "K", k, "injected in top K", int((labels[ranked[:k]] > 0).sum()),
              "untouched alerts", int(flags.sum()), "injected-copy alerts", int((altered>CUTOFF[method]).sum()))
        if method != "context":
            continue
        if name == "orders":
            large = np.arange(a,b) % 83 == 0
            print("known legitimate large orders", int(large.sum()), "flagged", int(flags[large].sum()))
            continue
        # Fixed time halves and hour strata. Select the strongest alert and the
        # middle-ranked non-alert in each stratum to inspect, never to label.
        for half, ids in enumerate(np.array_split(np.arange(len(g)), 2)):
            for start, end in [(0, 6), (6, 18), (18, 24)]:
                subset = ids[(g[ids].astype(int) >= start) & (g[ids].astype(int) < end)]
                print("half", half+1, "hours", start, end-1, "flags", int(flags[subset].sum()), "/", len(subset))
                for flagged in (True, False):
                    pool = subset[flags[subset] == flagged]
                    if len(pool):
                        i = pool[np.argsort(-clean[pool], kind="stable")[0 if flagged else len(pool)//2]]
                        j = context[i].argmax()
                        print(dates[a+i], g[i], ("rentals","temperature","humidity","wind")[j],
                              original[i,j], "Q1 Q3", low[i,j], high[i,j], "score", round(clean[i], 3))


if __name__ == "__main__":
    folder = Path(os.environ["LOCALAPPDATA"]) / "Shakir" / "DataQualityPlatform"
    review("orders", business())
    data = bikes(folder)
    with zipfile.ZipFile(folder/"bike-sharing-275.zip") as archive:
        dates = [r["dteday"] for r in csv.DictReader(io.StringIO(archive.read("hour.csv").decode()))]
    review("bikes", data, dates)
