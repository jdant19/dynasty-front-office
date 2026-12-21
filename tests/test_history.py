"""The History tab's data (dfo.frontdoor.history)."""
from dfo.frontdoor import history


def test_history_build():
    d = history.build()
    s = d["seasons"]
    by = {}
    for r in s:
        by.setdefault(r["season"], []).append(r)
    for season, rows in by.items():
        finishes = sorted(r["finish"] for r in rows)
        assert finishes == list(range(1, len(rows) + 1)), season          # one owner per finish
        assert sum(r["playoff"] == "Champion" for r in rows) == 1, season
        for r in rows:
            assert r["net"] == r["prize"] - d["prizes"]["entry_fee"]
            assert isinstance(r["net"], int)                               # whole dollars
    full = [y for y, rows in by.items() if len(rows) == 10]
    for y in full:                                                         # today's table pays out every entry fee
        assert sum(r["net"] for r in by[y]) == 0, y
    ids = [t["id"] for t in d["trades"]]
    assert len(ids) == len(set(ids))
    for t in d["trades"]:
        assert len(t["sides"]) >= 2
        for side in t["sides"]:
            assert side["got"]
            assert side["payout"] is None or isinstance(side["payout"], int)
    assert any(o["me"] and o["owner"] == "Jordan" for o in d["owners"])
    assert {r["owner"] for r in d["current"]["standings"]} and d["current"]["season"] == 2026
