"""Back-test of the offseason simulation (Jordan 2026-12-12: the plan ranking flipped all day; "Yes" to testing
the whole offseason against what actually happened).

For each offseason t (2025, 2026), from the league's own records:
- Before: every team's contracts for t = the players it kept in t (auctions.csv kind "kept") minus that year's
  designations (tags hist_tags.csv, RFAs val_rfa_backtest.csv), which the simulation prices itself.
- RFA phase (decide.offseason rule): each actual RFA's winning bid = his July value (1 + price per point x
  expected points over the market level, July rank) x the ratio for his positional rank, at least the opening
  bid, at most the richest other team's room at that moment; bids settled in July-rank order.
- Auction (decide.offseason rule, every team alike): room = 300 - what each team actually kept (designations at
  their real prices); need = 20 - players kept; pool = every August-ranked player not kept; each player sells at
  his August value, at most what the second-richest team that still needs players can pay; the team whose
  lineup (with byes and injuries, sim/depth.py) gains most buys him; whoever is left goes for $1.
Compared with what happened: RFA total and prices, auction spending, players sold above $1, top prices.
Known gaps: dead money and traded cap aren't in the league records, so rooms run a little high.

Run: python -m dfo.sim.offseason_backtest  -> data/processed/val_offseason_backtest.md/.csv
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from dfo.common import PROCESSED
from dfo.decide.offseason import Auction
from dfo.sim import depth
from dfo.valuation.auction import lambda_by_pos, market_params
from dfo.valuation.expected import ExpectedValue

SEASONS = (2025, 2026)
ROSTER = 20
FLOOR = {"QB": 226.0, "RB": 85.0, "WR": 92.0, "TE": 105.0, "K": 120.0, "DEF": 110.0}


def spend_share(write: bool = True, last: int = 5) -> float:
    """Share of their positive cap room that owners spend at the auction (the rest is held for FAAB, whose
    budget is the remaining cap). Pooled over the last `last` auctions; dead money isn't in the records, so
    the true share is a little higher. 2014-21 ran 0.39-0.69, 2022-26 0.71-0.78."""
    a = pd.read_csv(PROCESSED / "auctions.csv")
    rows = []
    for s, g in a[a.kind.isin(["kept", "auction"])].groupby("season"):
        k = g[g.kind == "kept"].groupby("owner").salary.sum()
        rows.append(dict(season=int(s), room=float((300 - k).clip(lower=0).sum()),
                         spent=float(g[g.kind == "auction"].salary.sum())))
    d = pd.DataFrame(rows).sort_values("season")
    recent = d.tail(last)
    share = float(recent.spent.sum() / recent.room.sum())
    if write:
        d.assign(share=(d.spent / d.room).round(3), fit_share=round(share, 3), fit_seasons=f"{recent.season.min()}-{recent.season.max()}",
                 fit_date=pd.Timestamp.today().date().isoformat()).to_csv(PROCESSED / "params_auction_spend_share.csv", index=False)
    return share


def _ids(df: pd.DataFrame, table: str) -> pd.Series:
    nm = pd.read_csv(PROCESSED / "name_matches.csv")
    m = nm[nm.table == table][["season", "name", "canonical_id"]].drop_duplicates(["season", "name"])
    x = df.merge(m, left_on=["season", "player"], right_on=["season", "name"], how="left")
    return pd.Series(x.canonical_id.to_numpy(), index=df.index)


def season(t: int) -> dict:
    shift, lam, _ = market_params()
    lpos = lambda_by_pos()
    ev = ExpectedValue("auction", shift=shift, exclude_season=t)
    a = pd.read_csv(PROCESSED / "auctions.csv")
    a = a[a.season == t].copy()
    a["player_id"] = _ids(a, "auctions")
    kept, sold = a[a.kind == "kept"], a[a.kind == "auction"]
    tags = pd.read_csv(PROCESSED / "hist_tags.csv")
    tags = tags[tags.season == t]
    rfa = pd.read_csv(PROCESSED / "val_rfa_backtest.csv")
    rfa = rfa[rfa.season == t].copy()
    designated = set(tags.canonical_id.dropna()) | set(rfa.player_id.dropna())
    owners = sorted(kept.owner.dropna().unique())
    contracts = kept[~kept.player_id.isin(designated)].groupby("owner").salary.sum().reindex(owners).fillna(0)
    tag_cost = tags.groupby("owner").cost.sum().reindex(owners).fillna(0)

    # --- RFA phase -------------------------------------------------------------------------------------------
    rk = pd.read_csv(PROCESSED / "ranks_at_rfa.csv")
    rk = rk[rk.season == t].set_index("player_id")
    rfa["july_rank"] = rfa.player_id.map(rk.redraft_rank)
    rfa["posrank"] = rfa.groupby("pos").july_rank.rank(method="first")
    rfa["value"] = 1 + rfa.pos.map(lpos).fillna(lam) * rfa.exp_por0.fillna(0)
    committed = contracts + tag_cost
    for r in rfa.itertuples():
        committed[r.original_owner] = committed.get(r.original_owner, 0) + r.start
    preds = []
    for r in rfa.sort_values("july_rank").itertuples():
        ratio = next(x for k, x in Auction.RFA_RATIO if (r.posrank if pd.notna(r.posrank) else 999) <= k)
        top_room = max(300 - committed[o] for o in owners if o != r.original_owner)
        price = float(max(r.start, min(round(r.value * ratio), top_room)))
        committed[r.original_owner] += r.final - r.start          # the real outcome carries forward
        preds.append(dict(player=r.player, owner=r.original_owner, start=r.start, actual=r.final,
                          predicted=price, value=round(r.value), richest_other=round(top_room)))
    rfa_pred = pd.DataFrame(preds)

    # --- Auction ---------------------------------------------------------------------------------------------
    ra = pd.read_csv(PROCESSED / "ranks_at_auction.csv")
    ra = ra[(ra.season == t) & ra.redraft_rank.notna()].copy()
    exp = ev.predict(ra.pos, ra.redraft_rank, 0)
    ra["pts"] = exp.points.to_numpy()
    ra["games"] = exp.games.to_numpy() if "games" in exp else np.nan
    ra["base"] = (1 + ra.pos.map(lpos).fillna(lam) * exp.por.fillna(0).to_numpy()).round()
    ra = ra.set_index("player_id")
    room = {o: 300 - float(kept[kept.owner == o].salary.sum()) for o in owners}
    need = {o: ROSTER - int((kept.owner == o).sum()) for o in owners}
    roster = {o: [i for i in kept[kept.owner == o].player_id if i in ra.index] for o in owners}
    pool = ra[~ra.index.isin(kept.player_id)].sort_values("base", ascending=False)
    pool = pool[pool.pos.isin(["QB", "RB", "WR", "TE", "K", "DEF"])].head(sum(max(0, n) for n in need.values()) + 40)
    share = spend_share(write=False)
    full = {o: max(0.0, room[o]) for o in owners}
    stop = {o: full[o] * share for o in owners}      # owners stop buying once they've spent ~75% (FAAB reserve);
    spent = {o: 0.0 for o in owners}                 # the buy that crosses it can use all their room (a star)

    def team(ids):
        g = ra.loc[[i for i in ids if i in ra.index], ["pos", "pts", "games"]].rename(columns={"pts": "points"})
        return depth.season_points(depth.from_frame(g), FLOOR)

    bought = {o: [] for o in owners}
    price = {}
    for i, x in pool.iterrows():
        left = {o: need[o] - len(bought[o]) for o in owners}
        active = [o for o in owners if left[o] > 0 and spent[o] < stop[o]]
        cap = {o: full[o] - spent[o] - (left[o] - 1) for o in active}
        cp = sorted(cap.values(), reverse=True) + [1.0, 1.0]
        p = float(max(1.0, min(x.base, cp[1])))
        can = [o for o in active if cap[o] >= p]
        if not can:
            price[i] = 1.0
            continue
        w = max(can, key=lambda o: (team(roster[o] + bought[o] + [i]) - team(roster[o] + bought[o]), cap[o]))
        bought[w].append(i)
        spent[w] += p
        price[i] = p
    sim_sold = pd.Series({i: price[i] for o in owners for i in bought[o]})
    actual = sold.set_index("player_id").salary
    joined = pd.DataFrame({"actual": actual, "predicted": sim_sold.reindex(actual.index).fillna(1.0),
                           "value": ra.base.reindex(actual.index)})
    joined["player"] = sold.set_index("player_id").player
    top_actual = sold.sort_values("salary", ascending=False).head(12)[["player", "salary"]]
    names = {}
    for i in sim_sold.index:
        nm_ = a.loc[a.player_id == i, "player"]
        names[i] = nm_.iloc[0] if len(nm_) else i
    top_sim = sim_sold.sort_values(ascending=False).head(12)
    return dict(
        season=t,
        rfa_actual=float(rfa.final.sum()), rfa_predicted=float(rfa_pred.predicted.sum()), rfa_n=len(rfa),
        rfa_mae=float((rfa_pred.predicted - rfa_pred.actual).abs().mean()),
        tags=float(tag_cost.sum()), contracts=float(contracts.sum()), kept_total=float(kept.salary.sum()),
        room_at_auction=float(sum(max(0, r) for r in room.values())),
        auction_actual=float(sold.salary.sum()), auction_actual_n=len(sold),
        auction_actual_over1=int((sold.salary > 1).sum()),
        auction_sim=float(sim_sold.sum()), auction_sim_n=int(len(sim_sold)), auction_sim_over1=int((sim_sold > 1).sum()),
        value_of_actual_buys=float(joined.value.sum()), price_mae=float((joined.predicted - joined.actual).abs().mean()),
        rfa_detail=rfa_pred, joined=joined, top_actual=top_actual,
        top_sim=[(names.get(i, i), v) for i, v in top_sim.items()],
        team_room=room, team_spend_actual=sold.groupby("owner").salary.sum().reindex(owners).fillna(0).to_dict(),
        team_spend_sim={o: sum(price[i] for i in bought[o]) for o in owners})


def run() -> pd.DataFrame:
    share = spend_share()
    rows, md = [], ["# Offseason simulation back-test", "",
                    f"Owners stop buying once they've spent {share:.0%} of their room (2022-26 average; FAAB reserve); "
                    "the buy that crosses it can use all their room.", ""]
    for t in SEASONS:
        r = season(t)
        rows.append({k: v for k, v in r.items() if not isinstance(v, (pd.DataFrame, dict, list))})
        md += [f"## {t}", "",
               f"- Contracts before designations ${r['contracts']:.0f}; tags ${r['tags']:.0f}; RFAs {r['rfa_n']}: "
               f"actual ${r['rfa_actual']:.0f}, simulated ${r['rfa_predicted']:.0f} (per-player miss ${r['rfa_mae']:.0f}).",
               f"- Kept in total ${r['kept_total']:.0f}; room going into the auction ${r['room_at_auction']:.0f}.",
               f"- Auction: actual ${r['auction_actual']:.0f} on {r['auction_actual_n']} players ({r['auction_actual_over1']} above $1); "
               f"simulated ${r['auction_sim']:.0f} on {r['auction_sim_n']} ({r['auction_sim_over1']} above $1). "
               f"August value of what was actually bought ${r['value_of_actual_buys']:.0f}; per-player miss ${r['price_mae']:.0f}.", "",
               "| RFA | Owner | Actual | Simulated | July value | Richest other room |", "|---|---|---|---|---|---|"]
        md += [f"| {x.player} | {x.owner} | ${x.actual:.0f} | ${x.predicted:.0f} | ${x.value} | ${x.richest_other} |"
               for x in r["rfa_detail"].itertuples()]
        md += ["", "| Top auction prices, actual | | Simulated | |", "|---|---|---|---|"]
        for (pa, sa), (ps, ss) in zip(r["top_actual"].itertuples(index=False), r["top_sim"]):
            md.append(f"| {pa} | ${sa:.0f} | {ps} | ${ss:.0f} |")
        md += ["", "| Team | Room | Spent (actual) | Spent (simulated) |", "|---|---|---|---|"]
        md += [f"| {o} | ${r['team_room'][o]:.0f} | ${r['team_spend_actual'][o]:.0f} | ${r['team_spend_sim'][o]:.0f} |"
               for o in r["team_room"]]
        md.append("")
    df = pd.DataFrame(rows)
    df.to_csv(PROCESSED / "val_offseason_backtest.csv", index=False)
    (PROCESSED / "val_offseason_backtest.md").write_text("\n".join(md) + "\n")
    return df


if __name__ == "__main__":
    print(run().T.to_string())
