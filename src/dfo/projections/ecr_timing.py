"""Back-test: do later FantasyPros weekly ranks beat earlier ones, and should they count for more than the
model when news breaks late? (Jordan 2026-12-13, after Gibbs was ruled out and Vaki moved up.)

DynastyProcess commits FantasyPros' weekly ranks about twice a day, so its git history holds several versions
of each week's ranks. For every week of 2025 and 2026 three versions are compared on the same player-weeks
(Sunday games only, so every version was made before the game):
  early  the last version before Thursday (Wednesday's ranks)
  sat    the last version before Sunday (what the projections use today, ecr_history.py)
  sun    the last version on Sunday before 11:00 Central (Sunday morning, after Friday's injury reports
         and Saturday's moves; still before the 90-minute inactive lists)
Outcome: half-PPR points from nflverse (0 for a ranked player who did not play).

Measures, by version: rank order (Spearman, ranks vs points, within position-week, starters' range only),
and FantasyPros' own points projection (r2p_pts, "fp_proj") error. Then the "news" player-weeks, whose
position rank moved 12 or more places between Wednesday and Sunday morning (a role or status change): how
the model's weekly blend (proj_weekly_backtest.csv, 2025, built on the Saturday ranks) did there, and the
best mix of the blend with Sunday's FantasyPros projection, fit on news and on other rows separately.

    PYTHONPATH=src python -m dfo.projections.ecr_timing
Writes data/processed/val_ecr_timing.csv (per version and subset) and val_ecr_timing.md.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from dfo.common import PROCESSED
from dfo.projections.ecr import _week_calendar
from dfo.projections.ecr_history import _raw_version, _to_players, commits

STARTERS = {"QB": 24, "RB": 48, "WR": 60, "TE": 24, "K": 20, "DEF": 20}
NEWS = 12           # position-rank move from Wednesday to Sunday morning that counts as news


def versions(since: str = "2025-08-01") -> pd.DataFrame:
    c = commits(since).sort_values("when")
    cal = _week_calendar()
    cal = cal[cal.season >= int(since[:4])]
    out = []
    for _, wk in cal.iterrows():
        sunday = wk.first_game.normalize() + pd.Timedelta(days=(6 - wk.first_game.weekday()) % 7)
        cuts = {"early": (None, sunday - pd.Timedelta(days=3)), "sat": (None, sunday),
                "sun": (sunday, sunday + pd.Timedelta(hours=11))}
        for name, (lo, hi) in cuts.items():
            cand = c[(c.when < hi) & ((c.when >= lo) if lo is not None else (c.when >= hi - pd.Timedelta(days=4)))]
            if not len(cand):
                continue
            v = _to_players(_raw_version(cand.iloc[-1].sha, int(wk.season), int(wk.week)))
            v["version"], v["made"], v["sunday"] = name, cand.iloc[-1].when, sunday
            out.append(v)
    return pd.concat(out, ignore_index=True)


def _outcomes(v: pd.DataFrame) -> pd.DataFrame:
    from dfo.sources.fetch import nflverse
    g = pd.read_csv(nflverse("schedules", "games.csv"), low_memory=False)
    g = g[g.game_type == "REG"]
    g["gameday"] = pd.to_datetime(g.gameday)
    teams = pd.concat([g[["season", "week", "home_team", "gameday"]].rename(columns={"home_team": "team"}),
                       g[["season", "week", "away_team", "gameday"]].rename(columns={"away_team": "team"})])
    pts = pd.concat([pd.read_csv(PROCESSED / f"points_{s}.csv") for s in sorted(v.season.unique())])
    pts = pts[pts.season_type == "REG"]
    v = v.copy()
    # his team that week where he scored, else his nearest team in the data (a ranked player who sat)
    wk_team = pts.drop_duplicates(["season", "week", "player_id"]).set_index(["season", "week", "player_id"]).team
    v["team"] = wk_team.reindex(pd.MultiIndex.from_frame(v[["season", "week", "player_id"]])).to_numpy()
    last = pts.sort_values(["season", "week"]).groupby(["season", "player_id"]).team.last()
    miss = v.team.isna()
    v.loc[miss, "team"] = last.reindex(pd.MultiIndex.from_frame(v.loc[miss, ["season", "player_id"]])).to_numpy()
    dfn = v.pos == "DEF"
    v.loc[dfn, "team"] = v.loc[dfn, "player_id"].str.replace("DEF-", "", regex=False)
    v = v.merge(teams, on=["season", "week", "team"], how="left")
    p = pts.groupby(["season", "week", "player_id"]).points.sum()
    v["points"] = p.reindex(pd.MultiIndex.from_frame(v[["season", "week", "player_id"]])).fillna(0.0).to_numpy()
    done = pts.groupby("season").week.max()          # weeks with results in the points files
    v = v[(v.week <= v.season.map(done)) & (v.sunday < pd.Timestamp.now().normalize())]   # finished Sundays
    return v[v.gameday.notna() & (v.gameday == v.sunday)]       # Sunday games only


def _spearman(d: pd.DataFrame) -> float:
    r = []
    for _, g in d.groupby(["season", "week", "pos"]):
        if len(g) >= 8:
            r.append(g.ecr.astype(float).rank().corr(g.points.astype(float).rank()) * -1)
    return float(np.nanmean(r)) if r else np.nan


def run() -> tuple[pd.DataFrame, str]:
    v = _outcomes(versions())
    v["pos_rank"] = v.groupby(["season", "week", "pos", "version"]).ecr.rank()
    wide = v.pivot_table(index=["season", "week", "pos", "player_id"], columns="version",
                         values=["ecr", "pos_rank", "fp_proj", "points"], aggfunc="first")
    wide.columns = [f"{a}_{b}" for a, b in wide.columns]
    wide = wide.reset_index()
    wide["points"] = wide[[c for c in wide if c.startswith("points_")]].max(axis=1)
    have = wide.dropna(subset=["pos_rank_early", "pos_rank_sat", "pos_rank_sun"])
    have = have[have.pos_rank_sat <= have.pos.map(STARTERS) * 1.5]
    have["move"] = have.pos_rank_early - have.pos_rank_sun                # + = moved up by Sunday morning
    have["news"] = have.move.abs() >= NEWS
    rows = []
    for subset, d in (("all", have), ("news", have[have.news]), ("no news", have[~have.news])):
        for ver in ("early", "sat", "sun"):
            dd = d[["season", "week", "pos", f"ecr_{ver}", "points"]].rename(columns={f"ecr_{ver}": "ecr"})
            e = (d[f"fp_proj_{ver}"] - d.points).abs()
            rows.append(dict(subset=subset, version=ver, player_weeks=len(d), weeks=d.groupby(["season", "week"]).ngroups,
                             spearman=round(_spearman(dd), 3), fp_proj_mae=round(float(e.mean()), 2),
                             fp_proj_rows=int(e.notna().sum())))
    res = pd.DataFrame(rows)
    # the model's blend (2025 back-test, built on the Saturday ranks) against Sunday's FantasyPros projection
    bt = pd.read_csv(PROCESSED / "proj_weekly_backtest.csv", usecols=["season", "week", "player_id", "blend"])
    m = have.merge(bt, on=["season", "week", "player_id"], how="inner").dropna(subset=["fp_proj_sun", "blend"])
    mix = []
    for subset, d in (("news", m[m.news]), ("no news", m[~m.news]), ("moved up 12+", m[m.move >= NEWS]),
                      ("moved down 12+", m[m.move <= -NEWS])):
        if len(d) < 20:
            continue
        x = (d.fp_proj_sun - d.blend).to_numpy()
        y = (d.points - d.blend).to_numpy()
        w = float(np.clip((x @ y) / (x @ x), 0, 1)) if (x @ x) > 0 else 0.0
        mix.append(dict(subset=subset, player_weeks=len(d), model_mae=round(float((d.blend - d.points).abs().mean()), 2),
                        fp_sun_mae=round(float((d.fp_proj_sun - d.points).abs().mean()), 2),
                        model_bias=round(float((d.points - d.blend).mean()), 2),
                        best_weight_on_fp_sun=round(w, 2),
                        mixed_mae=round(float(((1 - w) * d.blend + w * d.fp_proj_sun - d.points).abs().mean()), 2)))
    mix = pd.DataFrame(mix)
    out = pd.concat([res.assign(table="versions"), mix.assign(table="model vs Sunday ranks (2025)")], ignore_index=True)
    out.to_csv(PROCESSED / "val_ecr_timing.csv", index=False)
    made = v.groupby("version").made.agg(["min", "max"])
    md = ["# FantasyPros rank timing back-test", "",
          f"Player-weeks: Sunday games, 2025-2026, ranked in all three versions, within 1.5x starters' range. "
          f"News = position rank moved {NEWS}+ places from Wednesday to Sunday morning.", "",
          res.to_markdown(index=False), "", "Model blend (2025 back-test) vs Sunday-morning FantasyPros projection:", "",
          mix.to_markdown(index=False) if len(mix) else "(no 2025 rows with Sunday versions)", "",
          "Version times (Central): " + "; ".join(f"{k} {r['min']:%Y-%m-%d} to {r['max']:%Y-%m-%d}" for k, r in made.iterrows())]
    (PROCESSED / "val_ecr_timing.md").write_text("\n".join(md) + "\n")
    return out, "\n".join(md)


if __name__ == "__main__":
    print(run()[1])
