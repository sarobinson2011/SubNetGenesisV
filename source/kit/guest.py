"""Deterministic FIFO simulator. All jobs arrive together at tick zero."""
from collections import deque


def simulate(truth, jobs):
    rule, premium, late, active, mode, distinct_delay = truth
    pending = deque(jobs)
    tick = 0
    previous = None
    completions = []
    while pending:
        kind = pending.popleft()
        position = len(completions) + 1
        if position == 3:
            tick += late
            if distinct_delay and len(set(jobs[:3])) == 3:
                tick += 1
        tick += 1
        if kind == 0:
            tick += rule
        if kind == active:
            if (mode in ("original", "relocate")
                    or (mode == "repeat" and previous == active)
                    or (mode == "third" and position == 3)):
                tick += premium
        completions.append(tick)
        previous = kind
    return completions


def observe(truth, probe):
    kind, count = probe
    return simulate(truth, [kind] * count)[-1]
