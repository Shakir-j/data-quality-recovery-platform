"""Small, pinned public archives and split-before-corruption reference populations."""
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np

from app.varieties import CLASSES, MEMBER, SEED, SHA, SHAPE, read_beans

SOURCES = {
    "beans": ("602/dry+bean+dataset", MEMBER, SHA),
    "energy": ("374/appliances+energy+prediction", "energydata_complete.csv",
               "2fccf354445d886e7917620b0195db1f3e3e34d5a067a93b844694a4c561255a"),
}
LIMIT = 18_000_000


def archive(cache: Path, name: str):
    slug, member, digest = SOURCES[name]
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / (name + ".zip")
    cached = path.exists()
    if path.is_symlink() or (cached and path.stat().st_size > LIMIT):
        raise ValueError("Unsupported cache entry")
    if cached:
        raw = path.read_bytes()
    else:
        with urlopen(f"https://archive.ics.uci.edu/static/public/{slug}.zip", timeout=45) as stream:
            raw = stream.read(LIMIT+1)
    if len(raw) > LIMIT or sha256(raw).hexdigest() != digest:
        raise ValueError(f"Check {name} source digest before using this file")
    if not cached:
        with path.open("xb") as out:
            out.write(raw)
    # Open only the pinned member, never extract paths from the archive.
    with ZipFile(BytesIO(raw)) as z, z.open(member) as source, TextIOWrapper(source, encoding="utf-8") as text:
        yield from text


def beans(cache):
    return read_beans(archive(cache, "beans"))


def time_split(days):
    """Whole chronological days with one excluded day before each later partition."""
    if len(days) < 30 or np.any(np.diff(days) < 0):
        raise ValueError("Expected ordered days")
    span = int(days[-1] - days[0] + 1)
    if span < 15:
        raise ValueError("Too few days")
    a, b = days[0] + int(.6*span), days[0] + int(.8*span)
    return tuple(np.flatnonzero(m) for m in (days < a, (days > a) & (days < b), days > b))


def energy(cache):
    reader = csv.DictReader(archive(cache, "energy"))
    x, groups, days = [], [], []
    previous = None
    for row in reader:
        when = datetime.fromisoformat(row["date"])
        if previous and when - previous != timedelta(minutes=10):
            raise ValueError("Unexpected sensor cadence")
        previous = when
        days.append(when.toordinal())
        groups.append(f"{when.hour//6}-{'weekend' if when.weekday() >= 5 else 'weekday'}")
        x.append([float(row[k]) for k in ("Appliances", "T1", "RH_1")])
    x, groups = np.asarray(x), np.asarray(groups)
    if len(x) != 19735 or not np.isfinite(x).all():
        raise ValueError("Unexpected energy observations")
    return tuple((x[i], groups[i]) for i in time_split(np.asarray(days)))


def parcels():
    """Clean synthetic operations, including real peaks, drift and a new mix of services."""
    rng = np.random.default_rng(SEED)
    days = np.repeat(np.arange(120), 50)
    channel = np.where(rng.random(days.size) < np.where(days < 90, .18, .42), "bulk", "small")
    channel[::631] = "express"
    bulk = channel == "bulk"
    units = rng.poisson(np.where(bulk, 24, 5)) + 1
    mass = units * rng.lognormal(np.where(bulk, .7, -.4), .15)
    minutes = (3 + units*1.7 + mass*.2)*rng.lognormal(0, .14, len(days))*(1+days/500)
    peaks = np.arange(len(days)) % 53 == 0
    minutes[peaks] *= 2.4
    mass[::47] = np.nan
    x = np.column_stack((units, mass, minutes))
    return tuple((x[i], channel[i], peaks[i]) for i in time_split(days))
