#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# fail-link.sh — administratively cut the B <-> D link.
#
# This is the failure injected in ARCHITECTURE.md s3.3. We set rtrB's eth2 (the
# B-D /30, 10.0.24.1) down. Bringing the interface down drops the B<->D eBGP
# session; B withdraws its direct route to D and re-learns it via the B-C
# cross-link (B->C->D). Because rtrA pins routes from B with local_pref 200
# (which outranks AS_PATH length), A KEEPS rtrB as its next hop and the data path
# detours A->B->C->D; A's AS_PATH for 10.10.4.0/24 grows to 65002 65003 65004.
#
# We bring down the *B* side (eth2). The link is a veth pair, so downing one end
# is sufficient to break the session; we leave D's eth1 alone for clarity.
# -----------------------------------------------------------------------------
set -euo pipefail

echo "[fail] Bringing rtrB eth2 (B-D link, 10.0.24.0/30) DOWN ..."
docker exec clab-bgp-diamond-rtrB ip link set eth2 down

echo "[fail] Link is down. BGP keepalive/hold timers will tear the B-D session"
echo "[fail] down; watch reconvergence with: scripts/show-routes.sh"
echo "[fail] (BIRD's default hold time is 240s; the session also drops fast once"
echo "[fail]  the directly-connected next-hop becomes unreachable.)"
