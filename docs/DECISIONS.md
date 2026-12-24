# Architecture Decision Records

Each significant decision is recorded here and never silently edited. If a decision
changes, add a new ADR that **supersedes** the old one and mark the old one accordingly.

**Status values:** Proposed · Accepted · Superseded by ADR-XXX · Deprecated

**Template**

```
## ADR-XXX: Title
- Status / Date
### Context        what problem forced a decision
### Decision       what we chose
### Alternatives   what else we considered
### Consequences   trade-offs; what this enables and what it restricts
```

---

## ADR-001: Modular monolith

- **Status:** Accepted · **Date:** 2026-11-11

### Context
We need clear separation between ingestion, parsing, engine analysis, analytics, storage
and the API, and room to grow. The team is a single developer.

### Decision
One Python codebase with one package per component and an inward dependency rule
(see ARCHITECTURE.md). It runs as two backend processes, API and worker, built from
the same code.

### Alternatives
- **Microservices:** independent deployment and scaling, but network calls, distributed
  failures and operational overhead with no requirement justifying them.
- **Single script / notebook:** fastest to start, but no boundaries; every extension
  becomes a rewrite.

### Consequences
- (+) Simple to develop, test and deploy; refactoring across components is cheap.
- (+) Clean module boundaries mean a component could be extracted into a service later.
- (−) Boundaries are enforced by convention and review, not by the network. We may add
  an import-linting rule later.

---

## ADR-002: PostgreSQL as the primary datastore

- **Status:** Accepted · **Date:** 2026-11-11

### Context
The API and the worker write concurrently. We need raw payload storage, transactional
upserts for idempotency, and a database that will still fit multi-user V4/V5.

### Decision
PostgreSQL (Docker locally, managed later). Raw payloads stored as `JSONB`.
Schema managed with Alembic migrations.

### Alternatives
- **DuckDB:** excellent analytics engine, but allows only one writing process. The API
  and the worker would conflict over the file lock. Better suited as a future analytics
  or export layer.
- **SQLite:** simplest, but same weakness with concurrent writes; outgrown by V4.

### Consequences
- (+) Concurrency, transactions, JSONB, `SKIP LOCKED` queue (ADR-003), clear path to managed Postgres.
- (−) Docker required from day one; tests need a real Postgres (CI service container).
- Future: Parquet/DuckDB/Delta can be added as *derived* analytics stores without
  replacing Postgres as the system of record.

---

## ADR-003: Postgres-backed job queue with a separate worker

- **Status:** Accepted · **Date:** 2026-11-11

### Context
Ingesting archives takes seconds to minutes; analysing a game with Stockfish takes
roughly 10–60 s. This cannot happen inside an HTTP request.

### Decision
A `jobs` table in Postgres. Workers claim jobs with
`SELECT … FOR UPDATE SKIP LOCKED`, and record status, attempts and errors. A separate
worker process runs the job loop.

### Alternatives
- **FastAPI `BackgroundTasks`:** jobs lost on restart; work competes with request handling;
  cannot scale separately.
- **Celery + Redis:** mature and feature-rich, but adds a broker service and operational
  complexity before we need it.
- **CLI only:** simple, but no asynchronous UX from the frontend.

### Consequences
- (+) No extra infrastructure; jobs are durable and visible with plain SQL.
- (+) Horizontal scaling: run more worker processes; `SKIP LOCKED` prevents double-claiming.
- (−) We implement retries, timeouts and stale-job recovery ourselves.
- (−) Polling adds small latency and DB load; fine at our scale.
- Future: the `jobs` interface can be backed by Celery or a cloud queue if
  throughput requires it.

---

## ADR-004: Analysis scope and reproducible engine configuration

- **Status:** Accepted · **Date:** 2026-11-11

### Context
Full analysis is expensive (≈ 500 games × 80 positions × 0.3 s ≈ 3+ hours). Results must
be traceable and comparable across runs, and re-analysable with newer engines.

### Decision
- Automatically analyse the latest `AUTO_ANALYSE_LATEST_N` games (default **20**) after
  a sync; all other games are analysed **on demand**.
- Limit Stockfish by **node count** with **`Threads=1`**, not by wall-clock time.
- Every analysis run records engine name, engine version, node limit, threads, hash
  size, MultiPV and classifier version.

### Alternatives
- **Analyse everything in the background:** best coverage, but long queues and wasted
  compute on games nobody opens.
- **Time-limited search:** simpler to reason about latency, but results depend on
  hardware and load, so they aren't reproducible.
- **Multi-threaded search:** faster per position, but non-deterministic results.

### Consequences
- (+) Predictable cost; the dashboard has data right after the first sync.
- (+) Results are reproducible and comparable; re-analysis with a new engine creates a
  new run instead of overwriting the old one.
- (−) Aggregate error statistics initially cover only analysed games; the UI must state coverage.
- (−) Single-threaded analysis is slower per game; parallelism comes from multiple workers.

---

## ADR-005: Streamlit frontend, API-only communication

- **Status:** Accepted · **Date:** 2026-11-11

### Context
We need a working dashboard quickly, without coupling the UI to backend internals.

### Decision
Streamlit for V1. The frontend calls the FastAPI backend over HTTP and **never imports**
`chess_analytics` or touches the database.

### Alternatives
- **React / Next.js:** better UX and multi-user product potential; roughly doubles V1 effort.
- **Streamlit importing backend code directly:** faster, but recreates the coupling we want to avoid.

### Consequences
- (+) Fast iteration in Python.
- (+) The API is the only contract, so the frontend can be replaced later.
- (−) Limited control over layout, interactivity and auth flows; likely replaced by V4.

---

## ADR-006: Store all raw games; process only standard chess in V1

- **Status:** Accepted · **Date:** 2026-11-11

### Context
Chess.com archives include variants (chess960, bughouse, crazyhouse, …) and daily
(correspondence) games alongside live games.

### Decision
Persist **every** game in the raw layer. Parse and analyse only games with
`rules == "chess"` in V1. Keep time class (bullet / blitz / rapid / daily) as a dimension.

### Alternatives
- **Drop variants at ingestion:** smaller data, but loses source data and forces a re-fetch later.
- **Process all variants:** more coverage, but variant rules complicate parsing,
  engine analysis and statistics.

### Consequences
- (+) Supporting chess960 later means re-processing raw data, not re-fetching it.
- (−) Raw storage holds some rows that V1 never uses.

---

## ADR-007: Separate `players` from future `users`; games stored once

- **Status:** Accepted · **Date:** 2026-11-11

### Context
V1 has no accounts, but V3/V4 bring multiple platforms and multiple users. One game
involves two players, and both may be tracked.

### Decision
- A **player** is a chess identity on a platform: `(platform, platform_username)`.
- A **user** (V4) is an application account that may later link to several players.
- A **game** is a global record identified by `(platform, platform_game_id)`, linked to
  its white and black players. It is stored once, no matter whose sync fetched it.

### Alternatives
- **Games owned by the requesting user:** simpler queries, but duplicates shared games
  and mixes up "who asked" with "who played".

### Consequences
- (+) No duplicates; multi-platform and multi-user support need no schema rewrite.
- (+) A user can later link their Chess.com and Lichess identities.
- (−) Player-centric queries must filter on "white or black = player".

---

## ADR-008: Repositories for operational data; analytics SQL specific to the backend

- **Status:** Accepted · **Date:** 2026-11-11

### Context
We want storage independence, but a fully generic data access layer for analytics would
hide powerful SQL features and leak anyway.

### Decision
- CRUD and idempotent upserts for players, games, moves, jobs and analysis runs go through
  **repository classes** in `storage/`. SQLAlchemy 2.0 is used for table definitions and
  sessions.
- Aggregation queries live in `analytics/` and are knowingly **PostgreSQL SQL**.

### Alternatives
- **Repositories everywhere:** maximal abstraction, but an analytics layer that offers
  only the lowest common denominator.
- **Raw SQL everywhere:** maximal control, but business logic coupled to the database
  and harder to test.

### Consequences
- (+) Business logic is testable and independent of the database for operational data.
- (+) Analytics can use window functions, CTEs, etc. freely.
- (−) Moving analytics to DuckDB or Delta means rewriting `analytics/queries`; the scope
  of that is known and limited.

---

## ADR-009: `uv` for Python packaging and dependency management

- **Status:** Accepted · **Date:** 2026-11-11

### Context
We need reproducible environments across laptop, CI and Docker.

### Decision
`uv` with `pyproject.toml` as the single config file, a committed `uv.lock`, and a
`src/` layout package built with `uv_build`. Dev tools are kept in a `dev` dependency group.

### Alternatives
- **pip + requirements.txt:** universal, but no proper lockfile with transitive pinning.
- **Poetry:** mature, but slower and with its own config conventions.

### Consequences
- (+) Fast, deterministic installs; one tool manages Python versions, venvs and dependencies.
- (−) A newer tool; contributors need uv installed (single binary).

---

## ADR-010: structlog for structured logging

- **Status:** Accepted · **Date:** 2026-11-11

### Context
The API and the worker need machine-parseable logs that can be correlated by job and
player, plus readable output during local development.

### Decision
`structlog`, integrated with stdlib `logging` through `ProcessorFormatter`, so
third-party library logs (uvicorn, httpx, SQLAlchemy) share the same format. JSON by
default; console rendering opt-in via `CHESS_LOG_FORMAT=console`. Context such as
`job_id` is bound through `structlog.contextvars`.

### Alternatives
- **stdlib logging + custom JSON formatter:** no dependency, but more boilerplate, and
  context has to be passed manually via `extra={}` on every call.

### Consequences
- (+) Key-value events (`log.info("archive_fetched", games=118)`) are queryable in any log backend.
- (+) Context bound once at job start appears on every later line.
- (−) One more dependency; developers must call `configure_logging()` at each entrypoint.

---

## ADR-011: Synchronous database access with SQLAlchemy 2.0 + psycopg 3

- **Status:** Accepted · **Date:** 2026-11-12

### Context
Every repository, every route that touches the DB, and the worker depend on whether DB
access is sync or async. The worker is dominated by Stockfish CPU time; the API's
expected concurrency is modest.

### Decision
Synchronous SQLAlchemy 2.0 with the psycopg 3 driver (`postgresql+psycopg://`). Routes
that touch the DB are plain `def`; FastAPI runs them in its threadpool. One engine
(connection pool) per process, created in the app lifespan, with `pool_pre_ping` and a
connect timeout.

### Alternatives
- **Async (asyncpg + AsyncSession):** higher I/O concurrency, but async spreads through
  the whole codebase, lazy loading becomes an error, and testing and debugging are harder.
  Engine analysis gains nothing from it.
- **psycopg2:** mature but legacy; psycopg 3 is its maintained successor.

### Consequences
- (+) Simpler code, tests and stack traces.
- (+) psycopg 3 also supports async, so a later move to async is possible without changing driver.
- (−) Each in-flight DB request occupies a threadpool thread; fine at our scale, revisit
  if the API ever needs thousands of concurrent DB-bound requests.

---

## ADR-012: Local environment with Docker Compose, PostgreSQL 18, hybrid dev loop

- **Status:** Accepted · **Date:** 2026-11-12

### Context
We need a reproducible local Postgres and a container image that matches what CI and,
later, production will run, without slowing down daily development.

