"""Bounded exploratory analysis. Only analytics sees floating-point values."""
import re

import numpy as np

SEED = 275
TREES = 80
MIN_ROWS = 40
MIN_GROUP = 20
MAX_FEATURES = 8
# Fixed before held-out evaluation. See docs/evaluation.md.
CUTOFF = {"iqr": 3.0, "context": 3.0, "forest": 0.60}
PRIMARY = "context"
BLOCK = re.compile(
    r"\b(id|identifier|uuid|guid|key|code|postal|zip|phone|account|serial|index|instant|ordinal|"
    r"row|record|number|seq|sequence|unnamed|target|label|class|fraud|anomaly|outlier|flag|"
    r"score|prediction|predicted|risk|status|outcome|result|timestamp|epoch|rank|"
    r"sku|ref|postcode|idx|rownum|rowid|index\d*|id\d*|sequence\d*|classify|leak|groundtruth)\b"
)
CATEGORIES = {"hr", "hour", "weekday", "day", "month", "mnth", "year", "yr", "season", "weathersit"}


def label(name):
    return re.sub(r"[\W_]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", name)).lower().strip()


def useful(values):
    good = values[np.isfinite(values)]
    if len(good) < max(MIN_GROUP, len(values) * .8) or len(np.unique(good)) < 5:
        return False
    if len(good) == len(np.unique(good)) and np.all(good == np.floor(good)):
        diff = np.diff(good)
        if np.all(diff > 0) or np.all(diff < 0) or np.ptp(good) == len(good)-1:
            return False
    q1, q3 = np.percentile(good, [25, 75])
    return q3-q1 > max(abs(q1), abs(q3))*1e-12


def prepare(schema, rows):
    features, arrays, excluded = [], [], []
    groups = [None] * len(rows)
    context = None
    for i, col in enumerate(schema.columns):
        name = label(col.name)
        if (i in (schema.business_key or []) or BLOCK.search(name)
                or re.search(r"(?:_no|uuid|_key|orderid|customerid|userid|transactionid)$", col.name.lower())
                or name.startswith(("is fraud", "isanomaly", "isoutlier", "isfraud", "fraud", "anomaly"))):
            excluded.append(col.name)
            continue
        category = col.kind in ("boolean", "string") or name in CATEGORIES
        if (category and context) or col.kind in ("date", "datetime") or (
                not category and len(features) >= MAX_FEATURES):
            excluded.append(col.name)
            continue
        values = []
        for row in rows:
            v = col.normalize(row.fields[i])
            values.append(None if not v or v in col.markers else v)
        if category:
            from collections import Counter
            counts = Counter(v for v in values if v is not None)
            if (2 <= len(counts) <= 24 and max(map(len, counts)) <= 64
                    and sum(n >= MIN_GROUP for n in counts.values()) >= 2):
                groups, context = values, col.name
                continue
        else:
            a = np.asarray(values, dtype=float)
            if useful(a):
                features.append(i)
                arrays.append(a)
                continue
        excluded.append(col.name)
    matrix = np.column_stack(arrays) if arrays else np.empty((len(rows), 0))
    return features, matrix, np.asarray(groups, dtype=object), context, excluded


def quartiles(train, test, train_groups=None, test_groups=None):
    """For each value, distance past the nearest quartile in IQR units."""
    q = np.nanpercentile(train, [25, 75], axis=0)
    lo, hi = (np.broadcast_to(x, test.shape).copy() for x in q)
    local = np.zeros(test.shape, dtype=bool)
    if train_groups is not None:
        for group in dict.fromkeys(train_groups):
            if group is None:
                continue
            subset = train[train_groups == group]
            if len(subset) < MIN_GROUP:
                continue
            for j in range(train.shape[1]):
                vals = subset[:, j]
                vals = vals[np.isfinite(vals)]
                if len(vals) < MIN_GROUP:
                    continue
                a, b = np.percentile(vals, [25, 75])
                if b-a <= max(abs(a), abs(b))*1e-12:
                    continue
                mask = test_groups == group
                lo[mask,j], hi[mask,j], local[mask,j] = a, b, True
    width = hi-lo
    distance = np.maximum(lo-test, test-hi)
    scores = np.divide(distance, width, out=np.zeros_like(distance), where=width > 0)
    scores = np.maximum(0, np.nan_to_num(scores, nan=0))
    return scores, lo, hi, local


def forest(train, test):
    from sklearn.ensemble import IsolationForest

    median = np.nanmedian(train, axis=0)
    width = np.diff(np.nanpercentile(train, [25, 75], axis=0), axis=0)[0]

    def transform(values):
        z = (np.where(np.isfinite(values), values, median) - median) / np.where(width > 0, width, 1)
        return np.arcsinh(z)

    model = IsolationForest(n_estimators=TREES, max_samples=min(256, len(train)),
                            random_state=SEED, n_jobs=1, contamination="auto")
    model.fit(transform(train))
    return -model.score_samples(transform(test))


def analyse(schema, rows):
    base = dict(accepted=len(rows), flagged=0, method=PRIMARY, seed=SEED, version="advisory-v1")
    if len(rows) < MIN_ROWS:
        return base | {"reason": "At least 40 accepted records are needed for analysis."}
    indices, x, groups, context, excluded = prepare(schema, rows)
    if not indices:
        return base | {"reason": "No suitable numeric measures. Check types, missing values, identifiers and variation."}
    names = [schema.columns[j].name for j in indices]
    methods = {}
    observed = np.isfinite(x).any(axis=1)
    support = "context" if context else "iqr"
    grouped = (groups, groups) if context else ()
    contextual = quartiles(x, x, *grouped)
    support_counts = {None: np.isfinite(x).sum(axis=0)}
    for method in ("iqr", "context", "forest"):
        if method == "context" and not context:
            continue
        if method == "forest" and len(indices) < 2:
            continue
        if method == "forest":
            scores = forest(x, x)
            evidence, low, high, local = contextual
            scores[~observed] = 0
        else:
            evidence, low, high, local = contextual if method == support else quartiles(x, x)
            scores = evidence.max(axis=1)
        stat = support if method == "forest" else method
        cutoff = CUTOFF[method]
        hits = np.flatnonzero(scores > cutoff)
        top = hits[np.argsort(-scores[hits], kind="stable")[:50]]
        examples = []
        for r in top:
            j = int(np.where(np.isfinite(x[r]), evidence[r], -1).argmax())
            span = high[r,j]-low[r,j]
            value = rows[r].fields[indices[j]]
            group = groups[r] if local[r,j] else None
            if group not in support_counts:
                support_counts[group] = np.isfinite(x[groups == group]).sum(axis=0)
            examples.append(dict(ordinal=rows[r].ordinal, score=float(scores[r]), field=names[j],
                                 value=value, group=group, reference_n=int(support_counts[group][j]),
                                 lower=float(low[r,j]-CUTOFF[stat]*span),
                                 upper=float(high[r,j]+CUTOFF[stat]*span),
                                 deviation=float(evidence[r,j])))
        edges = [0, cutoff/2, cutoff*.8, cutoff]
        bands = np.bincount(np.searchsorted(edges[1:], scores[observed], side="left"), minlength=4)
        methods[method] = dict(threshold=cutoff, flagged=len(hits), examples=examples,
                               bands=bands.tolist(), scored=int(observed.sum()))
    main = PRIMARY if PRIMARY in methods else "iqr"
    return base | dict(method=main, flagged=methods[main]["flagged"], features=names,
                       context=context, excluded=excluded, methods=methods)
