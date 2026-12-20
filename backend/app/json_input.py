"""Flat JSON adapter. Preserve submitted bytes, numeric spelling and scalar provenance."""
import json
import re

from .csv_input import (GROUP, MAX_BYTES, MAX_COLUMNS, MAX_FIELD, MAX_RECORD, MAX_ROWS,
                        PREVIEW, InvalidCSV, settings_digest)

SETTINGS = dict(parser="flat-json-v1", encoding="utf-8-sig", processor="reconciliation-v1",
                group=GROUP, max_columns=MAX_COLUMNS, max_field=MAX_FIELD,
                max_record=MAX_RECORD, max_rows=MAX_ROWS, order="first-object")
SPACE = re.compile(r"[ \t\r\n]*")
UNSAFE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


class InvalidJSON(InvalidCSV):
    pass


class Row(list):
    def __init__(self):
        super().__init__()
        self.value_types = []


class Number(str):
    """A JSON number token, never converted through float."""


def numeric(token):
    if "e" in token.lower() or len(token.lstrip("-").replace(".", "")) > 38:
        raise InvalidJSON("Use plain JSON numbers with up to 38 digits. Quote longer identifiers.")
    return Number(token)


def reject_constant(_):
    raise InvalidJSON("Use finite numbers. NaN and infinity are unsupported.")


def unique(pairs):
    if len(pairs) > MAX_COLUMNS:
        raise InvalidJSON("Use at most 64 properties per record.")
    result = {}
    labels = set()
    for name, value in pairs:
        key = name.strip().casefold()
        if not key or len(name) > 128 or UNSAFE.search(name):
            raise InvalidJSON("Use nonblank property names of at most 128 characters.")
        if key in labels:
            raise InvalidJSON("Duplicate property name. Use unique names, including after trimming and case folding.")
        labels.add(key)
        result[name] = value
    return result


def objects(text):
    # Bound each object before decoding. Strings may contain escaped braces or quotes.
    pos = SPACE.match(text).end()
    batch = text.startswith("[", pos)
    if batch:
        pos = SPACE.match(text, pos+1).end()
        if text.startswith("]", pos):
            raise InvalidJSON("The JSON batch must contain at least one object.")
    for n in range(1, MAX_ROWS+2):
        if n > MAX_ROWS:
            raise InvalidJSON("Use at most 10,000 JSON records.")
        if not text.startswith("{", pos):
            raise InvalidJSON(f"Expected a flat JSON object at record {n}.")
        quoted = escaped = False
        for end in range(pos+1, min(pos+MAX_RECORD, len(text))):
            char = text[end]
            if escaped:
                escaped = False
            elif char == "\\" and quoted:
                escaped = True
            elif char == '"':
                quoted = not quoted
            elif not quoted:
                if char in "[{":
                    raise InvalidJSON(f"Nested values are unsupported in record {n}.")
                if char == "}":
                    break
        else:
            raise InvalidJSON(f"Check record {n} for malformed JSON or more than 32,768 characters.")
        try:
            yield json.loads(text[pos:end+1], parse_int=numeric, parse_float=numeric,
                             parse_constant=reject_constant, object_pairs_hook=unique)
        except json.JSONDecodeError:
            raise InvalidJSON(f"Malformed JSON in record {n}. Check quotes and separators.") from None
        pos = SPACE.match(text, end+1).end()
        if batch and text.startswith(",", pos):
            pos = SPACE.match(text, pos+1).end()
            continue
        if batch:
            if not text.startswith("]", pos):
                raise InvalidJSON("Expected a comma or closing bracket after a JSON record.")
            pos = SPACE.match(text, pos+1).end()
        if pos != len(text):
            raise InvalidJSON("Unexpected data after JSON. Use one object or one array.")
        return


def records(data):
    if len(data) > MAX_BYTES:
        raise InvalidJSON("The file exceeds 4 MiB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidJSON("Use UTF-8 JSON.") from None
    for n, obj in enumerate(objects(text), 1):
        if n == 1:
            if not obj:
                raise InvalidJSON("The first object must define at least one property.")
            columns = list(obj)
            allowed = set(columns)
            yield columns
        if not obj.keys() <= allowed:
            raise InvalidJSON(f"Unexpected property in record {n}. Define all columns in the first object.")
        row = Row()
        for name in columns:
            value = obj.get(name)
            if value is None:
                kind, value = ("null" if name in obj else "missing"), ""
            elif isinstance(value, bool):
                kind, value = "boolean", str(value).lower()
            elif isinstance(value, Number):
                kind, value = "number", str(value)
            else:
                kind = "string"
            if len(value) > MAX_FIELD or UNSAFE.search(value):
                raise InvalidJSON(f"Check record {n} for unsupported characters or a field over 4,096 characters.")
            row.append(value)
            row.value_types.append(kind)
        yield row


def inspect(data):
    reader = records(data)
    columns = next(reader)
    preview = []
    for total, row in enumerate(reader, 1):
        if total <= PREVIEW:
            preview.append(list(row))
    return columns, preview, total


def config_digest(schema, parser):
    if parser == SETTINGS["parser"]:
        return settings_digest({"parsing": SETTINGS, "config": schema.stored()})
    return schema.fingerprint()
