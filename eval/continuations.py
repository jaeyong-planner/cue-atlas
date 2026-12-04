# SPDX-License-Identifier: MIT
"""Measure work-context reads with many published two-step workflows sharing a first Cue."""

import argparse
import math
import statistics
import tempfile
import time
from collections import Counter
from pathlib import Path

from cueatlas.atlas import Atlas, VersionGate
from cueatlas.discovery import digest, step_tokens
from cueatlas.learning import Learning
from cueatlas.model import Cue, Route, Step, Task


def populate(atlas, count):
    # Use one gate transaction for fixture setup; measure only the normal read path.
    def prepare(current):
        changes = [
            (Cue(key="START", version=1, summary="Start", body="Check start"), 0)
        ]
        for i in range(count):
            end = f"END-{i}"
            steps = [
                Step(title=key, criterion="Done", cues=["[[" + key + "]]"])
                for key in ("START", end)
            ]
            token = digest(step_tokens(steps, [1, 1]))
            workflow, route, task = (p + token for p in ("WF-", "PT-", "TASK-"))
            fields = {"version": 1, "summary": f"Workflow {i}"}
            changes.extend(
                [
                    (Cue(key=end, version=1, summary=end, body="Check end"), 0),
                    (
                        Cue(key=workflow, body=f"1. [[START]]\n2. [[{end}]]", **fields),
                        0,
                    ),
                    (Route(key=route, steps=steps, **fields), 0),
                    (Task(key=task, routes=[route], origins=[workflow], **fields), 0),
                ]
            )
        return changes, None

    VersionGate(atlas).transaction(prepare, "Synthetic read benchmark")
    Learning(atlas).observe("live", 1, "Start", "Done", "Checked", cue="START")


def measure(root, count, samples):
    atlas = Atlas(root)
    atlas.init()
    populate(atlas, count)
    learning = Learning(atlas)
    read = atlas.read
    reads = Counter()

    def counted(event):
        reads[event["key"].split("-")[0]] += 1
        return read(event)

    atlas.read = counted
    latency = []
    for _ in range(samples):
        begin = time.perf_counter()
        page = learning.show("live", limit=1)["continuations"]
        latency.append(1000 * (time.perf_counter() - begin))
        assert page["total"] == count and len(page["options"]) == 1
    return (
        reads["PT"] / samples,
        statistics.median(latency),
        sorted(latency)[math.ceil(0.95 * samples) - 1],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflows", type=int, nargs="+", default=[32, 256])
    parser.add_argument("--samples", type=int, default=40)
    args = parser.parse_args()
    if min(*args.workflows, args.samples) < 1:
        parser.error("counts must be positive")
    for count in args.workflows:
        with tempfile.TemporaryDirectory() as folder:
            reads, p50, p95 = measure(Path(folder), count, args.samples)
        print(
            f"workflows={count} samples={args.samples} route_reads={reads:g} p50_ms={p50:.2f} p95_ms={p95:.2f}"
        )
