"""Tests for the simplified BGP router: LPM trie, decision process, RIB/FIB."""
import ipaddress

import pytest
from bgp_router import BGPRouter, Origin, PrefixTrie, Route, best_of

net = lambda s: ipaddress.ip_network(s)  # noqa: E731


# --- longest-prefix-match trie ------------------------------------------------
def make_trie():
    t = PrefixTrie()
    t.insert(net("0.0.0.0/0"), "default")
    t.insert(net("10.0.0.0/8"), "ten")
    t.insert(net("10.1.0.0/16"), "ten-one")
    t.insert(net("10.1.1.0/24"), "ten-one-one")
    return t


@pytest.mark.parametrize("addr,expected", [
    ("10.1.1.5", "ten-one-one"),   # most specific
    ("10.1.2.5", "ten-one"),        # /16 wins
    ("10.2.2.2", "ten"),            # /8 wins
    ("8.8.8.8", "default"),         # only default matches
])
def test_lpm_returns_most_specific(addr, expected):
    assert make_trie().search_lpm(ipaddress.ip_address(addr)) == expected


def test_lpm_no_default_returns_none():
    t = PrefixTrie()
    t.insert(net("10.0.0.0/8"), "ten")
    assert t.search_lpm(ipaddress.ip_address("8.8.8.8")) is None


def test_trie_remove_falls_back_to_shorter_prefix():
    t = make_trie()
    assert t.search_lpm(ipaddress.ip_address("10.1.1.5")) == "ten-one-one"
    assert t.remove(net("10.1.1.0/24")) is True
    assert t.search_lpm(ipaddress.ip_address("10.1.1.5")) == "ten-one"  # now matches /16
    assert t.remove(net("10.1.1.0/24")) is False  # already gone


def test_trie_overwrite_and_size():
    t = PrefixTrie()
    t.insert(net("10.0.0.0/8"), "a")
    t.insert(net("10.0.0.0/8"), "b")  # overwrite, not a new entry
    assert len(t) == 1
    assert t.search_lpm(ipaddress.ip_address("10.9.9.9")) == "b"


# --- best-path decision process ----------------------------------------------
def test_local_pref_beats_shorter_as_path():
    high_lp = Route.make("10.0.0.0/24", "1.1.1.1", (1, 2, 3), local_pref=200, peer="x")
    short = Route.make("10.0.0.0/24", "2.2.2.2", (9,), local_pref=100, peer="y")
    assert best_of([short, high_lp]) is high_lp


def test_shorter_as_path_wins_when_local_pref_equal():
    short = Route.make("10.0.0.0/24", "1.1.1.1", (1,), peer="x")
    long = Route.make("10.0.0.0/24", "2.2.2.2", (1, 2, 3), peer="y")
    assert best_of([long, short]) is short


def test_origin_breaks_tie():
    igp = Route.make("10.0.0.0/24", "1.1.1.1", (1,), origin=Origin.IGP, peer="x")
    inc = Route.make("10.0.0.0/24", "2.2.2.2", (1,), origin=Origin.INCOMPLETE, peer="y")
    assert best_of([inc, igp]) is igp


def test_med_breaks_tie():
    lo = Route.make("10.0.0.0/24", "1.1.1.1", (1,), med=10, peer="x")
    hi = Route.make("10.0.0.0/24", "2.2.2.2", (1,), med=50, peer="y")
    assert best_of([hi, lo]) is lo


def test_peer_id_is_final_deterministic_tiebreak():
    a = Route.make("10.0.0.0/24", "1.1.1.1", (1,), peer="x", peer_id="10.0.0.1")
    b = Route.make("10.0.0.0/24", "2.2.2.2", (1,), peer="y", peer_id="10.0.0.2")
    assert best_of([b, a]) is a  # lowest BGP-ID wins
    # selection is independent of input order
    assert best_of([a, b]) is a


def test_best_of_empty_is_none():
    assert best_of([]) is None


