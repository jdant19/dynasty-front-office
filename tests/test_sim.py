"""Simulator and dial checks (Phase 5)."""
import pandas as pd

from dfo.common import PROCESSED, load_config


def _csv(name):
    return pd.read_csv(PROCESSED / name)


def test_2026_odds_are_a_proper_split_of_the_prize_pool():
    s = _csv("sim_2026.csv")
    pay = load_config("league")["payouts"]
    pool = sum(pay["regular_season"].values()) + sum(pay["playoffs"].values())
    assert abs(s.exp_payout.sum() - pool) < 0.02 * pool
    assert abs(s.p_first.sum() - 1) < 0.01 and abs(s.p_top4.sum() - 4) < 0.02
    assert abs(s.p_playoff_champ.sum() - 1) < 0.01


def test_weekly_scores_match_the_real_season():
    c = _csv("sim_calibration.csv").set_index("measure")
    for m in c.index:
        assert abs(c.loc[m, "simulated"] / c.loc[m, "actual"] - 1) < 0.10, m


def test_preseason_strength_has_skill_on_past_seasons():
    b = _csv("sim_future_backtest_summary.csv").set_index("event")
    assert b.loc["top 4", "brier"] < b.loc["top 4", "brier_no_skill"]
    assert b.loc["regular-season 1st", "brier"] <= b.loc["regular-season 1st", "brier_no_skill"]
    assert b.strength_vs_finish_rank_corr.iloc[0] > 0.15


def test_future_auctions_clear():
    st = _csv("sim_future_strength.csv")
    assert st.price_per_point.between(0.5, 3).all()
    assert len(st.owner.unique()) == 10 and set(st.season) == {2027, 2028, 2029}


def test_dial():
    d = _csv("dial.csv")
    assert len(d) == 10
    for c in ["per_point_2026", "per_point_2027", "per_point_2028", "per_point_2029"]:
        assert (d[c] >= -0.05).all(), c
    assert d.posture.str.match(r"^(push|build|no lever)").all()
    assert (d.per_point_2029_haircut <= d.per_point_2029 + 1e-9).all()


def test_dial_regular_season_point_excludes_playoffs():
    """A weekly lineup point moves seeding and the regular payouts only; with the regular-season places
    settled (1st clinched) it is worth nothing (2026-12-29: the full probe read $1.06 for Jordan)."""
    d = _csv("dial.csv").set_index("owner")
    assert "per_point_2026_regular" in d
    assert (d.per_point_2026_regular >= 0).all()
    s = _csv("sim_2026.csv").set_index("owner")
    settled = s.index[(s[["p_first", "p_second", "p_third"]].max(axis=1) >= 0.999) | (s.p_top4 <= 0.001)]
    assert (d.loc[settled, "per_point_2026_regular"] < 0.15).all()


def test_parameters_are_stamped():
    for f in ["params_absence.csv", "params_future_sim.csv"]:
        assert _csv(f).fit_date.notna().all(), f


def test_nfl_config_team_codes_are_strings():
    divs = load_config("nfl")["divisions"]
    teams = [t for ts in divs.values() for t in ts]
    assert len(teams) == 32 and all(isinstance(t, str) for t in teams) and "NO" in teams


def _draft_players():
    import pandas as pd
    rows = []
    # two teams that already start everyone except K and DEF; a deep pool of kickers and defenses,
    # and one scarce RB upgrade
    for o in ("A", "B"):
        for p, k in (("QB", 1), ("RB", 3), ("WR", 3), ("TE", 1)):
            for j in range(k):
                rows.append(dict(player_id=f"{o}{p}{j}", player=f"{o} {p}{j}", pos=p, team="T1", rate=5.0, owner=o, avail=1.0))
    rows.append(dict(player_id="rb", player="Big RB", pos="RB", team="T1", rate=13.0, owner="", avail=1.0))
    for j in range(6):
        rows.append(dict(player_id=f"k{j}", player=f"K{j}", pos="K", team="T1", rate=9.0 - 0.1 * j, owner="", avail=1.0))
        rows.append(dict(player_id=f"d{j}", player=f"D{j}", pos="DEF", team="T1", rate=7.0 - 0.1 * j, owner="", avail=1.0))
    return pd.DataFrame(rows)


