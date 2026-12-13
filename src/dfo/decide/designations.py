"""Every 2027 designation plan for Jordan, ranked (Jordan 2026-12-12: "run through every possible tag and RFA").

Candidates: Jordan's players whose contracts end after 2026, who carry tag or RFA rights on the site, and who
project above the $0 leftovers at their position (the others can't change a lineup). Each is let go, tagged
(league.yaml: one tag, cost = mean of the top 5 salaries at the position) or RFA'd and matched (two RFAs; a
match needs Jordan at or under the cap first). 2027 is played through decide.offseason's auction (every team,
RFA bidding, Jordan buys first). Each matched RFA then gets its best follow-on for 2028-29: a 1-year deal and
let go, a 1-year deal and the 2028 tag (rfa->tag chain; one tag a season), or a 2- or 3-year contract with the
league's raises. Payout = expected payout 2027-29 from sim.future.odds, as in the plan table.

Run: python -m dfo.decide.designations [--sims 6000]
Writes data/processed/decide_designations_2027.csv and .md.
"""
from __future__ import annotations

import argparse
import itertools

import numpy as np
import pandas as pd

from dfo.common import PROCESSED
from dfo.decide.offseason import ME, Y, Auction
from dfo.decide.outlook import Outlook
from dfo.rules.contracts import salary_schedule
from dfo.sim import future as F
from dfo.valuation.prices import tag_costs

LATER = [y for y in F.FUTURE if y > Y]


def candidates(o: Outlook) -> pd.DataFrame:
    raw = pd.read_csv(PROCESSED / "prices.csv")
    lock = o.locked_repl
    c = raw[(raw.owner == ME) & (raw[f"salary_{Y}"].fillna(0) == 0) & raw.rights.fillna("").str.contains("Tag|Restricted")]
    c = c[c[f"proj_points_{Y}"] > c.pos.map(lock).fillna(np.inf)].copy()
    c["can_tag"] = c.rights.str.contains("Franchise Tag")
    c["can_rfa"] = c.rights.str.contains("Restricted Free Agent")
    return c.set_index("player_id")


def plans_2027(c: pd.DataFrame) -> list[dict[str, str]]:
    opts = [["go"] + (["tag"] if r.can_tag else []) + (["rfa"] if r.can_rfa else []) for r in c.itertuples()]
    out = []
    for combo in itertools.product(*opts):
        if combo.count("tag") <= 1 and combo.count("rfa") <= 2:
            out.append(dict(zip(c.index, combo)))
    return out


def follow_ons(matched: dict[str, float]) -> list[dict[str, tuple]]:
    """For each matched RFA (id -> 2027 price): ('1yr', None) let go after 2027, ('tag', None) 2028 tag,
    (n, None) an n-year contract. At most one 2028 tag."""
    choices = [[(pid, "1yr"), (pid, "tag"), (pid, "2yr"), (pid, "3yr")] for pid in matched]
    out = []
    for combo in itertools.product(*choices) if choices else [()]:
        if sum(1 for _, k in combo if k == "tag") <= 1:
            out.append(dict(combo))
    return out


class View:
    """The outlook with Jordan's candidates' salaries set by one plan (and his cap adjusted to match)."""

    def __init__(self, o: Outlook, c: pd.DataFrame):
        self.o, self.c = o, c
        self.base_prices = o.prices.copy()
        self.base_cap = {y: o.cap0.get(ME, {}).get(y, 0.0) for y in F.FUTURE}
        self.base_planned = {y: set(s) for y, s in o.planned.items()}

    def restore(self):
        """Back to the outlook as built: decide.offseason's auction reads cap0 and planned for 2027."""
        o = self.o
        o.prices = self.base_prices.copy()
        o.cap0.setdefault(ME, {}).update(self.base_cap)
        o.planned = {y: set(s) for y, s in self.base_planned.items()}
        o._cache = {}

    def set(self, sal: dict[str, dict[int, float]]):
        o = self.o
        p = self.base_prices.copy()
        idx = p.set_index("player_id").index
        delta = {y: 0.0 for y in F.FUTURE}
        for pid in self.c.index:
            if pid not in idx:
                continue
            row = p.player_id == pid
            for y in F.FUTURE:
                new = float(sal.get(pid, {}).get(y, 0.0))
                delta[y] += new - float(p.loc[row, f"salary_{y}"].fillna(0).sum())
                p.loc[row, f"salary_{y}"] = new
        o.prices = p
        o.cap0.setdefault(ME, {})
        for y in F.FUTURE:
            o.cap0[ME][y] = self.base_cap[y] + delta[y]
            o.planned[y] = (self.base_planned[y] - set(self.c.index)) | {pid for pid in self.c.index if sal.get(pid, {}).get(y, 0) > 0}
        o._cache = {}


