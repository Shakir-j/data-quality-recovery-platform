"""Frozen-origin, equal-budget comparisons. Never use labels during fit."""
from time import perf_counter

import numpy as np
from sklearn.metrics import average_precision_score

from app.detection import CUTOFF, forest, quartiles, useful
from .baseline import ratio
from .sources import SEED

GRID = {"iqr": (1.5, 2., 3.), "context": (1.5, 2., 3.),
        "forest": (.55, .6, .65), "residual": (.55, .6, .65)}
KINDS = ("spike", "pair", "context")


def inject(domain, x, groups, seed):
    """Two value corruptions and a plausible, incorrect context, at distinct positions."""
    rng = np.random.default_rng(seed)
    modified, context = x.copy(), groups.copy()
    labels = np.zeros(len(x), dtype=int)
    # Reserve 1% per anomaly; the independent review capacity is 2%.
    n = len(x)//100
    complete = np.flatnonzero(np.isfinite(x).all(axis=1))
    if n < 1 or len(complete) < n*3:
        raise ValueError("Insufficient complete observations")
    spike, pair, misplaced = rng.choice(complete, n*3, replace=False).reshape(3, n)
    # One sensor/entry scales incorrectly. Preserve all unaffected measurements.
    j = 2 if domain == "parcels" else 0
    modified[spike, j] *= 4
    # Attach a reading from another record. Use a different value in the same unit.
    for i in pair:
        donors = complete[x[complete, 1] != x[i, 1]]
        if not len(donors):
            raise ValueError("No distinct donor")
        modified[i, 1] = x[rng.choice(donors), 1]
    for i in misplaced:
        others = np.unique(groups[groups != groups[i]])
        if not len(others):
            raise ValueError("No alternative context")
        context[i] = rng.choice(others)
    for k, idx in enumerate((spike, pair, misplaced), 1):
        labels[idx] = k
    return modified, context, labels


def residuals(train, x, groups, target_groups):
    # Same quartiles, context and sparse fallback as the deployed statistical detector.
    _, lo, hi, _ = quartiles(train, x, groups, target_groups)
    return np.divide(x-(lo+hi)/2, hi-lo, out=np.zeros_like(x), where=hi > lo)


def scores(name, train, groups, x, target_groups):
    keep = [j for j, c in enumerate(train.T) if useful(c)]
    if not keep:
        raise ValueError("No supported measures")
    train, x = train[:, keep], x[:, keep]
    if name == "iqr":
        values = quartiles(train, x)[0].max(axis=1)
    elif name == "context":
        values = quartiles(train, x, groups, target_groups)[0].max(axis=1)
    elif name == "forest":
        values = forest(train, x)
    elif name == "residual":
        values = forest(residuals(train, train, groups, groups), residuals(train, x, groups, target_groups))
    else:
        raise ValueError(name)
    values[~np.isfinite(x).any(axis=1)] = 0
    return values


def metrics(labels, values, threshold, natural, peaks=None):
    truth = labels > 0
    alerts = values > threshold
    count, n = int(alerts.sum()), int(truth.sum())
    tp = int((alerts & truth).sum())
    k = max(1, len(labels)//50)
    # Stable random tie order independent of chronological position and labels.
    indices = np.random.default_rng(SEED).permutation(len(labels))
    top = indices[np.argsort(-values[indices], kind="stable")[:k]]
    hits = int(truth[top].sum())
    result = dict(n=len(labels), injections=n, flagged=count, hits=tp, precision=ratio(tp, count),
                  recall=ratio(tp, n), f1=ratio(2*tp, n+count), ap=round(float(
                      average_precision_score(truth, values)), 5),
                  k=k, hits_at_k=hits, p_at_k=ratio(hits, k), background=count-tp,
                  untouched_alerts=int((natural > threshold).sum()), cutoff=threshold,
                  scenarios={kind: [int((labels == i).sum()), int(((labels == i) & alerts).sum()),
                                    int((labels[top] == i).sum())] for i, kind in enumerate(KINDS, 1)})
    if peaks is not None:
        result["clean_fpr"] = ratio(result["untouched_alerts"], len(natural))
        result["legitimate_peaks"] = [int((natural[peaks] > threshold).sum()), int(peaks.sum())]
    return result


def compare(domain, train, sample, seed, frozen=None):
    x, groups, *peaks = sample
    if domain == "beans":
        # Keep geometric measurements, drop extra morphology descriptors from this task.
        x = x[:, :4]
    dirty, changed, labels = inject(domain, x, groups, seed)
    joined = np.vstack((x, dirty))
    joint_groups = np.concatenate((groups, changed))
    results = {}
    for method, grid in GRID.items():
        start = perf_counter()
        values = scores(method, train[0][:, :x.shape[1]], train[1], joined, joint_groups)
        elapsed = perf_counter()-start
        natural, injected = np.split(values, 2)
        thresholds = grid if frozen is None else sorted({frozen[method], CUTOFF.get(method, frozen[method])})
        table = {t: metrics(labels, injected, t, natural, *peaks) for t in thresholds}
        results[method] = dict(ms=round(elapsed*1000, 2), grid=table)
    return results


def freeze(validation):
    def average(method, t):
        return np.mean([d[method]["grid"][t]["f1"] for d in validation.values()])
    thresholds = {m: max(grid, key=lambda t: (average(m, t), t)) for m, grid in GRID.items()}
    reference = max(CUTOFF, key=lambda m: average(m, thresholds[m]))
    return thresholds, reference


def summarize(tables, thresholds, reference):
    output = {}
    for domain, methods in tables.items():
        output[domain] = {}
        for name, data in methods.items():
            selected = data["grid"][thresholds[name]]
            row = selected | {"ms": data["ms"]}
            if name in CUTOFF and thresholds[name] != CUTOFF[name]:
                row["published_cutoff"] = data["grid"][CUTOFF[name]]
            output[domain][name] = row
    gains = {metric: [r["residual"][metric]-r[reference][metric] for r in output.values()]
             for metric in ("f1", "p_at_k")}
    controls = output["parcels"]
    eligible = (all(np.mean(v) >= .02 for v in gains.values()) and min(gains["f1"]) >= -.02
                and controls["residual"]["clean_fpr"] <= controls[reference]["clean_fpr"]+.005)
    return dict(domains=output, reference=reference, eligible=bool(eligible))
