"""Value and price for every rostered player and every ranked free agent.

    PYTHONPATH=src python -m dfo.valuation.prices      # writes data/processed/prices.csv

Units: league dollars at auction prices, fit to the 2020-2025 auctions (auction.fit_market). All
money rounds to whole dollars at the end.

Two replacement levels, by when a player would have to be replaced (principle P11):
  this season   the next startable player (first non-starter league-wide): waivers are thin with
                18-man rosters, so mid-tier starters are not freely available in season
  later seasons the level the auction prices imply: owners pay nothing for points up to it, since
                that production goes for $1-2 every August (QB +100, TE +40, WR +30, RB +25 over
                the structural level, last fit 2026-10-30)
Each has its own fitted price per point, both fit to the same auction prices.

Season $   rest of this season: expected points over replacement x price per point. The current-season
           salary is not subtracted: it is owed whether he is kept or cut (100% current-year dead
           cap), and in-season cap buys almost nothing.
Lifetime $ Season $ plus each later contract season through 2029 (value - salary, x 0.88 a year),
           keeping or cutting each offseason, whichever is better (cutting costs the dead cap in
           config/league.yaml), plus the best designation available when the contract ends
           (franchise tag, mid-level extension or RFA at market price).
Units (P15): points for what a player adds, cap dollars only for real cap money.
Cap decisions use lineup points (P16, 2026-11-05): value = expected lineup points over waiver
(lineup_value.py), cost = what the salary normally buys in lineup points (price curve,
owners/grades.py). The market model below stays only as the estimate of what things will cost.
  points_now           points over in-season replacement for the rest of this season
  lineup_<year>        expected lineup points over waiver that season, for a typical team
  norm_<year>          lineup points his salary that season normally buys (seasons under contract)
  surplus_<year>       lineup_<year> - norm_<year>
  surplus_2027_29      the contract's whole later value in lineup points, x0.88 a year, keep or cut
                       each offseason (cutting costs the dead cap at the price curve's points per $),
                       plus the best designation when it ends
  auction_cost_<year>  cap $: what that production would cost at that August's auction (market model)
  cap_saved_<year>     cap $: auction cost minus his salary, seasons under contract (market lens only)
  por_market_<year>    points over the market-implied level (what the auction prices; the simulator's
                       auction clearing uses it)
This season and later seasons are never added together; the dial weights them (P14).

Market $   what this league would pay: what his next season would fetch at the auction
           (1 + price per point x expected points over the market replacement level).
FC reference  FantasyCalc's order (10-team, 1QB, half PPR) within his position, on our dollar
           scale, minus the cost of holding him through 2029. An outside view only: it is not this
           league's price and carries no odds that anyone here would pay it (owner models, Phase 6).
Projections enter after gap calibration (calibrate.py): rest of season and future seasons are
pulled toward their position's startable mean by the measured factor.
"""
from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

from dfo.common import PROCESSED, ROOT, load_config
from dfo.rules.contracts import cut_dead_cap, mle_eligible, money
from dfo.valuation import calibrate, rights
from dfo.valuation.auction import contract_value, haircut, market_params
from dfo.valuation.expected import STREAMED, ExpectedValue

SEASON = 2026
FUTURE = [2027, 2028, 2029]          # horizon: this season and the next three (settings objective)
SNAP = ROOT / "data" / "snapshots"


NEWER_RANKS = (1, 2, 3, 4, 6, 8, 10, 12, 15, 18, 21, 24, 30, 36, 48, 60)


