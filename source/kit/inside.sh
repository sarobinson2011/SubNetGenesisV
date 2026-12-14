set -eu
umask 022
ip link set lo up
ip -j address show > interfaces.json
ip -j route show table all > routes.json
ip -6 -j route show table all > routes6.json
python3 -IB - <<'PY'
import json
links=json.load(open('interfaces.json'))
if len(links)!=1 or links[0]['ifname']!='lo' or 'UP' not in links[0]['flags']: raise SystemExit('not loopback only')
for path in ('routes.json','routes6.json'):
 for r in json.load(open(path)):
  if r.get('dev')!='lo' or r.get('dst')=='default': raise SystemExit('unexpected route')
PY
cat /etc/os-release > guest-os
uname -a > kernel
python3 -VV > python
id > namespace-owner
test "$(nproc)" -ge 4
trap 'ip -j address show > post-interfaces.json; ip -j route show table all > post-routes.json; ip -6 -j route show table all > post-routes6.json' EXIT
runuser -u ubuntu -- bash -ec 'umask 077; id > worker-id; python3 -IB run.py problem.json schedule.json "$1" raw' runner "$1"
