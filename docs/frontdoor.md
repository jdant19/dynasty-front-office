# Front door and decision journal

The front door is one published page, in four tabs: Today (decisions one line each, opened for the
detail; questions; discussions; send), This season (Jordan's remaining matchups with win chances, his odds
week by week, league standings and outlook), Future (cap and strength by year, the offseason plan and its
alternatives, the contract grid, picks) and Data (data health, and the weekly projection scorecard from
`dfo.projections.scorecard`: each finished week's pre-game projections against what was scored, with drift flags). It is: https://claude.ai/artifact/3ck3di3wxuyLSpfkJnkVEw
(source: `frontdoor/front-office.html`, private to Jordan). The season and future tabs come from
`dfo.frontdoor.views` (season.json, future.json, folded into the brief by the export); the odds trend
is a replay cached in `data/processed/sim_2026_trend.csv` (one row per finished week).

## How data moves

1. The GitHub engine (`.github/workflows/engine.yml`) ends its daily, waivers and trades jobs with
   `python -m dfo.frontdoor.export`, which writes `data/frontdoor/brief.json` and appends any changed
   recommendation to `data/journal/recommendations.csv`.
2. GitHub's own schedule runs late (5 to 9 hours on 2026-11-15 to 17), so the scheduled Claude task
   "Front office sync" (about 6:41am and 3:41pm Central) starts the engine itself, waits for it, then
   runs the sync below. GitHub cannot write to the page; only a Claude session can.

## Page database

| Path | Written by | Contents |
|---|---|---|
| `brief/today` | the sync | `{json, made_at, week}`; `json` is brief.json as a string |
| `responses/{decision id}` | the page | `{id, verdict, reason, recommendation, at}`; one per decision, overwritten when Jordan changes his mind |
| `answers/{question id}` | the page | `{id, answer, at}` |
| `threads/adhoc-<YYYYMMDD>-<slug>` | any Claude session | an ad-hoc question Jordan raised in a session on the repo and its answer; shown under "Discussions" (CLAUDE.md, "Ad-hoc questions") |
| `threads/{decision id}` | the page, then the sync | `{id, title, recommendation, messages: [{role: you / claude / sync, text, at}], status: open / requested / answered, requested_at}`; "Discuss" on a decision card. "Ask now" answers on the page from the brief alone; "Send to the sync" sets `status: requested` |
| `threads/strat-<YYYYMMDDhhmmss>` | the Strategy tab, the analyst, the sync | an open strategy conversation: `{id, title, messages: [{role: you / claude / analyst / sync, text, at}], status, requested_at, handoff: code / sync, summary: {do, by, why, updated, source, status: open / closed}}`; `summary` is "Where it stands" at the top of the conversation and a line on Today (answer format: CLAUDE.md) |
| `strategy_notes/{id}` | the Strategy tab | something Jordan asked to remember or a conclusion he confirmed: `{id, at, source, topic, note, status}`; journaled to `data/journal/strategy_notes.csv` |
| `pack/players`, `pack/teams`, `pack/memory`, `pack/rules` | the sync, the analyst | the league data pack and the strategy memory (`dfo.frontdoor.pack`), each `{json: <file as a string>}` |
| `requests/R<YYYYMMDDhhmmss>` | the page, then the refresh session | an on-demand re-run: `{id, job: everything / lineup / waivers / trades, card, card_title, note, status: starting / started / queued / running / done / failed, at, started_at, finished_at, summary, why}` |
| `playoffs/draft` | the sync | `{json, made_at}`; `json` is `data/frontdoor/playoff_draft.json` (`dfo.frontdoor.playoff_draft`): the Playoffs tab, shown only when `open` |
| `history/all` | the sync | `{json, made_at}`; `json` is `data/frontdoor/history.json` (`dfo.frontdoor.history`) as a string: the History tab |
| `notes/{auto id}` | the page, then the sync | `{id, kind, text, asset_id, asset_ids, filename, at, status}`; the page writes `status: waiting`; the sync sets `status` (saved, entered, question) and a one-line `result`, which the page shows under "Recently sent" |

## The sync (what the scheduled task does)

0. Refresh the league site first, then the engine. The engine reads rosters, transactions and cap from the
   collector's latest committed snapshot, and GitHub's own collector schedule runs hours late, so a sync
   that only starts the engine misses moves Jordan made since (2026-11-18: his Ravens-for-Lions swap).
   a. `gh api -X POST repos/jdant19/dynasty-front-office/actions/workflows/collect.yml/dispatches -f ref=main`;
      wait for that run (`gh run list -w collect -L 1`, then poll `gh run view <id>`), at most 10 minutes.
   b. `gh api -X POST repos/jdant19/dynasty-front-office/actions/workflows/engine.yml/dispatches -f ref=main
      -f inputs[job]=daily`; wait for that run the same way, at most 20 minutes. (REST: `gh workflow run`
      uses GraphQL, which is blocked.) Dispatch each once. If either cannot be started or fails, carry on
      with what is committed and say so in the summary.
1. `git pull`; note the engine run's result from `data/processed/run_log.csv`.
2. Read `responses`, `answers`, `notes`, `threads` and `strategy_notes` from the page database (ArtifactData list) and write them as
   `{"responses": [...], "answers": [...], "notes": [...], "threads": [...], "strategy_notes": [...]}` to a scratch file; run
   `PYTHONPATH=src python -m dfo.frontdoor.ingest <file>`. Rows already saved are skipped.
3. For each new note with files (`asset_ids`, or `asset_id` on older notes): download each (Artifact read
   with `path` = the asset id) into `data/raw/screenshots/2026/` as `<date>_<note id>_<n>.<ext>`, and look at
   it. A league scoreboard for a finished week is entered in `data/processed/results_2026.csv` (fill the
   scheduled row for each matchup) and Jordan's matchup page in `jordan_lineups_2026.csv` (every slot, Yahoo
   projection, points, status), the same way earlier weeks were, only when every number is legible and the
   starters add up to the total shown; otherwise a question goes in the queue. Skip a week already entered
   with the same numbers.