def run(sims: int = 6000, rfa_scale: float = 1.0, suffix: str = "", stars_at_market: float = 0.0) -> pd.DataFrame:
    o = Outlook()
    a = Auction(o)
    c = candidates(o)
    tags = tag_costs()
    view = View(o, c)
    base = F.strengths()
    names = c.player.to_dict()
    rows = []
    for plan in plans_2027(c):
        keep = {pid: float(tags[Y][c.pos[pid]]) for pid, k in plan.items() if k == "tag"}
        rfa = {pid: True for pid, k in plan.items() if k == "rfa"}
        view.restore()                                              # 2026-12-12: set() left 2027 cap changed
        r = a.play(keep, rfa, rfa_scale=rfa_scale, stars_at_market=stars_at_market)
        st = base.copy()
        for x in r["teams"].itertuples():
            st.loc[(st.owner == x.owner) & (st.season == Y), "strength"] = x.strength
        od27 = F.odds(st[st.season == Y], n=sims).query("owner == @ME").iloc[0]
        me = r["teams"].set_index("owner").loc[ME]
        matched = {pid: float(r["rfa_paid"].get(pid, 0)) for pid in rfa if r["rfa_winner"].get(pid, ME) == ME}
        lost = [names[pid] for pid in rfa if pid not in matched]
        best = None
        for fo in follow_ons(matched):
            sal = {pid: {Y: s} for pid, s in keep.items()}             # tagged in 2027: gone after (no designation 2028)
            for pid, k in fo.items():
                price = int(round(matched[pid]))
                if k in ("1yr", "tag"):
                    sal[pid] = {Y: price}
                    if k == "tag":
                        sal[pid][2028] = float(tags[2028][c.pos[pid]])
                else:
                    sched = salary_schedule(price, int(k[0]))
                    sal[pid] = {y: s for y, s in zip([Y] + LATER, sched)}
            view.set(sal)
            later = o.team(ME)
            st2 = st[st.season.isin(LATER)].copy()
            for x in later.itertuples():
                if x.season in LATER:
                    st2.loc[(st2.owner == ME) & (st2.season == x.season), "strength"] = x.strength
            od = F.odds(st2, n=sims).query("owner == @ME").set_index("season")
            later_pay = float(od.exp_payout.sum())
            if best is None or later_pay > best[0]:
                best = (later_pay, fo, od, later)
        later_pay, fo, od, later = best

        def describe(pid, k):
            n = names[pid]
            if k == "tag":
                return f"tag {n} (${keep[pid]:.0f})"
            if k == "rfa":
                if pid not in matched:
                    return f"RFA {n} (can't match: goes to bidder)"
                f = fo.get(pid)
                tail = {"1yr": "1 year", "tag": f"1 year, tag 2028 (${tags[2028][c.pos[pid]]})", "2yr": "2 years", "3yr": "3 years"}[f]
                return f"RFA {n} (${matched[pid]:.0f}, {tail})"
            return None

        acts = [describe(pid, k) for pid, k in plan.items()]
        kept = [x for x in acts if x]
        rows.append(dict(
            plan="; ".join(kept) if kept else "let everyone go",
            lets_go=", ".join(names[pid] for pid, k in plan.items() if k == "go") or "",
            room_2027=r["jordan_room"], lineup_2027=me.lineup,
            rank_2027=int((r["teams"].strength > me.strength).sum() + 1),
            bought_2027=", ".join(r["jordan_bought"]) if isinstance(r["jordan_bought"], list) else str(r["jordan_bought"]),
            spent_2027=r.get("jordan_spent"),
            strength_2028=float(later.set_index("season").strength.get(2028, np.nan)),
            strength_2029=float(later.set_index("season").strength.get(2029, np.nan)),
            payout_2027=round(float(od27.exp_payout)), payout_2028=round(float(od.exp_payout.get(2028, 0))),
            payout_2029=round(float(od.exp_payout.get(2029, 0))), p_first_2027=round(float(od27.p_first), 3),
            lost_rfa=", ".join(lost), actions=str(plan), follow_on=str(fo)))
        rows[-1]["three_years"] = rows[-1]["payout_2027"] + rows[-1]["payout_2028"] + rows[-1]["payout_2029"]
    view.restore()                                                  # leave the outlook as found
    df = pd.DataFrame(rows).sort_values("three_years", ascending=False).reset_index(drop=True)
    df.insert(0, "made_at", pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"))
    df["rfa_scale"] = rfa_scale
    df["stars_at_market"] = stars_at_market
    df.to_csv(PROCESSED / f"decide_designations_2027{suffix}.csv", index=False)
    if not suffix:
        write_md(df, c, tags, sims)
    return df


def write_md(df: pd.DataFrame, c: pd.DataFrame, tags: dict, sims: int):
    L = ["# Jordan's 2027 designations: every legal plan, ranked", "",
         f"Made {df.made_at.iloc[0]}. Candidates: " + ", ".join(f"{r.player} ({r.pos}; {'tag' if r.can_tag else ''}"
                                                                  f"{'/' if r.can_tag and r.can_rfa else ''}{'RFA' if r.can_rfa else ''})"
                                                                  for r in c.itertuples()) + ".",
         f"Tag costs 2027: " + ", ".join(f"{k} ${v}" for k, v in tags[Y].items() if k in ("QB", "RB", "WR", "TE")) +
         f". One tag, two RFAs. Payouts: sim.future.odds, {sims} sims, likely auction path. {len(df)} plans.", "",
         "| # | Plan (everyone else let go) | 2027 room | 2027 rank | 2027 | 2028 | 2029 | Three years |",
         "|---|---|---|---|---|---|---|---|"]
    for i, r in df.head(10).iterrows():
        L.append(f"| {i + 1} | {r.plan} | ${r.room_2027:.0f} | {r.rank_2027} | ${r.payout_2027} | ${r.payout_2028} | "
                 f"${r.payout_2029} | ${r.three_years} |")
    L += ["", "Bought at the 2027 auction (top 5):", ""]
    for i, r in df.head(5).iterrows():
        L.append(f"- {i + 1}: {r.bought_2027 or 'nothing'}" + (f"; lost RFA: {r.lost_rfa}" if r.lost_rfa else ""))
    (PROCESSED / "decide_designations_2027.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", type=int, default=6000)
    ap.add_argument("--rfa-scale", type=float, default=1.0)
    ap.add_argument("--suffix", default="")
    ap.add_argument("--stars-at-market", type=float, default=0.0)
    a = ap.parse_args()
    out = run(a.sims, a.rfa_scale, a.suffix, a.stars_at_market)
    print(out.head(12)[["plan", "room_2027", "rank_2027", "payout_2027", "payout_2028", "payout_2029", "three_years"]].to_string())
