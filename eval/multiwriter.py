# SPDX-License-Identifier: MIT
"""Exercise real local writes, same-key contention and resumed queries from separate processes."""

import argparse
import json
import multiprocessing
import platform
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from history_load import stats

from cueatlas.atlas import Atlas, AtlasError, VersionGate
from cueatlas.discovery import digest
from cueatlas.learning import Learning
from cueatlas.model import Cue


def fixture_key(i):
    return "ACT-" + digest([f"Perform method {i}", f"Result {i} verified"])


def seed(atlas, count):
    learn = Learning(atlas)
    start = learn.observe("seed", 1, "Compare", "Done", "Verified", "Compare output")[
        "cue"
    ]
    for work, tag in (("seed", "reject_file"), ("partial", "keep_rows")):
        if work != "seed":
            learn.observe(work, 1, "Compare", None, "Verified", cue=start)
        learn.observe(
            work,
            2,
            tag,
            f"Applied {tag}",
            "Verified",
            f"Apply {tag}",
            distinct=True,
            outcome=tag,
        )
        learn.publish(work, 2, tag, "Verified")

    def prepare(_):
        return [
            (
                Cue(
                    key=fixture_key(i),
                    version=1,
                    summary=f"Method {i}",
                    body=f"Perform method {i}",
                    learned_criterion=f"Result {i} verified",
                ),
                0,
            )
            for i in range(count)
        ], None

    VersionGate(atlas).transaction(prepare, "Seed distinct synthetic methods")


def worker(root, lane, writers, count, writes, barrier):
    learn = Learning(Atlas(root))
    work = "reader-" + str(lane)
    expected = "reject_file" if lane % 2 else "keep_rows"
    barrier.wait(timeout=60)
    try:
        learn.reinforce(fixture_key(0), 1, f"Contended method {lane}", "Race")
        won = True
    except AtlasError as error:
        if "version conflict" not in str(error):
            raise
        won = False
    writes_ms, reads_ms = [], []
    owned = range(1 + lane, count, writers)
    for i in range(writes):
        key = fixture_key(owned[i % len(owned)])
        begin = time.perf_counter()
        learn.reinforce(
            key, 1 + i // len(owned), f"Verified variant {lane} {i}", f"Writer {lane}"
        )
        writes_ms.append((time.perf_counter() - begin) * 1000)
        begin = time.perf_counter()
        page = learn.show(work)["continuations"]
        reads_ms.append((time.perf_counter() - begin) * 1000)
        assert (
            page["status"] == "matched"
            and page["total"] == 1
            and page["options"][0]["next_step"]["outcome"] == expected
        )
    return won, writes_ms, reads_ms


def run(count, writers, writes):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        atlas = Atlas(root)
        atlas.init()
        seed(atlas, count)
        learn = Learning(atlas)
        start = learn.show("seed")["steps"][0]["cues"][0][2:-2]
        for lane in range(writers):
            learn.observe(
                f"reader-{lane}",
                1,
                "Compare",
                None,
                "Verified",
                cue=start,
                required_outcome="reject_file" if lane % 2 else "keep_rows",
            )
        before = len(atlas.events())
        ctx = multiprocessing.get_context("spawn")
        with (
            ctx.Manager() as manager,
            ProcessPoolExecutor(writers, mp_context=ctx) as pool,
        ):
            barrier = manager.Barrier(writers)
            jobs = [
                pool.submit(worker, root, lane, writers, count, writes, barrier)
                for lane in range(writers)
            ]
            results = [job.result(timeout=180) for job in jobs]
        wins = sum(won for won, _, _ in results)
        assert wins == 1
        current = atlas.snapshot(history=True)
        assert current[fixture_key(0)].version == 2
        for lane in range(writers):
            owned = range(1 + lane, count, writers)
            n, extra = divmod(writes, len(owned))
            for i, k in enumerate(owned):
                assert current[fixture_key(k)].version == 1 + n + (i < extra)
        committed = len(atlas.events()) - before
        assert committed == 1 + writes * writers
        return {
            "os": platform.system(),
            "python": platform.python_version(),
            "seed_methods": count,
            "writer_processes": writers,
            "updates_per_writer": writes,
            "contested_winners": wins,
            "contested_conflicts": writers - wins,
            "committed_updates": committed,
            "verified_reads": writes * writers,
            "write": stats([x for _, w, _ in results for x in w]),
            "read": stats([x for _, _, r in results for x in r]),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--methods", type=int, default=257)
    parser.add_argument("--writers", type=int, default=4)
    parser.add_argument("--writes", type=int, default=64)
    args = parser.parse_args()
    if args.writers < 2 or args.methods <= args.writers or args.writes < 1:
        parser.error(
            "require at least two writers, more methods than writers, and positive writes"
        )
    print(json.dumps(run(args.methods, args.writers, args.writes)))
