"""Offseason plan scenarios: which designations to make, played through next August's auction.

    PYTHONPATH=src python -m dfo.decide.offseason      # decide_offseason_2027.md / .csv

Question: which set of designations (RFA match, tag, let go) gives the best team and payout?
Each scenario is played through, player by player:
1. Every other team follows its likely plan (decide/owner_plans.py: how owners have behaved, Jordan's
   corrections first). Everyone not kept is the auction pool. An RFA not matched signs with the team
   with the most room that can bid; a skipped tag goes to the auction.
2. Auction prices: each pool player's market price (prices.csv auction_cost, the league's past auctions)
   scaled so the money spent equals the room the league has for the players it will roster; $50+
   players never below their market price.
3. Jordan buys the set of players that adds the most to his best lineup within his room. A team over
   the cap (allowed only through RFA matches) is locked out and takes $0 leftovers after the auction.
4. The other teams then buy in price order: each player goes to the team he helps most that can pay.
5. Every team's 2027 strength is its best lineup (projected points) plus rookies; the future
   simulator turns the ten strengths into expected payout. 2028-29 come from the three-year outlook
   with the same designations (a matched RFA can be tagged the year after; a tagged player cannot be
   designated the year after).
"""
from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

from dfo.common import PROCESSED, load_config
from dfo.decide.outlook import Outlook
from dfo.sim import future as F

Y = 2027
ROSTER = 18
ME = "Jordan"
SLOTS = dict(F.SLOTS)


def _lineup(pts: dict[str, list], repl: dict[str, float]) -> float:
    """Season points by position, with byes and injuries (sim/depth.py; same rule as future.lineup_points).
    Entries are (points, games); bare points fall back to the old best-starters rule."""
    from dfo.sim import depth
    if any(isinstance(x, tuple) for v in pts.values() for x in v):
        return depth.season_points(pts, repl)
    total, spare = 0.0, []
    for pos, k in SLOTS.items():
        v = sorted(pts.get(pos, ()), reverse=True)
        top = v[:k] + [repl[pos]] * (k - len(v[:k]))
        total += sum(max(x, repl[pos]) for x in top)
        if pos in F.FLEX_POS and len(v) > k:
            spare.append(v[k])
    return total + max(spare + [max(repl[p] for p in F.FLEX_POS)])


