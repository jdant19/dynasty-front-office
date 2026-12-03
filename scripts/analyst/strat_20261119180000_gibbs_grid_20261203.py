"""strat-20261119180000, 2026-12-03: Jordan said Gibbs's RFA price is a range, not a fixed $138, and asked
whether Max's Olave + Warren deal still holds under each outcome. Re-scores deals 1 and 1c (and the other
deals at the likely price) with Gibbs's 2027 RFA salary in the designation plan set to each grid price.

    PYTHONPATH=src python scripts/analyst/strat_20261119180000_gibbs_grid_20261203.py [n_sims]
Output: data/processed/analyst_strat-20261119180000_gibbs_grid_20261203.csv
"""
import sys
import warnings

import pandas as pd

sys.path.insert(0, "scripts/analyst")
import strat_20261119180000 as S  # noqa: E402
from dfo.common import PROCESSED  # noqa: E402

warnings.filterwarnings("ignore")
N = int(sys.argv[1]) if len(sys.argv) > 1 else 6000
GRID = [60, 85, 110, 135]
GIBBS = "00-0039139"
_read = pd.read_csv
PRICE = {"v": None}


def read_csv(path, *a, **k):
    d = _read(path, *a, **k)
    if str(path).endswith("designation_plan.csv") and PRICE["v"] is not None:
        m = (d.player_id == GIBBS) & (d.offseason == 2027) & (d.type == "rfa")
        d.loc[m, "salary_2027"] = PRICE["v"]
    return d


pd.read_csv = read_csv
from dfo.decide.trades import live  # noqa: E402

rows = []
for gp in GRID:
    PRICE["v"] = gp
    st = live()
    base = st.season_odds(None, N)
    keep = ["1", "1c"] if gp != 135 else ["1", "1c", "2", "3", "8", "9", "10", "11"]
    for d in [d for d in S.DEALS if d[0] in keep]:
        e = st.evaluate(S.trade(*d), n=N, base=base).set_index("owner")
        me, them = e.loc["Jordan"], e.loc[d[2]]
        rows.append(dict(gibbs_price=gp, deal=d[0], trade=d[1], partner=d[2], legal=bool(me.legal),
                         jordan_2026_lineup_points=me.lineup_points_now, jordan_strength_2027=me.strength_change_2027,
                         jordan_strength_2028=me.strength_change_2028, jordan_payout_now=me.payout_now,
                         jordan_payout_later=me.payout_later, jordan_payout=me.payout,
                         jordan_p_first=f"{me.p_first_before:.0%} -> {me.p_first_after:.0%}",
                         partner_payout=them.payout, jordan_forced_drops=me.forced_drops, inputs=me.inputs, sims=N))
        print(rows[-1], flush=True)
pd.DataFrame(rows).to_csv(PROCESSED / "analyst_strat-20261119180000_gibbs_grid_20261203.csv", index=False)
