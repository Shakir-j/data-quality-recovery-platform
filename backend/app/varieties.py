"""Shared public Dry Bean data contract and classifier. No upload-derived training."""
import csv
from io import BytesIO, TextIOWrapper
from zipfile import ZipFile

import numpy as np

from .csv_input import digest

SEED = 9317
MEMBER = "DryBeanDataset/Dry_Bean_Dataset.arff"
SHA = "0a64eff5be87f48c3dbbfc0a12a56c5d5b5167ef8e61cd45d69b3e7c7130c06f"
# Fixed by the ARFF contract, independent of sampled label frequencies.
CLASSES = ("SEKER", "BARBUNYA", "BOMBAY", "CALI", "HOROZ", "SIRA", "DERMASON")
SHAPE = (0, 1, 2, 3, 8, 9)  # area, perimeter, major/minor axes, extent, solidity
MIN_SUPPORT = 30


def pinned_beans(path):
    if path.is_symlink() or path.stat().st_size != 4738776:
        raise ValueError("Unsupported UCI archive")
    raw = path.read_bytes()
    if digest(raw) != SHA:
        raise ValueError("UCI digest mismatch")
    with ZipFile(BytesIO(raw)) as z, z.open(MEMBER) as f, TextIOWrapper(f, encoding="utf-8") as lines:
        return read_beans(lines)


def shape_split(x):
    """Assign coarsely similar silhouettes together without looking at the class."""
    cells = np.floor(x[:, 2:4] / 5).astype(int)
    _, group = np.unique(cells, axis=0, return_inverse=True)
    bucket = np.random.default_rng(SEED).random(group.max()+1)[group]
    return tuple(np.flatnonzero(mask) for mask in (bucket < .6, (bucket >= .6) & (bucket < .8), bucket >= .8))


def read_beans(lines):
    for line in lines:
        if line.strip().upper() == "@DATA":
            break
    rows = [r for r in csv.reader(lines) if r]
    if len(rows) != 13611 or any(len(r) != 17 or r[-1] not in CLASSES for r in rows):
        raise ValueError("Unexpected bean schema")
    x = np.asarray([[r[j] for j in SHAPE] for r in rows], float)
    y = np.asarray([r[-1] for r in rows])
    if not np.isfinite(x).all():
        raise ValueError("Incomplete measurements")
    keep = np.unique(x, axis=0, return_index=True)[1]
    x, y = x[keep], y[keep]
    return tuple((x[i], y[i]) for i in shape_split(x))


def fit_trees(x, y):
    from sklearn.ensemble import ExtraTreesClassifier

    if (x.ndim != 2 or x.shape[1] != len(SHAPE) or len(x) != len(y) or
            not np.all(np.isfinite(x) & (x > 0)) or set(y) != set(CLASSES)):
        raise ValueError("Unsupported public training schema or classes")
    target = np.asarray([CLASSES.index(label) for label in y])
    if np.bincount(target).min() < MIN_SUPPORT or np.any(np.ptp(x, axis=0) == 0):
        raise ValueError("Insufficient class or feature support")
    model = ExtraTreesClassifier(n_estimators=80, min_samples_leaf=3, max_depth=18,
                                 random_state=SEED, n_jobs=1).fit(x, target)
    return model, x.min(axis=0), x.max(axis=0)


def predict(state, x):
    model, low, high = state
    if x.ndim != 2 or x.shape[1] != len(SHAPE):
        raise ValueError("Unexpected measurements")
    ok = (np.isfinite(x) & (x >= low) & (x <= high)).all(axis=1)
    probabilities = np.zeros((len(x), len(CLASSES)))
    if ok.any():
        probabilities[ok] = model.predict_proba(x[ok])
    return probabilities, ok


def ranking(p):
    ordered = np.sort(p, axis=1)
    decisive = ordered[:, -1]-ordered[:, -2] >= .15
    return np.where(decisive, p.argmax(axis=1), -1)
