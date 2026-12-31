"""Scheduled engine runs (Phase 8): one command per job, safe to run unattended.

    PYTHONPATH=src python -m dfo.run daily       # every morning
    PYTHONPATH=src python -m dfo.run waivers     # Monday night, after the last game
    PYTHONPATH=src python -m dfo.run lineup      # game-day mornings (Thursday, Sunday, Monday)

Each step runs in order; a step whose source is down is skipped with a warning and the committed copy
kept (dfo.tolerant); any other failure stops the job so a broken run never overwrites good outputs
with partial ones. Every run appends a line to data/processed/run_log.csv: job, step, status, seconds,
time. The calendar decides which modules run (design section 8): the trade search and deadline posture
in Weeks 10-14, waivers in Weeks 1-18, start/sit in Weeks 1-18.
"""
from __future__ import annotations

import datetime as dt
import runpy
import sys
import time
import traceback

import pandas as pd

from dfo.common import PROCESSED
from dfo.sources.fetch import SourceUnavailable

DEADLINE_WEEKS = range(10, 15)
def _clinch() -> float:
    from dfo.common import load_config
    return float(load_config("settings").get("playoffs", {}).get("clinch_p_top4", 0.995))
PLAYOFF_PREP_WEEKS = range(10, 19)
PLAYOFF_DRAFT_WEEKS = range(10, 21)      # through the draft after Week 18


def _p_top4(owner: str = "Jordan") -> float:
    """His chance of a playoff spot in the daily season simulation (sim_2026.csv)."""
    try:
        s = pd.read_csv(PROCESSED / "sim_2026.csv").set_index("owner")
        return float(s.p_top4[owner])
    except Exception:
        return 0.0
SEASON_WEEKS = range(1, 19)


def _week() -> int:
    try:
        return int(pd.read_csv(PROCESSED / "proj_week.csv").week.iloc[0])
    except Exception:
        return 0


def _step(module: str, *args: str) -> tuple[str, str]:
    argv = sys.argv
    sys.argv = [module, *args]
    try:
        runpy.run_module(module, run_name="__main__", alter_sys=True)
        return "ok", ""
    except SourceUnavailable as e:
        print(f"::warning::{module} skipped, source unavailable ({e})")
        return "skipped: source down", str(e)
    except SystemExit as e:
        return ("ok", "") if not e.code else ("failed", f"exit {e.code}")
    finally:
        sys.argv = argv


def plan(job: str) -> list[tuple]:
    # the week's FantasyPros ranks (DynastyProcess mirror's history) before the projections that use them;
    # until 2026-11-25 this ran only by hand, so from Week 11 every projection ran without ranks unnoticed
    refresh = [("dfo.ingest.site",), ("dfo.scoring", "2026"), ("dfo.projections.ecr_history",), ("dfo.projections.current",),
               ("dfo.projections.scorecard",)]    # how last week's projections did (Data tab), 2026-11-25
    if job == "daily":
        # waivers too: after Tuesday's claims, free agents are added any time, so the card must follow the roster
        steps = refresh + [("dfo.sim.dial",), ("dfo.sim.future",), ("dfo.decide.lineup",), ("dfo.decide.waivers",), ("dfo.decide.bench",)]
        steps += [("dfo.decide.deadline",)] if _week() in DEADLINE_WEEKS else []
        # the league playoffs: the adds card while Jordan can still make them; the playoff draft (optimal
        # rivals, ~4 min) only once he has clinched a spot (Jordan 2026-12-31: no need to run it otherwise)
        p4 = _p_top4()
        steps += [("dfo.decide.playoffs",)] if _week() in PLAYOFF_PREP_WEEKS and p4 > 0 else []
        steps += [("dfo.decide.playoffs", "--optimal")] if _week() in PLAYOFF_DRAFT_WEEKS and p4 >= _clinch() else []
        steps += [("dfo.frontdoor.playoff_draft",)]
        return steps + [("dfo.frontdoor.views",), ("dfo.frontdoor.pack",), ("dfo.frontdoor.export",)]
    if job == "playoffs":
        # on demand from the Playoffs tab (Jordan 2026-12-31): the playoff draft sims whether or not he has clinched
        return refresh + [("dfo.sim.dial",), ("dfo.decide.playoffs",), ("dfo.decide.playoffs", "--optimal"),
                          ("dfo.frontdoor.playoff_draft",), ("dfo.frontdoor.export",)]
    if job == "waivers":
        return refresh + [("dfo.decide.waivers",), ("dfo.decide.bench",), ("dfo.frontdoor.export",)]
    if job == "lineup":
        return refresh + [("dfo.decide.lineup",)]
    if job == "gameday":
        # before kickoff windows (after inactives): new statuses, the lineup with its fallbacks, the bench and
        # free agents who still play, then the page. Odds and trades keep the morning run's (2026-12-11).
        return refresh + [("dfo.decide.lineup",), ("dfo.decide.waivers",), ("dfo.decide.bench",), ("dfo.frontdoor.pack",),
                          ("dfo.frontdoor.export",)]
    if job == "trades":
        # weekly: re-fit valuation (prices, parameters) before searching for trades
        return refresh + [("dfo.valuation.build",), ("dfo.sim.dial",), ("dfo.sim.future",), ("dfo.decide.owner_plans",),
                          ("dfo.decide.trade_search", "--top", "6", "--sims", "3000"), ("dfo.frontdoor.views",),
                          ("dfo.frontdoor.pack",), ("dfo.frontdoor.export",)]
    raise SystemExit(f"unknown job {job!r}: daily, waivers, lineup, gameday, trades, playoffs")


def main(job: str) -> int:
    log = PROCESSED / "run_log.csv"
    rows, failed = [], False
    for step in plan(job):
        t0 = time.time()
        try:
            status, note = _step(*step)
        except Exception:
            status, note = "failed", traceback.format_exc(limit=3).strip().splitlines()[-1]
        rows.append(dict(time=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), job=job,
                         step=" ".join(step), status=status, seconds=round(time.time() - t0), note=note[:200]))
        print(f"[{status}] {' '.join(step)} ({rows[-1]['seconds']}s) {note[:120]}", flush=True)
        if status == "failed":
            failed = True
            break
    old = pd.read_csv(log) if log.exists() else pd.DataFrame()
    pd.concat([old, pd.DataFrame(rows)], ignore_index=True).tail(2000).to_csv(log, index=False)
    return 1 if failed else 0


if __name__ == "__main__":
    import warnings
    warnings.filterwarnings("ignore")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "daily"))