### Decision
- `compose.yaml` defines `db` (`postgres:18`, Debian-based) and `api` (our Dockerfile).
- **Hybrid loop:** day to day, run only `db` in Docker and the API natively with uv
  (fast reload, debugger). Use `docker compose up --build` to verify the full container.
- Multi-stage Dockerfile: a uv builder stage plus a slim runtime holding only the virtualenv,
  running as a non-root user. JSON logs and `0.0.0.0` binding are set in the image.
- Liveness (`/health`) never checks dependencies; readiness (`/health/ready`) checks the
  database and returns 503 when it is unreachable.
- `.env` is shared by the app (`CHESS_*`) and compose (`POSTGRES_*`), so app settings
  ignore unknown keys.

### Alternatives
- **Everything in Docker for dev:** closest to production, but slower feedback and harder debugging.
- **Locally installed Postgres:** no Docker, but version drift between machines and CI.
- **PostgreSQL 17:** more conservative; 18 is stable (18.6) with longer support.
- **Alpine Postgres image:** smaller, but musl/ICU collation differences from managed
  Postgres can change text sort order.

### Consequences
- (+) Same Postgres major version locally, in CI and (target) in production.
- (+) Readiness and liveness are separate, so orchestrators can hold back traffic
  without restarting the API.
- (−) The DB password appears twice in `.env` (in `POSTGRES_PASSWORD` and inside
  `CHESS_DATABASE_URL`), and the two must be kept in sync by hand.
- (−) Typos in `CHESS_*` keys in `.env` are silently ignored (trade-off of `extra="ignore"`).

---

## ADR-013: GitHub Actions CI with three parallel jobs; protected `main`

- **Status:** Accepted · **Date:** 2026-11-12

### Context
Nothing prevented broken code from reaching `main`. We need automated validation on
every change, and a rule that `main` only accepts validated changes. No deployment
target exists yet.

### Decision
- `.github/workflows/ci.yml` runs on every PR and every push to `main`, as three
  parallel jobs:
  - `lint`: `uv sync --locked`, ruff check, ruff format check
  - `test`: unit and integration tests against a `postgres:18` service container
  - `docker`: build the API image (not pushed) and run a smoke test
- Least-privilege token (`contents: read`), cancel out-of-date runs, job timeouts.
- In CI (`CI=true`), a missing test database URL **fails** instead of skipping.
- `main` is protected by a repository ruleset, versioned in `.github/rulesets/main.json`:
  - changes only through PRs, with 0 required approvals (solo developer)
  - squash merge only
  - `lint`, `test` and `docker` must pass, reported by the GitHub Actions app
  - the branch must be up to date with `main`
  - no force-push or deletion
  - no bypass, including for admins

### Alternatives
- **Single sequential job:** simpler, but slower, and an early failure hides later ones.
- **Admin bypass allowed:** handy for emergencies, but tends to turn into a habit.
- **No enforcement:** CI results would only be advisory.

### Consequences
- (+) `main` is always lint-clean, tested against real Postgres, and has a buildable image.
- (+) The protection rules are reviewed in code like everything else.
- (−) Every change, even a typo fix, needs a PR and a CI run of about 1–3 minutes.
- (−) Actions are pinned to major-version tags (setup-uv to an exact version, as it no
  longer publishes major tags), not commit SHAs. That is convenient, but
  a compromised tag would affect us; consider SHA pinning plus Dependabot later.
- Future: a deployment workflow (CD) is a separate, later decision once a target is chosen.

---

## ADR-014: Identity, keys and deduplication

- **Status:** Accepted · **Date:** 2026-11-13

### Context
Games appear in both players' archives and are re-fetched on every sync. Usernames can change.
Profiling real data showed games carry a game `uuid` and per-player `uuid`s, while the profile
endpoint exposes only a numeric `player_id`.

### Decision
- **Game identity:** `(platform, platform_game_id)` where the ID is the game's `uuid`. The URL is
  kept as an attribute.
- **Player identity:** `(platform, platform_uuid)`. The username is a mutable attribute, looked up
  case-insensitively. `platform_uuid` is nullable until the player's first game is seen.
  Opponents are stored as players.
- **Keys:** surrogate `bigint` identity PKs everywhere; natural keys enforced as `UNIQUE`.

### Alternatives
- Numeric game ID parsed from the URL: identity would depend on a URL format.
- Username as player identity: simple, but a rename splits one person into two players.
- Natural composite PKs: no extra column, but every child table repeats multi-column FKs.

### Consequences
- (+) No duplicate games; renames don't fragment history; compact FKs on large tables.
- (−) Linking a username lookup to a uuid needs a little logic, because the uuid is learned from games.

---

## ADR-015: Raw layer: versioned per-game payloads and ETag-based incremental fetch

- **Status:** Accepted · **Date:** 2026-11-13

### Context
Raw data must never be lost. Game payloads can change after first fetch (e.g. `accuracies`
appear once a game is reviewed). Real-data tests showed `If-None-Match` returns 304 while
`Last-Modified` is unreliable.

### Decision
- One `raw.raw_games` row per **distinct version** of a game object (JSONB), with
  `UNIQUE (platform, platform_game_id, content_hash)`. The hash is SHA-256 over canonical JSON.
  Re-seeing a version updates only `last_seen_at`; the current version = highest `last_seen_at`.
- `raw.archive_fetches` logs every archive request (status, ETag, counts). No payloads are stored there.
- Every sync revalidates **all** archives with ETags; a `full_refresh` mode ignores them.

### Alternatives
- Whole-archive snapshots: byte-exact, but a second raw table and an extraction step for no gain.
- Upsert-in-place or insert-once: lose history or miss late changes.
- Fetching only recent months: fewer requests, but misses late changes to old games.

### Consequences
- (+) Complete, append-only history with cheap deduplication; precise lineage per version.
- (+) Unchanged months cost one 304 request.
- (−) `last_seen_at` is the one mutable column on raw rows (metadata, never the payload).

---

## ADR-016: Processed (`core`) layer shape

- **Status:** Accepted · **Date:** 2026-11-13

### Context
Analytics are mostly player-centric ("my results, my ratings"). The engine needs positions per
move. Opening names differ across platforms.

### Decision
- `core` is **current state, rebuildable from `raw`**. It is not versioned. Each game records
  `raw_game_id` and `parser_version` for lineage. Reprocessing replaces a game's rows in one transaction.
- `core.games` holds game-level facts. `core.game_players` holds **two rows per game** (color,
  rating_after, result_code, normalised outcome, source accuracy). This resolves the
  "white OR black" query cost noted in ADR-007.
- `core.game_moves` has one row per ply, including `fen_after`, `clock_ms` and `time_spent_ms`.
- Openings: platform-provided `source_eco` / `source_opening_name` in V1. Our own cross-platform
  classification will be a later derived step.

### Alternatives
- Wide `games` with white_/black_ columns: every player query needs `OR` and `CASE`.
- Moves without FEN (replay on demand) or as an array column: less storage, harder analysis.
- Versioning `core`: triples complexity for data that can always be rebuilt.
- Own opening classification now: consistent across platforms, but work that is needed only in V3.

### Consequences
- (+) Simple, indexable player queries; per-move SQL analytics; direct engine input.
- (−) Showing one game needs a join; about 10 MB of FEN for ~156k moves.
- (−) Cross-platform opening statistics need future work.

---

## ADR-017: Analysis layer versioning

- **Status:** Accepted · **Date:** 2026-11-13

### Context
Engine results are expensive and depend on engine version and settings. Classification rules
will change far more often than engine runs.

### Decision
- `analysis_configs` (deduplicated by `config_hash`) → `game_analyses` with
  `UNIQUE (game_id, analysis_config_id)` → `position_evaluations` (one per position, White's
  point of view, `score_cp` XOR signed `mate_in`, `pv_rank` column).
- MultiPV = 1 in V1. MultiPV ≥ 2 ("only move" detection) is planned for V2 as a new config, with no migration needed.
- `move_classifications` keyed by `(game_analysis_id, ply, classifier_version)`.
- `game_analyses.moves_hash` vs `games.moves_hash` detects stale analyses.
- Cross-layer FKs (`game_analyses` → `games`) are `RESTRICT`.

### Alternatives
- Batch-level analysis runs: duplicates the job queue's role.
- MultiPV 2 now: about 1.5–2× engine cost for a feature outside V1.
- Classification stored on evaluations, or computed at query time: rule changes would overwrite
  history, or require Python per request.

### Consequences
- (+) Re-analysis adds data rather than replacing it; reclassification without the engine; reproducibility.
- (−) More tables and joins than a single "analysis" table.

---

## ADR-018: Jobs separate from ingestion runs; deduplication and leases

- **Status:** Accepted · **Date:** 2026-11-13

### Context
ADR-003 chose a Postgres queue and kept open the option to replace it. Users may trigger the
same work twice, and workers may crash mid-job.

### Decision
- `ops.jobs` is generic, replaceable infrastructure. `raw.ingestion_runs` and
  `analysis.game_analyses` are the domain records, and lineage points to them, never to jobs.
- `dedup_key` with a partial `UNIQUE` where status is `queued` or `running`. Enqueueing a
  duplicate returns the active job.
- Leases: `locked_until`, extended by a heartbeat; expired leases are reclaimable. Retries use
  backoff via `run_after`, up to `max_attempts`. `priority` puts on-demand work first.
- Failures are recorded per stage: run error, `processing_failures`, analysis error.

### Alternatives
- Jobs as the run record: one table, but lineage would be tied to the queue implementation.
- Check-then-insert deduplication: race condition under concurrency.
- Holding row locks for the whole job: long transactions block VACUUM and hide progress.

### Consequences
- (+) Queue can be swapped; duplicates prevented by the database; crash recovery without long transactions.
- (−) Some duplicated status between jobs and domain records; workers must send heartbeats.

---

## ADR-019: Database conventions

- **Status:** Accepted · **Date:** 2026-11-13

### Decision
- Postgres schemas per layer: `raw`, `core`, `analysis`, `ops`.
- Fixed value sets as `text` + `CHECK`, not native `ENUM` or lookup tables.
- `bigint` identity PKs; `timestamptz` in UTC; snake_case plural names; constraint names from a
  SQLAlchemy naming convention; `text` over `varchar(n)`; `jsonb`.
- FKs `RESTRICT` by default, `CASCADE` only parent → own children within a layer; no soft deletes in V1.

### Alternatives
- Single `public` schema with prefixes: simpler, but layers would be a naming habit only and
  permissions would be per table.
- Native ENUMs: values cannot be removed or reordered without recreating the type.
- Lookup tables: flexible, but a join for every label.

### Consequences
- (+) Layers visible in SQL; per-layer permissions possible; schema changes are ordinary migrations.
- (−) Slightly longer names; Alembic must be configured for multiple schemas.

---

## ADR-020: Alembic migrations, run as a separate explicit step

- **Status:** Accepted · **Date:** 2026-11-13

### Context
The schema must evolve in a reviewed, repeatable way across laptop, CI and future
deployments. Several processes (API, worker, possibly replicas) share one database.

### Decision
- Alembic manages the schema. Migration files are in `migrations/versions/`, named
  `YYYY_MM_DD-<rev>_<slug>.py` with sequential revision IDs (`0001`, `0002`, …). Each new
  revision file is formatted and linted by ruff automatically.