# --- router: announce / withdraw / reconvergence -----------------------------
def test_announce_installs_into_fib():
    r = BGPRouter("10.255.255.1", 65001)
    r.announce(Route.make("10.10.4.0/24", "10.0.12.2", (65002, 65004), peer="rtrB"))
    assert str(r.next_hop("10.10.4.9")) == "10.0.12.2"


def test_withdraw_reconverges_to_backup_path():
    r = BGPRouter("10.255.255.1", 65001)
    r.announce(Route.make("10.10.4.0/24", "10.0.13.2", (65003, 65004), peer="rtrC",
                          peer_id="10.255.255.3"))
    r.announce(Route.make("10.10.4.0/24", "10.0.12.2", (65002, 65004), peer="rtrB",
                          peer_id="10.255.255.2", local_pref=200))
    assert str(r.next_hop("10.10.4.9")) == "10.0.12.2"   # primary via B (local_pref)

    res = r.withdraw("rtrB", "10.10.4.0/24")
    assert res.changed
    assert str(r.next_hop("10.10.4.9")) == "10.0.13.2"   # backup via C


def test_local_pref_keeps_primary_when_path_lengthens():
    # Mirrors the diamond lab: A pins rtrB with local_pref 200. When B's path to D
    # lengthens (local repair via the cross-link), local_pref still outranks
    # AS_PATH length, so A keeps B as next hop (traffic detours A->B->C->D).
    r = BGPRouter("10.255.255.1", 65001)
    r.announce(Route.make("10.10.4.0/24", "10.0.13.2", (65003, 65004), peer="rtrC",
                          peer_id="10.255.255.3"))
    r.announce(Route.make("10.10.4.0/24", "10.0.12.2", (65002, 65004), peer="rtrB",
                          peer_id="10.255.255.2", local_pref=200))
    assert str(r.next_hop("10.10.4.9")) == "10.0.12.2"   # primary via B

    # B re-advertises the same prefix with a longer AS_PATH (still local_pref 200).
    r.announce(Route.make("10.10.4.0/24", "10.0.12.2", (65002, 65003, 65004),
                          peer="rtrB", peer_id="10.255.255.2", local_pref=200))
    best = r.rib.best(ipaddress.ip_network("10.10.4.0/24"))
    assert best.peer == "rtrB"                            # still B, despite longer path
    assert best.as_path == (65002, 65003, 65004)
    assert str(r.next_hop("10.10.4.9")) == "10.0.12.2"


def test_withdraw_last_path_makes_prefix_unreachable():
    r = BGPRouter("10.255.255.1", 65001)
    r.announce(Route.make("10.10.4.0/24", "10.0.12.2", (65002,), peer="rtrB"))
    res = r.withdraw("rtrB", "10.10.4.0/24")
    assert res.best is None
    assert r.lookup("10.10.4.9") is None


def test_default_route_is_fallback_only():
    r = BGPRouter("10.255.255.1", 65001)
    r.announce(Route.make("0.0.0.0/0", "10.0.12.2", (65002,), peer="rtrB"))
    r.announce(Route.make("10.10.3.0/24", "10.0.13.2", (65003,), peer="rtrC"))
    assert str(r.next_hop("10.10.3.7")) == "10.0.13.2"   # specific wins
    assert str(r.next_hop("8.8.8.8")) == "10.0.12.2"     # default catches the rest


def test_as_path_loop_is_rejected():
    r = BGPRouter("10.255.255.1", 65001)
    res = r.announce(Route.make("10.10.9.0/24", "10.0.12.2", (65002, 65001), peer="rtrB"))
    assert res.rejected is not None
    assert r.lookup("10.10.9.1") is None


def test_better_path_replaces_installed_route():
    r = BGPRouter("10.255.255.1", 65001)
    r.announce(Route.make("10.10.4.0/24", "10.0.13.2", (65003, 65004), peer="rtrC"))
    assert str(r.next_hop("10.10.4.1")) == "10.0.13.2"
    # a higher-local-pref path arrives -> FIB should switch
    res = r.announce(Route.make("10.10.4.0/24", "10.0.12.2", (65002, 65004),
                                peer="rtrB", local_pref=200))
    assert res.changed
    assert str(r.next_hop("10.10.4.1")) == "10.0.12.2"
