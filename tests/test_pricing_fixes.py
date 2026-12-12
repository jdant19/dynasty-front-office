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
