#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# verify.sh — end-to-end demonstration of the convergence scenario.
#
# Walks the full story from ARCHITECTURE.md s3.3 in one shot:
#   1. show rtrA's best path to 10.10.4.0/24   (expect A->B->D, lpref 200)
#   2. prove reachability A.dummy -> D.dummy    (ping sourced from 10.10.1.1)
#   3. cut the B-D link
#   4. show rtrA's new best path  (still via rtrB; AS_PATH grows to 65002 65003
#                                  65004 — data path detours A->B->C->D)
#   5. prove reachability still works           (ping again)
#   6. restore the link
#
# Sleeps give BGP time to converge. Adjust SETTLE if your host is slow.
#
# Requires the topology to be deployed first (scripts/deploy.sh).
# -----------------------------------------------------------------------------
set -euo pipefail

A=clab-bgp-diamond-rtrA
B=clab-bgp-diamond-rtrB
SETTLE="${SETTLE:-8}"   # seconds to wait for BGP to converge after a change

hr() { printf '%s\n' "------------------------------------------------------------"; }

bestpath() {
    # Print just rtrA's chosen route + AS_PATH for D's prefix.
    echo ">> rtrA best path to 10.10.4.0/24:"
    docker exec "$A" birdc show route for 10.10.4.0/24 all
}

reach() {
    # Ping D's customer address from A's customer address. -I sources from the
    # dummy0 IP so the test exercises the advertised /24s, not the /30 underlay.
    echo ">> ping 10.10.4.1 sourced from rtrA's 10.10.1.1 (3 packets):"
    docker exec "$A" ping -c 3 -I 10.10.1.1 10.10.4.1 || echo "   (ping failed)"
}

hr; echo "STEP 1/6  Steady state — pinned primary path"; hr
bestpath
echo "   EXPECT: via 10.0.12.2 (rtrB), AS_PATH 65002 65004, (100/?) bgp_local_pref 200"

hr; echo "STEP 2/6  Reachability before failure"; hr
reach

hr; echo "STEP 3/6  Inject failure — cut B-D link"; hr
docker exec "$B" ip link set eth2 down
echo "   B-D down. Waiting ${SETTLE}s for reconvergence ..."
sleep "$SETTLE"

hr; echo "STEP 4/6  Reconverged best path"; hr
bestpath
echo "   EXPECT: still via 10.0.12.2 (rtrB), but AS_PATH now 65002 65003 65004."
echo "   local_pref 200 keeps rtrB as next hop; the data path detours A->B->C->D."
echo "   (rtrB's own next hop for 10.10.4.0/24 has flipped to 10.0.23.2 = rtrC.)"

hr; echo "STEP 5/6  Reachability after failure (should still work via C)"; hr
reach

hr; echo "STEP 6/6  Restore B-D link"; hr
docker exec "$B" ip link set eth2 up
echo "   B-D up. Waiting ${SETTLE}s for the pinned primary to return ..."
sleep "$SETTLE"
bestpath
echo "   EXPECT: back to via 10.0.12.2 (rtrB), bgp_local_pref 200."
hr; echo "verify.sh complete."
