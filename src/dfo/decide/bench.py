"""Roster spots: the bench questions the waiver math does not answer on its own.

    PYTHONPATH=src python -m dfo.decide.bench          # decide_bench_w<week>.md / .json
    PYTHONPATH=src python -m dfo.decide.bench fit      # params_handcuff.csv

Added 2026-12-11. Jordan kept working these out by hand in a chat each week (Gainwell taking an active
spot with both IR spots full; Vaki vs Pacheco behind Gibbs; which backups still play after a starter's
news). The waiver model values a bench player only above the free-agent level at his position, which
is right in this league (after Tuesday every free agent is a $0 add until his kickoff), so ordinary
backups add little there. Three things it cannot see are here:

1. IR moves: a player back from injury still on IR, or a player listed Out taking an active spot while
   an IR spot is open (league.yaml: 2 IR spots, Out or IR status required).
2. Dead spots: an injured player on the active roster because IR is full, with his value this season
   (chance of playing each remaining week, projections/injury.py) and in later seasons (prices.csv
   surplus); the waiver card's best free agent for that spot is named.
3. Handcuffs: when a team's lead back misses a game, his backup scores far more than usual, and no
   free agent replaces that. Fit 2021-2025 (232 games a lead back missed, lead = most carries plus
   targets over the previous 4 games): the backup scored 9.8 a game vs 5.0 normally,
   points = 2.69 + 0.164 x lead's points a game + 0.935 x backup's usual points (params_handcuff.csv).
   Value = sum over remaining weeks of P(lead out) x what he would add over your next-best fill.
"""
from __future__ import annotations

import datetime as dt
import json
import sys

import numpy as np
import pandas as pd

from dfo.common import PROCESSED, load_config
from dfo.sources.fetch import nflverse

SEASON = 2026
PARAMS = PROCESSED / "params_handcuff.csv"
OUT = {"Out", "IR", "Reserve", "Suspended", "Doubtful"}


# ---------------------------------------------------------------- fit
def fit() -> pd.DataFrame:
    from dfo.projections import injury
    seasons = range(2021, 2026)
    g = injury.team_games(seasons)
    g = g[g.pos.eq("RB")]
    st = []
    for s in seasons:
        a = pd.read_csv(nflverse("stats_player", f"stats_player_week_{s}.csv"), low_memory=False)
        a = a[a.season_type.eq("REG")] if "season_type" in a else a
        st.append(a[["season", "week", "player_id", "carries", "targets"]])
    g = g.merge(pd.concat(st), on=["season", "week", "player_id"], how="left").fillna({"carries": 0, "targets": 0})
    g["opp"] = g.carries + g.targets
    rows = []
    for (s, t), d in g.groupby(["season", "team"]):
        wks = sorted(d.week.unique())
        for i, w in enumerate(wks[3:], start=3):
            prev = d[d.week.isin(wks[max(0, i - 4):i])]
            share = prev.groupby("player_id").opp.sum().sort_values(ascending=False)
            if len(share) < 2 or share.iloc[0] < 30:
                continue
            lead, h = share.index[0], share.index[1]
            cur = d[d.week == w].set_index("player_id")
            if lead not in cur.index or h not in cur.index or cur.loc[lead, "played"] != 0:
                continue
            rows.append(dict(h_pts=cur.loc[h, "points"], lead_ppg=prev[(prev.player_id == lead) & (prev.played == 1)].points.mean(),
                             h_norm=prev[prev.player_id == h].points.mean()))
    x = pd.DataFrame(rows).dropna()
    A = np.column_stack([np.ones(len(x)), x.lead_ppg, x.h_norm])
    c = np.linalg.lstsq(A, x.h_pts, rcond=None)[0]
    out = pd.DataFrame(dict(term=["intercept", "lead_ppg", "backup_usual"], coef=np.round(c, 3)))
    out["n"], out["fit_on"], out["fit_date"] = len(x), "2021-2025 REG, games the lead RB missed", dt.date.today().isoformat()
    out.to_csv(PARAMS, index=False)
    return out


def handcuff_points(lead_ppg: float, backup_usual: float) -> float:
    c = pd.read_csv(PARAMS).set_index("term").coef
    return float(c["intercept"] + c["lead_ppg"] * lead_ppg + c["backup_usual"] * backup_usual)


# ---------------------------------------------------------------- inputs
def rb_chart(season: int = SEASON) -> pd.DataFrame:
    """Latest depth chart for running backs: team, player_id, depth."""
    d = pd.read_csv(nflverse("depth_charts", f"depth_charts_{season}.csv"), low_memory=False)
    d = d[d.pos_abb.eq("RB")].dropna(subset=["gsis_id"])
    d["dt"] = pd.to_datetime(d.dt, utc=True)
    d = d[d.dt == d.groupby("team").dt.transform("max")]
    d["team"] = d.team.replace({"LAR": "LA", "JAC": "JAX", "WSH": "WAS"})
    return d.rename(columns={"gsis_id": "player_id", "pos_rank": "depth"})[["team", "player_id", "depth"]]