class Auction:
    def __init__(self, outlook: Outlook | None = None):
        self.o = outlook or Outlook()
        self.p = self.o.prices.set_index("player_id")
        self.repl = self.o.repl
        self.owners = sorted(x for x in self.p.owner.dropna().unique() if x)
        self.name = self.p.player

    # final RFA price / auction model value by positional rank (101 RFAs 2020-2026, val_rfa_backtest.csv)
    RFA_RATIO = [(3, 1.45), (6, 1.17), (12, 1.26), (24, 1.45), (999, 1.34)]

    def order_value(self, pid: str) -> float:
        """RFA bidding order (ESPN's next-season ranking; until it is out, Jordan 2026-11-13: dynasty
        rankings): FantasyCalc's overall dynasty value, then the model's market value."""
        if not hasattr(self, "_fc"):
            from dfo.valuation.prices import fantasycalc
            fc = fantasycalc()
            self._fc = fc.set_index("player_id").fc_value
            self.order_source = f"FantasyCalc dynasty values as of {fc.attrs.get('as_of')}"
        return float(self._fc.get(pid, 0.0)) * 1000 + float(self.p.auction_cost_2027.get(pid, 0) or 0)

    def play(self, keep: dict[str, float], jordan_rfa: dict[str, bool] | None = None, star_premium: float = 1.0,
             not_available: tuple[str, ...] = (), rng: np.random.Generator | None = None,
             rfa_price: dict[str, float] | None = None, rfa_scale: float = 1.0, stars_at_market: float = 0.0) -> dict:
        """`keep`: Jordan's tagged players -> tag cost. `jordan_rfa`: his RFAs -> match (True) or not.
        Other owners follow decide/owner_plans.py (Jordan's corrections first).

        RFA phase, one player at a time in ranking order (ESPN's; until it is out, dynasty value:
        order_value), bids sealed. While bidding runs, a team's cap carries its contracts,
        dead money, traded cap, rookie salaries for picks owned, its tags, and each of its pending RFAs
        at the opening bid only; each RFA settled raises it to his final price. The winning bid is what
        a player of his rank has gone for (final / model value by positional rank, history), never more
        than the richest other team's room at that moment. The original owner matches (Jordan by
        `jordan_rfa`; others with their historical chance, drawn with `rng`) or the player signs with
        that team. A match may go over the cap. `rfa_price` fixes chosen RFAs' winning bids (scenario
        grid, e.g. Gibbs at $60/$85/$110/$135); the opening bid always comes from the stored salary."""
        from dfo.decide.owner_plans import predict
        from dfo.rules.contracts import rfa_starting_bid
        jordan_rfa = jordan_rfa or {}
        p = self.p.copy()
        sal = p[f"salary_{Y}"].fillna(0).copy()
        owner_of = p.owner.copy()
        committed = {o: self.o.cap0.get(o, {}).get(Y, 0.0) for o in self.owners}
        for i in self.o.planned[Y]:                            # drop the value-based plan for everyone
            o = p.owner.get(i)
            if o in committed:
                committed[o] -= sal[i]
                sal[i] = 0.0
        for i, s in keep.items():
            sal[i] = s
            committed[ME] += s
        if not hasattr(self, "_plans"):
            self._plans = predict(exclude_owner=ME)
        plans = self._plans[self._plans.player_id.isin(sal.index)]
        for r in plans[plans.action == "tag"].itertuples():   # tags are set before RFA bidding
            if (rng.random() < r.p_keep) if rng is not None else (r.p_keep >= 0.5):
                sal[r.player_id] = r.expected_price
                committed[r.owner] += r.expected_price
        rfas = [(r.player_id, r.owner, float(r.p_keep)) for r in plans[plans.action == "RFA"].itertuples()]
        rfas += [(i, ME, 1.0 if m else 0.0) for i, m in jordan_rfa.items()]
        pts = p[f"proj_points_{Y}"]
        posrank = pts.groupby(p.pos).rank(ascending=False)
        start = {i: rfa_starting_bid(int(p.salary_2026.get(i, 0) or 0)) for i, _, _ in rfas}
        check_opening_bids(start, p.salary_2026)
        rfa_price = rfa_price or {}
        for i, o, _ in rfas:
            committed[o] += start[i]
        rfa_paid, rfa_winner = {}, {}
        # league.yaml designations.rfa.match_requires_under_cap (Jordan 2026-11-24): a team over the cap
        # before a match (contracts, tags, earlier settled matches; its unsettled RFAs not counted) cannot match
        need_under = load_config("league")["designations"]["rfa"].get("match_requires_under_cap", False)
        pending = {o: sum(start[i] for i, oo, _ in rfas if oo == o) for o in self.owners}
        self.blocked_matches = []
        self.rfa_trace = []
        for i, o, pk in sorted(rfas, key=lambda x: -self.order_value(x[0])):
            pending[o] -= start[i]
            if need_under and committed[o] - start[i] - pending[o] > 300:
                pk = 0.0                                       # cannot match: he goes to the top bidder
                self.blocked_matches.append(i)
            market = float(p.auction_cost_2027.get(i, 1) or 1)
            ratio = next(x for k, x in self.RFA_RATIO if posrank.get(i, 999) <= k) * rfa_scale
            if rng is not None:
                ratio *= float(np.exp(rng.normal(0, 0.15)))
            # Jordan doesn't bid on other owners' RFAs unless a plan says so (2026-12-13: as the richest team he
            # was made to win McCaffrey for $103 in plans that kept cap room)
            others = [b for b in self.owners if b != o and b != ME]
            bidder = max(others, key=lambda b: 300 - committed[b])
            top_room = 300 - committed[bidder]
            price = float(max(start[i], min(round(market * ratio), top_room)))
            if top_room < start[i]:
                price = float(start[i])                        # nobody can bid: kept at the opening price
            if i in rfa_price:
                price = float(max(start[i], rfa_price[i]))     # scenario: this winning bid
            kept = (rng.random() < pk) if (rng is not None and o != ME and pk > 0) else (pk >= 0.5)
            self.rfa_trace.append(dict(player=self.name[i], owner=o, salary_2026=int(p.salary_2026.get(i, 0) or 0),
                                       opening_bid=start[i], model_value=market, ratio=round(ratio, 2),
                                       top_bidder=bidder, top_bidder_room=round(top_room), price=price,
                                       kept=bool(kept or top_room < start[i])))
            rfa_paid[i] = price
            if kept or top_room < start[i]:
                committed[o] += price - start[i]
                sal[i] = price
            else:
                committed[o] -= start[i]
                committed[bidder] += price
                sal[i] = price
                owner_of[i] = bidder
                rfa_winner[i] = bidder
        # each team's rookies (its 2027 picks) are roster players too (valuation/rookies.py)
        rk_of = {}
        for o in self.owners:
            own_o = [(int(r.draft_year), int(r.round)) for r in self.o.picks[self.o.picks.owner == o].itertuples()]
            rk_of[o] = [(r.pos, float(r.points), r.games) for r in self.o._rookie_frame(o, own_o, Y).itertuples()]
        roster = {o: [i for i in p.index[(owner_of == o) & (sal > 0)] if pd.notna(pts[i])] for o in self.owners}
        nrk = {o: len(rk_of.get(o, [])) for o in self.owners}                  # rookies take roster spots
        room = {o: 300 - committed[o] - max(0, ROSTER - len(roster[o]) - nrk[o]) for o in self.owners}
        held = set(itertools.chain.from_iterable(roster.values()))
        pool = p[(~p.index.isin(held)) & pts.notna() & p.pos.isin(list(SLOTS))].copy()
        pool = pool[~pool.index.isin(list(not_available))]       # sensitivity: kept by their teams after all
        pool["base"] = pool.auction_cost_2027.fillna(1).clip(lower=1).astype(float)
        pool.loc[pool.base >= 50, "base"] *= star_premium          # sensitivity: stars go for more
        pool = pool.sort_values(["base", f"proj_points_{Y}"], ascending=False)
        spots = sum(max(0, ROSTER - len(r) - nrk[o]) for o, r in roster.items())
        # Prices are set player by player by the money of the teams that can bid (Jordan 2026-12-03: a star's
        # price is set by the two teams with the most room, not by league money spread over open spots).
        # Each player sells at his market price (prices.csv), at most what the second-richest team that
        # still needs players can pay; money that runs short squeezes the players sold later (cheaper),
        # never the stars first. The old rule scaled every sub-$50 player by league money / market prices.
        pool["price"] = pool.base.round()
        from dfo.sim.depth import default_games
        dg = default_games()
        gms = p[f"games_{Y}"] if f"games_{Y}" in p else pd.Series(np.nan, index=p.index)
        gm = {i: (float(gms[i]) if pd.notna(gms.get(i)) and gms.get(i) > 0 else dg.get(p.pos[i])) for i in p.index}
        _by_pos = lambda ids: {pos: [(float(pts[i]), gm[i]) for i in ids if p.pos[i] == pos] for pos in SLOTS}

        def by_pos(ids, o=None):
            d = _by_pos(ids)
            for pos, pt, g in rk_of.get(o, []):
                d.setdefault(pos, []).append((pt, g))
            return d
        # other owners spend ~75% of their room at the auction and hold the rest for FAAB (its budget is the
        # remaining cap; params_auction_spend_share.csv, 2022-26). Back-test 2025-26 (sim/offseason_backtest).
        from dfo.sim.offseason_backtest import spend_share
        share = spend_share(write=False)
        # 2026-12-13: they stop buying once they've spent that share, but the buy that crosses it can use all
        # their room (a star): back-test $954 vs $935 (2025), $757 vs $746 (2026).
        budget = {o: max(0.0, room[o]) + max(0, ROSTER - len(roster[o]) - nrk[o]) if room[o] >= 0 else 0.0
                  for o in self.owners}
        stop = {o: (max(0.0, room[o]) * share if o != ME else np.inf) for o in self.owners}
        spent_o = {o: 0.0 for o in self.owners}
        bought = {o: [] for o in self.owners}
        avail = list(pool.index[: spots + 40])
        price = pool.price.to_dict()

        def can_pay(exclude=(ME,)):
            need = {o: ROSTER - len(roster[o]) - nrk[o] - len(bought[o]) for o in self.owners}
            return sorted([budget[o] - (need[o] - 1) for o in self.owners
                           if o not in exclude and need[o] > 0 and spent_o[o] < stop[o]], reverse=True) + [1.0, 1.0]

        def richest(exclude=(ME,)):
            return max(can_pay(exclude)[0], 1.0)

        # Jordan only has to outbid the richest other team for each player
        cap0 = richest()

        def gain(o, i, extra=()):
            ids = roster[o] + bought[o] + list(extra)
            # purchases are explicit here, so every team's empty or weak slots take the $0 leftovers after
            # the auction (2026-12-03: crediting auction-level players free to any team with $0+ of room
            # made a $1 swing in room worth ~150 points)
            r = self.o.locked_repl
            return _lineup(by_pos(ids + [i], o), r) - _lineup(by_pos(ids, o), r)

        # What each player clears at with the other teams' money alone. Jordan pays that, not the market
        # price: 2026-12-13 (Jordan: tagging Hubbard "insane") he paid full market price for players the
        # money-short auction leaves for $1, so going over the cap (free $1 adds) beat having room.
        clear, bud1, bo1, sp1 = {}, dict(budget), {o: [] for o in self.owners}, {o: 0.0 for o in self.owners}
        for i in avail:
            need = {o: ROSTER - len(roster[o]) - nrk[o] - len(bo1[o]) for o in self.owners}
            act = [o for o in self.owners if o != ME and need[o] > 0 and sp1[o] < stop[o]]
            cp = sorted([bud1[o] - (need[o] - 1) for o in act], reverse=True) + [1.0, 1.0]
            pr = float(max(1.0, min(price[i], cp[1])))
            can = [o for o in act if bud1[o] - (need[o] - 1) >= pr]
            if not can:
                clear[i] = 1.0                                   # unsold: a $1 add after the auction
                continue
            w = max(can, key=lambda o: (gain(o, i, bo1[o]), bud1[o]))
            bo1[w].append(i)
            bud1[w] -= pr
            sp1[w] += pr
            clear[i] = pr
        jprice = {i: float(min(price[i], max(1.0, cap0 + 1), clear.get(i, 1.0))) for i in avail}
        if stars_at_market:                                     # sensitivity (Jordan 2026-12-12: no RB1 has gone
            for i in avail:                                     # under ~$68): players worth $X+ cost Jordan market
                if price[i] >= stars_at_market:
                    jprice[i] = float(price[i])

        # Jordan first: the set that adds most to his lineup within budget (greedy by points per dollar,
        # then by points, keeping the better; then single upgrades)
        if budget[ME] > 0:
            def fill(rule):
                got, left, need = [], budget[ME], max(0, ROSTER - len(roster[ME]) - nrk[ME])
                while need > 0:
                    cands = [(gain(ME, i, got), i) for i in avail if i not in got and jprice[i] <= left - (need - 1)]
                    cands = [(g, i) for g, i in cands if g > 0.5]
                    if not cands:
                        break
                    g, i = max(cands, key=(lambda c: c[0] / jprice[c[1]]) if rule == "ratio" else (lambda c: c[0]))
                    got.append(i)
                    left -= jprice[i]
                    need -= 1
                return got
            value = lambda got: _lineup(by_pos(roster[ME] + got, ME), self.o.locked_repl)
            best = max((fill("ratio"), fill("points")), key=value)
            improved = True
            while improved:
                improved = False
                spent = sum(jprice[i] for i in best)
                need_after = max(0, ROSTER - len(roster[ME]) - nrk[ME] - len(best))
                for out_i in list(best):
                    for in_i in avail:
                        if in_i in best or jprice[in_i] - jprice[out_i] > budget[ME] - spent - need_after:
                            continue
                        trial = [x for x in best if x != out_i] + [in_i]
                        if value(trial) > value(best) + 0.5:
                            best, improved = trial, True
                            break
                    if improved:
                        break
            bought[ME] = best
            for i in best:
                price[i] = jprice[i]
            budget[ME] -= sum(price[i] for i in best)
            avail = [i for i in avail if i not in best]
        # everyone else, in price order
        left_over = []
        for i in avail:
            need = {o: ROSTER - len(roster[o]) - nrk[o] - len(bought[o]) for o in self.owners}
            second = can_pay()[1]                                # the second-highest bid sets the price
            price[i] = float(max(1.0, min(price[i], second)))
            can = [o for o in self.owners if o != ME and need[o] > 0 and spent_o[o] < stop[o]
                   and budget[o] - (need[o] - 1) >= price[i]]
            if not can:
                left_over.append(i)
                continue
            w = max(can, key=lambda o: (gain(o, i), budget[o]))
            bought[w].append(i)
            budget[w] -= price[i]
            spent_o[w] += price[i]
        left_over += [i for i in pool.index[spots + 40:]]
        # what a locked-out team can still add for $0 (outlook.locked_out_levels): the best leftovers by position
        lo = pd.DataFrame({"pos": p.pos.reindex(left_over).to_numpy(), "pts": pts.reindex(left_over).to_numpy()}).dropna()
        leftover_levels = {pos: float(g.pts.nlargest(3).mean()) for pos, g in lo.groupby("pos")}
        # after the auction: $0 leftovers, best first, teams in order of need (locked-out teams included)
        free = {o: [] for o in self.owners}
        for o in sorted(self.owners, key=lambda o: -(ROSTER - len(roster[o]) - nrk[o] - len(bought[o]))):
            while len(roster[o]) + nrk[o] + len(bought[o]) + len(free[o]) < ROSTER and left_over:
                g = [(gain(o, i, free[o]), float(pts[i]), i) for i in left_over[:60]]
                _, _, i = max(g)
                free[o].append(i)
                left_over.remove(i)
        rows = []
        for o in self.owners:
            ids = roster[o] + bought[o] + free[o]
            own = [(int(r.draft_year), int(r.round)) for r in self.o.picks[self.o.picks.owner == o].itertuples()]
            r = self.o.locked_repl
            with_rk = _lineup(by_pos(ids, o), r)
            vets = _lineup(by_pos(ids), r)
            rows.append(dict(owner=o, room=round(room[o]), lineup=round(vets, 1), rookies=round(with_rk - vets, 1)))
        t = pd.DataFrame(rows)
        t["strength"] = t.lineup + t.rookies
        nm = lambda ids: ", ".join(f"{self.name[i]} (${int(price.get(i, 0))})" if i in price and i in bought[ME]
                                   else str(self.name[i]) for i in ids)
        sold_ids = [i for o in self.owners for i in bought[o]]
        pool["price"] = pd.Series(price).reindex(pool.index).fillna(pool.price)
        f = sum(price[i] for i in sold_ids) / max(1.0, float(pool.base.reindex(sold_ids).sum()))
        return dict(teams=t, price_factor=round(f, 2), jordan_room=round(room[ME]), rfa_paid=rfa_paid,
                    rfa_winner=rfa_winner, leftover_levels=leftover_levels,
                    richest_other_room=round(max(room[o] for o in self.owners if o != ME)),
                    jordan_bought=nm(bought[ME]), jordan_free=nm(free[ME]),
                    jordan_spent=int(sum(price[i] for i in bought[ME])),
                    rosters={o: dict(kept=list(roster[o]), bought=list(bought[o]), free=list(free[o])) for o in self.owners},
                    paid={i: float(price[i]) for o in self.owners for i in bought[o]},
                    salary_2027={i: float(sal[i]) for o in self.owners for i in roster[o]},
                    rookies={o: list(rk_of.get(o, [])) for o in self.owners},
                    prices=pool[["player", "pos", f"proj_points_{Y}", "base", "price"]].head(60))


