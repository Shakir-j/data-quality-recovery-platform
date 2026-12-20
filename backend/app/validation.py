"""Closed validation vocabulary. Values stay as strings in storage."""
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from itertools import islice
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .csv_input import SETTINGS, records, settings_digest

VALIDATION = {**SETTINGS, "processor": "validation-v1"}
RECONCILIATION = {**SETTINGS, "processor": "reconciliation-v1"}
NUMERIC = {"integer", "decimal"}
DATES = {"date", "datetime"}
FORMATS = {
    "date": ["YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY"],
    "datetime": ["YYYY-MM-DDTHH:mm:ss", "YYYY-MM-DD HH:mm:ss"],
    "boolean": ["true/false", "yes/no", "1/0"],
    "string": ["digits", "alphanumeric"],
}
Token = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[^\x00-\x1f\x7f]+$")]
Index = Annotated[int, Field(ge=0, le=63)]


def interpret(text, kind, fmt=None):
    if kind == "string":
        return text
    if kind in NUMERIC:
        pattern = r"[+-]?[0-9]+" if kind == "integer" else r"[+-]?[0-9]+(?:\.[0-9]+)?"
        if not re.fullmatch(pattern, text) or len(text.lstrip("+-").replace(".", "")) > 38:
            raise ValueError("Use at most 38 digits without exponents or separators.")
        return Decimal(text)
    if kind == "boolean":
        yes, no = fmt.split("/")
        if text.casefold() not in (yes, no):
            raise ValueError("Unsupported Boolean.")
        return text.casefold() == yes
    iso = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    if kind == "datetime":
        if not re.fullmatch(iso + fmt[10] + r"[0-9]{2}:[0-9]{2}:[0-9]{2}", text):
            raise ValueError("Use the selected timestamp format.")
        return datetime.fromisoformat(text)
    if fmt == "YYYY-MM-DD" and re.fullmatch(iso, text):
        return date.fromisoformat(text)
    if fmt in FORMATS["date"][1:] and re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", text):
        a, b, year = map(int, text.split("/"))
        return date(year, b, a) if fmt.startswith("DD") else date(year, a, b)
    raise ValueError("Use the selected date format.")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def numeric_range_possible(low, high, precision, scale, exclude_min, exclude_max):
    # At each permitted scale, find an integer coefficient inside both limits.
    # At least one of the 38 input digits must precede the decimal point.
    with localcontext() as ctx:
        ctx.prec = 90
        cap = Decimal(10 ** precision - 1)
        for places in range(min(scale, 37) + 1):
            first, last = -cap, cap
            if low is not None:
                lower = low.scaleb(places)
                ceil = lower.to_integral_value(rounding="ROUND_CEILING")
                first = max(first, ceil + int(exclude_min and ceil == lower))
            if high is not None:
                upper = high.scaleb(places)
                floor = upper.to_integral_value(rounding="ROUND_FLOOR")
                last = min(last, floor - int(exclude_max and floor == upper))
            if first <= last:
                return True
    return False


