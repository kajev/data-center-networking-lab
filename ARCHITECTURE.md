# Architecture — Data-Center Networking Lab

This document is the **single source of truth** for the lab: addressing, AS numbers,
naming conventions, and how the five components fit together. Every config file,
script, and README in this repository conforms to the plans below.

> **Honest framing.** This repository is built from graduate networking coursework
> (CU Boulder CSCA 5063 / 5073 / 5083) plus a self-built congestion-control
> simulation. It is a *learning lab*, not production or research infrastructure.
> It does **not** model RDMA, a real production data-center fabric, or carrier-grade
> routing. Where a component cannot be fully executed on every host (e.g.
> containerlab needs Linux + Docker), the README documents the exact commands and
> the expected output so the work is reproducible and defensible.

---

## 1. Component map

```
data-center-networking-lab/
├── congestion-control-sim/   ★ self-built extension  — Python/NumPy/Matplotlib
│                                TCP Reno (AIMD) vs CUBIC on a shared droptail
│                                bottleneck; window dynamics, link utilization,
│                                Jain's fairness index.
│
├── python-bgp-router/          CSCA 5063 — a simplified BGP speaker in pure Python:
│                                announcements/withdrawals, RIB + FIB, best-path
│                                selection, longest-prefix-match forwarding.
│
├── bgp-diamond-lab/            CSCA 5073 — four-router diamond in containerlab
│                                running BIRD; eBGP peering incl. a B–C cross-link;
│                                inject a link failure and observe reconvergence.
│
├── linux-bridge-lab/           CSCA 5073 — a Linux bridge (br0) doing Layer-2
│                                forwarding across four hosts; verified with pcap.
│
└── cloud-networking/           CSCA 5083 — Terraform on GCP: two VPCs with VPC
                                 peering, a VXLAN (UDP 4789) overlay between VMs,
                                 and firewall rules.
```

Each component is **self-contained** (its own README + runnable artifacts) so it can
be demoed in isolation, but they share one consistent addressing story (below).

---

## 2. The networking "story" the lab tells

A packet's life, layer by layer, is covered by exactly one component:

| Layer | Concept | Component |
|------:|---------|-----------|
| L2 | MAC learning / forwarding on a bridge | `linux-bridge-lab` |
| L3 control | BGP path selection / RIB→FIB / LPM | `python-bgp-router` |
| L3 control | BGP convergence under failure (real daemon) | `bgp-diamond-lab` |
| L4 | Congestion control & fairness on a bottleneck | `congestion-control-sim` |
| Overlay/Cloud | VPC peering + VXLAN overlay + firewall | `cloud-networking` |

---

## 3. Address plan (labs)

### 3.1 BGP diamond — AS numbers (private 4-byte range)

| Router | ASN   | Router-ID      | Advertised prefix |
|--------|-------|----------------|-------------------|
| rtrA   | 65001 | 10.255.255.1   | 10.10.1.0/24      |
| rtrB   | 65002 | 10.255.255.2   | 10.10.2.0/24      |
| rtrC   | 65003 | 10.255.255.3   | 10.10.3.0/24      |
| rtrD   | 65004 | 10.255.255.4   | 10.10.4.0/24      |

### 3.2 BGP diamond — point-to-point links (/30)

| Link    | Subnet         | Near end          | Far end           |
|---------|----------------|-------------------|-------------------|
| A ↔ B   | 10.0.12.0/30   | rtrA `.1` (eth1)  | rtrB `.2` (eth1)  |
| A ↔ C   | 10.0.13.0/30   | rtrA `.1` (eth2)  | rtrC `.2` (eth1)  |
| B ↔ C   | 10.0.23.0/30   | rtrB `.1` (eth3)  | rtrC `.2` (eth3)  |  ← added cross-peering
| B ↔ D   | 10.0.24.0/30   | rtrB `.1` (eth2)  | rtrD `.2` (eth1)  |
| C ↔ D   | 10.0.34.0/30   | rtrC `.1` (eth2)  | rtrD `.2` (eth2)  |

```
                 10.10.1.0/24
                     (A)
                    /   \
            10.0.12/30   10.0.13/30
                  /        \
               (B)──10.0.23/30──(C)        ← B–C cross-peering (the added link)
                  \        /
            10.0.24/30   10.0.34/30
                    \   /
                     (D)
                 10.10.4.0/24
```

### 3.3 Convergence scenario (what we demonstrate)

1. **Steady state.** Every router learns every prefix over eBGP. At rtrA the best
   path to D's `10.10.4.0/24` is **A → B → D** — it is a 2-AS-hop path and we pin it
   as primary with `local_pref 200` on routes imported from rtrB.
2. **Failure.** We administratively cut the **B ↔ D** link (`containerlab`/`docker`
   link down).