def newer_players(write: bool = True) -> pd.DataFrame:
    """How many players from NFL classes we can't project yet rank at or above each August positional rank.
    `years_ahead` k = 1 for next August (that year's rookies), 2 (two classes), 3. Means over the Augusts
    2021-26 where those classes are all identifiable (first season with a rookie ranking = class year).
    Saved to params_newer_players.csv with the fit date. 2026-12-12 (Jordan: incorporate the rookies)."""
    r = pd.read_csv(PROCESSED / "ranks_at_auction.csv")
    first = r[r.rookie_rank.notna()].groupby("player_id").season.min()
    r = r[r.redraft_rank.notna() & r.pos.isin(["QB", "RB", "WR", "TE"])].copy()
    r["cls"] = r.player_id.map(first)
    r["prk"] = r.groupby(["season", "pos"]).redraft_rank.rank(method="first")
    known = int(first.min()) if len(first) else 9999          # earliest class we can identify
    rows = []
    for k in (1, 2, 3):
        seasons = [s for s in sorted(r.season.unique()) if s - k + 1 >= known]
        for pos in ["QB", "RB", "WR", "TE"]:
            for R in NEWER_RANKS:
                n = [((r.season == s) & (r.pos == pos) & (r.prk <= R) & (r.cls > s - k)).sum() for s in seasons]
                rows.append(dict(years_ahead=k, pos=pos, rank=R, newer=float(np.mean(n)) if n else 0.0,
                                 augusts=len(seasons)))
    out = pd.DataFrame(rows).assign(fit_date=dt.date.today().isoformat())
    if write:
        out.to_csv(PROCESSED / "params_newer_players.csv", index=False)
    return out


def august_rank(pos: pd.Series, rank: pd.Series, k: int, newer: pd.DataFrame | None) -> pd.Series:
    """Our rank among players we project -> expected August rank once newer classes are ranked too:
    the smallest A with A - newer(<= A) >= our rank (newer interpolated between table ranks)."""
    if newer is None or not len(newer):
        return rank
    out = rank.astype(float).copy()
    for p in pos.dropna().unique():
        t = newer[(newer.years_ahead == k) & (newer.pos == p)].sort_values("rank")
        if t.empty:
            continue
        grid = np.arange(1.0, 200.0, 0.1)
        n = np.interp(grid, t["rank"], t.newer, left=0.0, right=float(t.newer.iloc[-1]) * grid[-1] / t["rank"].iloc[-1])
        vet = grid - n                                         # our rank that August rank A corresponds to
        m = (pos == p) & rank.notna()
        out[m] = [grid[min(int(np.searchsorted(np.maximum.accumulate(vet), v)), len(grid) - 1)] for v in rank[m]]
    return out


def caliber_points(pos: pd.Series, points: pd.Series, ev: ExpectedValue, k: int = 0,
                   newer: pd.DataFrame | None = None) -> pd.Series:
    """What an August player of the same caliber is expected to score: rank each player within his
    position by our projection for that season, then take the points the August ranking at that rank
    has historically meant (k = 0 relation). Used for PRICES only; a player's own points stay ours.

    Why (Jordan 2026-12-12, "closer on what a player we think is that caliber should cost"): a year out
    every projection is pulled toward average, and price counts only points above the $1-2 level, so
    pricing the average projection undercounts the price. Back-test 2021-26 (236 auction buys, priced
    from the previous August's dynasty rank, season left out): projections $3,645, caliber $5,100,
    paid $4,793 (analyst_auction_year_ahead_backtest_20261212.csv). Known bias: incoming NFL rookies
    are not in our projections; `newer` (newer_players()) moves each rank down by how many players from
    classes we cannot project yet have ranked above it, k years ahead. K/DEF keep their own points (streamed)."""
    out = points.copy()
    skill = pos.isin(["QB", "RB", "WR", "TE"]) & points.notna()
    if skill.any():
        rank = points[skill].groupby(pos[skill]).rank(ascending=False, method="first")
        rank = august_rank(pos[skill], rank, k, newer)        # rookies we can't project yet rank above some
        out[skill] = ev.predict(pos[skill], rank, 0).points.to_numpy()
    return out


