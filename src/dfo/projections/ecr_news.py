"""Late news in the expert ranks (Jordan 2026-12-13, Gibbs out and Vaki up; back-test projections/ecr_timing.py).

When a player's FantasyPros position rank has risen PARAMS.threshold or more places since Wednesday's version,
something changed (a starter hurt, a role won), and the stats model under-projects him: in 2025-2026 such risers
scored 1.8 points a game more than the model's blend, and the least-squares weight on FantasyPros' latest
projection was about 1.0 (80% range 0.84-1.28, 254 player-weeks at 8+ places). His weekly projection becomes
(1 - weight) x model + weight x FantasyPros' projection. Fallers are left to the injury model: most fall on a
status the injury model already prices (projections/injury.py), and 22 rows are too few to fit.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from dfo.common import PROCESSED

PARAMS = PROCESSED / "params_ecr_news.csv"
DEFAULT = dict(threshold=8, weight=0.9)


def params() -> dict:
    if PARAMS.exists():
        p = pd.read_csv(PARAMS).set_index("term").value
        return dict(threshold=float(p["threshold"]), weight=float(p["weight"]))
    return dict(DEFAULT)


def write_params() -> None:
    pd.DataFrame(dict(
        term=["threshold", "weight"], value=[DEFAULT["threshold"], DEFAULT["weight"]],
        evidence=["position-rank rise from Wednesday's to the latest FantasyPros version",
                  "fit 1.06 (80% 0.84-1.28), 254 risers 8+ places, 2025-2026; 0.9 chosen (Jordan 2026-12-13)"],
        fit_on=["val_ecr_timing.csv"] * 2, fit_date=[dt.date.today().isoformat()] * 2)).to_csv(PARAMS, index=False)


def wednesday_ranks(season: int, week: int) -> pd.DataFrame:
    """Wednesday's version of this week's ranks (the last committed before Thursday), position ranks."""
    from dfo.projections.ecr import _week_calendar
    from dfo.projections.ecr_history import _raw_version, _to_players, commits
    cal = _week_calendar()
    wk = cal[(cal.season == season) & (cal.week == week)]
    if not len(wk):
        return pd.DataFrame(columns=["player_id", "rank_wed"])
    first = wk.first_game.iloc[0]
    sunday = first.normalize() + pd.Timedelta(days=(6 - first.weekday()) % 7)
    cut = sunday - pd.Timedelta(days=3)
    c = commits(f"{season}-08-01")
    c = c[(c.when < cut) & (c.when >= cut - pd.Timedelta(days=4))].sort_values("when")
    if not len(c):
        return pd.DataFrame(columns=["player_id", "rank_wed"])
    v = _to_players(_raw_version(c.iloc[-1].sha, season, week))
    v["rank_wed"] = v.groupby("pos").ecr.rank()
    return v[["player_id", "rank_wed"]].drop_duplicates("player_id")


def apply(wk: pd.DataFrame, now: pd.DataFrame, wed: pd.DataFrame, p: dict | None = None) -> pd.DataFrame:
    """wk: the week's projections (player_id, pos, proj, low, high, bye). now: the latest version's ranks
    (player_id, pos, ecr, fp_proj). wed: Wednesday's position ranks (player_id, rank_wed).
    Adds rank_move (places risen since Wednesday) and news_weight, and moves risers' projections."""
    p = p or params()
    wk = wk.copy()
    wk["rank_move"], wk["news_weight"] = np.nan, 0.0
    if not len(now) or not len(wed):
        return wk
    now = now.dropna(subset=["ecr"]).drop_duplicates("player_id").copy()
    now["rank_now"] = now.groupby("pos").ecr.rank()
    m = now.merge(wed, on="player_id", how="inner").set_index("player_id")
    move = wk.player_id.map(m.rank_wed - m.rank_now)
    fp = wk.player_id.map(m.fp_proj)
    wk["rank_move"] = move
    hit = (move >= p["threshold"]) & fp.notna() & ~wk.get("bye", pd.Series(False, index=wk.index)).astype(bool)
    if hit.any():
        w = p["weight"]
        old = wk.loc[hit, "proj"].astype(float)
        new = (1 - w) * old + w * fp[hit]
        scale = new / old.clip(lower=0.5)
        for c in ("low", "high"):
            if c in wk:
                wk.loc[hit, c] = wk.loc[hit, c] * scale
        # a near-zero projection has a near-zero range, which scaling can't widen (Brandon Allen, 0 -> 0.2,
        # range 0-0, 2026-12-20): keep the new projection inside its range
        if "low" in wk:
            wk.loc[hit, "low"] = np.minimum(wk.loc[hit, "low"], new)
        if "high" in wk:
            wk.loc[hit, "high"] = np.maximum(wk.loc[hit, "high"], new)
        wk.loc[hit, "proj"] = new
        wk.loc[hit, "news_weight"] = w
    return wk


if __name__ == "__main__":
    write_params()
    print(pd.read_csv(PARAMS).to_string(index=False))
