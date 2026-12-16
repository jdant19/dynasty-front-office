import numpy as np

from dfo.projections import injury


def test_pending_uses_the_after_a_miss_rate_then_the_curve_one_game_on():
    p_now = float(injury.pending_play([1])[0])
    assert 0.2 < p_now < 0.6
    a = injury.profile("Out", "RB", 4, 0.9, p_now, missed_before=1, pending=True)
    b = injury.profile("Out", "RB", 5, 0.9, 0.0, missed_before=1)
    assert a[0] == p_now and np.allclose(a[1:], b[2:])        # the season's return comes a week sooner
    assert injury.profile("Out", "RB", 4, 0.9, 0.0, missed_before=1)[0] == 0.0
