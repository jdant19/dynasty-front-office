"""The Playoffs tab's data (dfo.frontdoor.playoff_draft): closed until the spot is clinched, whole dollars."""
import pandas as pd

from dfo.frontdoor import playoff_draft as PD


def _sim(p4):
    return pd.DataFrame(dict(owner=["Jordan", "Zach", "Johnny", "Russ", "Max"], p_top4=[p4, 1, 1, 1, 0],
                             p_first=[.5, .3, .1, .1, 0], p_playoff_champ=[.4, .2, .2, .2, 0],
                             p_playoff_second=[.2, .3, .3, .2, 0], exp_playoff_payout=[100.4, 60.6, 50, 50, 0]))


def test_closed_until_clinched(monkeypatch):
    real = PD._read
    monkeypatch.setattr(PD, "_read", lambda n: _sim(0.98) if n == "sim_2026.csv" else real(n))
    d = PD.build()
    assert d["open"] is False and "board_optimal" not in d and "keeps" not in d


def test_open_when_clinched(monkeypatch):
    real = PD._read
    monkeypatch.setattr(PD, "_read", lambda n: _sim(0.999) if n == "sim_2026.csv" else real(n))
    d = PD.build()
    assert d["open"] is True
    assert [t["payout"] for t in d["teams"]] == [100, 61, 50, 50]          # whole dollars
    for o in d.get("orders_optimal", []):
        assert all(isinstance(v, int) for v in o["payout"].values())
    if d.get("orders_optimal"):
        assert d["orders_optimal"][-1]["order"] == PD.OPT_RULE            # the rule's own picks shown last
        assert d["rec"]["do"].startswith("Draft ")