def check_opening_bids(start: dict, salary_2026: pd.Series) -> None:
    """Every RFA opening bid must be the league rule applied to the stored 2026 contract salary
    (Jordan 2026-12-03). An owner's guess at the final price is never a salary or a floor."""
    from dfo.rules.contracts import rfa_starting_bid
    bad = {i: (b, salary_2026.get(i)) for i, b in start.items()
           if pd.isna(salary_2026.get(i)) or b != rfa_starting_bid(int(salary_2026.get(i) or 0))}
    if bad:
        raise ValueError(f"RFA opening bids not built from the stored salary: {bad}")


def locked_out_levels(a: "Auction | None" = None) -> pd.DataFrame:
    """Season points of the best $0 leftovers by position after the 2027 auction (mean of the top 3 left
    unsold, Jordan's plan, likely path): what a team over the cap can still add. Written to
    locked_out_levels.csv for the outlook."""
    a = a or Auction()
    p = a.p
    keep = {}
    for r in pd.read_csv(PROCESSED / "designation_plan.csv").query("owner == @ME and offseason == @Y").itertuples():
        if r.type == "tag":
            keep[r.player_id] = float(r.salary_2027)
    rfa = {r.player_id: True for r in pd.read_csv(PROCESSED / "designation_plan.csv")
           .query("owner == @ME and offseason == @Y and type == 'rfa'").itertuples()}
    r = a.play(keep, rfa)
    lv = r["leftover_levels"]
    out = pd.DataFrame([dict(pos=k, points=round(v, 1)) for k, v in sorted(lv.items())])
    # what lifting a weak slot from the leftovers to the auction replacement level costs: players sold
    # between the two levels, $ paid per point above the leftovers (future.floor_and_fill)
    pr = r["prices"].rename(columns={f"proj_points_{Y}": "pts"})
    pr = pr[pr.pos.isin(list(lv)) & pr.pos.isin(["QB", "RB", "WR", "TE"])]
    lo, hi = pr.pos.map(lv), pr.pos.map(a.repl)
    mid = pr[(pr.pts > lo) & (pr.pts <= hi)]
    gain = float((mid.pts - mid.pos.map(lv)).sum())
    # at market prices (base): what Jordan pays when he buys early, as in Auction.play; late-auction
    # bargains are not counted on
    out["fill_cost_per_point"] = round(float(mid.base.sum()) / gain, 3) if gain > 0 else None
    out["fill_players"] = len(mid)
    out["made_at"] = pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")
    out["source"] = "decide.offseason auction, likely path, Jordan's plan; top 3 unsold by position"
    out.to_csv(PROCESSED / "locked_out_levels.csv", index=False)
    return out


