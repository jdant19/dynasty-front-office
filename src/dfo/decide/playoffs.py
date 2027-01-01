"""Playoff prep: who matters for the league playoffs, and what adding them now is worth.

    PYTHONPATH=src python -m dfo.decide.playoffs      # decide_playoffs.md / .csv
    PYTHONPATH=src python -m dfo.decide.playoffs --optimal   # orders vs rivals who all draft optimally (~4 min)

The league playoffs (config/league.yaml): the four playoff teams keep any of their own regular-season
players, then draft every other player in seed order (the regular-season champion first, no snake),
start one lineup with no bench, and score total points through the Super Bowl ($200 / $100).
So a player on Jordan's roster at the end of the regular season is a free keep, and a player on a
rival playoff team's roster is gone. Adding someone now matters when he would otherwise be kept by a
rival, or taken in the draft before Jordan's pick, or when he frees Jordan's draft picks for others.

- Playoff value of a player: his rest-of-season rate x his chance of being available x the playoff
  games his NFL team is expected to play (sim/nfl.py: market ratings, 4,000 seasons).
- Likely seeds: the simulator's most likely top four, in order of chance of finishing 1st.
- Jordan's keep-and-draft plan: keeps, the straight draft by the same rule the simulator uses, his
  starting lineup and its expected points against the other three.
- Adds: for each player not on a likely playoff team (free agents and the six other teams), the change
  in Jordan's title chance and expected playoff payout if he were on Jordan's roster at the end of the
  regular season (keeps and draft re-run, the playoffs simulated). Players on rival playoff teams are
  shown for what they would be worth, but come only by trade.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from dfo.common import PROCESSED, load_config
from dfo.sim import nfl
from dfo.sim import playoffs as P

ME = "Jordan"
N = 3000


def likely_seeds() -> list[str]:
    """The simulator's most likely top four, in order of chance of finishing 1st. If Jordan is not among
    them, he replaces the 4th (the draft is then shown as if he gets in: Jordan 2026-12-31 wants it
    viewable even when he hasn't made the playoffs).
    Ties in the chance of 1st go to the chance of 2nd, then 3rd, then the owner's name (2027-01-01: once
    Jordan clinched 1st every rival's p_first was 0, so seeds 2-4 followed the simulation file's row order,
    which changes from run to run, and the draft put Johnny ahead of Zach, who is likelier to finish 2nd)."""
    s = pd.read_csv(PROCESSED / "sim_2026.csv")
    return seed_order(s)


def seed_order(s: pd.DataFrame) -> list[str]:
    """likely_seeds on a given simulation table (owner, p_top4, p_first and, when present, p_second, p_third)."""
    keys = [c for c in ("p_first", "p_second", "p_third") if c in s.columns]
    top = s.sort_values(["p_top4", *keys, "owner"], ascending=[False] * (1 + len(keys)) + [True])
    four = top.head(4)
    if ME not in set(four.owner):
        four = pd.concat([four.head(3), top[top.owner == ME]])
    return list(four.sort_values([*keys, "owner"], ascending=[False] * len(keys) + [True]).owner)


def exp_games(n: int = 4000) -> dict[str, float]:
    teams, played = nfl.simulate(n, np.random.default_rng(5))
    return dict(zip(teams, played.mean(axis=0))), dict(zip(teams, (played > 0).mean(axis=0)))


def title_odds(seeds: list[str], moves: dict[str, str] | None = None, n: int = N, rule: str | dict | None = None,
               force: dict[str, list[str]] | None = None, replace_frac: float = 0.0) -> pd.DataFrame:
    owners = list(pd.read_csv(PROCESSED / "sim_2026.csv").owner)
    rank = np.tile(np.array([seeds.index(o) + 1 if o in seeds else 10 for o in owners]), (n, 1))
    place = P.simulate(rank, owners, seed=31, moves=moves, rule=rule, force=force, replace_frac=replace_frac)
    return P.summarize(place, owners).set_index("owner").loc[seeds]


def pick_orders(seeds: list[str], players: pd.DataFrame, eg: dict[str, float]) -> pd.DataFrame:
    """Every order of the positions Jordan fills in the draft (best available at each when its turn comes;
    rivals by the default rule), with his lineup's expected points. Ties within a point are a wash."""
    import itertools
    log: list = []
    P.draft(tuple(seeds), players, eg, log=log)
    need = [players.pos.iat[r["row"]] for r in log if r["team"] == ME]
    rows = []
    for perm in sorted(set(itertools.permutations(need))):
        log = []
        lu = P.draft(tuple(seeds), players, eg, log=log, force={ME: ["pos:" + p for p in perm]})
        rows.append(dict(order=" > ".join(perm), lineup_points=round(players.playoff_value.iloc[lu[ME]].sum(), 1),
                         picks=", ".join(players.player.iat[r["row"]] for r in log if r["team"] == ME)))
    return pd.DataFrame(rows).sort_values("lineup_points", ascending=False)


