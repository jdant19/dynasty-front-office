"""Recover weekly FantasyPros rankings for seasons the DynastyProcess database does not hold yet
(2025 onward) from the git history of DynastyProcess's fp_latest_weekly.csv.

For each NFL week, the last version committed before that week's Sunday is used.
Writes data/processed/ecr_weekly_recent.csv (same columns as ecr_weekly.csv).
"""
from __future__ import annotations

import io
import subprocess

import pandas as pd

from dfo.common import PROCESSED
from dfo.projections.ecr import PAGE_POS, TEAM_NICK, _week_calendar
from dfo.sources.fetch import CACHE

REPO = CACHE / "dynastyprocess"
FILE = "files/fp_latest_weekly.csv"


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout


def commits(since: str = "2025-08-01") -> pd.DataFrame:
    """Every committed version of the weekly file: sha and commit time (Central, naive). The mirror's refresh
    (sources/fetch.py) keeps one commit, so the history is fetched back first when it is missing (the late-news
    rule and the timing back-test read it; 2026-12-15 a refresh had cut it to one commit)."""
    if len(_git("log", "--format=%H", "--", FILE).split()) < 20:
        subprocess.run(["git", "-C", str(REPO), "fetch", "-q", f"--shallow-since={since}", "origin"], check=False)
    c = [l.split() for l in _git("log", f"--since={since}", "--format=%H %cI", "--", FILE).splitlines()]
    c = pd.DataFrame(c, columns=["sha", "when"])
    c["when"] = pd.to_datetime(c.when, utc=True).dt.tz_convert("America/Chicago").dt.tz_localize(None)
    return c


def _raw_version(sha: str, season: int, week: int) -> pd.DataFrame:
    """One committed version of the weekly ranks, in this repo's position names."""
    raw = pd.read_csv(io.StringIO(_git("show", f"{sha}:{FILE}")), low_memory=False)
    if "page_pos" in raw:          # current schema
        raw = raw.rename(columns={"fantasypros_id": "id", "player_name": "player"})
        raw["pos"] = raw.page_pos.replace({"DST": "DEF"})
    else:                          # older schema, same as db_fpecr
        raw = raw[raw.page_type.isin(PAGE_POS)].copy()
        raw["pos"] = raw.page_type.map(PAGE_POS)
    raw = raw[raw.pos.isin(["QB", "RB", "WR", "TE", "K", "DEF"])].copy()
    raw["season"], raw["week"] = season, week
    raw["fp_proj"] = pd.to_numeric(raw.get("r2p_pts"), errors="coerce") if "r2p_pts" in raw else float("nan")
    return raw


def _to_players(raw: pd.DataFrame) -> pd.DataFrame:
    """Map FantasyPros ids to canonical player ids (defenses by team nickname)."""
    raw["id"] = pd.to_numeric(raw.id, errors="coerce")
    raw["scrape_date"] = pd.to_datetime(raw.scrape_date)
    ids = pd.read_csv(PROCESSED / "player_ids.csv", dtype=str)
    fp = ids[ids.fantasypros_id.notna()][["fantasypros_id", "canonical_id"]]
    fp["fantasypros_id"] = fp.fantasypros_id.astype(float).astype(int)
    off = raw[raw.pos != "DEF"].merge(fp, left_on="id", right_on="fantasypros_id", how="inner")
    off["player_id"] = off.canonical_id
    dst = raw[raw.pos == "DEF"].copy()
    dst["player_id"] = "DEF-" + dst.player.map(
        lambda p: next((v for k, v in TEAM_NICK.items() if k in str(p)), None)).astype(str)
    out = pd.concat([off, dst[dst.player_id != "DEF-None"]], ignore_index=True)
    return out.rename(columns={"sd": "ecr_sd"})[["season", "week", "player_id", "pos", "ecr", "ecr_sd", "scrape_date", "fp_proj"]]


FRESH = PROCESSED.parent / "snapshots" / "rankings" / "fantasypros" / "latest.csv"


def _fresh_version(season: int, week: int, after: pd.Timestamp | None) -> pd.DataFrame | None:
    """FantasyPros' ranks read directly by the collector (collectors/fetch_rankings.py), when they are for this
    week and newer than the DynastyProcess version chosen (after: Central, naive). None otherwise."""
    if not FRESH.exists():
        return None
    raw = pd.read_csv(FRESH, low_memory=False)
    if not len(raw) or "week" not in raw:
        return None
    wk = pd.to_numeric(raw.week, errors="coerce")
    yr = pd.to_numeric(raw.get("year"), errors="coerce")
    raw = raw[(wk == week) & (yr.isna() | (yr == season))].copy()
    made = pd.to_datetime(raw.scrape_date, utc=True).dt.tz_convert("America/Chicago").dt.tz_localize(None)
    if len(raw) < 200 or (after is not None and made.max() <= after):
        return None
    raw = raw.rename(columns={"fantasypros_id": "id", "player_name": "player"})
    raw["pos"] = raw.page_pos.replace({"DST": "DEF"})
    raw = raw[raw.pos.isin(["QB", "RB", "WR", "TE", "K", "DEF"])].copy()
    raw["season"], raw["week"] = season, week
    raw["fp_proj"] = pd.to_numeric(raw.get("r2p_pts"), errors="coerce")
    raw["scrape_date"] = made.dt.date.astype(str)
    return raw


def build(since: str = "2025-08-01") -> pd.DataFrame:
    from dfo.sources.fetch import dynastyprocess
    dynastyprocess()   # clone the mirror if this machine has none (a fresh CI cache), else refresh it
    subprocess.run(["git", "-C", str(REPO), "fetch", "-q", f"--shallow-since={since}", "origin"], check=False)
    commits_ = commits(since)
    cal = _week_calendar()
    cal = cal[cal.season >= int(since[:4])]
    frames = []
    for _, wk in cal.iterrows():
        sunday = wk.first_game + pd.Timedelta(days=(6 - wk.first_game.weekday()) % 7)
        # finished weeks: the last version before Sunday (what the back-tests were fit on); the coming week:
        # the newest version, up to Sunday's first kickoff (a Sunday-morning version beats Saturday's,
        # val_ecr_timing.csv, Jordan 2026-12-13)
        today = pd.Timestamp.now(tz="America/Chicago").tz_localize(None).normalize()
        live = wk.last_game >= today          # the week still has games to play (Monday night included)
        cands = commits_[commits_.when < (sunday + pd.Timedelta(hours=11) if live else sunday)]
        if not len(cands) or cands.when.max() < sunday - pd.Timedelta(days=7):
            continue
        pick = cands.sort_values("when").iloc[-1]
        fresh = _fresh_version(int(wk.season), int(wk.week), pick.when) if live else None
        frames.append(fresh if fresh is not None else _raw_version(pick.sha, int(wk.season), int(wk.week)))
        if fresh is not None:
            print(f"Week {int(wk.week)}: FantasyPros read directly at {fresh.scrape_date.iloc[0]} "
                  f"(newer than the mirror's {pick.when:%Y-%m-%d %H:%M} Central)")
    out = _to_players(pd.concat(frames, ignore_index=True))
    out.to_csv(PROCESSED / "ecr_weekly_recent.csv", index=False)
    return out


if __name__ == "__main__":
    e = build()
    print(len(e), "rows"); print(e.groupby(["season", "pos"]).week.nunique().unstack())
