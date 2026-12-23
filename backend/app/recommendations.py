"""One conservative proposal per invalid row. Never infer identity or monetary values."""
from datetime import date
import re
from unicodedata import normalize

from .csv_input import MAX_RECORD, settings_digest
from .validation import NUMERIC

IDENTIFIER = re.compile(r"(?:^|[^a-z0-9])(id|identifier|code|ref|sku|number|no|key|uuid|account|phone|zip|postal|serial)(?:$|[^a-z0-9])")
FINANCIAL = re.compile(r"amount|price|fee|cost|balance|salary|tax|total|revenue|currency|payment")
LIMIT = 200


def protected(name):
    label = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).casefold()
    return bool(IDENTIFIER.search(label) or label.endswith(("id", "uuid")))


def folded(text):
    return normalize("NFC", " ".join(text.split()).casefold())


def one_edit(x, y):
    """Exactly one insertion, deletion, substitution or adjacent transposition."""
    if len(x) > len(y):
        x, y = y, x
    if len(y)-len(x) > 1 or x == y:
        return False
    i = next((i for i, c in enumerate(x) if c != y[i]), len(x))
    if len(x) != len(y):
        return x[i:] == y[i+1:]
    return (x[i+1:] == y[i+1:] or
            (x[i:i+2] == y[i:i+2][::-1] and x[i+2:] == y[i+2:]))


def vocabulary(text, choices):
    value = folded(text)
    options = [(folded(s), s) for s in choices]
    exact = [s for key, s in options if key == value]
    if len(exact) == 1:
        return exact[0], "category", "Only one allowed spelling matches after spacing, case and Unicode normalization."
    if len(exact) > 1:
        return None, None, "Several allowed spellings normalize alike. Confirm the intended category."
    if not 5 <= len(value) <= 128 or not value.replace(" ", "").isalpha():
        return None, None, "No exact category match. Short, numeric or complex text needs review."
    close = [(key, s) for key, s in options if one_edit(value, key)]
    if len(close) > 1:
        return None, None, "Ambiguous spelling. Multiple allowed categories are one edit away."
    if close:
        key, label = close[0]
        if len(key) >= 5 and key.replace(" ", "").isalpha():
            return label, "spelling", "Only one allowed spelling is one edit away, counting adjacent swaps as one."
    return None, None, "No unique close match in the configured vocabulary."


def contextual(i, validator, fields, errors):
    """Equality is explicit evidence only when the other operand is independently valid."""
    schema = validator.config
    col = schema.columns[i]
    values = set()
    for rule in schema.comparisons:
        if rule.op != "eq" or i not in rule.columns:
            continue
        j = next(n for n in rule.columns if n != i)
        other = schema.columns[j]
        if j in validator.key or protected(other.name) or any(j in validator.rules[k]["columns"] for k in errors):
            continue
        value = other.normalize(fields[j])
        if not value or value in other.markers or value not in other.allowed:
            continue
        values.add(value)
    if len(values) == 1 and next(iter(values)) in col.allowed:
        return values.pop(), "equality", "The equality rule points to a valid peer value in both approved vocabularies."
    return None, None, "No consistent, independently valid equality reference. Verify the source."


def candidate(i, validator, fields, errors):
    c = validator.config.columns[i]
    raw = fields[i]
    text = raw.strip()
    if i in validator.key or protected(c.name):
        return None, None, "Identifier or key. Check the source before changing identity."
    if not text or raw in c.markers or text in c.markers:
        if c.allowed and not FINANCIAL.search(c.name.casefold()):
            return contextual(i, validator, fields, errors)
        return None, None, "Missing or marked value. Verify the original source."
    if c.kind == "string" and c.allowed and not FINANCIAL.search(c.name.casefold()):
        return vocabulary(text, c.allowed)
    if c.kind in NUMERIC:
        # A spacing-only change would leave an integral decimal invalid as an integer.
        if c.kind == "integer" and re.fullmatch(r"[+-]?(?:0|[1-9][0-9]*)\.0+", text):
            return text.split(".")[0], "integer", "The fractional digits are all zero. The integer value is unchanged."
        if raw != text and re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", text):
            return text, "spacing", "Remove outer whitespace only. Sign, digits and decimal places stay unchanged."
    if c.kind == "date" and re.fullmatch(r"[0-9]{4}[-/][0-9]{2}[-/][0-9]{2}", text) and text[4] == text[7]:
        try:
            day = date.fromisoformat(text.replace("/", "-"))
        except ValueError:
            return None, None, "Invalid calendar date. Verify the original source."
        value = {"YYYY-MM-DD": day.isoformat(), "DD/MM/YYYY": f"{day:%d/%m}/{day.year:04d}",
                 "MM/DD/YYYY": f"{day:%m/%d}/{day.year:04d}"}[c.format]
        return value, "date", "Valid year-first date rendered in the configured format."
    return None, None, "No safe conversion. Check the value, units or format with the source."


def suggest(validator, fields):
    errors, _ = validator.evaluate(fields)
    if not errors:
        return {"reason": "Conflicting identity. Confirm the authoritative record manually."}
    why = "Review the row structure or cross-column relationship manually."
    seen = set()
    for key in errors:
        if not key.startswith("c"):
            continue
        i = validator.rules[key]["columns"][0]
        if i in seen:
            continue
        seen.add(i)
        value, method, why = candidate(i, validator, fields, errors)
        if method is None or value == fields[i]:
            continue
        edited = fields.copy()
        edited[i] = value
        remaining, missing = validator.evaluate(edited)
        if (i in missing or any(k.startswith(f"c{i}.") or k not in errors for k in remaining)
                or sum(map(len, edited))+len(edited)-1 > MAX_RECORD):
            why = "Candidate fails a field or cross-column rule. Review manually."
            continue
        col = validator.config.columns[i]
        result = dict(column=i, field=col.name, original=fields[i], value=value, rule=key,
                      issue=validator.rules[key]["message"], method=method, evidence=why,
                      risk={"spelling": "Check spelling", "equality": "Check context"}.get(method, "Deterministic"),
                      remaining=remaining)
        if method == "spelling":
            result["similarity"] = 1-1/max(len(folded(value)), len(folded(fields[i])))
        return result
    return {"reason": why, "rule": errors[0]}


def proposal(item, row, validator, demo=None):
    result = suggest(validator, row.fields)
    if demo is not None and "method" not in result and row.outcome == "invalid":
        result = demo.suggest(item, row, validator) or result
    if "method" in result:
        result["token"] = settings_digest([str(row.workspace_id), str(item.id), item.config_digest,
                                            item.revision, row.ordinal, row.valid_from, result])
    return result | {"ordinal": row.ordinal, "previous": row.outcome}
