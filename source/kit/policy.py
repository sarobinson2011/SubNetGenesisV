"""Inference and decisions for one transcript, using only the public grammar."""
from collections import Counter
from itertools import permutations, product


ORDERS = tuple(sorted(set(permutations((0, 1, 1, 2)))))


def vector(model, jobs):
    """Predict completion ticks with a candidate rule."""
    rule, premium, late, active, mode = model
    elapsed = 0
    ticks = []
    for i, kind in enumerate(jobs):
        pay = kind == active
        if mode == "repeat":
            pay = pay and i > 0 and jobs[i - 1] == active
        elif mode == "third":
            pay = pay and i == 2
        elapsed += 1 + rule * (kind == 0) + premium * pay + late * (i == 2)
        ticks.append(elapsed)
    return tuple(ticks)


def tick(model, kind, count):
    return vector(model, (kind,) * count)[-1]


def filter_probes(models, history):
    return tuple(m for m in models
                 if all(tick(m, k, n) == answer for k, n, answer in history))


def choose(grid, support, history, *, require_split):
    used = {(k, n) for k, n, _ in history}
    candidates = []
    for probe in grid:
        if probe in used:
            continue
        groups = Counter(tick(m, *probe) for m in support)
        if require_split and len(groups) < 2:
            continue
        candidates.append((sum(n * n for n in groups.values()), probe))
    return min(candidates)[1] if candidates else None


def decision(model):
    feasible = []
    for order in ORDERS:
        ticks = vector(model, order)
        if ticks[1] <= 4:
            cost = sum((k + 1) * t for k, t in zip(order, ticks))
            feasible.append((cost, order))
    if not feasible:
        return None
    cost, order = min(feasible)
    return {"order": list(order), "cost": cost}


class Policy:
    def __init__(self, *, kinds, counts, rules, premium, late, repair_budget,
                 holdout_jobs):
        self.prior = tuple((r, p, l, r + 1, "original")
                           for r, p, l in product(rules, premium, late))
        self.literals = tuple(k for k in kinds if k > 0)
        self.grid = tuple(product(kinds, counts))
        self.repair_budget = repair_budget
        self.workloads = tuple(product(kinds, repeat=holdout_jobs))

    def detection_probe(self, detect):
        support = filter_probes(self.prior, detect)
        return choose(self.grid, support, detect, require_split=False)

    def repairs(self, detect, distinguish):
        if filter_probes(self.prior, detect):
            return ()
        edited = set()
        for r, p, l, b, _ in self.prior:
            for a in self.literals:
                if a != b:
                    edited.add((r, p, l, a, "relocate"))
            edited.add((r, p, l, b, "repeat"))
            edited.add((r, p, l, b, "third"))
        return filter_probes(sorted(edited), detect + distinguish)

    def distinguishing_probe(self, detect, distinguish):
        if len(distinguish) >= self.repair_budget:
            return None
        support = self.repairs(detect, distinguish)
        if len(support) < 2:
            return None
        return choose(self.grid, support, detect + distinguish, require_split=True)

    def edited_arms(self, detect, distinguish):
        revision = self.repairs(detect, distinguish)
        # Filtering the relocation subset uses exactly the same transcript.
        baseline = tuple(m for m in revision if m[4] == "relocate")
        return {"baseline": baseline, "revision": revision}

    def challenge_jobs(self, model):
        r, _, _, a, mode = model
        b = r + 1
        if mode == "relocate":
            return ([0, a, b], [b, 0, a])
        if mode == "repeat":
            return ([a, a, 0], [0, a, a])
        if mode == "third":
            c = min(k for k in self.literals if k != a)
            return ([0, c, a], [a, 0, c])
        raise ValueError("only edited models can propose")

    def proposals(self, detect, distinguish):
        arms = self.edited_arms(detect, distinguish)
        proposals = {"baseline": None, "revision": None}
        source = next((arms[arm][0] for arm in ("revision", "baseline")
                       if len(arms[arm]) == 1), None)
        if source is not None:
            jobs = self.challenge_jobs(source)
            for arm, support in arms.items():
                if len(support) == 1:
                    model, = support
                    forecasts = [[q, list(vector(model, q))] for q in jobs]
                    proposals[arm] = {"model": list(model), "forecasts": forecasts}
        return proposals

    def forecast(self, support):
        if not support:
            return {"status": "no_model", "models": [], "vectors": None, "decision": None}
        identified = len(support) == 1
        vectors = [sorted({vector(m, jobs) for m in support}) for jobs in self.workloads]
        return {"status": "identified" if identified else "ambiguous",
                "models": support, "vectors": vectors,
                "decision": decision(support[0]) if identified else None}

    def both_arms(self, detect, distinguish, proposals, challenge):
        original = filter_probes(self.prior, detect)
        if original:
            return {arm: self.forecast(original) for arm in ("baseline", "revision")}

        results = {}
        for arm, support in self.edited_arms(detect, distinguish).items():
            proposal = proposals[arm]
            if proposal is not None:
                # A refuted commitment cannot be replaced.
                support = ((tuple(proposal["model"]),)
                           if proposal["forecasts"] == challenge else ())
            else:
                support = tuple(m for m in support
                                if all(vector(m, q) == tuple(v) for q, v in challenge))
                # An uncommitted edit cannot qualify as an identified model.
                if len(support) == 1:
                    support = ()
            results[arm] = self.forecast(support)
        return results
