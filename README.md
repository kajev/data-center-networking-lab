# Data-Center Networking Lab

**Python · Linux · containerlab · BGP/BIRD · Terraform · GCP · NumPy**

A hands-on networking portfolio that walks a packet from **Layer 2 forwarding**
up through **BGP routing and convergence**, **TCP congestion control and
fairness**, and out to a **cloud overlay network** — built from CU Boulder
graduate networking coursework (CSCA 5063 / 5073 / 5083) plus a self-built
congestion-control simulation.

> **Honest framing.** This is *graduate-coursework lab work plus a self-built
> simulation* — not production or research infrastructure. It does **not** model
> RDMA or a production data-center fabric. Components that need Linux + Docker
> (containerlab) or real GCP credentials are provided as runnable configs with
> documented commands and **expected** output; the Python pieces (the simulation
> and the BGP router) run anywhere and are covered by unit tests + CI.

[![CI](https://github.com/kajev/data-center-networking-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/kajev/data-center-networking-lab/actions/workflows/ci.yml)

---

## What's inside

| Layer | What it demonstrates | Component | Runs on |
|------:|----------------------|-----------|---------|
| L4 | TCP **Reno vs CUBIC** congestion control, **Jain fairness**, utilization | [`congestion-control-sim/`](congestion-control-sim/) | anywhere (Python) |
| L3 control | BGP **best-path selection**, RIB→FIB, **longest-prefix match**, withdrawals | [`python-bgp-router/`](python-bgp-router/) | anywhere (Python) |
| L3 control | BGP **convergence under link failure** on real BIRD daemons | [`bgp-diamond-lab/`](bgp-diamond-lab/) | Linux + Docker |
| L2 | **MAC learning / forwarding** on a Linux bridge, pcap-verified | [`linux-bridge-lab/`](linux-bridge-lab/) | Linux + Docker |
| Overlay / cloud | **VPC peering + VXLAN overlay + firewall** on GCP | [`cloud-networking/`](cloud-networking/) | GCP (Terraform) |

The full design — addressing, AS numbers, naming, and the convergence scenario —
lives in **[ARCHITECTURE.md](ARCHITECTURE.md)** (the single source of truth every
component conforms to).

---

## Highlights

### Congestion control — Reno vs CUBIC on a shared bottleneck

A deterministic fluid simulator (NumPy + Matplotlib). Two headline results,
reproducible with `make sim` (seed = 42):

* **Equal RTT** → both algorithms share fairly: **Jain ≈ 1.000**, ~97% utilization.
* **Mixed RTT (20 ms vs 80 ms)** → **Reno is strongly RTT-unfair (Jain 0.77,
  ~3.4:1 throughput, ≈ the theoretical 1/RTT law)** while **CUBIC stays fairer
  (Jain 0.83)** thanks to its RTT-independent window growth.

![Reno vs CUBIC under heterogeneous RTT](congestion-control-sim/results/cwnd_mixed_rtt.png)

### BGP control plane — in Python and on real routers

* [`python-bgp-router/`](python-bgp-router/) implements the BGP decision process,
  RIB/FIB, longest-prefix match, and announce/withdraw with AS_PATH loop
  prevention — `python -m bgp_router` shows reconvergence from a primary path
  (via B) to a backup (via C).
* [`bgp-diamond-lab/`](bgp-diamond-lab/) runs the *same* scenario on four BIRD
  routers in containerlab: cut the B–D link and watch rtrA reconverge.

The two are deliberately the same story — one models the logic, one runs it live.

---

## Quick start

```bash
# Python components (no Docker / cloud needed)
pip install -r requirements.txt
make test                 # all unit tests (sim + BGP router)
make sim                  # regenerate the congestion-control figures + metrics
make bgp-demo             # BGP router announce / withdraw / LPM demo

# Terraform (validates without GCP credentials)
make tf-validate

# Labs that need Linux + Docker + containerlab
make lab-up               # deploy the BGP diamond; then `make lab-fail`
make bridge-up            # deploy the Linux bridge lab
```

> No `make`? Each component README lists the equivalent plain commands
> (e.g. `cd congestion-control-sim && python congestion_sim.py --suite`).

See **[TESTING.md](TESTING.md)** for the full testing strategy: 36 Python unit
tests, the Terraform validation flow, and how the containerlab labs are verified.

---

## Skills demonstrated

**Networking:** TCP/IP, UDP, BGP routing & convergence, congestion control
(Reno/CUBIC), Jain fairness, longest-prefix match, RIB/FIB, Linux bridging (L2),
network namespaces, VXLAN overlays, VPC peering, firewalling, SDN concepts.

**Tooling:** Python (NumPy, Matplotlib, pytest), BIRD, containerlab/Docker,
Terraform, GCP, Linux iproute2, GitHub Actions CI.

---

## Repository layout

```
data-center-networking-lab/
├── ARCHITECTURE.md            # single source of truth: addressing, AS plan, scenario
├── congestion-control-sim/    # Reno vs CUBIC fluid simulation (+ tests, figures)
├── python-bgp-router/          # simplified BGP speaker: RIB/FIB/LPM (+ tests, demo)
├── bgp-diamond-lab/            # containerlab + BIRD diamond, link-failure reconvergence
├── linux-bridge-lab/           # br0 L2 forwarding, pcap-verified
├── cloud-networking/           # Terraform: GCP VPC peering + VXLAN overlay + firewall
├── .github/workflows/ci.yml    # lint + tests + sim smoke + terraform validate
├── Makefile                    # convenience targets
└── requirements.txt
```

## License

[MIT](LICENSE) © 2026 kajev
