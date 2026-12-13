"""Regular season: the remaining schedule played out thousands of times.

    PYTHONPATH=src python -m dfo.sim.season [n_sims]    # writes data/processed/sim_regular.csv

Each simulated week, for every team:
  - who is available: this week from his chance of playing (proj_week.play_prob: injury status, fit in
    projections/injury.py); later weeks, for players with a status or games missed, the fitted chance
    of playing that week (proj_avail.csv, IR minimum included), otherwise the injury chain per player
    (outcomes.absence)
  - the lineup: the best legal lineup by expected points among available players (owners know who
    is out before kickoff), with a waiver pickup at each position always available at the waiver level
  - the score: each starter's draw from history (outcomes.Pools); byes score 0
This week uses the week's projections (games already played count as scored); later weeks use the
calibrated rest-of-season rate. Standings: wins, then points for. Payouts from config/league.yaml.
Assumes every owner sets his best lineup and rosters stay as they are (no waivers or trades);
both are noted limits until owner models (Phase 6).
"""
from __future__ import annotations

import datetime as dt
import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

from dfo.common import PROCESSED, load_config
from dfo.projections.features import implied_totals
from dfo.sim.outcomes import Pools, absence
from dfo.valuation import calibrate

SEASON = 2026
STATUS_OUT = {"Out": 1.0, "IR": 1.0, "Doubtful": 0.75, "Questionable": 0.25, "DNR": 1.0, "Suspended": 1.0}


@dataclass
class Team:
    owner: str
    pos: np.ndarray            # (players,)
    rate: np.ndarray           # (weeks, players) expected points if he plays (0 on bye)
    fixed: np.ndarray          # (players,) points already scored this week, nan if not yet
    start_out: np.ndarray      # (players,) chance he is out now
    phantom: np.ndarray        # (players,) waiver stand-ins
    play: np.ndarray | None = None   # (weeks, players) chance he plays that week where fitted (injury
                                     # status or games missed: projections/injury.py), nan = absence chain


def _waiver_levels() -> dict[str, float]:
    from dfo.valuation.ours import waiver_weekly
    return waiver_weekly()


def rosters_now() -> pd.DataFrame:
    roster = pd.read_csv(PROCESSED / "site_rosters.csv")
    ids = pd.read_csv(PROCESSED / "player_ids.csv", dtype=str)[["site_player_id", "canonical_id"]]
    return roster.merge(ids.rename(columns={"site_player_id": "player_id", "canonical_id": "pid"}),
                        on="player_id", how="left")


def apply_moves(roster: pd.DataFrame, moves: dict[str, str] | None, pos: pd.Series | None = None) -> pd.DataFrame:
    """Rosters with players moved (canonical id -> new owner); a player not yet on a roster is added."""
    if not moves:
        return roster
    r = roster.copy()
    have = set(r.pid.dropna())
    for pid, owner in moves.items():
        if pid in have:
            r.loc[r.pid == pid, "owner"] = owner
        else:
            r = pd.concat([r, pd.DataFrame([dict(owner=owner, pid=pid, pos=(pos.get(pid) if pos is not None else None),
                                                 injury_status="", slot="BN")])], ignore_index=True)
    return r