def trajectory(fut: pd.DataFrame) -> pd.DataFrame:
    """Points for 2028-2029: next season's points per game carried forward by the position's aging
    curve (aging.py), times the expected games the projections give for that season. Next season is
    the best-tested horizon; fit separately, the two- and three-year projections jumped around for
    single players (a quarter rose from 2028 to 2029, many past their peak)."""
    from dfo.valuation import aging
    f = fut.copy()
    skill = f.pos.isin(["QB", "RB", "WR", "TE"]) & f.age.notna()
    ppg = f[f"ppg_{FUTURE[0]}"].copy()
    age = f.age + 1                                  # age during next season (ages are as of now)
    for y in FUTURE[1:]:
        ppg = (ppg + aging.delta(f.pos, age)).clip(lower=0)
        age = age + 1
        f.loc[skill, f"ppg_{y}"] = ppg[skill]
        f.loc[skill, f"points_{y}"] = (ppg * f[f"games_{y}"])[skill]
    return f


def rfa_price_per_point() -> dict[str, float]:
    """RFA price per point by position (own position with 20+ past RFAs, else league-wide)."""
    p = pd.read_csv(PROCESSED / "val_rfa_price.csv")
    pooled = float(pd.read_csv(PROCESSED / "val_rfa_overall.csv").rfa_price_per_point.iloc[0])
    out = dict(zip(p.pos, p.used))
    for pos in ["QB", "RB", "WR", "TE", "K", "DEF"]:
        out.setdefault(pos, pooled)
    return out


def _salaries(row) -> list[int]:
    vals = [int(v) for v in str(row.salaries).split()] if isinstance(row.salaries, str) else []
    start = int(row.salary_start_year) if pd.notna(row.salary_start_year) else SEASON
    by_year = {start + i: v for i, v in enumerate(vals)}
    return [by_year.get(y, 0) for y in [SEASON] + FUTURE]


def pin_plans(dplan: pd.DataFrame, base: pd.DataFrame, tags: dict) -> pd.DataFrame:
    """Jordan's own designations from config/owner_plans.yaml replace the model's for those players and
    take their slot (one tag, two RFAs per team per offseason). The model's plan for Gibbs flips on small
    refits (2026-11-17: dropped, which moved his 2027 room by $97); his stated plan does not."""
    f = ROOT / "config" / "owner_plans.yaml"
    if not f.exists():
        return dplan
    import yaml
    cfg = (yaml.safe_load(f.read_text()) or {}).get("Jordan") or {}
    limits = {"tag": 1, "rfa": 2}
    names = base.drop_duplicates("player_id").set_index("player")
    rows = []
    for name, steps in cfg.items():
        if name not in names.index:
            print(f"owner_plans.yaml: {name} is not on a roster; skipped")
            continue
        pid, pos = names.loc[name, "player_id"], names.loc[name, "pos"]
        model = dplan[dplan.player_id == pid]
        dplan = dplan[dplan.player_id != pid]
        for st in steps or []:
            y, t = int(st["offseason"]), str(st["type"]).lower()
            if t == "auction":
                continue
            sal = st.get("salary")
            if sal is None and t == "tag":
                sal = tags.get(y, tags[max(tags)]).get(pos, 0)
            if sal is None and t == "rfa":
                off = PROCESSED / "decide_offseason_2027.csv"
                sal = float(pd.read_csv(off).gibbs_rfa_price.iloc[0]) if off.exists() and "Gibbs" in name else 0
            same = model[(model.offseason == y) & (model.type == t)]
            if len(same) and st.get("salary") is None:   # the model already plans this: keep its row and value
                rows.append(same.iloc[0].to_dict())
                continue
            row = dict(owner="Jordan", player_id=pid, offseason=y, type=t, worth=0.0, path_worth=0.0)   # value not modeled: his call
            for yy in FUTURE:
                row[f"salary_{yy}"] = money(sal) if yy == y else 0
            rows.append(row)
    if not rows:
        return dplan
    pinned = pd.DataFrame(rows)
    for (y, t), g in pinned.groupby(["offseason", "type"]):
        mine = dplan[(dplan.owner == "Jordan") & (dplan.offseason == y) & (dplan.type == t)]
        over = len(mine) + len(g) - limits.get(t, 99)
        if over > 0:   # the pinned players take the slot from the model's lowest-worth picks
            dplan = dplan.drop(mine.sort_values("worth").index[:over])
    return pd.concat([dplan, pinned[dplan.columns]], ignore_index=True)


