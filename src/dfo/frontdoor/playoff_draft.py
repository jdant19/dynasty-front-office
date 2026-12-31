"""The Playoffs tab: the league-playoff draft, once Jordan has (statistically) clinched a playoff spot.

    PYTHONPATH=src python -m dfo.frontdoor.playoff_draft      # data/frontdoor/playoff_draft.json

Jordan (2026-12-31) asked for the playoff draft on his front door page, opening once he has clinched and
not run otherwise, with what the strategy conversation strat-20261231030606 covered: the pick to make, his
pick orders priced against rivals who all draft optimally, each team's keeps, the simulated draft board and
final lineups, how fast each position thins out (best available, what is left at his 2nd pick, the
backstop: 4th QB/K/DEF, 8th TE, 12th RB, 16th WR, every FLEX counted), and who is worth adding before Week 18.

Gate: sim_2026.csv p_top4 for Jordan >= settings playoffs.clinch_p_top4 (0.995) sets open: true (the tab
button shows). Below it the content is still built from the last run, marked open: false, so the tab can be
reached from the Season tab (Jordan 2026-12-31); dfo.run daily skips the optimal draft, and the Playoffs tab's
Re-run (engine job "playoffs") runs it on demand.
Inputs: decide_playoffs_optimal.csv / _optimal_draft.csv / _depth.csv (python -m dfo.decide.playoffs
--optimal), decide_playoffs_draft.csv / _lineups.csv / _orders.csv / _adds.csv (dfo.decide.playoffs),
sim_2026.csv (dfo.sim.dial). Money in whole dollars.
"""
from __future__ import annotations

import datetime as dt
import json
import os

import pandas as pd

from dfo.common import PROCESSED, ROOT, load_config

ME = "Jordan"
OUT = ROOT / "data" / "frontdoor" / "playoff_draft.json"
OPT_RULE = "Jordan by the optimal rule too"


def _read(name: str) -> pd.DataFrame:
    p = PROCESSED / name
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def _stamp(name: str) -> str:
    p = PROCESSED / name
    return dt.datetime.fromtimestamp(os.path.getmtime(p), dt.timezone.utc).isoformat(timespec="minutes") if p.exists() else ""


def _d(x) -> int:
    return int(round(float(x)))


