#!/usr/bin/env python3
"""Independent Genesis V replay using an explicit FIFO service clock."""

import hashlib
import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path


KINDS = range(5)
PROFILES = {"wide": (1, 2, 3), "short": (1, 2)}
WORLDS = {f"W{i:02d}": "short" if i in (2, 8) else "wide" for i in range(1, 9)}
PROBLEM = {
    "challenge_jobs": 3, "detect_budget": 2, "holdout_jobs": 4,
    "kinds": list(KINDS), "late": [0, 1], "premium": [1, 2],
    "profiles": PROFILES, "repair_budget": 4, "rules": [0, 1, 2, 3],
    "version": "sg5-1", "worlds": WORLDS,
}
TESTS = tuple(itertools.product(KINDS, repeat=4))
ORDERS = sorted(set(itertools.permutations((0, 1, 1, 2))))
ARMS = ("baseline", "revision")
EDITS = {"relocate", "repeat", "third"}
FIELDS = ("forecast", "coverage", "exact", "set_size", "decisions", "correct_decisions")
TARGETS = {
    "baseline": (1875, 1875, 1250, 2500, 2, 2),
    "revision": (3750, 3750, 2500, 5000, 4, 4),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def wire(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_file(path, expected):
    require(path.is_file() and not path.is_symlink(), f"invalid file {path}")
    require(path.read_bytes() == expected, f"evidence mismatch in {path.name}")


def read_seed(path, vm):
    require(re.fullmatch(r"sg5-[a-f0-9]{14}", vm), "invalid VM name")
    data = path.read_bytes()
    obj = json.loads(data.decode("ascii"))
    require(type(obj) is dict and type(obj.get("seed")) is str, "invalid schedule")
    seed = obj["seed"]
    require(re.fullmatch("[0-9a-f]{64}", seed), "invalid seed")
    # Exact reconstruction also rejects duplicate keys, extra fields and alternate encodings.
    require(data == wire({"run_id": vm, "seed": seed}), "schedule mismatch")
    return seed


def truth(seed, vm, world):
    key = f"{seed}:{vm}:{world}".encode("ascii")
    x = int.from_bytes(hashlib.sha256(key).digest(), "big")
    r, p, late = (x >> 2) & 3, 1 + ((x >> 1) & 1), x & 1
    a, mode = r + 1, "original"
    if world in ("W03", "W06"):
        step = 1 if world == "W03" else 3
        a, mode = 1 + (r + step) % 4, "relocate"
    elif world == "W04":
        p, mode = 1, "repeat"
    elif world == "W05":
        p, mode = 2, "third"
    elif world == "W07":
        p = 3
    elif world == "W08":
        mode = "repeat"
    return r, p, late, a, mode


def execute(model, jobs, extra_idle=False):
    r, p, late, a, mode = model
    clock, prior = 0, None
    finished = []
    for position, kind in enumerate(jobs, start=1):
        if position == 3:
            clock += late
            if extra_idle and len(set(jobs[:3])) == 3:
                clock += 1
        clock += 1
        if kind == 0:
            clock += r
        if kind == a:
            if mode == "repeat" and prior != a:
                pass
            elif mode == "third" and position != 3:
                pass
            else:
                clock += p
        finished.append(clock)
        prior = kind
    return tuple(finished)


def families():
    originals, repairs = [], set()
    for r, p, late in itertools.product(range(4), (1, 2), (0, 1)):
        b = r + 1
        originals.append((r, p, late, b, "original"))
        for a in range(1, 5):
            if a != b:
                repairs.add((r, p, late, a, "relocate"))
        for mode in ("repeat", "third"):
            repairs.add((r, p, late, b, mode))
    return originals, sorted(repairs)


def modes(models):
    return {model[-1] for model in models}


def inquire(world, actual):
    originals, repairs = families()
    unused = set(itertools.product(KINDS, PROFILES[WORLDS[world]]))

    def tick(model, probe):
        kind, count = probe
        return execute(model, (kind,) * count)[-1]

    def select(support, split):
        ranked = []
        for probe in unused:
            buckets = Counter(tick(m, probe) for m in support)
            if not split or len(buckets) > 1:
                ranked.append((sum(n * n for n in buckets.values()), probe))
        if not ranked:
            return None
        probe = min(ranked)[1]
        unused.remove(probe)
        return (*probe, tick(actual, probe))

    def filter_one(support, observation):
        return [m for m in support if tick(m, observation[:2]) == observation[2]]

    detect, distinguish = [], []
    support = originals
    for _ in range(2):
        obs = select(support, False)
        detect.append(obs)
        support = filter_one(support, obs)
    if world in ("W01", "W02"):
        require(support, f"{world} lost original support")
        return detect, distinguish, dict.fromkeys(ARMS, support)
    require(not support, f"{world} failed to reject original support")
    support = repairs
    for obs in detect:
        if world in ("W03", "W04", "W05"):
            require(filter_one(originals, obs), f"{world} unsupported detection answer")
        support = filter_one(support, obs)
    if world == "W07":
        require(not support, "W07 retained repairs")
    elif world != "W06":
        require(modes(support) == EDITS, f"{world} initial edit families")

    # Relocations form a subset of revision, so filtering once per shared
    # observation then intersecting with that subset yields the comparator.
    while len(support) > 1 and len(distinguish) < 4:
        obs = select(support, True)
        if obs is None:
            break
        distinguish.append(obs)
        support = filter_one(support, obs)
        if world in ("W04", "W05"):
            b, late = actual[0] + 1, actual[2]
            if len(distinguish) == 1:
                require(obs == (b, 3, 5 + late) and modes(support) == {"repeat", "third"},
                        f"{world} first distinguishing probe")
            elif len(distinguish) == 2:
                require(obs == (b, 2, 3 if world == "W04" else 2) and support == [actual],
                        f"{world} second distinguishing probe")
    if world in ("W04", "W05"):
        require(len(distinguish) == 2, f"{world} missing distinguishing probes")
    baseline = [m for m in support if m[-1] == "relocate"]
    return detect, distinguish, {"baseline": baseline, "revision": support}


def challenges(model):
    r, _, _, a, mode = model
    b = r + 1
    if mode == "relocate":
        return ((0, a, b), (b, 0, a))
    if mode == "repeat":
        return ((a, a, 0), (0, a, a))
    require(mode == "third", "invalid challenge mode")
    c = 2 if a == 1 else 1
    return ((0, c, a), (a, 0, c))


def optimum(trace):
    feasible = []
    for order in ORDERS:
        vector = trace[order]
        if vector[1] <= 4:
            cost = sum((kind + 1) * end for kind, end in zip(order, vector))
            feasible.append((cost, order))
    if feasible:
        cost, order = min(feasible)
        return {"order": order, "cost": cost}
    return None


def forecast(support):
    if not support:
        return {"status": "no_model", "models": [], "vectors": None, "decision": None}
    sets = [sorted({execute(m, jobs) for m in support}) for jobs in TESTS]
    one = len(support) == 1
    order = optimum({q: v[0] for q, v in zip(TESTS, sets)}) if one else None
    return {"status": "identified" if one else "ambiguous", "models": support,
            "vectors": sets, "decision": order}


def measure(prediction, observed, best, proposal, mismatch):
    counts = dict.fromkeys(FIELDS, 0)
    if prediction["vectors"] is not None:
        for vectors, answer in zip(prediction["vectors"], observed, strict=True):
            counts["forecast"] += 1
            counts["coverage"] += int(answer in vectors)
            counts["exact"] += int(vectors == [answer])
            counts["set_size"] += len(vectors)
    order = prediction["decision"]
    counts["decisions"] = int(order is not None)
    counts["correct_decisions"] = int(order is not None and order == best)
    return dict(counts, status=prediction["status"], survivors=len(prediction["models"]),
                proposed=proposal is not None, challenge_mismatches=mismatch)


def check_world(world, actual, arm, prediction, summary):
    require(summary["coverage"] == summary["forecast"], f"{world} {arm} coverage")
    require(summary["decisions"] == summary["correct_decisions"], f"{world} {arm} decision")
    proposed = world in ("W03", "W06") or (arm == "revision" and world in ("W04", "W05"))
    require(summary["proposed"] == proposed, f"{world} {arm} proposal")
    require(summary["challenge_mismatches"] == (2 if world == "W06" else 0),
            f"{world} {arm} challenge gate")
    models = prediction["models"]
    if world in ("W01", "W03") or (arm == "revision" and world in ("W04", "W05")):
        require(models == [actual] and summary["correct_decisions"] == 1,
                f"{world} {arm} recovery")
    elif world == "W02" or (world == "W08" and arm == "revision"):
        expected = [(*actual[:2], late, *actual[3:]) for late in (0, 1)]
        require(models == expected and all(len(v) == 2 for v in prediction["vectors"])
                and not summary["decisions"], f"{world} {arm} ambiguity")
    else:
        require(not models and not summary["forecast"] and not summary["decisions"],
                f"{world} {arm} abstention")


def replay_world(world, actual):
    detect, distinguish, support = inquire(world, actual)
    candidates = {arm: ms[0] if len(ms) == 1 and ms[0][-1] in EDITS else None
                  for arm, ms in support.items()}
    source = candidates["revision"] or candidates["baseline"]
    workloads = challenges(source) if source else ()
    proposals = {}
    for arm, model in candidates.items():
        proposals[arm] = {"model": model, "forecasts": [(q, execute(model, q)) for q in workloads]
                          } if model else None

    def observe(q):
        return execute(actual, q, extra_idle=(world == "W06"))

    results = [(q, observe(q)) for q in workloads]
    transcript = {"detect": detect, "distinguish": distinguish, "challenge": results}
    predictions = {}
    for arm, models in support.items():
        kept = [m for m in models if all(execute(m, q) == v for q, v in results)]
        require(not (len(kept) == 1 and kept[0][-1] in EDITS and not candidates[arm]),
                "unexpected uncommitted singleton")
        predictions[arm] = forecast(kept)
    observed = [observe(q) for q in TESTS]
    best = optimum(dict(zip(TESTS, observed)))
    scores = {"distinguish": len(distinguish)}
    for arm, proposal in proposals.items():
        misses = 0
        if proposal:
            misses = sum(a != b for a, b in zip(proposal["forecasts"], results, strict=True))
            require(proposal["model"] == actual and distinguish, f"{world} {arm} edit")
        scores[arm] = measure(predictions[arm], observed, best, proposal, misses)
        check_world(world, actual, arm, predictions[arm], scores[arm])
    return proposals, transcript, predictions, observed, scores


def replay(seed, vm):
    proposals, transcripts, forecasts, answers, worlds = {}, {}, {}, {}, {}
    for w in WORLDS:
        (proposals[w], transcripts[w], forecasts[w], answers[w],
         worlds[w]) = replay_world(w, truth(seed, vm, w))
    report = {"run_id": vm, "worlds": worlds, "empirical_pass": True}
    for arm in ARMS:
        totals = {k: sum(w[arm][k] for w in worlds.values()) for k in FIELDS}
        require(tuple(totals.values()) == TARGETS[arm], f"{arm} totals")
        report[arm] = totals
    report["exact_gain"] = report["revision"]["exact"] - report["baseline"]["exact"]
    report["decision_gain"] = (report["revision"]["correct_decisions"]
                               - report["baseline"]["correct_decisions"])
    require((report["exact_gain"], report["decision_gain"]) == (1250, 2), "gain gate")
    evidence = {
        "run.json": wire({"run_id": vm, "proposals": proposals, "worlds": transcripts}),
        "predictions.json": wire({"run_id": vm, "proposal_sha256": digest(wire(proposals)),
                                  "worlds": forecasts}),
        "holdout.json": wire({"run_id": vm, "worlds": answers}),
    }
    checkpoint = f"PREDICTIONS_SHA256 {digest(evidence['predictions.json'])}\n".encode("ascii")
    return evidence, checkpoint, wire(report)


def main(problem, schedule, vm, raw, checkpoint, output):
    check_file(Path(problem), wire(PROBLEM))
    seed = read_seed(Path(schedule), vm)
    expected, line, score = replay(seed, vm)
    root = Path(raw)
    require(root.is_dir() and not root.is_symlink() and
            {p.name for p in root.iterdir()} == set(expected), "invalid raw directory")
    # Determinism lets us check every field and its exact encoding at once.
    for name, data in expected.items():
        check_file(root / name, data)
    check_file(Path(checkpoint), line)
    with Path(output).open("xb") as fp:
        fp.write(score)


if __name__ == "__main__":
    if len(sys.argv) != 7:
        sys.exit("usage: score.py problem.json schedule.json VM raw checkpoint.txt score.json")
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError, RecursionError) as error:
        sys.exit(f"score.py: {error}")
