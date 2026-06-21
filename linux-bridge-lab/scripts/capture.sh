#!/usr/bin/env bash
# =============================================================================
# capture.sh  —  packet-capture proof of L2 forwarding (ARP + ICMP) on br0
# =============================================================================
# WHAT: Starts tcpdump on sw1 capturing ARP and ICMP, then (from h1) clears the
#       ARP cache and pings h2 so we capture the FULL exchange from scratch:
#         ARP who-has 10.20.0.12 -> ARP reply (is-at MAC)  [broadcast, flooded]
#         ICMP echo request 10.20.0.11 -> .12 -> echo reply [unicast, forwarded]
#       Writes a .pcap to disk and also prints a human-readable summary.
#
# WHY:  This is the on-the-wire evidence that frames are being switched at L2.
#       Capturing on the bridge interface br0 shows every frame the bridge
#       sees; capturing on a single port (eth1) shows just that port's traffic.
#       We capture on br0 by default because it observes the whole segment.
#
# WHERE: Run from the containerlab HOST. Default capture point is sw1:br0.
#        Override with:   IFACE=eth1 bash capture.sh
#
# OUTPUT: writes /tmp/l2-capture.pcap INSIDE sw1, then copies it out to
#         ./l2-capture.pcap next to this lab so you can open it in Wireshark.
#
# PREREQUISITE: lab deployed + setup-bridge.sh run on sw1. Linux + tcpdump only.
# =============================================================================

set -euo pipefail

LAB="linux-bridge-lab"
PFX="clab-${LAB}"
SW="${PFX}-sw1"

IFACE="${IFACE:-br0}"            # capture point on sw1 (override: IFACE=eth1)
PCAP_IN="/tmp/l2-capture.pcap"   # path inside the sw1 container
PCAP_OUT="./l2-capture.pcap"     # copied out to the host
PINGS="${PINGS:-4}"              # number of ICMP echoes to send

echo "==> capture.sh: tcpdump on sw1:${IFACE}, then h1 pings h2"

# -----------------------------------------------------------------------------
# 1. Start tcpdump in the background INSIDE sw1.
#    Filter "arp or icmp" keeps the trace focused on the two protocols that
#    prove L2 delivery: ARP (how h1 learns h2's MAC) and ICMP (the actual
#    echo/reply forwarded by the bridge).
#      -i ${IFACE}  capture on the bridge (or a port)
#      -nn          do not resolve names/ports (faster, clearer)
#      -e           print link-layer (Ethernet) headers -> shows src/dst MAC
#      -w ${PCAP_IN} write raw packets to a .pcap for Wireshark
# -----------------------------------------------------------------------------
echo "    starting tcpdump (arp or icmp) -> ${PCAP_IN}"
docker exec "${SW}" rm -f "${PCAP_IN}" 2>/dev/null || true
docker exec -d "${SW}" tcpdump -i "${IFACE}" -nn -e -w "${PCAP_IN}" "arp or icmp"

# Give tcpdump a moment to attach to the interface before generating traffic.
sleep 1

# -----------------------------------------------------------------------------
# 2. Generate the traffic to capture.
#    Delete h1's ARP entry for h2 first so we capture the ARP resolution too,
#    not just the ICMP (otherwise a cached MAC would skip the who-has/is-at).
# -----------------------------------------------------------------------------
echo "    clearing h1 ARP cache for 10.20.0.12, then pinging h2 (${PINGS}x)"
docker exec "${PFX}-h1" ip neigh flush dev eth1 || true
docker exec "${PFX}-h1" ping -c"${PINGS}" -W2 10.20.0.12 || true

# Let the last reply land in the capture before we stop tcpdump.
sleep 1

# -----------------------------------------------------------------------------
# 3. Stop tcpdump.
# -----------------------------------------------------------------------------
echo "    stopping tcpdump"
docker exec "${SW}" pkill -INT tcpdump || true
sleep 1

# -----------------------------------------------------------------------------
# 4. Human-readable summary: re-read the saved pcap and print it with Ethernet
#    headers so the ARP broadcast and the unicast ICMP forwarding are visible.
# -----------------------------------------------------------------------------
echo
echo "==> capture summary (from ${PCAP_IN}, link-layer headers shown):"
echo "------------------------------------------------------------"
docker exec "${SW}" tcpdump -nn -e -r "${PCAP_IN}"
echo "------------------------------------------------------------"

# -----------------------------------------------------------------------------
# 5. Copy the pcap out to the host for offline analysis (Wireshark).
# -----------------------------------------------------------------------------
echo
echo "==> copying pcap to ${PCAP_OUT}"
docker cp "${SW}:${PCAP_IN}" "${PCAP_OUT}"
echo "==> done. Open ${PCAP_OUT} in Wireshark, or re-read with:"
echo "    tcpdump -nn -e -r ${PCAP_OUT}"
