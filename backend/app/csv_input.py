"""The same lossless dialect and limits apply to preview and every replay."""
import csv
import hashlib
from io import StringIO
import json
import re
import unicodedata

MAX_BYTES = 4 * 1024 * 1024
CHUNK = 256 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 64
MAX_FIELD = 4096
MAX_RECORD = 32768
PREVIEW = 8
GROUP = 250
SETTINGS = {"parser": "csv-v1", "encoding": "utf-8-sig", "separator": ",",
            "header": True, "group": GROUP, "processor": "structure-v1",
            "max_columns": MAX_COLUMNS, "max_field": MAX_FIELD,
            "max_record": MAX_RECORD, "max_rows": MAX_ROWS}


class InvalidCSV(ValueError):
    """Safe messages only. Do not include submitted data."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def settings_digest(settings):
    return digest(json.dumps(settings, sort_keys=True, separators=(",", ":")).encode())


def check_name(name: str, extension=".csv"):
    if (not name.lower().endswith(extension) or not name[:-len(extension)].strip(" .")
            or len(name) > 128 or re.search(r'[\\/:*?"<>|]', name)
            or any(unicodedata.category(c).startswith("C") for c in name)):
        raise InvalidCSV(f"Choose a {extension} filename without paths or control characters.")


def records(data: bytes):
    if len(data) > MAX_BYTES:
        raise InvalidCSV("The file exceeds 4 MiB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidCSV("Save the file as UTF-8 before uploading.") from None
    if not text.strip():
        raise InvalidCSV("The file is empty.")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text):
        raise InvalidCSV("Unsupported control character or binary data.")

    # Bound a logical record before csv.reader can allocate a list for every comma.
    # Strict reader alone accepts stray quotes in unquoted fields.
    def lines():
        nonlocal length
        for line in stream:
            length += len(line)
            if length > MAX_RECORD:
                raise InvalidCSV("A logical record exceeds 32,768 characters.")
            yield line

    stream = StringIO(text, newline="")
    length = 0
    start = 0
    try:
        for index, row in enumerate(csv.reader(lines(), strict=True)):
            if index > MAX_ROWS:
                raise InvalidCSV("The file exceeds 10,000 data records.")
            if len(row) > MAX_COLUMNS or any(len(field) > MAX_FIELD for field in row):
                raise InvalidCSV("Use at most 64 fields per record and 4,096 characters per field.")
            if '"' in text[start:start + length]:
                raw = text[start:start + length].rstrip("\r\n")
                if not DIALECT.fullmatch(raw):
                    raise InvalidCSV(f"Invalid quoting in logical record {index + 1} including header.")
            start += length
            length = 0
            if index == 0:
                labels = {value.strip().casefold() for value in row}
                if not row or "" in labels or len(labels) != len(row):
                    raise InvalidCSV("Use a header with unique, non-empty column names.")
                if any(len(v) > 128 for v in row):
                    raise InvalidCSV("Column names must be at most 128 characters.")
            yield row
    except csv.Error:
        raise InvalidCSV("Malformed CSV. Check quoting and record boundaries.") from None


# Quoted fields allow doubled quotes, embedded separators and newlines.
FIELD = r'(?:"(?:[^"]|"")*"|[^,"\r\n]*)'
DIALECT = re.compile(FIELD + "(?:," + FIELD + ")*")


def inspect_csv(data):
    reader = records(data)
    columns = next(reader)
    preview = []
    total = 0
    for total, row in enumerate(reader, 1):
        if total <= PREVIEW:
            preview.append(row)
    if total == 0:
        raise InvalidCSV("Include at least one data record after the header.")
    return columns, preview, total


def spreadsheet_cell(value: str) -> str:
    # Quote via csv.writer as well. Quoting alone does not disable formulas.
    stripped = re.sub(r"^[\s\ufeff\u200b-\u200f\u202a-\u202e\u2060-\u206f]+", "", value)
    if value.startswith(("\t", "\r", "\n")) or stripped.startswith(tuple("=+-@＝＋－＠")):
        return "'" + value
    return value
