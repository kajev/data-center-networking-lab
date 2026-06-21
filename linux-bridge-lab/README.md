# linux-bridge-lab — Layer-2 forwarding with a Linux bridge (`br0`)

**Course:** CSCA 5073 (Network Systems) · part of the *Data-Center Networking Lab* portfolio.
**Single source of truth for addressing:** [`../ARCHITECTURE.md`](../ARCHITECTURE.md) §3.4.

## Overview

This lab builds a software Ethernet switch out of a **Linux bridge** (`br0`) and
proves it forwards traffic at **Layer 2** — no IP router, no routing protocol.
One switch node (`sw1`) connects four hosts (`h1`–`h4`); all four sit in a single
broadcast domain (`10.20.0.0/24`). We then *prove* the switching behaviour two
ways:

1. **MAC learning** — after `h1` talks to its peers, `bridge fdb show` on `sw1`
   lists each host's source MAC against the port it was learned on.
2. **On-the-wire capture** — `tcpdump` on `br0` shows the ARP `who-has`/`is-at`
   broadcast exchange followed by the unicast ICMP echo request/reply, all
   forwarded by the bridge at L2.

> **What a Linux bridge does (the one paragraph to remember).** A bridge is the
> kernel's software Ethernet switch. Every port enslaved to it (`ip link set
> ethX master br0`) becomes a switch port. For each incoming frame the bridge
> records *source MAC → ingress port* in its **forwarding database (FDB)**. To
> forward, it looks up the *destination MAC*: a known unicast goes out the one
> learned port; an **unknown unicast, broadcast, or multicast is flooded** out
> every other port. That is exactly how a hardware switch behaves — here it is
> just the Linux `bridge` module instead of an ASIC.

## ASCII topology

```
        h1 (.11)                      h2 (.12)
        00:..:01                      00:..:02
           \                            /
          eth1                        eth1
             \                        /
            sw1:eth1            sw1:eth2
              \                      /
               +--------------------+
               |   sw1   /   br0    |   <-- Linux bridge: L2 only, NO IP
               +--------------------+
              /                      \
            sw1:eth4            sw1:eth3
             /                        \
          eth1                        eth1
           /                            \
        h4 (.14)                      h3 (.13)
        00:..:04                      00:..:03

      Shared broadcast domain: 10.20.0.0/24   (no L3 router anywhere)
```

| Node | Role         | IP             | MAC                  | Port on sw1 |
|------|--------------|----------------|----------------------|-------------|
| sw1  | bridge (br0) | — (L2 only)    | —                    | —           |
| h1   | host         | 10.20.0.11/24  | `00:00:00:00:00:01`  | eth1        |
| h2   | host         | 10.20.0.12/24  | `00:00:00:00:00:02`  | eth2        |
| h3   | host         | 10.20.0.13/24  | `00:00:00:00:00:03`  | eth3        |
| h4   | host         | 10.20.0.14/24  | `00:00:00:00:00:04`  | eth4        |

Addresses, MAC suffixes, and link map all conform to **ARCHITECTURE.md §3.4**.

## Honest framing — requires Linux, not run on the author's machine

This lab is **graduate coursework**, not production or research infrastructure.
containerlab needs **Linux + Docker**, so it **cannot be deployed on the
author's Windows 11 machine**. The commands below are correct and reproducible
on a Linux host; the transcripts in **Expected output** are the *expected*
results of running them — they are illustrative, **not** captured from a run on
the author's box. Nothing here models RDMA or a real data-center fabric; it is a
focused demonstration of kernel L2 bridging and MAC learning.

## Prerequisites

- **Linux** host (bridging + network namespaces are Linux kernel features).
- **Docker** (containerlab runs each node as a container).
- **containerlab** ≥ 0.50 — install:
  `bash -c "$(curl -sL https://get.containerlab.dev)"`.
- The lab uses one image, `ghcr.io/srl-labs/network-multitool` (pulled
  automatically on first deploy). It bundles `iproute2`, `bridge`, `tcpdump`,
  and `ping`.

## Files

| File                     | Purpose                                                        |
|--------------------------|----------------------------------------------------------------|
| `topology.clab.yml`      | containerlab topology: `sw1` + `h1..h4`, four links, host IPs/MACs. |
| `scripts/setup-bridge.sh`| On `sw1`: create `br0`, enslave `eth1..eth4`, bring it up.      |
| `scripts/verify-l2.sh`   | Ping h2/h3/h4 from h1; show learned FDB + ARP table.           |
| `scripts/capture.sh`     | `tcpdump` ARP+ICMP on `br0` during a ping; writes `.pcap`.     |

## Exact commands to run

All commands run from this directory on a Linux host. containerlab names
containers `clab-<labname>-<node>`, e.g. `clab-linux-bridge-lab-sw1`.

```bash
# 0. (optional) syntax-check the topology without deploying
containerlab inspect --topo topology.clab.yml   # or: containerlab graph -t topology.clab.yml

