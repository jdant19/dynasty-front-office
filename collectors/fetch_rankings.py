"""Collector: FantasyPros' weekly consensus ranks for the coming week, read directly from FantasyPros on
GitHub's servers (Jordan 2026-12-13). The DynastyProcess copy the projections use stops updating around 4am
Central on Sunday, so it never carries the inactive lists; the game-day runs dispatch this job just after
them. PFF is read separately through Jordan's own browser (a supplement; see docs/frontdoor.md).

Half PPR for RB, WR and TE (QB, K and DST have no PPR variant), from the `ecrData` object each rankings page
carries. Written in the DynastyProcess file's columns (fantasypros_id, player_name, page_pos, ecr, sd, r2p_pts,
scrape_date, plus week) to data/snapshots/rankings/fantasypros/<UTC stamp>.csv and latest.csv; each fetch is
logged in data/snapshots/rankings/fetch_log.csv. Standard library only; never fails the job.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "snapshots" / "rankings"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

FP_WEEKLY = {
    "QB": "https://www.fantasypros.com/nfl/rankings/qb.php",
    "RB": "https://www.fantasypros.com/nfl/rankings/half-point-ppr-rb.php",
    "WR": "https://www.fantasypros.com/nfl/rankings/half-point-ppr-wr.php",
    "TE": "https://www.fantasypros.com/nfl/rankings/half-point-ppr-te.php",
    "K": "https://www.fantasypros.com/nfl/rankings/k.php",
    "DST": "https://www.fantasypros.com/nfl/rankings/dst.php",
}
FIELDS = ["fantasypros_id", "player_name", "page_pos", "team", "ecr", "sd", "r2p_pts", "rank_min", "rank_max",
          "week", "year", "scoring", "last_updated", "scrape_date"]


def get(url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


def ecr_data(html: str) -> dict | None:
    m = re.search(r"var\s+ecrData\s*=\s*(\{.*?\});\s*\n", html, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def fantasypros(now: str) -> tuple[list[dict], list[dict]]:
    rows, log = [], []
    for pos, url in FP_WEEKLY.items():
        status, html = get(url)
        d = ecr_data(html) if status == 200 else None
        players = (d or {}).get("players") or []
        log.append({"as_of": now, "source": "fantasypros", "pos": pos, "status": status, "rows": len(players),
                    "week": (d or {}).get("week", ""), "last_updated": (d or {}).get("last_updated", ""), "note":
                    "" if players else ("no ecrData on the page" if status == 200 else "HTTP error")})
        if status == 200 and not players:
            print(f"{pos}: page read but no ecrData players; keys seen: {sorted((d or {}).keys())[:20]}")
        for p in players:
            rows.append({"fantasypros_id": p.get("player_id", ""), "player_name": p.get("player_name", ""),
                         "page_pos": pos, "team": p.get("player_team_id", ""), "ecr": p.get("rank_ecr", ""),
                         "sd": p.get("rank_std", ""), "r2p_pts": p.get("r2p_pts", ""),
                         "rank_min": p.get("rank_min", ""), "rank_max": p.get("rank_max", ""),
                         "week": d.get("week", ""), "year": d.get("year", ""), "scoring": d.get("scoring", ""),
                         "last_updated": d.get("last_updated", ""), "scrape_date": now})
    return rows, log


def main() -> int:
    t = dt.datetime.now(dt.timezone.utc)
    now = t.isoformat(timespec="seconds")
    rows, log = fantasypros(now)
    if rows:
        d = OUT / "fantasypros"
        d.mkdir(parents=True, exist_ok=True)
        stamp = f"{t:%Y-%m-%dT%H%MZ}"
        for path in (d / f"{stamp}.csv", d / "latest.csv"):
            with path.open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=FIELDS)
                w.writeheader()
                w.writerows(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    lf = OUT / "fetch_log.csv"
    new = not lf.exists()
    with lf.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["as_of", "source", "pos", "status", "rows", "week", "last_updated", "note"])
        if new:
            w.writeheader()
        w.writerows(log)
    for r in log:
        print(f"{r['source']} {r['pos']}: HTTP {r['status']}, {r['rows']} rows, week {r['week']}, "
              f"updated {r['last_updated']} {r['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
