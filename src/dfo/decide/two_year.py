"""The top designation plans played through 2027 and 2028, with Jordan's roster at the start of each season
(Jordan 2026-12-12: "take the top 5 of these future options and sim them through 2 years. Provide my
potential starting lineup and prices at the start of each year, and where I would finish").

2027: decide.offseason's auction for every team (tags, RFA bidding, Jordan buys first at market price,
$1 leftovers), plus rookies from his 2027 picks (valuation/rookies.py).
2028: his contracts for 2028, each matched RFA's best follow-on (decide.designations), the 2027 auction buys
worth keeping (a 2-year deal when his 2028 salary, +5%, is below his 2028 market price), rookies from 2027-28
picks, then the 2028 auction: his room buys first at 2028 market prices (caliber, positional), from players
without a 2028 contract, never more than the richest other team's room + $1. Other teams' 2028 are the
outlook's (not simulated player by player).
Team points: sim/depth.py (byes and injuries; bench counts). Finish: sim.future.odds, 6,000 seasons.

Run: python -m dfo.decide.two_year [--top 5]
Writes data/processed/decide_two_year.md and .csv.
"""
from __future__ import annotations

import argparse
import ast

import numpy as np
import pandas as pd

from dfo.common import PROCESSED
from dfo.decide import designations as D
from dfo.decide.offseason import ME, ROSTER, Auction
from dfo.decide.outlook import Outlook
from dfo.rules.contracts import salary_schedule
from dfo.sim import depth
from dfo.sim import future as F
from dfo.valuation.prices import tag_costs

