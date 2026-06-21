#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# deploy.sh — bring up the BGP diamond topology with containerlab.
#
# Runs from the lab root (one level up from this script). containerlab usually
# needs root for netns/veth operations, hence sudo.
#
# Requires: Linux, Docker, containerlab. See README.md.
# -----------------------------------------------------------------------------
set -euo pipefail

# Resolve the lab root (parent of scripts/) so the script works from anywhere.
LAB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$LAB_DIR"

echo "[deploy] Deploying topology from $LAB_DIR/topology.clab.yml ..."
sudo containerlab deploy -t topology.clab.yml

echo
echo "[deploy] Done. Nodes are named clab-bgp-diamond-rtr{A,B,C,D}."
echo "[deploy] Give BGP a few seconds to converge, then run scripts/show-routes.sh"
