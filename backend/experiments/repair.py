"""Offline, missing-variety experiment. Only the six public shape measures enter fit/predict."""
from collections import defaultdict
from math import sqrt
from time import perf_counter

import numpy as np

from app.recommendations import suggest
from .baseline import contract, ratio
from app.varieties import CLASSES, MIN_SUPPORT, SEED, fit_trees, predict, ranking

GRID = (.50, .70, .85, .90, .95, .98, .99)
METHODS = ("prior", "conditional", "trees")


def wilson(correct, n):
    if not n:
        return 0.
    z = 1.96
    p = correct/n
    return (p+z*z/(2*n)-z*sqrt((p*(1-p)+z*z/(4*n))/n))/(1+z*z/n)


def labels(y):
    return np.asarray([CLASSES.index(label) for label in y])


def bucket(x, edges):
    # Area and major/minor axis ratio capture size and shape without the label.
    return np.column_stack([np.searchsorted(e, v) for e, v in zip(
        edges, (x[:, 0], x[:, 2]/x[:, 3]), strict=True)])


def fit(train):
    x, y = train
    classifier = fit_trees(x, y)
    target = labels(y)
    counts = np.bincount(target)
    edges = np.quantile([x[:, 0], x[:, 2]/x[:, 3]], np.arange(1, 10)/10, axis=1).T
    groups = defaultdict(lambda: np.zeros(len(CLASSES)))
    for pair, k in zip(bucket(x, edges), target, strict=True):
        groups[tuple(pair)][k] += 1
    return counts/counts.sum(), edges, dict(groups), classifier


def probabilities(state, x):
    prior, edges, groups, classifier = state
    trees, ok = predict(classifier, x)
    result = {k: np.zeros((len(x), len(CLASSES))) for k in METHODS}
    result["prior"][ok] = prior
    result["trees"] = trees
    if ok.any():
        for i, pair in zip(np.flatnonzero(ok), bucket(x[ok], edges), strict=True):
            counts = groups.get(tuple(pair))
            if counts is not None and counts.sum() >= MIN_SUPPORT:
                result["conditional"][i] = counts/counts.sum()
    return result


def calibration(p, y):
    # Multiclass Brier score, unscaled. A zero row represents unsupported evidence.
    available = p.sum(axis=1) > 0
    if not available.any():
        return dict(n=0, brier=None, bins=[])
    p, y = p[available], y[available]
    confidence = p.max(axis=1)
    wins = p.argmax(axis=1) == y
    bins = []
    for i in range(5):
        mask = np.minimum((confidence*5).astype(int), 4) == i
        if mask.any():
            bins.append([i, int(mask.sum()), round(float(confidence[mask].mean()), 4), int(wins[mask].sum())])
    loss = np.square(p-np.eye(len(CLASSES))[y]).sum(axis=1).mean()
    return dict(n=len(y), top_correct=int(wins.sum()), brier=round(float(loss), 5), bins=bins)


def candidates(x, p):
    top = ranking(p)
    result = np.full(len(x), -1)
    check = contract()
    for i in np.flatnonzero(top >= 0):
        # This experiment hides every variety, never an ID, quantity or price.
        area = str(int(x[i, 0]))
        if not check.evaluate([CLASSES[top[i]], area])[0]:
            result[i] = top[i]
    return result


def metrics(p, predicted, y, cutoff):
    issued = (predicted >= 0) & (p.max(axis=1) >= cutoff)
    right = issued & (predicted == y)
    n, hits = int(issued.sum()), int(right.sum())
    by_class = {name: [int((y == j).sum()), int((issued & (predicted == j)).sum()),
                       int((right & (y == j)).sum())] for j, name in enumerate(CLASSES)}
    # Fixed random tie order, independent of the hidden answers.
    order = np.random.default_rng(SEED).permutation(len(y))
    queue = order[issued[order]]
    review = queue[np.argsort(-p[queue].max(axis=1), kind="stable")[:100]]
    lower = wilson(hits, n)
    qualifies = (n >= 100 and n >= .2*len(y) and lower >= .98 and
                 all(calls >= 10 and correct >= .95*calls for _, calls, correct in by_class.values()))
    return dict(cutoff=cutoff, n=len(y), calls=n, correct=hits, incorrect=n-hits,
                precision=ratio(hits, n), coverage=ratio(n, len(y)), abstain=len(y)-n,
                unresolved=len(y)-hits, lower=round(lower, 5), classes=by_class,
                review=[int(right[review].sum()), len(review)], qualifies=qualifies)


def select(curve):
    # If nothing passes, retain a diagnostic operating point only.
    qualified = [r for r in curve if r["qualifies"]]
    return max(qualified, key=lambda r: r["calls"]) if qualified else max(
        curve, key=lambda r: (r["lower"], r["calls"]))


def evaluate(state, sample, frozen=None):
    x, target = sample
    started = perf_counter()
    scores = probabilities(state, x)
    elapsed = perf_counter()-started
    truth = labels(target)
    results = {}
    for name, p in scores.items():
        pred = candidates(x, p)
        thresholds = GRID if frozen is None else [frozen[name]["cutoff"]]
        curve = [metrics(p, pred, truth, t) for t in thresholds]
        best = select(curve)
        results[name] = best | {"calibration": calibration(p, truth)}
        if frozen is None:
            results[name]["curve"] = [[r[k] for k in ("cutoff", "calls", "correct", "lower")] for r in curve]
    tree = results["trees"]
    eligible = tree["qualifies"] and all(
        tree["coverage"] >= results[k]["coverage"]+.05 and tree["precision"] >= results[k]["precision"]
        for k in ("prior", "conditional") if results[k]["qualifies"])
    check = contract()
    deterministic_calls = sum("value" in suggest(check, ["", str(int(area))]) for area in x[:, 0])
    return dict(methods=results, eligible=eligible, deterministic_calls=deterministic_calls,
                score_ms=round(elapsed*1000, 2))