def past_deadline() -> bool:
    """True once the trade deadline week is over (config/league.yaml season.trade_deadline; proj_week.csv)."""
    from dfo.frontdoor.export import trade_deadline_week
    try:
        wk = int(pd.read_csv(PROCESSED / "proj_week.csv").week.iloc[0])
    except Exception:
        return False
    return wk > trade_deadline_week()


def run() -> str:
    seeds = likely_seeds()
    eg, mk = exp_games()
    players = P.player_table().reset_index(drop=True)
    players["exp_playoff_games"] = players.team.map(eg).fillna(0)
    players["p_nfl_playoffs"] = players.team.map(mk).fillna(0)
    players["playoff_value"] = players.rate * players.avail * players.exp_playoff_games
    # the draft pool for the page's draft-day helper: every player with playoff value, and whose he is now
    players[players.playoff_value > 0.05][["player_id", "player", "pos", "team", "owner", "playoff_value"]].round(
        {"playoff_value": 1}).sort_values("playoff_value", ascending=False).to_csv(PROCESSED / "decide_playoffs_pool.csv", index=False)
    lineups = P.draft(tuple(seeds), players, eg)
    picks = []
    default = load_config("settings").get("playoffs", {}).get("draft_rule", "greedy")
    for rule in dict.fromkeys(("greedy", default)):
        log = []
        P.draft(tuple(seeds), players, eg, rule=rule, log=log)
        for r in log:
            p = players.iloc[r["row"]]
            picks.append(dict(rule=rule, round=r["round"], pick=r["pick"], team=r["team"], player=p.player, pos=p.pos,
                              nfl=p.team, from_owner=p.owner or "free agent", playoff_value=round(p.playoff_value, 1),
                              gain=round(r["gain"], 1)))
    pd.DataFrame(picks).to_csv(PROCESSED / "decide_playoffs_draft.csv", index=False)
    pick_orders(seeds, players, eg).to_csv(PROCESSED / "decide_playoffs_orders.csv", index=False)
    base = title_odds(seeds)
    rows_lu = []
    for o in seeds:
        for i in lineups[o]:
            r = players.iloc[i]
            rows_lu.append(dict(team=o, player=r.player, pos=r.pos, nfl=r.team, how="keep" if r.owner == o else "draft",
                                playoff_value=round(r.playoff_value, 1), exp_games=round(r.exp_playoff_games, 2)))
    lu = pd.DataFrame(rows_lu)
    # candidates: the most valuable players not already Jordan's, best few per position
    cand = players[(players.owner != ME) & (players.playoff_value > 0)].sort_values("playoff_value", ascending=False)
    if past_deadline():      # after the trade deadline only free agents can be added (Jordan 2026-12-31)
        cand = cand[cand.owner.fillna("").astype(str).isin(["", "nan"])]
    cand = cand.groupby("pos").head(8)
    adds = []
    for r in cand.itertuples():
        t = title_odds(seeds, moves={r.player_id: ME}, n=N)
        adds.append(dict(player=r.player, pos=r.pos, nfl=r.team, owner=r.owner or "free agent",
                         on_playoff_rival=r.owner in seeds and r.owner != ME,
                         playoff_value=round(r.playoff_value, 1), p_nfl_playoffs=round(r.p_nfl_playoffs, 2),
                         exp_games=round(r.exp_playoff_games, 2),
                         title_change=round(t.p_playoff_champ[ME] - base.p_playoff_champ[ME], 3),
                         payout_change=round(t.exp_playoff_payout[ME] - base.exp_playoff_payout[ME], 1)))
    adds = pd.DataFrame(adds).sort_values("payout_change", ascending=False)
    mine = players[players.owner == ME].sort_values("playoff_value", ascending=False)
    L = [f"# Playoff prep (built {pd.Timestamp.now(tz='UTC').date()})", "",
         f"Likely seeds: {', '.join(f'{k + 1}. {o}' for k, o in enumerate(seeds))} (simulator's most likely top four). "
         "Each keeps his own players, then drafts in seed order; one starting lineup, total points through the Super Bowl.", "",
         "| Team | Title | 2nd | Expected playoff payout | Lineup expected points |", "|---|---|---|---|---|"]
    for o in seeds:
        L.append(f"| {o} | {base.p_playoff_champ[o]:.0%} | {base.p_playoff_second[o]:.0%} | ${base.exp_playoff_payout[o]:.0f} | "
                 f"{lu[lu.team == o].playoff_value.sum():.0f} |")
    L += ["", f"## Your playoff lineup if the seeds hold", "", "| Player | Pos | NFL | Keep or draft | Expected playoff games | Expected points |",
          "|---|---|---|---|---|---|"]
    for r in lu[lu.team == ME].itertuples():
        L.append(f"| {r.player} | {r.pos} | {r.nfl} | {r.how} | {r.exp_games:.1f} | {r.playoff_value:.0f} |")
    L += ["", "Your players by playoff value (whose NFL teams go deep): " + ", ".join(
        f"{r.player} {r.playoff_value:.0f}" for r in mine.head(12).itertuples()) + ".", "",
          "## Who is worth adding before the end of the regular season", "",
          "Change in your title chance and expected playoff payout if he is on your roster at the end of Week 18 "
          + ("(keeps and draft re-run). Past the trade deadline: free agents only." if past_deadline() else
             "(keeps and draft re-run). Rival playoff teams' players come only by trade."), "",
          "| Player | Pos | NFL | Now with | NFL playoff chance | Expected games | Title change | Payout change |",
          "|---|---|---|---|---|---|---|---|"]
    for r in adds[adds.payout_change > 0.5].head(15).itertuples():
        L.append(f"| {r.player} | {r.pos} | {r.nfl} | {r.owner}{' (playoff rival)' if r.on_playoff_rival else ''} | "
                 f"{r.p_nfl_playoffs:.0%} | {r.exp_games:.1f} | {r.title_change:+.1%} | ${r.payout_change:+.0f} |")
    L += ["", "Known limits: the seeds are the most likely four in the most likely order; trades and waivers by other "
          "teams before Week 18 are not modeled; the league's injury replacement (next player on the depth chart) "
          "is not, so injured starters score 0 here."]
    md = "\n".join(L)
    (PROCESSED / "decide_playoffs.md").write_text(md)
    adds.to_csv(PROCESSED / "decide_playoffs_adds.csv", index=False)
    # decide_playoffs_draft.csv: the simulated draft pick by pick under both draft rules
    lu.to_csv(PROCESSED / "decide_playoffs_lineups.csv", index=False)
    return md


