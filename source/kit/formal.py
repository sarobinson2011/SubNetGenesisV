#!/usr/bin/env python3
"""Independent sg5-1 replay by closed-form completion counts.

Inputs other than the public schedule are verified by exact byte comparison
against the unique replay. No evidence file is parsed into permissive types.
"""
from collections import Counter
from hashlib import sha256
from itertools import permutations, product
import json
from pathlib import Path
import re
import sys


KINDS = tuple(range(5))
COUNTS = {"short": (1, 2), "wide": (1, 2, 3)}
WORLDS = {f"W{i:02d}": "short" if i in (2, 8) else "wide" for i in range(1, 9)}
PIN = dict(challenge_jobs=3, detect_budget=2, holdout_jobs=4, kinds=KINDS,
           late=(0, 1), premium=(1, 2), profiles=COUNTS, repair_budget=4,
           rules=(0, 1, 2, 3), version="sg5-1", worlds=WORLDS)
ORIGINAL = tuple((r, p, l, r + 1, "original")
                 for r, p, l in product(PIN["rules"], PIN["premium"], PIN["late"]))
EDITS = tuple(sorted({
    (r, p, l, a, mode)
    for r, p, l, b, _ in ORIGINAL
    for a in KINDS[1:]
    for mode in (("repeat", "third") if a == b else ("relocate",))
}))
RELOCATED = tuple(m for m in EDITS if m[-1] == "relocate")
VALIDATION = tuple(product(KINDS, repeat=4))
CANDIDATES = sorted(set(permutations((0, 1, 1, 2))))
ARMS = ("baseline", "revision")
MEASURES = ("forecast", "coverage", "exact", "set_size", "decisions", "correct_decisions")