def scenarios(draws: int = 16) -> pd.DataFrame:
    """Jordan's options for Gibbs (RFA: match or not; his price comes out of the bidding) and Lamb (tag
    or not). Each scenario: the likely path, and `draws` paths with other owners' matches and every RFA's
    winning bid drawn around history."""
    o = Outlook()
    a = Auction(o)
    locked_out_levels(a)
    # 2026-12-12: rebuild the outlook after the levels are rewritten. Built before, Jordan's 2028-29 used
    # the old fill cost ($0.339, Dec 3) while every other team (F.strengths) used the new one ($0.231),
    # which cut all four plans' 2028-29 payouts by ~$60 in the 12-12 06:17 run (252 vs 316 for one plan).
    o = Outlook()
    a.o = o
    assert abs(o.fill_cost - F.fill_cost()) < 1e-9 and o.locked_repl == F.locked_levels(o.repl), \
        "plan outlook and league strengths must use the same fill cost and leftover levels"
    p = a.p
    gid = p.index[p.player == "Jahmyr Gibbs"][0]
    lid = p.index[p.player == "CeeDee Lamb"][0]
    tag = float(p.loc[lid, f"salary_{Y}"])
    base = F.strengths()
    cases = [("Tag Lamb + match Gibbs", {lid: tag}, {gid: True}, True, True),
             ("Match Gibbs, Lamb to the auction", {}, {gid: True}, True, False),
             ("Tag Lamb, let Gibbs go", {lid: tag}, {gid: False}, False, True),
             ("Let both go", {}, {gid: False}, False, False)]
    rows = []

    def payout(r, later):
        st = base.copy()
        for x in r["teams"].itertuples():
            st.loc[(st.owner == x.owner) & (st.season == Y), "strength"] = x.strength
        for x in later.itertuples():
            if x.season > Y:
                st.loc[(st.owner == ME) & (st.season == x.season), "strength"] = x.strength
        return F.odds(st, n=6000).query("owner == @ME").set_index("season")

    for label, keep, rfa_out, gibbs, lamb in cases:
        gone = tuple(i for i, kept in ((gid, gibbs), (lid, lamb)) if not kept)
        later = o.team(ME, remove=gone)
        r = a.play(keep, rfa_out)
        od = payout(r, later)
        rng = np.random.default_rng(7)
        draw = [payout(a.play(keep, rfa_out, rng=rng), later).exp_payout[Y] for _ in range(draws)]
        me = r["teams"].set_index("owner").loc[ME]
        gp = [a.play(keep, rfa_out, rng=np.random.default_rng(100 + k))["rfa_paid"].get(gid) for k in range(draws)]
        rows.append(dict(scenario=label, gibbs_rfa_price=r["rfa_paid"].get(gid),
                         gibbs_price_range=f"${int(np.percentile(gp, 10))}-{int(np.percentile(gp, 90))}",
                         gibbs_goes_to=r["rfa_winner"].get(gid, ME), richest_other_room_2027=r["richest_other_room"],
                         room_2027=r["jordan_room"], bought=r["jordan_bought"], spent=r["jordan_spent"],
                         free_after_auction=r["jordan_free"], lineup_2027=me.lineup, strength_2027=me.strength,
                         rank_2027=int((r["teams"].strength > me.strength).sum() + 1),
                         payout_2027=round(od.exp_payout[Y]), p_first_2027=round(od.p_first[Y], 3),
                         p_top4_2027=round(od.p_top4[Y], 3),
                         payout_2027_low=round(np.percentile(draw, 10)), payout_2027_high=round(np.percentile(draw, 90)),
                         payout_2028=round(od.exp_payout[2028]), payout_2029=round(od.exp_payout[2029]),
                         payout_3yr=round(od.exp_payout[Y] + od.exp_payout[2028] + od.exp_payout[2029])))
    out = pd.DataFrame(rows).sort_values("payout_3yr", ascending=False)
    out.insert(0, "made_at", pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"))
    out.to_csv(PROCESSED / "decide_offseason_2027.csv", index=False)
    a.play({lid: tag}, {gid: True})["prices"].to_csv(PROCESSED / "decide_offseason_2027_auction_prices.csv", index=False)
    return out


GIBBS_GRID = (60, 85, 110, 135)


def price_grid(prices: tuple[int, ...] = GIBBS_GRID) -> pd.DataFrame:
    """The four Gibbs/Lamb plans with Gibbs's RFA winning bid fixed at each price (Jordan 2026-12-03: his
    price is a range, not one number; his opening bid is $9 from the stored $8 salary). Likely path; 2027
    payout from the ten simulated strengths, 2028-29 from the outlook."""
    o = Outlook()
    a = Auction(o)
    p = a.p
    gid = p.index[p.player == "Jahmyr Gibbs"][0]
    lid = p.index[p.player == "CeeDee Lamb"][0]
    tag = float(p.loc[lid, f"salary_{Y}"])
    base = F.strengths()
    cases = [("Tag Lamb + match Gibbs", {lid: tag}, {gid: True}, True, True),
             ("Match Gibbs, Lamb to the auction", {}, {gid: True}, True, False),
             ("Tag Lamb, let Gibbs go", {lid: tag}, {gid: False}, False, True),
             ("Let both go", {}, {gid: False}, False, False)]
    rows = []
    for label, keep, rfa_out, gibbs, lamb in cases:
        gone = tuple(i for i, kept in ((gid, gibbs), (lid, lamb)) if not kept)
        later = o.team(ME, remove=gone)
        for gp in prices:
            r = a.play(keep, rfa_out, rfa_price={gid: gp})
            st = base.copy()
            for x in r["teams"].itertuples():
                st.loc[(st.owner == x.owner) & (st.season == Y), "strength"] = x.strength
            for x in later.itertuples():
                if x.season > Y:
                    st.loc[(st.owner == ME) & (st.season == x.season), "strength"] = x.strength
            od = F.odds(st, n=6000).query("owner == @ME").set_index("season")
            me = r["teams"].set_index("owner").loc[ME]
            rows.append(dict(scenario=label, gibbs_price=gp, gibbs_opening_bid=a.rfa_trace[0]["opening_bid"]
                             if a.rfa_trace and a.rfa_trace[0]["player"] == "Jahmyr Gibbs" else None,
                             gibbs_goes_to=r["rfa_winner"].get(gid, ME), room_2027=r["jordan_room"],
                             bought=r["jordan_bought"], spent=r["jordan_spent"], lineup_2027=me.lineup,
                             rank_2027=int((r["teams"].strength > me.strength).sum() + 1),
                             payout_2027=round(od.exp_payout[Y]), p_first_2027=round(od.p_first[Y], 3),
                             payout_2028=round(od.exp_payout[2028]), payout_2029=round(od.exp_payout[2029]),
                             payout_3yr=round(od.exp_payout[Y] + od.exp_payout[2028] + od.exp_payout[2029])))
    out = pd.DataFrame(rows)
    out.insert(0, "made_at", pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"))
    out.to_csv(PROCESSED / "decide_offseason_2027_gibbs_grid.csv", index=False)
    return out


def to_markdown(d: pd.DataFrame) -> str:
    L = ["# 2027 offseason plan scenarios (Jordan)", "", f"Built {d.made_at.iloc[0]}. Expected payout in $; 2028-29 from the three-year outlook.", "",
         "| Scenario | Gibbs price (range) | Room | 2027 lineup | League rank | Payout 2027 (range) | 1st | Top 4 | Payout 2028 | 2029 | Three years |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in d.itertuples():
        L.append(f"| {r.scenario} | ${r.gibbs_rfa_price:.0f} ({r.gibbs_price_range}) | ${r.room_2027} | {r.lineup_2027:.0f} | {r.rank_2027} | ${r.payout_2027} (${r.payout_2027_low}-{r.payout_2027_high}) | {r.p_first_2027:.0%} | "
                 f"{r.p_top4_2027:.0%} | ${r.payout_2028} | ${r.payout_2029} | ${r.payout_3yr} |")
    L += [""]
    for r in d.itertuples():
        L.append(f"- **{r.scenario}:** buys {r.bought or 'nothing'} (${r.spent}); after the auction adds {r.free_after_auction or 'nobody'}.")
    return "\n".join(L)


if __name__ == "__main__":
    import warnings
    warnings.filterwarnings("ignore")
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 150)
    d = scenarios()
    g = price_grid()
    md = to_markdown(d) + "\n\n## Gibbs's RFA price as a range (opening bid $9 from his stored $8 salary)\n\n" + \
        g.pivot(index="scenario", columns="gibbs_price", values="payout_3yr").to_markdown()
    (PROCESSED / "decide_offseason_2027.md").write_text(md)
    print(md)
