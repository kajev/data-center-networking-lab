"""BGP route objects and the (simplified) best-path decision process."""
from __future__ import annotations

import enum
import ipaddress
from dataclasses import dataclass, field

IPv4Network = ipaddress.IPv4Network
IPv4Address = ipaddress.IPv4Address


class Origin(enum.IntEnum):
    """BGP ORIGIN attribute. Lower is preferred in the decision process."""

    IGP = 0
    EGP = 1
    INCOMPLETE = 2


@dataclass(frozen=True)
class Route:
    """A single BGP path for a prefix, as learned from one peer.

    Mirrors the attributes that drive real best-path selection. ``peer`` is the
    label of the neighbour we learned it from (its key in the Adj-RIB-In);
    ``peer_id`` is that neighbour's BGP identifier, used only as a final
    deterministic tie-break.
    """

    prefix: IPv4Network
    next_hop: IPv4Address
    as_path: tuple[int, ...] = ()
    local_pref: int = 100
    med: int = 0
    origin: Origin = Origin.IGP
    peer: str = "local"
    peer_id: IPv4Address = field(default_factory=lambda: IPv4Address("0.0.0.0"))

    # -- construction helpers --------------------------------------------------
    @staticmethod
    def make(
        prefix: str,
        next_hop: str,
        as_path: tuple[int, ...] | list[int] = (),
        *,
        local_pref: int = 100,
        med: int = 0,
        origin: Origin = Origin.IGP,
        peer: str = "local",
        peer_id: str = "0.0.0.0",
    ) -> Route:
        return Route(
            prefix=ipaddress.ip_network(prefix, strict=False),
            next_hop=ipaddress.ip_address(next_hop),
            as_path=tuple(as_path),
            local_pref=local_pref,
            med=med,
            origin=origin,
            peer=peer,
            peer_id=ipaddress.ip_address(peer_id),
        )

    # -- decision process ------------------------------------------------------
    def selection_key(self) -> tuple:
        """Sort key for best-path selection; the **smallest** key wins.

        Simplified BGP decision process, in priority order:

        1. Highest LOCAL_PREF      -> negate so smaller key = higher pref
        2. Shortest AS_PATH
        3. Lowest ORIGIN           (IGP < EGP < INCOMPLETE)
        4. Lowest MED
        5. Lowest peer BGP-ID, then lowest next-hop (deterministic tie-break)
        """
        return (
            -self.local_pref,
            len(self.as_path),
            int(self.origin),
            self.med,
            int(self.peer_id),
            int(self.next_hop),
        )

    def __str__(self) -> str:
        path = " ".join(map(str, self.as_path)) or "i"
        return (
            f"{self.prefix!s:<18} via {self.next_hop} "
            f"(peer={self.peer}, lp={self.local_pref}, "
            f"as_path=[{path}], med={self.med}, origin={self.origin.name.lower()})"
        )


def best_of(routes: list[Route]) -> Route | None:
    """Return the single best route by the decision process, or None if empty."""
    if not routes:
        return None
    return min(routes, key=Route.selection_key)
