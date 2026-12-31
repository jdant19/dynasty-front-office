"""League playoffs: keeps, the seed-order draft, and total points through the Super Bowl.

For the four teams in a simulated season, in seed order:
  keep   each keeps his own players (rosters as they stand; trades and waivers to come are not modeled)
  draft  a straight draft in seed order (the regular-season champion first) from every player not on
         a playoff roster, free agents included; each pick is the player who adds the most expected
         playoff points to that team's starting lineup; rounds continue while anyone gains
  score  each starter's points over his NFL team's playoff games (NFL bracket from nfl.py, same sim),
         a draw per game from history, a game missed at the regular injury rate; no bench
Highest total wins $200, second $100 (config/league.yaml). Injured starters score 0 here; the league
substitutes the next player on the NFL depth chart, so this understates the bottom of a team's range.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from dfo.common import PROCESSED, load_config
from dfo.sim import nfl
from dfo.sim.outcomes import Pools, absence
from dfo.valuation import calibrate


def player_table(moves: dict[str, str] | None = None, inputs: dict | None = None) -> pd.DataFrame:
    from dfo.sim.season import apply_moves, rosters_now
    inputs = inputs or {}
    ros = inputs.get("ros")
    ros = pd.read_csv(PROCESSED / "proj_ros.csv") if ros is None else ros.copy()
    ros["rate"] = calibrate.shrink(ros.ros_ppg, ros.pos, "ros").clip(lower=0)
    roster = inputs.get("roster")
    roster = apply_moves(rosters_now() if roster is None else roster, moves)
    owner = roster.dropna(subset=["pid"]).drop_duplicates("pid").set_index("pid").owner
    t = ros[["player_id", "player", "pos", "team", "rate"]].copy()
    t["owner"] = t.player_id.map(owner).fillna("")
    t["team"] = t.team.replace({"LAR": "LA", "JAC": "JAX", "WSH": "WAS"})
    ab = absence()
    t["avail"] = t.pos.map(lambda p: 1 - ab.get(p, (0.0, 0.0))[0] / (1 + ab.get(p, (0.0, 0.0))[0]
                                                                         - ab.get(p, (0.0, 0.0))[1]))
    return t


def _slots():
    lg = load_config("league")["roster"]
    return [(p, k) for p, k in lg["starters"].items() if p != "FLEX"], lg["starters"].get("FLEX", 0), set(lg["flex_eligible"])


def _best_lineup(idx: list[int], v: np.ndarray, pos: np.ndarray) -> tuple[float, list[int]]:
    fixed, n_flex, flex_pos = _slots_cache
    order = sorted(idx, key=lambda i: -v[i])
    used, total = [], 0.0
    for p, k in fixed:
        pick = [i for i in order if pos[i] == p][:k]
        used += pick
        total += sum(v[i] for i in pick)
    flex = [i for i in order if pos[i] in flex_pos and i not in used][:n_flex]
    return total + sum(v[i] for i in flex), used + flex


_slots_cache = None


KDEF_WAIT_MIN = 1.0   # kdef_last: a team takes K/DEF once no other pick adds this many points


def draft(seeds: tuple[str, ...], players: pd.DataFrame, exp_games: dict[str, float],
          rule: str | dict | None = None, log: list | None = None,
          force: dict[str, list[str]] | None = None) -> dict[str, list]:
    """Starting lineups (player row positions) after keeps and the seed-order draft.

    rule "greedy": each pick is the player who adds the most expected points now. That takes a kicker or
    defense in the first rounds (an empty slot gains his whole value), which no sensible drafter does.
    rule "next_available" (config/settings.yaml playoffs.draft_rule picks the default): each pick is the
    player whose gain now most exceeds the gain from the best player at his position likely left at that
    team's next turn (each other team that would gain from that position takes one first). Positions that
    run deep (K, DEF) wait. Rounds continue while anyone gains, so a team that still gains always gets
    another turn; the order of picks changes, not how many.
    rule "kdef_last": next_available, except that kickers and defenses are taken only once no other pick
    adds KDEF_WAIT_MIN points: how owners here draft (Jordan, 2026-12-31: K/DEF go at the end).
    rule may be a dict {team: rule}; teams not in it use the default.
    Picks: a team drafts while a pick adds points, which is the league's "just enough to fill the 10
    starters after keeps" with each team keeping only the players the draft will not beat (Jordan, 2026-12-31).
    log, if given, receives one dict per pick: round, pick, team, row, gain.
    force: {team: [player_id, ...]}: that team's next picks, in order, whatever the rule says (to price
    a pick choice); an entry "pos:QB" is the best available at that position for that team.)"""
    global _slots_cache
    _slots_cache = _slots_cache or _slots()
    default = load_config("settings").get("playoffs", {}).get("draft_rule", "greedy")
    rules = {o: (rule.get(o, default) if isinstance(rule, dict) else (rule or default)) for o in seeds}
    fixed, n_flex, _ = _slots_cache
    n_slots = sum(k for _, k in fixed) + n_flex
    v = (players.rate * players.avail * players.team.map(exp_games).fillna(0)).to_numpy()
    pos = players.pos.to_numpy()
    owner = players.owner.to_numpy()
    rosters = {o: list(np.where(owner == o)[0]) for o in seeds}
    pool = [i for i in np.argsort(-v) if owner[i] not in seeds and v[i] > 0]
    # only the best few left at each position can matter to anyone
    def candidates(depth=3):
        seen, out = {}, []
        for i in pool:
            if seen.get(pos[i], 0) < depth:
                seen[pos[i]] = seen.get(pos[i], 0) + 1
                out.append(i)
        return out

    def gain(o, i):
        return _best_lineup(rosters[o] + [i], v, pos)[0] - _best_lineup(rosters[o], v, pos)[0]

    pick_no = 0
    for rnd in range(n_slots):
        gained = False
        for o in seeds:
            cand = candidates(len(seeds) + 2)
            gains = {i: gain(o, i) for i in cand}
            score = dict(gains)
            rule_o = rules[o]
            if rule_o == "kdef_last" and any(gains[i] >= KDEF_WAIT_MIN for i in cand if pos[i] not in ("K", "DEF")):
                for i in cand:
                    if pos[i] in ("K", "DEF"):
                        gains[i] = 0.0
            if rule_o in ("next_available", "kdef_last"):
                for i in cand:
                    if gains[i] <= 1e-9:
                        continue
                    # at this position, best first (i included); the teams picking before my next turn
                    # that would gain from it each take one; what is left then is what waiting gets me
                    at_pos = [j for j in cand if pos[j] == pos[i]]
                    takers = sum(1 for q in seeds if q != o and gain(q, at_pos[0]) > 1e-9)
                    score[i] = gains[i] - (gain(o, at_pos[takers]) if takers < len(at_pos) else 0.0)
            best_i = max((i for i in cand if gains[i] > 1e-9), key=lambda i: (score[i], gains[i]), default=None)
            queue = (force or {}).get(o)
            if queue:
                want = queue.pop(0)
                if want.startswith("pos:"):
                    at = [i for i in pool if pos[i] == want[4:]]
                    hit = [max(at, key=lambda i: gain(o, i))] if at else []
                else:
                    hit = [i for i in pool if players.player_id.iat[i] == want]
                best_i = hit[0] if hit else best_i
                if best_i is not None:
                    gains[best_i] = gain(o, best_i)
            if best_i is not None:
                pick_no += 1
                if log is not None:
                    log.append(dict(round=rnd + 1, pick=pick_no, team=o, row=int(best_i), gain=float(gains[best_i])))
                rosters[o].append(best_i)
                pool.remove(best_i)
                gained = True
        if not gained:
            break
    return {o: _best_lineup(rosters[o], v, pos)[1] for o in seeds}


def simulate(rank: np.ndarray, owners: list[str], seed: int = 11, boost: dict[str, float] | None = None,
             moves: dict[str, str] | None = None, inputs: dict | None = None,
             rule: str | dict | None = None, force: dict[str, list[str]] | None = None,
             replace_frac: float = 0.0) -> pd.DataFrame:
    """rank: (sims, teams) final regular-season places. Returns per sim the playoff place (1, 2 or 0)
    of each team. replace_frac: a game a starter misses scores this share of his rate (the league's
    depth-chart replacement; 0 = scores nothing, the default)."""
    n = rank.shape[0]
    rng = np.random.default_rng(seed)
    teams, played = nfl.simulate(n, rng)
    tix = {t: i for i, t in enumerate(teams)}
    exp_games = dict(zip(teams, played.mean(axis=0)))
    players = player_table(moves, inputs).reset_index(drop=True)
    pools = Pools()
    place = np.zeros((n, len(owners)), dtype=int)
    seeds_by_sim = [tuple(owners[j] for j in np.argsort(rank[s])[:4]) for s in range(n)]
    groups: dict[tuple, list[int]] = {}
    for s, t in enumerate(seeds_by_sim):
        groups.setdefault(t, []).append(s)
    oi = {o: j for j, o in enumerate(owners)}
    for seeds, sims in groups.items():
        sims = np.array(sims)
        lineups = draft(seeds, players, exp_games, rule=rule,
                        force={k: list(q) for k, q in (force or {}).items()})
        totals = np.zeros((len(sims), 4))
        for k, o in enumerate(seeds):
            for i in lineups[o]:
                p = players.iloc[i]
                if p.team not in tix:
                    continue
                g = played[sims, tix[p.team]]                         # games his NFL team plays
                draws = pools.draw(p.pos, np.full((len(sims), 4), p.rate), late=False, played_only=True, rng=rng)
                plays = (rng.random((len(sims), 4)) < p.avail) & (np.arange(4) < g[:, None])
                totals[:, k] += (draws * plays).sum(axis=1)
                if replace_frac:
                    missed = (~plays) & (np.arange(4) < g[:, None])
                    totals[:, k] += replace_frac * p.rate * missed.sum(axis=1)
        for k, o in enumerate(seeds):          # the dial's probe: extra points per week over ~2 playoff games
            totals[:, k] += 2 * (boost or {}).get(o, 0.0)
        order = np.argsort(-totals, axis=1)
        for k, o in enumerate(seeds):
            place[sims, oi[o]] = np.where(order[:, 0] == k, 1, np.where(order[:, 1] == k, 2, 0))
    return place


def summarize(place: np.ndarray, owners: list[str]) -> pd.DataFrame:
    pay = load_config("league")["payouts"]["playoffs"]
    return pd.DataFrame(dict(owner=owners, p_playoff_champ=(place == 1).mean(axis=0),
                             p_playoff_second=(place == 2).mean(axis=0),
                             exp_playoff_payout=pay[1] * (place == 1).mean(axis=0) + pay[2] * (place == 2).mean(axis=0)))
