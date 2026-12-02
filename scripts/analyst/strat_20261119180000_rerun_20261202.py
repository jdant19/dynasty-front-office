"""strat-20261119180000, 2026-12-02: Jordan asked why most of the 13 deals scored negative ("they were all
winners") and why tag Lamb + match Gibbs fell. Re-runs the main deals on the current snapshot so the answer
uses today's rosters (Sutton dropped, Cameron added since 11-24).

    PYTHONPATH=src python scripts/analyst/strat_20261119180000_rerun_20261202.py [n_sims]
Output: data/processed/analyst_strat-20261119180000_rerun_20261202.csv
"""
import sys
import warnings

import pandas as pd

sys.path.insert(0, "scripts/analyst")
import strat_20261119180000 as S  # noqa: E402
from dfo.common import PROCESSED  # noqa: E402
from dfo.decide.trades import live  # noqa: E402

warnings.filterwarnings("ignore")
N = int(sys.argv[1]) if len(sys.argv) > 1 else 6000
KEEP = ["1", "1c", "2", "3", "8", "9", "10", "11"]
st = live()
base = st.season_odds(None, N)
rows = []
for d in [d for d in S.DEALS if d[0] in KEEP]:
    e = st.evaluate(S.trade(*d), n=N, base=base).set_index("owner")
    me, them = e.loc["Jordan"], e.loc[d[2]]
    rows.append(dict(deal=d[0], trade=d[1], partner=d[2], legal=bool(me.legal),
                     jordan_2026_lineup_points=me.lineup_points_now, jordan_strength_2027=me.strength_change_2027,
                     jordan_strength_2028=me.strength_change_2028, jordan_strength_2029=me.strength_change_2029,
                     jordan_payout_now=me.payout_now, jordan_payout_later=me.payout_later, jordan_payout=me.payout,
                     jordan_p_first=f"{me.p_first_before:.0%} -> {me.p_first_after:.0%}",
                     partner_payout=them.payout, jordan_forced_drops=me.forced_drops, inputs=me.inputs, sims=N))
    print(rows[-1], flush=True)
pd.DataFrame(rows).to_csv(PROCESSED / "analyst_strat-20261119180000_rerun_20261202.csv", index=False)
