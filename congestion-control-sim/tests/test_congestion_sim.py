"""Tests for the TCP Reno vs. CUBIC congestion-control simulation.

These lock in the *physics* of the model so the headline results in the README
cannot silently regress:

* Jain's fairness index has the textbook values,
* Reno applies a x0.5 multiplicative decrease and CUBIC a x0.7 decrease,
* equal-RTT flows converge to near-perfect fairness for both algorithms,
* under heterogeneous RTTs Reno is biased toward the short-RTT flow, and CUBIC
  is measurably more RTT-fair,
* the bottleneck stays well utilized, and
* runs are deterministic for a fixed seed.
"""
import math

import pytest
from congestion_sim import CUBIC_BETA, Flow, Simulator, jain_index


# --- Jain's fairness index ----------------------------------------------------
def test_jain_equal_shares_is_one():
    assert jain_index([10.0, 10.0, 10.0]) == pytest.approx(1.0)


def test_jain_single_flow_is_one():
    assert jain_index([42.0]) == pytest.approx(1.0)


def test_jain_one_flow_starved():
    # Two flows, one gets everything -> 1 / n = 0.5
    assert jain_index([10.0, 0.0]) == pytest.approx(0.5)


def test_jain_all_zero_is_zero():
    assert jain_index([0.0, 0.0]) == 0.0


def test_jain_bounded_between_inv_n_and_one():
    vals = jain_index([100.0, 1.0, 1.0, 1.0])
    assert 0.25 <= vals <= 1.0


# --- per-flow loss reaction ---------------------------------------------------
def test_reno_halves_on_loss():
    f = Flow(flow_id=0, algo="reno", base_rtt=0.04, cwnd=100.0, slow_start=False)
    applied = f.on_loss(t=1.0, rtt_eff=0.04)
    assert applied
    assert f.cwnd == pytest.approx(50.0)  # x0.5


def test_cubic_multiplies_by_point_seven_on_loss():
    f = Flow(flow_id=0, algo="cubic", base_rtt=0.04, cwnd=100.0, slow_start=False)
    applied = f.on_loss(t=1.0, rtt_eff=0.04)
    assert applied
    assert f.cwnd == pytest.approx(100.0 * (1.0 - CUBIC_BETA))  # x0.7
    assert f.w_max == pytest.approx(100.0)


def test_loss_cooldown_prevents_double_reduction():
    f = Flow(flow_id=0, algo="reno", base_rtt=0.04, cwnd=100.0, slow_start=False)
    assert f.on_loss(t=1.0, rtt_eff=0.04) is True
    # A second loss within one RTT is ignored (one cut per recovery window).
    assert f.on_loss(t=1.0 + 0.01, rtt_eff=0.04) is False
    assert f.cwnd == pytest.approx(50.0)


# --- end-to-end model behaviour ----------------------------------------------
@pytest.mark.parametrize("algo", ["reno", "cubic"])
def test_equal_rtt_is_fair(algo):
    res = Simulator(algo=algo, rtts=[0.04, 0.04], duration=60.0).run()
    assert res.fairness > 0.99


@pytest.mark.parametrize("algo", ["reno", "cubic"])
def test_link_well_utilized(algo):
    res = Simulator(algo=algo, rtts=[0.04, 0.04], duration=60.0).run()
    assert res.utilization > 0.9


def test_reno_is_rtt_unfair_short_flow_wins():
    res = Simulator(algo="reno", rtts=[0.02, 0.08], duration=60.0).run()
    short, long = res.throughput[0], res.throughput[1]
    # Reno throughput ~ 1/RTT, so the 20 ms flow should clearly beat the 80 ms flow.
    assert short > long
    assert short / long > 2.0
    assert res.fairness < 0.9


def test_cubic_is_more_rtt_fair_than_reno():
    reno = Simulator(algo="reno", rtts=[0.02, 0.08], duration=60.0).run()
    cubic = Simulator(algo="cubic", rtts=[0.02, 0.08], duration=60.0).run()
    assert cubic.fairness > reno.fairness


def test_model_is_deterministic():
    # The model has no stochastic element, so identical inputs reproduce results
    # bit-for-bit (this is what makes the committed README numbers stable).
    a = Simulator(algo="cubic", rtts=[0.02, 0.08], duration=30.0).run()
    b = Simulator(algo="cubic", rtts=[0.02, 0.08], duration=30.0).run()
    assert a.fairness == b.fairness
    assert a.utilization == b.utilization


def test_throughput_does_not_exceed_capacity():
    res = Simulator(algo="reno", rtts=[0.04, 0.04], capacity=1000.0, duration=30.0).run()
    assert sum(res.throughput.values()) <= 1000.0 + 1e-6
    assert not math.isnan(res.fairness)
