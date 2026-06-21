# bgp-diamond-lab — eBGP convergence on a four-router diamond (CSCA 5073)

A four-router "diamond" topology running **BIRD 2.x** in
[containerlab](https://containerlab.dev/), demonstrating **eBGP peering** and
**reconvergence under a single link failure**. The interesting twist is a **B–C
cross-peering** link that provides the path diversity needed to reroute around
the failure without a full outage.

This is the live-routing counterpart to [`python-bgp-router`](../python-bgp-router/):
that component models the BGP decision logic in Python; this one runs it on real
daemons and cuts a real link.

> **Honest framing.** This is graduate-coursework lab work (CU Boulder CSCA
> 5073), not production or research infrastructure. It models eBGP best-path
> selection and convergence on a small fabric — it does **not** model RDMA, a
> real data-center fabric, or carrier-grade routing.
>
> **It requires Linux + Docker + containerlab and was not executed on the
> author's Windows host.** The command transcripts below are the **expected**
> output (annotated as such), derived from the BIRD configuration and the
> documented BGP best-path rules — they are *not* claimed to be captured from a
> live run on this machine. Anyone on a Linux box can reproduce them with the
> exact commands given.

---

## 1. Topology

```
                          10.10.1.0/24
                              (rtrA)
                             AS 65001
                           /          \
                  10.0.12.0/30      10.0.13.0/30
                  A:eth1│B:eth1     A:eth2│C:eth1
                       /                \
                  (rtrB)──10.0.23.0/30──(rtrC)     ← B–C cross-peering
                 AS 65002  B:eth3│C:eth3  AS 65003   (the added link)
            10.10.2.0/24                \  10.10.3.0/24
                       \                 \
                  10.0.24.0/30        10.0.34.0/30
                  B:eth2│D:eth1       C:eth2│D:eth2
                         \              /
                          \            /
                              (rtrD)
                             AS 65004
                          10.10.4.0/24
```

| Router | ASN   | Router-ID    | Customer prefix |
|--------|-------|--------------|-----------------|
| rtrA   | 65001 | 10.255.255.1 | 10.10.1.0/24    |
| rtrB   | 65002 | 10.255.255.2 | 10.10.2.0/24    |
| rtrC   | 65003 | 10.255.255.3 | 10.10.3.0/24    |
| rtrD   | 65004 | 10.255.255.4 | 10.10.4.0/24    |

| Link  | Subnet       | Near end (.1)    | Far end (.2)     |
|-------|--------------|------------------|------------------|
| A↔B   | 10.0.12.0/30 | rtrA `eth1`      | rtrB `eth1`      |
| A↔C   | 10.0.13.0/30 | rtrA `eth2`      | rtrC `eth1`      |
| B↔C   | 10.0.23.0/30 | rtrB `eth3`      | rtrC `eth3`      |
| B↔D   | 10.0.24.0/30 | rtrB `eth2`      | rtrD `eth1`      |
| C↔D   | 10.0.34.0/30 | rtrC `eth2`      | rtrD `eth2`      |

Each router originates its `/24` customer prefix from a per-node `dummy0`
loopback. Addressing is the single source of truth in
[`../ARCHITECTURE.md`](../ARCHITECTURE.md) section 3 — every IP/AS in this lab
matches it exactly.

---

## 2. What this demonstrates (the convergence scenario)

We track one destination: **rtrD's `10.10.4.0/24`**, as seen by **rtrA**.

1. **Steady state.** Every router learns every prefix over eBGP. At rtrA there
   are two equal-length paths to D: `A→B→D` and `A→C→D` (both two AS hops). We
   **pin the primary** by raising `local_pref` to **200** on everything rtrA
   imports from rtrB. `local_pref` outranks AS_PATH length in BGP best-path
   selection, so rtrA's best path is **A → B → D**.
2. **Failure.** We administratively cut the **B↔D** link (`fail-link.sh`).
3. **Local repair at rtrB.** rtrB loses its *direct* route to D, but it
   **re-learns D over the B–C cross-link**: `B → C → D`. This is the concrete
   payoff of the cross-peering — rtrB stays reachable to D and re-advertises it
   to rtrA with a longer AS_PATH (`65002 65003 65004`).
4. **Reconvergence at rtrA — the subtlety.** `local_pref` is evaluated **before**
   AS_PATH length, and only B-learned routes carry the `200` pin. So even though
   B's path to D is now 3 AS hops vs C's 2, **rtrA keeps rtrB as its next hop** —
   the traffic simply **detours across the cross-link: A → B → C → D**. The proof
   of the reroute is the AS_PATH rtrA sees for `10.10.4.0/24` growing from
   `65002 65004` to `65002 65003 65004` (next hop unchanged at `10.0.12.2`), while
   rtrB's own next hop for D flips from rtrD to rtrC.
5. **Restore.** Bringing B↔D back up re-establishes the direct B→D route; rtrA's
   AS_PATH for D shrinks back to `65002 65004` — still via rtrB, now the direct
   primary again.

This is exactly the scenario in `ARCHITECTURE.md` section 3.3.

> **What if the cross-link were also down?** Then rtrB would have *no* path to D,
> would withdraw the prefix from rtrA, and rtrA would fall back to its only
> remaining route, **A → C → D**. That pure-withdrawal case is the one modelled
> on the control-plane side by [`python-bgp-router`](../python-bgp-router/) (its
> demo step 5).

---

## 3. Prerequisites

This lab **must run on Linux** (it uses Linux network namespaces, veth pairs,
and `dummy` interfaces). It will not run natively on Windows or macOS; use a
Linux VM / WSL2-with-Docker / cloud Linux host.

- **Linux** host (kernel with `dummy` module — standard on any distro).
- **Docker** (engine running; your user able to run containers).
- **containerlab** — install per <https://containerlab.dev/install/>:
  ```bash
  bash -c "$(curl -sL https://get.containerlab.dev)"
  ```
- The BIRD image is pulled automatically on first deploy:
  `pierky/bird:latest` (BIRD 2.x).

No `birdc` is needed on the host — we exec it inside each container.

---

## 4. Files

```
bgp-diamond-lab/
├── topology.clab.yml        # 4 nodes, 5 links, per-node IP + dummy setup
├── configs/
│   ├── rtrA/bird.conf       # AS 65001 — pins primary path via local_pref 200
│   ├── rtrB/bird.conf       # AS 65002 — on primary path + B-C cross-link
│   ├── rtrC/bird.conf       # AS 65003 — pivot of the alternate path
│   └── rtrD/bird.conf       # AS 65004 — originates the tracked 10.10.4.0/24
├── scripts/
│   ├── deploy.sh            # containerlab deploy
│   ├── show-routes.sh       # rtrA: show protocols + show route
│   ├── fail-link.sh         # cut B-D (rtrB eth2 down)
│   ├── restore-link.sh      # bring B-D back up
│   └── verify.sh            # full before/after walk + ping reachability
└── README.md
```

---

## 5. Step-by-step

```bash
# from the bgp-diamond-lab/ directory
chmod +x scripts/*.sh

# 1. Deploy (pulls pierky/bird:latest on first run; needs sudo for netns/veth)
./scripts/deploy.sh

# 2. Wait ~5-10s for eBGP sessions to establish, then inspect rtrA
./scripts/show-routes.sh

# 3. Run the full scripted demonstration (cut + reconverge + restore)
./scripts/verify.sh

# --- or drive it manually ---
./scripts/fail-link.sh         # cut B-D
sleep 8
./scripts/show-routes.sh       # rtrA still via rtrB, AS_PATH grown to 65002 65003 65004
./scripts/restore-link.sh      # bring B-D back
sleep 8
./scripts/show-routes.sh       # rtrA back to direct primary A->B->D

# 4. Tear down
sudo containerlab destroy -t topology.clab.yml
```

> **Syntax-check without deploying** (what CI does — no Docker-in-Docker):
> ```bash
> sudo containerlab inspect -t topology.clab.yml   # parses the topology
> containerlab graph   -t topology.clab.yml         # renders the graph
> ```

---

## 6. Expected output

> All transcripts below are **expected** output (BIRD 2.x), reconstructed from
> the configuration and BGP best-path rules. They are illustrative, not a
> captured live run on the author's machine. BIRD's exact column spacing/labels
> vary slightly by patch version.

### 6.1 Steady state — `./scripts/show-routes.sh`

eBGP sessions established on rtrA (one to B, one to C):

```
=== rtrA: BGP protocol sessions (state should be Established) ===
Name       Proto      Table      State  Since         Info
device1    Device     ---        up     10:00:00.000
direct1    Direct     ---        up     10:00:00.000
kernel1    Kernel     master4    up     10:00:00.000
static1    Static     master4    up     10:00:00.000
peer_B     BGP        ---        up     10:00:05.100  Established
peer_C     BGP        ---        up     10:00:05.140  Established
```

rtrA's route to D's prefix — best path is **via rtrB (10.0.12.2)** because of
the `local_pref 200` pin, even though the C path is the same length:

```
=== rtrA: best + all paths to D's prefix 10.10.4.0/24 ===
10.10.4.0/24         unicast [peer_B 10:00:05.200] * (100/?) [AS65004i]
        via 10.0.12.2 on eth1
        Type: BGP univ
        BGP.origin: IGP
        BGP.as_path: 65002 65004
        BGP.next_hop: 10.0.12.2
        BGP.local_pref: 200
                     unicast [peer_C 10:00:05.220] (100/?) [AS65004i]
        via 10.0.13.2 on eth2
        Type: BGP univ
        BGP.origin: IGP
        BGP.as_path: 65003 65004
        BGP.next_hop: 10.0.13.2
        BGP.local_pref: 100
```

The `*` marks the selected route: `via 10.0.12.2`, `BGP.as_path: 65002 65004`,
`BGP.local_pref: 200` → **A → B → D**.

### 6.2 Reachability before failure — (part of `verify.sh`)

```
>> ping 10.10.4.1 sourced from rtrA's 10.10.1.1 (3 packets):
PING 10.10.4.1 (10.10.4.1) from 10.10.1.1 : 56(84) bytes of data.
64 bytes from 10.10.4.1: icmp_seq=1 ttl=62 time=0.20 ms
64 bytes from 10.10.4.1: icmp_seq=2 ttl=62 time=0.10 ms
64 bytes from 10.10.4.1: icmp_seq=3 ttl=62 time=0.09 ms
--- 10.10.4.1 ping statistics ---
3 packets transmitted, 3 received, 0% packet loss, time 2003ms
```

> `ttl=62` reflects the **reply** path (ping reports the echo *reply's* TTL): D's
> reply to A traverses two router hops from an initial TTL of 64. Note this TTL
> will **not** change after the failure — see §6.5 — so we prove the forward-path
> detour with the AS_PATH, not the TTL.

### 6.3 Cut the link — `./scripts/fail-link.sh`

```
[fail] Bringing rtrB eth2 (B-D link, 10.0.24.0/30) DOWN ...
[fail] Link is down. ...
```

On rtrB, the direct B→D session drops and B re-learns D over the cross-link.
`docker exec clab-bgp-diamond-rtrB birdc show route for 10.10.4.0/24 all`:

```
10.10.4.0/24         unicast [peer_C 10:01:10.300] * (100/?) [AS65004i]
        via 10.0.23.2 on eth3
        BGP.as_path: 65003 65004
        BGP.next_hop: 10.0.23.2
        BGP.local_pref: 100
```

rtrB now reaches D via **B → C → D** (`as_path 65003 65004`, next-hop 10.0.23.2,
which is rtrC over eth3). `peer_D` is no longer a candidate — its session is
down. rtrB re-advertises this to rtrA, prepending its own AS → `65002 65003 65004`.

### 6.4 Reconverged best path on rtrA — `./scripts/show-routes.sh`

rtrA's **next hop is unchanged** (still rtrB), but the AS_PATH has grown — that is
the signature of the detour:

```
=== rtrA: best + all paths to D's prefix 10.10.4.0/24 ===
10.10.4.0/24         unicast [peer_B 10:01:10.420] * (100/?) [AS65004i]
        via 10.0.12.2 on eth1            <- next hop UNCHANGED (still rtrB)
        BGP.origin: IGP
        BGP.as_path: 65002 65003 65004   <- but AS_PATH grew: proof of the detour
        BGP.next_hop: 10.0.12.2
        BGP.local_pref: 200
                     unicast [peer_C 10:01:10.400] (100/?) [AS65004i]
        via 10.0.13.2 on eth2
        BGP.as_path: 65003 65004
        BGP.next_hop: 10.0.13.2
        BGP.local_pref: 100
```

The best path (`*`) is **still via 10.0.12.2 (rtrB)**, now with
`as_path 65002 65003 65004` → **A → B → C → D**. Note the C route *is* shorter
(`65003 65004`, 2 hops) yet is **not** selected: because B's route carries
`local_pref 200` and `local_pref` is compared **before** AS_PATH length, the
longer B route still wins. This is the canonical "local_pref overrides AS_PATH"
behaviour, and the reason the cross-link ends up *in the data path*.

### 6.5 Reachability after failure (still reachable, now via the cross-link)

```
>> ping 10.10.4.1 sourced from rtrA's 10.10.1.1 (3 packets):
64 bytes from 10.10.4.1: icmp_seq=1 ttl=62 time=0.28 ms
3 packets transmitted, 3 received, 0% packet loss
```

The cross-link did its job — D stayed reachable through the failure. The reply
TTL stays **62**, not 61: although the *forward* path lengthened to A→B→C→D,
rtrD's B session is down, so its echo *reply* can only return via C
(D→C→A = two hops), and ping reports the reply's TTL. The forward-path detour is
proven by the AS_PATH growth in §6.4 (and a `traceroute`/`mtr` to 10.10.4.1 from
rtrA would show the B→C hop), not by the ping TTL.

### 6.6 Restore — `./scripts/restore-link.sh`

After `restore-link.sh` and a few seconds, rtrB's direct route to D returns and
rtrA's AS_PATH shrinks back to the direct primary:

```
10.10.4.0/24         unicast [peer_B 10:02:30.500] * (100/?) [AS65004i]
        via 10.0.12.2 on eth1
        BGP.as_path: 65002 65004
        BGP.local_pref: 200
```

Back to the direct **A → B → D**.

---

## 7. Why these design choices (interview notes)

- **`local_pref` to pin the primary, not `med` or AS-prepend.** `local_pref` is
  evaluated early in best-path selection (before AS_PATH length) and is the
  canonical knob for "prefer this exit." It's purely local to rtrA — it does not
  leak into AS_PATH or affect other routers' decisions, which keeps the demo's
  cause-and-effect clean.
- **The pin genuinely overrides AS_PATH.** This is the teaching point most people
  get wrong. After the cut, B's only path to D is 3 hops (`A B C D`) and C's is
  2 hops (`A C D`), yet rtrA *keeps B*, because `local_pref 200` beats `100`
  before AS_PATH is ever considered. The reroute is real (the data path changes
  to A→B→C→D and the AS_PATH grows) but the next hop does not change.
- **The B–C cross-link is the path diversity, and it is in the data path.**
  Without it, cutting B↔D would black-hole D from rtrB entirely; rtrB would
  withdraw the prefix and rtrA would *have* to use C (A→C→D). The cross-link lets
  rtrB perform local repair (`B→C→D`) so the pinned primary survives the failure.
- **`dummy0` loopbacks for customer prefixes.** A `dummy` interface gives each
  router a stable, always-up address to originate its `/24` from, independent of
  physical link state — the standard way to model a "customer network" behind a
  router in a lab.
- **`static ... blackhole` to originate.** Putting the `/24` into BIRD's table as
  a local static makes the *origin* explicit and lets BGP advertise it even if
  `dummy0` flaps; traffic that actually arrives is forwarded via the connected
  `dummy0` route.

---

## 8. Limitations / honesty

- Not executed on the author's Windows machine; transcripts in §6 are expected
  output, clearly labelled. Reproduce on any Linux host with the commands above.
- Timers/labels in real BIRD output may differ slightly by version.
- This is a 4-node teaching topology; it does not represent production scale,
  route-reflector hierarchies, ECMP, BFD-accelerated convergence, or RDMA.
