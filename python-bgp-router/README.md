# Python BGP Router — RIB, FIB & Longest-Prefix Match

A simplified, single-node **BGP speaker** in pure Python (standard library only).
It implements the control-plane logic that decides *which route wins* and the
data-plane structure that *forwards packets*:

* **Route announcements & withdrawals** with AS_PATH loop prevention.
* **Adj-RIB-In** (every learned path, per peer) and **Loc-RIB** (the single best
  path per prefix).
* A simplified **best-path decision process**.
* A **FIB** backed by a binary radix trie for **longest-prefix-match** forwarding.

It is intentionally *not* a wire-compatible BGP implementation — there are no
sockets, no TCP/179, and no full FSM. The focus is the decision logic and the
RIB → FIB plumbing, which is what makes BGP interesting.

## Run the demo

```bash
python -m bgp_router      # no dependencies beyond the standard library
```

The demo builds `rtrA` (AS 65001) from the [BGP diamond lab](../bgp-diamond-lab/)
and feeds it the UPDATEs it would learn over eBGP:

```
1) Learn customer prefixes + a default route                -> FIB populated
2) Two competing paths to D's 10.10.4.0/24 (via B and via C)
     best path chosen -> via rtrB  (LOCAL_PREF 200 beats the equal-length C path)
3) Longest-prefix-match lookups
     10.10.4.7  -> 10.10.4.0/24 via 10.0.12.2
     8.8.8.8    -> 0.0.0.0/0    via 10.0.12.2   (default route catches the rest)
4) B-D link fails: rtrB locally repairs via the cross-link and re-advertises D
   with a longer AS_PATH (65002 65003 65004), still LOCAL_PREF 200
     best path -> still via rtrB  (LOCAL_PREF outranks AS_PATH length)
     => traffic detours across the cross-link: A -> B -> C -> D
5) Cross-link fails too: rtrB withdraws D entirely
     reconverged -> via rtrC   (only path left: A -> C -> D)
6) AS_PATH loop prevention
     announce {…, 65001} -> rejected: AS65001 in AS_PATH (loop)
```

This mirrors the [diamond lab](../bgp-diamond-lab/): step 4 is the live BIRD
scenario (the cross-link is *in* the repaired data path), and step 5 is the pure
control-plane withdrawal case.

## Best-path decision process

Implemented in [`route.py`](bgp_router/route.py) as a sort key (smallest wins):

| # | Criterion        | Rule                              |
|---|------------------|-----------------------------------|
| 1 | LOCAL_PREF       | higher wins                       |
| 2 | AS_PATH length   | shorter wins                      |
| 3 | ORIGIN           | IGP < EGP < INCOMPLETE            |
| 4 | MED              | lower wins                        |
| 5 | tie-break        | lowest peer BGP-ID, then next-hop |

Selection is independent of the order routes arrive in (deterministic).

## Architecture

```
        announce(route) / withdraw(peer, prefix)
                        │
                        ▼
   ┌───────────────────────────────────────────┐
   │ RIB                                         │
   │   Adj-RIB-In : peer -> {prefix -> Route}    │   all learned paths
   │   decision process  (best_of)              │
   │   Loc-RIB    : prefix -> best Route         │   one winner per prefix
   └───────────────────────────────────────────┘
                        │ best path changes
                        ▼
   ┌───────────────────────────────────────────┐
   │ FIB  (binary radix trie)                    │   longest-prefix match,
   │   lookup(addr) -> Route / next-hop          │   O(32) per packet
   └───────────────────────────────────────────┘
```

| File | Responsibility |
|------|----------------|
| [`route.py`](bgp_router/route.py) | `Route`, `Origin`, the decision-process sort key |
| [`trie.py`](bgp_router/trie.py) | `PrefixTrie` — IPv4 longest-prefix-match radix trie |
| [`rib.py`](bgp_router/rib.py) | `RIB` — Adj-RIB-In + Loc-RIB + best-path recompute |
| [`fib.py`](bgp_router/fib.py) | `FIB` — forwarding table over the trie |
| [`router.py`](bgp_router/router.py) | `BGPRouter` — announce/withdraw, loop prevention, RIB↔FIB sync |
| [`__main__.py`](bgp_router/__main__.py) | the runnable demo above |

## Tests

```bash
python -m pytest tests        # from this folder
# or, from the repo root:
make test
```

Coverage includes LPM correctness (most-specific match, fallback after removal,
no-default → no route), every tie-break in the decision process, announce/
withdraw reconvergence, default-route fallback, and AS_PATH loop rejection.

## Relationship to the diamond lab

This router models the **control logic** that BIRD runs for real in
[`bgp-diamond-lab`](../bgp-diamond-lab/). Demo step 4 (local_pref keeps rtrB as
the next hop even after its path lengthens, so traffic detours A→B→C→D across the
cross-link) is exactly the failure event the containerlab topology injects on
live routers; step 5 (full withdrawal → fall back to A→C→D) is the pure
control-plane case.