def optimal_orders(seeds: list[str] | None = None, rollout_seeds=(7, 99), n_rollout: int = 20000,
                   n_judge: int = 40000) -> pd.DataFrame:
    """Jordan's pick orders against rivals who all draft by rule "optimal" (no assumption about this
    league's habits: each rival tries every useful pick, plays the draft out and takes the one worth the
    most expected payout to itself). Each order is run with two rollout samples (rival picks within a
    dollar swap between them) and judged on a separate, larger sample. Writes decide_playoffs_optimal.csv
    (orders) and decide_playoffs_optimal_draft.csv (every pick and each team's keeps).
    Strat-20261231030606 (Jordan, 2026-12-31): "a pure simulation assuming all teams follow optimal strategy"."""
    seeds = tuple(seeds or likely_seeds())
    eg, _ = exp_games()
    pl = P.player_table().reset_index(drop=True)
    pl["playoff_value"] = pl.rate * pl.avail * pl.team.map(eg).fillna(0)
    judge = P._Payout(pl, n=n_judge, seed=2027)
    pid = lambda name: pl.player_id[pl.player == name].iat[0]
    log0: list = []
    P.draft(seeds, pl, eg, rule="next_available", log=log0)
    first = pl.player.iat[log0[0]["row"]]
    k_best = pl[(pl.pos == "K") & (~pl.owner.isin(seeds))].sort_values("playoff_value").player.iat[-1]
    orders = {f"{first}, QB, WR, K, DEF": [pid(first), "pos:QB", "pos:WR", "pos:K", "pos:DEF"],
              f"{first}, WR, QB, K, DEF": [pid(first), "pos:WR", "pos:QB", "pos:K", "pos:DEF"],
              f"{first}, K, DEF, WR, QB": [pid(first), "pos:K", "pos:DEF", "pos:WR", "pos:QB"],
              f"{first}, WR, K, DEF, QB (QB last)": [pid(first), "pos:WR", "pos:K", "pos:DEF", "pos:QB"],
              f"{k_best} (K) first": [pid(k_best), "pos:RB", "pos:QB", "pos:WR", "pos:DEF"],
              "Jordan by the optimal rule too": None}
    rows, picks = [], []
    for name, f in orders.items():
        for sd in rollout_seeds:
            log: list = []
            lu = P.draft(seeds, pl, eg, rule="optimal", log=log, payout=P._Payout(pl, n=n_rollout, seed=sd),
                         force={ME: list(f)} if f else None)
            pay = judge(lu)
            rows.append(dict(order=name, rollout_seed=sd, jordan_points=round(pl.playoff_value.iloc[lu[ME]].sum(), 1),
                             **{f"payout_{o}": round(pay[o], 1) for o in seeds},
                             jordan_picks=", ".join(pl.player.iat[r["row"]] for r in log if r["team"] == ME)))
            for r in log:
                picks.append(dict(order=name, rollout_seed=sd, round=r["round"], pick=r["pick"], team=r["team"],
                                  player=pl.player.iat[r["row"]], pos=pl.pos.iat[r["row"]], nfl=pl.team.iat[r["row"]], how="draft",
                                  playoff_value=round(pl.playoff_value.iat[r["row"]], 1)))
            for o in seeds:
                for i in lu[o]:
                    if pl.owner.iat[i] == o:
                        picks.append(dict(order=name, rollout_seed=sd, round=0, pick=0, team=o, player=pl.player.iat[i],
                                          pos=pl.pos.iat[i], nfl=pl.team.iat[i], how="keep", playoff_value=round(pl.playoff_value.iat[i], 1)))
    out = pd.DataFrame(rows)
    out.to_csv(PROCESSED / "decide_playoffs_optimal.csv", index=False)
    pd.DataFrame(picks).to_csv(PROCESSED / "decide_playoffs_optimal_draft.csv", index=False)
    depth(pl, pd.DataFrame(picks), out).to_csv(PROCESSED / "decide_playoffs_depth.csv", index=False)
    return out.groupby("order", sort=False)[["jordan_points", f"payout_{ME}"]].mean().round(1)


