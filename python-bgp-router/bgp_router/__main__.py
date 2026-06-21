"""Runnable demo:  python -m bgp_router

Builds rtrA from the BGP diamond lab (AS 65001) and feeds it the same UPDATEs it
would learn over eBGP, then shows best-path selection, longest-prefix-match
forwarding, and reconvergence when the primary path is withdrawn.
"""
from __future__ import annotations

from .route import Origin, Route
from .router import BGPRouter


def _print_fib(r: BGPRouter) -> None:
    print("  FIB (longest-prefix-match forwarding table):")
    if not r.fib_table():
        print("    <empty>")
    for prefix, rt in r.fib_table():
        print(f"    {prefix!s:<18} -> next-hop {rt.next_hop}  (AS_PATH {list(rt.as_path) or 'i'})")


def main() -> int:
    a = BGPRouter(router_id="10.255.255.1", local_as=65001)
    print("rtrA  router-id=10.255.255.1  AS65001\n")

    print("1) Learn directly-connected / customer prefixes and a default route:")
    a.announce(Route.make("0.0.0.0/0", "10.0.12.2", (65002,), peer="rtrB", peer_id="10.255.255.2"))
    a.announce(Route.make("10.10.2.0/24", "10.0.12.2", (65002,), peer="rtrB", peer_id="10.255.255.2"))
    a.announce(Route.make("10.10.3.0/24", "10.0.13.2", (65003,), peer="rtrC", peer_id="10.255.255.3"))
    _print_fib(a)

    print("\n2) Two competing paths to D's 10.10.4.0/24 (via B and via C):")
    a.announce(Route.make("10.10.4.0/24", "10.0.13.2", (65003, 65004), peer="rtrC",
                          peer_id="10.255.255.3"))
    a.announce(Route.make("10.10.4.0/24", "10.0.12.2", (65002, 65004), peer="rtrB",
                          peer_id="10.255.255.2", local_pref=200))
    best = a.rib.best(Route.make("10.10.4.0/24", "0.0.0.0").prefix)
    print(f"   best path chosen -> {best}")
    print("   (LOCAL_PREF 200 via rtrB wins over the equal-length path via rtrC)")
    _print_fib(a)

    print("\n3) Longest-prefix-match lookups:")
    for dst in ("10.10.4.7", "10.10.3.9", "10.10.2.1", "8.8.8.8"):
        rt = a.lookup(dst)
        match = f"{rt.prefix} via {rt.next_hop}" if rt else "no route"
        print(f"   {dst:<12} -> {match}")

    prefix_d = Route.make("10.10.4.0/24", "0.0.0.0").prefix
    print("\n4) The B-D link fails. rtrB locally repairs via the B-C cross-link and")
    print("   re-advertises D with a LONGER AS_PATH (65002 65003 65004), still lp 200:")
    a.announce(Route.make("10.10.4.0/24", "10.0.12.2", (65002, 65003, 65004), peer="rtrB",
                          peer_id="10.255.255.2", local_pref=200))
    best = a.rib.best(prefix_d)
    print(f"   best path -> {best}")
    print("   LOCAL_PREF (200) outranks AS_PATH length, so A KEEPS rtrB as next hop;")
    print("   the path just detours across the cross-link: A -> B -> C -> D.")

    print("\n5) Now the cross-link fails too: rtrB loses D entirely and withdraws it.")
    res = a.withdraw("rtrB", "10.10.4.0/24")
    print(f"   reconverged -> {res.best}")
    print("   (only the rtrC path remains, so A falls back to A -> C -> D)")
    _print_fib(a)

    print("\n6) AS_PATH loop prevention (a path that already contains AS65001):")
    res = a.announce(Route.make("10.10.9.0/24", "10.0.12.2", (65002, 65001), peer="rtrB"))
    print(f"   announce result -> rejected: {res.rejected}")

    # silence the unused import if origins are not exercised above
    assert Origin.IGP < Origin.INCOMPLETE
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
