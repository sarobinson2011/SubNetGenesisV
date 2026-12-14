"""Test both Genesis V replays on private copies of one intact evidence set."""
import hashlib
from itertools import permutations, product
import json
from pathlib import Path
import shutil
import subprocess
import sys


CASES = (
    'intact', 'false_detection', 'repeat_distinguish', 'nonselected_probe',
    'proposal_model', 'committed_tick', 'omitted_challenge', 'challenge_tick',
    'retained_refutation', 'false_singleton', 'forced_decision', 'worse_decision',
    'false_holdout', 'checkpoint', 'substitution', 'duplicate_key', 'boolean_tick',
    'proposal_digest', 'invented_repair',
)
SCORERS = ('formal', 'score')


def wire(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                       allow_nan=False) + '\n').encode('ascii')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decisions(vectors):
    """Feasible choices in objective order for a single set of 625 outcomes."""
    lookup = dict(zip(product(range(5), repeat=4), vectors, strict=True))
    ranked = []
    for order in set(permutations((0, 1, 1, 2))):
        observed = lookup[order]
        if observed[1] <= 4:
            cost = sum((k + 1) * t for k, t in zip(order, observed, strict=True))
            ranked.append((cost, order))
    return [{'order': list(q), 'cost': cost} for cost, q in sorted(ranked)]


def singleton(model):
    """Build a complete but unjustified W02 or W06 prediction."""
    r, p, late, active, mode = model
    if mode not in ('original', 'relocate'):
        raise ValueError('unexpected singleton control model')
    vectors = []
    for jobs in product(range(5), repeat=4):
        time, times = 0, []
        for i, kind in enumerate(jobs):
            time += 1 + r * (kind == 0) + p * (kind == active) + late * (i == 2)
            times.append(time)
        vectors.append(times)
    return dict(status='identified', models=[model], vectors=[[v] for v in vectors],
                decision=decisions(vectors)[0])


def flip_last_hex(value):
    return value[:-1] + ('0' if value[-1] != '0' else '1')


def mutate(name, raw, cp):
    if name == 'intact':
        return
    if name == 'checkpoint':
        line = cp.read_text('ascii').removesuffix('\n')
        cp.write_bytes((flip_last_hex(line) + '\n').encode('ascii'))
        return

    a, b, c = [raw / (stem + '.json') for stem in ('run', 'predictions', 'holdout')]
    log, pred, truth = [json.loads(path.read_bytes()) for path in (a, b, c)]
    proposals, traces = log['proposals'], log['worlds']
    out, observed = pred['worlds'], truth['worlds']
    if name == 'false_detection':
        traces['W01']['detect'][0][2] += 1
    elif name == 'repeat_distinguish':
        probes = traces['W04']['distinguish']
        probes[1] = probes[0][:]
    elif name == 'nonselected_probe':
        # After detection a relocation to C would pay a premium on [C,1].
        # This splits support, but loses to [B,3]. Its true W04 tick is 1.
        # The unchanged second probe [B,2] still selects repeat with P=1.
        trace = traces['W04']
        active = proposals['W04']['revision']['model'][3]
        other = 1 if active != 1 else 2
        if any(row[:2] == [other, 1] for row in trace['detect'] + trace['distinguish']):
            raise ValueError('alternative probe already used')
        trace['distinguish'][0] = [other, 1, 1]
    elif name == 'proposal_model':
        proposals['W04']['revision']['model'][4] = 'third'
    elif name == 'committed_tick':
        proposals['W05']['revision']['forecasts'][0][1][-1] += 1
    elif name == 'omitted_challenge':
        traces['W04']['challenge'].pop()
    elif name == 'challenge_tick':
        traces['W05']['challenge'][1][1][-1] += 1
    elif name == 'retained_refutation':
        out['W06']['revision'] = singleton(proposals['W06']['revision']['model'])
    elif name == 'false_singleton':
        # Even guessing the correct L cannot justify dropping the other model.
        candidates = (singleton(m) for m in out['W02']['revision']['models'])
        actual = [[v] for v in observed['W02']]
        out['W02']['revision'] = next(x for x in candidates if x['vectors'] == actual)
    elif name == 'forced_decision':
        out['W08']['revision']['decision'] = decisions(observed['W08'])[0]
    elif name == 'worse_decision':
        choices = decisions(observed['W01'])
        out['W01']['revision']['decision'] = next(
            d for d in choices if d['cost'] > choices[0]['cost'])
    elif name == 'false_holdout':
        observed['W03'][5][-1] += 1
    elif name == 'substitution':
        out['W04']['revision'] = out['W04']['baseline']
    elif name == 'duplicate_key':
        key = b'"run_id":'
        a.write_bytes(a.read_bytes().replace(key, key + wire(log['run_id'])[:-1] + b',' + key, 1))
        return
    elif name == 'boolean_tick':
        # True compares equal to the integer 1 in Python.
        probe = traces['W04']['detect'][1]
        if probe[2] != 1:
            raise ValueError('expected unit tick')
        probe[2] = True
    elif name == 'proposal_digest':
        pred['proposal_sha256'] = flip_last_hex(pred['proposal_sha256'])
    elif name == 'invented_repair':
        proposals['W07']['revision'] = proposals['W04']['revision']
    else:
        raise ValueError(name)

    if name != 'proposal_digest':
        pred['proposal_sha256'] = hashlib.sha256(wire(proposals)).hexdigest()
    for path, obj in ((a, log), (b, pred), (c, truth)):
        path.write_bytes(wire(obj))
    cp.write_bytes(('PREDICTIONS_SHA256 ' + digest(b) + '\n').encode('ascii'))


def replay(scorer, folder, problem, schedule, vm, raw, cp, intact):
    target = folder / (scorer + '.json')
    script = Path(__file__).resolve().with_name(scorer + '.py')
    args = [sys.executable, '-IB', str(script), problem, schedule, vm,
            str(raw), str(cp), str(target)]
    process = subprocess.run(args, capture_output=True, timeout=30)
    err = process.stderr.decode(errors='replace')
    code = process.returncode
    # A crash, malformed output or missing intact verdict is a failed control.
    ok = False
    if code in (0, 1) and 'Traceback' not in err:
        if target.is_file():
            data = target.read_bytes()
            try:
                result = json.loads(data)
                ok = (isinstance(result, dict) and wire(result) == data
                      and result.get('empirical_pass') is intact and (not intact or code == 0))
            except ValueError:
                pass
        elif not target.exists():
            ok = not intact and code == 1
    return dict(argv=args, exit=code, stderr=err[-500:], ok=ok)


def main(problem, schedule, vm, source, checkpoint, out):
    root = Path(out + '.d').resolve()
    root.mkdir(mode=0o700)
    cases = {}
    for name in CASES:
        folder = root / name
        raw, cp = folder / 'raw', folder / 'checkpoint.txt'
        shutil.copytree(source, raw)
        shutil.copyfile(checkpoint, cp)
        mutate(name, raw, cp)
        inputs = {p.name: digest(p) for p in [*raw.iterdir(), cp, Path(problem), Path(schedule)]}
        if any(inputs == prior['inputs'] for prior in cases.values()):
            raise ValueError('control failed to produce distinct evidence: ' + name)
        row = cases[name] = {'inputs': inputs}
        for scorer in SCORERS:
            row[scorer] = replay(scorer, folder, problem, schedule, vm, raw, cp, name == 'intact')
    passed = all(case[s]['ok'] for case in cases.values() for s in SCORERS)
    Path(out).write_bytes(wire({'cases': cases, 'pass': passed}))


if __name__ == '__main__':
    main(*sys.argv[1:])
