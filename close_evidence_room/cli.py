import argparse
import json
import sys
from .core import evaluate


def unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("duplicate key")
        obj[k] = v
    return obj


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline period-close evidence preview")
    parser.add_argument("snapshot")
    args = parser.parse_args(argv)
    try:
        with open(args.snapshot, "rb") as stream:
            data = stream.read(4_000_001)
        if len(data) > 4_000_000:
            raise ValueError("oversized snapshot")
        result = evaluate(json.loads(data.decode("utf-8"), object_pairs_hook=unique))
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        print("invalid snapshot", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0
