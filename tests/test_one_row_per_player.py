import pandas as pd

from dfo.projections.current import one_row_per_player


def test_double_listed_player_keeps_home_position(tmp_path, monkeypatch):
    import dfo.projections.current as cur
    (tmp_path / "player_ids.csv").write_text("canonical_id,name,pos\nA,Velus Jones Jr.,RB\nB,Other,WR\n")
    monkeypatch.setattr(cur, "PROCESSED", tmp_path)
    d = pd.DataFrame(dict(player_id=["A", "B", "A"], pos=["RB", "WR", "WR"], proj=[1.0, 5.0, 3.0]))
    out = one_row_per_player(d, "proj")
    assert out.player_id.is_unique
    assert out.set_index("player_id").pos["A"] == "RB"      # home position wins over more points
    assert list(out.player_id) == ["A", "B"]                  # original order kept


def test_unique_input_untouched():
    d = pd.DataFrame(dict(player_id=["A", "B"], pos=["RB", "WR"], proj=[1.0, 2.0]))
    assert one_row_per_player(d, "proj") is d
