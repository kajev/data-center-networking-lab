#!/usr/bin/env bash
# =============================================================================
# verify-l2.sh  —  prove Layer-2 forwarding + MAC learning across br0
# =============================================================================
# WHAT: Drives traffic from h1 to the other three hosts, then dumps the
#       artifacts that prove the bridge is doing real L2 forwarding:
#         (a) end-to-end ICMP reachability h1 -> h2/h3/h4,
#         (b) the bridge's learned MAC->port table on sw1 ("bridge fdb show"),
#         (c) h1's ARP/neighbour table (MAC <-> IP it resolved).
#
# WHY:  Reachability alone shows packets flow; the FDB + ARP tables show HOW.
#       The bridge learns each host's source MAC against the ingress port, so
#       after pinging all peers the FDB should list four host MACs
#       (00:00:00:00:00:01..:04) each on its own port (eth1..eth4). That is the
#       definition of a learning L2 switch.
#
# WHERE: Run from the containerlab HOST (it shells into each node via docker
#        exec / containerlab). Container name prefix follows containerlab's
#        convention: clab-<labname>-<node>.
#
# PREREQUISITE: deploy the lab + run setup-bridge.sh on sw1 first. Linux only.
# =============================================================================

set -euo pipefail

LAB="linux-bridge-lab"          # matches 'name:' in topology.clab.yml
PFX="clab-${LAB}"               # containerlab's container-name prefix

# Helper: run a command inside a node by short name (h1, sw1, ...).
nx() { local node="$1"; shift; docker exec "${PFX}-${node}" "$@"; }

echo "============================================================"
echo " STEP 1 — clear sw1's FDB so learning is observable from scratch"
echo "============================================================"
# Flushing dynamic entries means everything in the FDB afterwards was learned
# by the pings we are about to send (clean, repeatable demo).
nx sw1 bridge fdb flush dev eth1 || true
nx sw1 bridge fdb flush dev eth2 || true
nx sw1 bridge fdb flush dev eth3 || true
nx sw1 bridge fdb flush dev eth4 || true

echo
echo "============================================================"
echo " STEP 2 — h1 pings h2, h3, h4 (drives MAC learning on br0)"
echo "============================================================"
for ip in 10.20.0.12 10.20.0.13 10.20.0.14; do
    echo "--- h1 -> ${ip} ---"
    # -c3: three echoes; -W2: 2s reply timeout. The first ping triggers ARP
    # (broadcast, flooded by the bridge); subsequent ones are unicast forwarded
    # using the now-learned FDB entry.
    nx h1 ping -c3 -W2 "${ip}"
    echo
done

echo "============================================================"
echo " STEP 3 — sw1 learned MAC table  (bridge fdb show)"
echo "============================================================"
echo "Expect host MACs :01..:04 each on its own port (eth1..eth4):"
# 'self'/'permanent' entries (the ports' own MACs) are normal; the interesting
# rows are the dynamic host MACs learned against eth1..eth4.
nx sw1 bridge fdb show

echo
echo "------------------------------------------------------------"
echo " Same table, filtered to the four learned host MACs only:"
echo "------------------------------------------------------------"
# Pull just the rows for our deterministic host MACs to make the learning
# crystal-clear in the transcript.
nx sw1 bridge fdb show | grep -E "00:00:00:00:00:0[1-4]" || \
    echo "(no host MACs learned yet — did the pings succeed?)"

echo
echo "============================================================"
echo " STEP 4 — h1 neighbour/ARP table  (IP <-> MAC it resolved)"
echo "============================================================"
echo "Expect entries for .12/.13/.14 mapped to MACs :02/:03/:04:"
nx h1 ip neigh show dev eth1

echo
echo "==> verify-l2.sh complete. If you see four host MACs in the FDB on four"
echo "    different ports, br0 is learning and forwarding at Layer 2."
