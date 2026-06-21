"""A simplified BGP speaker tying the RIB and FIB together.

Supports the core control-plane operations:

* **announce** a path (with AS_PATH loop prevention),
* **withdraw** a path,
* recompute the best path and keep the **FIB** in sync, and
* **lookup** a destination address via longest-prefix match.

It is deliberately single-router and synchronous (no sockets, no real BGP wire
format / FSM) — the point is the decision logic and RIB→FIB plumbing.
"""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from .fib import FIB
from .rib import RIB
from .route import Origin, Route

IPv4Network = ipaddress.IPv4Network
IPv4Address = ipaddress.IPv4Address


@dataclass
class UpdateResult:
    """What changed in the Loc-RIB/FIB as a result of an update."""

    prefix: IPv4Network
    best: Route | None          # new best path (None if prefix is now unreachable)
    changed: bool               # did the installed best path change?
    rejected: str | None = None  # set if the update was dropped (e.g. AS loop)


class BGPRouter:
    def __init__(self, router_id: str, local_as: int) -> None:
        self.router_id = ipaddress.ip_address(router_id)
        self.local_as = local_as
        self.rib = RIB()
        self.fib = FIB()

    # -- control plane ---------------------------------------------------------
    def announce(self, route: Route) -> UpdateResult:
        """Process an inbound UPDATE announcing ``route``."""
        if self.local_as in route.as_path:
            # Standard BGP loop prevention: our own ASN already in the path.
            return UpdateResult(route.prefix, self.rib.best(route.prefix), False,
                                rejected=f"AS{self.local_as} in AS_PATH (loop)")

        previous = self.rib.best(route.prefix)
        best = self.rib.add_route(route)
        return self._sync_fib(route.prefix, previous, best)

    def withdraw(self, peer: str, prefix: str | IPv4Network) -> UpdateResult:
        """Process an inbound withdrawal of ``prefix`` from ``peer``."""
        net = ipaddress.ip_network(prefix, strict=False) if isinstance(prefix, str) else prefix
        previous = self.rib.best(net)
        best = self.rib.remove_route(peer, net)
        return self._sync_fib(net, previous, best)

    # -- data plane ------------------------------------------------------------
    def lookup(self, address: str | IPv4Address) -> Route | None:
        return self.fib.lookup(address)

    def next_hop(self, address: str | IPv4Address) -> IPv4Address | None:
        return self.fib.next_hop(address)

    # -- introspection ---------------------------------------------------------
    def fib_table(self) -> list[tuple[IPv4Network, Route]]:
        return self.fib.entries()

    # -- internal --------------------------------------------------------------
    def _sync_fib(self, prefix: IPv4Network, previous: Route | None,
                  best: Route | None) -> UpdateResult:
        if best is None:
            self.fib.withdraw(prefix)
        else:
            self.fib.install(prefix, best)
        changed = best != previous
        return UpdateResult(prefix, best, changed)


# Convenience re-exports for ergonomic construction in demos/tests.
def route(prefix: str, next_hop: str, as_path=(), **kw) -> Route:  # noqa: ANN003
    return Route.make(prefix, next_hop, as_path, **kw)


__all__ = ["BGPRouter", "UpdateResult", "Route", "Origin", "route"]