class Column(Strict):
    name: str = Field(min_length=1, max_length=128)
    kind: Literal["string", "integer", "decimal", "boolean", "date", "datetime"]
    required: bool = False
    trim: bool = False
    markers: list[Token] = Field(default_factory=list, max_length=8)
    format: str | None = None
    minimum: Token | None = None
    maximum: Token | None = None
    exclude_min: bool = False
    exclude_max: bool = False
    precision: int | None = Field(None, ge=1, le=38)
    scale: int | None = Field(None, ge=0, le=38)
    min_length: int | None = Field(None, ge=0, le=4096)
    max_length: int | None = Field(None, ge=1, le=4096)
    allowed: list[Token] = Field(default_factory=list, max_length=32)
    case_sensitive: bool = True

    def normalize(self, value):
        return value.strip() if self.trim else value

    def category(self, value):
        return value if self.case_sensitive else value.casefold()

    def parse(self, value):
        return interpret(value, self.kind, self.format)

    @model_validator(mode="after")
    def compatible(self):
        formats = FORMATS.get(self.kind, [])
        if self.format not in formats and (self.format is not None or self.kind in DATES | {"boolean"}):
            raise ValueError("Choose a supported format for this type.")
        if self.kind != "string" and (self.min_length is not None or self.max_length is not None
                                      or self.allowed or not self.case_sensitive):
            raise ValueError("Length and categories require a string.")
        if self.kind != "decimal" and (self.precision is not None or self.scale is not None):
            raise ValueError("Precision and scale require a decimal.")
        if (self.scale or 0) > (self.precision or 38):
            raise ValueError("Scale cannot exceed precision.")
        if (self.min_length or 0) > (self.max_length or 4096):
            raise ValueError("Minimum length exceeds maximum length.")
        if len(set(self.markers)) != len(self.markers) or any(
                s != self.normalize(s) for s in self.markers + self.allowed):
            raise ValueError("Remove duplicate markers and surrounding spaces when trimming.")
        if len(set(map(self.category, self.allowed))) != len(self.allowed):
            raise ValueError("Allowed values must be distinct under the selected case setting.")
        for value in self.allowed:
            if value in self.markers or string_errors(self, value, None):
                raise ValueError("Allowed values must satisfy length, format and missing rules.")
        if (self.exclude_min and not self.minimum) or (self.exclude_max and not self.maximum):
            raise ValueError("An exclusive boundary needs a value.")
        if self.minimum or self.maximum:
            if self.kind not in NUMERIC | DATES:
                raise ValueError("Ranges require numbers or dates.")
            try:
                low, high = self.bounds()
            except ValueError:
                raise ValueError("Enter bounds using the selected type and format.") from None
            if self.kind in DATES:
                domain = date if self.kind == "date" else datetime
                step = timedelta(days=1) if domain is date else timedelta(seconds=1)
                span = (high or domain.max) - (low or domain.min)
                possible = span >= step * (self.exclude_min + self.exclude_max)
            else:
                scale = self.scale if self.scale is not None else 38
                possible = numeric_range_possible(low, high, self.precision or 38,
                    scale if self.kind == "decimal" else 0, self.exclude_min, self.exclude_max)
            if not possible:
                raise ValueError("The selected range contains no permitted value.")
        return self

    def bounds(self):
        return tuple(self.parse(v) if v is not None else None for v in (self.minimum, self.maximum))


class Comparison(Strict):
    op: Literal["eq", "lt", "le", "gt", "ge", "sum"]
    columns: list[Index] = Field(min_length=2, max_length=9)


class Schema(Strict):
    # None preserves the exact pre-reconciliation representation. [] means full row.
    business_key: list[Index] | None = Field(None, max_length=64)
    columns: list[Column] = Field(min_length=1, max_length=64)
    comparisons: list[Comparison] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def compatible(self):
        key = self.business_key or []
        if len(set(key)) != len(key) or any(i >= len(self.columns) for i in key):
            raise ValueError("Choose distinct existing business key columns.")
        seen = set()
        successors = {}
        strict_edges = []
        for r in self.comparisons:
            ids = r.columns
            if len(set(ids)) != len(ids) or max(ids) >= len(self.columns):
                raise ValueError("Select distinct existing columns for each comparison.")
            kinds = {self.columns[i].kind for i in ids}
            if r.op == "sum":
                if not kinds <= NUMERIC or len(ids) < 3:
                    raise ValueError("A sum needs a numeric total and two to eight numeric components.")
                key = (r.op, ids[0], *sorted(ids[1:]))
            else:
                if len(ids) != 2 or not (kinds <= NUMERIC or len(kinds) == 1):
                    raise ValueError("Compare two columns of compatible types.")
                if r.op != "eq" and not kinds <= NUMERIC | DATES:
                    raise ValueError("Ordering needs numeric columns or matching temporal types.")
                # Normalize reversed comparisons into a graph of <= relationships.
                a, b = reversed(ids) if r.op in ("gt", "ge") else ids
                successors.setdefault(a, set()).add(b)
                if r.op == "eq":
                    successors.setdefault(b, set()).add(a)
                    key = ("eq", *sorted(ids))
                else:
                    strict = r.op in ("lt", "gt")
                    key = ("lt" if strict else "le", a, b)
                    if strict:
                        strict_edges.append((a, b))
            if key in seen:
                raise ValueError("Remove duplicate comparisons.")
            seen.add(key)
        # A non-strict cycle permits equality. A strict edge in a cycle cannot hold.
        for intermediate, targets in successors.items():
            for reachable in successors.values():
                if intermediate in reachable:
                    reachable.update(targets)
        if any(a in successors.get(b, ()) for a, b in strict_edges):
            raise ValueError("Conflicting comparisons. Check the order of the columns.")
        return self

    def check_draft(self):
        # New submission safeguards must never change replay of already frozen jobs.
        for i, column in enumerate(self.columns, 1):
            mandatory = column.required or i - 1 in (self.business_key or [])
            if (mandatory and column.kind == "boolean" and column.format == "1/0"
                    and {"0", "1"}.issubset(column.markers)):
                raise ValueError(f"Column {i}. Missing markers exclude both required Boolean values.")
        for i, rule in enumerate(self.comparisons, 1):
            if rule.op == "sum":
                continue
            a, b = (self.columns[j] for j in rule.columns)
            if rule.op in ("gt", "ge"):
                a, b = b, a
            pairs = [(a, b), (b, a)] if rule.op == "eq" else [(a, b)]
            for left, right in pairs:
                low, high = left.bounds()[0], right.bounds()[1]
                if low is None or high is None:
                    continue
                strict = rule.op in ("lt", "gt") or left.exclude_min or right.exclude_max
                if low > high or (low == high and strict):
                    raise ValueError(f"Comparison {i} cannot hold within the selected column bounds.")

    def stored(self):
        return self.model_dump(exclude={"business_key"} if self.business_key is None else set())

    def fingerprint(self):
        # The parser contract contributes to the digest. Worker build compatibility is separate.
        parsing = {k: v for k, v in SETTINGS.items() if k not in ("processor", "group")}
        return settings_digest({"parsing": parsing, "config": self.stored()})


