"""Reproducible offline comparison. See docs/evaluation.md for interpretation."""
import argparse
import csv
import hashlib
import io
import os
from pathlib import Path
from time import perf_counter
import tracemalloc
import urllib.request
import zipfile

import numpy as np
from sklearn.metrics import average_precision_score, precision_recall_fscore_support

from app.detection import CUTOFF, SEED, forest, quartiles

URL = "https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip"
SHA = "b70182d0d0508e9abbb79306ce5c0cec34869000f8220175ac83d11dbe845401"
GRID = {"iqr": [1.5, 2., 3.], "context": [1.5, 2., 3.], "forest": [.55, .60, .65]}


def bikes(folder):
    # H. Fanaee-T, Bike Sharing (2013), UCI, CC BY 4.0, doi:10.24432/C5W894.
    path = folder / "bike-sharing-275.zip"
    if not path.exists():
        with urllib.request.urlopen(URL, timeout=30) as response:
            data = response.read(1000001)
        if hashlib.sha256(data).hexdigest() != SHA:
            raise ValueError("Check UCI archive version before continuing")
        with path.open("xb") as f:
            f.write(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Unexpected cached archive")
    with zipfile.ZipFile(path) as z:
        rows = list(csv.DictReader(io.StringIO(z.read("hour.csv").decode("utf-8"))))
    assert len(rows) == 17379
    times = [(r["dteday"],int(r["hr"])) for r in rows]
    assert times == sorted(times) and len(set(times)) == len(times)
    assert all(int(r["casual"])+int(r["registered"]) == int(r["cnt"]) for r in rows)
    # Remove the two summands and the second temperature measure before injection.
    return (np.array([[r[k] for k in ("cnt","temp","hum","windspeed")] for r in rows], float),
            np.array([r["hr"] for r in rows]))


def business():
    rng = np.random.default_rng(SEED)
    n = 4000
    bulk = rng.random(n) < .35
    units = rng.integers(4,20,n) + bulk*rng.integers(24,39,n)
    # Occasional real large orders follow the usual price and shipping relationships.
    units[::83] *= 2
    amount = np.round(units * rng.normal(12,1,n), 2)
    weight = np.round(units * rng.normal(1.8,.13,n), 2)
    return np.column_stack([amount, units, weight]), np.where(bulk,"bulk","retail")


def inject(name, values, groups, seed):
    rng = np.random.default_rng(seed)
    x = values.copy()
    labels = np.zeros(len(x), int)
    k = len(x)//100
    for kind in (1,2,3):
        possible = labels == 0
        if name == "bikes" and kind == 2:
            possible &= np.isin(groups, ["1","2","3","4"])
        if name == "orders" and kind == 2:
            possible &= groups == "retail"
        ids = rng.choice(np.flatnonzero(possible), size=k, replace=False)
        labels[ids] = kind
        if kind == 1:
            # Single-field upstream count or decimal-place error.
            x[ids,0] = (x[ids,0]+1)*10
        elif name == "bikes":
            if kind == 2:
                x[ids,0] = rng.integers(180,380,k)  # daytime totals at night
            else:
                # High demand during unusually windy, humid conditions.
                x[ids,0] = rng.integers(420,650,k)
                x[ids,2:] = rng.uniform([.85,.34],[.99,.55], (k,2))
        elif kind == 2:
            units = rng.integers(36,50,k)
            x[ids] = np.column_stack([12*units,units,1.8*units])
        else:
            # Keep invoice value consistent with units, substitute heavy parcels.
            units = rng.integers(6,13,k)
            x[ids] = np.column_stack([12*units,units,rng.integers(64,92,k)])
    return x, labels


def metrics(y, scores, threshold):
    pos = y > 0
    pred = scores > threshold
    p,r,f,_ = precision_recall_fscore_support(pos, pred, average="binary", zero_division=0)
    k = int(pos.sum())
    order = np.argsort(-scores, kind="stable")[:k]
    return [p,r,f,average_precision_score(pos,scores),pos[order].mean(),
            pred[~pos].mean(), *(pred[y==i].mean() for i in (1,2,3))]


def compare(name, data, final):
    x, groups = data
    a,b = len(x)*3//5, len(x)*4//5
    part = slice(b,None) if final else slice(a,b)
    clean, g = x[part], groups[part]
    changed, y = inject(name, clean, g, SEED+1+int(final))
    print(name, "train", a, "scored", len(y), "K", int((y>0).sum()))
    # Both test copies use the same fitted reference. No validation/test row is fitted.
    test, labels = np.vstack((changed, clean)), np.concatenate((g,g))
    results = {}
    for method in GRID:
        tracemalloc.start()
        start = perf_counter()
        if method == "forest":
            scores = forest(x[:a], test)
        else:
            args = (groups[:a],labels) if method=="context" else ()
            scores = quartiles(x[:a],test,*args)[0].max(axis=1)
        elapsed = perf_counter()-start
        peak = tracemalloc.get_traced_memory()[1]/2**20
        tracemalloc.stop()
        scores, untouched = np.split(scores,2)
        for threshold in ([CUTOFF[method]] if final else GRID[method]):
            measures = metrics(y,scores,threshold)
            results[method,threshold] = measures[2]
            print(method, threshold, " ".join(f"{v:.4f}" for v in measures),
                  f"{elapsed:.4f}s {peak:.2f}MiB", "untouched flags", int((untouched>threshold).sum()))
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--held-out", action="store_true")
    cli.add_argument("--synthetic-only", action="store_true")
    cli.add_argument("--sample", action="store_true", help="Write a separate 1,200-row UCI demo outside Git")
    opt = cli.parse_args()
    folder = Path(os.environ["LOCALAPPDATA"]) / "Shakir" / "DataQualityPlatform"
    datasets = {"orders": business()}
    if not opt.synthetic_only:
        datasets["bikes"] = bikes(folder)
        if opt.sample:
            x, groups = datasets["bikes"]
            name = folder / "uci-hour-demo.csv"
            if not name.exists():
                with name.open("x", encoding="utf-8", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(["record_id","hour","rentals","temperature","humidity","wind"])
                    for i in range(1200):
                        writer.writerow([f"B{i:04}","H"+groups[i],int(x[i,0]),*x[i,1:]])
    print("P R F1 AP P@K background-alert spike-recall context-recall mixed-recall")
    results = [compare(name, data, opt.held_out) for name,data in datasets.items()]
    if not opt.held_out:
        for key in results[0]:
            print(key, "mean validation F1", round(float(np.mean([s[key] for s in results])),5))
