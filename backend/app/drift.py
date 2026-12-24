"""Advisory source comparisons. No mutation, inference of intent or model fitting."""
from collections import Counter
from difflib import SequenceMatcher
from fractions import Fraction
from math import isclose
from statistics import median, quantiles

from .csv_input import settings_digest
from .validation import NUMERIC, Schema

MIN_ROWS = 40
MAX_DISTINCT = 512


def remap(schema, names):
    """Move positional references only along exact, bijective header matches."""
    old = [c.name for c in schema.columns]
    if set(names) != set(old) or len(names) != len(old):
        return None
    data = schema.stored()
    data["columns"] = [data["columns"][old.index(n)] for n in names]
    if schema.business_key is not None:
        data["business_key"] = [names.index(old[i]) for i in schema.business_key]
    for rule in data["comparisons"]:
        rule["columns"] = [names.index(old[i]) for i in rule["columns"]]
    return Schema.model_validate(data)


def canonical(schema):
    data = remap(schema, sorted(c.name for c in schema.columns)).stored()
    # Every key component is mandatory. Only normalize the monitoring copy,
    # leaving the frozen definition and its processing digest untouched.
    for index in data["business_key"]:
        data["columns"][index]["required"] = True
    for col in data["columns"]:
        for key in ("markers", "allowed"):
            col[key].sort()
    data["business_key"] = sorted(data["business_key"])
    data["comparisons"].sort(key=settings_digest)
    return data


def issue(field, previous, current, explanation, action, severity="warning", source="Observed"):
    return dict(field=field, previous=str(previous), current=str(current), severity=severity,
                explanation=explanation, action=action, source=source)


def key_names(schema):
    return sorted(schema.columns[i].name for i in schema.business_key)


def structural(before, names, after=None):
    old = {c.name: c for c in before.columns}
    removed, added = sorted(old.keys()-set(names)), sorted(set(names)-old.keys())
    keys = key_names(before)
    out = []
    for name in removed:
        required = old[name].required or name in keys
        out.append(issue(name, "Required" if required else "Present", "Absent",
                         "Required column missing" if required else "Column removed",
                         "Check the source mapping before processing.", "critical" if required else "warning", "Header"))
    for name in added:
        out.append(issue(name, "Absent", "Present", "New column", "Review type and rules.", "info", "Header"))
    if len(removed) == 1:
        candidates = [n for n in added if SequenceMatcher(
            None, removed[0].casefold(), n.casefold()).ratio() >= .8]
        if len(candidates) == 1:
            out.append(issue(removed[0], removed[0], candidates[0], "Possible rename based on spelling",
                             "Confirm with the producer. No automatic mapping.", "info", "Header"))
    if after is None:
        return out
    a, b = canonical(before), canonical(after)
    new = {c.name: c for c in after.columns}
    for name in sorted(set(names) & old.keys()):
        x, y = [next(c for c in data["columns"] if c["name"] == name) for data in (a, b)]
        for rule in x:
            # A change caused solely by key membership is reported under Identity.
            if rule == "required" and old[name].required == new[name].required:
                continue
            if x[rule] != y[rule]:
                out.append(issue(name, x[rule], y[rule], f"Changed {rule.replace('_', ' ')}",
                                 "Check the reviewed validation rules.", source="Declared"))
    if keys != key_names(after):
        out.append(issue("Identity", keys or "Full record", key_names(after) or "Full record",
                         "Business key changed", "Check duplicate and conflict semantics.", "critical", "Declared"))

    def comparisons(s):
        return sorted((r.op, [s.columns[i].name for i in r.columns]) for r in s.comparisons)

    if comparisons(before) != comparisons(after):
        out.append(issue("Cross-column rules", comparisons(before), comparisons(after),
                         "Relationships changed", "Verify operands and operators.", source="Declared"))
    return out


def observed(schema, names, sample, prior_missing=None):
    complete = [r for r in sample if len(r) == len(names)]
    out = []
    if len(complete) != len(sample):
        out.append(issue("Row width", len(names), f"{len(sample)-len(complete)} irregular rows",
                         "Unexpected field count", "Check delimiters and quoting."))
    for i, col in enumerate(schema.columns):
        if col.name not in names:
            continue
        j = names.index(col.name)
        missing = incompatible = 0
        for row in complete:
            value = col.normalize(row[j])
            if not value or value in col.markers:
                missing += 1
                continue
            try:
                col.parse(value)
            except ValueError:
                incompatible += 1
        if incompatible:
            out.append(issue(col.name, col.kind + " " + (col.format or ""), f"{incompatible} incompatible",
                             "Sample type mismatch", "Inspect source values and the expected format."))
        if missing and (col.required or i in schema.business_key):
            out.append(issue(col.name, "Required", f"{missing} missing", "Missing mandatory values in sample",
                             "Review null markers and source completeness."))
        elif (prior_missing is not None and prior_missing[i] == 0 and len(complete) >= MIN_ROWS
              and 10*missing >= len(complete)):
            out.append(issue(col.name, "No missing values", f"{missing} of {len(complete)} sampled rows missing",
                             "Previously complete optional field", "Check the source and null markers."))
    return out


