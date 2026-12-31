#!/bin/bash
# Lance les traces PNS_DEBUG (rust) et PNS_VERBOSE (oracle) pour une liste de nets
# EN PARALLÈLE. Usage: trace_par.sh <net1> <net2> ...  -> /tmp/tr_<net>_pns.log /tmp/tr_<net>_oracle.log
set -u
cd "$(dirname "$0")"
for net in "$@"; do
  safe=$(echo "$net" | tr '/' '_')
  ( setarch -R env PYTHONPATH=..:. PNS_DEBUG=1 python3 compare_net.py "$net" > "/tmp/tr_${safe}_pns.log" 2>&1 ) &
  ( setarch -R env PYTHONPATH=..:. PNS_VERBOSE=1 python3 compare_net.py "$net" > "/tmp/tr_${safe}_oracle.log" 2>&1 ) &
  while [ "$(jobs -r | wc -l)" -ge 10 ]; do sleep 2; done
done
wait
echo "traces done"