# 1. Deploy the topology (pulls the image on first run)
sudo containerlab deploy --topo topology.clab.yml

# 2. Build the L2 bridge on sw1
#    containerlab bind-mounts the lab dir into each node under the lab path;
#    if your mount differs, copy the script in or run the body manually.
sudo docker exec clab-linux-bridge-lab-sw1 bash /scripts/setup-bridge.sh
#    (or, if not mounted:)
#    sudo docker cp scripts/setup-bridge.sh clab-linux-bridge-lab-sw1:/tmp/
#    sudo docker exec clab-linux-bridge-lab-sw1 bash /tmp/setup-bridge.sh

# 3. Verify L2 forwarding + MAC learning
sudo bash scripts/verify-l2.sh

# 4. Capture the ARP + ICMP exchange to a .pcap
sudo bash scripts/capture.sh
#    -> writes ./l2-capture.pcap (open in Wireshark)

# 5. Tear down
sudo containerlab destroy --topo topology.clab.yml --cleanup
```

---

## Expected output

> These transcripts are the **expected** results on a Linux host. Exact byte
> counts, timings, and the order of self/permanent FDB rows will vary run to
> run; the *shape* — four learned host MACs on four ports, and ARP-then-ICMP in
> the capture — is what matters.

### `setup-bridge.sh` — bridge built, four ports enslaved

```text
==> setup-bridge.sh: building L2 bridge 'br0' on sw1
    creating bridge device 'br0'
    enslaving eth1 -> br0
    enslaving eth2 -> br0
    enslaving eth3 -> br0
    enslaving eth4 -> br0

==> bridge link   (ports enslaved to br0):
2: eth1: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 master br0 state forwarding priority 32 cost 4
3: eth2: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 master br0 state forwarding priority 32 cost 4
4: eth3: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 master br0 state forwarding priority 32 cost 4
5: eth4: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 master br0 state forwarding priority 32 cost 4

==> ip link show type bridge   (the bridge device):
6: br0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc noqueue state UP mode DEFAULT group default qlen 1000
    link/ether 00:00:00:00:00:01 brd ff:ff:ff:ff:ff:ff

==> done. 'br0' is forwarding at L2 across: eth1 eth2 eth3 eth4
```

All four ports show `master br0 state forwarding` — STP is off, so they forward
immediately rather than sitting in `listening`/`learning` for ~30 s.

### `verify-l2.sh` — reachability + MAC learning

```text
============================================================
 STEP 2 — h1 pings h2, h3, h4 (drives MAC learning on br0)
============================================================
--- h1 -> 10.20.0.12 ---
PING 10.20.0.12 (10.20.0.12) 56(84) bytes of data.
64 bytes from 10.20.0.12: icmp_seq=1 ttl=64 time=0.123 ms
64 bytes from 10.20.0.12: icmp_seq=2 ttl=64 time=0.061 ms
64 bytes from 10.20.0.12: icmp_seq=3 ttl=64 time=0.058 ms

--- 10.20.0.12 ping statistics ---
3 packets transmitted, 3 received, 0% packet loss, time 2041ms
rtt min/avg/max/mdev = 0.058/0.080/0.123/0.030 ms

--- h1 -> 10.20.0.13 ---
... (3 received, 0% packet loss) ...

--- h1 -> 10.20.0.14 ---
... (3 received, 0% packet loss) ...
```

> Because `verify-l2.sh` flushes the FDB first, the very first echo to a host can
> occasionally be lost to ARP resolution (you'd see `3 transmitted, 2 received`);
> that single drop is harmless and is explained in Troubleshooting below. Once the
> bridge has learned the MAC, the rest are unicast-forwarded with no loss.

```
============================================================
 STEP 3 — sw1 learned MAC table  (bridge fdb show)
