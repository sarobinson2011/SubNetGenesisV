"""Restore the original build identity and compare the browsable source before building."""
from pathlib import Path
import hashlib, subprocess, tempfile, sys, os
root=Path(__file__).resolve().parent
bundle=root/'source.bundle'
source=root/'source'
commit='40c04c3d4919a9acd6aadde8100045199f81fa6e'
pin='65ca402f6679a6a599f85fc21e32ed7d38d14515d337758850f75de0c92c9924'
def check(test,label):
    if not test:
        raise SystemExit('Mismatch in '+label)
def files(folder):
    paths=[p for p in folder.rglob('*') if '.git' not in p.relative_to(folder).parts]
    check(not any(p.is_symlink() for p in paths),'source type')
    return {p.relative_to(folder):p.read_bytes() for p in paths if p.is_file()}
os.umask(0o077)
out=Path('SubNetGenesisV-rc1.zip')
check(hashlib.sha256(bundle.read_bytes()).hexdigest()=='2c67c39c4676f3077d4b7f1ce91f3d6374487ce2e6eb3688636fdab6dea7ac9e','source bundle')
with tempfile.TemporaryDirectory() as temp:
    repo=Path(temp)/'source'
    subprocess.run(['git','clone','-q','-b','system/qualification',bundle,repo],check=True)
    check(subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip()==commit,'source identity')
    subprocess.run(['git','fsck','--full','--strict'],cwd=repo,check=True)
    check(files(source)==files(repo),'source mirror')
    rebuilt=Path(temp)/out.name
    subprocess.run([sys.executable,'-IB','build.py',rebuilt],cwd=repo,check=True)
    payload=rebuilt.read_bytes()
    check(hashlib.sha256(payload).hexdigest()==pin,'package')
    if out.exists():
        check(out.read_bytes()==payload,'existing output')
    else:
        with out.open('xb') as f:
            f.write(payload)
    print(pin,' ',out)
