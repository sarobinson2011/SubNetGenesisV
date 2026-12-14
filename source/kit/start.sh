#!/bin/bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")/.."
sha=$1
printf '%s  %s\n' "$sha" SubNetGenesisV-rc1.zip | sha256sum --strict -c -
(cd kit && sha256sum --quiet --strict -c SHA256SUMS)
test ! -e evidence
nohup python3 -IB -u kit/host.py "$sha" >runner.log 2>&1 </dev/null &
pid=$!
printf 'PID %s\nWork %s\nLog %s/runner.log\nReturn folder %s/attach\n' "$pid" "$PWD" "$PWD" "$PWD"
printf 'Watching the background run. Ctrl+C stops only this watcher.\n'
tail --pid="$pid" -n +1 -f runner.log
wait "$pid" || true
sha256sum --strict -c SubNetGenesisV-Return.tar.gz.sha256
cat SubNetGenesisV-Return.tar.gz.sha256
read -r digest _ < SubNetGenesisV-Return.tar.gz.sha256
file="attach/SubNetGenesisV-Return-$digest.tar.gz"
printf '%s  %s\n' "$digest" "$file" | sha256sum --strict -c -
printf '\nAttach this one file without renaming it, even if stopped.\n%s/%s\n' "$PWD" "$file"
