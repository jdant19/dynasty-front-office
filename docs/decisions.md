# Decision modules (Phase 7)

Each module answers one decision with the metric built for it (P16) and is checked against a real
past decision before it is used.

## Start/sit (`decide/lineup.py`)

Question: which lineup is most likely to beat this week's opponent.

- Weekly projections with 80% ranges (projections/weekly.py); a team score is treated as normal with
  the sum of medians and the sum of per-player variances; the lineup searched is the one with the
  highest win probability against the opponent's best projected lineup.
- Out, IR and bye players are never started. Questionable players count at their chance of playing
  (`params_questionable.csv`: fantasy starters listed Questionable 2021-2025, nflverse injury reports:
  QB 52%, RB 76%, WR 80%, TE 74%, K 78%) with the extra spread, and come with the start to use if ruled out.
- A FantasyPros rank that rose or fell 20+ places since last week is flagged: check the news first.
- Players whose game has kicked off are listed separately until Jordan says whether he started them;
  `--started "<name>" ...` locks them in at their actual points and re-optimizes the rest.
- Output: `decide_lineup_w<week>.md` and `.csv`, with close calls (swaps within 2 points) and the
  win-probability change of each.

Exit test (`--review`, `decide_lineup_review*.csv`): Jordan's real Weeks 4-8 lineups, transcribed from
the Yahoo screenshots (`jordan_lineups_2026.csv`), against the module's pick made only from data before
each week, both scored with what happened.

| Week | Jordan | Module | Best possible |
|---|---|---|---|
| 4 | 105.66 | 104.66 | 144.66 |
| 5 | 160.48 | 170.28 | 187.48 |
| 6 | 125.74 | 125.74 | 125.74 |
| 7 | 128.36 | 128.36 | 137.16 |
| 8 | 147.22 | 147.22 | 171.64 |

Same lineup in Weeks 6, 7 and 8 (+8.8 points over the five weeks); the module would have started Bucky Irving over Cam Skattebo in Weeks 4
and 5 (+24 in Week 5, -1 in Week 4) and Romeo Doubs over Ja'Marr Chase in Week 5 (-14.6). That miss
came from the input: FantasyPros had Chase at WR45 on the Saturday scrape (WR3 the week before); the
rank-jump flag now asks for a news check in that case.

## Waivers (`decide/waivers.py`)

Question: does swapping this free agent in for this rostered player raise expected payout?

- This season: the change in the team's best-lineup points over the remaining regular-season weeks,
  the coming week from its own projection (matchup, bye), later weeks from the rest-of-season rate
  (shrunk, times availability), with a waiver pickup always available at each position's waiver
  level, priced at what a lineup point is worth to the team now (the dial).
- Later seasons: an in-season add can be designated next offseason, so he carries an option (his 2027
  lineup points over waiver minus what his likely RFA price normally buys, if positive, x0.88) at the
  dial's 2027 weight; a drop loses the player's later surplus and leaves 75/50/25% dead cap.
- Moves are planned one at a time (best move, update the roster, look again) until none is worth $0.25.
- Bids: $1 when the move is worth $1+ of payout, else $0, never more than the team's cap room
  (`rules/cap.py`: cap - counting salary - this season's dead money + traded cap). At or over the cap
  only $0 adds are allowed (league.yaml `cap.at_or_over_cap`). Jordan (2026-11-08): owners have bid
  more than $1 in past seasons, but only 2026 is on record (one $2 win, the rest $0/$1).
- Defenses two weeks out (`decide/streaming.py`, `params_stream_matchup.csv`): the rate is adjusted for
  the opponent (points defenses have scored against it so far, its average implied total so far).
- Output: `decide_waivers_w<week>.md` and `.csv` (the plan, then the next best free agents).

Exit test (`--review`, `decide_waivers_review.csv`): Jordan's waiver windows for Weeks 7-9 against the
module's moves from what was known then. Scored on lineup points: Jordan's actual roster that week vs
the same roster with his waiver moves swapped for the module's, best lineup from actual points (the
same hindsight rule for both, so the gap is the moves, not lineup calls).

| Window | Jordan's adds | Module's adds | Lineup that week (Jordan / module) | Through Week 8, roster held |
|---|---|---|---|---|
| Week 7 | Bass, Wicks, Jets, Reichard, Bourne | Vikings DEF, Reichard | 137.2 / 149.4 | 292.8 / 315.0 |
| Week 8 | Cooks, Tracy, Cooper, Commanders, Strange, Rodriguez, Deebo, Gainwell, Sutton | Bengals DEF, McLaughlin | 171.6 / 173.6 | 171.6 / 173.6 |
| Week 9 | Chiefs, Gesicki, Bates | Chiefs, Buccaneers | not played | |

Week 7's gap is mostly Vikings DEF over Jets (10 vs 1) and keeping Emanuel Wilson (18 in Week 7). Two
scored weeks are a small sample; one boom player swings them.

### K/DEF matchups beyond the coming week (back-test 2021-2025, `val_stream_backtest.csv`)

At each week 4-14, from the units ranked 11-20 by scoring rate (the free-agent pool), pick one by rate
alone or by rate + opponent; points scored k weeks later, 55 decisions per row:

| Unit | Weeks ahead | Pool average | Pick by rate | Pick by rate + opponent | Gain (se) | Seasons better |
|---|---|---|---|---|---|---|
| DEF | 1 | 6.3 | 6.0 | 6.9 | +0.9 (0.9) | 4 of 5 |
| DEF | 2 | 6.4 | 6.0 | 8.4 | +2.4 (0.9) | 4 of 5 |
| DEF | 3 | 6.2 | 6.8 | 8.1 | +1.2 (0.7) | 5 of 5 |
| K | 1 | 8.2 | 8.4 | 8.2 | -0.2 (0.8) | 2 of 5 |
| K | 2 | 8.3 | 8.5 | 7.5 | -1.1 (0.7) | 2 of 5 |
| K | 3 | 8.4 | 8.4 | 8.8 | +0.4 (0.8) | 3 of 5 |

Used where the gain is more than two standard errors: defenses two weeks out. The coming week already
uses the weekly projection (betting lines). Three weeks out for defenses is positive every season but
under the bar, so it is not used. Kicker schedules add nothing.

Known limits: rivals' bids are not modeled (no bid records before 2026).

## Trades (`decide/trades.py`, `decide/trades_history.py`)

Question: does the deal, with the moves it forces, raise this team's expected payout over skipping it?
Scored with the three stable conversions (P18, `valuation/conversions.py`): $1 of salary buys 1.6
lineup points; a lineup point over a season is 0.011 places; places pay per the payout table.

- This season: the season simulator from the actual standings, rosters before and after the trade
  (both teams changed, same random draws), regular season plus the playoff draft and games. The
  change in each team's finish odds, through the payout table, is the this-season value.
- Later: players' surplus 2027-29 (lineup points over what the salary normally buys, keep/cut each
  season, x0.88 a year), dead cap of forced drops, picks at their slot or expected slot (rookie deal
  points, x0.88 a year), next season's cap at 1.6 points a dollar; at the league-average $0.53 a point
  (finishes do not carry over year to year). Also shown as auction dollars (points / 1.6).
- Over the roster limit, the team drops whoever costs it least; under it, a waiver pickup fills.
- Legal: the 25% salary rule (cap compensation counts with the lower side), legal outside it when the
  team taking on salary has the space (Jordan 2026-11-08); roster limit; Week 14 deadline.
- History (2014-2024): the same parts with what was known then (rates before the trade week, players on
  a run of missed games at the share of the season such players went on to play, contract salaries).
  No weekly results before 2026, so each team's finish odds come from its lineup strength at the trade
  (historical spread around it), and the partner's change is not re-simulated.
- The site's rejected and cancelled trades (3 rejected, 2 cancelled, April-October 2026) were tests
  (Jordan 2026-11-08) and are not evidence of what owners accept.