4. Every other new note is classified (rule, principle, parameter, observation: CLAUDE.md). Observations
   are recorded; anything that would change a rule, principle or parameter becomes a question to Jordan,
   never an automatic change. Set the note's status in `data/journal/notes.csv` and on its page document
   (ArtifactData update: `status` = entered / saved / question, `result` = one line on what was done).
4b. Threads with `status: requested` (Discuss → "Send to the sync"): re-check the decision with the full
   data, as CLAUDE.md asks for pushback (re-run the module or the evaluation behind it, look at the inputs
   Jordan questions), then either hold with reasons or change it and say why. If the fault is in the
   system, fix it (classify it: rule, principle, parameter, observation) and re-run. Reply by appending
   `{role: "sync", text, at}` to the thread's messages and setting `status: "answered"` (ArtifactData
   update pinned to the version read). Add the threads to the ingest dump (`"threads": [...]`) so every
   message lands in `data/journal/threads.csv`.
4c. Requests with `status: queued` (a Re-run the page could not start): do them as the "Front office refresh"
   task would (its prompt: re-run the job, check the note, mark done with a summary).
5. If results or other inputs changed, re-run `dfo.sim.dial` and `dfo.decide.deadline` (Weeks 10-14), then
   `dfo.frontdoor.views` (season and future tabs), `dfo.frontdoor.pack` (Strategy tab data and memory) and
   `dfo.frontdoor.export`; write the four `pack/*` documents (one ArtifactData batch, each pinned to the
   version read); then write `brief/today` with the new brief.json (pin `if_version` to the version
   just read).
5b. If results, trades or grades changed, run `PYTHONPATH=src python -m dfo.frontdoor.history` and write
   `history/all` as `{json: <history.json as a string>, made_at}` (pinned to the version read).
5c. Playoffs tab: run `PYTHONPATH=src python -m dfo.frontdoor.playoff_draft` and write `playoffs/draft` as
   `{json: <playoff_draft.json as a string>, made_at}` (pinned). It is `open: false` until Jordan clinches.
6. Commit `data/journal`, `data/frontdoor`, `data/raw` and any processed tables with a message saying
   what came in; push.

Nothing in the sync proposes, bids or submits anything in the league.

## Game day (added 2026-12-11)

Three scheduled Claude tasks, "Front office game day" (Sat/Sun ~11:06am Central, after inactives for noon
games; Sat/Sun ~2:01pm, before the late games; Mon/Thu/Sat ~5:51pm, before night games): refresh the league
site (collect.yml), run `python -m dfo.run gameday` locally (projections with the latest statuses, lineup,
waivers, roster spots, pack, brief), write the brief and pack to the page, commit. The final summary starts
"LINEUP CHANGE:" when a starter, a fallback or an Out starter changed, so the push notification says so.
Why: Jordan's chat sessions clustered around Thursday kickoff and Sunday late morning (2026-12-10 review);
the page only changed at 6:41am and 3:41pm.

The lineup card shows each starter's kickoff and FantasyPros rank; a Questionable starter's fallback uses only
players whose games start no earlier than his (inactive news comes 90 minutes before his kickoff), names a
free agent who plays later when one beats the bench, and projects a handcuff as the lead back when his lead
sits; a starter ranked 8+ spots below a bench player at his position is flagged with the reason. The waiver
card shows the kickoff each move must beat, and "Roster spots" (decide/bench.py): IR moves, injured players
holding active spots, handcuffs.

## Strategy tab