def load_state(today: dt.date | None = None, moves: dict[str, str] | None = None,
               inputs: dict | None = None) -> tuple[list[Team], pd.DataFrame, list[int], pd.DataFrame]:
    """`moves`: players to move between teams first (a trade). `inputs`: as of an earlier date, any of
    ros (rest-of-season rates), wk (that week's projections), roster (rosters with pid), through_week
    (results after it are treated as unplayed), moves_from_week (a trade that takes effect after the current
    week: the moved players score for their old team this week and for the new team from that week on;
    Jordan 2026-12-13, scoring a deadline deal as if Week 14 were over)."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    inputs = inputs or {}
    lg = load_config("league")
    res = pd.read_csv(PROCESSED / "results_2026.csv")
    if "through_week" in inputs:
        res.loc[res.week > inputs["through_week"], ["score_a", "score_b"]] = np.nan
    done = res[res.score_a.notna()]
    weeks = sorted(res[res.score_a.isna()].week.unique())
    ros = inputs.get("ros")
    ros = pd.read_csv(PROCESSED / "proj_ros.csv") if ros is None else ros.copy()
    ros["rate"] = calibrate.shrink(ros.ros_ppg, ros.pos, "ros").clip(lower=0)
    wk = inputs.get("wk")
    wk = pd.read_csv(PROCESSED / "proj_week.csv") if wk is None else wk
    cur_week = int(wk.week.iloc[0])
    roster = inputs.get("roster")
    roster = rosters_now() if roster is None else roster
    delay = int(inputs.get("moves_from_week") or 0)
    stay = roster[roster.pid.isin(list(moves or {}))].copy() if moves and delay > cur_week else None
    roster = apply_moves(roster, moves, ros.drop_duplicates("player_id").set_index("player_id").pos)
    roster["_until"] = 0                    # 0: no limit; >0: scores only in weeks before it (old team)
    roster["_from"] = 0                     # >0: scores only from this week on (new team)
    if stay is not None:
        roster.loc[roster.pid.isin(list(moves)), "_from"] = delay
        stay["_until"], stay["_from"] = delay, 0
        roster = pd.concat([roster, stay], ignore_index=True)
    for c, v in (("injury_status", ""), ("slot", "BN"), ("nfl_team", None)):
        if c not in roster:
            roster[c] = v
    sched = implied_totals([SEASON])
    plays = {w: set(sched[sched.week == w].team) for w in weeks}
    played = sched[(sched.week == cur_week) & (pd.to_datetime(sched.gameday).dt.date < today)]
    pts = pd.read_csv(PROCESSED / f"points_{SEASON}.csv")
    pts = pts[(pts.season_type == "REG") & (pts.week == cur_week)].set_index("player_id").points
    rate = ros.set_index("player_id")
    wk1 = wk.drop_duplicates("player_id").set_index("player_id")
    # this week: the projection if he plays; whether he plays is drawn from his chance of playing
    proj_now = wk1.proj_if_plays.fillna(wk1.proj) if "proj_if_plays" in wk1 else wk1.proj
    play_now = wk1.play_prob if "play_prob" in wk1 else None
    from dfo.projections.injury import weekly_play
    team_of = rate.team
    slots = lg["roster"]["starters"]
    waiver = _waiver_levels()
    teams = []
    for owner, g in roster.groupby("owner"):
        g = g[g.pid.notna()].drop_duplicates("pid")
        pids = list(g.pid)
        pos = [rate.pos.get(p, q) for p, q in zip(pids, g.pos)]
        R = np.zeros((len(weeks), len(pids)))
        for j, p in enumerate(pids):
            nfl = team_of.get(p, g.nfl_team.iloc[j])
            for i, w in enumerate(weeks):
                if nfl not in plays[w]:
                    continue
                if (g._until.iloc[j] and w >= g._until.iloc[j]) or (g._from.iloc[j] and w < g._from.iloc[j]):
                    continue
                R[i, j] = proj_now.get(p, rate.rate.get(p, 0.0)) if w == cur_week else rate.rate.get(p, 0.0)
        fixed = np.array([pts.get(p, np.nan) if team_of.get(p) in set(played.team) and not g._from.iloc[j] else np.nan
                          for j, p in enumerate(pids)])
        start = np.array([STATUS_OUT.get(str(s), 0.0) for s in g.injury_status.fillna("")])
        if play_now is not None:
            pn = np.array([play_now.get(p, np.nan) for p in pids], dtype=float)
            start = np.where(np.isnan(pn), start, 1 - pn)
        start = np.where(g.slot.eq("IR").to_numpy(), 1.0, start)
        P = weekly_play(pids, weeks, pd.Series(np.nan, index=pids)).to_numpy(float).T if weeks else np.zeros((0, len(pids)))
        # waiver stand-ins: one per starting slot at each position (+1 RB/WR for the flex)
        ph_pos = [p for p, n in slots.items() if p != "FLEX" for _ in range(n + (1 if p in ("RB", "WR") else 0))]
        PH = np.tile([waiver.get(p, 0.0) for p in ph_pos], (len(weeks), 1))
        teams.append(Team(owner=owner, pos=np.array(pos + ph_pos),
                          rate=np.concatenate([R, PH], axis=1),
                          fixed=np.concatenate([fixed, np.full(len(ph_pos), np.nan)]),
                          start_out=np.concatenate([start, np.zeros(len(ph_pos))]),
                          phantom=np.array([False] * len(pids) + [True] * len(ph_pos)),
                          play=np.concatenate([P, np.full((len(weeks), len(ph_pos)), np.nan)], axis=1)))
    return teams, res, weeks, done


def _lineup(E: np.ndarray, avail: np.ndarray, pos: np.ndarray) -> np.ndarray:
    """Chosen starters (sims, players): best legal lineup by expected points among the available."""
    lg = load_config("league")["roster"]
    slots, flex_pos = lg["starters"], lg["flex_eligible"]
    chosen = np.zeros_like(avail)
    for p, k in slots.items():
        if p == "FLEX":
            continue
        idx = np.where(pos == p)[0]
        if not len(idx):
            continue
        order = idx[np.argsort(-E[idx], kind="stable")]
        A = avail[:, order]
        chosen[:, order] = A & (np.cumsum(A, axis=1) <= k)
    idx = np.where(np.isin(pos, flex_pos))[0]
    order = idx[np.argsort(-E[idx], kind="stable")]
    A = avail[:, order] & ~chosen[:, order]
    chosen[:, order] |= A & (np.cumsum(A, axis=1) <= slots.get("FLEX", 0))
    return chosen


def simulate(n: int = 10000, seed: int = 7, boost: dict[str, float] | None = None,
             state=None, return_detail: bool = False):
    """`boost`: extra points per remaining week for a team (the dial's probe)."""
    teams, res, weeks, done = state or load_state()
    boost = boost or {}
    rng = np.random.default_rng(seed)
    pools = Pools()
    ab = absence()
    owners = [t.owner for t in teams]
    oi = {o: i for i, o in enumerate(owners)}
    wins = np.zeros((n, len(owners)))
    pf = np.zeros((n, len(owners)))
    for _, r in done.iterrows():
        a, b = oi[r.team_a], oi[r.team_b]
        pf[:, a] += r.score_a
        pf[:, b] += r.score_b
        if r.score_a > r.score_b:
            wins[:, a] += 1
        elif r.score_b > r.score_a:
            wins[:, b] += 1
        else:
            wins[:, [a, b]] += 0.5
    out_state = {t.owner: rng.random((n, len(t.pos))) < t.start_out for t in teams}
    weekly = np.zeros((len(weeks), n, len(owners)))
    for i, w in enumerate(weeks):
        late = w >= 17
        for t in teams:
            if i > 0:                                   # injury chain moves a week
                po = np.array([ab.get(p, (0.0, 0.0))[0] for p in t.pos])
                oo = np.array([ab.get(p, (0.0, 0.0))[1] for p in t.pos])
                prev = out_state[t.owner]
                u = rng.random(prev.shape)
                out_state[t.owner] = np.where(prev, u < oo, u < po) & ~t.phantom
                if t.play is not None:          # fitted weekly chance (IR minimum, return curve) wins
                    pw = t.play[i]
                    fit = ~np.isnan(pw)
                    if fit.any():
                        out_state[t.owner][:, fit] = rng.random((n, int(fit.sum()))) >= pw[fit]
            E = t.rate[i]
            fixed_now = (i == 0) & ~np.isnan(t.fixed)
            avail = ~out_state[t.owner] | fixed_now
            if i == 0:
                avail = avail | fixed_now
            chosen = _lineup(np.where(fixed_now, np.nan_to_num(t.fixed), E), avail, t.pos)
            score = np.zeros(n)
            for p in np.unique(t.pos):
                cols = np.where((t.pos == p))[0]
                cols = cols[chosen[:, cols].any(axis=0)]
                if not len(cols):
                    continue
                proj = np.broadcast_to(E[cols], (n, len(cols)))
                draws = pools.draw(p, np.ascontiguousarray(proj), late, played_only=(i > 0), rng=rng)
                draws = np.where(E[cols] > 0, draws, 0.0)
                if i == 0:
                    f = t.fixed[cols]
                    draws = np.where(np.isnan(f), draws, f)
                score += (draws * chosen[:, cols]).sum(axis=1)
            weekly[i, :, oi[t.owner]] = score + boost.get(t.owner, 0.0)
        for _, r in res[(res.week == w)].iterrows():
            a, b = oi[r.team_a], oi[r.team_b]
            sa, sb = weekly[i, :, a], weekly[i, :, b]
            pf[:, a] += sa
            pf[:, b] += sb
            wins[:, a] += (sa > sb) + 0.5 * (sa == sb)
            wins[:, b] += (sb > sa) + 0.5 * (sa == sb)
    key = wins * 1e5 + pf + rng.random(pf.shape) * 1e-6
    rank = (-key).argsort(axis=1).argsort(axis=1) + 1          # 1 = first place
    out = dict(owners=owners, rank=rank, wins=wins, pf=pf)
    if return_detail:
        out["weekly"] = weekly
    return out


def summarize(sim: dict) -> pd.DataFrame:
    pay = load_config("league")["payouts"]["regular_season"]
    rows = []
    for j, o in enumerate(sim["owners"]):
        r = sim["rank"][:, j]
        rows.append(dict(owner=o, mean_wins=sim["wins"][:, j].mean(), mean_points=sim["pf"][:, j].mean(),
                         p_first=(r == 1).mean(), p_second=(r == 2).mean(), p_third=(r == 3).mean(),
                         p_top4=(r <= 4).mean(),
                         exp_regular_payout=sum(pay.get(k, 0) * (r == k).mean() for k in (1, 2, 3)),
                         rookie_slot_mean=(11 - r).mean()))
    return pd.DataFrame(rows).sort_values("exp_regular_payout", ascending=False).round(3)


if __name__ == "__main__":
    import time
    import warnings
    warnings.filterwarnings("ignore")
    t0 = time.time()
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    s = summarize(simulate(n))
    s.to_csv(PROCESSED / "sim_regular.csv", index=False)
    print(s.to_string(index=False))
    print(f"{n} sims in {time.time() - t0:.0f}s")
