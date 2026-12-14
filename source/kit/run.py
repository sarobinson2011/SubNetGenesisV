"""Trusted stage controller for detection, committed challenges and validation."""
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import re
import sys

# Isolated Python excludes the script directory. Import the pinned siblings.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import guest
import policy
from schedule import canonical, checked_problem, write_once


def derive_worlds(problem, schedule, vm):
    record = json.loads(schedule.decode("ascii"))
    seed = record.get("seed") if type(record) is dict else None
    # Whole-byte equality also excludes duplicates, extra keys and non-canonical JSON.
    if (type(seed) is not str or not re.fullmatch(r"[a-f0-9]{64}", seed)
            or schedule != canonical({"run_id": vm, "seed": seed})):
        raise ValueError("invalid schedule or VM mismatch")

    worlds = {}
    for name in sorted(problem["worlds"]):
        material = f"{seed}:{vm}:{name}".encode("ascii")
        x = int.from_bytes(hashlib.sha256(material).digest(), "big")
        rule, premium, late = (x // 4) % 4, 1 + (x // 2) % 2, x % 2
        active, mode = rule + 1, "original"
        if name in ("W03", "W06"):
            offset = 1 if name == "W03" else 3
            active, mode = (rule + offset) % 4 + 1, "relocate"
        elif name == "W04":
            premium, mode = 1, "repeat"
        elif name == "W05":
            premium, mode = 2, "third"
        elif name == "W07":
            premium = 3
        elif name == "W08":
            mode = "repeat"
        worlds[name] = (rule, premium, late, active, mode, name == "W06")
    return worlds


def collect(problem, worlds, policies):
    traces = {}
    for name, truth in worlds.items():
        design = policies[name]
        detect, distinguish = [], []
        for _ in range(problem["detect_budget"]):
            q = design.detection_probe(detect)
            detect.append([*q, guest.observe(truth, q)])
        while (q := design.distinguishing_probe(detect, distinguish)) is not None:
            distinguish.append([*q, guest.observe(truth, q)])
        traces[name] = {"detect": detect, "distinguish": distinguish, "challenge": []}

    proposals = {name: policies[name].proposals(trace["detect"], trace["distinguish"])
                 for name, trace in traces.items()}
    return canonical(proposals), traces


def challenge(path, vm, frozen, traces, worlds):
    with path.open("xb") as stream:
        stream.write(b'{"proposals":' + frozen[:-1] + b',')
        stream.flush()
        os.fsync(stream.fileno())

        # Each challenge is called just once, using the exact frozen inputs.
        proposals = json.loads(frozen)
        for name, arms in proposals.items():
            source = arms["revision"] or arms["baseline"]
            if source is not None:
                for jobs, _ in source["forecasts"]:
                    observed = guest.simulate(worlds[name], jobs)
                    traces[name]["challenge"].append([jobs, observed])
        stream.write(canonical({"run_id": vm, "worlds": traces})[1:])
        stream.flush()
        os.fsync(stream.fileno())
    return proposals


def validate(problem, worlds):
    return {name: [guest.simulate(truth, jobs)
                   for jobs in product(problem["kinds"], repeat=problem["holdout_jobs"])]
            for name, truth in worlds.items()}


def main(problem_path, schedule_path, vm, raw_path):
    problem = checked_problem(Path(problem_path).read_bytes(), vm)
    worlds = derive_worlds(problem, Path(schedule_path).read_bytes(), vm)
    raw = Path(raw_path)
    raw.mkdir(mode=0o700)

    # Only public domains and that profile's counts enter each policy.
    policies = {
        name: policy.Policy(kinds=problem["kinds"], counts=problem["profiles"][profile],
                            rules=problem["rules"], premium=problem["premium"],
                            late=problem["late"], repair_budget=problem["repair_budget"],
                            holdout_jobs=problem["holdout_jobs"])
        for name, profile in problem["worlds"].items()
    }
    frozen, traces = collect(problem, worlds, policies)
    proposals = challenge(raw / "run.json", vm, frozen, traces, worlds)
    forecasts = {name: design.both_arms(proposals=proposals[name], **traces[name])
                 for name, design in policies.items()}
    predictions = canonical({"proposal_sha256": hashlib.sha256(frozen).hexdigest(),
                             "run_id": vm, "worlds": forecasts})
    write_once(raw / "predictions.json", predictions)
    print("PREDICTIONS_SHA256", hashlib.sha256(predictions).hexdigest(), flush=True)
    holdout = validate(problem, worlds)
    write_once(raw / "holdout.json", canonical({"run_id": vm, "worlds": holdout}))


if __name__ == "__main__":
    os.umask(0o077)
    main(*sys.argv[1:])
