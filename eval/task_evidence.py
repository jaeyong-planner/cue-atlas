# SPDX-License-Identifier: MIT
"""Compare each proposed Cue and its exact source range with annotated tasks."""


def expected_tasks(request, labels, boundaries):
    starts = [0]
    for marker in boundaries:
        start = request.index(marker, starts[-1] + 1)
        if request.find(marker, start + 1) != -1:
            raise ValueError("task boundary marker is ambiguous")
        starts.append(start)
    return [
        {
            "span": [start, end],
            "selected": label,
            "status": "ready" if label is not None else "no_match",
        }
        for start, end, label in zip(
            starts, starts[1:] + [len(request)], labels, strict=True
        )
    ]


def actual_tasks(card, request, names):
    result = []
    cursor = 0
    for task in card.get("tasks", [card]):
        spans = task["source_spans"] if "tasks" in card else [[0, len(request)]]
        start = cursor
        for left, right in spans:
            if left != cursor or not left < right <= len(request):
                raise ValueError("invalid task source coverage")
            cursor = right
        if cursor == start:
            raise ValueError("task has no source")
        result.append(
            {
                "span": [start, cursor],
                "selected": names.get((task.get("workflow"), task.get("cue"))),
                "status": task["status"],
            }
        )
    if cursor != len(request):
        raise ValueError("incomplete task source coverage")
    return result


def handoff_gold(dataset, case, request, expected):
    labels = dataset.get("task_labels", {}).get(str(case), [expected])
    boundaries = dataset.get("task_boundaries", {}).get(str(case), [])
    return expected_tasks(request, labels, boundaries)
