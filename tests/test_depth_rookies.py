"""2026-12-12: bench depth (byes and injuries) and rookies as players."""
import pandas as pd

from dfo.sim import depth as D

FLOOR = {"QB": 226, "RB": 85, "WR": 92, "TE": 105, "K": 120, "DEF": 110}
TEAM = {"QB": [(320, 15.0)], "RB": [(240, 14.0), (200, 14.0)], "WR": [(220, 15.0), (200, 15.0), (180, 15.0)],
        "TE": [(150, 15.0)], "K": [(140, 17)], "DEF": [(130, 17)]}


def test_a_backup_adds_points_and_a_scrub_does_not():
    base = D.season_points(TEAM, FLOOR)
    rb3 = D.season_points({**TEAM, "RB": TEAM["RB"] + [(150, 14.0)]}, FLOOR)
    scrub = D.season_points({**TEAM, "RB": TEAM["RB"] + [(60, 14.0)]}, FLOOR)   # below the waiver level
    assert rb3 > base + 20
    assert abs(scrub - base) < 1e-6


def test_empty_roster_scores_the_floor_everywhere():
    total = D.season_points({}, FLOOR)
    want = FLOOR["QB"] + 2 * FLOOR["RB"] + 3 * FLOOR["WR"] + FLOOR["TE"] + FLOOR["K"] + FLOOR["DEF"] + max(FLOOR["RB"], FLOOR["WR"], FLOOR["TE"])
    assert abs(total - want) < 1e-6


def test_missed_games_are_covered_by_the_waiver_level():
    one = D.season_points({"QB": [(320, 15.0)]}, FLOOR) - D.season_points({}, FLOOR)
    a = 15 / 18
    assert abs(one - 18 * a * (320 / 15 - FLOOR["QB"] / 18)) < 1e-6


def test_rookies_by_pick():
    from dfo.valuation.rookies import rookie_players
    t = pd.DataFrame([dict(year=1, rank=r, points=200 - 5 * r, games=14.0, pos="WR") for r in range(1, 41)])
    pk = pd.DataFrame([dict(owner="A", draft_year=2027, round=1, overall=3.0, original="A"),
                       dict(owner="A", draft_year=2028, round=2, overall=15.0, original="A")])
    r27 = rookie_players("A", 2027, table=t, pk=pk)
    assert list(r27.points) == [185.0]                  # the 2028 pick isn't a player yet
    assert rookie_players("A", 2031, table=t, pk=pk).empty


def test_spend_share_is_a_share():
    from dfo.sim.offseason_backtest import spend_share
    s = spend_share(write=False)
    assert 0.5 < s < 1.0