Exit test: the approved sample (one trade per season, `decide_trade_sample.csv`, approved 2026-11-08)
and the four 2026 site trades, `decide_trades_review_history.csv` and `decide_trades_review_2026.csv`.
Outcome grades (`grades_decisions.csv` payout grades) since 2026-11-09: both teams' lineups rebuilt with
the trade undone (over the next best option), finish moved 0.011 places a point, payouts interpolated.

| Trade | At the time (engine) | Outcome |
|---|---|---|
| 2014 Jordan-Matt (Rodgers) | Jordan +$61, Matt -$36 | Jordan +$153, Matt +$57 |
| 2015 Jordan-Ryan (Doug Martin for a 1st + two 2nds) | Jordan -$74, Ryan +$91 | Jordan -$168, Ryan +$514 |
| 2016 Ryan-Ben (Baldwin for a 1st + 3rd) | Ben +$17, Ryan -$18 | Ben +$3, Ryan +$78 |
| 2018 Jordan-Ryan (Gordon, Baldwin for a 1st, Sanders) | Jordan -$30, Ryan +$67 | Jordan -$103, Ryan +$131 |
| 2019 Qasim-Matt (Wilson for a 2nd) | Matt +$17, Qasim +$5 | Matt +$288 (Tee Higgins), Qasim -$74 |
| 2020 Ben-Jordan (Elliott, #21 for Brown, Harris, 2nds, cap) | Jordan +$83, Ben -$81 | Ben +$337, Jordan -$139 |
| 2021 Ben-Qasim (#10, #30 for Hopkins) | Ben +$28, Qasim -$80 | $0 / $0 |
| 2022 Jordan-Ben (Adams, Geno for six players + cap + pick) | Ben +$28, Jordan +$16 | Ben +$229, Jordan +$126 |
| 2023 Jordan-Qasim (#6 for #10 + Doubs) | Jordan +$36, Qasim -$23 | Jordan +$294, Qasim -$70 |
| 2024 Matt-Russ (#10 for $20 cap) | Matt +$18, Russ -$18 | Matt -$6, Russ +$54 |

The engine and the outcome pick the same winner in 6 of the 9 decided trades; the misses are 2016
(Ryan's 1st seed), 2020 (Gibson at #21) and 2024.

| 2026 trade | This season (finish odds before -> after) | Later (auction $) | Total |
|---|---|---|---|
| Jordan-Zach (#8 for Bryant, #27), Aug 2 | Jordan +$2 | Jordan +$46 (+$39) | Jordan +$41, Zach -$39 |
| Jordan-Max (Aiyuk, Herbert, Hubbard, Egbuka, picks for Hurts, Collins, Cooper), Aug 5 | Jordan 1st 23% -> 17% (-$33); Max 1st 20% -> 27% (+$42) | Jordan +$173 (+$148) | Jordan +$115, Max -$106 |
| Russ-Max (Puka, Tuten, $10 for Brown, Pierce), Oct 16 | Russ top 4 27% -> 73% (+$136); Max top 4 85% -> 34% (-$151) | Russ +$152 (+$130) | Russ +$266, Max -$281 |
| Jordan-Ben (Lamb, Mahomes, Robinson for Aiyuk, Herbert, Skattebo, Coleman, Egbuka, 2027 1st, $30 2027), Oct 26 | Jordan 1st 5% -> 16%, top 4 67% -> 87% (+$96); Ben -$1 | Jordan -$89 (-$76) | Jordan +$20, Ben +$75 |

2026 rosters and projections are as of each trade; player values and the pick curve are today's.

## Three-year outlook (`decide/outlook.py`)

Question: what does my team look like in 2027-29, and what does a move do to it?

- Per season: players under contract (signed salaries plus the designation plan), cap committed
  (salaries, dead money, traded cap, rookie salaries for picks owned), cap room, the best lineup from
  those players, what the room buys at that August's auction (the season's clearing price), rookies
  from picks owned; the sum is the team's strength, and the future simulator turns all ten teams'
  strengths into expected payout.
- RFA matches may take a team over the cap (tags and extensions may not), but a team must be at or under
  the cap before each match (Jordan 2026-11-24, league.yaml `match_requires_under_cap`): RFAs settle in
  ranking order, so a plan fits when everything but its last match fits; the team then buys nothing at
  auction and cannot match a later RFA.
- Empty or weak slots take the auction's replacement level, except for a team over the cap, which can only
  make $0 adds (league.yaml `at_or_over_cap`): its slots take the best $0 leftovers after the 2027 auction
  (`locked_out_levels.csv`, top 3 unsold by position on the likely auction path; 2026-11-24: QB 258, RB 102,
  WR 116, TE 107 season points against the auction replacement 348 / 162 / 159 / 158). Before 2026-11-24 a
  locked-out team was floored at the auction level, which credited Jordan's tag-and-match plan with about
  176 2027 lineup points it could not buy and made any WR3 or flex under 2027 contract look worthless to him. A plan that still does not fit gives
  something up: the one release that leaves the strongest team if one is enough, otherwise planned
  designations first (free to skip), then contracts (75% dead).
- A trade rebuilds both teams' outlooks; the change in strength, x0.88 a year, is the trade's later
  value (replaces adding up each player's surplus, so bench depth and cap with no room count for what
  they really do). Output: `decide_outlook_<owner>.md` and `.csv`.
- Jordan's 2027 plan (Jordan 2026-11-10): tag Lamb ($96) first, then match Gibbs ($98) over the cap.
  Model, 2026-11-10 (expected 2027 payout): both $84 (room -$20), Gibbs only $105, Lamb only $94,
  neither $136 ($172 of room at $0.94 a point). The ranking rests on the auction's clearing price per
  point; scarcity of elite players at auction is not in it.

## Trade search (`decide/trade_search.py`)

Question: which deals raise Jordan's expected payout the most, and what should he offer?

- Quick pass, every partner: each of the partner's players who would add 8+ lineup points to Jordan's
  team this season, for packages of up to three of Jordan's players (the cheapest for him to lose,
  plus his biggest salaries as fillers; three-player packages only when salaries must match); illegal
  packages dropped; the best four per target re-scored through both teams' three-year outlook.
- A partner still chasing the top four (simulator 40%+, or Jordan's dated read in observations.csv)
  must not lose this season in the deal; contenders do not sell for later value.
- Picks are valued by slot tier, not round (`valuation/pick_tiers.py`, `params_pick_tiers.csv`, drafts
  2014-2022): lineup points over what the rookie salary buys, four seasons at 0.88 a year. Picks 1-3:
  227 on average (22% give nothing); picks 4-9: 110 (median 29, 39% nothing); picks 10-30: 44 (median
  0, 58% nothing). A second or third is worth what the last pick of the first round is. A future
  pick averages the slots it could be: next year's from the original team's simulated finish, later
  years every slot in the round; x0.88 a year until the draft.
- Picks settle the gap, because picks are what this league trades in (92% of the 52 trades 2014-2024
  included a pick, cap moved in 54%; Jordan's partners got picks in 76% of his trades; Jordan
  2026-11-10). Every set of up to two of Jordan's picks is tried: opening (the smallest add leaving the
  partner $5 ahead), target (the most even split), walk-away (the most Jordan can add and stay ahead).
  No cap is offered while his 2027 plan is over the cap.
- Full pass: the season re-simulated with both rosters changed. Each idea shows Jordan's cap room and
  strength change for 2027, 2028 and 2029 and anything his plan would have to give up.
- Players Jordan asks about (`--targets`) are always evaluated; ideas where no version leaves both
  sides ahead are listed separately.
- Output: `decide_trade_search.md` and `.csv`, status "idea" until Jordan says a deal was proposed,
  with a draft message each (never sent).

Known limits: one player from the partner per deal; acceptance odds are not modeled (no real declines on
record); a player's planned designation travels with him at the planned salary.

## Other owners' likely plans (`decide/owner_plans.py`)

The model's read of each owner's 2027 designations, from how owners have behaved (2019-2026), for
Jordan to review: `decide_owner_plans_2027.md`; corrections in `config/owner_plans.yaml` win.

- RFA costs nothing to designate (the owner can decline to match) and owners use 1.2-1.9 of their two
  slots a year: each owner designates his two most valuable RFA-eligible players someone would bid on.
- Matching: 90% of RFAs valued $50+ were matched, 76% at $25-50, 69% below (101 RFAs 2020-2026).
- RFA prices ran 1.08x the auction model at $50+, 1.50x at $25-50, 1.79x below, and bids are limited
  to the bidder's cap room.
- Tags: used in 44-86% of offseasons, on stars, usually at a loss; an owner tags his best tag-eligible
  player not otherwise designated when his market value is at least half the tag cost.
- Auction stars: $50+ players sold at 0.89-1.02 of the model's price 2020-2025 (Jefferson and Lamb $93
  vs $93, McCaffrey $108 vs $105 and $114), so the model already prices the premium; in scenarios a
  star never goes below his market price unless no team that needs players can pay it.

## Offseason plan scenarios (`decide/offseason.py`)

Question: which designations (RFA match, tag, let go) give the best team and payout?

- Each scenario is played through the 2027 auction player by player: other teams follow their likely
  plans (`designation_plan.csv`); everyone not kept is the pool; prices are each player's market price
  scaled so the league's room is spent; Jordan buys the set that adds most to his lineup within his
  room; a team over the cap (through RFA matches only) is locked out and takes $0 leftovers; the rest
  buy in price order. Ten strengths go through the future simulator; 2028-29 from the outlook.
- Output: `decide_offseason_2027.md`, `.csv`, `decide_offseason_2027_auction_prices.csv`.
- RFA phase (Jordan 2026-11-13): one player at a time in ranking order (ESPN's next-season ranking;
  until it is out, FantasyCalc's overall dynasty value, Jordan 2026-11-13), sealed bids. During it a team's cap carries contracts, dead money, traded cap, rookie
  salaries for owned picks, tags, and each pending RFA at his opening bid only; each RFA settled raises
  it to his final price. Winning bid = model value x what players of his positional rank went for
  (1.17-1.45x), never above the richest other team's room at that moment. So the first stars draw
  the whole league's room: Gibbs comes out at $136 ($126-143 across draws; Chase went for $135 in 2025).
- 2026-11-13 (after the Mike-Zach trade): tag Lamb + match Gibbs $121 expected 2027 payout ($309 over
  three years); let both go $121 on the likely path but $91-115 across draws ($300); tag Lamb and let
  Gibbs go $111 ($290); match Gibbs and send Lamb to the auction $98 ($286).
- History (2014-2025, 115 team-seasons): teams that spent $0-25 at auction (15) finished 4.7 on average;
  $26-175 finished 5.4-5.8; $176+ (5) finished 5.0.

- 2026-11-24: a team over the cap before a match cannot match (match_requires_under_cap), and a team over the
  cap after the RFAs scores its lineup with the $0 leftovers level, not the auction level. Re-run: tag Lamb +
  match Gibbs fell from first ($319 over three years) to last ($244); Tag Lamb and let Gibbs go $335, match
  Gibbs and auction Lamb $328, let both go $322. Taken to Jordan as a question (his plan stands until he says).

Known limits: other teams' plans are the model's, not confirmed; RFA prices for other teams' players
are market prices; one auction path per scenario (no bidding randomness yet).

## Trade deadline (`decide/deadline.py`)

Question: push, hold or sell, and where is the market? Weeks 10-14, in the daily run.

- Posture per team: this season's value of a lineup point (simulator slope from the standings) over
  the later value every team shares ($0.53): push at 1.25x or more, build at 0.75x or less, else hold.
- For Jordan: the best player a building team has at each position and what he adds over the rest of
  the season; rentals (contracts ending and the seller not expected to designate him, per the owner
  plans; most expiring players carry rights, but a team has only two RFA slots and one tag; Jordan
  2026-11-16 caught the earlier "no rights" rule leaving out almost everyone); what
  Jordan can spend at no cost to this season (picks by tier, bench players who never start).
- What moved since the last run: `sim_2026_history.csv`, appended every run.
- Output: `decide_deadline.md`, `decide_deadline_posture.csv`, `decide_deadline_targets.csv`.

## Waivers and streaming (2026-11-17 correction)

Jordan's pushback on the Week 11 plan (add the Bucs DEF, drop Kenny Gainwell; the Bucs were about 15th
that week and the top defense was unrostered) found three faults, now fixed:
- P10 was not applied in waivers: a rostered K/DEF was credited for its rest-of-season edge over the
  waiver level, so the plan kept a weak starter, added a second defense for later weeks and dropped a
  bench player. Now a K/DEF counts only for the coming week (`waivers._stream`); later weeks are streamed.
  On near-ties the replaced K/DEF is the drop, not a bench player.
- Tuesday to Thursday the coming week has no FantasyPros ranks, and rows without ranks ran through the
  rank-trained model, which squeezed every defense into 4.6-7.1 points. Unranked rows now use the model
  trained without ranks (backtest 2021-2025: DEF rank correlation 0.263 vs 0.265 with ranks).
- A defense on bye the week before had no rank to carry and fell out of the pool (the Steelers); all 32
  defenses are now always in it.
After the fixes the plan is the stream Jordan described: Ravens out for the best matchup (model: Steelers
7.3, Chiefs 7.0; DraftSharks and the betting line favor the Chiefs, Arizona's implied total 12.5), and a
kicker stream (Santos for Bates). Our defense projections stay weak without ranks (rank correlation about
0.26 either way), so the brief shows the line next to them.

## Trade ideas after the streaming fix (2026-11-18)

Jordan questioned two ideas: Vikings (DEF) from Johnny for Ollie Gordon II and Brenton Strange ("a horrible
return for a RB, and Johnny is a buyer"), and Kenneth Walker III from Ben for Parker Washington and more
("hard to believe it improves my title odds given how weak my next WR would be").
- Vikings: the waiver level for defenses was too low (5.66 a week against 7.36 for the real stream,
  ours.stream_level), so any rostered defense looked better than streaming. Fixed; the idea is off the
  list (it now costs Johnny this season, and Johnny is contending). On Jordan's side it was worth about
  +$7: Gordon is his fourth RB (Gibbs, Hubbard, Irving start), so the model counts him as injury cover.
- Walker: held. 20,000 simulations: 1st place 57% -> 61%, title 37% -> 43%, +19.6 lineup points rest of
  season. Regular season: Walker takes the flex from Irving (+6.3 a game on rest-of-season rates) and
  Deebo Samuel takes WR3 from Washington (-2.3). League playoffs: each playoff team keeps its own players
  and drafts the rest in seed order, so WR3 there is not Deebo by default; as the likely 1 seed Jordan
  would draft Walker today anyway, and owning him frees that pick (James Cook in the model): playoff
  lineup 247 -> 254 expected points. Risk: Walker missed Week 10 (groin, called precautionary; expected
  back for Week 11).

## Scheduled runs (`dfo/run.py`, `.github/workflows/engine.yml`)

| Job | When (Central) | Steps |
|---|---|---|
| daily | every morning ~5:07am | site tables, scoring, projections, season odds, three-year outlook, start/sit, deadline (Weeks 10-14), playoff prep (Weeks 10-18) |
| waivers | Tuesday ~1:37am, after Monday night | refresh, waiver bid list |
| lineup | Thursday and Sunday ~9:23am | refresh, start/sit |
| trades | Wednesday ~6:53am | refresh, valuation re-fit, odds, owner plans, trade search |

A source outage skips that step with a warning (committed copy kept); any other failure stops the job.
Each step is logged to `data/processed/run_log.csv`. League results still come from Jordan's
scoreboard screenshots while the Yahoo sync is down. The daily, waivers and trades jobs end by
writing the front door brief (`dfo.frontdoor.export`); see docs/frontdoor.md.

## Playoff prep (`decide/playoffs.py`)

Question: who matters for the league playoffs, and what is adding them before Week 18 worth?

- The league playoffs: the four playoff teams keep their own players, draft the rest in seed order (no
  snake), start one lineup with no bench, total points through the Super Bowl ($200 / $100).
- A player's playoff value: rest-of-season rate x chance he plays x the playoff games his NFL team is
  expected to play (market ratings, 4,000 simulated NFL seasons).
- Likely seeds (the simulator's most likely top four), Jordan's keeps and draft, every lineup's
  expected points, title odds.
- Adds: for the most valuable players not on Jordan's roster, the change in his title chance and
  expected playoff payout if the player is his at the end of Week 18 (keeps and draft re-run, playoffs
  simulated). A player on a non-playoff team can be drafted anyway; adding him still pays when it frees
  Jordan's pick for someone else. Rival playoff teams' players come only by trade.
- The draft rule (2026-12-31, strat-20261231030606): the original rule picks the most points added now,
  so every team takes a kicker or defense in rounds 1-2 (an empty slot gains his whole value). The
  `next_available` rule picks the most points added over what that position will likely still offer at
  the team's next turn, so the deep positions wait. `config/settings.yaml playoffs.draft_rule` chooses;
  it stays `greedy` until Jordan says how owners here draft. Under both, Jordan's best first pick is
  Kenneth Walker III (+$16 to +$17 over Cam Little, 6,000 sims, likely seeds).
- Settled 2026-12-31 (Jordan, same thread): owners here take K/DEF at the end, and each team drafts just
  enough to fill its 10 starters after keeps. Rule `kdef_last` (next_available, but K/DEF only once no
  other pick adds `KDEF_WAIT_MIN` = 1 point) is now the default for every team. Pick counts: the draft
  already ran while a pick adds points, which is the same thing if each team keeps only the players the
  draft won't beat (the keep choice is made with the draft in view); written into config/league.yaml.
- Is K/DEF's value over the 4th-best really low? This pool (2026-12-30): DEF top to 4th 15.8 -> 14.8
  (1.0 point), K 21.6 -> 18.7 (2.9; Cam Little's JAX games), WR 0.9, TE 1.1, QB 34.5 -> 33.7 among the
  three that two needy teams would take, RB 31.6 -> 22.5 (9.1). So yes for DEF, mostly for K, and WR/TE
  are as flat this year; RB is the only scarce position.
- Jordan's own order: `pick_orders()` tries every order of the positions he fills (best available at each
  when its turn comes, rivals by the default rule) and writes `decide_playoffs_orders.csv`. With Walker
  first, every order lands within about a point and the payouts within simulation noise (20,000 sims,
  two seeds: $111-113); a K or DEF first costs $14-17. Jordan's "QB last when no one else needs one"
  holds whenever at most one rival needs a QB and two near-equal QBs are left (here only Johnny does,
  and Purdy, C. Williams and Lawrence are within a point).
- Injury replacement (league: next player on the NFL depth chart): `simulate(replace_frac=...)` scores a
  missed game at that share of the starter's rate. At 0.5 Jordan's payout moves +$2 (all four teams
  gain) and no pick changes, so the default stays 0.
- Output: `decide_playoffs.md`, `decide_playoffs_adds.csv`, `decide_playoffs_lineups.csv`,
  `decide_playoffs_draft.csv` (the simulated draft pick by pick under greedy and the default rule),
  `decide_playoffs_orders.csv` (Jordan's pick orders by lineup points).

## Simulator calibration check (2026-11-23 correction, `sim/dial.py: calibration`)
The check compares the simulator's week-to-week spread within a team with 2026's actual spread
(`tests/test_sim.py`, within 10%). It used every remaining week, including the current one, whose
games already played are fixed at their scores. On Monday morning of Week 11 nearly all of that week
was scored, so its spread across draws was close to zero and pulled the average to 20.95 against an
actual 23.46 (-10.7%), failing the engine run. The model was not wrong; the measure was. The check now
leaves out the current week once any of its points are fixed: 22.99 vs 23.46 (-2%), mean score 119.23 vs
118.59. Classified as a parameter-check fix, not a change to the model.

## Injury status in projections (2026-11-25 correction, `projections/injury.py`)
Jordan's question: the projections did not seem well calibrated. The review of Weeks 9-11 found IR and
Out players projected about 11 points a week, and IR players counted at full rest-of-season value in
waivers, trades and prices (free agents carried no status at all). Classified as a parameter fit (two
new fitted tables, dated), not a rule: the chance of playing this week by status, position, projection
and practice, and the chance of playing each later game by status and games already missed, with the
NFL's 4-game IR minimum enforced. Start/sit had its own Questionable discount; it now uses the
projection's, so nothing is counted twice. Docs: projections.md section 5.

## Starter check for quarterbacks (2026-11-25 correction, `projections/depth.py`)
Same review: backup quarterbacks projected as starters on rank-less days and in every rest-of-season
rate (Willis, Wentz, Drew Lock 82 rest-of-season points as Seattle's backup). Classified as a parameter
fit (`params_qb_depth.csv`): chance of starting by depth-chart role, a first-start rate, and a cap on
this week's projection when no rank is out. A starter-level FantasyPros rank overrides the chart.

## Mid-week sync fixes (2026-11-28 correction)
Jordan: "There were some issues with our sync today." Every engine step reported ok, but three
outputs were wrong once Week 12's Wednesday-Friday games were played:
- Lineup: once those games kicked off, the module could not fill a lineup without knowing whom he
  started, so it silently kept Thursday's card (74%, Gibbs/Lamb/Mahomes still at projections, Parker
  Washington, now Out, still starting). Kickoff was also judged by date with a 6-hour lag. Now: kickoff
  times from the NFL schedule; starters in played games are locked at actual points, assumed from the
  last recommendation unless he says otherwise (stated on the card); the opponent's played games count
  at actual points too; the rest re-optimizes.
- Rest-of-season rates ignored games already played this week (season-to-date stops before the week).
  Max Hurleman kept 15.1 a game from his one game and topped the waiver list after a 0-target Friday.
  Now finished games this week are folded in. A general shrink for unranked small-sample players was
  tested on 2021-2025 (813 player-weeks) and did not help (best MAE with no shrink), so none was added.
Both are code faults (no rule, principle or parameter changed); tests in tests/test_decide.py.

## 2027 auction, RFA price and the cap line (2026-12-03 correction, `decide/offseason.py`, `sim/future.py`, `decide/outlook.py`)
Jordan (strategy conversation strat-20261119180000): Jefferson cannot go for $21 when a few teams hold
big room; Gibbs's $138 cannot come from his own $125 guess (salary $8). Findings and fixes:
- Gibbs: the opening bid was already the rule on the stored salary ($9 = 1.1 x $8). The $138 is the
  model's expected winning bid: his 2027 market value $95 x 1.45, what top-3 RFAs at their position have
  gone for against the model (2020-26; Chase $9 -> $135, Taylor $9 -> $93, London $9 -> $88). His $125
  is stored nowhere. The earlier analyst reply that called it "110% of a $125 salary" was wrong. Now:
  a run fails if any opening bid is not the rule on the stored salary (`check_opening_bids`), the
  bidding is traced per RFA (`Auction.rfa_trace`), and the plan is shown at Gibbs prices $60/$85/$110/
  $135 (`price_grid`, decide_offseason_2027_gibbs_grid.csv), since his price is a range.
- Auction prices (code fault): every player under $50 was scaled by league money / market prices
  (0.57 this year), so Jefferson's $36 market value became $21. Now each player sells at his market
  price unless the second-richest team still needing players cannot pay it; a short-money year squeezes
  the players sold later, never a uniform cut. Jefferson: $36 everywhere (player page and plan).
- The cap line (code fault): the plan simulation and the three-year outlook gave any team with $0+ of
  room the auction replacement level (RB 162, WR 159, TE 158 season points) in its weak slots for free.
  In 2027 projections those players are priced $20+ (Hubbard $21, DeVonta Smith $20); the $1 level is
  about where the $0 leftovers are (RB 77, WR 92). So $1 of room was worth ~150 points. Now weak slots
  start at the leftovers and room pays to lift them at the auction's price per point (parameter
  `fill_cost_per_point` in locked_out_levels.csv, fit from the simulated 2027 auction at market prices,
  with its made_at). Applies to every team and every season, so all future payouts and trade scores
  moved. Tests: tests/test_decide.py (opening bid, star prices, no cliff at the cap line).
- Not changed, flagged: the RFA phase prices every RFA at the historical ratio independently, which
  puts 2027's RFA spending at about $956 against $447-662 in every year 2020-26. That drains the
  auction's money. It is the largest open uncertainty in the 2027 plan numbers.

## Game-day gaps (2026-12-11 correction)
Jordan, after we compared his Weeks 12-14 chat with the page: "the model needs to be complex to grab all the
value possible, but it's still missing things, so the output is obviously not correct, causing me to go back to
something less complex but without gaps." Gaps found and closed:
- Timing: no page update after inactives or before Thursday/Monday games. Game-day runs added (frontdoor.md).
- Fallbacks ignored kickoffs (Doubs, a Thursday player, offered for Gibbs on Sunday). Now only later games,
  with the inactive time and swap deadline, a later-playing free agent when better, and the handcuff bump.
- Handcuffs: a lead back's backup scores 9.8 vs 5.0 when the lead sits (fit, 232 games, params_handcuff.csv);
  the free-agent level the waiver model uses cannot replace that, so it is valued separately (decide/bench.py).
- Roster spots: IR moves and injured players on the active roster, stated with their value.
- Consensus check: the card shows FantasyPros ranks and flags any call against them with the reason.
Not changed, by Jordan's call: no hand-kept do-not-drop list; salary and later-season value already price it.
Ordinary backups stay valued above the free-agent level: in this league every free agent is a $0 add until his
kickoff, so a WR50 on the bench adds little over the best one still available (most of the chat's backup
swaps were rated small edges there too).

## Answers that decide quickly (2026-12-11 correction)
Jordan: the output is "overly complex... it's taking too long to get clarity on the right decisions" (the WR3
Strategy thread: 18 messages over two weeks). Found: replies showed as raw markdown (pipes, asterisks); the
page's quick reads listed 13 deals with a positive "2027 gain" (points, benefit only) that the models then
scored in net dollars, where only one won, so the conversation read as answers flipping; side decisions (the
Gibbs/Lamb plan, the auction model) were folded into the same thread; nothing said "do this, by then".
Changed: every reply opens with Do / By / Why (net dollars to Jordan), then at most 4 bullets, detail folded
under "---"; verdicts only in net dollars, unscored ideas labeled; one decision per thread (CLAUDE.md, the
Strategy tab's instructions, the analyst task). Strategy threads keep a summary ("Where it stands") shown at the
top of the conversation and on Today. The page renders replies (bold, bullets, tables, folded detail).

## The Max deal is conditional on the Gibbs/Lamb plan (2026-12-12)
Jordan (12-12): the Olave + Warren deal exists to prepare for the over-cap plan (tag Lamb + match Gibbs); if that
plan is wrong the deal is moot. Scored under all four plans with prices rebuilt per plan in throwaway copies
(owner_plans.yaml untouched): pick version +$23 under his plan, -$10 to -$35 under the others
(`analyst_max_deal_by_plan_20261212.csv`). Answers on a plan-dependent trade must show it under each plan.
Gap found (not yet fixed): `pick_points` tiers lump overall picks 10-30, so a 10-team 2nd and 3rd score the same,
while `val_picks_slots` has round 2 at about twice round 3. Parameter fix pending Jordan's go-ahead.

## Gibbs/Lamb plan: Jordan's objections tested (2026-12-12)
Jordan doubts the auction prices, doubts the no-Gibbs team is better, and values Gibbs's 2028 tag.
- Bug fixed: `decide.offseason.scenarios()` built the outlook before rewriting `locked_out_levels.csv`, so Jordan's
  2028-29 used the Dec 3 fill cost ($0.339) while every other team used the new one ($0.231). The 06:17 table
  understated all plans by ~$60 and disagreed with the grid (252 vs 316). Now rebuilt after the write, with an assert.
- Tested, not adopted (needs Jordan's go-ahead, parameters): (a) the 2027 pool priced by what each positional
  rank sold for in 2021-26 (mid-tier runs $4-15 above the model: Watson WR13 $40 vs $25; Hubbard RB14 $34 vs $21);
  (b) 2028-29 cap room buying points at about the fitted auction price (P11, $1.12/pt) instead of the outlook's
  clearing price ($0.56-0.58), which credits room with twice the points stars actually cost. With both, the plans
  are within $11 (tag Lamb/let Gibbs go $299, tag + match $290, match Gibbs/Lamb to auction $288, let both go $273)
  vs $316/$275/$230/$214 as is. `analyst_plan_sensitivity_20261212.csv`.
- Max deal under his plan with (b): 2027 R3 you +$28 / Max +$34; Dart + 2027 R2 you +$42 / Max +$15.

## Why the 2027 auction prices and the 2028-29 room were off (diagnosis, 2026-12-12; nothing changed yet)
Jordan asked how the models missed before any change is made.
- Auction prices. The price formula (lambda $1.14 a point over the $1-2 level, fit 2020-25) is right on August
  inputs: fed each August's ranks it predicts $5,024 for 236 buys in 2021-26 vs $4,793 paid. 2027 prices feed it
  year-ahead projections instead, which are flatter (a year out nobody knows who will be RB14, and the +1 shrink
  of 0.89 pulls further). Price counts only points above the $1-2 line, so pricing the average projection
  undercounts the average price. Fed the prior August's dynasty ranks, the same formula predicts $3,645 (-24%).
  Today: RB14 Hubbard projects 171.5 for 2027 ($21); an August RB14 is expected to score 184.6 ($47 by the same
  formula). Missed because the auction back-test only ever used August inputs; the year-ahead path was untested.
  `analyst_auction_year_ahead_backtest_20261212.csv`, `analyst_2027_rank_vs_august_20261212.csv`.
- 2028-29 room. `future.strengths()` prices points as league room / uncontracted talent. Since the Dec 3 fill step,
  the room spent lifting weak slots ($816 of $1,555 in 2028) leaves the pot but the players it buys stay in the
  pool (1,327 points), so the price fell to $0.56. With all room in the pot it is $1.17 (2029 $1.39), in line with
  the $1.05-1.25 owners paid in 2020-25. The Nov 10 clearing price was $0.94. Missed because the future-strength
  back-test starts from actual August rosters and never tests room -> points. Also known: room becomes points
  with no roster-slot limit.

## Fixes made (Jordan 2026-12-12: "closer on what a player we think is that caliber should cost", no overfitting)
- Future auction prices by caliber (`prices.caliber_points`): a player's 2027-29 price is the formula applied to
  what an August player at his projected positional rank is expected to score. His own points stay our projection.
  Same for the market price, the hold cost and RFA prices in the designation planner (`rights.py`). No new parameter.
  Back-test 2021-26: $5,100 predicted vs $4,793 paid (old year-ahead method $3,645); per-player error 12.5 vs 11.7.
  Effects: Hubbard $21 -> $47, Jefferson $46 -> $80, Josh Allen $28 -> $70, McCaffrey $66 -> $94; Swift, Olave and
  Gibbs about unchanged. The isotonic curve has plateaus (WR1-6 all $80). QBs run high (back-test: $219 vs $153 paid).
- Later-season clearing price (`future.strengths`): players projected at or below replacement leave the pool (the
  fill step already paid for them; they held 455 of 1,327 points in 2028), and the price never goes below the
  lowest real auction here ($1.045, 2024). Correction to the diagnosis above: removing the double count alone
  gives $0.85 (2028) and $0.99 (2029), not $1.17, so the floor binds in every season. Fill cost rose from $0.231
  to $0.467 a point with caliber prices.
- Plans re-ranked (15:50 UTC): tag Lamb, let Gibbs go $234; let both go $229; tag + match $226; match Gibbs, Lamb to
  auction $201 (was $316/$275/$230/$214). The 2028 Gibbs tag is about break-even ($52 vs $58), not the +$22 of the
  earlier sensitivity: Jordan's 2028 roster has so many open spots that $75 fills two at replacement level.
- Max deal (Olave + Warren) on the fixed models (`analyst_max_deal_by_plan_20261212b.csv`): under tag + match, a 2027
  3rd is Jordan +$39 / Max +$8 and Dart + a pick is +$57 / -$12; under tag Lamb + let Gibbs go, +$12 / +$8 and +$42 / -$12.
  Positive for Jordan under both plans now. Partner side not yet on P19 (Max's own pick values).
- Known after the caliber fix: the 2027 auction simulation is short of money, so after the first two stars the
  second-richest needy team can pay only ~$22 (Javonte Williams $65 base sells for $22). Jordan buys first at
  market price, so he gets none of that squeeze: conservative for the plans that keep cap room.
  `test_auction_stars_priced_by_the_bidders_not_squeezed_by_league_money` now checks where the squeeze falls.

## Two more pricing fixes (Jordan 2026-12-12 13:05: QB outlier, incorporate the rookies)
- Curve top averaged over seasons (`expected._iso_pooled`): the August rank -> points curve's top step must average
  at least one player-season per season in the fit. QB1 rested on one season (409.5 points), which priced Josh
  Allen at $70; QB1-2 now 358.5 and Allen $36. TE1 217 -> 194. RB/WR tops already pooled 4-6 ranks: unchanged.
  General rule, not a QB or Allen exception.
- Newer NFL classes (`prices.newer_players`, `august_rank`, params_newer_players.csv): our year-ahead ranks only
  hold players we project, so each rank is moved down by how many players from classes we can't project yet
  ranked above it in the Augusts 2021-26 (k = 1, 2, 3 years ahead; class = first season with a rookie rank).
  2029 example: our RB12 -> August RB18.8. Prices only; points unchanged.
- Back-test 2021-26 (236 buys, previous August's ranks, season left out of the curve): $4,862 vs $4,793 paid
  (caliber alone $5,100). By position: QB $184 vs $153, RB $2,554 vs $2,564, WR $1,884 vs $1,753, TE $240 vs $323.
  The rookie table includes the season being priced (small leak).
- Plans (19:05 UTC): tag Lamb, let Gibbs go $283; tag + match $278; let both go $271; match Gibbs, Lamb to auction $257.
- Max deal (`analyst_max_deal_by_plan_20261212c.csv`): under tag + match, 2027 3rd Jordan +$30 / Max +$17,
  Dart + a pick +$50 / +$4; under tag Lamb + let Gibbs go, +$13 / +$9 and +$47 / -$11.

## Every 2027 designation plan (Jordan 2026-12-12 15:47: "run through every possible tag and RFA")
New module `decide.designations`: candidates are Jordan's expiring players with tag/RFA rights who project above
the $0 leftovers (Lamb, Gibbs, Hubbard, Love); 26 legal plans (one tag, two RFAs); 2027 through the offseason
auction; each matched RFA gets its best 2028-29 follow-on (1 year, 2028 tag, 2- or 3-year deal). A player let go
enters the auction, where Jordan may buy him back. Bug found while building: the outlook view changed 2027 cap
for later plans' auctions; `View.restore()` before each auction.
- Top (23:00 UTC): tag Gibbs ($75), Lamb to auction, buy Chase ($76) or Lamb back: $329 (2027 rank 2). Tag Lamb,
  Gibbs to auction $290. Jordan's plan (RFA Gibbs $136 + tag Lamb) $281. The 2028-29 payout is the same in every
  plan: no follow-on beats letting the player go after 2027 (the 2028 Gibbs tag is about break-even).
- Tag Gibbs's edge rests on being the richest team at the auction ($98; richest other $74 after RFA matches) and
  buying a top WR at about $76 (caliber $80). 16 draws of the other owners' choices: 2027 payout $124-171 vs his
  plan $107-124.
- Max deal under tag Gibbs (`analyst_max_deal_tag_gibbs_20261212.csv`): 3rd -$5 for Jordan; Dart + pick +$13 / Max +$4.

## Positional prices, bench depth, rookies as players, two-year view (Jordan 2026-12-12 20:23)
- Prices by position (`auction.fit_market_pos`): a replacement shift AND a price per point for each position,
  same MAE criterion. All 2020-26: QB $2.90/pt over a +130 shift, RB $1.02 (+25), WR $1.60 (+40), TE $2.50 (+70).
  Out of sample (each season fit without it): MAE $7.99 vs $8.04 shared; position totals still miss (QB $227 vs
  $319 paid, TE $353 vs $510, RB $2,834 vs $2,596, WR $1,696 vs $1,585): within each position the misses run both
  ways (cheap RBs go for ~$2 where the model says ~$6; star RBs ~10% under), so a flat multiplier per position
  made per-player error worse ($8.37) and was not used.
- Bench depth (`sim/depth.py`): team season points with byes and injuries. Each week a player is available with
  probability (projected games / 17) x 16/17; the best available start, empty slots take the waiver/leftover
  level; exact expectation under independence (no simulation noise). Used everywhere lineups are valued for the
  future (2027 auction, outlook, later-season strengths). Every roster spot still costs at least $1. Scale:
  all teams rise ~7% (missed games now get a fill-in instead of 0).
- Rookies (`valuation/rookies.py`, params_rookie_points.csv): August dynasty rookie rank -> league points in years
  1-3, isotonic, classes 2021-25; position = most common at that rank (mostly WR: a simplification). A pick
  becomes a rookie player at overall pick (round-1)x10 + slot (2027: this season's sim; later: 5.5), so rookies
  count through the lineup and depth instead of a flat points add.
- `decide.designations` re-run: tag Gibbs (+ RFA Love) $296; RFA Gibbs, 2028 tag, Lamb to auction $286; let everyone
  go $272; Jordan's plan $256. The auction optimizer is greedy and path-dependent: Love's $4 RFA moved a plan by
  $33 only through what the greedy fill bought. `decide.two_year` shows the top 5 distinct plans through 2028.
- Same day, corrections: the regular season is 18 weeks (league.yaml), so availability is games / 18 (bye included)
  and a healthy starter alone scores exactly his projection. Rookies now take roster spots in the 2027 auction.
  The per-season price table keeps one pooled price per season (floor $1.05, 2024).
- Re-run (03:40 UTC Dec 13): Jordan's plan (RFA Gibbs $128, 2028 tag $75; tag Lamb) first at $286; tag Gibbs + RFA
  Lamb $252; tag Gibbs alone $251; let everyone go $229. The 2028 Gibbs tag is now worth $34 (2028 payout $88 vs $54).
  Rankings moved a lot through the day (tag Gibbs was $329 and first at 23:00): read the gaps, not the order.
- `decide.two_year`: 2028 is Jordan's explicit roster (contracts, follow-ons, year-2 buys, rookies, then a 2028
  auction where he buys first at market prices, cutting $1-5 bench players to make room) against the other teams'
  outlook. That favors Jordan: he gets first choice of every 2028 free agent at expected price.
- Max deal on these models, Jordan's plan (`analyst_max_deal_20261213.csv`): 3rd you +$46 / Max -$15; Dart + pick +$51 / -$19.
  Max's side turned negative: with bench depth counted, Olave and Warren are worth more to his roster.

## Why the plan ranking kept flipping (Jordan 2026-12-12 21:22: Hubbard's tag "insane"; "why so much inconsistency")
- Fix: in the 2027 auction Jordan paid each player's full market price while the money-short auction sold many
  of them for $1 to others, so being over the cap (free $1 adds) could beat having room. He now pays what the
  player clears at with the other teams' money alone (`Auction.play`, pass 1 without him).
- Root cause of the instability: the simulated 2027 offseason is money-starved. RFA spending $1,082 (14 RFAs; six
  top-3-at-position stars matched at $103-137, every price capped by Mike's $132-137 of room) vs $447-662 in
  2020-26; auction spending $299 for 9 players vs $746-935 for 45-62. With so little money at the auction many good
  players go for $1, and every change to prices or to Jordan's buying rule moves which plans can grab them.
  The full offseason simulation (designations -> RFA bidding -> auction) has never been back-tested.
- Hubbard's tag: worse than letting him go whenever cap room matters (-$89 vs let everyone go). It only scores in
  plans already locked out by RFA matches, where in-season salary costs nothing (tags must fit under the cap first;
  matches may then exceed it): an effect of the rules as modeled, not his value.
- After the fix (Dec 13 ~04:40 UTC): let everyone go $381, tag Lamb $372, tag Gibbs $347, RFA Gibbs $324, Jordan's
  plan $288. With RFA prices x0.7 (RFA spending $762): RFA Gibbs (3 years, $89) $344, let everyone go $335,
  tag Gibbs $322, Jordan's plan $273. `decide_designations_2027_rfa70.csv`.
- Not to be used for the Gibbs/Lamb decision until the offseason simulation is back-tested on 2025 and 2026.

## Offseason simulation back-test (Jordan 2026-12-12 21:47: "Yes")
`sim/offseason_backtest.py` replays the 2025 and 2026 offseasons from the league's records with the simulation's
rules: contracts = what each team kept minus that year's designations; RFA prices by the decide.offseason rule from
July values; the auction for every team from August values, money and roster spots. Compared with what happened:
- RFAs: 2025 $700 simulated vs $660 actual (15 RFAs), 2026 $567 vs $604 (17); per-player miss $10-11.
- Auction, with owners spending all their room: $1,016 vs $935 and $892 vs $746 (too high). Owners hold back about
  25% for FAAB (its budget is the remaining cap): 2022-26 spent 71-78% of positive room (params_auction_spend_share.csv,
  pooled 75%). With that: $875 vs $935 and $675 vs $746; player counts 60 vs 59 and 46 vs 45; per-player miss $6/$4;
  top prices close (St. Brown $96 vs $100, Jefferson $90 vs $92, Cook $86 vs $79). Other teams now spend 75% of room
  in the 2027 simulation; Jordan's own spending is his choice.
- So the mechanics hold up. The 2027 auction is short of money because of its inputs, not a broken rule: a loaded RFA
  class (Bijan, Gibbs, Smith-Njigba, Nacua from the 2023 draft, plus Cook and McCaffrey) at $103-137 each, on top of
  $1,397 of contracts, dead money, traded cap and rookie salaries. 2025-26 had $1,840-2,050 kept and $950-1,200 of room
  at the auction; the 2027 simulation has about $365.
- Not back-tested (no as-of records): which players each owner designates (decide.owner_plans) and year-ahead values.
- Re-run on the back-tested rules (Dec 13 ~04:30 UTC): let everyone go $433 (rfa x0.7: $409), tag Lamb $382, tag Gibbs
  $381, RFA Lamb $369, tag Hubbard $346, RFA Gibbs $339, Jordan's plan $288 ($275). The other nine teams hold about
  $365 of room after their designations (x0.75 spent), so the richest team buys stars near the second-richest's
  capacity (let everyone go: Gibbs $42, Chase $59, Taylor $42, Allen $18). That rests on decide.owner_plans (which
  RFAs owners designate and match), the one part with no back-test.

## Jordan's reads and the RB1 price (2026-12-12 23:09)
- Rules/reads recorded: designations are blind until the deadline (league.yaml `designations_visible: at_deadline`);
  Russ matches Bijan, Zach matches Smith-Njigba (p_keep 0.95), Matt maybe Cook (0.5), Johnny probably not McCaffrey
  (0.2) (config/owner_plans.yaml; observations.csv).
- Bidding fixed: a team stops buying once it has spent ~75% of its room, but the buy that crosses that can use all of
  its room (a star). Back-test: $954 vs $935 (2025), $757 vs $746 (2026); before, $875/$675.
- Fixed: Jordan was made the top RFA bidder whenever he had the most room (won McCaffrey for $103 in room-keeping
  plans). He no longer bids on others' RFAs unless a plan says so.
- "No RB1 has gone under ~$75": right. Top-6 RBs at auction 2021-26 sold for $68-108 (McCaffrey $108 twice). The
  simulation still sells Gibbs for $55-59 when he reaches the 2027 auction, because the other nine teams have about
  $420 of free room after their designations (2026: $953; 2025: $1,196) and the two richest buy Chase/Lamb first.
  History never had that little money, so it can't confirm or rule it out. Sensitivity `--stars-at-market 60`: any
  $60+ player costs Jordan his full market price (Gibbs $88).
- Rankings (three years): as modeled let everyone go $394, tag Gibbs $347, RFA Gibbs (Lamb to auction) $332, Jordan's
  plan $293 (#8). Stars at market: tag Gibbs $329, let everyone go $327, RFA Gibbs $326, Jordan's plan $293 (#4), tag
  Hubbard $275 (#10). Cook not matched: let everyone go $431, Jordan's plan $293 (#8). In every branch dropping the
  Lamb tag beats Jordan's plan by $33-92; keeping Gibbs by tag, by RFA or by re-buying him is a tie at market prices.

## 2026-12-13: Room plan adopted; deadline scan under it
- Jordan (2026-12-12): pass on the Max deal; score trades against the room plan; no limits on partners or assets.
  `config/owner_plans.yaml` now pins tag Gibbs 2027 (tag vs RFA undecided, a tie at market prices; the tag is the
  top plan as simulated and at market prices), Lamb and Hubbard to auction. Prices rebuilt; Jordan's outlook: 2027
  room $98, 2028 $228, 2029 $213. Strategy note sn-20261124-rfa-over-cap retired (RFA slots open again).
- Deadline scan (trade_search --top 15 plus targets Jefferson, D. Smith, Collins, Allen, Walker, St. Brown; then
  the best deals and combinations re-scored at 6,000 sims on the same draws): analyst_deadline_scan_20261213.csv.
  Best: Jefferson for Lamb (Qasim; you +$13, title 38% -> 42.5%, Qasim $0) and Walker + Egbuka for Dart,
  Washington, Fannin, Branch, Brazzell and the 2027 3rd (Ben; you +$45, Ben +$12). Together +$55, title 38% -> 45%.
- Found, not fixed: pick_tiers prices every 2nd- and 3rd-round pick the same (44 points: the tiers are by overall
  pick and 10+ covers both rounds). History (val_picks_realized) has 3rds at about 25 lineup points vs 40 for 2nds,
  so 3rds are overpriced (a 2029 3rd: model $18, history about $10) and 2nds slightly underpriced. Waiting for Jordan.
- Deadline timing: Jordan says the deadline is Monday morning of Week 14; deadline.md said "1 week until". Fixed.

## 2026-12-13: Deadline-week trades scored from the next week
- Jordan: score the two deadline deals as if Week 14 were over (the deadline is Monday morning; Jefferson has
  already played, Lamb is on bye). sim/season.py `inputs.moves_from_week`: moved players score for their old
  teams before that week and for the new ones from it (a played game's points stay with the old team).
  trades.live() sets it to Week 15 in the deadline week, so the trade search and the page use it too.
- Observation (Jordan, expires 2026-12-20): Lamb's only missed game is the Week 14 bye. The model had carried a
  Questionable tag to his next game (Week 15 play 34%). Scored both ways; the page uses Jordan's read.
- Re-scored (6,000 sims): Jefferson for Lamb +$13 -> +$11 (model's Lamb) / +$7 (Lamb plays Week 15); title
  37% -> 43%, but 1st place 88% -> 86% with a healthy Lamb (the value is the league playoffs, Vikings' games).
  Ben deal +$45 -> +$45 / +$41. Both +$52 / +$47, title about 37% -> 45-46%.

## 2026-12-13: FantasyPros rank timing back-test (projections/ecr_timing.py)
- Question (Jordan, after Gibbs sat and Vaki moved up): should fresh expert ranks count for more when news breaks
  late? DynastyProcess commits FantasyPros' weekly ranks about twice a day, so its history has Wednesday, Saturday
  and Sunday-morning (~4am Central) versions of each week. 30 weeks (2025, 2026 Weeks 1-13), Sunday games, 8,112
  player-weeks ranked in all three.
- Fresher is better, mostly where something changed. Rows whose position rank moved 12+ places from Wednesday to
  Sunday (283): rank-order correlation with points 0.09 (Wed) / 0.24 (Sat) / 0.30 (Sun); FantasyPros projection
  error 4.92 / 4.22 / 3.92. Other rows: 0.47 / 0.48 / 0.49 and 4.59 / 4.51 / 4.49.
- Against the model (2025 back-test blend, built on Saturday ranks): in news rows the model under-projects risers
  by 2.2 points a game, and the least-squares weight on Sunday's FantasyPros projection is 0.77 (moves of 6+, 540
  rows), 0.96 (8+, 335 rows, 80% range 0.79-1.13), 1.0 (12+). In other rows the model beats FantasyPros (4.13 vs
  4.48), so its weight there stays. Not applied yet: waiting for Jordan.
- Limit: the newest version in the history is Sunday ~4am Central, before the 90-minute inactive lists, so the
  value of a post-inactives version cannot be back-tested from it; a game-day collector would start that history.
- ecr_history.py refactored (commits(), _raw_version(), _to_players()); ecr_weekly_recent.csv rebuilt identical.
- Applied (Jordan: yes): risers of 8+ places since Wednesday get 0.9 weight on FantasyPros' latest projection
  (projections/ecr_news.py, params_ecr_news.csv; fallers left to the injury model, too few to fit). The coming
  week's ranks use the newest version up to Sunday's first kickoff. First run (Week 14 Monday game and pool):
  27 players moved, e.g. Tee Higgins +33 places (10.7 -> 13.6), Dylan Sampson +14 (11.3 -> 14.7).

## 2026-12-15: Last game's "Out" was read as this week's (Gibbs, Washington "likely back Week 17")
- Jordan: the return dates for Gibbs and Washington are horribly wrong and based on nothing.
- Cause: the league site keeps last game's designation until the team's first injury report of the new week
  (Wednesday). live_status() took that "Out" as Week 15's, so Week 15 was 0% and the return curve started a
  week late: Gibbs 0 / 41 / 62 / 70% for Weeks 15-18, "likely back Week 17".
- Fix (injury.py): for a team with no report yet this week, a game designation is last game's. A player who
  missed that game is "pending": this week's chance is the 2021-2025 share who played the next game after an
  Out/Doubtful miss (34% after one miss, 39% after two, 34% after three or more; params_injury_pending.csv),
  then the return curve one game on. One who played through it has no status. Gibbs now 34 / 62 / 70 / 75%,
  Washington 34 / 57 / 71 / 81%: "likely back Week 16". Wednesday's practice report replaces the base rate.
- Still a limit: before Wednesday the model knows only how many games he missed, not the injury (a day-to-day
  low-ankle sprain vs a multi-week shoulder). FantasyPros' rank moves (Washington +40 places) are flagged on
  the lineup card but do not move the chance of playing.

## 2026-12-15: FantasyPros rank as a signal of playing (projections/rank_play.py)
- Jordan: use the rankings to tell whether analysts think a player will play (yes to both uses; PFF stays a
  page-only supplement). Signal: this week's FantasyPros position rank over his usual one (median of his last
  four ranks in weeks he played); unranked = 99x.
- Pending (missed last game Out/Doubtful, no report yet this week), early-week ranks, 2025-2026 (222 rows):
  fit on 2025, tested on 2026 (102): log loss 0.691 -> 0.614, Brier 0.249 -> 0.210, AUC 0.50 -> 0.74 against
  the flat after-a-miss rate. Replaces it where a usual rank exists.
- Questionable (reports out), Saturday ranks, 2021-2025 (999 rows): the injury model's chance plus the rank,
  fit on 2021-2024, tested on 2025 (165): log loss 0.489 -> 0.474, Brier 0.159 -> 0.152, AUC 0.766 -> 0.786.
- For pending players, later weeks are now healthy-if-he-plays-now, else the return curve (they had dipped
  below this week). The lineup treats pending players as startable at their chance (they were excluded as Out).
- Week 15 now: Gibbs 72% (FantasyPros RB1, usual RB1), Washington 62% (WR17 vs usual WR7-10); Gibbs starts at
  FLEX (13.2 expected; win chance 67% -> 72%). Coefficients: params_rank_play.csv; check: val_rank_play.md.

## 2026-12-29: December free agents' dynasty upside (Jordan, strat-20261229231927: "no dynasty value at all? Not even high-upside players?")

`waivers._later_values` prices a free agent's RFA option from today's 2027 expectation: 0.88 x max(0,
lineup_2027 - what his RFA price buys at the auction). That ignores news between December and the
June-July designation, and the option is only used if he has risen by then, so the real value is
E[max(0, ...)] over that news, which is at least as high. Measured, not assumed:
- The option pays only near the top: from today's prices, RB about top 30, WR top 24, TE top 11, QB top 5
  by June redraft rank (his RFA price rises with him, and a $1-2 auction buy already brings 36-64 lineup
  points). Inside that tier it averages $5-7 to Jordan ($0.53 per discounted 2027 point), up to $15.
- 2019-2025: of the 15 best-scoring free agents per position each year (scoring no more than today's
  best free agents), 1 of 420 reached that tier the next June (a TE). Of the 15 best-ranked unrostered
  dynasty prospects per position (2020-2025), 9 of 360 did, and only 2 of them had scored little that
  season (the others were most likely in-season pickups the history does not record). Hit rate 0.3-2%.
  Output: `data/processed/analyst_dec_fa_rfa_upside_backtest_20261229.csv`.
- So the omitted part is worth about $0.10 per stash, under the rounding to whole dollars. Not added to
  the code: it would put +$0.1 on every stash card without changing a decision. Revisit if the hit rate
  is re-measured with December rankings (none collected before 2026).

## 2026-12-31 Playoff draft: "left at your 2nd pick" now means "if you wait on that position"
Jordan asked how the RB left at his next pick (Chase Brown, 20.0) could be below the backstop (8th RB,
Charbonnet 23.4). Two faults, both fixed: the depth table read that column from the draft where he took Walker
first (so it showed the 10th RB, a player he would never draft), and the draft-day helper removed the player
he'd skip from the rivals' pool. Both now answer "if you take something else first": the best RB left at pick 5
is Coleman 22.5 (the 9th RB), drop 9.1. That still sits below the 8th because 5 RBs are kept and 3 go in round 1
(Walker, Cook, Charbonnet); with FLEX, 10 RBs start across the four lineups (14 WRs), so the 8th/12th backstop is
shallower than playoff demand. The table now shows each player's rank at his position and how many start.
Same day, Jordan: the backstop should count every FLEX for each FLEX position ("the flex spot could technically
be any one of those positions"): 4 QB/K/DEF, 8 TE, 12 RB, 16 WR. Now derived from config/league.yaml
(`decide.playoffs.backstop()`: playoff teams x starters, plus the FLEX for RB/WR/TE), not hard-coded. It is the
worst case: the four FLEX spots are shared, and in the simulated draft 10 RBs, 14 WRs and 4 TEs start. The
rival draft rules (next_available, kdef_last, optimal) and the draft-day helper already counted FLEX demand
through each team's lineup, so only the backstop changed.
Same day, two more from Jordan:
- "Does the simulation de-prioritize positions without competition (all three rivals have a QB)?" Yes: the
  next_available rule counts as takers only the rivals that would start the best player left at that position;
  with none, waiting costs nothing and the position goes last (optimal's rollouts and kdef_last use the same
  rule). New test test_playoff_draft_waits_on_a_position_no_rival_can_use. A rival who keeps a QB but whose QB is
  worse than the best one left still counts: he would draft the better one. Right now Johnny is the only rival
  who can start a QB (Allen and Burrow beat the pool), which is why QB last costs about $2, not $0.
- "As flex spots fill, adjust the backstop at RB, WR and TE": the depth table's backstop is now after keeps (the
  Nth best still in the pool, N = open slots at the position plus every open FLEX across the four teams:
  `decide.playoffs.open_slots`, `backstop_after`), with the most possible (4/8/12/16) beside it; the draft-day
  helper recounts it after every pick ("Backstop now").
