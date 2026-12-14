import pandas as pd

from dfo.projections import ecr_history


def test_fresh_ranks_used_only_for_the_same_week_and_when_newer(tmp_path, monkeypatch):
    rows = pd.DataFrame(dict(fantasypros_id=range(250), player_name=[f"P{i}" for i in range(250)], page_pos="WR",
                             team="DET", ecr=[i + 1.0 for i in range(250)], sd=1.0, r2p_pts=5.0, rank_min=1,
                             rank_max=9, week=15, year=2026, scoring="HALF", last_updated="x",
                             scrape_date="2026-12-20T16:40:00+00:00"))
    f = tmp_path / "latest.csv"
    rows.to_csv(f, index=False)
    monkeypatch.setattr(ecr_history, "FRESH", f)
    got = ecr_history._fresh_version(2026, 15, pd.Timestamp("2026-12-20 04:00"))
    assert got is not None and len(got) == 250 and set(got.pos) == {"WR"} and got.fp_proj.eq(5.0).all()
    assert ecr_history._fresh_version(2026, 16, None) is None                                 # other week
    assert ecr_history._fresh_version(2026, 15, pd.Timestamp("2026-12-20 11:00")) is None      # mirror newer