def suggest(name, values):
    examples = list(dict.fromkeys(values))[:3]
    kind, fmt, reason = "string", None, ""
    label = re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower()
    if not values:
        reason = "No non-empty examples."
    elif re.search(r"(?:^|[^a-z])(id|identifier|uuid|sku|zip|postcode|code|phone|serial|account|ref|number)(?:$|[^a-z])", label):
        reason = "Possible identifier. Text preserves its spelling."
    elif any(re.fullmatch(r"[+-]?0[0-9]+(?:\.[0-9]+)?", v) for v in values):
        reason = "Leading zeros may be significant."
    elif any(re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}", v) for v in values):
        reason = "Date order is uncertain. Choose a date format explicitly."
    elif len(values) < 2:
        reason = "Only one populated example."
    elif set(values) <= {"0", "1"}:
        reason = "Could represent flags, quantities or codes."
    else:
        for candidate, pattern in [("boolean", "true/false"), ("integer", None), ("decimal", None),
                                   ("date", "YYYY-MM-DD"), ("datetime", FORMATS["datetime"][0]),
                                   ("datetime", FORMATS["datetime"][1])]:
            try:
                for v in values:
                    interpret(v, candidate, pattern)
            except ValueError:
                continue
            if candidate == "integer" and (any(len(v) > 12 for v in values) or
                    (len(set(values)) == len(values) and all(v.isdigit() for v in values)
                     and len({len(v) for v in values}) == 1 and len(values[0]) >= 4)):
                reason = "Distinct fixed-width or long numbers may be identifiers."
            else:
                kind, fmt = candidate, pattern
                if kind == "decimal":
                    reason = "The sample includes decimal notation. Choose Integer for whole numbers only."
            break
        else:
            if any(re.match(r"^[+-]?\d|^(?:yes|no|true|false)$", v, re.I) for v in values):
                reason = "Mixed or ambiguous values. Review the type."
    return {"name": name, "kind": kind, "format": fmt, "examples": examples, "reason": reason}


def infer(raw, adapter=records):
    reader = adapter(raw)
    header = next(reader)
    sample = list(islice(reader, 200))
    complete = [row for row in sample if len(row) == len(header)]
    return {"sample_size": len(sample), "skipped": len(sample) - len(complete),
            "suggestions": [suggest(name, [r[i] for r in complete if r[i] != ""])
                            for i, name in enumerate(header)]}


def string_errors(c, text, allowed):
    errors = []
    if len(text) < (c.min_length or 0):
        errors.append("TOO_SHORT")
    if len(text) > (c.max_length or 4096):
        errors.append("TOO_LONG")
    if allowed and c.category(text) not in allowed:
        errors.append("NOT_ALLOWED")
    if c.format and not re.fullmatch("[0-9]+" if c.format == "digits" else "[A-Za-z0-9]+", text):
        errors.append("FORMAT")
    return errors


def check_field(c, value, bounds, allowed):
    if c.kind == "string":
        return string_errors(c, value, allowed)
    errors = []
    low, high = bounds
    if low is not None and (value < low or (c.exclude_min and value == low)):
        errors.append("MINIMUM")
    if high is not None and (value > high or (c.exclude_max and value == high)):
        errors.append("MAXIMUM")
    if c.kind == "decimal":
        digits = value.as_tuple()
        if c.precision and len(digits.digits) > c.precision:
            errors.append("PRECISION")
        if c.scale is not None and -digits.exponent > c.scale:
            errors.append("SCALE")
    return errors


