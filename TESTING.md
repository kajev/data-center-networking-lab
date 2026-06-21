# Testing

How this repository is verified, what's covered, and how to run it all.

Different components warrant different verification:

| Component | Verification | Runs on |
|-----------|--------------|---------|
| `congestion-control-sim` | **pytest** unit tests (model physics) + a reproducible metrics smoke run | anywhere |
| `python-bgp-router` | **pytest** unit tests (decision process, LPM, RIB/FIB) | anywhere |
| `cloud-networking` | `terraform fmt -check` + `init -backend=false` + **`terraform validate`** | anywhere (no GCP creds) |
| `bgp-diamond-lab` | topology/config **syntax checks** + documented **expected output** | Linux + Docker for a live run |
| `linux-bridge-lab` | `bash -n` script checks + documented **expected output** | Linux + Docker for a live run |

The two pure-Python components carry **36 automated tests** and run in CI on every
push. The two containerlab labs need Linux + Docker, so they are not executed in
CI; their configs are syntax-checked and their READMEs document the exact commands
and **expected** output (clearly labelled — nothing claims to have run on the
author's Windows host).

---

## Quick commands

```bash
pip install -r requirements.txt

make test         # all 36 Python unit tests (pytest)
make lint         # ruff over all Python
make sim          # regenerate sim figures + metrics (also a smoke test)
make tf-validate  # terraform fmt -check + init -backend=false + validate

# or directly, without make:
python -m pytest                       # all tests
python -m pytest congestion-control-sim/tests -v
python -m pytest python-bgp-router/tests -v
python -m ruff check .
```

Test discovery is configured in [`pyproject.toml`](pyproject.toml): `pythonpath`
exposes both component folders so `import congestion_sim` and `import bgp_router`
resolve, and `testpaths` points at the two `tests/` directories.

---

## `congestion-control-sim` — 16 tests

File: [`congestion-control-sim/tests/test_congestion_sim.py`](congestion-control-sim/tests/test_congestion_sim.py).
These lock in the *physics* of the model so the headline README numbers cannot
silently regress.

| Test | What it asserts |
|------|-----------------|
| `test_jain_*` (5) | Jain's index `(Σx)²/(n·Σx²)`: equal shares → 1.0, single flow → 1.0, one flow starved → 0.5, all-zero → 0.0, bounded in `[1/n, 1]` |
| `test_reno_halves_on_loss` | Reno applies a ×0.5 multiplicative decrease |
| `test_cubic_multiplies_by_point_seven_on_loss` | CUBIC applies ×0.7 (β=0.3) and records `W_max` |
| `test_loss_cooldown_prevents_double_reduction` | one cwnd cut per RTT (no double back-off in a single overflow episode) |
| `test_equal_rtt_is_fair` (reno, cubic) | equal-RTT flows reach Jain > 0.99 for both algorithms |
| `test_link_well_utilized` (reno, cubic) | bottleneck utilization > 0.9 |
| `test_reno_is_rtt_unfair_short_flow_wins` | under mixed RTT the 20 ms flow beats the 80 ms flow > 2:1 and Jain < 0.9 (the 1/RTT bias) |
| `test_cubic_is_more_rtt_fair_than_reno` | CUBIC's mixed-RTT fairness > Reno's |
| `test_determinism_same_seed_same_result` | a fixed seed reproduces fairness + utilization exactly |
| `test_throughput_does_not_exceed_capacity` | total throughput ≤ link capacity; no NaNs |

**Metrics smoke run.** `python congestion_sim.py --suite` regenerates
`results/cwnd_*.png` and `results/metrics.json`. CI runs it and asserts
`metrics.json` is produced; the numeric ranges themselves are guarded by the unit
tests above, so the README's quoted figures stay honest.

---

## `python-bgp-router` — 20 tests

File: [`python-bgp-router/tests/test_bgp_router.py`](python-bgp-router/tests/test_bgp_router.py).

| Area | Tests | What they assert |
|------|-------|------------------|
| **LPM trie** | `test_lpm_returns_most_specific` (4 cases), `test_lpm_no_default_returns_none`, `test_trie_remove_falls_back_to_shorter_prefix`, `test_trie_overwrite_and_size` | most-specific prefix wins; default-route fallback; removal falls back to the shorter prefix; overwrite doesn't double-count |
| **Decision process** | `test_local_pref_beats_shorter_as_path`, `test_shorter_as_path_wins_when_local_pref_equal`, `test_origin_breaks_tie`, `test_med_breaks_tie`, `test_peer_id_is_final_deterministic_tiebreak`, `test_best_of_empty_is_none` | every tie-break in priority order (LOCAL_PREF → AS_PATH → ORIGIN → MED → BGP-ID), order-independent selection |
| **Announce / withdraw** | `test_announce_installs_into_fib`, `test_withdraw_reconverges_to_backup_path`, `test_local_pref_keeps_primary_when_path_lengthens`, `test_withdraw_last_path_makes_prefix_unreachable`, `test_default_route_is_fallback_only`, `test_as_path_loop_is_rejected`, `test_better_path_replaces_installed_route` | RIB→FIB sync, reconvergence, the `local_pref`-overrides-AS_PATH detour (mirrors the diamond lab), full-withdrawal fallback, AS_PATH loop rejection |

You can also run the end-to-end demo as a manual smoke check:

```bash
cd python-bgp-router && python -m bgp_router
```

---

## `cloud-networking` — Terraform validation

No GCP credentials are required to validate (the config uses no data sources and
no remote backend):

```bash
cd cloud-networking
terraform fmt -check -recursive          # formatting
terraform init -backend=false            # install the google provider, no state
terraform validate                       # -> "Success! The configuration is valid."
```

`terraform validate` also exercises every `templatefile()` call, so the VXLAN
startup templates are confirmed to parse. `terraform apply` is **not** run here —
it needs a real GCP project + billing; the [README](cloud-networking/README.md)
documents the apply/verify/destroy flow and the expected plan.

CI runs the `fmt`/`init`/`validate` trio on a Linux runner (a fresh provider lock
is generated there — see the component `.gitignore`).

---

## `bgp-diamond-lab` & `linux-bridge-lab` — labs

These need Linux + Docker + containerlab and are **not** executed in CI. They are
verified two ways:

1. **Static checks** (do these anywhere):
   ```bash
   python -c "import yaml,sys; yaml.safe_load(open('bgp-diamond-lab/topology.clab.yml')); print('clab YAML ok')"
   bash -n bgp-diamond-lab/scripts/*.sh linux-bridge-lab/scripts/*.sh   # shell syntax
   ```
   On a Linux host with containerlab installed you can also
   `containerlab inspect -t topology.clab.yml` to parse the topology without
   deploying.

2. **Live run** (Linux only) — each lab's README gives the exact `deploy` →
   `verify` → `destroy` commands and the **expected** output:
   - diamond: `scripts/verify.sh` walks steady-state → cut B–D → reconverge
     (A→B→C→D detour) → restore, with `birdc` route dumps and ping checks.
   - bridge: `scripts/verify-l2.sh` drives MAC learning and dumps the FDB;
     `scripts/capture.sh` captures the ARP+ICMP exchange to a pcap.

The READMEs label all such transcripts as *expected* output, reconstructed from
the configuration and protocol rules — they are not presented as captured runs on
the author's machine.

---

## CI

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push / PR:

- **python** job — `ruff check`, `pytest` (all 36 tests), and the sim suite smoke
  run (uploads `metrics.json` as an artifact).
- **terraform** job — `terraform fmt -check -recursive`, `init -backend=false`,
  `validate`.

---

## Adding tests

- Sim: add to `congestion-control-sim/tests/`; import from `congestion_sim`.
- BGP router: add to `python-bgp-router/tests/`; import from `bgp_router`.
- Both folders are already on the pytest import path via `pyproject.toml`, so new
  test files are discovered automatically.