def test_playoff_draft_rules():
    """greedy takes a kicker first (an empty slot gains his whole value); next_available takes the scarce
    RB upgrade first and leaves the deep K/DEF pool for later, and ends with a better lineup."""
    from dfo.sim import playoffs as P
    pl = _draft_players()
    eg = {"T1": 2.0}
    first = {}
    for rule in ("greedy", "next_available"):
        log = []
        lu = P.draft(("A", "B"), pl, eg, rule=rule, log=log)
        first[rule] = pl.player.iat[log[0]["row"]]
        v = (pl.rate * pl.avail * 2.0).to_numpy()
        first[rule + "_A"] = set(pl.pos.iloc[lu["A"]])
    assert first["greedy"] == "K0"
    assert first["next_available"] == "Big RB"
    assert {"K", "DEF"} <= first["next_available_A"]       # waiting still fills the deep slots
    # a forced pick is honored
    log = []
    P.draft(("A", "B"), pl, eg, rule="next_available", log=log, force={"A": ["d3"]})
    assert pl.player.iat[log[0]["row"]] == "D3"


def test_playoff_draft_kdef_last_and_position_force():
    """kdef_last (owners here, Jordan 2026-12-31) takes the RB upgrade before any K/DEF and still fills
    K and DEF; a forced "pos:DEF" pick takes the best defense left."""
    from dfo.sim import playoffs as P
    pl = _draft_players()
    eg = {"T1": 2.0}
    log = []
    lu = P.draft(("A", "B"), pl, eg, rule="kdef_last", log=log)
    first_kdef = min(k for k, r in enumerate(log) if pl.pos.iat[r["row"]] in ("K", "DEF"))
    assert pl.player.iat[log[0]["row"]] == "Big RB" and first_kdef >= 1
    assert {"K", "DEF"} <= set(pl.pos.iloc[lu["A"]]) and {"K", "DEF"} <= set(pl.pos.iloc[lu["B"]])
    log = []
    P.draft(("A", "B"), pl, eg, rule={"A": "next_available", "B": "kdef_last"}, log=log, force={"A": ["pos:DEF"]})
    assert pl.player.iat[log[0]["row"]] == "D0"


def test_playoff_draft_optimal_rule():
    """rule "optimal" (no league habits; each pick played out and priced in payout): A takes the scarce RB
    upgrade, not the kicker an empty slot would value most, and every team still fills K and DEF."""
    from dfo.sim import playoffs as P
    pl = _draft_players()
    pl["team"] = "KC"
    eg = {"KC": 2.0}
    log = []
    lu = P.draft(("A", "B"), pl, eg, rule="optimal", log=log, payout=P._Payout(pl, n=2000, seed=1))
    assert pl.player.iat[log[0]["row"]] == "Big RB"
    assert {"K", "DEF"} <= set(pl.pos.iloc[lu["A"]]) and {"K", "DEF"} <= set(pl.pos.iloc[lu["B"]])


def test_playoff_draft_waits_on_a_position_no_rival_can_use():
    """Jordan 2026-12-31: if every rival already has a QB, nobody can take ours, so it waits to the end.
    A needs a QB and a WR; B and C have QBs better than any in the pool and each need a WR. Greedy takes the bigger gain (QB); the
    next_available rule (and so optimal's rollouts and kdef_last) takes the contested WR first and still
    ends with the best QB."""
    import pandas as pd
    from dfo.sim import playoffs as P
    rows = []
    for o in ("A", "B", "C"):
        need = {"A": {"QB": 0, "WR": 2}, "B": {"QB": 1, "WR": 2}, "C": {"QB": 1, "WR": 2}}[o]
        for p, k in (("QB", need["QB"]), ("RB", 3), ("WR", need["WR"]), ("TE", 1), ("K", 1), ("DEF", 1)):
            for j in range(k):
                # strong RBs hold the FLEX, so a WR only fills a WR slot; B's and C's QBs beat any in the pool
                rate = 20.0 if p == "RB" else 40.0 if p == "QB" else 5.0
                rows.append(dict(player_id=f"{o}{p}{j}", player=f"{o} {p}{j}", pos=p, team="T1", rate=rate, owner=o, avail=1.0))
    for pid, p, r in (("qb1", "QB", 30.0), ("qb2", "QB", 29.0), ("wr1", "WR", 15.0), ("wr2", "WR", 10.0), ("wr3", "WR", 6.0)):
        rows.append(dict(player_id=pid, player=pid, pos=p, team="T1", rate=r, owner="", avail=1.0))
    pl = pd.DataFrame(rows)
    eg = {"T1": 1.0}
    first = {}
    for rule in ("greedy", "next_available", "kdef_last"):
        log = []
        lu = P.draft(("A", "B", "C"), pl, eg, rule=rule, log=log)
        first[rule] = pl.player.iat[log[0]["row"]]
        first[rule + "_A"] = set(pl.player.iloc[lu["A"]])
    assert first["greedy"] == "qb1"
    assert first["next_available"] == "wr1" and first["kdef_last"] == "wr1"
    assert {"wr1", "qb1"} <= first["next_available_A"]
