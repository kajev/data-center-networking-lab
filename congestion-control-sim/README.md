# Congestion-Control Simulation — TCP Reno vs. CUBIC

A small, deterministic **fluid-flow simulator** that lets several TCP flows
compete for one bottleneck link with a finite (droptail) buffer, and measures
**window dynamics**, **link utilization**, and **inter-flow fairness (Jain's
index)**.

This is the self-built extension of the lab — it is not a packet-accurate
emulator (no per-ACK clocking, SACK, or full TCP state machine). What it models
faithfully is the *control loop* that decides who gets the bandwidth:

| Algorithm | Increase | Decrease on loss | Notes |
|-----------|----------|------------------|-------|
| **Reno**  | AIMD: `+1` segment per RTT in congestion avoidance | `cwnd ×0.5` | window growth is paced by RTT |
| **CUBIC** | `W(t) = C·(t−K)³ + W_max` (concave→convex) | `cwnd ×0.7` | window *target* is anchored to *wall-clock* time, with a TCP-friendly floor of Reno's `+1`/RTT (RFC 8312, `C=0.4`, `β=0.3`) |

Both algorithms react to the **same** droptail loss signal from the shared
queue, so any difference in the results comes purely from the control laws.

## Quick start

```bash
pip install -r ../requirements.txt          # numpy + matplotlib

# Reproduce the committed figures + metrics (writes results/):
python congestion_sim.py --suite

# One-off runs:
python congestion_sim.py --algo both --rtt 0.04 --flows 2      # equal RTT
python congestion_sim.py --rtts 0.02,0.08                       # heterogeneous RTT
python congestion_sim.py --algo cubic --plot results/cubic.png  # custom plot
python congestion_sim.py --json                                 # metrics as JSON
```

From the repo root you can also run `make sim` (regenerates `results/`) and
`make test` (runs the unit tests).

## Results (reproducible with `--suite` — the model is deterministic)

### Scenario 1 — equal RTT (two 40 ms flows): fairness baseline

| Algorithm | Jain fairness | Utilization | Per-flow throughput (pkt/s) |
|-----------|:-------------:|:-----------:|-----------------------------|
| Reno      | **1.000**     | 97.4 %      | 487 / 487                   |
| CUBIC     | **1.000**     | 97.9 %      | 490 / 490                   |

When the competing flows share the same RTT, **both** algorithms converge to a
near-perfect equal split. (CUBIC's smaller-window flow has a shorter cubic `K`,
so it catches up rather than starving.)

![equal-RTT cwnd dynamics](results/cwnd_equal_rtt.png)

### Scenario 2 — heterogeneous RTT (20 ms vs 80 ms): RTT-fairness

| Algorithm | Jain fairness | Utilization | 20 ms flow | 80 ms flow | Ratio |
|-----------|:-------------:|:-----------:|-----------:|-----------:|:-----:|
| Reno      | **0.773**     | 98.4 %      | 758 pkt/s  | 225 pkt/s  | 3.4 : 1 |
| CUBIC     | **0.826**     | 98.5 %      | 719 pkt/s  | 266 pkt/s  | 2.7 : 1 |

This is the headline finding and matches the literature:

* **Reno is strongly RTT-unfair.** Its window grows `+1` per RTT, so throughput
  scales roughly as `1/RTT`. The 20 ms flow takes ~3.4× the 80 ms flow's share.
  (It's 3.4:1 rather than the full 4:1 base-RTT ratio because both flows share one
  FIFO, so the *same* standing queue delay is added to each — effective RTT =
  `base + queue/capacity` — which compresses the ratio.)
* **CUBIC is more RTT-fair.** Its window *target* is anchored to wall-clock time
  rather than RTT, so the long-RTT flow isn't penalized as heavily in where it
  aims (the per-step approach to that target is still RTT-paced in this fluid
  model). The gap narrows (3.4:1 → 2.7:1) and Jain rises from 0.77 to 0.83.

![mixed-RTT cwnd dynamics](results/cwnd_mixed_rtt.png)

### Scenario 3 — high BDP: CUBIC's concave/convex probe

| Algorithm | Jain fairness | Utilization | Per-flow throughput (pkt/s) |
|-----------|:-------------:|:-----------:|-----------------------------|
| Reno      | **1.000**     | 99.6 %      | 4028 / 3941                 |
| CUBIC     | **0.900**     | 99.4 %      | 5306 / 2648                 |

At the small windows of Scenarios 1–2, CUBIC spends most of congestion avoidance
in its **TCP-friendly region** (RFC 8312: grow at least as fast as Reno), so its
cwnd curve resembles Reno's sawtooth. Raise the bandwidth-delay product (here
8000 pkt/s, BDP ≈ 320 segments) and the cubic term dominates, revealing the
characteristic **concave→convex probe** — and CUBIC's greater aggressiveness now
shows as lower fairness (0.90) than Reno (1.000), with the early flow holding a
larger share.

![high-BDP cwnd dynamics](results/cwnd_high_bdp.png)

In this plot Reno's teeth are straight diagonal ramps (linear AIMD) while CUBIC's
teeth curve — fast then flattening into the plateau (concave), then accelerating
again (convex). The initial spike in every scenario is the slow-start overshoot
before the first loss.

## How the model works

A fixed time-step (`dt = 1 ms`) loop over a single FIFO/droptail bottleneck:

1. Each active flow offers traffic at `rate = cwnd / RTT_eff`, where
   `RTT_eff = base_RTT + queue/capacity` (standing queue delay is shared).
2. The queue integrates `(Σ rate − capacity)·dt`, clamped to `[0, buffer]`
   (default buffer = 1 bandwidth-delay product).
3. When the queue hits the buffer ceiling, a **droptail loss episode** fires and
   every flow sharing the saturated queue takes one multiplicative decrease
   (one cut per RTT, enforced by a per-flow cooldown).
4. Otherwise each flow grows its window per its algorithm.
5. Throughput is integrated over the second half of the run (post-warmup);
   `Jain = (Σx)² / (n·Σx²)`, utilization = `Σ throughput / capacity`.

## Files

| File | Purpose |
|------|---------|
| [`congestion_sim.py`](congestion_sim.py) | simulator, controllers, metrics, plotting, CLI |
| [`tests/test_congestion_sim.py`](tests/test_congestion_sim.py) | unit tests for the model physics |
| `results/` | generated figures + `metrics.json` (regenerate with `--suite`) |

## Caveats / honest framing

* Fluid approximation, not a packet simulator — absolute pkt/s numbers are
  illustrative; the *relationships* (Reno vs CUBIC, equal vs mixed RTT) are the
  point.
* Loss is modeled as synchronized droptail overflow; it does not model AQM
  (RED/CoDel), ECN, or bufferbloat dynamics beyond a fixed buffer.
* CUBIC's TCP-friendly region and HyStart are not modeled; the cubic window law
  and `β=0.3` decrease are.
