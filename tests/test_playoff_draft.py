"""The Playoffs tab's data (dfo.frontdoor.playoff_draft): closed until the spot is clinched, whole dollars."""
import pandas as pd

from dfo.frontdoor import playoff_draft as PD


def _sim(p4):
    return pd.DataFrame(dict(owner=["Jordan", "Zach", "Johnny", "Russ", "Max"], p_top4=[p4, 1, 1, 1, 0],
                             p_first=[.5, .3, .1, .1, 0], p_playoff_champ=[.4, .2, .2, .2, 0],
                             p_playoff_second=[.2, .3, .3, .2, 0], exp_playoff_payout=[100.4, 60.6, 50, 50, 0]))


def test_hidden_until_clinched_but_still_built(monkeypatch):
    """Jordan 2026-12-31: hidden (open false) until clinched, but reachable, so the content is still built."""
    real = PD._read
    monkeypatch.setattr(PD, "_read", lambda n: _sim(0.98) if n == "sim_2026.csv" else real(n))
    d = PD.build()
    assert d["open"] is False and "haven't clinched" in d["note"] and d["seeds"]


def test_jordan_seeded_when_not_in_likely_four(monkeypatch, tmp_path):
    from dfo.decide import playoffs as DP
    s = _sim(0.3)
    s.loc[s.owner == "Max", ["p_top4", "p_first"]] = [0.9, 0.05]
    s.to_csv(tmp_path / "sim_2026.csv", index=False)
    monkeypatch.setattr(DP, "PROCESSED", tmp_path)
    seeds = DP.likely_seeds()
    assert "Jordan" in seeds and len(seeds) == 4


def test_open_when_clinched(monkeypatch):
    from dfo.decide import playoffs as DP
    real = PD._read
    monkeypatch.setattr(PD, "_read", lambda n: _sim(0.999) if n == "sim_2026.csv" else real(n))
    # seeds from the same fake simulation, not the live sim_2026.csv (2027-01-01: the live file made this fail)
    monkeypatch.setattr(DP, "likely_seeds", lambda: DP.seed_order(_sim(0.999)))
    d = PD.build()
    assert d["open"] is True and d["note"] == ""
    assert d.get("slots", {}).get("starters", {}).get("FLEX") == 1
    assert [t["payout"] for t in d["teams"]] == [100, 61, 50, 50]          # whole dollars
    for o in d.get("orders_optimal", []):
        assert all(isinstance(v, int) for v in o["payout"].values())
    if d.get("orders_optimal"):
        assert d["orders_optimal"][-1]["order"] == PD.OPT_RULE            # the rule's own picks shown last
        assert d["rec"]["do"].startswith("Draft ")


def test_backstop_counts_every_flex():
    """Jordan 2026-12-31: the FLEX can be any of RB/WR/TE, so the backstop is 4 teams x starters + 4 FLEX."""
    from dfo.decide.playoffs import backstop
    assert backstop() == {"QB": 4, "RB": 12, "WR": 16, "TE": 8, "K": 4, "DEF": 4}


def test_seed_ties_break_on_chance_of_second():
    """2027-01-01: Jordan clinched 1st, every rival had p_first 0, and seeds 2-4 followed the file's row order."""
    from dfo.decide.playoffs import seed_order
    s = pd.DataFrame(dict(owner=["Jordan", "Johnny", "Zach", "Russ", "Ben"], p_top4=[1, 1, 1, 1, 0],
                          p_first=[1, 0, 0, 0, 0], p_second=[0, .379, .467, .154, 0], p_third=[0, .478, .284, .239, 0]))
    assert seed_order(s) == ["Jordan", "Zach", "Johnny", "Russ"]
    assert seed_order(s.iloc[::-1]) == ["Jordan", "Zach", "Johnny", "Russ"]      # row order no longer matters
