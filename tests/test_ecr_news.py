import numpy as np
import pandas as pd

from dfo.projections import ecr_news


def test_risers_lean_on_fantasypros_and_fallers_are_left_alone():
    wk = pd.DataFrame(dict(player_id=["a", "b", "c", "d"], pos="RB", proj=[5.0, 12.0, 10.0, 4.0],
                           low=[1.0, 6.0, 4.0, 0.5], high=[10.0, 20.0, 18.0, 9.0], bye=[False, False, False, True]))
    # latest ranks: a jumped from RB40 to RB20 (Vaki-like), b fell from RB10 to RB30, c barely moved,
    # d rose but is on bye
    now = pd.DataFrame(dict(player_id=["a", "b", "c", "d"], pos="RB", ecr=[20.0, 30.0, 11.0, 5.0],
                            fp_proj=[11.0, 6.0, 10.5, 9.0]))
    others = pd.DataFrame(dict(player_id=[f"x{i}" for i in range(40)], pos="RB", ecr=np.arange(40) + 0.5, fp_proj=1.0))
    now = pd.concat([now, others])
    r_now = now.assign(r=now.groupby("pos").ecr.rank()).set_index("player_id").r
    wed = pd.DataFrame(dict(player_id=["a", "b", "c", "d"], rank_wed=[r_now["a"] + 20, r_now["b"] - 20,
                                                                    r_now["c"] + 1, r_now["d"] + 20]))
    out = ecr_news.apply(wk, now, wed, dict(threshold=8, weight=0.9)).set_index("player_id")
    assert out.loc["a", "rank_move"] == 20
    assert abs(out.loc["a", "proj"] - (0.1 * 5.0 + 0.9 * 11.0)) < 1e-9
    assert out.loc["a", "high"] > 10.0 and out.loc["a", "news_weight"] == 0.9
    assert out.loc["b", "proj"] == 12.0 and out.loc["b", "news_weight"] == 0.0     # fallers: injury model
    assert out.loc["c", "proj"] == 10.0                                             # small moves: model
    assert out.loc["d", "proj"] == 4.0                                              # bye: untouched


def test_no_wednesday_version_means_no_change():
    wk = pd.DataFrame(dict(player_id=["a"], pos="RB", proj=[5.0], low=[1.0], high=[9.0], bye=[False]))
    now = pd.DataFrame(dict(player_id=["a"], pos="RB", ecr=[3.0], fp_proj=[15.0]))
    out = ecr_news.apply(wk, now, pd.DataFrame(columns=["player_id", "rank_wed"]))
    assert out.proj.iloc[0] == 5.0


def test_a_near_zero_projection_stays_inside_its_range():
    wk = pd.DataFrame(dict(player_id=["z"], pos="QB", proj=[0.0], low=[0.0], high=[0.0], bye=[False]))
    now = pd.DataFrame(dict(player_id=["z"] + [f"x{i}" for i in range(30)], pos="QB",
                            ecr=[5.0] + list(np.arange(30) + 0.5), fp_proj=[0.2] + [1.0] * 30))
    r = now.assign(r=now.ecr.rank()).set_index("player_id").r["z"]
    out = ecr_news.apply(wk, now, pd.DataFrame(dict(player_id=["z"], rank_wed=[r + 10])), dict(threshold=8, weight=0.9))
    assert out.low.iloc[0] <= out.proj.iloc[0] <= out.high.iloc[0] and out.proj.iloc[0] > 0