3. **Local repair at B.** rtrB loses its *direct* route to D but **re-learns D via
   the B–C cross-peering**: B → C → D. This is the concrete payoff of adding the
   B–C session — B stays reachable to D's prefix and re-advertises it to A with a
   longer AS_PATH (`65002 65003 65004`).
4. **Reconvergence at A.** Here is the subtlety that makes the lab worth doing:
   `local_pref` is evaluated **before** AS_PATH length, and only routes from B
   carry the `200` pin. So even though B's path to D is now 3 AS hops vs C's 2, A
   **keeps B as its next hop** — the traffic simply **detours across the
   cross-link: A → B → C → D**. The proof of the reroute is the AS_PATH A sees for
   `10.10.4.0/24` growing from `65002 65004` to `65002 65003 65004` (next hop
   unchanged at `10.0.12.2`), and B's own next hop for D flipping from D
   (`10.0.24.2`) to C (`10.0.23.2`).

> The B–C cross-link is therefore *in the repaired data path* — which is exactly
> why it was added. (If the cross-link were also down, B would have no path to D,
> would withdraw the prefix, and A would fall back to its only remaining route,
> A → C → D. That pure-withdrawal case is what
> [`python-bgp-router`](python-bgp-router/)'s demo illustrates on the control plane.)

### 3.4 Linux bridge lab

| Node    | Role            | IP (on br0 segment) | MAC suffix |
|---------|-----------------|---------------------|------------|
| sw1     | bridge (br0)    | — (L2 only)         | —          |
| h1      | host            | 10.20.0.11/24       | …:01       |
| h2      | host            | 10.20.0.12/24       | …:02       |
| h3      | host            | 10.20.0.13/24       | …:03       |
| h4      | host            | 10.20.0.14/24       | …:04       |

All four hosts share broadcast domain `10.20.0.0/24`. `br0` lives inside `sw1`;
host links are enslaved to it. We verify MAC learning (`bridge fdb show`) and
capture ARP + ICMP with `tcpdump` to prove L2 forwarding (no L3 router involved).

---

## 4. Address plan (cloud — GCP)

Two VPCs in one project, connected by VPC peering, with a VXLAN overlay between one
VM in each VPC.

| VPC        | Subnet (region)            | CIDR           | VM        | Private IP   |
|------------|----------------------------|----------------|-----------|--------------|
| `vpc-east` | `subnet-east` (us-east1)   | 10.30.0.0/24   | `vm-east` | 10.30.0.10   |
| `vpc-west` | `subnet-west` (us-west1)   | 10.31.0.0/24   | `vm-west` | 10.31.0.10   |

- **VPC peering** (`vpc-east` ↔ `vpc-west`) gives the two VMs native private L3
  reachability.
- **VXLAN overlay**: each VM brings up a `vxlan0` interface (VNI 100, UDP 4789) over
  the peered underlay, creating an L2 overlay segment `10.200.0.0/24`
  (`vm-east` 10.200.0.1, `vm-west` 10.200.0.2). Set up via instance startup scripts.
- **Firewall**: explicit allow rules for intra-overlay ICMP, SSH (IAP range only),
  and **UDP 4789** (VXLAN) between the subnets; default-deny otherwise.

> `terraform validate` / `fmt` are run in CI. `terraform apply` is **not** run here
> (it needs real GCP credentials + billing); the README documents the apply/destroy
> flow and the expected `terraform plan` shape.

---

## 5. Conventions

- **Languages/tools**: Python 3.11+ (sim, BGP router), BIRD 2.x (diamond lab),
  iproute2 (bridge lab), Terraform ≥ 1.5 + Google provider (cloud).
- **Python style**: standard library + NumPy/Matplotlib only for the sim; the BGP
  router is pure standard library (`ipaddress`, `dataclasses`). Tests use `pytest`.
- **Determinism**: the simulation has no stochastic element, so README numbers are
  produced by the committed code (`make sim`) and reproduce bit-for-bit.
- **Naming**: routers `rtrA..rtrD`, hosts `h1..h4`, switch `sw1`, VMs `vm-east/west`.
- **Subnets**: lab underlay in `10.0.0.0/16`, lab customer prefixes in `10.10.0.0/16`,
  bridge segment `10.20.0.0/24`, cloud underlay `10.30.0.0/15`, overlay `10.200.0.0/24`.

---

## 6. CI

GitHub Actions (`.github/workflows/ci.yml`) runs on every push/PR:

1. **lint** — `ruff` over all Python.
2. **test** — `pytest` for `congestion-control-sim` and `python-bgp-router`.
3. **sim-smoke** — run the simulation headless and assert the fairness/utilization
   metrics land in expected ranges (guards against regressions in the model).
4. **terraform** — `terraform fmt -check` + `terraform init -backend=false` +
   `terraform validate` for `cloud-networking`.

Containerlab topologies are syntax-checked locally (`containerlab inspect`/`graph`);
CI does not spin up Docker-in-Docker for them.
