"""League history for the page's History tab (Jordan 2026-12-21: search trades and league finishes, see his
own record and others', and compare owners on results, over time).

    PYTHONPATH=src python -m dfo.frontdoor.history     # writes data/frontdoor/history.json

Sources (each named on the page):
  season_results.csv / owner_finishes.csv   finishes 2013-2025 (the league's Historic League Rankings sheet);
                                            net profit in dollars actually paid: today's prize table less
                                            the entry, scaled for earlier seasons (league.yaml payouts.history:
                                            25% 2013-2018, 50% 2019-2023); matches the sheet's profit
  historic_league_info.xlsx                 the league's own career sheet: wins, losses, points, profit,
                                            league ranking (through 2025, as kept by the commissioner)
  owner_season_lineups.csv                  each season's lineup strength rank (points, 2014-2025)
  hist_trade_assets.csv + grades_decisions.csv   every recorded trade with what each side got, and the payout $
                                            each side won or lost from it (docs/metrics.md)
  results_2026.csv                          this season so far (in progress)
"""
from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd

from dfo.common import PROCESSED, ROOT, load_config

OUT = ROOT / "data" / "frontdoor" / "history.json"
SHEET = ROOT / "data" / "raw" / "league" / "historic_league_info.xlsx"
PLAYOFF = {"champion": "Champion", "runner_up": "Runner-up", "semifinal": "Semifinal", "missed": "Missed"}


def _aliases() -> dict:
    o = load_config("owners")["owners"]
    out = {}
    for name, v in o.items():
        out[name] = name
        for a in (v or {}).get("aliases", []) or []:
            out[a] = name
    return out


def payout_scale(season: int, pay: dict) -> float:
    """That season's entry fee and prizes as a share of today's (league.yaml payouts.history)."""
    for h in pay.get("history", []):
        if season >= h["from"] and (h["to"] is None or season <= h["to"]):
            return float(h["scale"])
    return 1.0


def seasons() -> pd.DataFrame:
    s = pd.read_csv(PROCESSED / "season_results.csv")
    pay = load_config("league")["payouts"]
    reg, po, fee = pay["regular_season"], pay["playoffs"], pay["entry_fee"]
    s["prize"] = s.regular_season_finish.map(lambda f: reg.get(int(f), 0)) + \
        s.playoff_result.map({"champion": po.get(1, 0), "runner_up": po.get(2, 0)}).fillna(0)
    s["net"] = s.prize - fee
    s["net_today"] = s.net.astype(int)           # at today's table: compares seasons across eras (rankings)
    # actual dollars: earlier seasons paid today's structure at a fraction (league.yaml payouts.history)
    scale = s.season.map(lambda y: payout_scale(int(y), pay))
    s["prize"] = (s.prize * scale).round().astype(int)
    s["net"] = (s.net * scale).round().astype(int)
    s["entry_fee"] = (fee * scale).round().astype(int)
    lu = pd.read_csv(PROCESSED / "owner_season_lineups.csv")[["season", "owner", "lineup_rank", "lineup_ppg"]]
    s = s.merge(lu, on=["season", "owner"], how="left")
    return s.sort_values(["season", "regular_season_finish"])


def career_sheet() -> list[dict]:
    """The commissioner's own career table (Historic Stats + Historic League Rankings)."""
    al = _aliases()
    st = pd.read_excel(SHEET, "Historic Stats")
    rk = pd.read_excel(SHEET, "Historic League Rankings")
    rk = rk.rename(columns={rk.columns[0]: "Team"})
    keep = {c: c for c in ["Profit", "League Ranking", "Rank Sum"] if c in rk}
    m = st.merge(rk[["Team", *keep]], on="Team", how="left")
    rows = []
    for _, r in m.iterrows():
        if pd.isna(r.Team) or str(r.Team).strip() in ("", "nan"):
            continue
        rows.append(dict(owner=al.get(str(r.Team).strip(), str(r.Team).strip()), wins=int(r.Wins), losses=int(r.Loses),
                         pf=round(float(r["Points For"]), 1), pa=round(float(r["Points Against"]), 1),
                         games=int(r.Wins + r.Loses), trades=int(r["# of Trades"]) if pd.notna(r["# of Trades"]) else None,
                         profit=int(r.Profit) if "Profit" in m and pd.notna(r.get("Profit")) else None,
                         league_rank=int(r["League Ranking"]) if pd.notna(r.get("League Ranking")) else None))
    return rows


