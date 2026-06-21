"""A simplified, single-node BGP speaker in pure Python.

Public API::

    from bgp_router import BGPRouter, Route, Origin

    r = BGPRouter(router_id="10.255.255.1", local_as=65001)
    r.announce(Route.make("10.10.4.0/24", next_hop="10.0.12.2",
                          as_path=(65002, 65004), peer="rtrB"))
    r.next_hop("10.10.4.7")   # -> IPv4Address('10.0.12.2')
"""
from .fib import FIB
from .rib import RIB
from .route import Origin, Route, best_of
from .router import BGPRouter, UpdateResult
from .trie import PrefixTrie

__all__ = [
    "BGPRouter",
    "UpdateResult",
    "Route",
    "Origin",
    "best_of",
    "RIB",
    "FIB",
    "PrefixTrie",
]