============================================================
Expect host MACs :01..:04 each on its own port (eth1..eth4):
00:00:00:00:00:02 dev eth2 master br0
00:00:00:00:00:03 dev eth3 master br0
00:00:00:00:00:04 dev eth4 master br0
00:00:00:00:00:01 dev eth1 master br0
33:33:00:00:00:01 dev eth1 self permanent
01:00:5e:00:00:01 dev eth1 self permanent
... (permanent/self multicast + each port's own MAC) ...

------------------------------------------------------------
 Same table, filtered to the four learned host MACs only:
------------------------------------------------------------
00:00:00:00:00:02 dev eth2 master br0
00:00:00:00:00:03 dev eth3 master br0
00:00:00:00:00:04 dev eth4 master br0
00:00:00:00:00:01 dev eth1 master br0

============================================================
 STEP 4 — h1 neighbour/ARP table  (IP <-> MAC it resolved)
============================================================
Expect entries for .12/.13/.14 mapped to MACs :02/:03/:04:
10.20.0.12 lladdr 00:00:00:00:00:02 REACHABLE
10.20.0.13 lladdr 00:00:00:00:00:03 REACHABLE
10.20.0.14 lladdr 00:00:00:00:00:04 REACHABLE

==> verify-l2.sh complete. ...
```

**What this proves.** The four host MACs `:01`–`:04` each appear on their own
port (`eth1`–`eth4`) in the FDB. The bridge learned them by recording the source
MAC of frames as they ingressed — classic transparent-bridge MAC learning. The
host's ARP table separately confirms IP→MAC resolution happened over the
flooded ARP broadcast.

### `capture.sh` — ARP `who-has`/`is-at` then ICMP echo/reply

`tcpdump -e` on `br0` (link-layer headers shown). First the **broadcast ARP**
(flooded by the bridge to every port), then the **unicast ICMP** forwarded only
between h1 and h2's ports:

```text
==> capture summary (from /tmp/l2-capture.pcap, link-layer headers shown):
------------------------------------------------------------
# ARP: h1 broadcasts "who has 10.20.0.12?" -> bridge floods it; h2 replies
00:00:00:00:00:01 > ff:ff:ff:ff:ff:ff, ethertype ARP (0x0806), length 42:
    Request who-has 10.20.0.12 tell 10.20.0.11, length 28
00:00:00:00:00:02 > 00:00:00:00:00:01, ethertype ARP (0x0806), length 42:
    Reply 10.20.0.12 is-at 00:00:00:00:00:02, length 28

# ICMP: now-unicast echo request/reply, forwarded at L2 by the bridge
00:00:00:00:00:01 > 00:00:00:00:00:02, ethertype IPv4 (0x0800), length 98:
    10.20.0.11 > 10.20.0.12: ICMP echo request, id 12, seq 1, length 64
00:00:00:00:00:02 > 00:00:00:00:00:01, ethertype IPv4 (0x0800), length 98:
    10.20.0.12 > 10.20.0.11: ICMP echo reply,   id 12, seq 1, length 64
... (seq 2, 3, 4 echo request/reply pairs) ...
------------------------------------------------------------

==> copying pcap to ./l2-capture.pcap
==> done. Open ./l2-capture.pcap in Wireshark, ...
```

**Reading the trace.**
- The ARP **request** has destination MAC `ff:ff:ff:ff:ff:ff` (broadcast); the
  bridge floods it out every port because broadcast is never in the FDB.
- The ARP **reply** is unicast back to `00:..:01`; by now the bridge has learned
  `00:..:01` on `eth1`, so it forwards the reply only toward h1.
- The **ICMP** frames are unicast between the two host MACs and are switched
  port-to-port — never flooded — because both MACs are now in the FDB. This is
  the L2 forwarding the lab set out to demonstrate, with no L3 router involved.

## Troubleshooting

- **First ping times out, rest succeed:** that single drop is just ARP
  resolution; it disappears once the neighbour entry exists. STP is disabled so
  it should *not* be a 30 s forwarding-delay stall.
- **FDB shows no host MACs:** confirm `setup-bridge.sh` ran on `sw1` and that
  `bridge link` lists `eth1..eth4` as `master br0 state forwarding`.
- **`bridge fdb show` entries vanish:** dynamic FDB entries age out (default
  ~300 s). Re-run a ping to relearn, then inspect immediately.

## References

- `ip-link(8)`, `bridge(8)` — iproute2 bridge management.
- Linux kernel `Documentation/networking/bridge.rst` — bridge/FDB behaviour.
- containerlab docs: <https://containerlab.dev>.
