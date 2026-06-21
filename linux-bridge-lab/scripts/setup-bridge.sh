#!/usr/bin/env bash
# =============================================================================
# setup-bridge.sh  —  create the Layer-2 bridge br0 on sw1
# =============================================================================
# WHAT: Creates a Linux software bridge (br0) inside the sw1 node and enslaves
#       the four host-facing ports (eth1..eth4) to it. After this runs, sw1 is
#       a working L2 switch: frames arriving on one port are forwarded to the
#       others based on the kernel bridge's learned MAC table.
#
# WHY:  A Linux bridge is the kernel's software equivalent of an Ethernet
#       switch. Each enslaved port becomes a bridge port; the bridge learns the
#       source MAC of every frame against its ingress port (the "FDB" /
#       forwarding database) and forwards by destination MAC, flooding only
#       unknown-unicast / broadcast / multicast. That is precisely the L2
#       behaviour this lab demonstrates — no IP, no routing on sw1.
#
# WHERE: Run this ON sw1, e.g. from the containerlab host:
#            docker exec -it clab-linux-bridge-lab-sw1 bash /scripts/setup-bridge.sh
#        (containerlab bind-mounts the lab dir, so this script is reachable
#         inside the node; adjust the path to wherever you mounted it.)
#
# IDEMPOTENT: safe to re-run. It removes any existing br0 first, then rebuilds,
#             so the end state is always the same regardless of prior runs.
#
# PREREQUISITE: Linux + iproute2 (present in network-multitool). Does NOT run on
#               the author's Windows machine — see README.md "Honest framing".
# =============================================================================

set -euo pipefail

BRIDGE="br0"
PORTS=(eth1 eth2 eth3 eth4)   # the four host-facing switch ports

echo "==> setup-bridge.sh: building L2 bridge '${BRIDGE}' on $(hostname)"

# -----------------------------------------------------------------------------
# 1. Idempotency: if br0 already exists, tear it down so we start clean.
#    Deleting the bridge automatically releases (un-enslaves) its ports.
# -----------------------------------------------------------------------------
if ip link show "${BRIDGE}" &>/dev/null; then
    echo "    '${BRIDGE}' already exists — removing it for a clean rebuild"
    ip link set "${BRIDGE}" down
    ip link del "${BRIDGE}"
fi

# -----------------------------------------------------------------------------
# 2. Create the bridge device.
#    NOTE: we do NOT assign an IP to br0. This switch is L2-only; an IP on br0
#    would turn sw1 into an L3 participant, which is explicitly out of scope.
# -----------------------------------------------------------------------------
echo "    creating bridge device '${BRIDGE}'"
ip link add name "${BRIDGE}" type bridge

# Disable STP. With a single bridge and no loops there is nothing to block, and
# STP's default ~30s listen/learn forwarding delay would otherwise make the
# first pings time out. (In a multi-switch / looped topology you WOULD enable
# STP to prevent broadcast storms.)
ip link set "${BRIDGE}" type bridge stp_state 0

# -----------------------------------------------------------------------------
# 3. Enslave the four switch ports to the bridge and bring everything up.
#    Each "master br0" turns the interface into a bridge port. We also zero the
#    per-port forward delay so ports start forwarding immediately (belt-and-
#    suspenders alongside the STP-off setting above).
# -----------------------------------------------------------------------------
for port in "${PORTS[@]}"; do
    echo "    enslaving ${port} -> ${BRIDGE}"
    ip link set "${port}" down                            # quiesce before reconfiguring
    ip link set "${port}" master "${BRIDGE}"               # make it a bridge port
    ip link set "${port}" type bridge_slave guard off      # ensure STP guards aren't blocking the port
    ip link set "${port}" up                              # bring the port up
done

# Bring the bridge itself up last.
ip link set "${BRIDGE}" up

# -----------------------------------------------------------------------------
# 4. Show the result so the operator (and the README transcript) can confirm
#    all four ports are enslaved and the bridge is up.
# -----------------------------------------------------------------------------
echo
echo "==> bridge link   (ports enslaved to ${BRIDGE}):"
bridge link

echo
echo "==> ip link show type bridge   (the bridge device):"
ip link show type bridge

echo
echo "==> done. '${BRIDGE}' is forwarding at L2 across: ${PORTS[*]}"