- The database URL comes from application settings (`CHESS_DATABASE_URL`), not `alembic.ini`.
- Migrations run **only as an explicit step**, never inside the API or worker:
  - locally: `uv run alembic upgrade head`
  - compose: a one-off `migrate` service; `api` starts only after it exits successfully
  - CI: `alembic upgrade head` + `alembic check` against the service Postgres
  - future deployments: a release step before new code starts
- The whole upgrade runs in one transaction (Postgres transactional DDL).
- Tests build schemas in throwaway databases and verify upgrade → downgrade → upgrade, a single
  head, and that models match migrations.

### Alternatives
- **Migrate at API startup:** convenient, but concurrent processes race; the app user needs DDL
  privileges; a broken migration crash-loops the app.
- **Hand-written SQL scripts / `metadata.create_all()`:** no version tracking or downgrades;
  `create_all` cannot change existing tables.

### Consequences
- (+) Schema changes are reviewed in PRs and applied identically everywhere.
- (+) App processes can later run with a database role that has no DDL rights.
- (+) A failing migration rolls back fully and blocks the app from starting with the wrong schema.
- (−) One more command in the local workflow (`alembic upgrade head` after pulling).

---

## ADR-021: HTTP API conventions (`/api/v1`)

- **Status:** Accepted · **Date:** 2026-11-15

### Context
Phase 5 adds the first business endpoints. The dashboard (Phase 7) and possibly other
clients will depend on them, so URL shape, versioning, pagination and error behaviour
must be decided before anything relies on them.

### Decision
- Business endpoints live under **`/api/v1`**. `/health` and `/health/ready` stay
  unversioned because infrastructure checks them, not clients.
- **Long-running work is asynchronous:** `POST /api/v1/players/{username}/sync` returns
  `202 Accepted` with the job and a `Location: /api/v1/jobs/{id}` header; clients poll
  `GET /api/v1/jobs/{id}`. A duplicate request returns the active job (`created: false`).
- **Pagination:** `limit` (1–100, default 50) and `offset`, plus `total` in the response.
- **The platform is a query parameter**, `?platform=chesscom` by default, so a second
  platform can be added without changing any existing URL.
- **Response models** (`api/schemas.py`) are separate from database models: tables can
  change without breaking clients, and internals (lineage ids, worker ids, leases) are
  not exposed. Read SQL lives in `storage/repositories/queries.py`, not in routes.
- **Errors:** invalid input → `422` before any database access (e.g. username pattern,
  `limit` range, unknown `time_class`); unknown player, game or job → `404` with a hint.
- No authentication in V1 (accounts arrive in V4); the API listens on localhost only.

### Alternatives
- **Unversioned URLs:** shorter, but an incompatible change breaks every client at once.
- **Cursor (keyset) pagination:** scales to millions of rows and is stable while new
  games arrive, but is more complex and cannot jump to page N. Offset is fine for
  thousands of games per player and can be replaced in a `v2` of the endpoint.
- **Platform in the path** (`/players/{platform}/{username}`): explicit, but longer URLs
  for a single-platform V1.
- **Synchronous sync endpoint:** simpler for clients, but holds an HTTP request open for
  10–25 s (minutes for engine analysis) and fails with the connection.

### Consequences
- (+) Clients get immediate responses; work survives client disconnects.
- (+) The contract can evolve (`/api/v2`) without breaking existing clients.
- (−) Clients must poll job status (push notifications could be added later).
- (−) Deep offset pages get slower on very large tables (not a V1 concern).

---

## ADR-022: Worker runtime and job execution

- **Status:** Accepted · **Date:** 2026-11-15

### Context
ADR-003 chose a Postgres-backed queue with a separate worker process; ADR-018 designed
the `ops.jobs` table. Phase 5 implements how jobs are claimed, kept alive, retried and
stopped, which determines reliability when workers crash or are restarted.

### Decision
- **Claiming:** `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1)`, ordered
  by priority, then `run_after`. Concurrent workers never take the same job or wait for
  each other.
- **Polling:** when idle the worker waits ~2 s between checks; when busy it claims the
  next job immediately. `LISTEN/NOTIFY` can be added later for lower latency.
- **One job at a time per worker process**; scale by running more workers
  (`docker compose up --scale worker=N`).
- **Leases:** a claimed job holds `locked_until`; a background thread renews it every
  lease / 3 (lease 60 s). Workers periodically requeue jobs whose lease expired (their
  worker crashed). Heartbeat, complete and fail only apply while the worker still holds
  the lease, so a worker that lost its job cannot overwrite the new owner's result.
- **Failure classes:** `PermanentJobError` (unknown player, malformed payload, unknown job
  type) → `failed` immediately. Anything else (Chess.com outage, unexpected errors) is
  retried with backoff 30 s → 2 min → 8 min, up to `max_attempts` (3).
- **All times come from the database clock** (`now()`), never from worker machines.
- **Graceful shutdown:** the first SIGINT/SIGTERM lets the current job finish, a second
  one exits at once (the job is recovered via its lease). Compose gives the worker a
  60 s stop grace period.
- **Triggers:** on-demand only in V1 (API, CLI). Scheduled syncing is deferred (V2).
- **CI end-to-end test:** the full compose stack runs against a stdlib Chess.com stub
  (`tests/e2e/`); the test drives it over HTTP. CI never calls the real Chess.com.

### Alternatives
- **Celery/RQ with Redis:** mature, but adds a broker to run and monitor; job state would
  live outside the database we already back up and query.
- **Threads or async concurrency inside one worker:** more throughput per process, but
  harder to reason about; engine analysis is CPU-bound and better scaled by processes.
- **Fixed retries for every error:** wastes attempts on errors that can never succeed.

### Consequences
- (+) Crashed workers lose no work; duplicate execution is prevented in SQL.
- (+) Scaling out is a deployment change (more workers), not a code change.
- (+) Job status is queryable with plain SQL and exposed through the API.
- (−) Up to ~2 s latency before an idle worker starts a job.
- (−) A job longer than the lease must keep heartbeating; a stalled heartbeat thread
  would let the job be recovered and run twice (handlers are idempotent, so this is safe).


---

## ADR-023: Stockfish distribution and engine adapter

- **Status:** Accepted · **Date:** 2026-11-23

### Context
Analysis results depend on the exact engine build (ADR-004). The engine must be
available to the worker container, to CI, and to developers, and the version that
produced each result must be recorded.

