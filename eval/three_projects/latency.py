# SPDX-License-Identifier: MIT
"""Report nearest-rank p95 in milliseconds. Count each invalid JSON line."""

import json
import sys


def summarize(lines):
    times = []
    rejected = 0
    for line in lines:
        try:
            row = json.loads(line)
            value = row.get("ms") if isinstance(row, dict) else None
            if type(value) is not int or value < 0:
                raise ValueError("expected a nonnegative integer")
            times.append(value)
        except ValueError:
            rejected += 1
    times.sort()
    rank = (95 * len(times) + 99) // 100
    return {
        "valid": len(times),
        "rejected": rejected,
        "p95_ms": times[rank - 1] if rank else None,
    }


if __name__ == "__main__":
    print(json.dumps(summarize(sys.stdin)))
