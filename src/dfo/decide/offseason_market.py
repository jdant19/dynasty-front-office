"""The 2027 offseason market, league-wide: RFA prices, tags, every team's money at the auction and
auction prices for the top free agents (Jordan 2026-12-28, Strategy tab: "top 10 RFAs (expected prices),
all expected franchise tags (and prices), everyone's remaining money at the free agent draft and the
projected prices for the top 20 free agent players").

    PYTHONPATH=src python -m dfo.decide.offseason_market [--draws 300]
    # decide_offseason_market_2027.md and _rfa / _tags / _room / _auction .csv

Same machinery as decide.offseason (Auction.play), Jordan on his stated plan (designation_plan.csv /
config/owner_plans.yaml), the other owners on decide.owner_plans (Jordan's corrections first).
One likely path plus `draws` paths in which every other owner's tag and match is drawn with its
chance and every RFA's winning bid varies around history (Auction.play with an rng). Reported:
- RFAs: the mean winning bid, its 10-90% range, and how often the owner keeps him.
- Tags: the tag cost (mean of the position's top five 2026 salaries, rules/contracts.py) and chance.
- Money at the auction: $300 cap minus everything committed once tags and RFAs settle (contracts,
  dead money, traded cap, rookie salaries for picks owned), with open roster spots.
- Auction prices: what each pool player sells for in the simulated auction (the clearing price set by
  the second-richest team that still needs players; Jordan's buys at what he must pay to beat the
  richest other team), and how often he is in the pool at all.
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from dfo.common import PROCESSED
from dfo.decide.offseason import ME, ROSTER, Y, Auction
from dfo.decide.owner_plans import tag_costs

CAP = 300


def jordan_plan() -> tuple[dict, dict]:
    d = pd.read_csv(PROCESSED / "designation_plan.csv").query("owner == @ME and offseason == @Y")
    keep = {r.player_id: float(r.salary_2027) for r in d.itertuples() if r.type == "tag"}
    rfa = {r.player_id: True for r in d.itertuples() if r.type == "rfa"}
    return keep, rfa


def _one(a: Auction, r: dict, path: int) -> dict:
    out = {}
    trace = pd.DataFrame(a.rfa_trace)
    trace["path"] = path
    rows = []
    for o in a.owners:
        kept = r["rosters"][o]["kept"]
        nrk = len(r["rookies"][o])
        spots = max(0, ROSTER - len(kept) - nrk)
        room_after_reserve = int(r["teams"].set_index("owner").room[o])
        rows.append(dict(path=path, owner=o, cap_room=room_after_reserve + spots, open_spots=spots,
                         bought=sum(r["paid"].get(i, 0) for i in r["rosters"][o]["bought"]),
                         n_bought=len(r["rosters"][o]["bought"])))
    pr = r["prices"].copy()
    pr["path"] = path
    pr["player_id"] = pr.index
    buyer = {i: o for o in a.owners for i in r["rosters"][o]["bought"]}
    pr["buyer"] = pr.player_id.map(buyer).fillna("unsold ($1 after)")
    out.update(trace=trace, room=pd.DataFrame(rows), prices=pr)
    return out


def run(draws: int = 300, seed: int = 2027) -> dict[str, pd.DataFrame]:
    a = Auction()
    keep, rfa = jordan_plan()
    likely = _one(a, a.play(keep, rfa), -1)
    rng = np.random.default_rng(seed)
    paths = [_one(a, a.play(keep, rfa, rng=rng), k) for k in range(draws)]
    T = pd.concat([x["trace"] for x in paths])
    R = pd.concat([x["room"] for x in paths])
    P = pd.concat([x["prices"] for x in paths])
    made = pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")

    # RFAs
    lt = likely["trace"].set_index("player")
    g = T.groupby("player")
    rf = pd.DataFrame(dict(owner=g.owner.first(), salary_2026=g.salary_2026.first(), opening_bid=g.opening_bid.first(),
                           model_value=g.model_value.first().round(), exp_price=g.price.mean().round(),
                           low=g.price.quantile(0.1).round(), high=g.price.quantile(0.9).round(),
                           p_kept=g.kept.mean().round(2),
                           top_bidder=g.top_bidder.agg(lambda s: s.value_counts().index[0]),
                           likely_price=lt.price.reindex(g.owner.first().index))).reset_index()
    rf["pos"] = rf.player.map(a.p.reset_index().drop_duplicates("player").set_index("player").pos)
    rf["proj_points_2027"] = rf.player.map(a.p.reset_index().drop_duplicates("player").set_index("player")[f"proj_points_{Y}"]).round()
    rf = rf.sort_values("exp_price", ascending=False)

    # Tags: other owners from owner_plans; Jordan's from his plan
    tc = tag_costs(a.p.reset_index())
    tg = a._plans[a._plans.action == "tag"][["owner", "player", "pos", "market_value", "expected_price", "p_keep"]].copy()
    tg = tg.rename(columns={"expected_price": "tag_cost", "p_keep": "p_tag"})
    for i, s in keep.items():
        tg.loc[len(tg)] = dict(owner=ME, player=a.name[i], pos=a.p.pos[i],
                               market_value=int(round(float(a.p.auction_cost_2027.get(i, 0) or 0))),
                               tag_cost=int(s), p_tag=1.0)
    tg = tg.sort_values("tag_cost", ascending=False)

    # Money at the auction
    lr = likely["room"].set_index("owner")
    gr = R.groupby("owner")
    rm = pd.DataFrame(dict(likely=lr.cap_room, mean=gr.cap_room.mean().round(), low=gr.cap_room.quantile(0.1).round(),
                           high=gr.cap_room.quantile(0.9).round(), open_spots=lr.open_spots,
                           spent_at_auction=gr.bought.mean().round())).reset_index()
    rm = rm.sort_values("mean", ascending=False)

    # Auction prices
    gp = P.groupby("player")
    au = pd.DataFrame(dict(pos=gp.pos.first(), proj_points_2027=gp[f"proj_points_{Y}"].first().round(),
                           market=gp.base.mean().round(), exp_price=gp.price.mean().round(),
                           low=gp.price.quantile(0.1).round(), high=gp.price.quantile(0.9).round(),
                           p_in_pool=(gp.path.nunique() / draws).round(2),
                           usual_buyer=gp.buyer.agg(lambda s: s.value_counts().index[0]))).reset_index()
    # 2026 owner (where he comes from)
    own = a.p.reset_index().drop_duplicates("player").set_index("player").owner
    au["owner_2026"] = au.player.map(own).fillna("free agent")
    au = au.sort_values(["market", "proj_points_2027"], ascending=False)
    for d in (rf, tg, rm, au):
        d["made_at"] = made
    return dict(rfa=rf, tags=tg, room=rm, auction=au, meta=pd.DataFrame([dict(
        made_at=made, draws=draws, seed=seed, tag_costs=str(tc), order_source=getattr(a, "order_source", ""),
        jordan_plan=", ".join(f"tag {a.name[i]} ${int(s)}" for i, s in keep.items()))]))


def to_markdown(o: dict) -> str:
    m = o["meta"].iloc[0]
    L = [f"# 2027 offseason market (Jordan's plan: {m.jordan_plan}; Lamb and Hubbard to the auction)", "",
         f"Built {m.made_at}; {m.draws} simulated offseasons plus the likely path. Tag costs by position: {m.tag_costs}.", "",
         "## RFAs (others' likely designations), expected winning bid", "",
         "| Player | Pos | Owner | 2026 salary | Opening bid | Expected price (10-90%) | Owner keeps | Top other bidder |",
         "|---|---|---|---|---|---|---|---|"]
    for r in o["rfa"].itertuples():
        L.append(f"| {r.player} | {r.pos} | {r.owner} | ${r.salary_2026} | ${r.opening_bid} | ${int(r.exp_price)} (${int(r.low)}-{int(r.high)}) | {r.p_kept:.0%} | {r.top_bidder} |")
    L += ["", "## Franchise tags", "", "| Player | Pos | Owner | Tag cost | Market value | Chance |", "|---|---|---|---|---|---|"]
    for r in o["tags"].itertuples():
        L.append(f"| {r.player} | {r.pos} | {r.owner} | ${int(r.tag_cost)} | ${int(r.market_value)} | {r.p_tag:.0%} |")
    L += ["", "## Money at the auction (cap room after tags and RFAs)", "",
          "| Owner | Likely | Mean (10-90%) | Open spots | Spends at auction |", "|---|---|---|---|---|"]
    for r in o["room"].itertuples():
        L.append(f"| {r.owner} | ${int(r.likely)} | ${int(r.mean)} (${int(r.low)}-{int(r.high)}) | {r.open_spots} | ${int(r.spent_at_auction)} |")
    L += ["", "## Top 30 auction players, simulated price", "",
          "| Player | Pos | From | 2027 pts | Market | Simulated price (10-90%) | In pool | Usual buyer |", "|---|---|---|---|---|---|---|---|"]
    for r in o["auction"].head(30).itertuples():
        L.append(f"| {r.player} | {r.pos} | {r.owner_2026} | {int(r.proj_points_2027)} | ${int(r.market)} | ${int(r.exp_price)} (${int(r.low)}-{int(r.high)}) | {r.p_in_pool:.0%} | {r.usual_buyer} |")
    return "\n".join(L)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=300)
    args = ap.parse_args()
    o = run(args.draws)
    for k in ("rfa", "tags", "room", "auction", "meta"):
        o[k].to_csv(PROCESSED / f"decide_offseason_market_2027_{k}.csv", index=False)
    md = to_markdown(o)
    (PROCESSED / "decide_offseason_market_2027.md").write_text(md)
    print(md)