def trades() -> list[dict]:
    t = pd.read_csv(PROCESSED / "hist_trade_assets.csv")
    g = pd.read_csv(PROCESSED / "grades_decisions.csv")
    g = g[g.type == "trade"].set_index(["trade_id", "owner"])
    out = []
    for tid, d in t.groupby("trade_id", sort=False):
        date = d.date.dropna().iloc[0] if d.date.notna().any() else ""
        sides = []
        for owner, x in d.groupby("receiver", sort=False):
            got = [f"${int(c)} cap" if k == "cap" else str(a) for a, k, c in zip(x.asset.fillna(""), x.kind, x.cap)]
            grade = g.payout_grade.get((tid, owner)) if (tid, owner) in g.index else None
            sides.append(dict(owner=owner, got=[a for a in got if a],
                              payout=None if grade is None or pd.isna(grade) else int(round(float(grade)))))
        out.append(dict(id=tid, season=int(d.season.iloc[0]), date=date, sides=sides))
    return sorted(out, key=lambda r: (r["season"], r["date"] or "", r["id"]))


def season_2026() -> list[dict]:
    r = pd.read_csv(PROCESSED / "results_2026.csv").dropna(subset=["score_a", "score_b"])
    rows = []
    for side, opp in (("a", "b"), ("b", "a")):
        x = r[["week", f"team_{side}", f"score_{side}", f"score_{opp}"]].copy()
        x.columns = ["week", "owner", "pf", "pa"]
        rows.append(x)
    x = pd.concat(rows)
    x["w"] = (x.pf > x.pa).astype(int)
    x["l"] = (x.pf < x.pa).astype(int)
    s = x.groupby("owner").agg(wins=("w", "sum"), losses=("l", "sum"), pf=("pf", "sum"), pa=("pa", "sum"),
                               weeks=("week", "max")).reset_index()
    s = s.sort_values(["wins", "pf"], ascending=False).reset_index(drop=True)
    s["place"] = np.arange(1, len(s) + 1)
    return [dict(owner=r.owner, wins=int(r.wins), losses=int(r.losses), pf=round(float(r.pf), 1),
                 pa=round(float(r.pa), 1), place=int(r.place), weeks=int(r.weeks)) for r in s.itertuples()]


def build() -> dict:
    s = seasons()
    o = load_config("owners")["owners"]
    pay = load_config("league")["payouts"]
    data = dict(
        made_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        owners=[dict(owner=k, first=(v or {}).get("active", [None])[0], last=(v or {}).get("active", [None, None])[1],
                     team=(v or {}).get("current_team", ""), me=bool((v or {}).get("me"))) for k, v in o.items()],
        prizes=dict(regular_season=pay["regular_season"], playoffs=pay["playoffs"], entry_fee=pay["entry_fee"],
                    history=pay.get("history", [])),
        seasons=[dict(season=int(r.season), owner=r.owner, finish=int(r.regular_season_finish),
                      playoff=PLAYOFF.get(r.playoff_result, r.playoff_result), prize=int(r.prize), net=int(r.net), fee=int(r.entry_fee), net_today=int(r.net_today),
                      lineup_rank=None if pd.isna(r.lineup_rank) else int(r.lineup_rank),
                      lineup_ppg=None if pd.isna(r.lineup_ppg) else round(float(r.lineup_ppg), 1))
                 for r in s.itertuples()],
        career_sheet=career_sheet(),
        trades=trades(),
        current=dict(season=2026, standings=season_2026()),
        sources=dict(
            seasons="Historic League Rankings sheet (historic_league_info.xlsx), 2013-2025; net profit in the "
                    "dollars actually paid: today's prize table less the entry, at 25% of today's for 2013-2018 and "
                    "50% for 2019-2023 (league.yaml payouts.history)",
            career_sheet="the league's own career table (Historic Stats, Historic League Rankings), through 2025",
            lineup="lineup strength rank by season, 2014-2025 (owner_season_lineups.csv)",
            trades="hist_trade_assets.csv (old system archive and the league site); the 2017 season's trades are "
                   "not in the records; payout $ won or lost per side from grades_decisions.csv (docs/metrics.md), "
                   "graded once at least two seasons have played out",
            current="2026 weekly results so far (results_2026.csv)"),
    )
    return data


def main() -> None:
    d = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(d, separators=(",", ":"), ensure_ascii=False))
    print(f"history.json: {len(d['seasons'])} owner-seasons, {len(d['trades'])} trades, "
          f"{len(d['career_sheet'])} career rows, {OUT.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
