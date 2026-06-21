"""Routing Information Base.

Models the two BGP tables that matter for path selection:

* **Adj-RIB-In** — every path we have learned, kept per neighbour. A prefix can
  have several competing paths here (one per peer that advertised it).
* **Loc-RIB** — the single best path per prefix, chosen by the decision process.

The RIB does *not* forward packets; it decides which route is best and hands
that to the FIB.
"""
from __future__ import annotations

import ipaddress

from .route import Route, best_of

IPv4Network = ipaddress.IPv4Network


class RIB:
    def __init__(self) -> None:
        # peer -> {prefix -> Route}
        self.adj_rib_in: dict[str, dict[IPv4Network, Route]] = {}
        # prefix -> best Route
        self.loc_rib: dict[IPv4Network, Route] = {}

    # -- mutation --------------------------------------------------------------
    def add_route(self, route: Route) -> Route | None:
        """Record a learned path and recompute the best path for its prefix."""
        self.adj_rib_in.setdefault(route.peer, {})[route.prefix] = route
        return self._recompute(route.prefix)

    def remove_route(self, peer: str, prefix: IPv4Network) -> Route | None:
        """Withdraw a path from ``peer`` and recompute the best path."""
        peer_table = self.adj_rib_in.get(peer)
        if peer_table and prefix in peer_table:
            del peer_table[prefix]
            if not peer_table:
                del self.adj_rib_in[peer]
        return self._recompute(prefix)

    # -- queries ---------------------------------------------------------------
    def paths_for(self, prefix: IPv4Network) -> list[Route]:
        """All known paths (across peers) for a prefix."""
        return [
            table[prefix]
            for table in self.adj_rib_in.values()
            if prefix in table
        ]

    def best(self, prefix: IPv4Network) -> Route | None:
        return self.loc_rib.get(prefix)

    # -- internal --------------------------------------------------------------
    def _recompute(self, prefix: IPv4Network) -> Route | None:
        """Re-run best-path selection for ``prefix`` and update Loc-RIB."""
        best = best_of(self.paths_for(prefix))
        if best is None:
            self.loc_rib.pop(prefix, None)
        else:
            self.loc_rib[prefix] = best
        return best
