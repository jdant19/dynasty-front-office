"""2026-12-12 fixes: future auction prices by caliber, and the later-season clearing price."""
import numpy as np
import pandas as pd

from dfo.valuation.prices import caliber_points


class _EV:
    """Stand-in for ExpectedValue: an August rank r is expected to score 300 - 10 r."""
    def predict(self, pos, rank, k):
        return pd.DataFrame({"points": 300 - 10 * rank.to_numpy(dtype=float)}, index=rank.index)


def test_caliber_uses_rank_not_the_flattened_projection():
    pos = pd.Series(["RB", "RB", "RB", "WR", "K"])
    pts = pd.Series([171.0, 180.0, 150.0, 175.0, 140.0])
    out = caliber_points(pos, pts, _EV())
    # RB ranks: 180 -> 1, 171 -> 2, 150 -> 3; WR 175 -> 1; K keeps its own points (streamed)
    assert list(out) == [280.0, 290.0, 270.0, 290.0, 140.0]


def test_caliber_skips_missing_projections():
    pos = pd.Series(["RB", "RB"])
    pts = pd.Series([np.nan, 160.0])
    out = caliber_points(pos, pts, _EV())
    assert np.isnan(out[0]) and out[1] == 290.0


def test_price_floor_is_lowest_real_auction():
    from dfo.sim import future as F
    lam = pd.read_csv(F.PROCESSED / "val_auction_lambda.csv")
    assert F.price_floor() == lam.lambda_used.min() > 1.0


def test_later_prices_not_below_floor():
    from dfo.sim import future as F
    st = F.strengths()
    assert (st.price_per_point >= round(F.price_floor(), 3) - 1e-9).all()


def test_curve_top_is_averaged_over_seasons():
    """One huge season can't set the top step: the first n player-seasons share their mean."""
    from dfo.valuation.expected import _iso_pooled
    x = np.log(np.array([1.0, 1.2, 1.4, 2.0, 3.0, 5.0]))
    y = np.array([410.0, 360.0, 350.0, 340.0, 300.0, 250.0])
    iso = _iso_pooled(x, y, 3)
    assert abs(iso.predict(np.log([1.0]))[0] - 373.3) < 0.1
    assert iso.predict(np.log([1.0]))[0] >= iso.predict(np.log([2.0]))[0]


def test_newer_classes_push_our_ranks_down():
    from dfo.valuation.prices import august_rank
    newer = pd.DataFrame(dict(years_ahead=[1, 1, 1], pos=["RB"] * 3, rank=[1, 12, 24], newer=[0.0, 1.0, 2.0]))
    out = august_rank(pd.Series(["RB", "RB", "WR"]), pd.Series([1.0, 12.0, 12.0]), 1, newer)
    assert out[0] == 1.0                       # nobody newer ranks above the top
    assert 12.8 <= out[1] <= 13.2              # about one rookie above our RB12
    assert out[2] == 12.0                      # no table for WR: unchanged
