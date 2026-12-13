"""Rookie values from rookie rank (Jordan 2026-12-12: "use dynasty rankings to start adding more clear rookie
values to the future sims"; chose rookie rank -> points).

Fit: each rookie's rank in that August's dynasty rookie rankings (ranks_at_auction.rookie_rank; class = first
season he has one) against the league points he scored in years 1-3 (0 if he didn't play), isotonic by rank,
classes 2021-25. The position at each rank is the most common one among rookies ranked within 3 of it.
A future pick becomes a rookie: overall pick = (round - 1) x 10 + slot (reverse standings, league.yaml);
2027 slots from this season's simulation (sim_2026.rookie_slot_mean of the pick's original team), later
drafts the middle (5.5). We assume owners take rookies in ranking order, so overall pick ~ rookie rank.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

from dfo.common import PROCESSED, load_config
from dfo.valuation.expected import season_totals

PARAMS = PROCESSED / "params_rookie_points.csv"
TEAMS = 10


def fit(write: bool = True) -> pd.DataFrame:
    r = pd.read_csv(PROCESSED / "ranks_at_auction.csv")
    rk = r[r.rookie_rank.notna()].sort_values("season").drop_duplicates("player_id")[["player_id", "pos", "season", "rookie_rank"]]
    st = season_totals()
    last = int(st.season.max())
    pts = st.set_index(["season", "player_id"]).points
    gms = st.set_index(["season", "player_id"]).games
    rows = []
    for k in (1, 2, 3):
        x = rk[rk.season + k - 1 <= last].copy()
        x["points"] = [float(pts.get((s + k - 1, p), 0.0)) for s, p in zip(x.season, x.player_id)]
        x["games"] = [float(gms.get((s + k - 1, p), 0.0)) for s, p in zip(x.season, x.player_id)]
        iso = IsotonicRegression(increasing=False, out_of_bounds="clip").fit(np.log(x.rookie_rank), x.points)
        isog = IsotonicRegression(increasing=False, out_of_bounds="clip").fit(np.log(x.rookie_rank), x.games)
        for rank in range(1, 41):
            rows.append(dict(year=k, rank=rank, points=round(float(iso.predict(np.log([rank]))[0]), 1),
                             games=round(float(isog.predict(np.log([rank]))[0]), 1), classes=int(x.season.nunique()),
                             rookies=len(x)))
    out = pd.DataFrame(rows)
    pos = {}
    for rank in range(1, 41):
        near = rk[(rk.rookie_rank >= rank - 3) & (rk.rookie_rank <= rank + 3)]
        pos[rank] = near.pos.mode().iloc[0] if len(near) else "WR"
    out["pos"] = out["rank"].map(pos)
    out["fit_date"] = dt.date.today().isoformat()
    if write:
        out.to_csv(PARAMS, index=False)
    return out


def params() -> pd.DataFrame:
    return pd.read_csv(PARAMS) if PARAMS.exists() else fit()


def _original_owner(label: str, holder: str) -> str:
    if not isinstance(label, str) or "from" not in label:
        return holder
    team = label.split("from", 1)[1].strip(" )")
    for t in load_config("owners").get("team_names", []):
        if t.get("name") == team:
            return t["owner"]
    return holder


def picks() -> pd.DataFrame:
    """Unused picks with their expected overall slot."""
    p = pd.read_csv(PROCESSED / "site_picks.csv")
    p = p[~p.used].copy()
    p["original"] = [_original_owner(l, o) for l, o in zip(p.label, p.owner)]
    slot = {}
    try:
        slot = pd.read_csv(PROCESSED / "sim_2026.csv").set_index("owner").rookie_slot_mean.to_dict()
    except Exception:
        pass
    first = int(p.draft_year.min()) if len(p) else 2027
    p["slot"] = [slot.get(o, 5.5) if d == first else 5.5 for o, d in zip(p.original, p.draft_year)]
    p["overall"] = (p["round"] - 1) * TEAMS + p.slot
    return p


def rookie_players(owner: str, season: int, own: list[tuple[int, int]] | None = None,
                   table: pd.DataFrame | None = None, pk: pd.DataFrame | None = None) -> pd.DataFrame:
    """The rookies an owner's picks become, as players for `season` (pos, points, games, label).
    `own`: (draft_year, round) list to use instead of the site's picks (trades move picks)."""
    t = params() if table is None else table
    pk = picks() if pk is None else pk
    mine = pk[pk.owner == owner]
    if own is not None:
        rows, pool = [], mine.copy()
        for d, r in own:
            m = pool[(pool.draft_year == d) & (pool["round"] == r)]
            if len(m):
                rows.append(m.iloc[0])
                pool = pool.drop(m.index[0])
            else:
                rows.append(pd.Series(dict(draft_year=d, round=r, overall=(r - 1) * TEAMS + 5.5, original=None)))
        mine = pd.DataFrame(rows)
    out = []
    for x in mine.itertuples():
        k = season - int(x.draft_year) + 1
        if k < 1 or k > 3:
            continue
        rank = int(min(40, max(1, round(float(x.overall)))))
        row = t[(t.year == k) & (t["rank"] == rank)]
        if row.empty:
            continue
        row = row.iloc[0]
        out.append(dict(pos=row.pos, points=float(row.points), games=float(row.games) or None,
                        label=f"{int(x.draft_year)} R{int(x.round)} (~#{rank} rookie)"))
    return pd.DataFrame(out, columns=["pos", "points", "games", "label"])


if __name__ == "__main__":
    print(fit().pivot(index="rank", columns="year", values="points").head(30))
