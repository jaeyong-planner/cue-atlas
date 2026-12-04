# SPDX-License-Identifier: MIT
"""Measure real, fsynced gate writes and context queries with accumulated revisions."""

import argparse
import hashlib
import json
import math
import platform
import statistics
import tempfile
import time
from pathlib import Path

from cueatlas.atlas import Atlas, VersionGate, encode
from cueatlas.discovery import card
from cueatlas.learning import Learning
from cueatlas.model import Cue


def revision(version):
    return Cue(
        key="HISTORY", version=version, summary="Sample", body=f"Revision {version}"
    )


def seed(atlas, previous, target):
    # In a private temporary atlas, materialize every immutable historical document
    # and ledger row. Fixture creation skips fsync; all timed writes use VersionGate.
    history = atlas.root / "history"
    with atlas.path("gate.log").open("ab") as ledger:
        for version in range(previous + 1, target + 1):
            doc = revision(version)
            raw = encode(doc)
            (history / f"HISTORY.v{version}.md").write_bytes(raw)
            event = {
                "key": doc.key,
                "version": version,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "card": card(doc),
                "evidence": "Synthetic history",
            }
            ledger.write((json.dumps(event) + "\n").encode())


def stats(samples):
    return {
        "median_ms": round(statistics.median(samples), 2),
        "p95_ms": round(sorted(samples)[math.ceil(0.95 * len(samples)) - 1], 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=int, nargs="+", default=[1000, 10000, 100000])
    parser.add_argument("--samples", type=int, default=10)
    args = parser.parse_args()
    if args.samples < 1 or any(n < 10 for n in args.events):
        parser.error("use positive sample counts and at least ten ledger events")
    results = []
    with tempfile.TemporaryDirectory() as folder:
        atlas = Atlas(Path(folder))
        atlas.init()
        learning = Learning(atlas)
        start = learning.observe(
            "seed", 1, "Compare", "Compared", "Checked", "Compare results"
        )["cue"]
        learning.observe(
            "seed",
            2,
            "Report",
            "Reported",
            "Checked",
            "Report results",
            outcome="report",
            distinct=True,
        )
        learning.publish("seed", 2, "Example", "Checked")
        learning.observe("live", 1, "Compare", None, "Checked", cue=start)
        base = len(atlas.events())
        previous = 0
        for count in args.events:
            target = count - base
            if target < previous:
                parser.error("checkpoints must increase beyond preceding samples")
            seed(atlas, previous, target)
            gate = VersionGate(atlas)
            read_times, write_times = [], []
            initial_bytes = atlas.path("gate.log").stat().st_size
            for i in range(args.samples):
                t = time.perf_counter()
                options = learning.show("live", required_outcome="report")[
                    "continuations"
                ]
                read_times.append((time.perf_counter() - t) * 1000)
                assert options["total"] == 1
                t = time.perf_counter()
                gate.record(
                    revision(target + i + 1),
                    expected=target + i,
                    evidence="Timed write",
                )
                write_times.append((time.perf_counter() - t) * 1000)
            previous = target + args.samples
            assert Atlas(atlas.root).documents()["HISTORY"].version == previous
            result = {
                "events_before": count,
                "ledger_bytes_before": initial_bytes,
                "query": stats(read_times),
                "write": stats(write_times),
            }
            print(json.dumps(result), flush=True)
            results.append(result)
    print(
        json.dumps(
            {
                "os": platform.system(),
                "python": platform.python_version(),
                "samples_per_size": args.samples,
                "results": results,
            }
        )
    )


if __name__ == "__main__":
    main()
