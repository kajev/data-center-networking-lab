#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# show-routes.sh — dump rtrA's BGP state: protocol sessions + RIB.
#
# Defaults to rtrA (the node whose best path we pin and watch reconverge), but
# you can pass another node short-name, e.g.:  scripts/show-routes.sh rtrB
# -----------------------------------------------------------------------------
set -euo pipefail

NODE="${1:-rtrA}"
CT="clab-bgp-diamond-${NODE}"

echo "=== ${NODE}: BGP protocol sessions (state should be Established) ==="
docker exec "$CT" birdc show protocols all "peer_B" 2>/dev/null || true
docker exec "$CT" birdc show protocols

echo
echo "=== ${NODE}: full route table (RIB) ==="
docker exec "$CT" birdc show route

echo
echo "=== ${NODE}: best + all paths to D's prefix 10.10.4.0/24 ==="
docker exec "$CT" birdc show route for 10.10.4.0/24 all
