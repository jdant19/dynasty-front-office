"""A team's season points with byes and injuries, so bench depth has value (Jordan 2026-12-12: "if you are
simulating the season this should become apparent to fill bye weeks and possible injuries").

Each week of the 18-week regular season (league.yaml regular_season_weeks 1-18; the playoffs follow the NFL's)
a player is available with probability a = games / 18: his projected NFL games (proj_future, which already
expects missed games) over 18 weeks, so his bye is included. A healthy starter alone scores his projection.
Each week the best available players start (QB, RB x2, WR x3, TE, FLEX from RB/WR/TE, K, DEF); an empty slot
takes the floor (the waiver/leftover level, always available). Availability is independent across players,
which makes the expectation exact without simulating: for each position, a pass in order of points per game
gives each player's chance of starting and the distribution of the next player in line for the FLEX.
K and DEF are streamed (always available). With every player always available this equals the old rule:
best starters' season points, empty slots at the floor.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from dfo.common import PROCESSED

WEEKS = 18
SLOTS = {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "K": 1, "DEF": 1}
FLEX_POS = ("RB", "WR", "TE")
STREAMED = ("K", "DEF")
_DEFAULT_GAMES: dict[str, float] | None = None


def default_games() -> dict[str, float]:
    """Median projected games of startable players (proj_future, >100 points), by position."""
    global _DEFAULT_GAMES
    if _DEFAULT_GAMES is None:
        try:
            f = pd.read_csv(PROCESSED / "proj_future.csv")
            y = sorted(int(c.split("_")[1]) for c in f.columns if c.startswith("games_"))[0]
            g = f[f[f"points_{y}"] > 100]
            _DEFAULT_GAMES = g.groupby("pos")[f"games_{y}"].median().round(1).to_dict()
        except Exception:
            _DEFAULT_GAMES = {}
        for pos, v in {"QB": 13.7, "RB": 14.0, "WR": 15.0, "TE": 14.8}.items():
            _DEFAULT_GAMES.setdefault(pos, v)
    return _DEFAULT_GAMES


def _position(players: list[tuple[float, float]], k: int, floor_wk: float, streamed: bool):
    """Expected weekly points from k starters, and the distribution (values, probs) of the next in line."""
    rows = []
    for pts, games in players:
        if pts is None or not np.isfinite(pts) or pts <= 0:
            continue
        if streamed:
            rows.append((pts / WEEKS, 1.0))
            continue
        g = games if games and np.isfinite(games) and games > 0 else None
        if g is None:
            rows.append((pts / 17.0, 17.0 / WEEKS))       # unknown games: 17 games, bye only
        else:
            rows.append((pts / g, min(1.0, g / WEEKS)))
    rows = [r for r in rows if r[0] > floor_wk]
    rows.sort(reverse=True)
    dist = np.zeros(k + 2)
    dist[0] = 1.0                                          # P(c players above are available), c capped k+1
    starters, nxt_v, nxt_p = 0.0, [], []
    for ppg, a in rows:
        starters += ppg * a * dist[:k].sum()
        nxt_v.append(ppg)
        nxt_p.append(a * dist[k])
        new = dist * (1 - a)
        new[1:] += dist[:-1] * a
        new[-1] += dist[-1] * a
        dist = new
    starters += floor_wk * sum(dist[c] * (k - c) for c in range(k))
    nxt_v.append(floor_wk)
    nxt_p.append(1.0 - sum(nxt_p))
    return starters, np.array(nxt_v), np.clip(np.array(nxt_p), 0, 1)


def _exp_max(dists: list[tuple[np.ndarray, np.ndarray]]) -> float:
    vals = np.unique(np.concatenate([v for v, _ in dists]))
    cdf = np.ones(len(vals))
    for v, p in dists:
        cdf *= np.array([p[v <= x].sum() for x in vals])
    pmf = np.diff(np.concatenate([[0.0], cdf]))
    return float((vals * pmf).sum())


def season_points(by_pos: dict[str, list[tuple[float, float]]], floor: dict[str, float]) -> float:
    """by_pos: position -> [(season points, projected games)]; floor: position -> season points of the
    always-available fill-in (an empty slot all season scores exactly the floor)."""
    total, nxt = 0.0, []
    for pos, k in SLOTS.items():
        f = float(floor.get(pos, 0.0)) / WEEKS
        s, v, p = _position(by_pos.get(pos, []), k, f, pos in STREAMED)
        total += s
        if pos in FLEX_POS:
            nxt.append((v, p))
    return WEEKS * (total + _exp_max(nxt))


def from_frame(players: pd.DataFrame) -> dict[str, list[tuple[float, float]]]:
    """players: columns pos, points, optional games -> by_pos."""
    dg = default_games()
    out: dict[str, list[tuple[float, float]]] = {}
    games = players["games"] if "games" in players else pd.Series(np.nan, index=players.index)
    for pos, pts, g in zip(players.pos, players.points, games):
        if pd.isna(pts):
            continue
        g = float(g) if pd.notna(g) and g > 0 else dg.get(pos)
        out.setdefault(pos, []).append((float(pts), g))
    return out
