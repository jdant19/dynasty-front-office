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
            assert r["net"] == r["prize"] - r["fee"]
            assert isinstance(r["net"], int)                               # whole dollars
            assert r["net_today"] in (-100, 0, 100, 200, 300, 400, 500)     # today's table: rankings compare eras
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


def test_net_profit_matches_league_sheet():
    """Scaled for the seasons' actual entry fee and prizes, career net equals the commissioner's profit column."""
    d = history.build()
    net = {}
    for r in d["seasons"]:
        net[r["owner"]] = net.get(r["owner"], 0) + r["net"]
    sheet = {c["owner"]: c["profit"] for c in d["career_sheet"]}
    assert set(sheet) == set(net)
    assert net == sheet


def test_payout_scale():
    pay = {"history": [{"from": 2013, "to": 2018, "scale": 0.25}, {"from": 2019, "to": 2023, "scale": 0.5},
                       {"from": 2024, "to": None, "scale": 1.0}]}
    assert [history.payout_scale(y, pay) for y in (2013, 2018, 2019, 2023, 2024, 2030)] == [.25, .25, .5, .5, 1, 1]
