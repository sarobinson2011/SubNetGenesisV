"""Build from the committed source bytes. Local edits do not enter the package."""
import hashlib, json, subprocess, sys, zipfile

def git(*args):
    return subprocess.check_output(['git',*args])

commit=git('rev-parse','HEAD').decode().strip()
if git('status','--porcelain','--','kit','build.py'):
    sys.exit('Build from a clean tree.')
names=git('ls-tree','--name-only',commit+':kit').decode().splitlines()
files={n:git('show',commit+':kit/'+n) for n in names}
files['SOURCE.json']=(json.dumps({'commit':commit,'kit_tree':git('rev-parse',commit+':kit').decode().strip()},sort_keys=True)+'\n').encode()
files=dict(sorted(files.items()))
files['SHA256SUMS']=''.join(hashlib.sha256(b).hexdigest()+'  '+k+'\n' for k,b in files.items()).encode()
with zipfile.ZipFile(sys.argv[1],'w') as z:
 for path,data in files.items():
  z.writestr(zipfile.ZipInfo(path,(2026,12,14,0,0,0)),data,compress_type=8)
