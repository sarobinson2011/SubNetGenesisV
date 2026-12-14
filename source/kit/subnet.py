"""Ask an offline four-job question using verified predictions from an existing run or a local rehearsal."""
import argparse, hashlib, json, os, runpy, secrets, subprocess, sys, tempfile
from pathlib import Path
kit=Path(__file__).resolve().parent
view=runpy.run_path(str(kit/'explain.py'))
def command(program,*args):
    return subprocess.check_output([sys.executable,'-IB',kit/(program+'.py'),*args],timeout=120)
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    src=p.add_mutually_exclusive_group(required=True)
    src.add_argument('--simulate',type=Path,help='fresh output folder for a new local trial')
    src.add_argument('--evidence',type=Path,help='directory with raw/, schedule.json and checkpoint.txt')
    p.add_argument('--jobs',nargs=4,type=int,choices=range(5),default=[0,1,1,2])
    p.add_argument('--deadline',type=int,default=4,help='latest allowed completion tick for job two')
    args=p.parse_args()
    if args.deadline<0:p.error('deadline must be nonnegative')
    d=args.simulate or args.evidence
    schedule=d/'schedule.json'
    raw=d/'raw'
    cp=d/'checkpoint.txt'
    problem=kit/'problem.json'
    if args.simulate:
        d.mkdir(mode=0o700)
        vm='sg5-'+secrets.token_hex(7)
        command('schedule',problem,vm,schedule)
        cp.write_bytes(command('run',problem,schedule,vm,raw))
    vm=json.loads(schedule.read_bytes())['run_id']
    with tempfile.TemporaryDirectory() as tmp:
        results=[]
        for name in ['formal','score']:
            path=Path(tmp)/name
            command(name,problem,schedule,vm,raw,cp,path)
            results.append(path.read_bytes())
        summary=json.loads(results[0])
        if results[0]!=results[1] or summary['empirical_pass'] is not True:raise SystemExit('Review failed')
        if args.simulate:
            (d/'decisions.md').write_text(view['render'](raw,problem,summary))
            (d/'score.json').write_bytes(results[0])
    # Use only committed forecasts for ranking. No holdout comparison informs the ordering.
    predictions=(raw/'predictions.json').read_bytes()
    if cp.read_bytes()!=('PREDICTIONS_SHA256 '+hashlib.sha256(predictions).hexdigest()+'\n').encode():raise SystemExit('Changed predictions')
    answers={k:view['advise'](world['revision'],args.jobs,args.deadline)
             for k,world in json.loads(predictions)['worlds'].items()}
    print(json.dumps(dict(scope='Synthetic query only. No host verdict.',run_id=vm,jobs=args.jobs,deadline=args.deadline,answers=answers),indent=2))
if __name__=='__main__':main()
