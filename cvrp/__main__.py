"""Run the application solver locally from the command line."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .model import parse_vrp
from .solver import DEFAULT_SECONDS, DEFAULT_SEED, solve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance", type=Path)
    parser.add_argument("--capacity", type=int)
    parser.add_argument("--fleet-limit", type=int)
    parser.add_argument("--seconds", type=float, default=DEFAULT_SECONDS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    try:
        instance = parse_vrp(args.instance.read_text(encoding="utf-8-sig"), args.instance.name)
        result = solve(instance, capacity=args.capacity, fleet_limit=args.fleet_limit,
                       seconds=args.seconds, seed=args.seed)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(asdict(result), indent=2))
    return 0 if result.status == "feasible" else 1


if __name__ == "__main__":
    raise SystemExit(main())