def build() -> dict:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    sim = _read("sim_2026.csv").set_index("owner")
    clinch = float(load_config("settings").get("playoffs", {}).get("clinch_p_top4", 0.995))
    p4 = float(sim.p_top4.get(ME, 0)) if len(sim) else 0.0
    base = dict(made_at=now, p_top4=round(p4, 4), clinch=clinch, sim_as_of=_stamp("sim_2026.csv"))
    base["note"] = ("" if p4 >= clinch else
                    f"You haven't clinched: a playoff spot in {p4:.1%} of simulated seasons (the tab opens at {clinch:.1%}). "
                    "Shown as if you get in; the rival-optimal draft runs only when you clinch or press Re-run.")

    opt, optd, dep = _read("decide_playoffs_optimal.csv"), _read("decide_playoffs_optimal_draft.csv"), _read("decide_playoffs_depth.csv")
    from dfo.decide.playoffs import likely_seeds
    seeds = likely_seeds()
    teams = [dict(owner=o, seed=k + 1, p_first=round(float(sim.p_first[o]), 3), p_top4=round(float(sim.p_top4[o]), 3),
                  p_title=round(float(sim.p_playoff_champ[o]), 3), p_second=round(float(sim.p_playoff_second[o]), 3),
                  payout=_d(sim.exp_playoff_payout[o])) for k, o in enumerate(seeds)]
    out = dict(base, open=p4 >= clinch, seeds=seeds, teams=teams)

    # pick orders against rivals who all draft optimally (mean of the rollout samples)
    if len(opt):
        pay = [c for c in opt.columns if c.startswith("payout_")]
        g = opt.groupby("order", sort=False).agg(**{"points": ("jordan_points", "mean")}, **{c: (c, "mean") for c in pay},
                                                  picks=("jordan_picks", "first"))
        g = g.reset_index().sort_values(f"payout_{ME}", ascending=False)
        g = pd.concat([g[g.order != OPT_RULE], g[g.order == OPT_RULE]])      # the rule's own picks last: read the orders
        out["orders_optimal"] = [dict(order=r.order, points=round(r.points, 1), picks=r.picks,
                                      payout={c[7:]: _d(getattr(r, c)) for c in pay}) for r in g.itertuples()]
        plain = g[g.order != OPT_RULE]
        best = plain.iloc[0]
        kfirst = g[g.order.str.contains(r"\(K\) first")]
        out["best_order"] = best.order
        first = best.order.split(",")[0]
        why = f"Against rivals who all draft optimally, this order pays you ${_d(best[f'payout_{ME}'])}"
        if len(kfirst):
            why += f" vs ${_d(kfirst[f'payout_{ME}'].iat[0])} with a kicker first"
        same_first = plain[plain.order.str.startswith(first + ",")]
        spread = _d(same_first[f"payout_{ME}"].max() - same_first[f"payout_{ME}"].min()) if len(same_first) > 1 else 0
        rest = best.order.split(", ", 1)[1] if ", " in best.order else ""
        do = (f"Draft {first} first. After him the order is a wash (within ${spread}); the best was {rest}."
              if spread <= 3 else f"Draft {first} first, then {rest}.")
        out["rec"] = dict(do=do, by="The playoff draft after Week 18", why=why + ".", spread=spread)
        sd = int(opt.rollout_seed.iloc[0])
        p = optd[(optd.order == best.order) & (optd.rollout_seed == sd)]
        out["keeps"] = {o: [dict(player=r.player, pos=r.pos, nfl=getattr(r, "nfl", ""), pts=round(r.playoff_value, 1))
                            for r in p[(p.team == o) & (p.how == "keep")].sort_values("playoff_value", ascending=False).itertuples()]
                        for o in seeds}
        dr = p[p.how == "draft"].sort_values("pick")
        out["board_optimal"] = [dict(round=int(r.round), pick=int(r.pick), team=r.team, player=r.player, pos=r.pos,
                                     nfl=getattr(r, "nfl", ""), pts=round(r.playoff_value, 1)) for r in dr.itertuples()]
        out["lineups_optimal"] = {o: dict(points=round(p[p.team == o].playoff_value.sum(), 1),
                                          players=[dict(player=r.player, pos=r.pos, how=r.how, pts=round(r.playoff_value, 1))
                                                   for r in p[p.team == o].sort_values("playoff_value", ascending=False).itertuples()])
                                  for o in seeds}
        out["optimal_as_of"] = _stamp("decide_playoffs_optimal.csv")

    # the system's default rule (owners leave K/DEF to the end): board, lineups, and Jordan's orders by lineup points
    dd = _read("decide_playoffs_draft.csv")
    rule = load_config("settings").get("playoffs", {}).get("draft_rule", "kdef_last")
    if len(dd):
        x = dd[dd.rule == rule].sort_values("pick")
        out["default_rule"] = rule
        out["board_default"] = [dict(round=int(r.round), pick=int(r.pick), team=r.team, player=r.player, pos=r.pos, nfl=r.nfl,
                                     pts=round(r.playoff_value, 1), from_owner=r.from_owner) for r in x.itertuples()]
    lu = _read("decide_playoffs_lineups.csv")
    if len(lu):
        out["lineups_default"] = {o: dict(points=round(lu[lu.team == o].playoff_value.sum(), 1),
                                          players=[dict(player=r.player, pos=r.pos, how=r.how, pts=round(r.playoff_value, 1))
                                                   for r in lu[lu.team == o].sort_values("playoff_value", ascending=False).itertuples()])
                                  for o in seeds}
    od = _read("decide_playoffs_orders.csv")
    if len(od):
        out["orders_default"] = dict(n=len(od), top=round(od.lineup_points.max(), 1), bottom=round(od.lineup_points.min(), 1),
                                     rows=[dict(order=r.order, points=r.lineup_points, picks=r.picks) for r in od.head(5).itertuples()])
    if len(dep):
        out["depth"] = [{k: (None if pd.isna(v) else v) for k, v in r.items() if k != "order"} for r in dep.to_dict("records")]
    ad = _read("decide_playoffs_adds.csv")
    from dfo.decide.playoffs import past_deadline
    if len(ad) and past_deadline():      # Jordan 2026-12-31: after the deadline, never other teams' players
        ad = ad[ad.owner.astype(str) == "free agent"]
    if len(ad):
        ad = ad[ad.payout_change > 0.5].head(10)
        out["adds"] = [dict(player=r.player, pos=r.pos, nfl=r.nfl, owner=r.owner, rival=bool(r.on_playoff_rival),
                            title=round(r.title_change, 3), payout=_d(r.payout_change)) for r in ad.itertuples()]
    # draft-day helper: the pool and the starting slots (config/league.yaml)
    pool = _read("decide_playoffs_pool.csv")
    if len(pool):
        pool = pool.groupby("pos").head(60)
        out["pool"] = [dict(player=r.player, pos=r.pos, nfl=r.team, owner=r.owner if isinstance(r.owner, str) else "",
                            pts=round(float(r.playoff_value), 1)) for r in pool.itertuples()]
    lg = load_config("league")["roster"]
    out["slots"] = dict(starters=lg["starters"], flex=list(lg["flex_eligible"]))
    out["as_of"] = dict(rosters=_stamp("decide_playoffs_draft.csv"), optimal=out.get("optimal_as_of", ""), sim=base["sim_as_of"])
    out["notes"] = [
        "Each playoff team keeps any of its own players, then drafts just enough to fill its 10 starters, in seed order, no snake (config/league.yaml).",
        "Expected playoff points = rest-of-season rate x chance he plays x expected NFL playoff games for his team.",
        "Optimal rivals: each rival tries every useful pick, plays the draft out and takes the one worth the most expected payout to itself (sim/playoffs.py rule optimal).",
        f"Default rule ({rule}): owners here leave K/DEF to the end (Jordan 2026-12-31). Season odds use it.",
        "Injury replacement (next on the depth chart) is not modeled: worth about $2 and it changes no pick.",
        "Rosters are as of the last site snapshot; trades and waivers before Week 18 are not modeled.",
    ]
    return out


def main() -> None:
    d = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(d, indent=1, default=str))
    print(json.dumps({k: d[k] for k in ("open", "p_top4")} | ({"best_order": d.get("best_order"), "rec": d.get("rec")} if d["open"] else {}), indent=1))


if __name__ == "__main__":
    main()