def backstop() -> dict[str, int]:
    """The deepest each position can go among the playoff lineups: teams x starters, plus every FLEX for the
    positions that can fill it (config/league.yaml). Jordan 2026-12-31: "the flex spot could technically be any
    one of those positions" -> 4 QB/K/DEF, 8 TE, 12 RB, 16 WR (was 4th, RB 8th, WR 12th the same day)."""
    lg = load_config("league")
    st, flex, teams = lg["roster"]["starters"], set(lg["roster"]["flex_eligible"]), int(lg["playoffs"]["teams"])
    return {p: teams * (k + (st.get("FLEX", 0) if p in flex else 0)) for p, k in st.items() if p != "FLEX"}


def open_slots(positions: list[str]) -> dict[str, int]:
    """A team's starting slots still empty after these players (best fit: own position first, then FLEX)."""
    lg = load_config("league")["roster"]
    left, flex = dict(lg["starters"]), set(lg["flex_eligible"])
    for p in positions:
        if left.get(p, 0) > 0:
            left[p] -= 1
        elif p in flex and left.get("FLEX", 0) > 0:
            left["FLEX"] -= 1
    return left


def backstop_after(open_by_team: dict[str, dict[str, int]]) -> dict[str, int]:
    """How many more players at each position can still start: its open slots across the teams, plus every
    open FLEX for RB/WR/TE (Jordan 2026-12-31: "as flex spots fill ... adjust the backstop")."""
    flex = set(load_config("league")["roster"]["flex_eligible"])
    tot = {}
    for left in open_by_team.values():
        for p, k in left.items():
            if p != "FLEX":
                tot[p] = tot.get(p, 0) + k
        for p in flex:
            tot[p] = tot.get(p, 0) + left.get("FLEX", 0)
    return tot