### Decision
- **Pinned official release, verified by checksum.** `scripts/install-stockfish.sh`
  downloads Stockfish 19's official universal Linux build (x86-64 or arm64) and rejects
  it unless its SHA-256 matches the release's published digest. The Dockerfile runs it in
  a separate `engine` build stage and copies only the binary into the runtime image; the
  CI test job runs the same script (cached by the script's contents). Locally:
  `brew install stockfish`.
- **The engine's own identity is recorded**, read from its UCI `id name`
  (`Stockfish 19` → `stockfish`, `19`), never from configuration, so a different local
  build can't be mislabelled.
- **Adapter:** python-chess's `chess.engine` (already a dependency) behind our `Engine`
  protocol (`engine/base.py`). Scores are converted to White's point of view; a crashed
  process becomes `EngineError`. `evaluate_game` sends `ucinewgame` (clears the hash) at
  the start of every game, so a game's evaluations never depend on what was analysed
  before it.
- **Terminal positions are not searched:** checkmate is stored as mate 0 (the side to
  move is mated), stalemate / insufficient material / 75-move / fivefold as 0 cp.
  Claimable draws (threefold, 50-move) are searched normally.
- **Defaults:** 300,000 nodes per position, 64 MB hash, 1 thread, MultiPV 1. Measured on
  an Apple M-series core: ≈ 0.5M nodes/s, ≈ depth 18, ≈ 0.6 s per position, ≈ 40 s for an
  average 65-ply game.
- **Tests:** unit tests use a scripted `FakeEngine`; `tests/engine` (marker `engine`)
  runs the real binary, skipped locally if none is installed, required in CI.

### Alternatives
- **Debian's `stockfish` package:** older, and the version changes with the base image.
- **Compiling from source in Docker:** fully controllable, but slower builds and more
  moving parts, unnecessary now that official Linux arm64 builds exist.
- **Time-limited search:** see ADR-004 (not reproducible).

### Consequences
- (+) Docker, CI and (via Homebrew) local development run the same engine version, and
  every result names the engine that produced it.
- (+) The downloaded binary is verified before use.
- (−) The runtime image grows by ~100 MB (the binary embeds its neural network).
- (−) A Homebrew upgrade can move local development to a newer version than Docker; this
  is visible (different `engine_version`, hence a different analysis config), not silent.
- (−) Upgrading Stockfish means updating the version and both checksums in one script.

---

## ADR-024: Move classification by win-probability loss (classifier v1)

- **Status:** Accepted · **Date:** 2026-11-23

### Context
Each move needs a label (best … blunder) derived from engine evaluations of the position
before and after it. The same centipawn swing means very different things depending on
the position: +900 → +600 still wins, 0 → −300 is a serious error. The method was
deferred in Phase 2 (ADR-017 made classifications versioned and re-derivable).

### Decision
- **Win probability.** Each score becomes White's expected win %:
  `50 + 50 · (2 / (1 + e^(−0.00368208 · cp)) − 1)` (the curve Lichess publishes), with
  cp clamped to ±1000. Mate for a side = 100 % for it; `mate 0` = the side to move lost.
- **Loss** = the mover's win % before the move − after it, floored at 0, rounded to 0.01.
  Both players' moves are classified. The rounded loss is stored as `eval_loss` and is
  what the thresholds compare, so every label can be re-derived from its row.
- **Labels** (in order of precedence):
  - `forced`: the only legal move;
  - `best`: the engine's first choice in the position before;
  - otherwise by loss: `excellent` < 2 ≤ `good` < 10 ≤ `inaccuracy` < 20 ≤ `mistake`
    < 30 ≤ `blunder`.
- **`CLASSIFIER_VERSION = 1`.** Changing the curve, thresholds or labels means a new
  version (new rows, no engine re-run). Allowed labels are a DB `CHECK` (migration 0004).
- **No `brilliant` / `great` in V1.** Both depend on how good the *second-best* move was
  (a sacrifice that is the only good move), which needs MultiPV 2 (planned for V2).
- **These are our classifications.** They follow published, documented rules and are not
  a reproduction of Chess.com's (proprietary) labels; numbers will differ.

### Alternatives
- **Centipawn-loss thresholds (e.g. 50 / 100 / 300):** simple, but call harmless moves in
  decided positions blunders and need special cases for mate scores.
- **Heuristic brilliant / great detection without MultiPV:** labels we couldn't defend.
- **Expected-points models trained on rating:** more accurate per rating band, but needs
  data and a model we don't have.

### Consequences
- (+) Labels match intuition in winning, losing and equal positions; mate needs no special case.
- (+) Thresholds can be tuned later without re-running Stockfish.
- (−) The curve is not rating-aware: a 10 % drop is judged the same at 800 and at 2400.
- (−) With MultiPV 1 a non-engine move that is equally good is `excellent`, not `best`.


---

## ADR-025: Analysis jobs and the analysis API

- **Status:** Accepted · **Date:** 2026-11-23

### Context
Analysis (ADR-023, ADR-024) runs ≈ 40 s per game, so it belongs in the worker (ADR-022).
ADR-004 asks for the latest 20 games to be analysed after each sync and every other game
on demand. An analysis config includes the engine's exact version, which only a running
engine reports.

### Decision
- **One `analyse_game` job per game**, payload `{"game_id": N}`, `dedup_key`
  `analyse:<game_id>`. The job names no config: the worker that runs it analyses with
  its own engine and settings, so the API never needs to know the engine version.
- **Priorities** (lower runs first): syncs and on-demand analyses `100`, auto-analysis
  `200`. Re-requesting a job that is still queued at a lower priority moves it up (one
  conditional `UPDATE`, so a job being claimed at that moment is never changed).
- **Auto-analysis** happens in the sync handler, after a successful sync: of the
  player's 20 newest games (`CHESS_AUTO_ANALYSE_LATEST_N`), those without a fresh,
  successful analysis by the worker's config are queued. It is a fixed *window*: older
  games are not pulled in to fill it, so a sync never queues more than 20 analyses and
  the history is never backfilled by accident. If the engine cannot start, the sync
  still succeeds and the skip is logged.
- **Failures:** unknown game or malformed payload → permanent; engine failure →
  retryable, and the worker's engine process is discarded so the retry starts a new one.
- **One engine process per worker**, started on the first analysis and reused (its hash
  is cleared per game, ADR-023), closed when the worker stops.
- **API:** `POST /api/v1/games/{id}/analysis` → `202` + job. `GET …/analysis` returns
  the game's most useful analysis: a fresh, successful one if any, else the most
  recently updated (so a running or failed one is visible). Evaluations and labels are
  returned only when it succeeded; labels come from the newest classifier version stored.
  `404` for an unknown game and for a game never analysed.
- **End-to-end:** the CI e2e stack analyses the synced stub games with the real Stockfish
  from the image (20k nodes for speed). The e2e stack is its own compose project
  (`chess-analytics-e2e`, API on 18000, no host database port), so it can never attach
  to, or `down -v`, the development database.

### Alternatives
- **Dedup per (game, config):** precise, but the API would have to know the engine
  version; with one engine build per deployment it adds nothing.
- **"20 newest *unanalysed* games" instead of a window:** each sync would reach further
  back, quietly analysing the whole history (≈ 13 min per 20 games per worker).
- **Queueing auto-analysis from the API or in `sync_player`:** the API has no engine, and
  the sync service would gain an engine dependency it doesn't need.
- **A new engine process per job:** simpler, but ~0.5 s start-up per game and no reuse.

### Consequences
- (+) Duplicate requests never run an analysis twice; opening a game moves it ahead.
- (+) The cost of a sync is bounded: at most 20 analyses, all behind interactive work.
- (+) Scaling analysis is `--scale worker=N` (one core each).
- (−) Workers with different engine builds would analyse with different configs; both
  results are kept (ADR-017), and `GET` prefers the fresh one.
- (−) A game outside the latest 20 has no analysis until someone requests it; analytics
  must state coverage (ADR-004).

---

## ADR-026: Player analytics: accuracy, opening families, coverage

- **Status:** Accepted · **Date:** 2026-11-23

### Context
Phase 7 turns stored games and analyses into statistics: results, rating history,
openings, accuracy and errors (the README's V1 set). ADR-008 puts analytics SQL in
`analytics/`; ADR-004 requires analysis-based numbers to state their coverage.

### Decision
- **Computed at read time** with PostgreSQL (`analytics/queries.py`): nothing is stored,
  so a new classifier or analysis is reflected immediately. Every query takes the same
  filters: time class and an inclusive UTC date range.
- **Accuracy %.** Move accuracy = `103.1668 · e^(−0.04354 · loss) − 3.1669`, clamped to
  0–100 (Lichess's published curve), on the stored win-% loss (ADR-024). Game accuracy =
  **(arithmetic mean + harmonic mean) / 2** over the player's moves, forced moves
  excluded; in the harmonic mean a move counts as at least 1. Overall accuracy is the
  mean of game accuracies (each game counts once).
- **Which analysis counts:** per game, the fresh successful one (ADR-017), the newest
  engine config if several, labelled by the newest classifier version stored for it.
- **Coverage** (analysed games / games matching the filters) is returned with every
  accuracy and error statistic.
- **Opening families.** Chess.com's names are per variation (660 names over 2,400 games).
  The family is the name up to its first `Opening/Defense/Defence/Game/Gambit/Attack/System`
  word (52 families); grouping by full name is also available.
- **Rating history:** one point per time class and UTC day (the rating after the last
  rated game that day).

### Alternatives
- **Plain mean of move accuracies:** simplest, but generous: on the 3 games where
  Chess.com also reports accuracy, it read 16–20 points higher (mean+harmonic: 6–13).
- **Harmonic mean only:** dominated by the single worst move.
- **Lichess's exact method** (adds weights by position volatility): closer still, but
  needs sliding windows over evaluations; not worth it before we compare more games.
- **Precomputed statistics tables:** faster reads, but must be invalidated on every new
  analysis or classifier version; unnecessary at this data size (milliseconds per query).
- **ECO codes for openings:** only 113 codes, but a code covers unrelated names and is
  less readable; it is shown alongside instead (most common code in the group).

### Consequences
- (+) Statistics are always consistent with the latest data; no refresh jobs.
- (+) Accuracy reacts to blunders without one move ruining a game.
- (−) Our accuracy is not Chess.com's (their formula is private) and will differ.
- (−) Opening families depend on Chess.com's naming; a proper classification from the
  moves (planned for V2) would work across platforms.
- (−) Queries scan the player's games on each request; fine for thousands of games, to be
  revisited (materialised views) if needed.

---

## ADR-027: Dashboard as a separate project in `frontend/`

- **Status:** Accepted · **Date:** 2026-11-23

### Context
ADR-005 chose Streamlit and HTTP-only communication with the backend. Streamlit brings
pandas, pyarrow and friends (several hundred MB) that the API and worker don't need, and
"never import the backend" should be hard to break by accident.

### Decision
- **`frontend/` is its own uv project** (`package = false`, own `uv.lock`), with its own
  Dockerfile and a `dashboard` compose service (port 8501, waits for a healthy API). The
  backend is not one of its dependencies, so importing it fails: the boundary is enforced
  by construction, not by review.
- **One client module** (`dashboard/api.py`) maps endpoints to methods and HTTP failures
  to `NotFound` / `ApiError`; pages never build URLs. Pure `dashboard/tables.py` shapes JSON
  for charts (Altair). Responses are cached for 60 s (`st.cache_data`).
- **Tests:** the client against a scripted transport; pages with Streamlit's `AppTest`
  against a fake API; and an `e2e` test rendering the pages against the e2e stack's real
  API, so the fake can't drift from real responses (the contract check). CI runs all three;
  root `ruff` lints both projects (`src = ["src", "frontend"]`).

### Alternatives
- **Same project with a `frontend` dependency group:** one lock file and simpler setup,
  but Streamlit's dependencies would be resolved with the backend's, and the import rule
  only enforced by a test.
- **uv workspace:** shares one lock across members, which is what we want to avoid here.
- **Generated API client from OpenAPI:** less hand-written code, but a build step and
  generated code for a dozen endpoints; the contract test covers drift instead.

### Consequences
- (+) The API/worker image is unchanged; the dashboard can be replaced (ADR-005: likely
  in V4) without touching the backend.
- (+) A change to an API response that breaks the dashboard fails CI.
- (−) Two projects to keep updated (dependencies, Python version).
- (−) The dashboard image is large (~800 MB, mostly pandas/pyarrow via Streamlit).

## ADR-028: "Analyse all": a bulk analysis that can be stopped

- **Status:** Accepted · **Date:** 2026-11-28

### Context
After a sync only the 20 newest games are analysed (ADR-004, ADR-025); the rest of a
player's history (~2,400 games for the main user, ~7 h on 4 workers) is analysed only when
asked for. It is a lot of compute, so it must be explicit, stay behind work someone is
waiting for, and be stoppable. An analysis belongs to an engine config, and only a worker
knows its engine's exact version (ADR-025).

### Decision
- **One `analyse_player` job per request**, deduplicated per player
  (`analyse_all:<platform>:<username>`), queued at on-demand priority. A worker expands it:
  every game of the player without a fresh analysis by *its* engine config gets an
  `analyse_game` job, newest first. Games already queued keep their job and priority.
- **A third priority, bulk (300)**, below on-demand (100) and after-sync (200): a sync during
  a long bulk run still has its new games analysed first, and opening a game still jumps
  the queue (re-requesting moves a queued job up, as before).
- **Stop = a new job status, `cancelled`** (migration 0005). `DELETE` cancels the player's
  queued bulk jobs and an `analyse_player` job not yet expanded. Running analyses finish;
  on-demand and after-sync jobs are untouched (they have another priority). `cancelled`
  is not an active status, so "Analyse all" can be requested again and resumes: analysed
  games are skipped.
- **Progress** (`GET`) counts the player's games, those with a fresh analysis (by any
  config: what the stats show), and analysis jobs queued and running.
- The queue stays generic: `JobRepository` cancels and counts jobs by dedup keys; which keys
  belong to a player is decided in the analysis service.

### Alternatives
- **The API queues every game directly:** no new job type, but the API can't know the
  worker's engine config, so "already analysed" would ignore it (after a Stockfish upgrade
  old games would be skipped).
- **Same priority as after-sync work:** new games would wait hours behind the backlog.
- **No stop, only stopping the workers:** no code, but the backlog could never be dropped
  from the dashboard, only paused.
- **Delete queued jobs instead of a status:** loses the record of what was withdrawn and
  when.

### Consequences
- (+) Explicit, stoppable, resumable bulk work that never delays interactive work.
- (+) Correct across engine upgrades: expansion uses the running worker's config.
- (−) A Stop pressed while a worker is expanding the request (about a second) misses the
  jobs that worker is still inserting; the progress shows them, and Stop can be pressed
  again.
- (−) Thousands of job rows per player; fine for Postgres, and finished rows can be pruned
  later.

## ADR-029: Accuracy trend as calendar months, not a rolling average

- **Status:** Accepted · **Date:** 2026-11-28

### Context
V2 adds accuracy over time. Two shapes were considered: a rolling average over the last N
games, or one point per calendar month. The user plays for fun rather than training
towards a goal, so the question is "how did I play in each period", not "am I improving".

### Decision
- **One row per calendar month (UTC)** with games: `GET .../stats/accuracy-by-month`,
  with the usual filters. Accuracy and error rates are computed exactly as in the summary
  (ADR-026), over that month's analysed games, so a month and the headline never disagree;
  each month carries its coverage (analysed of played).
- Months with games but none analysed are returned with no accuracy (not zero), and the
  dashboard leaves them out.
- The chart uses the full 0–100 scale (like the per-game chart) and month-only ticks; dot
  size shows how many games a month's point rests on.

### Alternatives
- **Rolling average over N games:** smooth, and every point is the same amount of play,
  but it answers a trend question the user isn't asking, and its window is arbitrary.
- **Weekly points:** too few games per week for most players.

### Consequences
- (+) Easy to read and to compare with memory ("last July I played a lot of bullet").
- (−) Months with few analysed games are noisy; the dot size and caption say so.

## ADR-030: Weaknesses: game phase, position and opponent strength

- **Status:** Accepted · **Date:** 2026-11-28

### Context
V2 asks *where* a player's errors happen. Each grouping needs a definition, and each was
checked against the main user's real data (12,500 analysed moves) before it was fixed.

### Decision
Definitions live in `analytics/weaknesses.py` (Python reference functions, which the tests
check the SQL against); `GET .../stats/weaknesses` takes the usual filters.
- **Game phase**, per move, from the position before it: *endgame* when 6 or fewer queens,
  rooks, bishops and knights are left (Lichess's rule), checked first; *opening* for the
  player's first 10 moves; *middlegame* otherwise. Counted from the stored FEN.
- **Position**, per move: the mover's win chance before it, on the classifier's curve
  (ADR-024): winning ≥ 70 %, losing ≤ 30 %.
- Moves exclude forced ones; buckets report accuracy (as for a game) and errors **per 100
  moves**, because phases differ in length.
- **Opponent strength**, per game, on *estimated pre-game* ratings: the player's rating
  after their previous game in that time class, and the opponent's post-game rating moved
  back by the player's change. Bands ≤ −25, −24…−10, ±9, 10…24, ≥ 25. The previous game is
  looked up over all games, before filters. First games in a time class are left out.

### Alternatives
- **Phase by move number only:** simpler, but misses early simplifications; **by material
  only:** no clear opening signal.
- **±50 / ±200 bands (first choice):** 98 % of the user's games fell in ±50 (Chess.com's
  matchmaking keeps gaps small).
- **Post-game ratings:** a win moves the gap ~20 points towards "weaker opponent" (real
  data: wins −20.8, losses +17.3 on average; estimated pre-game: −3.4 and −0.4), which
  narrow bands would turn into fake results.

### Consequences
- (+) Answers "where do I go wrong" with definitions a player can check.
- (−) Error rates by position are lopsided by construction: lost win chance can't be large
  in a lost position, so "losing" shows few errors. The dashboard says so.
- (−) Pre-game ratings are an estimate (Glicko is not exactly zero-sum).

## ADR-031: Time management: time trouble and think time

- **Status:** Accepted · **Date:** 2026-12-01

### Context
V2 asks how the clock relates to a player's errors and results. Real data first: 2,405 of
the main user's 2,447 games are 10|0 rapid, no increment; 7 % of games ever drop under 60 s.
The blunder rate rises steadily with time spent on a move (2.6 % under 2 s, 11.7 % at 30 s+).

### Decision
Definitions live in `analytics/time_management.py` (Python reference functions, which the
tests check the SQL against); `GET .../stats/time` takes the usual filters.
- **Clock before a move** = clock after it + time spent − the increment it earned.
- **Time trouble**: a move made with under 10 % of the starting clock (60 s in 10|0, 18 s
  in 3|0); the increment is ignored. Compared in integers so SQL and Python agree exactly.
- **Think time** buckets: < 2 s, 2–5, 5–15, 15–30, 30 s+ (upper bounds exclusive).
- A **game reached time trouble** if the player's clock after any of their moves was under
  the threshold, or they ran out of time (`timeout`, `timevsinsufficient`).
- Moves: analysed, non-forced, as for accuracy, with error rates per 100 moves. Games: all
  timed games. **Daily games are left out**: each move has a fresh allowance.
- The dashboard gets a *Time* page; the shared grouped-bar chart moves to `stats.py`.

### Alternatives
- **A fixed number of seconds (30 s / 60 s):** means very different things in bullet and
  rapid; a share of the starting clock works for every time control.
- **Clock curve vs opponent, results on time per time class:** offered, not chosen for now.

### Consequences
- (+) Shows whether time trouble costs results (real data: 29 % score in games that reach
  it, 52 % in the others) and how think time goes with errors.
- (−) Think time and errors are correlated, not causal: hard positions take longer. The
  dashboard says so.
- (−) In time trouble games are often decided, so lost win chance (our error measure) is
  small there; error rates look lower than they "feel".

## ADR-032: Show every move label, not only errors

- **Status:** Accepted · **Date:** 2026-12-01

### Context
The phase, position, clock and think-time views (ADR-030, ADR-031) showed only
inaccuracies, mistakes and blunders. On the main user's 79,443 analysed moves, errors cause
78 % of the win chance lost, but "good" moves (20 % of moves) cause 18 %, more than all
mistakes, and the share of best moves separates wins from losses (38.9 % vs 30.7 %) as
clearly as blunders do. Neither showed.

### Decision
- Every move bucket reports all six labels of non-forced moves per 100 moves (`best`,
  `excellent`, `good` added to the API; the six add up to 100 before rounding).
- The dashboard draws each bucket as one 100 % bar from best (left) to blunder (right), so
  both ends line up across buckets. Labels are an ordered scale, so the colours diverge:
  a green ramp, a neutral gray for "good", a red ramp for errors; each ramp checked for
  monotone lightness, visible steps and contrast in light and dark themes. The same reds
  replace the yellow/orange/red used for errors elsewhere.
- Bars get a height per row (`alt.Step`): Streamlit 1.67 squeezes a chart with a fixed
  total height and categories on the y axis to nothing.

### Alternatives
- **One "% best or excellent" figure** next to accuracy: smaller, but hides the "good" leak.
- **Wait for MultiPV 2 (Phase 14)**, which separates obvious best moves from hard-found
  ones (Great / Brilliant): still planned; this shows what the stored labels can today.

### Consequences
- (+) Good moves and small leaks are visible, not only errors.
- (−) Small error segments (≈ 5 %) are thinner than in the old error-only bars; the
  tooltip gives each value.

## ADR-033: Opponent countries from profiles, fetched in batches after each sync

- **Status:** Accepted · **Date:** 2026-12-01

### Context
V2 asks for results by the opponent's country. Chess.com puts a country only on a player's
profile (`"country": ".../pub/country/IN"`), never in game data: one request per opponent.
The main user has 2,409 different opponents in 2,447 games; Chess.com rate-limits parallel
requests, so they must be fetched one at a time (~15–20 minutes in all).

### Decision
- **Automatic:** every sync queues an `enrich_players` job (deduplicated per player,
  priority 200, after the sync's auto-analysis). No button.
- **Batches of 100**, newest opponents first, each queuing the next while some remain. One
  long job would hold a worker for 20 minutes, so a game someone asks to analyse would wait.
  The continuation isn't deduplicated (its parent still runs under the shared key), so a
  sync during a run can start a second chain; both skip checked profiles, so at worst a few
  are fetched twice.
- **Storage:** profiles whole in `raw.player_profiles` (versioned by content hash, like
  games); `core.players.country_code` parsed from the link, `profile_checked_at` set on
  every check, so unknown or closed accounts (404 / 410) are checked once, not retried.
  An odd answer for one profile is logged and recorded as checked; an outage stops the
  batch (retried later), keeping what was checked.
- **Fetched once:** countries are self-declared and can change, but aren't refreshed yet.
- Country names: a static table of ISO 3166-1 codes plus Chess.com's own (`XE` England,
  `XS` Scotland, `XX` International, ...); an unknown code shows as itself.
- `GET .../stats/countries`: per country, results over all games, accuracy over analysed
  ones, and coverage (how many games have a country yet, how many aren't checked yet).

### Alternatives
- **A button, like "Analyse all":** the user decides when, but new opponents stay unknown.
- **One job per opponent:** parallel workers would hit Chess.com's rate limit.
- **One long job:** blocks a worker (see above).
- **pycountry for names:** a dependency for one lookup table.

### Consequences
- (+) Countries appear without any action, newest opponents first.
- (−) The first run makes ~2,400 requests; results fill in over ~20 minutes.
- (−) With ~1 game per opponent, small countries have too few games to mean much; the
  dashboard filters by a minimum number of games.

## ADR-034: MultiPV 2 at 600k nodes, and Great moves

- **Status:** Accepted · **Date:** 2026-12-01

### Context
V2 asks for moves that found the only good continuation. That needs the engine's
second-best line as well as its best (MultiPV 2). Measured on 60 of the main user's
positions, at the V1 budget of 300k nodes: one line reaches depth 18.6; two lines share
the budget and reach only 16.9, and the best move changed in 13 of 59 positions. Two lines
at 600k nodes reach 18.7 at 1.2 s per position, twice the V1 time.

### Decision
- **Engine:** MultiPV 2 at 600k nodes (settings `engine_multipv`, `engine_nodes_per_position`),
  so labels stay as reliable as V1's. The second line is stored as `pv_rank = 2`.
- **Great** (classifier v2): the engine's best move, played, when the second-best line
  would lose at least 20 % win chance for the mover: every other move would have been a
  mistake or worse (the existing mistake threshold, ADR-024). Without a second line (V1
  analyses, a single legal move) a best move stays "best". Brilliant (Great plus a
  sacrifice) is left for later: detecting a sacrifice is a heuristic to validate on real
  examples first.
- **History:** a new config, so old analyses are kept, not overwritten. New and opened games
  get the new settings; *Analyse all* re-analyses the rest when the user chooses. Its
  progress now counts games analysed with the **current** settings (the newest config), and
  each worker registers its config at startup so this is right before its first game.
  Statistics keep counting any fresh analysis, preferring the newest config per game.

### Alternatives
- **MultiPV 2 at 300k nodes:** no extra compute, but a shallower search changes labels.
- **Re-analysing everything at once / never:** the user decides when, with "Analyse all".
- **Brilliant now:** see above.

### Consequences
- (+) "Great" marks positions where only one move held: also a measure of how hard a
  position was, for studying positions (Phase 15).
- (−) Analysis takes twice as long (~80 s per game per worker); re-analysing ~2,460 games
  is ~55 h on one worker, ~7 h on eight.
- (−) Until the history is re-analysed, Great appears only in games analysed since.

## ADR-035: Study positions: one move definition, a move list, a board

- **Status:** Accepted · **Date:** 2026-12-01

### Context
The move charts (phase, position, clock, think time) say *where* errors happen; the user
wants to get from a segment such as "30 s+ × blunder" to the positions themselves and
study them on a board (requested 2026-12-01, after the think-time finding).

### Decision
- **One per-move definition.** `move_facts` (analytics/queries.py) gives every analysed,
  non-forced move of the player all its dimensions: phase, position, clock, think time.
  The weakness and time statistics and the new move list all read it, so a list always
  matches its chart. Moving the two queries onto it changed no result (checked on the
  user's data within one snapshot), and it stays checked against the Python reference
  definitions (ADR-030, ADR-031).
- **`GET .../stats/moves`** with `dimension`, `bucket` and `label`: the moves of one
  segment, newest first (up to 200), with what the board needs: game, ply, move, time
  spent, clock, win % lost, the engine's best move. The usual filters apply.
- **Study board** (dashboard): a chart segment is clickable and lists its moves; a move
  opens its game at the position before it, the move played drawn as an arrow. The
  engine's best move and line stay **hidden until "Show"**, so the player thinks first.
  Back / forward step through the game. Drawn with python-chess (SVG), no custom
  JavaScript.

### Alternatives
- **Best move always visible:** faster to scan, but reading answers is not studying.
- **An interactive board** (try moves, ask the engine): needs a JavaScript board and a live
  engine in the API; left for later.
- **A separate query per list:** the list and the chart could drift apart.

### Consequences
- (+) From a statistic to the exact positions behind it in two clicks.
- (−) The move list re-runs the per-move query (~0.5 s on 80,000 moves).

## ADR-036: Explaining moves with tactics confirmed by the engine's lines

- **Status:** Accepted · **Date:** 2026-12-03

### Context
The user wants to know *why* a move is a blunder or a Great move. Three ways were offered:
facts from the engine's lines only, those facts plus named tactics, or an LLM writing a
coach-style text. The user found facts alone too basic and chose named tactics.

### Decision
- `analytics/explain.py`, pure python-chess, from data already stored: the position, the
  move, the engine's best and second-best line before it, and its best line after it.
- **Tactics** are pattern checks: hanging piece, recapture, fork, discovered attack (and a
  double attack with it), skewer, pin, mate and back-rank mate. Each names its target
  squares, and **counts only if the engine's line actually captures one** (mates always
  count): a pattern the line doesn't cash in is a false alarm.
- **Errors:** headline in this order: a forced mate it allows, a confirmed tactic against
  the player, material it loses (counted from before the move, so a trade isn't a loss),
  then what was missed (a mate, a tactic or material the engine's move won that the
  played move didn't). Always: the win chance before and after, and the opponent's best
  answer as a line.
- **Great:** what the only move does (mate, tactic, recapture, material) and what the next
  best move would have cost.
- Computed on request (`GET /games/{id}/moves/{ply}/explanation`, ~9 ms), nothing stored.
  `motifs` are returned so they can be counted across games later.

### Alternatives
- **Facts only:** reliable but, in the user's words, very basic.
- **An LLM:** reads best, but costs per explanation and makes chess mistakes; it could
  later phrase these checked facts, never replace them.
- **Storing explanations:** not needed at 9 ms; a "which tactics do I fall for" statistic
  would store motifs per move then.

### Consequences
- (+) Checked on 300 of the user's blunders and mistakes: no errors; 61 % get a named
  reason (hanging piece 21 %, missed win 16 %, material 16 %, fork, mate, pin ...).
- (−) Pattern checks, not understanding: 39 % (mostly mistakes) are positional or deeper
  than the line shows, and say so instead of inventing a reason.

## ADR-037: An opening explorer over the player's own games

- **Status:** Accepted · **Date:** 2026-12-04

### Context
"Deeper openings" (Phase 17) could mean an explorer of the player's own games, errors per
opening, or proper opening names from Lichess's dataset. The user chose the explorer:
which moves, in their own games, lead to good and bad results.

### Decision
- `GET .../stats/explorer?color=&moves=` (UCI, comma-separated): the player's games as
  that colour that began with the line, and every move played next, with games, share
  and the player's W/D/L and score after it. The usual filters apply.
- **By move order**, not position: each game's first moves as one string, matched by
  prefix in SQL (8–140 ms on 2,475 games). Transpositions are separate lines, which is how
  players remember their openings.
- **30 half-moves deep**: the opening and a little more.
- Dashboard: on the Openings page, a board (from the player's side), the line so far and a
  table of next moves; selecting a row goes deeper, ◀ goes back. Moves with fewer than 5
  games are marked: their score says little.

### Alternatives
- **By position (FEN):** merges transpositions, but needs a position per ply and per game.
- **Errors per opening, Lichess names:** offered, not chosen for now.

### Consequences
- (+) Shows, from the user's own games, where a line goes right or wrong (e.g. as Black
  against 1.e4: 58.8 % with 1...d5, 47.2 % with 1...e5).
- (−) Small samples deep in the tree; the table marks them.

## ADR-038: Lichess as a second platform, behind the same GameSource

- **Status:** Accepted · **Date:** 2026-12-15

### Context
V3 adds Lichess. The ingestion contract (`GameSource`) was built around Chess.com's monthly
archives with ETags; Lichess exports a user's games as one NDJSON stream filtered by date,
without ETags. Lichess also has a classical time class and reports how a game ended as a
`status`, not as per-player result codes. The user chose separate accounts per platform,
with a platform switch in the dashboard (a combined view waits for V4 users).

### Decision
- **Same contract, no new sync code:** the Lichess adapter presents each calendar month,
  from the account's creation, as one archive (a `since`/`until` window).
- **Skip finished months:** a month fetched at least a day after it ended is stored with
  the etag `lichess-month-complete`; asking for it again with that tag answers "not
  modified" without a request. Only the current (and just-ended) month is downloaded on
  each sync. A full refresh ignores the tags and downloads everything.
- **A `classical` time class** (migration 0008), used only by Lichess.
- **Shared result codes:** the mapper translates Lichess's status into the codes Chess.com
  defined (checkmated, resigned, timeout, ...), so the analytics need no per-platform SQL.
- **Ratings after the game** on both platforms (Lichess: rating + ratingDiff).
- One adapter registry (`ingestion/sources.py`) used by the worker and the CLI; retries
  shared by both adapters (`ingestion/http.py`).
- **Dashboard (Phase 19):** a Chess.com / Lichess switch in the sidebar; each platform
  keeps its own username, and every request carries `platform`. Lichess opening names
  ("Ruy Lopez: Berlin Defense") group into families by the part before the colon.
- **e2e:** a Lichess stub next to the Chess.com one; CI never calls either real API.

### Alternatives
- **A per-game cursor (newest game seen) instead of months:** fewer requests, but a second
  kind of incremental state next to `archive_fetches`.
- **Re-fetch every month on every sync:** simplest, but years of history per sync against
  Lichess's rate limit.
- **Fold classical into rapid; store Lichess statuses as received:** rejected by the user.

### Consequences
- (+) Sync, processing, analysis and every statistic work for Lichess unchanged.
- (−) A correspondence game created in a month and finished after it was marked complete
  is missed until a full refresh.
- (−) "draw" is a new shared code: Lichess does not say whether a draw was agreed, by
  repetition or by the 50-move rule.

## ADR-039: Email + password accounts with API sessions

- **Status:** Accepted · **Date:** 2026-12-16

### Context
V4 brings user accounts. Until now anyone who could reach the API or dashboard saw and
did everything. The user chose email + password (over Google or Lichess sign-in), no
proof that a linked chess account is yours (games are public), a combined view over
linked accounts and a daily automatic sync (Phases 22–23).

### Decision
- **Schema `app`:** `users`, `sessions`, `user_players` (migration 0009).
- **Passwords:** argon2id (argon2-cffi, library defaults; rehashed at sign-in when the
  defaults get stronger). 10 to 128 characters. Sign-in answers "wrong email or
  password" for both a wrong password and an unknown email, and verifies a dummy hash for
  unknown emails so timing doesn't reveal which addresses exist.
- **Sessions:** the API issues a random 256-bit token (`Authorization: Bearer`); the
  database stores only its SHA-256, so a leaked copy can't sign anyone in. 30 days.
  Opaque tokens rather than JWTs: sign-out is a row delete, no key to manage.
- **Every `/api/v1` endpoint needs a session** except `/auth/register` and
  `/auth/login`; `/health` stays open. `/me` lists the user's linked players;
  `POST /me/players` links one (a placeholder player if never synced) and queues its sync.
- **Any signed-in user may view any player** (public data), as before.
- **Dashboard:** a sign-in / create-account screen before anything else; the token lives
  in Streamlit session state (per browser tab), never in a URL. Signing in fills each
  platform's username with the first linked account. A "My accounts" page links and
  removes accounts.

### Alternatives
- **Sign in with Google (OIDC) / Lichess OAuth:** no passwords stored, but outside setup
  (Google) or Lichess users only; rejected by the user for now.
- **JWT access tokens:** stateless, but no simple revocation.

### Consequences
- (+) Works offline, in CI and in the e2e stack with no outside service.
- (−) A page reload signs out (Streamlit keeps no cookie of ours); acceptable locally,
  to revisit with deployment (V5). *Resolved by ADR-042.*
- (−) No password reset or email verification until email sending exists (V5); no
  sign-in rate limiting yet (V5, behind a public URL).

## ADR-040: Combined statistics over a user's linked accounts

- **Status:** Accepted · **Date:** 2026-12-16

### Context
With accounts (ADR-039) a user links a Chess.com and a Lichess account. The user chose
to see them together in V4, not only one platform at a time.

### Decision
- **`/api/v1/me/stats/{view}`**: every stats view over all the signed-in user's linked
  players, with the same filters and responses as `/players/{username}/stats/{view}`.
  Both are built by one router factory; only how the players are chosen differs.
  404 "link a chess account first" without linked accounts.
- **The analytics queries take one player id or several** (`gp.player_id = ANY(...)`).
  Measured on 2,518 real games: as fast as before or faster for every view.
- **Ratings are never mixed:** rating points carry their `platform`; the rating history
  and the opponent-strength bands (rating before the game) are computed per platform and
  time class. The dashboard names the platform when several are shown.
- **Dashboard:** "All" next to Chess.com and Lichess in the sidebar. Games are listed,
  synced and "Analyse all"-ed per account, so those ask for a platform. On a game page,
  "you" is any linked account. Combined stats are cached per user.

### Alternatives
- **Merging players into one identity:** a deeper model change for no gain while every
  statistic is a sum over games.
- **A combined games list:** needs paging across players; per-account lists suffice now.

### Consequences
- (+) One view of all your chess, every chart included, with no new SQL.
- (−) Accuracy from the sites (Chess.com's or Lichess's own) is two different formulas;
  the combined accuracy chart shows them under one "site" legend entry.

## ADR-041: Daily sync of linked accounts, run by the workers

- **Status:** Accepted · **Date:** 2026-12-16

### Context
Linked accounts (ADR-039) should stay up to date without clicking Sync. The user chose a
daily automatic sync.

### Decision
- **The workers check the clock** between jobs, about once a minute. After the configured
  hour (`CHESS_DAILY_SYNC_HOUR_UTC`, default 6 = 11:30 in India) the first worker to
  insert today's `ops.schedule_runs` row queues a sync job for every linked account, in
  the same transaction. The primary key makes it once a day however many workers run.
- **Catch-up:** a laptop that was off at 06:00 syncs as soon as a worker starts that day.
- **Background priority (200):** a sync or analysis someone is waiting for still goes
  first. Syncs already queued are not doubled (the usual dedup key). Each sync then
  queues the analysis of its latest games, as after any sync.
- A failing check is logged and retried a minute later; it never stops the worker.
- `CHESS_DAILY_SYNC_ENABLED=false` turns it off (the e2e stack does).

### Alternatives
- **A separate scheduler container (cron, APScheduler):** one more service to run and
  monitor; and with the machine off at the hour, plain cron simply skips the day.
- **Postgres `pg_cron`:** an extension outside the image we use; the queue logic would be
  split between SQL and Python.

### Consequences
- (+) No new service; works with one worker or many; survives restarts.
- (−) Per-day granularity only; a different schedule per user would need more state.

## ADR-042: Staying signed in with a browser cookie

- **Status:** Accepted · **Date:** 2026-12-22

### Context
The dashboard kept the session token only in Streamlit's session state (ADR-039), so
every page reload or new tab signed the user out.

### Decision
- **The token also lives in a `chess_session` cookie** for the dashboard's site:
  `Path=/`, `SameSite=Strict`, `Max-Age` 30 days (the API session's length), `Secure`
  when served over https.
- **Reading:** on a new browser session the dashboard reads the cookie
  (`st.context.cookies`) and checks the token with `GET /api/v1/me`. The API stays the
  judge: an expired or revoked token shows the sign-in screen and the cookie is deleted.
- **Writing:** Streamlit cannot set cookies, so a tiny script (`st.html` with JavaScript)
  sets it after sign-in and deletes it after sign-out, only when it changes.
- **Sign out** revokes the session in the API and deletes the cookie; the tab remembers
  it signed out, so the cookie its page was loaded with can't sign it back in.

### Alternatives
- **Token in the URL** (`?session=…`): ends up in history and in shared links.
- **A "Remember me" box:** safer on shared computers; not needed for personal use yet.
- **Streamlit's `st.login`:** OpenID Connect only (Google etc.), not our own accounts.

### Consequences
- (+) Reloads, new tabs and browser restarts stay signed in; no new dependency.
- (−) Set by JavaScript, the cookie can't be `HttpOnly`, so a script injected into the
  page could read it. The dashboard renders no user-written HTML; revisit with deployment
  (a proxy can set an HttpOnly cookie).

## ADR-043: A Next.js web app replaces the Streamlit dashboard

- **Status:** Accepted · **Date:** 2026-12-22

### Context
The Streamlit dashboard shows the right numbers but looks scattered: one long column,
filters mixed with navigation, plain numbers with no comparison, default chart styling.
The user wants a professional product people come back to (mockup:
https://claude.ai/artifact/15npmmos7Y6fMkXHQfBzJa). Streamlit can be restyled only so far.

### Decision
- **A Next.js app in `web/`** (TypeScript, App Router, Tailwind CSS, shadcn/ui), its own
  image and compose service (port 3000). It replaces the dashboard page by page
  (Phases 25–31); the dashboard keeps working until then.
- **Backend for frontend:** the browser talks only to Next.js. Its server keeps the API's
  session token in an **HttpOnly** cookie (`chess_session`, SameSite=Lax, Secure except on
  local http) and calls FastAPI with it. FastAPI needs no CORS and can stay private.
  Sign in, create account and sign out are Server Actions; a quick check in `proxy.ts`
  sends visitors without a cookie to sign in, and the API stays the judge (a 401 sends the
  user to `/session-expired`, which deletes the cookie). No session data of our own: the
  cookie holds the API's opaque token (ADR-039).
- **Types from the API:** `src/lib/api-schema.d.ts` is generated from FastAPI's OpenAPI
  schema (`npm run gen:api`, `scripts/export_openapi.py`, no database needed). CI fails
  if it is out of date.
- **Next.js 16 defaults kept:** Cache Components and partial prerendering: the page frame
  is static and instant; per-user parts stream in behind loading skeletons.
- **Dark theme first,** one blue accent, orange for errors (mockup colours as CSS variables).
- **Filters in the URL** (`?platform=&time_class=&range=`), read on the server, so every
  view can be reloaded and shared. "All" uses `/me/stats` (ADR-040); one platform uses that
  platform's linked account.
- **Tests:** Vitest for server code (API client, proxy); the e2e stack checks the web app
  sends visitors to sign in. CI has a `web` job: types up to date, lint, typecheck, tests,
  build; the `docker` job builds the image and runs it in the e2e stack.

### Alternatives
- **Restyle Streamlit:** 2–3 days for about 70% of the mockup; layout and interaction
  stay limited.
- **Browser calls FastAPI directly (SPA):** the token readable by page scripts, CORS, a
  public API, spinners instead of server rendering.

### Consequences
- (+) Full control of design; resolves ADR-042's non-HttpOnly cookie; a standard web stack
  ready for deployment.
- (−) A second language (TypeScript) and toolchain (npm) in the repository; two frontends
  side by side until Phase 31.
- The `web` CI job is not yet a required status check (the ruleset is applied by hand).

## ADR-044: The web app's chessboard: react-chessboard and chess.js

- **Status:** Accepted · **Date:** 2026-12-23

### Context
The opening explorer (Phase 27) and the game and study board (Phase 30) need a board in
the browser. The API already sends positions (FEN) and moves; the board draws them, and
should let the user play a move to go deeper.

### Decision
- **react-chessboard** (MIT) draws the board: drag and drop, arrows, square highlights,
  orientation. One wrapper, `components/chess-board.tsx`, sets the theme's colours, so
  every board in the app looks the same.
- **chess.js** (BSD-2) checks a dragged move is legal and gives the position after it,
  so the board moves at once while the server loads the next step (`useOptimistic`).
- The explorer's line is in the URL (`?color=&line=e2e4,e7e5`): reload, share and the
  browser's Back all work. A line the API rejects (422) starts over at the start position.

### Alternatives
- **Our own SVG board** (no dependency, as the Streamlit dashboard does): no dragging;
  arrows and highlights would be ours to build in Phase 30.
- **chessground** (Lichess's board): polished, but GPL-3: distributing the app would
  require releasing it under GPL-3.

### Consequences
- (+) Dragging, arrows and highlights now; Phase 30 reuses the same board.
- (−) Two dependencies (about 60 KB) to keep up to date.

## ADR-045: Studying your moves from the charts in the web app

- **Status:** Accepted · **Date:** 2026-12-23

### Context
The Accuracy and Time pages show your moves split by label per bucket (game phase,
position, clock, think time). The Streamlit dashboard lists a clicked segment's moves and
opens one on its game page (ADR-035). The web app needs the same, before the full study
board of Phase 30.

### Decision
- **Segment and move in the URL:** `?segment=think_time:30s_plus:blunder&move=8672:37`.
  Reload, Back and links work: the Overview's findings link to their segment.
- **Bars drawn on the server**, each segment a link (no chart library, no client code).
- **A side panel** (shadcn Sheet) for one move: the board at the position before it, your
  move (orange arrow) and the engine's best (blue), win % lost, evaluation before and
  after from your side, think time and clock; *Show why* asks for the explanation
  (ADR-036) only when wanted, so the position can be studied first; Newer / Older step
  through the list. Built from `/games/{id}` and `/games/{id}/analysis`, so any page can
  open it; Phase 30 grows it into the study board.
- **"Analyse all" on the Accuracy page** when one platform is picked (analysis runs per
  account); server actions find the account from the session, never from the page, and
  check their arguments (they come from the browser).

### Alternatives
- **Link to the Streamlit game page** until Phase 30: two apps side by side.
- **A list without a board:** moves you can't look at.

### Consequences
- (+) From a finding to the position in two clicks, all in the new app.
- (−) The panel reads the whole game for one move; fine at this size.

## ADR-046: A game list in the statistics API

- **Status:** Accepted · **Date:** 2026-12-23

### Context
The web app's All games page lists games with the same filters as every other page.
`/players/{username}/games` lists one account only, has no period filter, and returns the
platform's accuracy, not ours (the Streamlit page fetched ours with a second call).

### Decision
- **`GET .../stats/games`** in both statistics scopes (ADR-040): `/me/stats/games` (every
  linked account) and `/players/{username}/stats/games?platform=`. Same filters as the
  other statistics (`time_class`, `since`, `until`), plus `outcome`, `limit` (≤ 100) and
  `offset`.
- Each row: the game from the player's side, the opponent, `analysed`, our `accuracy`
  and the player's `great`, `inaccuracies`, `mistakes`, `blunders`.
- **The page is cut first,** then only its games' moves are read for accuracy: the SQL
  for accuracy and label counts per game (`_PER_GAME_QUALITY`) is shared with
  `/stats/accuracy`, so both always agree.
- `/players/{username}/games` stays as it is for existing clients.

### Alternatives
- **Web only:** pick a platform on this page, the period filter ignored, two calls.
- **Extend `/players/{username}/games`:** no combined list; filters different from the stats.

### Consequences
- (+) The page works with every filter; one call per page of 50.
- (−) Two game listings in the API (the old one for compatibility).

## ADR-047: The game page steps through moves in the browser

- **Status:** Accepted · **Date:** 2026-12-23

### Context
The game page (`/games/<id>`) shows one game move by move. The game (every move and the
position after it) and its analysis (every position's evaluation and engine line, every
move's label) come in two API calls that the server already makes for the side panels.
Pressing → should feel instant, and a link should still open a given move.

### Decision
- **The server reads the game once** and turns it into steps (`lib/review.ts`: position,
  your win chance, evaluation, engine line in SAN, your label) for a client component.
- **Stepping is client state;** the URL keeps `?ply=N` with `history.replaceState`
  (Next.js syncs it with the router), so a link or reload opens the same move and stepping
  doesn't fill the browser history.
- **Labels only on your moves,** as everywhere else (the app judges your play). Win chance
  uses the classifier's curve, so the graph and the labels agree.
- **Trying moves:** any legal move from the shown position starts your own line (chess.js);
  the game's next move just steps on. It isn't evaluated: there is no engine in the
  browser and the API only analyses played games. ← takes a tried move back, Esc leaves.

### Alternatives
- **A server render per move** (like the move panel): simple, but 100–300 ms per step and
  each step a navigation.
- **Evaluate tried moves:** an engine in the browser (Stockfish WASM, several MB) or an API
  for positions; worth it later if trying ideas gets used.

### Consequences
- (+) Instant stepping, keyboard included; shareable links to a move.
- (+) No API change.
- (−) The whole game and analysis go to the browser (tens of KB for a long game).
- (−) The sidebar's highlight now streams in (`/games/<id>` can't be prerendered with its
  path), so the nav shows without a highlight for a moment.

## ADR-048: Retire the Streamlit dashboard

- **Status:** Accepted · **Date:** 2026-12-23 · **Supersedes:** ADR-027 for the UI

### Context
The Next.js web app (ADR-043) now has every page the Streamlit dashboard had: Overview,
Openings with the explorer, Accuracy, Time, Opponents, All games, the game page and, last,
My accounts (Phase 31). Keeping both means two UIs to update whenever the API changes,
a second image and container, and CI steps for both.

### Decision
- **Delete `frontend/`** with its image, compose service, CI steps (unit, AppTest and e2e
  page tests) and the e2e health check. Git history keeps the code.
- **My accounts in the web app:** link by platform and username (server action, checked
  like the API's username rule), and per account its games, last sync and share analysed,
  with *Sync* and *Remove*. Sync and Remove only act on an account the session has
  linked: the server looks it up in `/me` and ignores what else the browser sends.
- Remove asks once more in place (no browser dialog), and says the games stay.

### Alternatives
- **Stop running it but keep the code:** dead code that drifts from the API.
- **Keep both:** double the work for every API change.

### Consequences
- (+) One UI, one frontend image; CI is a few minutes shorter.
- (−) The dashboard's end-to-end page tests are gone; the web app has unit tests and an
  e2e check that it starts and redirects to sign-in. Browser e2e tests (Playwright) would
  close that gap.
- (−) A few dashboard extras aren't ported: the opponent's move labels on the game page
  (by choice: the app judges your play) and following a sync until it finishes.

## ADR-049: A limit on wrong passwords per email

- **Status:** Accepted · **Date:** 2026-12-23

### Context
Sign-in accepted unlimited attempts: anyone could guess passwords for an email at the
speed of argon2 (ADR-039). The browser never calls the API: the web app's server does, so
the API sees the web server's address, not the visitor's.

### Decision
- **Per email, in Postgres** (`app.login_failures`): each wrong password is a row. With
  `CHESS_LOGIN_MAX_FAILURES` (5) rows within `CHESS_LOGIN_WINDOW_MINUTES` (15), sign-in
  for that email answers **429** with `Retry-After` (when enough failures leave the
  window) and "try again in N minutes", even with the right password.
- **Unknown emails count the same**, so a 429 never reveals whether an account exists.
- While blocked, the password isn't checked and the attempt isn't recorded: no argon2
  work for an attacker's guesses, and the block can't be extended by more guesses.
- A **transaction-scoped advisory lock per email** serialises its attempts, so parallel
  guesses can't slip past the count together.
- A successful sign-in clears its email's failures; every failure deletes rows older than
  the window, so the table stays small.

### Alternatives
- **Also per visitor IP:** needs the web app to forward the visitor's address in a header
  the API trusts; better done by the deployment's proxy (V5 deploy).
- **In memory:** lost on restart and not shared between API copies.
- **Lock the account until a reset:** stronger, but anyone could lock anyone out for good.

### Consequences
- (+) At most 5 guesses per email per 15 minutes (about 480 a day), across every API copy.
- (−) Someone who knows your email can block your sign-in for 15 minutes by guessing; an
  existing session (30 days) isn't affected.
- (−) Spreading guesses over many emails isn't limited: per-IP limits at the proxy will.

## ADR-050: Stockfish in the browser for positions you try

- **Status:** Accepted · **Date:** 2026-12-23

### Context
The game page (ADR-047) lets you move pieces to try your own ideas, and shows games that
aren't analysed yet. Neither has an evaluation: the API only analyses played games, in the
background. You want an evaluation bar and the best move for any position, live.

### Decision
- **stockfish.js** (npm `stockfish`, Stockfish 19 to WebAssembly, GPL-3.0), the **lite
  single-threaded** build: 1.8 MB, runs in a Web Worker, needs no cross-origin isolation
  headers. `scripts/copy-engine.mjs` copies it to `public/engine/` before `dev` and `build`
  (not committed); the sign-in proxy lets `/engine/` through.
- **Used only where the stored analysis has nothing:** positions you try and games without
  an analysis. Played positions of an analysed game keep the server's evaluation, so the
  bar, the graph and the move labels agree.
- `useEngine` searches to depth 18, streaming each depth to the bar; a new position stops
  the current search first; finished results are kept per position (going back is
  instant). UCI scores (side to move) become your win chance with the classifier's curve.
- **Evaluation bar** beside the board: your win chance, and the change from the last move
  (in the label colour on your errors). **Sounds** are synthesised with the Web Audio API
  (move, capture, check; mute remembered), so there are no audio files to ship or license.
- The page links Stockfish's source and licence next to the engine line (GPL).
- **Label badges** on the last move's square: your moves' stored labels; tried moves (and
  your moves in games not analysed) labelled from the live engine with the classifier's
  rules (forced, the engine's best, then 30/20/10/2 win % lost). No Great for tried moves:
  that needs the second-best line, which the live engine doesn't search.

### Alternatives
- **An API endpoint running the server's Stockfish:** 0.5–1 s per try, server CPU per click,
  needs a rate limit; nothing to download.
- **The full NNUE build (≈94 MB) or multi-threaded:** stronger, but a long download, and
  threads need COOP/COEP headers that would affect the whole app.

### Consequences
- (+) Instant, free for the server, works for any position you set up.
- (−) The lite network is weaker than the server's Stockfish and searches less deep, so a
  tried position's numbers can differ a little from the stored ones next to it.
- (−) It uses the visitor's CPU while thinking (about a second per position).

## ADR-051: Password reset by emailed one-time link, over SMTP

- **Status:** Accepted · **Date:** 2026-12-24

### Context
A forgotten password meant a lost account. Nothing in the project sent email yet, and
local development and CI must not send real email (or call outside services).

### Decision
- **Flow:** `POST /auth/password-reset {email}` always answers `202` with the same text; if
  an account has the email (and it asked for fewer than 3 links in the last hour), the API
  creates a random 256-bit token, stores only its SHA-256 in `app.password_resets` with a
  30-minute expiry, and emails `CHESS_WEB_URL/reset-password?token=…` **after** the
  response (a background task), so neither the answer nor its timing reveals whether the
  email has an account. `POST /auth/password-reset/confirm {token, password}` sets the
  password once (the row is locked, then marked used), **signs out every session** and
  lifts the sign-in limit (ADR-049) for that email.
- **Email over SMTP** (`services/mail.py`, `CHESS_SMTP_*`), so any provider works when
  deployed. Locally, compose runs **Mailpit**, which catches every email (inbox at
  http://localhost:8025). No SMTP host configured: the email is skipped and logged as such
  (never the link). Tests use a fake mailer.
- **Web:** *Forgot password?* on the sign-in page, `/forgot-password` and
  `/reset-password` (public; the reset page sends no Referer, the token being in its URL).

### Alternatives
- **A provider's HTTP API now:** an account and API key before anything works locally.
- **Logging the link:** not usable by anyone else.
- **A code to type instead of a link:** shorter-lived but more friction; links are standard.

### Consequences
- (+) Works locally with no account anywhere; a real provider is configuration only.
- (−) Whoever controls your inbox controls your account (as on most sites).
- (−) Deployment needs a sending domain set up with the provider (SPF/DKIM) or emails land
  in spam.

## ADR-052: Jobs belong to who started them; per-user daily limits

- **Status:** Accepted · **Date:** 2026-12-24

### Context
The launch audit (2026-12-24) found that any signed-in user could queue unlimited syncs
and engine analyses of any username (an "Analyse all" of a large account is days of CPU),
cancel another user's "Analyse all", and read any job by its sequential id, which shows
what other users look up. Accounts are free to create, so this had no bound.

### Decision
- `ops.jobs.requested_by_user_id` records who started a job (NULL = the system's own work:
  daily sync, auto-analysis, enrichment). The game analyses an "Analyse all" queues belong
  to its requester too (carried in its payload).
- `GET /jobs/{id}` answers only the requester (anyone else: `404`). Stopping an "Analyse
  all" cancels only the caller's queued analyses. Responses never show who started a job.
- Limits per user over a rolling 24 hours, counting jobs the user **created**: 30 syncs,
  100 single-game analyses, 3 "Analyse all". A request that joins work already queued
  creates nothing and costs nothing. The limit is checked after the insert, in the same
  transaction, and a refusal rolls it back: `429` with `Retry-After`.
- "Analyse all" queues at most the newest 2,000 games not yet analysed per request.
- At most 20 linked accounts per user (`409`): each is synced every day.
- In production (`CHESS_ENV=production`) the API serves no `/docs`, `/redoc` or schema.
- All limits are settings (`CHESS_QUOTA_*`, `CHESS_ANALYSE_ALL_MAX_GAMES`,
  `CHESS_MAX_LINKED_PLAYERS`).

### Alternatives
- **Limits per IP at a proxy only:** needed at deployment too, but one account can use many
  IPs, and costs here are per action, so limits belong to the account.
- **Counting from a separate usage table:** the jobs table already records each request.
- **Hiding a deduplicated job from the second requester:** they asked for that work, so
  they get its id and status in the response; only follow-up reads are owner-only.

### Consequences
- (+) Bounded cost per account; one user can't stop or watch another's work.
- (−) A user who joined someone else's queued sync can't poll it by id (the web app
  doesn't poll jobs).
- (−) Jobs queued before this change have no requester: nobody can stop those bulk
  analyses (they run to the end).

## ADR-053: One platform API job at a time; follow 301, respect 410

- **Status:** Accepted · **Date:** 2026-12-24

### Context
Chess.com's Published-Data API guidance (checked 2026-12-24) says requests made one at a
time are unlimited, parallel ones may get `429`, abnormal activity can get an application
blocked entirely, `301` means the URL moved, and `410` means no data will ever be at that
URL. Lichess also asks for one request at a time. Each sync was already serial, but with
`CHESS_WORKERS > 1` two workers could run two Chess.com syncs at once. A `301` became an
error, and a closed account was re-synced every day.

### Decision
- **At most one platform API job per platform** (`sync_player`, `enrich_players`; payload
  `platform`) runs at a time, however many workers there are. The claim query skips such a
  job while another for its platform holds a live lease. The check runs under a
  transaction-level advisory lock taken with `pg_try_advisory_xact_lock`: a worker that
  can't get it at once claims other work this time, so workers still never wait for each
  other. Engine work runs in parallel as before.
- **Chess.com client:** follows up to 3 redirects, only within the configured API host
  (a redirect elsewhere is an error); `410` on a profile or archive list raises
  `PlayerClosedError` (never retried); `410` on one month's archive is stored as empty.
- **`core.players.source_status`** (`active` / `not_found` / `closed`) records the answer at
  each sync. The daily sync leaves out accounts that aren't `active`; a sync someone asks
  for checks again, and success sets `active`.

### Alternatives
- **A rate limiter shared through Redis:** a new service for a rule the job queue can
  enforce on its own.
- **One sync worker:** wastes workers on engine work and still serialises Lichess behind
  Chess.com.

### Consequences
- (+) We stay within Chess.com's "serial is unlimited" rule at any worker count; closed
  accounts stop costing requests.
- (−) Syncs on one platform queue behind each other: a large first sync delays the next one.

## ADR-054: Saved is not owned: verify an account with a code in its public profile

- **Status:** Accepted · **Date:** 2026-12-24

### Context
Linking an account (ADR-039) was unverified, yet the app treated linked accounts as the
user's own: "my" combined stats, "your" side in games, "Analyse all", the daily sync. Anyone
could link anyone. For a public launch the product separates **looking up** public
profiles, **saving** them (bookmarks, no ownership) and **owning** one (proven).

### Decision
- `app.user_players` stays as **saved accounts**. New `app.profile_claims`: a user asks for
  a one-time code (`KV-` + 8 characters), puts it in the account's public profile
  (Chess.com: Location or Name; Lichess: Location or Biography) and asks us to check.
- The API reads the profile through the platform's public API (Chess.com PubAPI, Lichess
  API), synchronously, at most once per 20 s per claim; a code works for 48 h because
  Chess.com may serve a profile up to a day old. Found: `verified`. The user can then
  remove the code.
- **One verified owner per account; the newest proof wins.** Only whoever can edit the
  profile can pass, so a newer proof revokes an older claim (accounts rarely change hands,
  but a stale claim must never lock out the real owner).
- **Owner-only:** combined `/me/stats`, "Analyse all" (`403` otherwise: a whole history is
  hours of engine time; saved profiles get their newest games analysed after each sync and
  single-game analysis), the daily sync, and "you" in the web app (dashboard, your side of
  the board). Analyses stay shared per game: everyone viewing a profile sees its analysed
  games.
- Existing links became saved accounts, none verified: owners verify once.
- At most 5 verifications in progress per user.

### Alternatives
- **OAuth sign-in with the platform:** proper for Lichess (open OAuth); Chess.com OAuth
  needs a partnership. A profile code works for both today; Lichess OAuth can be added.
- **Checking in a worker job:** keeps the one-request-at-a-time rule (ADR-053) strictly,
  but makes "Check now" slow and polled. A rare single profile read is acceptable.
- **Trusting links until abuse:** cheap now, but the product promise ("your analysis")
  would be untrue for anyone who links someone else.

### Consequences
- (+) "Mine" means proven; saving friends is safe and doesn't pollute your stats.
- (−) One extra step for every owner; Chess.com profile caching can delay it.
- (−) After this change, the dashboard is empty until the owner verifies.

**Amendment (2026-12-24):** jobs the system queued (`requested_by_user_id` NULL: the analysis
a sync queues, the daily sync) are readable by any signed-in user. Asking for work that is
already queued returns that job, so the asker must be able to follow it; such jobs hold only
public game data. Jobs another user started stay hidden (404). Applies to ADR-052.
