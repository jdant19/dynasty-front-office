import numpy as np

from dfo.projections import injury


def test_pending_uses_the_after_a_miss_rate_then_the_curve_one_game_on():
    p_now = float(injury.pending_play([1])[0])
    assert 0.2 < p_now < 0.6
    a = injury.profile("Out", "RB", 4, 0.9, p_now, missed_before=1, pending=True)
    b = injury.profile("Out", "RB", 5, 0.9, 0.0, missed_before=1)
    assert a[0] == p_now and np.allclose(a[1:], p_now * 0.9 + (1 - p_now) * b[2:])   # a week sooner; healthy if he plays now
    assert injury.profile("Out", "RB", 4, 0.9, 0.0, missed_before=1)[0] == 0.0


def test_rank_signal_moves_pending_and_questionable_players():
    import pandas as pd
    from dfo.projections import rank_play
    wk = pd.DataFrame(dict(player_id=["g", "u", "q"], pos=["RB", "RB", "WR"], proj=[15.0, 10.0, 10.0],
                           low=[5.0, 3.0, 3.0], high=[25.0, 18.0, 18.0]))
    st = pd.DataFrame(dict(status=["Out", "Out", "Questionable"], source="league site", practice="none",
                           missed_before=[1, 1, 0], ir_games=0, pending=[True, True, False]),
                      index=["g", "u", "q"])
    ranks = rank_play.features(pd.DataFrame(dict(player_id=["g", "u", "q"], rank_now=[1.0, np.nan, 60.0],
                                                 usual=[1.0, 10.0, 8.0])))
    out = injury.apply_week(wk, st, ranks).set_index("player_id")
    flat = injury.apply_week(wk, st).set_index("player_id")
    assert out.loc["g", "play_prob"] > 0.6 > flat.loc["g", "play_prob"]          # ranked as usual: likely plays
    assert out.loc["u", "play_prob"] < 0.15                                        # unranked: likely sits
    assert out.loc["q", "play_prob"] < flat.loc["q", "play_prob"]                  # fell far: less likely
    assert out.rank_signal.all()