def _roster(owner: str) -> pd.DataFrame:
    ids = pd.read_csv(PROCESSED / "player_ids.csv", dtype=str)[["site_player_id", "canonical_id"]]
    r = pd.read_csv(PROCESSED / "site_rosters.csv").merge(ids, left_on="player_id", right_on="site_player_id", how="left")
    r = r.rename(columns={"player_id": "site_id", "canonical_id": "player_id"})
    return r


def _week_play(pids, weeks, ros: pd.DataFrame) -> pd.DataFrame:
    from dfo.projections.injury import weekly_play
    return weekly_play(pids, weeks, ros.drop_duplicates("player_id").set_index("player_id").availability)


# ---------------------------------------------------------------- the checks
def ir_moves(r: pd.DataFrame, wk: pd.DataFrame) -> list[dict]:
    cfg = load_config("league")["roster"]
    n_ir = int(cfg.get("ir", 2))
    status = r.player_id.map(wk.drop_duplicates("player_id").set_index("player_id").injury_status).fillna(r.injury_status).fillna("")
    on_ir = r.slot.eq("IR")
    out = []
    for _, x in r[on_ir & ~status.isin(OUT | {"IR"})].iterrows():
        out.append(dict(kind="ir", player=x.player, text=f"{x.player} is on IR but no longer listed out "
                         f"({status[_] or 'no status'}): activate him, which opens an IR spot."))
    free = n_ir - int(on_ir.sum())
    eligible = r[~on_ir & status.isin({"Out", "IR"})]
    for _, x in eligible.iterrows():
        if free > 0:
            out.append(dict(kind="ir", player=x.player, text=f"Move {x.player} ({status[_]}) to IR: a spot is open "
                             f"and it frees an active roster spot."))
            free -= 1
    return out


def dead_spots(r: pd.DataFrame, wk: pd.DataFrame, ros: pd.DataFrame, prices: pd.DataFrame, weeks: list[int],
               waiver_best: pd.DataFrame | None) -> list[dict]:
    """Injured players on the active roster because IR is full: what each is worth to you."""
    cfg = load_config("league")["roster"]
    on_ir = r.slot.eq("IR")
    if on_ir.sum() < int(cfg.get("ir", 2)):
        return []
    w = wk.drop_duplicates("player_id").set_index("player_id")
    status = r.player_id.map(w.injury_status).fillna(r.injury_status).fillna("")
    cand = r[~on_ir & status.isin({"Out", "IR"}) & r.player_id.notna()]
    if not len(cand):
        return []
    play = _week_play(cand.player_id, weeks, ros)
    later = prices.drop_duplicates("player_id").set_index("player_id").surplus_2027_29
    out = []
    irn = ", ".join(r[on_ir].player)
    for _, x in cand.iterrows():
        p = play.loc[x.player_id] if x.player_id in play.index else pd.Series(0.0, index=weeks)
        back = next((wk_ for wk_ in weeks if p.get(wk_, 0) >= 0.5), None)
        lv = float(later.get(x.player_id, 0.0))
        when = f"likely back Week {back}" if back else "not expected back this season"
        pend = bool(w.status_pending.get(x.player_id, False)) if "status_pending" in w else False
        if pend:    # the site still shows last game's status (Jordan 2026-12-15)
            ranked = "rank_signal" in w and bool(w.rank_signal.get(x.player_id, False))
            how = ("from his FantasyPros rank against his usual one" if ranked
                   else "at the usual rate after a missed game")
            when = (f"last game's status, no report for Week {weeks[0]} yet; {p.get(weeks[0], 0):.0%} to play "
                    f"Week {weeks[0]} {how}, {when}")
        text = (f"{x.player} ({status[_]}, {when}) is taking an active spot because IR is full ({irn}). "
                f"Later seasons: {'worth keeping' if lv > 0 else 'no surplus value'} (surplus {lv:+.0f} lineup points 2027-29).")
        if waiver_best is not None and len(waiver_best):
            alt = waiver_best[waiver_best["drop"].eq(x.player_id)]
            if len(alt):
                a = alt.iloc[0]
                text += (f" Best use of the spot: add {a.add_player} ({a.add_pos}), net ${a.net_payout:+.2f}." if a.net_payout > 0.25
                         else " No free agent is worth more than keeping him (the waiver card's best for his spot nets "
                              f"${a.net_payout:+.2f}).")
        out.append(dict(kind="dead", player=x.player, text=text, back=back, later=lv))
    return out


