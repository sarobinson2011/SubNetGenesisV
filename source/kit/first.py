"""Seal Formal's first output independently of the subsequent comparison."""
import importlib.util,subprocess,sys,hashlib
from pathlib import Path
kit=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('custody',kit/'review.py')
review=importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)
def first(pkg,pin,archive,expected,out):
    vm,data=review.custody(Path(pkg),pin,Path(archive),expected)
    out=Path(out).resolve()
    out.mkdir(mode=0o700)
    (out/'raw').mkdir()
    for name,b in data.items():
        if name.startswith('raw/') or name in ('schedule.json','checkpoint.txt'):
            (out/name).write_bytes(b)
    target=out/'formal.json'
    subprocess.run([sys.executable,'-IB',kit/'formal.py',kit/'problem.json',out/'schedule.json',vm,out/'raw',out/'checkpoint.txt',target],check=True,timeout=120)
    print(hashlib.sha256(target.read_bytes()).hexdigest(),target)
if __name__=='__main__':
    first(*sys.argv[1:])
