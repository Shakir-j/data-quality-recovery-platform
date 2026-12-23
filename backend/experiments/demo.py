"""Export only the 24 masked public observations and matching template."""
import argparse
import json
from pathlib import Path

from app.bean_demo import CONFIG, csv_bytes, sample
from .sources import beans


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    _, (validation, _), _ = beans(args.cache)
    _, fields = sample(validation)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output/"bean-demo.csv").open("xb") as f:
        f.write(csv_bytes(fields))
    template = dict(format="rules-v1", name="Dry Bean", version=1, config=CONFIG)
    with (args.output/"bean-rules.json").open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(template, indent=2)+"\n")


if __name__ == "__main__":
    main()