def metrics(total, width, stats):
    profile = stats["saved_profile"]
    valid = stats["processed"]
    return dict(total=total, accepted=valid-stats["duplicates"]-stats["conflicts"],
                invalid=stats["rejected"], duplicates=stats["duplicates"], conflicts=stats["conflicts"],
                missing=sum(profile["missing"]), cells=width*(total-profile["counts"].get("row.WIDTH", 0)))


def rates(m):
    # Keep inclusive warning boundaries exact, even for repeating percentages.
    n = m["total"]
    return {"Records": n, "Pass %": Fraction(100*(n-m["invalid"]), n),
            "Accepted %": Fraction(100*m["accepted"], n), "Duplicate %": Fraction(100*m["duplicates"], n),
            "Conflict %": Fraction(100*m["conflicts"], n),
            "Missing %": Fraction(100*m["missing"], m["cells"]) if m["cells"] else None}


def increased(before, after, points):
    return after-before >= points and 2*after >= 3*before


def changes(a, b, width=1):
    x, y = rates(a), rates(b)
    result, alerts = [], []
    for name, p in x.items():
        q = y[name]
        delta = q-p if None not in (p, q) else None
        relative = 100*delta/p if delta is not None and p else None
        values = dict(previous=p, current=q, delta=delta, relative=relative)
        result.append({"name": name, **{k: float(v) if isinstance(v, Fraction) else v for k, v in values.items()}})
        if delta is None or min(a["total"], b["total"]) < MIN_ROWS:
            continue
        if name == "Missing %" and min(a["cells"], b["cells"]) < MIN_ROWS*width:
            continue
        action = None
        if name == "Records" and 10*q <= 7*p:
            action = "Verify the delivery window and upstream filters."
        elif name == "Accepted %" and delta <= -10:
            action = "Inspect validation and reconciliation outcomes."
        elif name in ("Duplicate %", "Conflict %", "Missing %") and increased(p, q, 5):
            action = "Inspect source completeness." if name == "Missing %" else "Check identity rules and resubmissions."
        if action:
            alerts.append(issue(name, f"{p:.2f}", f"{q:.2f}",
                                f"{delta:+.2f} percentage points" if name != "Records" else f"{relative:+.1f}% volume",
                                action))
    return result, alerts


class Profile:
    """Exact counts until the cap. Never return category values to the client."""
    def __init__(self, col):
        self.col = col
        self.values = Counter()
        self.numbers = []
        self.rows = self.missing = self.bad = 0

    def add(self, raw):
        self.rows += 1
        s = self.col.normalize(raw)
        if not s or s in self.col.markers:
            self.missing += 1
            return
        try:
            value = self.col.parse(s)
        except ValueError:
            self.bad += 1
            return
        if self.col.kind in NUMERIC:
            self.numbers.append(float(value))
        if len(self.values) <= MAX_DISTINCT:
            self.values[self.col.category(s) if self.col.kind == "string" else value] += 1

    def summary(self):
        q = quantiles(self.numbers, n=4, method="inclusive") if len(self.numbers) > 1 else None
        return dict(distinct=len(self.values) if len(self.values) <= MAX_DISTINCT else f"{MAX_DISTINCT}+",
                    rows=self.rows, missing=self.missing, incompatible=self.bad,
                    median=median(self.numbers) if self.numbers else None, iqr=q[2]-q[0] if q else None)


def category_count(values):
    return "1 category" if len(values) == 1 else f"{len(values)} categories"


def compare_fields(before, after, keys):
    fields, alerts = [], []
    for name, left in before.items():
        right = after[name]
        x, y = left.summary(), right.summary()
        fields.append(dict(name=name, previous=x, current=y))
        if min(left.rows, right.rows) < MIN_ROWS:
            continue
        for key, caption, action in (("missing", "Missing", "Review missing markers and nullability."),
                                     ("incompatible", "Type mismatches", "Check the source type or date format.")):
            a, b = Fraction(100*x[key], left.rows), Fraction(100*y[key], right.rows)
            if increased(a, b, 10):
                alerts.append(issue(name, f"{a:.1f}%", f"{b:.1f}%", f"{caption} up {b-a:.1f} points", action))
        if name in keys or min(p.rows-p.missing-p.bad for p in (left, right)) < MIN_ROWS:
            continue
        if left.numbers:
            threshold = max(1.5*x["iqr"], .2*abs(x["median"]), 1e-12)
            shift = abs(x["median"]-y["median"])
            if shift > threshold and not isclose(shift, threshold, rel_tol=1e-12):
                alerts.append(issue(name, f"{x['median']:.5g}", f"{y['median']:.5g}",
                                    f"Median shift exceeds {threshold:.4g} (baseline IQR {x['iqr']:.4g})",
                                    "Check units, population mix and extreme values."))
        elif left.col.kind in ("string", "boolean"):
            a, b = left.values, right.values
            union = a.keys() | b.keys()
            if len(union) <= 12:
                n, m = a.total(), b.total()
                tv = Fraction(sum(abs(a[k]*m-b[k]*n) for k in union), 2*n*m)
                if tv >= Fraction(35, 100):
                    alerts.append(issue(name, category_count(a), category_count(b),
                                        f"Category mix shifted · total variation {tv:.1%}",
                                        "Inspect category mappings and changes in source mix."))
    return fields, alerts
