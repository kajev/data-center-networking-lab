#!/usr/bin/env python3
"""TCP Reno vs. CUBIC on a shared droptail bottleneck.

A small, deterministic fluid-flow simulator that lets several TCP flows compete
for one bottleneck link with a finite (droptail) buffer. It measures, per run:

* congestion-window dynamics over time (the classic Reno "sawtooth" vs. the
  CUBIC concave/convex probe),
* bottleneck link utilization, and
* inter-flow fairness via **Jain's fairness index**.

The model is intentionally simple — it is a *teaching / portfolio* simulation,
not a packet-accurate network emulator (no per-packet ACK clocking, no SACK,
no real TCP state machine). What it captures faithfully is the control-loop
behaviour that determines fairness and utilization:

    Reno   — Additive-Increase / Multiplicative-Decrease (AIMD):
             +1 segment per RTT in congestion avoidance, cwnd x0.5 on loss.
    CUBIC  — window follows  W(t) = C*(t - K)^3 + W_max  after a loss, with a
             gentler multiplicative decrease (cwnd x0.7 on loss).

Both algorithms react to the *same* droptail loss signal produced by the shared
queue, so the only difference in the results comes from the control laws
themselves.

Run ``python congestion_sim.py --help`` for options, or ``make sim`` from the
repo root to reproduce the committed figures and metrics.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np

Algo = Literal["reno", "cubic"]

# --- CUBIC constants (RFC 8312) -------------------------------------------------
CUBIC_C = 0.4            # aggressiveness / scaling constant
CUBIC_BETA = 0.3         # multiplicative decrease: W_new = (1 - beta) * W_max = 0.7 * W_max
MIN_CWND = 2.0           # never let a window collapse fully to zero


# ------------------------------------------------------------------------------
# Per-flow congestion controllers
# ------------------------------------------------------------------------------
@dataclass
class Flow:
    """One TCP flow and its congestion-control state.

    cwnd is tracked in *segments* (packets). ``delivered`` accumulates packets
    successfully forwarded by the bottleneck and is the basis for throughput
    and fairness measurements.
    """

    flow_id: int
    algo: Algo
    base_rtt: float            # seconds (propagation + transmission, excludes queueing)
    start_time: float = 0.0    # flow becomes active at this sim time

    cwnd: float = 1.0
    ssthresh: float = 1e9
    slow_start: bool = True

    # CUBIC epoch state
    w_max: float = 0.0
    epoch_start: float = -1.0
    k: float = 0.0            # time to climb back to W_max
    origin: float = 0.0       # plateau the cubic curve is centred on

    last_loss_time: float = -1e9
    delivered: float = 0.0

    # history for plotting
    t_hist: list[float] = field(default_factory=list)
    cwnd_hist: list[float] = field(default_factory=list)

    def active(self, t: float) -> bool:
        return t >= self.start_time

    def rate(self, rtt_eff: float) -> float:
        """Offered sending rate in packets/sec = cwnd / RTT."""
        return self.cwnd / rtt_eff

    # -- window growth (called every dt while active and not in loss cooldown) --
    def grow(self, dt: float, rtt_eff: float, t: float) -> None:
        if self.slow_start:
            # Slow start: exponential growth. Integrating dW/dt = W/RTT gives an
            # ~e-fold increase per RTT in this continuous (fluid) approximation,
            # not a literal per-ACK doubling.
            self.cwnd += self.cwnd * (dt / rtt_eff)
            if self.cwnd >= self.ssthresh:
                self.slow_start = False
            return

        if self.algo == "reno":
            # Congestion avoidance: +1 segment per RTT.
            self.cwnd += dt / rtt_eff
        else:  # cubic
            self._grow_cubic(dt, rtt_eff, t)

    def _grow_cubic(self, dt: float, rtt_eff: float, t: float) -> None:
        if self.epoch_start < 0:
            # First congestion-avoidance step of a new epoch.
            self.epoch_start = t
            if self.cwnd < self.w_max:
                # K = cbrt(W_max * beta / C): time to climb back to W_max.
                self.k = float(np.cbrt(self.w_max * CUBIC_BETA / CUBIC_C))
            else:
                self.k = 0.0
            self.origin = max(self.w_max, self.cwnd)

        elapsed = t - self.epoch_start
        # W(t) = C * (t - K)^3 + W_max   (here ``origin`` plays the role of W_max)
        target = CUBIC_C * (elapsed - self.k) ** 3 + self.origin
        cubic_delta = target - self.cwnd

        # TCP-friendly region (RFC 8312 sec. 4.2, simplified): CUBIC must grow at
        # least as fast as standard Reno (+1 segment / RTT). We take the MAX of the
        # cubic increment and the Reno-equivalent increment. This both guarantees
        # CUBIC never stalls AND keeps it fair to Reno. A consequence worth knowing:
        # at small windows / short epochs the cubic term is < 1 seg/RTT, so CUBIC
        # runs in this Reno-like region and its cwnd curve resembles Reno's; the
        # distinctive concave->convex cubic shape only dominates at larger BDP
        # (see the high-BDP scenario in the suite).
        reno_delta = 1.0
        delta_per_rtt = max(cubic_delta, reno_delta)
        self.cwnd += delta_per_rtt * (dt / rtt_eff)

    # -- loss reaction (one multiplicative decrease per congestion episode) ----
    def on_loss(self, t: float, rtt_eff: float) -> bool:
        """React to a droptail loss. Returns True if a reduction was applied.

        A per-flow cooldown of one RTT prevents a single buffer-overflow episode
        from triggering multiple back-to-back reductions (mirrors one cwnd cut
        per loss-recovery window in real TCP).
        """
        if t - self.last_loss_time < rtt_eff:
            return False
        self.last_loss_time = t
        self.slow_start = False

        if self.algo == "reno":
            self.ssthresh = max(self.cwnd / 2.0, MIN_CWND)
            self.cwnd = self.ssthresh                      # x0.5
        else:  # cubic
            self.w_max = self.cwnd
            self.cwnd = max(self.cwnd * (1.0 - CUBIC_BETA), MIN_CWND)  # x0.7
            self.ssthresh = self.cwnd
            self.epoch_start = -1.0                         # start a fresh cubic epoch
        return True

    def record(self, t: float) -> None:
        self.t_hist.append(t)
        self.cwnd_hist.append(self.cwnd)


# ------------------------------------------------------------------------------
# Bottleneck + simulator
# ------------------------------------------------------------------------------
@dataclass
class Bottleneck:
    capacity: float    # packets/sec the link can drain
    buffer: float      # droptail buffer size in packets
    queue: float = 0.0


class Simulator:
    def __init__(
        self,
        algo: Algo,
        n_flows: int = 2,
        capacity: float = 1000.0,
        buffer: float | None = None,
        base_rtt: float = 0.040,
        rtts: list[float] | None = None,
        duration: float = 60.0,
        dt: float = 0.001,
        stagger: float = 10.0,
        warmup_frac: float = 0.5,
    ) -> None:
        self.algo = algo
        self.capacity = float(capacity)
        # Per-flow base RTTs: explicit list (``rtts``) or homogeneous ``base_rtt``.
        if rtts is not None:
            n_flows = len(rtts)
            flow_rtts = list(rtts)
        else:
            flow_rtts = [base_rtt] * n_flows
        # Default buffer = 1 bandwidth-delay product at the *max* RTT (rule of thumb).
        bdp = capacity * max(flow_rtts)
        self.buffer = float(buffer) if buffer is not None else max(bdp, 10.0)
        self.base_rtt = base_rtt
        self.duration = duration
        self.dt = dt
        self.warmup_frac = warmup_frac

        self.link = Bottleneck(capacity=self.capacity, buffer=self.buffer)
        self.flows = [
            Flow(
                flow_id=i,
                algo=algo,
                base_rtt=flow_rtts[i],
                start_time=i * stagger,   # stagger flow starts so convergence is observable
            )
            for i in range(n_flows)
        ]

        # time series for the aggregate link
        self.t_series: list[float] = []
        self.util_series: list[float] = []
        self.queue_series: list[float] = []

    # -- core loop -------------------------------------------------------------
    def run(self) -> SimResult:
        steps = int(self.duration / self.dt)
        cap, dt = self.capacity, self.dt
        measure_start = self.duration * self.warmup_frac
        measured = {f.flow_id: 0.0 for f in self.flows}
        measured_time = 0.0

        for step in range(steps):
            t = step * dt
            active = [f for f in self.flows if f.active(t)]

            if not active:
                self._record_link(t, delivered_rate=0.0)
                continue

            # Standing queueing delay is shared (one FIFO queue); each flow's
            # effective RTT adds it to that flow's own base (propagation) RTT.
            qdelay = self.link.queue / cap
            rtt_eff = {f.flow_id: f.base_rtt + qdelay for f in active}

            rates = {f.flow_id: f.rate(rtt_eff[f.flow_id]) for f in active}
            arrival = sum(rates.values())

            # --- queue evolution + droptail loss ---
            self.link.queue += (arrival - cap) * dt
            loss_episode = False
            if self.link.queue > self.link.buffer:
                self.link.queue = self.link.buffer
                loss_episode = True
            elif self.link.queue < 0.0:
                self.link.queue = 0.0

            # --- delivery accounting (link drains at <= capacity) ---
            delivered_rate = min(arrival, cap)
            if arrival > 0:
                for f in active:
                    share = rates[f.flow_id] / arrival
                    f.delivered += share * delivered_rate * dt

            # --- congestion control ---
            if loss_episode:
                # Droptail overflow: every flow sharing the saturated queue sees a
                # drop in this episode (global synchronization), each reduces once.
                for f in active:
                    f.on_loss(t, rtt_eff[f.flow_id])
            else:
                for f in active:
                    f.grow(dt, rtt_eff[f.flow_id], t)

            # --- record ---
            for f in active:
                f.record(t)
            self._record_link(t, delivered_rate)

            if t >= measure_start:
                for f in active:
                    measured[f.flow_id] += rates[f.flow_id] / arrival * delivered_rate * dt if arrival > 0 else 0.0
                measured_time += dt

        # throughput per flow over the measurement window (packets/sec)
        thr = {
            fid: (measured[fid] / measured_time if measured_time > 0 else 0.0)
            for fid in measured
        }
        fairness = jain_index([thr[f.flow_id] for f in self.flows])
        util = sum(thr.values()) / self.capacity
        return SimResult(
            algo=self.algo,
            flows=self.flows,
            throughput=thr,
            fairness=fairness,
            utilization=util,
            capacity=self.capacity,
            t_series=self.t_series,
            util_series=self.util_series,
            queue_series=self.queue_series,
            buffer=self.buffer,
        )

    def _record_link(self, t: float, delivered_rate: float) -> None:
        self.t_series.append(t)
        self.util_series.append(delivered_rate / self.capacity)
        self.queue_series.append(self.link.queue)


# ------------------------------------------------------------------------------
# Metrics + results
# ------------------------------------------------------------------------------
def jain_index(rates: list[float]) -> float:
    """Jain's fairness index: (sum x_i)^2 / (n * sum x_i^2), in (0, 1].

    Equals 1.0 when all flows get an identical share; drops toward 1/n as the
    allocation becomes more skewed.
    """
    x = np.asarray(rates, dtype=float)
    if x.size == 0 or np.allclose(x, 0.0):
        return 0.0
    return float((x.sum() ** 2) / (x.size * np.sum(x * x)))


@dataclass
class SimResult:
    algo: Algo
    flows: list[Flow]
    throughput: dict[int, float]
    fairness: float
    utilization: float
    capacity: float
    t_series: list[float]
    util_series: list[float]
    queue_series: list[float]
    buffer: float

    def summary(self) -> dict:
        return {
            "algo": self.algo,
            "fairness_jain": round(self.fairness, 4),
            "utilization": round(self.utilization, 4),
            "throughput_pps": {f"flow{fid}": round(v, 2) for fid, v in self.throughput.items()},
            "capacity_pps": self.capacity,
            "buffer_pkts": round(self.buffer, 1),
        }


# ------------------------------------------------------------------------------
# Plotting
# ------------------------------------------------------------------------------
def plot_results(results: list[SimResult], out_path: Path, suptitle: str | None = None) -> None:
    import matplotlib

    matplotlib.use("Agg")  # headless
    import matplotlib.pyplot as plt

    n = len(results)
    fig, axes = plt.subplots(n, 1, figsize=(10, 3.6 * n), squeeze=False)
    for row, res in enumerate(results):
        ax = axes[row][0]
        for f in res.flows:
            ax.plot(f.t_hist, f.cwnd_hist,
                    label=f"flow {f.flow_id} (RTT {f.base_rtt * 1000:.0f} ms)", linewidth=1.3)
        ax.set_title(
            f"{res.algo.upper()}  —  Jain fairness = {res.fairness:.3f}, "
            f"utilization = {res.utilization * 100:.1f}%"
        )
        ax.set_xlabel("time (s)")
        ax.set_ylabel("cwnd (segments)")
        ax.grid(True, alpha=0.3)
        ax.legend(loc="upper right")
    if suptitle:
        fig.suptitle(suptitle, fontsize=13, fontweight="bold")
        fig.tight_layout(rect=(0, 0, 1, 0.97))
    else:
        fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


# ------------------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------------------
# ------------------------------------------------------------------------------
# Curated scenario suite (reproducible figures + metrics for the README)
# ------------------------------------------------------------------------------
SUITE_SCENARIOS = [
    {
        "key": "equal_rtt",
        "title": "Equal RTT (two 40 ms flows) — fairness baseline",
        "kwargs": {"rtts": [0.040, 0.040], "duration": 60.0, "stagger": 10.0},
    },
    {
        "key": "mixed_rtt",
        "title": "Mixed RTT (20 ms vs 80 ms) — RTT-fairness",
        "kwargs": {"rtts": [0.020, 0.080], "duration": 60.0, "stagger": 10.0},
    },
    {
        "key": "high_bdp",
        "title": "High BDP (8000 pkt/s, 40 ms) — CUBIC's concave/convex probe",
        # Large windows (BDP ~320 segments) push CUBIC out of its TCP-friendly
        # region for most of the epoch, so the characteristic cubic curve shows.
        "kwargs": {"capacity": 8000.0, "rtts": [0.040, 0.040], "duration": 60.0, "stagger": 10.0},
    },
]


def run_suite(out_dir: Path) -> dict:
    """Run the curated Reno-vs-CUBIC scenarios, write figures + metrics.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {"scenarios": []}
    for sc in SUITE_SCENARIOS:
        results = [Simulator(algo=a, **sc["kwargs"]).run() for a in ("reno", "cubic")]
        fig_path = out_dir / f"cwnd_{sc['key']}.png"
        plot_results(results, fig_path, suptitle=sc["title"])
        report["scenarios"].append({
            "key": sc["key"],
            "title": sc["title"],
            "figure": fig_path.name,
            "results": [r.summary() for r in results],
        })
    (out_dir / "metrics.json").write_text(json.dumps(report, indent=2))
    return report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--algo", choices=["reno", "cubic", "both"], default="both",
                   help="congestion-control algorithm to simulate (default: both)")
    p.add_argument("--flows", type=int, default=2, help="number of competing flows (default: 2)")
    p.add_argument("--capacity", type=float, default=1000.0, help="bottleneck capacity in packets/sec")
    p.add_argument("--buffer", type=float, default=None, help="droptail buffer in packets (default: 1 BDP)")
    p.add_argument("--rtt", type=float, default=0.040, help="homogeneous base RTT in seconds (default: 0.040)")
    p.add_argument("--rtts", type=str, default=None,
                   help="comma-separated per-flow base RTTs in seconds, e.g. '0.02,0.08' "
                        "(overrides --flows/--rtt; use to demonstrate RTT-fairness)")
    p.add_argument("--duration", type=float, default=60.0, help="sim duration in seconds")
    p.add_argument("--dt", type=float, default=0.001, help="time step in seconds")
    p.add_argument("--stagger", type=float, default=10.0, help="seconds between successive flow starts")
    p.add_argument("--plot", type=str, default=None, help="path to write the cwnd plot (PNG)")
    p.add_argument("--json", action="store_true", help="print metrics as JSON only")
    p.add_argument("--suite", action="store_true",
                   help="run the curated scenario suite and write results/ figures + metrics.json")
    p.add_argument("--out-dir", type=str, default="results",
                   help="output directory for --suite artifacts (default: results)")
    return p


