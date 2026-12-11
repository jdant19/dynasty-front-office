"""Game-day decisions (2026-12-11): fallbacks that still play, handcuffs, IR spots, move deadlines.
Jordan kept doing these by hand in a chat; the card had offered Romeo Doubs (Thursday) as the Sunday
fallback for Gibbs."""
import pandas as pd

from dfo.decide import bench, lineup

T = lambda s: pd.Timestamp(s, tz="UTC")


def _row(pid, pos, team, proj, ko, slot=None, status=""):
    return dict(player_id=pid, player=pid, pos=pos, team=team, proj=proj, low=proj / 2, high=proj * 1.5, kickoff=ko,
                slot=slot, injury_status=status, play_prob=1.0, fp_rank=None, bye=False)


def test_fallback_only_from_games_not_yet_started(monkeypatch):
    monkeypatch.setattr(lineup, "slots", lambda: ({"QB": 0, "RB": 1, "WR": 1, "TE": 0, "FLEX": 0, "K": 0, "DEF": 0}, ["RB", "WR", "TE"]))
    monkeypatch.setattr(lineup, "_handcuff_bump", lambda x, df: df)
    sun, thu = T("2026-12-13 18:00"), T("2026-12-11 01:15")
    line = pd.DataFrame([_row("gibbs", "RB", "DET", 9.0, sun, "RB", "Questionable"), _row("chase", "WR", "CIN", 15, sun, "WR")])
    pool = pd.concat([line, pd.DataFrame([_row("doubs", "RB", "NE", 8.0, thu), _row("vaki", "RB", "DET", 6.0, sun)])], ignore_index=True)
    out = lineup.fallback(line.iloc[0], line, pool, None, None)
    assert "vaki" in out["start_instead"] and "doubs" not in out["start_instead"]


def test_handcuff_projects_up_when_lead_sits():
    assert 9 < bench.handcuff_points(20.0, 5.0) < 12
    assert bench.handcuff_points(20.0, 5.0) > bench.handcuff_points(8.0, 5.0)


def test_ir_moves(monkeypatch):
    r = pd.DataFrame(dict(player=["Dart", "Brazzell", "Gainwell"], player_id=["d", "b", "g"], slot=["IR", "BN", "BN"],
                          injury_status=["", "IR", "Out"]))
    wk = pd.DataFrame(dict(player_id=["d", "b", "g"], injury_status=["", "IR", "Out"]))
    txt = " ".join(x["text"] for x in bench.ir_moves(r, wk))
    assert "Dart is on IR but no longer listed out" in txt
    assert "Move Brazzell (IR) to IR" in txt          # one IR spot open: the first eligible gets it
    assert "Gainwell" not in txt


def test_move_deadline_is_the_earlier_kickoff(monkeypatch, tmp_path):
    from dfo.decide import waivers
    monkeypatch.setattr(lineup, "kickoffs", lambda week: pd.Series({"PHI": T("2030-01-06 18:00"), "TB": T("2030-01-07 01:15")}))
    monkeypatch.setattr(waivers.pd, "read_csv", lambda *a, **k: pd.DataFrame(dict(player_id=["DEF-PHI", "DEF-TB"], team=["PHI", "TB"])))
    assert waivers.deadline({"add": "DEF-PHI", "drop": "DEF-TB"}, 14) == lineup.when(T("2030-01-06 18:00"))