SLOT_ORDER = ["QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "K", "DEF"]


def lineup_table(players: pd.DataFrame) -> pd.DataFrame:
    """Starting lineup by projected points (the usual week) and the bench. players: name, pos, points, salary, note."""
    p = players.sort_values("points", ascending=False).copy()
    used, rows = set(), []
    for slot in SLOT_ORDER:
        pos = ("RB", "WR", "TE") if slot == "FLEX" else (slot,)
        cand = p[p.pos.isin(pos) & ~p.index.isin(used)]
        if len(cand):
            i = cand.index[0]
            used.add(i)
            rows.append(dict(slot=slot, **p.loc[i].to_dict()))
        else:
            rows.append(dict(slot=slot, name="(waiver / stream)", pos=slot, points=np.nan, salary=0.0, note=""))
    bench = p[~p.index.isin(used)]
    for i, r in bench.iterrows():
        rows.append(dict(slot="Bench", **r.to_dict()))
    return pd.DataFrame(rows)


def team_points(players: pd.DataFrame, floor: dict) -> float:
    return depth.season_points(depth.from_frame(players.rename(columns={"points": "points"})), floor)


def season_2028(o: Outlook, a: Auction, r27: dict, sal: dict, names: dict, floor: dict, base: pd.DataFrame,
                committed_2028: float) -> tuple[pd.DataFrame, float, dict]:
    p = o.prices.set_index("player_id")
    y = 2028
    pts, gms = p[f"proj_points_{y}"], p.get(f"games_{y}", pd.Series(np.nan, index=p.index))
    mine = r27["rosters"][ME]
    rows = []
    # contracts that run into 2028 (outlook prices carry the plan's designations via View.set)
    for i in p.index[(p.owner == ME) & (p[f"salary_{y}"].fillna(0) > 0)]:
        rows.append(dict(pid=i, name=names.get(i, i), pos=p.pos[i], points=pts.get(i), games=gms.get(i),
                         salary=float(p.loc[i, f"salary_{y}"]), note="contract"))
    kept = {x["pid"] for x in rows}
    extra_cost = 0.0
    # 2027 auction buys worth a second year
    for i in mine["bought"]:
        if i in kept or pd.isna(pts.get(i)):
            continue
        s2 = salary_schedule(int(round(r27["paid"][i])), 2)[1]
        mkt = float(p.auction_cost_2028.get(i, 0) or 0)
        if s2 < mkt:
            rows.append(dict(pid=i, name=names.get(i, i), pos=p.pos[i], points=pts.get(i), games=gms.get(i),
                             salary=float(s2), note=f"2027 buy, year 2 (market ${mkt:.0f})"))
            extra_cost += s2
    team = pd.DataFrame(rows)
    rk = o._rookie_frame(ME, [(int(x.draft_year), int(x["round"])) for _, x in o.picks[o.picks.owner == ME].iterrows()], y)
    rk_rows = pd.DataFrame([dict(pid=f"rk{j}", name=x.label, pos=x.pos, points=x.points, games=x.games,
                                 salary=0.0, note="rookie (salary in cap)") for j, x in enumerate(rk.itertuples())])
    team = pd.concat([team, rk_rows], ignore_index=True) if len(rk_rows) else team
    committed = committed_2028 + extra_cost
    room = 300 - committed - max(0, ROSTER - len(team))
    # 2028 auction: pool = no 2028 contract, not another team's 2027 buy worth keeping
    others_keep = set()
    for o2, ro in r27["rosters"].items():
        if o2 == ME:
            continue
        for i in ro["bought"]:
            s2 = salary_schedule(int(round(r27["paid"].get(i, 1))), 2)[1]
            if s2 < float(p.auction_cost_2028.get(i, 0) or 0):
                others_keep.add(i)
    pool = p[(p[f"salary_{y}"].fillna(0) == 0) & pts.notna() & p.pos.isin(["QB", "RB", "WR", "TE", "K", "DEF"])
             & ~p.index.isin(list(others_keep) + list(team.pid))].copy()
    pool["price"] = pool.auction_cost_2028.fillna(1).clip(lower=1).round()
    st28 = base[base.season == y]
    richest = float(st28[st28.owner != ME].cap_room.max())
    pool["price"] = pool.price.clip(upper=max(1.0, richest + 1))
    pool = pool.sort_values("price", ascending=False).head(150)

    def val(df):
        return team_points(df[["pos", "points", "games"]], floor)

    # over the roster limit: drop the players who add least (rookies and $1-5 contracts first in practice)
    team = team.reset_index(drop=True)
    while len(team) > ROSTER:
        full = val(team)
        loss = [full - val(team.drop(j)) for j in team.index]
        team = team.drop(team.index[int(np.argmin(loss))]).reset_index(drop=True)
    cands = [dict(pid=i, name=names.get(i, i), pos=x.pos, points=x[f"proj_points_{y}"], games=gms.get(i),
                  salary=float(x.price), note="2028 auction") for i, x in pool.iterrows()]

    def fill(rule):
        cur, left = team.copy(), float(room + max(0, ROSTER - len(team)))      # the $1 floor money is spendable
        got = []
        while True:
            need = ROSTER - len(cur)
            base_v = val(cur)
            best = None
            for c in cands:
                if c["pid"] in got or c["salary"] > left - max(0, need - 1):
                    continue
                if need > 0:
                    trial, drop = pd.concat([cur, pd.DataFrame([c])], ignore_index=True), None
                else:                                           # full: replace the bench player adding least
                    bench = cur[cur.note.isin(["contract", "rookie (salary in cap)"]) & (cur.salary <= 5)]
                    if bench.empty:
                        continue
                    losses = {j: base_v - val(cur.drop(j)) for j in bench.index}
                    drop = min(losses, key=losses.get)
                    trial = pd.concat([cur.drop(drop), pd.DataFrame([c])], ignore_index=True)
                g = val(trial) - base_v
                if g <= 0.5:
                    continue
                score = g / c["salary"] if rule == "ratio" else g
                if best is None or score > best[0]:
                    best = (score, c, trial)
            if best is None:
                break
            _, c, trial = best
            got.append(c["pid"])
            cur = trial.reset_index(drop=True)
            left -= c["salary"]
        return cur, [b for b in got]

    options = [fill("ratio"), fill("points")]
    team, got = max(options, key=lambda t: val(t[0]))
    bought = team[team.pid.isin(got)].to_dict("records")
    n_free = max(0, ROSTER - len(team))
    total = val(team)
    return team, total, dict(room=round(room), committed=round(committed), free_adds=n_free, spent=sum(b["salary"] for b in bought))


def distinct(ranked: pd.DataFrame, top: int) -> pd.DataFrame:
    """Top plans, one per Gibbs/Lamb treatment: a $1-5 backup QB's RFA or tag (Love) doesn't make a plan
    of its own (its payout differences are the auction optimizer's path, not Love)."""
    def key(a):
        d = ast.literal_eval(a)
        return tuple(sorted((k, v) for k, v in d.items() if k in ("00-0039139", "00-0036358", "00-0036555")))
    seen, keep = set(), []
    for i, r in ranked.iterrows():
        k = key(r.actions)
        if k not in seen:
            seen.add(k)
            keep.append(i)
    return ranked.loc[keep].head(top).reset_index(drop=True)


def run(top: int = 5, sims: int = 6000) -> pd.DataFrame:
    ranked = distinct(pd.read_csv(PROCESSED / "decide_designations_2027.csv"), top)
    o = Outlook()
    a = Auction(o)
    c = D.candidates(o)
    tags = tag_costs()
    view = D.View(o, c)
    base = F.strengths()
    floor = o.locked_repl
    names = o.prices.set_index("player_id").player.to_dict()
    p = o.prices.set_index("player_id")
    out, md = [], ["# Top designation plans through 2027 and 2028", "",
                   "Starting lineups by projected points; team points include byes, injuries and the bench "
                   "(sim/depth.py). 2028 rests on more guesses than 2027 (other teams are the outlook, not "
                   "player by player).", ""]
    for n, row in ranked.iterrows():
        plan = ast.literal_eval(row.actions)
        fo = ast.literal_eval(row.follow_on)
        keep = {pid: float(tags[2027][c.pos[pid]]) for pid, k in plan.items() if k == "tag"}
        rfa = {pid: True for pid, k in plan.items() if k == "rfa"}
        view.restore()
        r = a.play(keep, rfa)
        ro = r["rosters"][ME]
        rows = []
        for i in ro["kept"]:
            note = "tag" if i in keep else ("RFA match" if i in rfa else "contract")
            rows.append(dict(pid=i, name=names.get(i, i), pos=p.pos[i], points=p.proj_points_2027.get(i),
                             games=p.get("games_2027", pd.Series()).get(i), salary=r["salary_2027"].get(i, 0.0), note=note))
        for i in ro["bought"]:
            rows.append(dict(pid=i, name=names.get(i, i), pos=p.pos[i], points=p.proj_points_2027.get(i),
                             games=p.get("games_2027", pd.Series()).get(i), salary=r["paid"][i], note="2027 auction"))
        for i in ro["free"]:
            rows.append(dict(pid=i, name=names.get(i, i), pos=p.pos[i], points=p.proj_points_2027.get(i),
                             games=p.get("games_2027", pd.Series()).get(i), salary=1.0, note="$1 add"))
        for j, (pos, pt, g) in enumerate(r["rookies"][ME]):
            rows.append(dict(pid=f"rk{j}", name=f"Rookie ({pos})", pos=pos, points=pt, games=g, salary=0.0,
                             note="2027 pick (salary in cap)"))
        t27 = pd.DataFrame(rows)
        st = base.copy()
        for x in r["teams"].itertuples():
            st.loc[(st.owner == x.owner) & (st.season == 2027), "strength"] = x.strength
        od27 = F.odds(st[st.season == 2027], n=sims).set_index("owner")
        rank27 = int((r["teams"].strength > r["teams"].set_index("owner").strength[ME]).sum() + 1)
        # 2028: the plan's designations for 2028 (matched RFAs' follow-ons), then the 2028 roster
        sal = {pid: {2027: s} for pid, s in keep.items()}
        for pid, k in fo.items():
            price = int(round(r["rfa_paid"].get(pid, 0)))
            if k in ("1yr", "tag"):
                sal[pid] = {2027: price}
                if k == "tag":
                    sal[pid][2028] = float(tags[2028][c.pos[pid]])
            else:
                sched = salary_schedule(price, int(k[0]))
                sal[pid] = dict(zip([2027, 2028, 2029], sched))
        view.set(sal)
        com28 = o.cap0.get(ME, {}).get(2028, 0.0)
        t28, pts28, info28 = season_2028(o, a, r, sal, names, floor, base, com28)
        st2 = base[base.season == 2028].copy()
        st2.loc[st2.owner == ME, "strength"] = pts28
        od28 = F.odds(st2, n=sims).set_index("owner")
        rank28 = int((st2.strength > pts28).sum() + 1)
        out.append(dict(plan=row.plan, rank_2027=rank27, p_first_2027=round(float(od27.p_first[ME]), 3),
                        payout_2027=round(float(od27.exp_payout[ME])), points_2027=round(float(r["teams"].set_index("owner").strength[ME])),
                        room_2027=r["jordan_room"], rank_2028=rank28, p_first_2028=round(float(od28.p_first[ME]), 3),
                        payout_2028=round(float(od28.exp_payout[ME])), points_2028=round(pts28), room_2028=info28["room"]))
        md += [f"## {n + 1}. {row.plan}", "",
               f"**2027:** {rank27}{'st' if rank27 == 1 else 'nd' if rank27 == 2 else 'rd' if rank27 == 3 else 'th'} of 10 "
               f"by strength, {od27.p_first[ME]:.0%} to finish 1st, expected payout ${od27.exp_payout[ME]:.0f}. "
               f"Cap room going into the auction ${r['jordan_room']}; spent ${r['jordan_spent']}.", ""]
        md += _table(t27) + [""]
        md += [f"**2028:** {rank28}{'st' if rank28 == 1 else 'nd' if rank28 == 2 else 'rd' if rank28 == 3 else 'th'} of 10, "
               f"{od28.p_first[ME]:.0%} to finish 1st, expected payout ${od28.exp_payout[ME]:.0f}. "
               f"Cap room before the auction ${info28['room']}; spent ${info28['spent']:.0f}; "
               f"{info28['free_adds']} more $1 adds to fill the roster.", ""]
        md += _table(t28) + [""]
    view.restore()
    df = pd.DataFrame(out)
    df.insert(0, "made_at", pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"))
    df.to_csv(PROCESSED / "decide_two_year.csv", index=False)
    md.insert(2, "| Plan | 2027 rank | 2027 1st | 2027 $ | 2028 rank | 2028 1st | 2028 $ |\n|---|---|---|---|---|---|---|\n" +
              "\n".join(f"| {x.plan} | {x.rank_2027} | {x.p_first_2027:.0%} | ${x.payout_2027} | {x.rank_2028} | "
                        f"{x.p_first_2028:.0%} | ${x.payout_2028} |" for x in df.itertuples()) + "\n")
    (PROCESSED / "decide_two_year.md").write_text("\n".join(md) + "\n")
    return df


def _table(t: pd.DataFrame) -> list[str]:
    lt = lineup_table(t[["name", "pos", "points", "salary", "note"]])
    L = ["| Slot | Player | Salary | Proj. points | How |", "|---|---|---|---|---|"]
    for x in lt.itertuples():
        pts = "" if pd.isna(x.points) else f"{x.points:.0f}"
        L.append(f"| {x.slot} | {x.name} | ${x.salary:.0f} | {pts} | {x.note} |")
    L.append(f"| | **Total salary** | **${lt.salary.sum():.0f}** | | |")
    return L


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--sims", type=int, default=6000)
    print(run(ap.parse_args().top, ap.parse_args().sims).to_string())