def tag_costs() -> dict[int, dict[str, int]]:
    t = json.load(open(SNAP / "site" / "latest" / "ft_price_table.json"))["rows"]
    out: dict[int, dict[str, int]] = {}
    for r in t:
        out.setdefault(int(r["season_start_year"]), {})[r["position"]] = int(r["price"])
    last = max(out)
    for y in FUTURE:
        out.setdefault(y, out[last])
    return out


def fantasycalc() -> pd.DataFrame:
    d = json.load(open(SNAP / "market" / "fantasycalc" / "latest.json"))
    rows = [dict(sleeper_id=str(x["player"].get("sleeperId")), fc_value=x["value"], fc_pos=x["player"]["position"])
            for x in d["data"]]
    fc = pd.DataFrame(rows)
    ids = pd.read_csv(PROCESSED / "player_ids.csv", dtype=str)[["sleeper_id", "canonical_id"]].dropna()
    fc = fc.merge(ids, on="sleeper_id", how="left").rename(columns={"canonical_id": "player_id"})
    fc.attrs["as_of"] = d.get("as_of")
    return fc[fc.player_id.notna()].drop_duplicates("player_id")


def build() -> pd.DataFrame:
    from dfo.valuation.lineup_value import load as load_lineup_value
    lv, curve = load_lineup_value()
    shift, lam, lam_struct = market_params()
    from dfo.valuation.auction import lambda_by_pos
    lpos = lambda_by_pos()
    lam_of = lambda pos: pos.map(lpos).fillna(lam) if lpos else lam      # price per point by position
    lam_rfa = rfa_price_per_point()
    h = haircut()
    ev_now = ExpectedValue("auction")                    # structural replacement: this season
    ev = ExpectedValue("auction", shift=shift)           # market replacement: later seasons
    ros = pd.read_csv(PROCESSED / "proj_ros.csv")
    fut = pd.read_csv(PROCESSED / "proj_future.csv")
    # next season's points per game, corrected for the projections' measured age bias
    c = calibrate.age_correction(fut.pos, fut.age + 1)
    fut[f"ppg_{FUTURE[0]}"] = (fut[f"ppg_{FUTURE[0]}"] + c).clip(lower=0)
    fut[f"points_{FUTURE[0]}"] = fut[f"ppg_{FUTURE[0]}"] * fut[f"games_{FUTURE[0]}"]
    fut = trajectory(fut)
    roster = pd.read_csv(PROCESSED / "site_rosters.csv")
    ids = pd.read_csv(PROCESSED / "player_ids.csv", dtype=str)
    roster = roster.merge(ids[["site_player_id", "canonical_id"]].rename(columns={"site_player_id": "player_id",
                                                                                   "canonical_id": "pid"}),
                          on="player_id", how="left")
    roster = roster[roster.pid.notna()].drop_duplicates("pid")

    base = ros[["player_id", "player", "pos", "team", "owner", "ros_ppg", "games_left", "availability"]].copy()
    extra = roster[~roster.pid.isin(base.player_id)][["pid", "player", "pos", "nfl_team", "owner"]].rename(
        columns={"pid": "player_id", "nfl_team": "team"})
    base = pd.concat([base, extra], ignore_index=True)
    base["owner"] = base.player_id.map(roster.set_index("pid").owner).fillna("")

    # ---- this season, rest of season
    skill = base.pos.isin(["QB", "RB", "WR", "TE"])
    ppg = calibrate.shrink(base.ros_ppg, base.pos, "ros")
    season_equiv = ppg * 17 * base.availability.fillna(0.88)          # full-season points at this rate
    share_left = (base.games_left.fillna(0) / 17).clip(0, 1)
    base["por_2026"] = ev_now.por_from_points(base.pos, season_equiv.fillna(0), 0, share_left)
    base["value_2026"] = lam_struct * base.por_2026

    # ---- next three seasons
    f = fut.set_index("player_id")
    newer = newer_players()
    for k, y in enumerate(FUTURE, start=1):
        pts = base.player_id.map(f[f"points_{y}"]) if f"points_{y}" in f else pd.Series(np.nan, index=base.index)
        m = skill & pts.notna()
        pts[m] = calibrate.shrink(pts[m], base.pos[m], f"+{k}")
        base[f"proj_points_{y}"] = pts
        base[f"por_{y}"] = ev.por_from_points(base.pos, pts.fillna(0), k)        # his points: talent
        cal = caliber_points(base.pos, pts, ev, k, newer)
        base[f"por_price_{y}"] = ev.por_from_points(base.pos, cal.fillna(0), k).where(pts.notna(), 0.0)
        base[f"value_{y}"] = lam_of(base.pos) * base[f"por_price_{y}"]        # price: his caliber, his position
        base[f"lineup_{y}"] = lv(base.pos, pts.fillna(0))

    # ---- contracts
    r = roster.set_index("pid")
    sal = base.player_id.map(lambda p: _salaries(r.loc[p]) if p in r.index else [0, 0, 0, 0])
    for i, y in enumerate([SEASON] + FUTURE):
        base[f"salary_{y}"] = sal.map(lambda v: v[i])
    base["acquisition"] = base.player_id.map(r.acquisition)
    base["rights"] = base.player_id.map(r.designation_rights).fillna("")
    tags = tag_costs()

    # designations: each team's plan within its slots (rights.py); a player's rights are worth
    # what his team would actually use on him, discounted to now
    dplan = pin_plans(rights.plan(base, tags, lam_rfa, h, curve), base, tags)
    dplan.to_csv(PROCESSED / "designation_plan.csv", index=False)
    rv_by = {}
    for r in dplan.itertuples():      # each designation's own seasons, discounted to now
        rv_by[r.player_id] = rv_by.get(r.player_id, 0.0) + h ** (FUTURE.index(r.offseason) + 1) * r.worth
    base["designation"] = base.player_id.map(dplan.groupby("player_id").apply(
        lambda g: " then ".join(f"{t} {y}" for t, y in zip(g.type, g.offseason))) if len(dplan) else {}).fillna("")
    lifetime, rights_val, keep_years, hold_cost = [], [], [], []
    for _, x in base.iterrows():
        vals = [float(x[f"lineup_{y}"]) for y in FUTURE]
        sals = [int(x[f"salary_{y}"]) for y in FUTURE]
        end = next((i for i, v in enumerate(sals) if v == 0), len(sals))   # index of first season off contract
        rv = rv_by.get(x.player_id, 0.0)
        # keep or cut each offseason under contract (backward), in lineup points: keeping costs what the
        # salary normally buys; cutting owes the dead cap on what remains, at the curve's points per $
        cont = rv
        for i in reversed(range(end)):
            keep = h ** (i + 1) * (vals[i] - float(curve([x.pos], [sals[i]])[0])) + cont
            dead = cut_dead_cap(sals[i:end])
            cut = -sum(h ** (i + 1 + j) * d * curve.slope for j, d in enumerate(dead))
            cont = max(keep, cut)
        lifetime.append(cont)
        rights_val.append(rv)
        keep_years.append(end)
        # cost to hold him through the horizon: his salaries, then the going auction price
        hold_cost.append(sum(h ** (i + 1) * (sals[i] if i < end else 1 + lpos.get(x.pos, lam) * x[f"por_price_{FUTURE[i]}"])
                             for i in range(len(FUTURE))))
    base["rights_value"] = rights_val
    base["contract_years_left"] = keep_years
    base["lifetime"] = lifetime
    base["hold_cost"] = hold_cost

    # ---- market
    nxt = FUTURE[0]
    base["market_auction"] = 1 + lam_of(base.pos) * base[f"por_price_{nxt}"]
    fc = fantasycalc()
    base = base.merge(fc[["player_id", "fc_value"]], on="player_id", how="left")
    free_value = base.value_2026 + sum(h ** k * base[f"value_{y}"] for k, y in enumerate(FUTURE, start=1))
    # outside reference only: FantasyCalc's order within his position, on our dollar scale, minus the
    # cost of holding him. Not this league's price, and says nothing about whether anyone would buy.
    base["fc_reference"] = np.nan
    for pos, g in base[base.fc_value.notna()].groupby("pos"):
        if len(g) < 8:
            continue
        iso = IsotonicRegression(increasing=True, out_of_bounds="clip").fit(g.fc_value, free_value[g.index])
        base.loc[g.index, "fc_reference"] = iso.predict(g.fc_value) - base.hold_cost[g.index]

    # ---- output: points for this season; points and cap for later seasons (P14, P15)
    base["points_now"] = base.por_2026.round(1)                      # rest of 2026, over in-season replacement
    for y in FUTURE:
        base[f"proj_points_{y}"] = base[f"proj_points_{y}"].round(1)
        base[f"lineup_{y}"] = base[f"lineup_{y}"].round(1)
        base[f"por_market_{y}"] = base[f"por_{y}"].round(1)          # price lens: the sim's auction clearing
        on = base[f"salary_{y}"] > 0
        base[f"norm_{y}"] = np.where(on, curve(base.pos, base[f"salary_{y}"]), np.nan).round(1)
        base[f"surplus_{y}"] = (base[f"lineup_{y}"] - base[f"norm_{y}"]).round(1)
        base[f"auction_cost_{y}"] = base[f"value_{y}"]                # what that production costs in August
        base[f"cap_saved_{y}"] = np.where(on, base[f"value_{y}"] - base[f"salary_{y}"], np.nan)
    base["surplus_2027_29"] = base.lifetime.round(1)
    base["rights_value"] = base.rights_value.round(1)
    for c in ["value_2026", "market_auction", "fc_reference"] + \
             [f"auction_cost_{y}" for y in FUTURE] + [f"cap_saved_{y}" for y in FUTURE]:
        base[c] = base[c].map(lambda v: money(v) if pd.notna(v) else v)
    # internal only: this season converted at the in-season auction rate, for the FantasyCalc reference map
    base = base.rename(columns={"value_2026": "_season_auction_equiv"})
    stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    base["fantasycalc_as_of"] = fc.attrs.get("as_of")
    base["made_at"] = stamp
    cols = (["player_id", "player", "pos", "team", "owner", "points_now", "surplus_2027_29"]
            + [c for y in FUTURE for c in (f"proj_points_{y}", f"lineup_{y}", f"salary_{y}", f"norm_{y}",
                                           f"surplus_{y}", f"auction_cost_{y}", f"cap_saved_{y}", f"por_market_{y}")]
            + ["salary_2026", "contract_years_left", "rights", "designation", "rights_value", "market_auction", "fc_reference",
               "fc_value", "_season_auction_equiv", "fantasycalc_as_of", "made_at"])
    out = base[cols].sort_values(["points_now", "surplus_2027_29"], ascending=False)
    out.to_csv(PROCESSED / "prices.csv", index=False)
    return out


if __name__ == "__main__":
    import warnings
    warnings.filterwarnings("ignore")
    p = build()
    print(p[p.owner == "Jordan"].drop(columns=["fantasycalc_as_of", "made_at", "rights"]).to_string(index=False))