def handcuffs(owner: str, r: pd.DataFrame, wk: pd.DataFrame, ros: pd.DataFrame, weeks: list[int]) -> list[dict]:
    """Backups to your lead running backs: what each would add in the weeks his lead misses."""
    from dfo.decide.waivers import _weights
    from dfo.valuation.ours import waiver_weekly
    chart = rb_chart()
    w = wk.drop_duplicates("player_id").set_index("player_id")
    rr = ros.drop_duplicates("player_id").set_index("player_id")
    mine = set(r[r.owner == owner].player_id.dropna())
    leads = chart[(chart.depth == 1) & chart.player_id.isin(mine)]
    if not len(leads):
        return []
    level = float(waiver_weekly().get("RB", 0.0))
    my_rb = rr[rr.index.isin(mine) & rr.pos.eq("RB")]
    w_now, _ = _weights(owner)
    owners = r.dropna(subset=["player_id"]).set_index("player_id").owner
    out = []
    for _, L in leads.iterrows():
        h = chart[(chart.team == L.team) & (chart.depth == 2)]
        if not len(h) or L.player_id not in rr.index:
            continue
        hid = h.player_id.iloc[0]
        lead_rate = float(rr.loc[L.player_id, "ros_ppg"])
        usual = float(rr.loc[hid, "ros_ppg"]) if hid in rr.index else 3.0
        hpts = handcuff_points(lead_rate, usual)
        # next-best fill: your best other running back not starting, or the free-agent level
        others = my_rb[~my_rb.index.isin([L.player_id, hid])].ros_ppg.sort_values(ascending=False)
        n_start = int(load_config("league")["roster"]["starters"].get("RB", 2)) + 1    # RB slots and the flex
        fill = max(level, float(others.iloc[n_start - 1]) if len(others) >= n_start else level)
        p_play = _week_play([L.player_id], weeks, ros).iloc[0]
        if weeks and L.player_id in w.index and "play_prob" in w:
            p_play[weeks[0]] = float(w.loc[L.player_id, "play_prob"])
        gain = float(sum((1 - p_play[x]) * max(0.0, hpts - fill) for x in weeks))
        holder = owners.get(hid, "")
        name = w.player.get(hid) if hid in w.index else (rr.player.get(hid) if hid in rr.index else hid)
        lead = rr.loc[L.player_id, "player"]
        where = "on your roster" if holder == owner else (f"on {holder}'s roster" if isinstance(holder, str) and holder else "a free agent")
        text = (f"{name} backs up {lead} ({L.team}): if {lead} misses a game, {name} projects about {hpts:.1f} "
                f"(vs {usual:.1f} usually; your next-best fill {fill:.1f}). Rest of season he adds {gain:.1f} lineup points "
                f"(${w_now * gain:.2f}); {where}.")
        if holder == owner or gain >= 0.5:           # yours (what he is worth keeping) or worth a look
            out.append(dict(kind="handcuff", player=name, lead=lead, text=text, gain=round(gain, 1), holder=holder or "free agent"))
    return out


def run(owner: str = "Jordan") -> dict:
    wk = pd.read_csv(PROCESSED / "proj_week.csv")
    ros = pd.read_csv(PROCESSED / "proj_ros.csv")
    prices = pd.read_csv(PROCESSED / "prices.csv")
    week = int(wk.week.iloc[0])
    weeks = list(range(week, 19))
    r = _roster(owner)
    mine = r[r.owner == owner]
    wf = PROCESSED / f"decide_waivers_w{week}_all.csv"
    waiver_all = pd.read_csv(wf) if wf.exists() else None
    items = ir_moves(mine, wk) + dead_spots(mine, wk, ros, prices, weeks, waiver_all) + handcuffs(owner, r, wk, ros, weeks)
    res = dict(week=week, owner=owner, items=items, made_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               rosters_as_of=str(r.as_of.iloc[0]) if "as_of" in r else "")
    (PROCESSED / f"decide_bench_w{week}.json").write_text(json.dumps(res, indent=1, default=str))
    md = [f"# Roster spots, Week {week} ({owner})", "", f"Rosters as of {res['rosters_as_of']}.", ""]
    md += [f"- {x['text']}" for x in items] or ["- Nothing to change: IR is used well and no handcuff is worth a move."]
    (PROCESSED / f"decide_bench_w{week}.md").write_text("\n".join(md))
    print("\n".join(md))
    return res


if __name__ == "__main__":
    import warnings
    warnings.filterwarnings("ignore")
    if sys.argv[1:2] == ["fit"]:
        print(fit().to_string())
    else:
        run()