def wire(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("ascii")


def digest(data):
    return sha256(data).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def truth(seed, vm, world):
    x = int(digest(f"{seed}:{vm}:{world}".encode("ascii")), 16)
    r, p, l = x // 4 % 4, 1 + x // 2 % 2, x % 2
    a, mode = r + 1, "original"
    if world in ("W03", "W06"):
        offset = 1 if world == "W03" else 3
        a, mode = 1 + (r + offset) % 4, "relocate"
    elif world == "W04":
        p, mode = 1, "repeat"
    elif world == "W05":
        p, mode = 2, "third"
    elif world == "W07":
        p = 3
    elif world == "W08":
        mode = "repeat"
    return r, p, l, a, mode


def completions(model, jobs, extra_idle=False):
    """Evaluate each prefix independently. No service clock is advanced."""
    r, p, l, a, mode = model
    pause = l + int(extra_idle and len(set(jobs[:3])) == 3)

    def finish(n):
        prefix = jobs[:n]
        if mode == "repeat":
            premium = sum(i == j == a for i, j in zip(prefix, prefix[1:]))
        elif mode == "third":
            premium = int(n >= 3 and jobs[2] == a)
        else:
            premium = prefix.count(a)
        return n + r * prefix.count(0) + p * premium + (pause if n >= 3 else 0)

    return tuple(finish(n) for n in range(1, len(jobs) + 1))


def homogeneous(model, kind, n):
    r, p, l, a, mode = model
    multiplicity = n - 1 if mode == "repeat" else int(n >= 3) if mode == "third" else n
    return n * (1 + r * (kind == 0)) + p * multiplicity * (kind == a) + l * (n >= 3)


def consistent(family, observations):
    return tuple(m for m in family if all(homogeneous(m, k, n) == t
                                         for k, n, t in observations))


def choose(family, unused, split_required):
    choices = []
    for k, n in unused:
        sizes = Counter(homogeneous(m, k, n) for m in family)
        if not split_required or len(sizes) > 1:
            choices.append((sum(s * s for s in sizes.values()), k, n))
    return min(choices)[1:] if choices else None


def inquiry(profile, observe):
    unused = set(product(KINDS, COUNTS[profile]))
    detect, distinguish = [], []
    current = ORIGINAL
    for _ in range(2):
        k, n = choose(current, unused, False)
        unused.remove((k, n))
        detect.append((k, n, observe(k, n)))
        current = consistent(current, detect[-1:])
    if current:
        return detect, distinguish, [], dict.fromkeys(ARMS, current)

    history = [consistent(EDITS, detect)]
    while len(history[-1]) >= 2 and len(distinguish) < 4:
        probe = choose(history[-1], unused, True)
        if probe is None:
            break
        unused.remove(probe)
        k, n = probe
        distinguish.append((k, n, observe(k, n)))
        history.append(consistent(history[-1], distinguish[-1:]))
    return detect, distinguish, history, {
        "baseline": consistent(RELOCATED, detect + distinguish), "revision": history[-1]
    }


def challenges(model):
    r, _, _, a, mode = model
    b = r + 1
    if mode == "relocate":
        return (0, a, b), (b, 0, a)
    if mode == "repeat":
        return (a, a, 0), (0, a, a)
    require(mode == "third", "invalid challenge source")
    c = min(k for k in KINDS if k and k != a)
    return (0, c, a), (a, 0, c)


def optimum(vectors):
    values = dict(zip(VALIDATION, vectors))
    eligible = ((sum((k + 1) * t for k, t in zip(order, values[order])), order)
                for order in CANDIDATES if values[order][1] <= 4)
    best = min(eligible, default=None)
    return None if best is None else dict(order=best[1], cost=best[0])


def forecast(models):
    if not models:
        return dict(models=(), status="no_model", vectors=None, decision=None)
    sets = [sorted({completions(m, jobs) for m in models}) for jobs in VALIDATION]
    identified = len(models) == 1
    return dict(models=models, status="identified" if identified else "ambiguous",
                vectors=sets, decision=optimum(v[0] for v in sets) if identified else None)


def score(prediction, actual, commitment, observations):
    sets, decision = prediction["vectors"] or (), prediction["decision"]
    mismatches = 0
    if commitment:
        mismatches = sum(pair != obs for pair, obs in zip(commitment["forecasts"], observations))
    return dict(status=prediction["status"], survivors=len(prediction["models"]),
                proposed=commitment is not None, challenge_mismatches=mismatches,
                forecast=len(sets), coverage=sum(v in s for v, s in zip(actual, sets)),
                exact=sum(s == [v] for v, s in zip(actual, sets)),
                set_size=sum(map(len, sets)), decisions=int(decision is not None),
                correct_decisions=int(decision is not None and decision == optimum(actual)))


def gates(world, model, trace, history, commitments, predictions, stats):
    detect, probes = trace["detect"], trace["distinguish"]
    retained = world in ("W01", "W02")
    require(bool(consistent(ORIGINAL, detect)) == retained, world + " detection")
    require(bool(history) != retained, world + " family")
    if world in ("W03", "W04", "W05", "W08"):
        require({m[-1] for m in history[0]} == {"repeat", "third", "relocate"},
                world + " initial modes")
    if world in ("W03", "W04", "W05"):
        require(probes and all(consistent(ORIGINAL, (d,)) for d in detect),
                world + " joint contradiction")
    if world in ("W04", "W05"):
        b = model[0] + 1
        expected = [(b, 3, 5 + model[2]), (b, 2, 3 if world == "W04" else 2)]
        require(probes == expected and {m[-1] for m in history[1]} == {"repeat", "third"}
                and history[2] == (model,), world + " distinguishing sequence")
    if world == "W07":
        require(history == [()] and not probes, world + " unrepaired")
    for arm in ARMS:
        singleton = world in ("W01", "W03") or (world in ("W04", "W05") and arm == "revision")
        ambiguous = world == "W02" or (world == "W08" and arm == "revision")
        proposed = (singleton and not retained) or world == "W06"
        expected = ((model,) if singleton else
                    tuple(model[:2] + (l,) + model[3:] for l in (0, 1)) if ambiguous else ())
        s = stats[arm]
        reason = f"{world} {arm} acceptance"
        require(predictions[arm]["models"] == expected, reason)
        require(s["status"] == ("identified" if singleton else "ambiguous" if ambiguous
                                else "no_model"), reason)
        require(s["proposed"] == proposed and (not proposed or commitments[arm]["model"] == model),
                reason)
        require(s["challenge_mismatches"] == (2 if world == "W06" else 0), reason)
        require(s["decisions"] == s["correct_decisions"] == int(singleton), reason)
        require(s["forecast"] == s["coverage"] == (625 if expected else 0), reason)
        require(s["exact"] == (625 if singleton else 0) and s["set_size"] == 625 * len(expected),
                reason)
        require((predictions[arm]["vectors"] is None) == (not expected), reason)


def reconstruct(seed, vm):
    proposals, transcripts, reports, validation, worlds = {}, {}, {}, {}, {}
    for name, profile in WORLDS.items():
        model = truth(seed, vm, name)
        detect, distinguish, history, supports = inquiry(
            profile, lambda k, n: homogeneous(model, k, n))
        candidates = {arm: pool[0] for arm, pool in supports.items()
                      if len(pool) == 1 and pool[0][-1] != "original"}
        source = candidates.get("revision", candidates.get("baseline"))
        tests = challenges(source) if source else ()
        commits = {arm: None for arm in ARMS}
        for arm, m in candidates.items():
            commits[arm] = dict(model=m, forecasts=[(q, completions(m, q)) for q in tests])
        proposals[name] = commits
        observed = [(q, completions(model, q, name == "W06")) for q in tests]
        transcripts[name] = dict(detect=detect, distinguish=distinguish, challenge=observed)
        reports[name] = {}
        for arm, pool in supports.items():
            survivors = tuple(m for m in pool if all(completions(m, q) == v for q, v in observed))
            require(len(survivors) != 1 or not history or arm in candidates,
                    name + " uncommitted singleton")
            reports[name][arm] = forecast(survivors)
        validation[name] = [completions(model, q, name == "W06") for q in VALIDATION]
        stats = {arm: score(reports[name][arm], validation[name], commits[arm], observed)
                 for arm in ARMS}
        gates(name, model, transcripts[name], history, commits, reports[name], stats)
        worlds[name] = dict(stats, distinguish=len(distinguish))

    totals = {arm: {key: sum(w[arm][key] for w in worlds.values()) for key in MEASURES}
              for arm in ARMS}
    require(tuple(totals["baseline"].values()) == (1875, 1875, 1250, 2500, 2, 2),
            "baseline totals")
    require(tuple(totals["revision"].values()) == (3750, 3750, 2500, 5000, 4, 4),
            "revision totals")
    exact_gain = totals["revision"]["exact"] - totals["baseline"]["exact"]
    decision_gain = totals["revision"]["correct_decisions"] - totals["baseline"]["correct_decisions"]
    require((exact_gain, decision_gain) == (1250, 2), "gains")
    run = wire(dict(proposals=proposals, run_id=vm, worlds=transcripts))
    predictions = wire(dict(proposal_sha256=digest(wire(proposals)), run_id=vm, worlds=reports))
    holdout = wire(dict(run_id=vm, worlds=validation))
    checkpoint = f"PREDICTIONS_SHA256 {digest(predictions)}\n".encode("ascii")
    result = wire(dict(totals, run_id=vm, empirical_pass=True, worlds=worlds,
                       exact_gain=exact_gain, decision_gain=decision_gain))
    return {"run.json": run, "predictions.json": predictions, "holdout.json": holdout}, checkpoint, result


def verify(problem, schedule, vm, raw, checkpoint, output):
    require(re.fullmatch(r"sg5-[a-f0-9]{14}", vm), "invalid VM")
    require(Path(problem).read_bytes() == wire(PIN), "problem mismatch")
    match = re.fullmatch(rb'\{"run_id":"' + vm.encode("ascii") +
                         rb'","seed":"([0-9a-f]{64})"\}\n', Path(schedule).read_bytes())
    require(match, "invalid schedule")
    expected, line, result = reconstruct(match[1].decode("ascii"), vm)
    directory = Path(raw)
    require({p.name for p in directory.iterdir()} == set(expected), "raw file set")
    for filename, content in expected.items():
        entry = directory / filename
        require(entry.is_file() and not entry.is_symlink() and entry.read_bytes() == content,
                filename + " replay mismatch")
    require(Path(checkpoint).read_bytes() == line, "checkpoint mismatch")
    with Path(output).open("xb") as f:
        f.write(result)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 7, "usage: formal.py problem.json schedule.json VM raw checkpoint.txt score.json")
        verify(*sys.argv[1:])
    except (ValueError, OSError) as exc:
        sys.exit("formal: " + str(exc))