def depth(pl: pd.DataFrame, picks: pd.DataFrame, orders: pd.DataFrame) -> pd.DataFrame:
    """By position, in expected playoff points: the best player in the draft pool; the best still there at
    Jordan's 2nd pick if he does NOT take that position first (from the best-paying priced order whose
    first pick is another position; 2026-12-31: it was read from the draft where he did take it, so the
    RB row showed the 10th RB after he'd taken Walker); the backstop (Nth best of all players, kept or not,
    N from backstop(): 4 QB/K/DEF, 8 TE, 12 RB, 16 WR); and how many of the position start across the four
    playoff lineups in that draft (FLEX makes RB/WR demand deeper than the backstop)."""
    sd = orders.rollout_seed.iloc[0]
    ranked = (orders[orders.order != "Jordan by the optimal rule too"].groupby("order", sort=False)[f"payout_{ME}"]
              .mean().sort_values(ascending=False).index.tolist())
    pos_of = dict(zip(pl.player, pl.pos))

    def draft_of(order):
        p = picks[(picks.order == order) & (picks.rollout_seed == sd)]
        return p, p[p.how == "draft"].sort_values("pick")

    keeper = {}
    rows = []
    bp0 = picks[(picks.order == ranked[0]) & (picks.rollout_seed == sd) & (picks.how == "keep")]
    after = backstop_after({o: open_slots(list(bp0[bp0.team == o].pos)) for o in bp0.team.unique()})
    ceiling = backstop()
    for pos in ceiling:
        # the best order whose first pick is not this position
        order = next((o for o in ranked if pos_of.get(draft_of(o)[1].query("team == @ME").player.iat[0]) != pos), ranked[0])
        p, dr = draft_of(order)
        kept = set(p[p.how == "keep"].player)
        keeper = dict(zip(p[p.how == "keep"].player, p[p.how == "keep"].team))
        mine = dr[dr.team == ME].pick.tolist()
        before = set(dr[dr.pick < mine[1]].player) if len(mine) > 1 else set(dr.player)
        allp = pl[pl.pos == pos].sort_values("playoff_value", ascending=False)
        pool = allp[~allp.player.isin(kept)]
        left = pool[~pool.player.isin(before)]
        # backstop after keeps: the Nth best still in the pool, N = the starts at this position still open
        n = int(after.get(pos, 0))
        b = pool.iloc[n - 1] if 0 < n <= len(pool) else None
        best_order = ranked[0]
        bp, _ = draft_of(best_order)
        rows.append(dict(pos=pos, best=pool.player.iat[0], best_pts=round(pool.playoff_value.iat[0], 1),
                         left_at_2nd=left.player.iat[0], left_pts=round(left.playoff_value.iat[0], 1),
                         left_rank=int((allp.playoff_value > left.playoff_value.iat[0]).sum() + 1),
                         if_first=dr[dr.team == ME].player.iat[0],
                         backstop_n=n, backstop_max=ceiling[pos], backstop=None if b is None else b.player,
                         backstop_pts=None if b is None else round(b.playoff_value, 1),
                         backstop_kept_by=None if b is None else keeper.get(b.player, ""),
                         drop_to_backstop=None if b is None else round(pool.playoff_value.iat[0] - b.playoff_value, 1),
                         drop_by_2nd=round(pool.playoff_value.iat[0] - left.playoff_value.iat[0], 1),
                         starters=int((bp.pos == pos).sum()), order=order))
    return pd.DataFrame(rows).sort_values("drop_by_2nd", ascending=False)


if __name__ == "__main__":
    import warnings
    warnings.filterwarnings("ignore")
    import sys
    print(optimal_orders() if "--optimal" in sys.argv else run())
