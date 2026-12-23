"""Evaluate the production one-proposal contract, without changing the engine."""
from collections import defaultdict
from time import perf_counter

import numpy as np

from app.recommendations import suggest
from app.validation import Schema, Validator
from .sources import CLASSES, SEED

KINDS = ("clean", "spaces", "case", "insert", "delete", "swap", "substitute",
         "missing", "unsupported", "valid_other", "two_cells")


def contract(allowed=CLASSES):
    return Validator(Schema.model_validate({"columns": [
        dict(name="variety", kind="string", required=True, allowed=list(allowed)),
        dict(name="area", kind="integer", required=True, minimum="1"),
    ]}))


def damage(kind, label, rng):
    # Pick a distinct pair so a swap always changes the value.
    i = int(rng.choice([i for i in range(len(label)-1) if label[i] != label[i+1]]))
    return {
        "clean": label, "spaces": " "+label+" ", "case": label.lower(),
        "insert": label[:i]+"X"+label[i:], "delete": label[:i]+label[i+1:],
        "swap": label[:i]+label[i:i+2][::-1]+label[i+2:],
        "substitute": label[:i]+"X"+label[i+1:], "missing": "", "unsupported": "??",
        "valid_other": CLASSES[(CLASSES.index(label)+1) % len(CLASSES)],
        "two_cells": label.lower(),
    }[kind]


def scenarios(x, y, seed):
    rng = np.random.default_rng(seed)
    # Label-sorted input must not dictate task type or review order.
    for pos, i in enumerate(rng.permutation(len(y))):
        kind = KINDS[pos % len(KINDS)]
        clean = [str(y[i]), str(int(x[i, 0]))]
        dirty = [damage(kind, clean[0], rng), (" " if kind == "two_cells" else "") + clean[1]]
        yield kind, clean, dirty


def ratio(n, d):
    return round(n/d, 5) if d else None


def counts():
    return dict(rows=0, dirty_rows=0, bad_cells=0, detected_rows=0, detected_cells=0,
                proposed=0, correct_cells=0, restored_rows=0, harmful=0)


def measure(check, cases):
    groups = defaultdict(counts)
    total = counts()
    start = perf_counter()
    for kind, clean, dirty in cases:
        changed = {i for i, (a, b) in enumerate(zip(clean, dirty, strict=True)) if a != b}
        errors, _ = check.evaluate(dirty)
        detected = {i for k in errors for i in check.rules[k]["columns"]}
        proposal = suggest(check, dirty) if errors else {}
        idx = proposal.get("column")
        repaired = dirty.copy()
        if idx is not None:
            repaired[idx] = proposal["value"]
        for count in (groups[kind], total):
            count["rows"] += 1
            count["dirty_rows"] += bool(changed)
            count["bad_cells"] += len(changed)
            count["detected_rows"] += bool(detected & changed)
            count["detected_cells"] += len(detected & changed)
            count["proposed"] += idx is not None
            count["correct_cells"] += idx in changed and repaired[idx] == clean[idx]
            count["harmful"] += idx is not None and idx not in changed
            count["restored_rows"] += bool(changed) and repaired == clean
    elapsed = perf_counter()-start
    for c in (*groups.values(), total):
        c.update(precision=ratio(c["correct_cells"], c["proposed"]),
                 coverage=ratio(c["proposed"]-c["harmful"], c["bad_cells"]),
                 incorrect=c["proposed"]-c["correct_cells"],
                 abstained_rows=c["dirty_rows"]-c["proposed"]+c["harmful"],
                 unresolved_rows=c["dirty_rows"]-c["restored_rows"])
    return dict(total=total, by_type=dict(groups), ms=round(elapsed*1000, 2))


def controls():
    # Known ground truth for ambiguity, legitimate minority and abstention controls.
    cases = [("ambiguous", ["Austin", "10"], ["Austan", "10"]),
             ("rare_valid", ["Geneva", "1"], ["Geneva", "1"]),
             ("unsupported", ["Austin", "10"], ["Austin", "1,0"]),
             ("clean", ["Austin", "10"], ["Austin", "10"])]
    return measure(contract(("Austin", "Auston", "Geneva")), cases)


def baseline(partition, final=False):
    return measure(contract(), scenarios(*partition, SEED+1+int(final)))
