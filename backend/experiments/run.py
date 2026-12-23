"""Deterministic, CPU-bounded offline evaluation. No database or application session."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
from time import perf_counter
import tracemalloc

for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np
import sklearn

from . import anomaly, baseline, repair, sources


def evaluate(cache):
    tracemalloc.start()
    start = perf_counter()
    data = dict(beans=sources.beans(cache), energy=sources.energy(cache), parcels=sources.parcels())
    training, validation, test = data["beans"]
    sizes = {k: [len(part[0]) for part in parts] for k, parts in data.items()}
    validation_rules = baseline.baseline(validation)
    fit_start = perf_counter()
    state = repair.fit(training)
    fit_ms = round((perf_counter()-fit_start)*1000, 2)
    tuned = repair.evaluate(state, validation)
    tables = {name: anomaly.compare(name, parts[0], parts[1], sources.SEED+10+i)
              for i, (name, parts) in enumerate(data.items())}
    thresholds, reference = anomaly.freeze(tables)
    validation_anomaly = anomaly.summarize(tables, thresholds, reference)
    grid = {name: {k: [[t, row["f1"]] for t, row in d["grid"].items()]
                   for k, d in methods.items()} for name, methods in tables.items()}

    # All threshold and comparator choices are fixed before accessing test labels.
    held_rules = baseline.baseline(test, final=True)
    held_repairs = repair.evaluate(state, test, tuned["methods"])
    final = {name: anomaly.compare(name, parts[0], parts[2], sources.SEED+20+i, thresholds)
             for i, (name, parts) in enumerate(data.items())}
    held_anomaly = anomaly.summarize(final, thresholds, reference)
    controls = baseline.controls()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return dict(version="transfer-v1", seed=sources.SEED, sizes=sizes,
                runtime=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__,
                             seconds=round(perf_counter()-start, 3), traced_mib=round(peak/2**20, 2)),
                sources={name: dict(sha256=spec[2], retrieved_utc=datetime.fromtimestamp(
                    (cache/(name+".zip")).stat().st_mtime, timezone.utc).date().isoformat())
                         for name, spec in sources.SOURCES.items()},
                rules=dict(validation=validation_rules, test=held_rules, synthetic=controls),
                missing=dict(fit_ms=fit_ms, validation=tuned, test=held_repairs,
                             eligible=tuned["eligible"] and held_repairs["eligible"]),
                anomaly=dict(grid=grid, validation=validation_anomaly, test=held_anomaly,
                             eligible=validation_anomaly["eligible"] and held_anomaly["eligible"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.cache)
    # One line per section. No source rows, models, user paths or secrets.
    payload = ",\n".join(f'  "{key}": '+json.dumps(value, allow_nan=False, separators=(",", ":"))
                          for key, value in result.items())
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        out.write("{\n"+payload+"\n}\n")
    print(result["sizes"], result["runtime"])
    print("Eligible:", {k: result[k]["eligible"] for k in ("missing", "anomaly")})


if __name__ == "__main__":
    main()
