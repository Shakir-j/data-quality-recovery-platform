"""Opt-in public demonstration. Never fit on uploads or load a serialized estimator."""
from dataclasses import dataclass
import logging
from pathlib import Path

import numpy as np

from .csv_input import digest
from .validation import Schema
from .varieties import CLASSES, SEED, fit_trees, pinned_beans, predict, ranking

FEATURES = ("area", "perimeter", "major_axis", "minor_axis", "extent", "solidity")
CONFIG = dict(business_key=[], columns=[
    dict(name="variety", kind="string", required=True, allowed=list(CLASSES)),
    *[dict(name=name, kind="integer" if name == "area" else "decimal", required=True, minimum="0",
           exclude_min=True) for name in FEATURES],
])
SCHEMA = Schema.model_validate(CONFIG)
VERSION = "bean-trees-v1"
CUTOFF = .85


def sample(validation):
    # Uniform validation subsample, never selected by accuracy. Retain round-trip float precision.
    indices = np.random.default_rng(SEED).permutation(len(validation))[:24]
    x = validation[indices]
    fields = tuple(("", str(int(row[0])), *(str(float(v)) for v in row[1:])) for row in x)
    return x, fields


def csv_bytes(fields):
    return ("\n".join(",".join(r) for r in [("variety", *FEATURES), *fields])+"\n").encode()


@dataclass(frozen=True)
class Demonstration:
    fingerprints: frozenset[str]
    rows: tuple
    proposals: tuple

    def suggest(self, item, row, check):
        if (item.fingerprint not in self.fingerprints or item.parser != "csv-v1"
                or check.config != SCHEMA or not 1 <= row.ordinal <= len(self.rows)):
            return None
        original = self.rows[row.ordinal-1]
        if tuple(row.fields) != original:
            return None
        result = self.proposals[row.ordinal-1]
        if "value" in result and check.evaluate([result["value"], *original[1:]])[0]:
            return None
        return result.copy()


def build(fields, probabilities, counts):
    raw = csv_bytes(fields)
    hashes = frozenset((digest(raw), digest(raw.replace(b"\n", b"\r\n"))))
    proposals = []
    for p, j in zip(probabilities, ranking(probabilities), strict=True):
        if j < 0 or p[j] < CUTOFF:
            proposals.append(dict(reason="Dry Bean demo · insufficient support or competing varieties. "
                                         "Verify the original label.", rule="c0.REQUIRED"))
            continue
        alternative = CLASSES[np.argsort(-p, kind="stable")[1]]
        proposals.append(dict(
            column=0, field="variety", original="", value=CLASSES[j], rule="c0.REQUIRED",
            issue="The required variety is missing.", method=VERSION, risk="ML-assisted · demo only",
            remaining=[], evidence=(
                f"Extra Trees compared size and shape with {sum(counts):,} public training examples. "
                f"{counts[j]:,} were {CLASSES[j]}. Next candidate: {alternative}. "
                "The ranking passed the review threshold. Confirm against the source label.")))
    return Demonstration(hashes, fields, tuple(proposals))


def initialize(archive):
    if not archive:
        return None
    try:
        (x, y), (validation, _), _ = pinned_beans(Path(archive))
        demo, fields = sample(validation)
        # Retain only the 24 immutable public results, never user values or mutable model state.
        p, _ = predict(fit_trees(x, y), demo)
        return build(fields, p, [int((y == label).sum()) for label in CLASSES])
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning("Optional Dry Bean demo unavailable (%s)", type(exc).__name__)
        return None