def run_one(algo: Algo, args: argparse.Namespace) -> SimResult:
    rtts = [float(x) for x in args.rtts.split(",")] if args.rtts else None
    sim = Simulator(
        algo=algo,
        n_flows=args.flows,
        capacity=args.capacity,
        buffer=args.buffer,
        base_rtt=args.rtt,
        rtts=rtts,
        duration=args.duration,
        dt=args.dt,
        stagger=args.stagger,
    )
    return sim.run()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.suite:
        report = run_suite(Path(args.out_dir))
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            for sc in report["scenarios"]:
                print(f"\n{sc['title']}")
                print("-" * len(sc["title"]))
                for s in sc["results"]:
                    print(f"  {s['algo'].upper():6s} Jain = {s['fairness_jain']:.3f}   "
                          f"utilization = {s['utilization'] * 100:5.1f}%   "
                          f"per-flow pkt/s = {s['throughput_pps']}")
                print(f"  figure -> {Path(args.out_dir) / sc['figure']}")
        return 0

    algos: list[Algo] = ["reno", "cubic"] if args.algo == "both" else [args.algo]  # type: ignore[list-item]
    results = [run_one(a, args) for a in algos]

    summaries = [r.summary() for r in results]
    if args.json:
        print(json.dumps(summaries, indent=2))
    else:
        print(f"Shared bottleneck:  capacity = {args.capacity:.0f} pkt/s, buffer = {results[0].buffer:.0f} pkt, "
              f"RTT = {args.rtt * 1000:.0f} ms, {args.flows} flows")
        print("-" * 64)
        for s in summaries:
            print(f"{s['algo'].upper():6s}  Jain fairness = {s['fairness_jain']:.3f}   "
                  f"utilization = {s['utilization'] * 100:5.1f}%   "
                  f"per-flow pkt/s = {s['throughput_pps']}")

    if args.plot:
        out = Path(args.plot)
        out.parent.mkdir(parents=True, exist_ok=True)
        plot_results(results, out)
        if not args.json:
            print(f"\nWrote cwnd plot -> {out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