OPERATORS = {"eq": "=", "lt": "<", "le": "≤", "gt": ">", "ge": "≥", "sum": "="}


def matches(op, values):
    left, right = values[:2]
    if op == "sum":
        with localcontext() as ctx:
            ctx.prec = 90  # 38 integral + 38 fractional digits and carry for eight operands
            return left == sum(values[1:])
    if op == "eq":
        return left == right
    return {"lt": left < right, "le": left <= right, "gt": left > right, "ge": left >= right}[op]


class Validator:
    """Compile settings once per job. Keys point into a compact explanation dictionary."""

    def __init__(self, config):
        self.config = config
        self.width = len(config.columns)
        self.key = set(config.business_key or [])
        self.fields = [(c, c.bounds(), {c.category(x) for x in c.allowed}) for c in config.columns]
        self.rules = {}
        self.define("row", "WIDTH", [], f"Expected {self.width} fields. Check separators and quoting.")
        for i, c in enumerate(config.columns):
            entries = [
                (i in self.key, "MISSING_KEY", "Supply this mandatory business key component."),
                (c.required and i not in self.key, "REQUIRED", "A value is required. Supply a non-missing value."),
                (c.kind != "string", "INVALID_" + c.kind.upper(),
                 f"Use a valid {c.kind} ({c.format or 'plain notation, up to 38 digits'})."),
                (c.minimum, "MINIMUM", f"Use a value {'>' if c.exclude_min else '≥'} {c.minimum}."),
                (c.maximum, "MAXIMUM", f"Use a value {'<' if c.exclude_max else '≤'} {c.maximum}."),
                (c.precision, "PRECISION", f"Use at most {c.precision} significant digits."),
                (c.scale is not None, "SCALE", f"Use at most {c.scale} fractional digits."),
                (c.min_length, "TOO_SHORT", f"Use at least {c.min_length} characters."),
                (c.max_length, "TOO_LONG", f"Use at most {c.max_length} characters."),
                (c.allowed, "NOT_ALLOWED", "Choose one of the allowed values in the schema."),
                (c.kind == "string" and c.format, "FORMAT", f"Use the ASCII {c.format} format."),
            ]
            for enabled, code, message in entries:
                if enabled:
                    self.define(f"c{i}", code, [i], message)
        for i, rule in enumerate(config.comparisons):
            names = [config.columns[j].name for j in rule.columns]
            expected = f"{names[0]} {OPERATORS[rule.op]} " + " + ".join(names[1:])
            self.define(f"x{i}", rule.op.upper(), rule.columns, "Check that " + expected + ".")

    def define(self, prefix, code, columns, message):
        self.rules[prefix + "." + code] = dict(code=code, columns=columns, message=message)

    def evaluate(self, fields):
        if len(fields) != self.width:
            return ["row.WIDTH"], []
        values = []
        errors, missing = [], []
        for i, (c, bounds, allowed) in enumerate(self.fields):
            text = c.normalize(fields[i])
            if not text or text in c.markers:
                missing.append(i)
                if i in self.key:
                    errors.append(f"c{i}.MISSING_KEY")
                elif c.required:
                    errors.append(f"c{i}.REQUIRED")
                values.append(None)
                continue
            try:
                value = c.parse(text)
            except ValueError:
                errors.append(f"c{i}.INVALID_{c.kind.upper()}")
                values.append(None)
                continue
            failures = check_field(c, value, bounds, allowed)
            errors.extend(f"c{i}.{code}" for code in failures)
            values.append(None if failures else value)
        for i, rule in enumerate(self.config.comparisons):
            operands = [values[j] for j in rule.columns]
            if None not in operands and not matches(rule.op, operands):
                errors.append(f"x{i}.{rule.op.upper()}")
        return errors, missing

    def group(self, rows):
        profile = {"missing": [0] * self.width, "invalid_by_column": [0] * self.width, "counts": {}}
        findings = []
        for row in rows:
            keys, missing = self.evaluate(row["fields"])
            row["outcome"] = "invalid" if keys else "valid"
            for index in missing:
                profile["missing"][index] += 1
            if keys:
                affected = set()
                for key in keys:
                    profile["counts"][key] = profile["counts"].get(key, 0) + 1
                    affected.update(self.rules[key]["columns"])
                for index in affected:
                    profile["invalid_by_column"][index] += 1
                findings.append({k: row[k] for k in ("import_id", "workspace_id", "ordinal", "valid_from")}
                                | {"keys": keys})
        return findings, profile
