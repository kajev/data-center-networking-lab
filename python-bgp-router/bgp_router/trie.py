"""A binary radix (Patricia-style) trie for IPv4 longest-prefix matching.

This is the data structure a FIB uses to answer "which route do I use to reach
address X?" — it walks the bits of the destination address and remembers the
deepest (longest) prefix that matched. Lookup is O(32) per address, independent
of the number of routes installed.
"""
from __future__ import annotations

import ipaddress
from collections.abc import Iterator
from typing import Generic, TypeVar

IPv4Network = ipaddress.IPv4Network
IPv4Address = ipaddress.IPv4Address

V = TypeVar("V")
_BITS = 32  # IPv4


def _bit(value: int, index: int) -> int:
    """Return bit ``index`` of a 32-bit integer, counting from the MSB (0..31)."""
    return (value >> (_BITS - 1 - index)) & 1


class _Node(Generic[V]):
    __slots__ = ("children", "network", "value", "has_value")

    def __init__(self) -> None:
        self.children: list[_Node[V] | None] = [None, None]
        self.network: IPv4Network | None = None
        self.value: V | None = None
        self.has_value: bool = False


class PrefixTrie(Generic[V]):
    """Maps IPv4 prefixes to values, with longest-prefix-match lookup."""

    def __init__(self) -> None:
        self._root: _Node[V] = _Node()
        self._size = 0

    def __len__(self) -> int:
        return self._size

    def insert(self, network: IPv4Network, value: V) -> None:
        """Insert/overwrite the value stored at ``network`` (a /len prefix)."""
        node = self._root
        addr = int(network.network_address)
        for i in range(network.prefixlen):
            b = _bit(addr, i)
            nxt = node.children[b]
            if nxt is None:
                nxt = _Node()
                node.children[b] = nxt
            node = nxt
        if not node.has_value:
            self._size += 1
        node.network = network
        node.value = value
        node.has_value = True

    def remove(self, network: IPv4Network) -> bool:
        """Remove the entry at ``network``. Returns True if something was removed."""
        node = self._root
        addr = int(network.network_address)
        for i in range(network.prefixlen):
            b = _bit(addr, i)
            node = node.children[b]
            if node is None:
                return False
        if not node.has_value:
            return False
        node.has_value = False
        node.value = None
        node.network = None
        self._size -= 1
        return True

    def search_lpm(self, address: IPv4Address) -> V | None:
        """Return the value of the longest prefix that contains ``address``."""
        node: _Node[V] | None = self._root
        addr = int(address)
        best: V | None = self._root.value if self._root.has_value else None
        for i in range(_BITS):
            assert node is not None
            node = node.children[_bit(addr, i)]
            if node is None:
                break
            if node.has_value:
                best = node.value
        return best

    def items(self) -> Iterator[tuple[IPv4Network, V]]:
        """Yield (network, value) for every entry, in trie (prefix) order."""
        stack: list[_Node[V]] = [self._root]
        while stack:
            node = stack.pop()
            if node.has_value and node.network is not None:
                yield node.network, node.value  # type: ignore[misc]
            # push right then left so left (0) is visited first
            for b in (1, 0):
                child = node.children[b]
                if child is not None:
                    stack.append(child)
