#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# restore-link.sh — bring the B <-> D link back up (undo fail-link.sh).
#
# Sets rtrB's eth2 back up. The directly-connected /30 returns, the B<->D eBGP
# session re-establishes, and rtrA's best path to 10.10.4.0/24 reverts to the
# pinned primary A->B->D (local_pref 200 wins again).
# -----------------------------------------------------------------------------
set -euo pipefail

echo "[restore] Bringing rtrB eth2 (B-D link, 10.0.24.0/30) UP ..."
docker exec clab-bgp-diamond-rtrB ip link set eth2 up

echo "[restore] Link is up. Allow a few seconds for the B-D session to"
echo "[restore] re-establish, then confirm with: scripts/show-routes.sh"
echo "[restore] Expect rtrA's best path to 10.10.4.0/24 back to A->B->D (lpref 200)."
