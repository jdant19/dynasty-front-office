"""Whether the analysts expect a player to play, read from FantasyPros' weekly rank against his usual rank
(Jordan 2026-12-15: "we can also use the rankings to determine if analysts think the player will play").

The signal: this week's FantasyPros position rank divided by his usual one (the median of his last four
ranks in weeks he played). A hurt player the experts expect to sit falls far down or out of the ranks.

Two uses, each fit on history and checked out of sample (val_rank_play.md):
  pending       a player who missed last game while Out/Doubtful, before his team's first injury report of
                the week (injury.live_status): the rank alone, from the early-week version of the ranks
                (2025-2026 DynastyProcess history), replaces the flat after-a-miss rate.
  questionable  a Questionable player once the reports are out: the injury model's chance (status,
                practice, projection) plus the rank, on the Saturday version (2021-2025).
Coefficients in params_rank_play.csv. Players with no usual rank (no ranked played weeks) keep the old rule.

    PYTHONPATH=src python -m dfo.projections.rank_play      # refit and write the check
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

from dfo.common import PROCESSED

PARAMS = PROCESSED / "params_rank_play.csv"
RELEVANT = {"QB": 24, "RB": 40, "WR": 50, "TE": 20}     # usual rank within this: a player whose status matters
TERMS = {"pending": ["lr", "unr"], "questionable": ["lm", "lr", "unr"]}


def _usual(df: pd.DataFrame) -> pd.Series:
    """Median position rank in his last four played weeks before each row (df sorted by player and time)."""
    out = pd.Series(np.nan, index=df.index)
    for _, g in df.groupby("player_id", sort=False):
        seen: list[float] = []
        for i, pr, played in zip(g.index, g.pr.to_numpy(), g.played.to_numpy()):
            out[i] = np.median(seen[-4:]) if seen else np.nan
            if played == 1 and not np.isnan(pr):
                seen.append(pr)
    return out


def features(df: pd.DataFrame, rank_now: str = "rank_now") -> pd.DataFrame:
    """lr: log of this week's rank over his usual (unranked = 99x); unr: not ranked this week."""
    df = df.copy()
    ratio = (df[rank_now] / df.usual).fillna(99.0).clip(0.2, 99.0)
    df["lr"], df["unr"] = np.log(ratio), df[rank_now].isna().astype(int)
    return df


def questionable_sample() -> pd.DataFrame:
    from dfo.projections import injury
    h = injury.history().sort_values(["player_id", "season", "week"]).reset_index(drop=True)
    h = h[h.pos.isin(list(RELEVANT))].copy()
    h["pr"] = h.groupby(["season", "week", "pos"]).ecr.rank()
    h["usual"] = _usual(h)
    q = h[(h.status == "Questionable") & h.usual.notna() & (h.usual <= h.pos.map(RELEVANT))].copy()
    q["p_model"] = injury.play_prob(q.status, q.pos, q.blend.fillna(5.0), q.practice)
    q["lm"] = np.log(q.p_model.clip(0.01, 0.99) / (1 - q.p_model.clip(0.01, 0.99)))
    return features(q.rename(columns={"pr": "rank_now"}))


def pending_sample() -> pd.DataFrame:
    from dfo.projections import ecr_timing, injury
    seasons = [2025, 2026]
    v = ecr_timing.versions("2025-08-01")
    v["pr"] = v.groupby(["season", "week", "pos", "version"]).ecr.rank()
    base = injury.team_games(seasons).drop(columns="team")
    rep = pd.concat([injury.reports(s) for s in seasons])
    res = pd.concat([injury.reserve(s) for s in seasons])
    x = injury._streaks(injury._status(rep, res, base)).sort_values(["player_id", "season", "week"])
    x = x[x.pos.isin(list(RELEVANT))].reset_index(drop=True)
    sat = v[v.version == "sat"][["season", "week", "player_id", "pr"]]
    x = x.merge(sat, on=["season", "week", "player_id"], how="left")
    x["usual"] = _usual(x)
    x["prev"] = x.groupby(["player_id", "season"]).status.shift()
    early = v[v.version == "early"][["season", "week", "player_id", "pr"]].rename(columns={"pr": "rank_now"})
    x = x.merge(early, on=["season", "week", "player_id"], how="left")
    done = injury.team_games(seasons).groupby("season").week.max()
    p = x[x.prev.isin(["Out", "Doubtful"]) & ~x.status.isin(["IR", "Reserve"]) & (x.missed_before >= 1)
          & x.usual.notna() & (x.usual <= x.pos.map(RELEVANT)) & (x.week < x.season.map(done))].copy()
    return features(p)