Open strategy conversations. The page's Claude answers at once with tools over the data pack (every
rostered player and the best free agents with contracts and values, all ten teams with odds, cap, picks,
tendencies and observations, the league rules, the brief) and starts from the strategy memory (Jordan's
plan, standing strategy notes, his outlook). It cannot re-run models: "Run it in the models" marks the
conversation `status: requested` and starts the "Front office analyst" scheduled task through the Claude
Code connector (`fire_trigger`, trigger `trig_011UZ6QdFFvH937GqyCF2uVi`, with the thread id). That Code
session reads the conversation, re-runs what the question needs, replies as `role: analyst`, and keeps
any settled conclusion in `data/journal/strategy_notes.csv` (and the page's `pack/memory`). If the page
cannot start a session (no connector, no consent) the conversation waits for the next sync (step 4b).
"Remember…" writes a strategy note directly.

## Re-run

"Re-run now…" (top of Today) and "Re-run this" (each decision card) write a `requests/*` document and start
the "Front office refresh" scheduled task (trigger `trig_01KEU8RQEGqjHMSidZi4ssoJ`) through the Claude Code
connector. That session refreshes the league site and runs the engine job (`daily` for everything, else
`lineup`, `waivers`, `trades` or `playoffs`), checks the optional "what looks off" note against the data (fixing the
system with a test when it is at fault), rebuilds views, pack and brief, writes them to the page, and
marks the request done with a short summary (also posted to the card's thread). If the page cannot start
a session the request is `queued` and the next sync runs it (step 4c).

## Decision journal (`data/journal/`)

| File | One row per |
|---|---|
| `recommendations.csv` | a recommendation the first time it is made or whenever its text changes |
| `responses.csv` | each agree / disagree Jordan records (a changed verdict is a new row) |
| `questions.csv` | each question in the queue, both directions, with its answer |
| `notes.csv` | each note or upload from the page, with what was done with it |
| `threads.csv` | each message in a Discuss thread or Strategy conversation (Jordan, the page's Claude, the analyst, the sync) |
| `strategy_notes.csv` | each standing strategy note (asked to remember, or settled by the analyst); `status` active or retired |

All four are append-only. Following (what Jordan actually started, bid and traded against the
recommendation) is matched from `jordan_lineups_2026.csv`, the site transactions and trades; the
weekly follow report is the next step.

## PFF ranks (a supplement, 2026-12-13)
Two scheduled tasks bound to Jordan's computer read PFF's weekly rankings (Half PPR) through his signed-in
Chrome about 25 minutes before each game-day update: Sat/Sun 10:41am and 1:41pm, Mon/Thu/Sat 5:26pm Central.
They write the page database document `pff/weekly` ({season, week, scoring, pff_updated, read_at, checked_at,
status, source, rows: [{name, pos, team, rank}]}): read_at is the last good read, checked_at the last attempt;
a check that gets no new ranks updates only status and checked_at, keeping the last good rows. The page shows a PFF
column on the lineup card and PFF's rank beside waiver adds, with when it was read. It is a second opinion
only: nothing in the engine reads it, and PFF's rows are never saved to this repository (it is public;
PFF's rankings are subscriber content). The runs need his Mac awake with Chrome and the extension running.

2026-12-29 fix (every read since Week 15 had failed). Tested in Jordan's Chrome: PFF's page keeps its tab busy
10-30 seconds after each load, so screenshots and page reads time out and calls drop the connection; the runs
gave up after about 1.5 minutes. Midweek the page also shows "New Rankings Coming Soon!", which the runs read
as a failure. The runs now open `weekly?pos=<P>&scoring=halfPPR` per position (the address sets Half PPR; no
clicking), read the ranks with one script that waits inside the page for at most 25 seconds and scrolls to
load more (`collectors/pff/read_rankings.js`, kept in the task prompts too; read 100 WRs in 19 seconds in the
test), retry a timed-out step up to 4 times, and record "not published yet" as such. PFF's own data API needs
a key and is not used. The Data tab's data-health table now lists PFF (page side, from `pff/weekly`): stale when
the ranks are not this week's or the latest check failed.

## Fresh FantasyPros ranks on game day (2026-12-13)
Dispatched collect runs (the game-day runs, just after inactives, and the syncs) also read FantasyPros' weekly
pages directly (collectors/fetch_rankings.py, data/snapshots/rankings/fantasypros/latest.csv). The
projections use that read for the coming week when it is newer than the DynastyProcess copy, which stops
around 4am Central on Sunday.

## History tab (2026-12-21)

Jordan asked to see his record and other owners' through the league's life, to search trades and season
finishes, and to compare owners on results ("who's the best owner we've had and how has it changed").
`dfo.frontdoor.history` builds `data/frontdoor/history.json`; the page reads it from `history/all`.

- Search: one box over trades (player, pick or cap text, owner, season, trade id), seasons ("2019" shows
  that season's final standings) and owners (an owner's name opens his record below).
- Best owner: a sortable table with an era filter (all, 2013-2019, 2020 on, last 5). Default sort is net
  profit in the dollars actually paid: entry fee and prizes were 25% of today's in 2013-2018 and 50% in
  2019-2023 (Jordan 2026-12-21; `config/league.yaml` payouts.history), so a season's net is that share of
  today's net. This matches the league sheet's profit for all 13 owners (tested). Then regular-season
  titles (1st after the regular season, the league's biggest goal: Jordan 2026-12-21) before playoff titles,
  average finish, playoff trips, lineup rank and graded trades that paid off.
- Trade payouts stay at today's prize table for every season, so trades from different eras compare on one
  scale (Jordan 2026-12-21: keep it); only owners' net profit uses the dollars actually paid.
- How it has changed: running net profit by owner (Jordan and one chosen owner highlighted) and a finish
  grid, owners by seasons, with champions and runners-up marked.
- Record: an owner's seasons (2026 in progress from results_2026.csv) and his trades with each side's
  payout $. Each trade is graded alone (seasons re-run without that one trade), so trades that helped the
  same title each get the credit; the page says they don't add to a total and never sums them.
- Ranked questions in the search box (Jordan 2026-12-23): "10 best trades", "10 worst trades", "most
  lopsided trades", "best seasons", "worst seasons 2019-2023", "best 3 season run", "best 5 season run since
  2019", "Jordan's best trades", with an optional count, owner and years. Trades rank on each side's graded
  payout (lopsided: winner's payout less the other side's). Seasons and runs rank on net profit at today's
  prize table (`net_today`) so eras compare, ties to the better regular-season finish / more regular-season
  titles; the dollars actually paid show beside it. A run is N straight seasons by one owner; an owner's
  overlapping runs show once. Parsing is plain rules in the page (`hParseRank`), no model call.
- Gaps shown on the page: no 2017 trades in the records; trades from the last two seasons are not graded yet.

## Playoffs tab: the league-playoff draft (2026-12-31)

Jordan asked for the playoff draft on the page, opening once he has (statistically) clinched a playoff spot
and not run otherwise, with what strat-20261231030606 covered. Gate: his `p_top4` in sim_2026.csv at or
above `config/settings.yaml` playoffs.clinch_p_top4 (0.995). Below it `dfo.run daily` skips the
rival-optimal draft (`dfo.decide.playoffs --optimal`, about 8 minutes) and `playoff_draft.json` is
`{open: false}`, so the tab button stays hidden. (The gate reads the previous run's simulation, so it opens a
day after the clinch at most.) The adds card (`dfo.decide.playoffs`) runs while he can still make the playoffs.

The tab: Do/By/Why (his best pick order against rivals who all draft optimally; orders within $3 after the
same first pick are called a wash); the four teams' seeds, title odds and lineup points; his pick orders
priced for all four teams; each team's keeps; the simulated draft board and final lineups, switchable
between rivals drafting optimally and the owners' habit (K/DEF last); how fast each position thins out
(best available, left at his 2nd pick, backstop: 4th QB/K/DEF, 8th TE, 12th RB, 16th WR, every FLEX counted,
`decide_playoffs_depth.csv`); players worth adding before Week 18 (free agents first; rostered names are out
of reach after the trade deadline).

Changes the same day (Jordan: "make the tab hidden but accessible ... rerun the sim on demand", and yes to a
draft-day helper):
- Hidden but reachable: before the clinch the tab button is hidden, and the Season tab shows a "Playoff draft"
  link with his playoff chance; the tab then shows a banner and the last run, drafted as if he gets in
  (`decide.playoffs.likely_seeds` puts him in the 4th seed when he is not in the most likely four).
- Re-run: "Re-run the playoff sim" on the tab (and "Playoff draft sim" in Re-run now…) starts the Front office
  refresh session with job `playoffs` (`dfo.run playoffs`: rosters, season odds, both draft sims, the tab data),
  whether or not he has clinched; that session writes `playoffs/draft`.
- Draft day: he marks each pick (and fixes keeps) as the real draft happens; state is in `playoffs/live`
  ({picks: [{team, player, pos, at}], keeps, at}) so it survives a reload and follows him across devices. The
  page works out who is on the clock (seed order, no snake, a team stops when its starters are full) and his
  best pick: for each position he still needs, the best available now vs the best likely left at his next turn,
  with rivals in between played out by value over next available (the engine's next_available rule). The pool
  is `decide_playoffs_pool.csv` (top 60 per position, expected playoff points). This is a quick heuristic; the
  priced pick orders above come from the full rival-optimal simulation.
