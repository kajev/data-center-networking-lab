"""Forwarding Information Base.

The FIB is the dataplane view: given a destination address, which next hop do we
send to? It is built from the Loc-RIB's best paths and uses a binary trie for
longest-prefix-match lookups.
"""
from __future__ import annotations

import ipaddress

from .route import Route
from .trie import PrefixTrie

IPv4Network = ipaddress.IPv4Network
IPv4Address = ipaddress.IPv4Address


class FIB:
    def __init__(self) -> None:
        self._trie: PrefixTrie[Route] = PrefixTrie()

    def install(self, prefix: IPv4Network, route: Route) -> None:
        self._trie.insert(prefix, route)

    def withdraw(self, prefix: IPv4Network) -> None:
        self._trie.remove(prefix)

    def lookup(self, address: str | IPv4Address) -> Route | None:
        """Longest-prefix-match the destination address to a forwarding route."""
        if isinstance(address, str):
            address = ipaddress.ip_address(address)
        return self._trie.search_lpm(address)

    def next_hop(self, address: str | IPv4Address) -> IPv4Address | None:
        route = self.lookup(address)
        return route.next_hop if route else None

    def entries(self) -> list[tuple[IPv4Network, Route]]:
        return sorted(self._trie.items(), key=lambda kv: (int(kv[0].network_address), kv[0].prefixlen))

    def __len__(self) -> int:
        return len(self._trie)
