# Chess Analytics Platform

[![CI](https://github.com/adarsxh/chess-analytics-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/adarsxh/chess-analytics-platform/actions/workflows/ci.yml)

Analyse your online chess games: ingest game history from Chess.com, run Stockfish
analysis, and explore results (win/loss/draw, rating progression, openings,
blunders and mistakes) through an API and a dashboard.

> **Status:** V1 complete. Chess.com ingestion, processing into a clean model, background
> jobs, an HTTP API, Stockfish analysis with move classification and accuracy, and a
> Streamlit dashboard (Phases 1–7). V2 in progress: Phase 8 (dashboard pages) and
> Phases 9–15 ("Analyse all", accuracy by month, weaknesses, time management, opponent
> countries, Great moves with MultiPV 2, studying positions on a board) and 16 (why a move
> is good or bad) done; see the roadmap.

## Architecture at a glance

A modular monolith in Python: one codebase with clear internal boundaries and two
runtime entrypoints, an **API** (FastAPI) and a **worker** (ingestion and engine
analysis). PostgreSQL is used for storage. The frontend is moving from Streamlit
(`frontend/`) to a Next.js web app (`web/`, ADR-043); both reach the backend only over HTTP.

- [Architecture](docs/ARCHITECTURE.md): components, boundaries, data flow
- [Decisions](docs/DECISIONS.md): architecture decision records (ADRs)
- [Data model](docs/DATA_MODEL.md): schema principles and tables

## Roadmap

| Version | Focus |
|---|---|
| V1 | Chess.com ingestion, Stockfish analysis, basic dashboard |
| V2 | Better analytics: a page per topic, then analysing all games, accuracy trends, weaknesses, time management, results by opponent country, Brilliant / Great moves (MultiPV 2), studying your own positions on a board, deeper openings (Phases 8–17) |
| V3 | Lichess next to Chess.com: Lichess ingestion (Phase 18, done), a platform switch in the dashboard (Phase 19, done) |
| V4 | Accounts: email + password sign-in and linked chess accounts (Phases 20–21, done), a combined Chess.com + Lichess view (Phase 22, done), daily automatic sync (Phase 23, done) |
| V5 | Staying signed in after a reload (Phase 24, done); a new Next.js web app replacing the Streamlit dashboard (Phases 25–31: scaffold, sign-in, every analysis page and the game page done; accounts next); then cloud deployment, managed DB, scalable workers, monitoring |
| V6 | Airflow orchestration, data quality, Parquet/Delta analytics |

**V2, still to come:**


## Development setup

Prerequisites: [uv](https://docs.astral.sh/uv/), Python 3.13 (uv can install it), Docker,
and Stockfish for engine analysis (`brew install stockfish`; the Docker image ships the
pinned version from `scripts/install-stockfish.sh`).

```bash
uv sync                          # create .venv and install the project + dev tools
cp .env.example .env             # local config; adjust passwords if you like
docker compose up -d db          # start Postgres 18 in Docker
uv run alembic upgrade head      # create/upgrade the database schema
uv run python -m chess_analytics.api      # API at http://127.0.0.1:8000 (docs: /docs)
```

Check it: `curl localhost:8000/health` (liveness) and `curl localhost:8000/health/ready`
(readiness, which also checks the database).

To run the full stack in containers (the same image CI builds):

```bash
docker compose up --build        # db → migrate (one-off) → api; Ctrl+C to stop
docker compose down              # stop containers (add -v to also delete DB data)
```

## Syncing games from Chess.com

```bash
uv run python -m chess_analytics sync <username>                  # incremental
uv run python -m chess_analytics sync <username> --full-refresh   # ignore stored ETags
uv run python -m chess_analytics sync <username> --platform lichess  # Lichess (default: chesscom)
```

Each monthly archive is fetched with its stored ETag, so unchanged months cost one cheap
`304 Not Modified` request. Games are stored as received in `raw.raw_games`; re-running
is always safe. Every sync is recorded in `raw.ingestion_runs`.

After fetching, `sync` processes new games into `core.games`, `core.game_players` and
`core.game_moves`. To (re)process on its own, e.g. after bumping `PARSER_VERSION`:

```bash
uv run python -m chess_analytics process            # everything that needs processing
uv run python -m chess_analytics process --limit 50
```

Games that are not processed (variants such as odds chess, or inconsistent data) are
listed with the reason in `core.processing_failures`.

## Analysing games with Stockfish

Each position is evaluated by Stockfish (600k nodes, 1 thread: reproducible; the best and
second-best lines, MultiPV 2: ≈ 1.2 s per position) and every move is labelled by how much
win probability it cost the mover: `best`, `excellent`, `good`, `inaccuracy`, `mistake`,
`blunder` or `forced` (ADR-024), and `great` for the best move when every other move would
have been a mistake or worse (ADR-034). These are this project's own classifications, not
Chess.com's. Games analysed with older settings keep their analysis; *Analyse all*
re-analyses them with the current ones.

```bash
uv run python -m chess_analytics analyse --player <user> --latest 5   # newest unanalysed games
uv run python -m chess_analytics analyse <game_id> [<game_id> ...]
```

Re-running is safe: up-to-date games are skipped, a new classifier version re-labels the
stored evaluations without the engine, and different engine settings add a new analysis
next to the old one. A game whose moves changed since its analysis is analysed again.

The worker does this automatically: after each sync it queues the player's 20 newest
unanalysed games (`CHESS_AUTO_ANALYSE_LATEST_N`, 0 = off) as background work, and
`POST /api/v1/games/{id}/analysis` queues any other game ahead of that. Older games are
analysed only on request: `POST /api/v1/players/{username}/analysis` ("Analyse all")
queues every game not yet analysed behind all other work, and `DELETE` on the same URL
stops it (queued games are withdrawn; running ones finish). One worker analyses ~20 games
in ~13 minutes on an Apple M-series core; each extra worker adds a core
(`docker compose up --scale worker=4` ≈ 3–4 minutes).

## Background worker

Long-running work (syncs and engine analysis) runs in a separate worker process
that takes jobs from a Postgres queue (`ops.jobs`).

```bash
uv run python -m chess_analytics.worker               # run a worker (Ctrl+C finishes the current job)
uv run python -m chess_analytics request-sync <user>  # queue a sync for it
```

In Docker, `docker compose up` starts `CHESS_WORKERS` workers (from `.env`, default 1)
next to the API, each capped at one CPU core (an analysis is single-threaded, so more
would not help it). For a big "Analyse all", run more: set `CHESS_WORKERS=8` in `.env` (or
`docker compose up -d --scale worker=8`). Docker Desktop's own limit caps all containers
together (Settings → Resources → CPUs, default 4 here), so raise it to at least the worker
count + 2 for the database, API and dashboard. Results don't depend on the core a game ran
on: the engine stops after a fixed number of nodes, not after a time limit.

Duplicate requests (same player, same game) return the job already queued; failed jobs
are retried with backoff (30 s, 2 min, 8 min). The worker starts Stockfish on its first
analysis and keeps it running for the next ones. Stopping workers is safe at any time:
queued jobs wait in Postgres, and a job cut off mid-analysis is picked up again.

## API

Interactive docs: http://127.0.0.1:8000/docs (with the API running). Business endpoints are
versioned under `/api/v1`; `/health` and `/health/ready` are not.

**Every `/api/v1` endpoint needs a session** (ADR-039) except register and login: send
`Authorization: Bearer <token>` with the token they return. Player endpoints take
`platform=chesscom|lichess` (default `chesscom`).

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/auth/register` | Create an account (`email`, `password` of 10+ characters) and sign in → token |
| POST | `/api/v1/auth/login` | Sign in → token (30 days) |
| POST | `/api/v1/auth/logout` | End this session |
| GET | `/api/v1/me` | The signed-in user and their linked chess accounts |
| POST | `/api/v1/me/players` | Link a chess account (`platform`, `username`) and queue its first sync |
| DELETE | `/api/v1/me/players/{platform}/{username}` | Unlink an account (its games stay) |
| GET | `/api/v1/me/stats/{view}` | Any stats view below, over all your linked accounts together (ADR-040) |
| POST | `/api/v1/players/{username}/sync` | Queue a sync → `202` + job (duplicates return the same job) |
| GET | `/api/v1/jobs/{job_id}` | Job status: queued / running / succeeded / failed / cancelled |
| GET | `/api/v1/players/{username}` | Profile and win/loss/draw record |
| GET | `/api/v1/players/{username}/games` | Games, newest first: `limit`, `offset`, `time_class`, `outcome`, `rated` |
| GET | `/api/v1/games/{game_id}` | One game with both sides and moves (`include_moves=false` to skip) |
| GET | `/api/v1/players/{username}/stats/overview` | Wins / draws / losses: total, by time class, by colour |
| GET | `/api/v1/players/{username}/stats/rating-history` | Rating after the last rated game of each day, per time class |
| GET | `/api/v1/players/{username}/stats/openings` | Most played openings per colour (`group_by=family\|name`, `limit`) |
| GET | `/api/v1/players/{username}/stats/games` | The games, newest first, by page (`outcome`, `limit`, `offset`), with our accuracy and errors (ADR-046) |
| GET | `/api/v1/players/{username}/stats/accuracy` | Accuracy and errors per analysed game, with coverage |
| GET | `/api/v1/players/{username}/stats/accuracy-by-month` | Accuracy and errors per calendar month (UTC), with each month's coverage |
| GET | `/api/v1/players/{username}/stats/weaknesses` | Share of each move label (best … blunder) by game phase and by position, results and accuracy by opponent strength |
| GET | `/api/v1/players/{username}/stats/countries` | Results and accuracy by the opponent's country, with how many games have one yet |
| GET | `/api/v1/players/{username}/stats/explorer` | Opening explorer: the moves played after a line (`color=white&moves=e2e4,e7e5`), how often and your score after each |
| GET | `/api/v1/players/{username}/stats/moves` | The moves behind one chart segment (e.g. `dimension=think_time&bucket=30s_plus&label=blunder`), newest first, with the engine's best move |
| GET | `/api/v1/players/{username}/stats/time` | Share of each move label by clock left and by think time, results of games that reached time trouble |
| POST | `/api/v1/games/{game_id}/analysis` | Queue a Stockfish analysis → `202` + job (duplicates return the same job) |
| GET | `/api/v1/games/{game_id}/analysis` | Evaluation of every position and a label for every move (`404` until analysed) |
| GET | `/api/v1/games/{game_id}/moves/{ply}/explanation` | Why a move is a blunder, mistake or Great move: the tactic, what it costs, what to play instead |
| POST | `/api/v1/players/{username}/analysis` | "Analyse all": queue every game not yet analysed, behind other work → `202` + job |
| GET | `/api/v1/players/{username}/analysis` | Analysis progress: total, analysed, queued and running games |
| DELETE | `/api/v1/players/{username}/analysis` | Stop "Analyse all": withdraw its queued games (running ones finish) |

All `stats` endpoints accept `time_class`, `since` and `until` (dates, inclusive, UTC).
Accuracy is this project's own (ADR-026), so it differs from Chess.com's.

## Web app (new, in progress)

A Next.js app in `web/` (ADR-043), replacing the dashboard below page by page. Run with the
stack (`docker compose up -d`) and open http://localhost:3000, or develop it with
`cd web && npm install && npm run dev`. The browser talks only to the web app; its server
calls the API with your session, kept in an HttpOnly cookie. Done so far: sign in, create
an account, sign out, the app frame, and the **Overview**: key numbers (rating with trend,
score, accuracy, blunders), rating history per platform and time control, *What stands out*
(the dashboard's findings, same thresholds), blunders by think time and most played
openings. A top bar picks the platform (All, Chess.com, Lichess), time control and period;
they live in the URL, so a view can be bookmarked; *Sync now* syncs the linked accounts.
**Openings**: best and weakest opening per colour (10+ games), the opening explorer on a
real board (pick a move in the table, drag it, or click a piece to see its legal squares,
blue where the move came up in your games, then click a square; ← goes back; the line is in the URL, so
the browser's Back works too), and results per opening family or full name for White and
Black. **Accuracy** and **Time**: key numbers, monthly accuracy and errors, your moves by
game phase, position, clock left and think time as clickable bars (a segment lists those
moves; a move opens in a side panel with the board, your move and the engine's best as
arrows, and *Show why*), results by opponent strength, accuracy per game with a 25-game
average, and *Analyse the rest* with live progress (one platform at a time). The Overview's
findings link straight to their moves. **Opponents**: score by the opponent's country
(chart with your overall score as a line, table, minimum games). **All games**: every game
with result, accuracy and errors, filtered like the other pages and paged; a game opens in
a side panel with your Great moves and errors, each on the board. **Game page**
(`/games/<id>`, from *Open full game* or a move's *Open in game*): step through the whole
game on a board (← → Home End, or click a move; `?ply=` in the URL opens the same move),
your win chance through the game with your errors marked (click to jump), the engine's
best line with an arrow, your Great moves and errors marked in the move list with *Show
why*, the clocks, and *Previous / Next key move*. Move a piece to try your own idea from
any position; ← or Esc goes back to the game. See `web/README.md`.

## Dashboard

A Streamlit app in `frontend/` (its own project and image; it reaches the backend only
through the API, ADR-005 / ADR-027). **Sign in or create an account first**; you stay
signed in across reloads and tabs for 30 days, until you sign out (ADR-042). *My accounts* links your Chess.com and Lichess accounts. Pick a platform (or *All*: every
linked account together; ratings stay per platform), a
player (your linked account by default) and optional time class / dates in the sidebar;
they apply to every page. **Statistics** pages: *Overview* (headline numbers,
*What stands out*: up to four findings in plain words, each opening the moves behind it;
results by time class and colour, rating history), *Openings* (results per opening, as White
and as Black, and an opening explorer: walk through your own games move by move, with your
score after each move) and *Accuracy* (accuracy, error rates by month, good moves and errors by game phase, winning
or losing, opponent strength) and per analysed game, with how many
games are analysed, and *Analyse all* / *Stop* for the older games, with live progress)
*Time* (games that reached time trouble and the score in them; every move label by clock
left and by time spent on the move; timed games only) and *Opponents* (your score by the
opponent's country, with a minimum number of games; countries are fetched in the background
after each sync).
**Clicking a segment** of a move chart (Accuracy, Time) lists those moves, e.g. every
blunder after a 30 s+ think; selecting one opens it on the study board.
**Games**: the player's games; select one to open it. **Game**: both sides'
accuracy, the evaluation over the game with your Great moves and errors marked, your moves
with their labels (a switch adds your opponent's), and an *Analyse* button for games outside the latest 20. Opened at a move
(`?ply=`), it starts with the **study board**: the position before the move from the
mover's side, the move played as an arrow, the engine's best move and line hidden until
*Show best move*, which also explains why the move was a blunder, mistake or Great move
(ADR-036). ◀ / ▶ replay the game one move at a time (moves strip and evaluation
beside it), *Play the best line* / *Play their answer* step through the engine's lines,
and ⏮ / ⏭ jump to your previous or next move. *Sync from Chess.com* (or *Lichess*) in the sidebar
queues a sync and follows it until it finishes.

```bash
docker compose up --build            # whole stack; dashboard at http://127.0.0.1:8501
# or natively, with the API running on :8000:
cd frontend && uv sync && uv run streamlit run app.py
```

`CHESS_DASHBOARD_API_URL` points it at another API (default `http://127.0.0.1:8000`).

Running containers keep the code they were built with: after pulling or merging changes,
`docker compose up -d --build` rebuilds what changed and applies new migrations (the
database volume is kept).

## Database migrations

The schema is managed by [Alembic](https://alembic.sqlalchemy.org/). Migrations run as an
explicit step, never at app startup (ADR-020).

```bash
uv run alembic upgrade head      # apply pending migrations (run after every git pull)
uv run alembic current           # which revision is the database on?
uv run alembic history           # list all migrations
uv run alembic check             # fails if models changed without a migration
uv run alembic revision --autogenerate --rev-id 0002 -m "describe change"
```

Always read an autogenerated migration before committing it: autogenerate is a draft,
not a guarantee.

## Running tests

```bash
uv run pytest                    # unit + engine tests; integration tests are skipped
CHESS_TEST_DATABASE_URL=postgresql+psycopg://chess:change-me@localhost:5432/chess_analytics \
  uv run pytest -m integration   # integration tests against the compose Postgres
uv run pytest -m live            # opt-in: smoke test against the real Chess.com API
uv run ruff check . && uv run ruff format --check .   # lints frontend/ too
(cd frontend && uv run pytest)   # dashboard: API client, tables, pages (Streamlit AppTest)
(cd web && npm test && npm run lint && npm run typecheck)   # web app (Vitest, ESLint, tsc)
```

Live tests are excluded by default and never run in CI; all other tests use mocked HTTP
with synthetic data. Engine tests (`tests/engine`) run a real Stockfish found on `PATH`
(or `CHESS_TEST_ENGINE_PATH`) and are skipped locally if none is installed; CI installs
the pinned version and requires them.

End-to-end tests run the whole stack in Docker, with Chess.com replaced by a local stub
and a real Stockfish analysing the synced games (CI runs them on every PR). The e2e stack
is a separate compose project (`chess-analytics-e2e`, API on 18000, dashboard on 18501), so it runs
alongside your development stack and its `down -v` only removes its own database:

```bash
docker compose -f compose.yaml -f tests/e2e/compose.yaml --env-file .env.example up -d --build --wait
uv run pytest -m e2e
(cd frontend && uv run pytest -m e2e)   # dashboard pages against the real e2e API
docker compose -f compose.yaml -f tests/e2e/compose.yaml --env-file .env.example down -v
```

## Contributing workflow

`main` is protected: every change goes through a short-lived branch and a PR, and CI
(`lint`, `test`, `docker`) must pass before squash-merging. See ADR-013.

```bash
git checkout -b feat/<topic>
# ...commit...
git push -u origin feat/<topic>
gh pr create --fill
gh pr checks --watch             # wait for CI
gh pr merge --squash --delete-branch
```

## Project layout

```
src/chess_analytics/   application package (one subpackage per component)
tests/                 unit, integration, engine and e2e tests
frontend/              Streamlit dashboard: separate project, image and tests
web/                   Next.js web app (ADR-043), replacing the dashboard
compose.yaml           local stack: Postgres, migrate, API, worker, dashboard
Dockerfile             multi-stage API / worker image (includes Stockfish)
alembic.ini            Alembic config (DB URL comes from settings)
migrations/            schema migrations (versions/ = history)
src/…/storage/models/  table definitions, one module per Postgres schema
.github/workflows/     CI pipeline
.github/rulesets/      branch protection for main (as code)
docs/                  architecture, decisions, data model
```