def _fit(d: pd.DataFrame, cols: list[str]) -> LogisticRegression:
    return LogisticRegression(C=100.0, max_iter=1000).fit(d[cols], d.played)


def fit() -> tuple[pd.DataFrame, str]:
    rows, checks = [], []
    for kind, sample, split in (("pending", pending_sample(), 2025), ("questionable", questionable_sample(), 2024)):
        cols = TERMS[kind]
        tr, te = sample[sample.season <= split], sample[sample.season > split]
        m = _fit(tr, cols)
        p_new = m.predict_proba(te[cols])[:, 1]
        old = (np.full(len(te), float(tr.played.mean())) if kind == "pending" else te.p_model.clip(0.01, 0.99).to_numpy())
        for name, p in (("before (flat after-a-miss rate)" if kind == "pending" else "before (injury model)", old),
                        ("with the rank", p_new)):
            checks.append(dict(use=kind, model=name, fit_on=f"<= {split}", tested_on=f"> {split}", n_test=len(te),
                               log_loss=round(log_loss(te.played, np.clip(p, .01, .99)), 3),
                               brier=round(brier_score_loss(te.played, p), 3),
                               auc=round(roc_auc_score(te.played, p), 3) if te.played.nunique() > 1 else np.nan))
        full = _fit(sample, cols)                        # the live coefficients: every season
        for t, c in zip(["const"] + cols, [full.intercept_[0], *full.coef_[0]]):
            rows.append(dict(use=kind, term=t, coef=round(float(c), 4), n=len(sample),
                             seasons=f"{sample.season.min()}-{sample.season.max()}",
                             fit_date=dt.date.today().isoformat()))
    params = pd.DataFrame(rows)
    params.to_csv(PARAMS, index=False)
    chk = pd.DataFrame(checks)
    chk.to_csv(PROCESSED / "val_rank_play.csv", index=False)
    md = "\n".join(["# Rank signal for playing (rank_play.py)", "",
                    "Lower log loss and Brier are better; AUC is how well it orders who plays.", "",
                    chk.to_markdown(index=False), "", params.to_markdown(index=False)]) + "\n"
    (PROCESSED / "val_rank_play.md").write_text(md)
    return chk, md


def _params() -> dict:
    if not PARAMS.exists():
        return {}
    p = pd.read_csv(PARAMS)
    return {k: g.set_index("term").coef for k, g in p.groupby("use")}


def chance(kind: str, lr, unr, p_model=None) -> np.ndarray:
    c = _params().get(kind)
    lr, unr = np.asarray(lr, float), np.asarray(unr, float)
    if c is None:
        return np.full(len(lr), np.nan)
    z = c["const"] + c["lr"] * lr + c["unr"] * unr
    if kind == "questionable":
        pm = np.clip(np.asarray(p_model, float), 0.01, 0.99)
        z = z + c["lm"] * np.log(pm / (1 - pm))
    return 1 / (1 + np.exp(-z))


def live_ratio(season: int, week: int, player_ids) -> pd.DataFrame:
    """This week's rank (the version the projections use) against each player's usual rank, from
    ecr_weekly_recent.csv and the box scores; usual is NaN where he has no ranked played weeks."""
    e = pd.read_csv(PROCESSED / "ecr_weekly_recent.csv")
    e = e[e.pos.isin(list(RELEVANT))].copy()
    e["pr"] = e.groupby(["season", "week", "pos"]).ecr.rank()
    pts = pd.concat([pd.read_csv(PROCESSED / f"points_{s}.csv") for s in sorted(e.season.unique())
                     if (PROCESSED / f"points_{s}.csv").exists()])
    played = set(zip(pts.season, pts.week, pts.player_id))
    e["played"] = [int((s, w, p) in played) for s, w, p in zip(e.season, e.week, e.player_id)]
    t = e.season * 100 + e.week
    past = e[(t < season * 100 + week) & (e.played == 1)].sort_values(["season", "week"])
    usual = past.groupby("player_id").pr.apply(lambda s: float(np.median(s.tail(4).to_numpy())))
    now = e[(e.season == season) & (e.week == week)].drop_duplicates("player_id").set_index("player_id").pr
    ids = pd.Index(player_ids)
    df = pd.DataFrame({"player_id": ids, "rank_now": now.reindex(ids).to_numpy(), "usual": usual.reindex(ids).to_numpy()})
    return features(df)


if __name__ == "__main__":
    print(fit()[1])
