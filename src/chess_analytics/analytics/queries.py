"""Player analytics, computed with SQL at read time (ADR-008, ADR-026, ADR-029–031).

Deliberately PostgreSQL: CTEs, GROUPING SETS, DISTINCT ON, FILTER and regular expressions
keep each statistic one readable query. Nothing here is stored; every number is derived
from `core` and `analysis` when it is asked for.

Every query takes the same `Filters` (time class, date range), so all views of the
dashboard describe the same set of games.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

import chess
from sqlalchemy import text
from sqlalchemy.orm import Session

from chess_analytics.analytics import time_management as tm
from chess_analytics.analytics import weaknesses as weak
from chess_analytics.analytics.accuracy import (
    ACCURACY_DECAY,
    ACCURACY_OFFSET,
    ACCURACY_SCALE,
    HARMONIC_FLOOR,
)
from chess_analytics.analytics.countries import country_name
from chess_analytics.classification.moves import CP_CLAMP, WIN_CURVE_SLOPE

# Chess.com names every variation ("Scotch Game 3...d6"): 660 names over 2,400 games. The
# family is the name up to its first opening keyword ("Scotch Game"): 52 families. A
# heuristic on Chess.com's naming, not an opening classification (that is planned for V2).
OPENING_FAMILY_PATTERN = r"^(.*?\m(?:Opening|Defense|Defence|Game|Gambit|Attack|System)\M)"
# Lichess names say it themselves: "Ruy Lopez: Berlin Defense" is family "Ruy Lopez".
# Chess.com's names (from URL slugs) never contain a colon.
NAMED_FAMILY_PATTERN = r"^([^:]+):"

OpeningGrouping = Literal["family", "name"]


@dataclass(frozen=True, slots=True)
class Filters:
    time_class: str | None = None
    since: date | None = None  # inclusive, UTC
    until: date | None = None  # inclusive, UTC

    def where(self) -> tuple[str, dict[str, Any]]:
        """SQL conditions on `g` (core.games), and their parameters."""
        conditions, params = [], {}
        if self.time_class is not None:
            conditions.append("g.time_class = :time_class")
            params["time_class"] = self.time_class
        if self.since is not None:
            conditions.append("g.end_time >= :since")
            params["since"] = self.since
        if self.until is not None:
            conditions.append("g.end_time < :until_exclusive")
            params["until_exclusive"] = self.until + timedelta(days=1)
        return "".join(f" AND {c}" for c in conditions), params


ALL_GAMES = Filters()


def _record(row: Any) -> dict[str, Any]:
    games = row.games
    return {
        "games": games,
        "wins": row.wins,
        "draws": row.draws,
        "losses": row.losses,
        # Points per game as a percentage: a win is 1, a draw ½.
        "score_percent": round(Decimal(row.wins + row.draws / 2) * 100 / games, 1)
        if games
        else None,
    }


_RECORD_COLUMNS = """
    count(*) AS games,
    count(*) FILTER (WHERE gp.outcome = 'win') AS wins,
    count(*) FILTER (WHERE gp.outcome = 'draw') AS draws,
    count(*) FILTER (WHERE gp.outcome = 'loss') AS losses
"""

# For each game, the analysis to report: fresh and successful (ADR-017), the newest engine
# config if there are several, labelled by the newest classifier version stored for it.
#
# Query plans (found on real data): Postgres plans every later step from its estimate of
# how many rows each step returns, and an estimate of 1 row where there are thousands
# makes it loop over everything after it once per game (quadratic). Hence:
# - `analyses` joins on game_id only and computes freshness per row. Joined on game_id AND
#   moves_hash, Postgres treats the two as independent, multiplies their selectivities and
#   expects 1 analysis in all (2026-12-01: 6 s at 2,447 games).
# - MATERIALIZED steps are computed once, not inlined into each use (2026-11-28: 24 s at 418
#   games).
_CHOSEN_ANALYSES = """
analyses AS MATERIALIZED (
    SELECT ga.game_id, ga.id AS analysis_id, ga.analysis_config_id,
           ga.moves_hash = m.moves_hash AS fresh
    FROM analysis.game_analyses AS ga
    JOIN player_games AS m ON m.game_id = ga.game_id
    WHERE ga.status = 'succeeded'
),
chosen AS (
    SELECT DISTINCT ON (game_id) game_id, analysis_id
    FROM analyses
    WHERE fresh
    ORDER BY game_id, analysis_config_id DESC
),
labelled AS MATERIALIZED (
    SELECT c.game_id, c.analysis_id, max(mc.classifier_version) AS classifier_version
    FROM chosen AS c
    JOIN analysis.move_classifications AS mc ON mc.game_analysis_id = c.analysis_id
    GROUP BY c.game_id, c.analysis_id
)
"""

_ACCURACY_PARAMS = {
    "acc_scale": ACCURACY_SCALE,
    "acc_decay": ACCURACY_DECAY,
    "acc_offset": ACCURACY_OFFSET,
    "harmonic_floor": HARMONIC_FLOOR,
}

# Per game (after _CHOSEN_ANALYSES): the player's accuracy and label counts, in CTE
# `per_game`. Needs _ACCURACY_PARAMS. Shared by the accuracy stats and the game list.
_PER_GAME_QUALITY = """player_moves AS MATERIALIZED (  -- computed once, see _CHOSEN_ANALYSES
    -- The player's own moves: odd plies are made by the side to move in the start position.
    SELECT l.game_id, mc.label,
           greatest(0, least(100, :acc_scale * exp(-:acc_decay * mc.eval_loss) + :acc_offset))
               AS accuracy
    FROM labelled AS l
    JOIN player_games AS m ON m.game_id = l.game_id
    JOIN analysis.move_classifications AS mc
      ON mc.game_analysis_id = l.analysis_id AND mc.classifier_version = l.classifier_version
    WHERE ((mc.ply % 2 = 1) = (split_part(m.initial_fen, ' ', 2) = 'w')) = (m.color = 'white')
),
-- Totals per game first (one pass over the moves), then one row per game to join.
per_game AS (
    SELECT game_id,
           -- (mean + harmonic mean) / 2 of move accuracies, forced moves excluded
           -- (accuracy.py)
           round(((avg(accuracy) FILTER (WHERE label <> 'forced')
                   + count(*) FILTER (WHERE label <> 'forced')
                     / sum(1 / greatest(accuracy, :harmonic_floor))
                           FILTER (WHERE label <> 'forced')) / 2)::numeric, 1) AS accuracy,
           count(*) AS moves,
           count(*) FILTER (WHERE label = 'great') AS great,
           count(*) FILTER (WHERE label = 'inaccuracy') AS inaccuracies,
           count(*) FILTER (WHERE label = 'mistake') AS mistakes,
           count(*) FILTER (WHERE label = 'blunder') AS blunders
    FROM player_moves
    GROUP BY game_id
)"""

# Per label, the number of moves in a group of move_facts rows (see MOVE_KINDS).
_LABEL_COUNTS = """count(*) FILTER (WHERE label = 'great') AS great,
       count(*) FILTER (WHERE label = 'best') AS best,
       count(*) FILTER (WHERE label = 'excellent') AS excellent,
       count(*) FILTER (WHERE label = 'good') AS good,
       count(*) FILTER (WHERE label = 'inaccuracy') AS inaccuracies,
       count(*) FILTER (WHERE label = 'mistake') AS mistakes,
       count(*) FILTER (WHERE label = 'blunder') AS blunders"""
# Accuracy over a group of moves, as for a game: (mean + harmonic mean) / 2 (ADR-026).
_MOVES_ACCURACY = """round(((avg(accuracy)
              + count(*) / sum(1 / greatest(accuracy, :harmonic_floor))) / 2)::numeric, 1)
           AS accuracy"""


# One player's id, or several (a user's linked accounts, ADR-040): their games together.
Players = int | Sequence[int]


def _ids(players: Players) -> list[int]:
    return [players] if isinstance(players, int) else list(players)


class PlayerAnalytics:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _player_games(self, player_id: Players, filters: Filters) -> tuple[str, dict[str, Any]]:
        """CTE `player_games`: the player's games matching the filters, one row each."""
        where, params = filters.where()
        cte = f"""
player_games AS (
    SELECT g.id AS game_id, g.platform, g.end_time, g.time_class, g.rated, g.ply_count,
           g.initial_fen,
           g.moves_hash, g.base_seconds, g.increment_seconds, gp.color, gp.outcome,
           gp.result_code, gp.rating_after, gp.source_accuracy
    FROM core.game_players AS gp
    JOIN core.games AS g ON g.id = gp.game_id
    WHERE gp.player_id = ANY(:player_ids){where}
)"""
        return cte, {"player_ids": _ids(player_id), **params}

    # --------------------------------------------------------------- overview ---

    def overview(self, player_id: Players, filters: Filters = ALL_GAMES) -> dict[str, Any]:
        """Win / draw / loss: overall, by time class and by colour, in one pass."""
        where, params = filters.where()
        rows = self._session.execute(
            text(f"""
SELECT g.time_class, gp.color,
       GROUPING(g.time_class) AS all_time_classes, GROUPING(gp.color) AS all_colors,
       {_RECORD_COLUMNS}
FROM core.game_players AS gp
JOIN core.games AS g ON g.id = gp.game_id
WHERE gp.player_id = ANY(:player_ids){where}
GROUP BY GROUPING SETS ((), (g.time_class), (gp.color))
"""),
            {"player_ids": _ids(player_id), **params},
        ).all()
        result: dict[str, Any] = {"by_time_class": {}, "by_color": {}}
        for row in rows:
            if row.all_time_classes and row.all_colors:
                result["total"] = _record(row)
            elif not row.all_time_classes:
                result["by_time_class"][row.time_class] = _record(row)
            else:
                result["by_color"][row.color] = _record(row)
        return result

    # --------------------------------------------------------- rating history ---

    def rating_history(
        self, player_id: Players, filters: Filters = ALL_GAMES
    ) -> list[dict[str, Any]]:
        """The rating after the player's last rated game of each day, per platform and time
        class (ratings of different platforms are different scales: never mixed)."""
        cte, params = self._player_games(player_id, filters)
        rows = self._session.execute(
            text(f"""
WITH {cte},
daily AS (
    SELECT DISTINCT ON (platform, time_class, (end_time AT TIME ZONE 'UTC')::date)
           platform, time_class, (end_time AT TIME ZONE 'UTC')::date AS day, rating_after,
           count(*) OVER (PARTITION BY platform, time_class,
                          (end_time AT TIME ZONE 'UTC')::date) AS games
    FROM player_games
    WHERE rated AND rating_after IS NOT NULL
    ORDER BY platform, time_class, (end_time AT TIME ZONE 'UTC')::date, end_time DESC
)
SELECT platform, time_class, day, rating_after AS rating, games
FROM daily ORDER BY platform, time_class, day
"""),
            params,
        ).mappings()
        return [dict(row) for row in rows]

    # --------------------------------------------------------------- openings ---

    def openings(
        self,
        player_id: Players,
        filters: Filters = ALL_GAMES,
        *,
        group_by: OpeningGrouping = "family",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """The most played openings per colour, with the player's results in them."""
        where, params = filters.where()
        opening = (
            "coalesce(substring(g.source_opening_name FROM :named_family_pattern), "
            "substring(g.source_opening_name FROM :family_pattern), "
            "g.source_opening_name, 'Unknown')"
            if group_by == "family"
            else "coalesce(g.source_opening_name, 'Unknown')"
        )
        rows = self._session.execute(
            text(f"""
SELECT {opening} AS opening, gp.color, {_RECORD_COLUMNS},
       mode() WITHIN GROUP (ORDER BY g.source_eco) AS eco
FROM core.game_players AS gp
JOIN core.games AS g ON g.id = gp.game_id
WHERE gp.player_id = ANY(:player_ids){where}
GROUP BY 1, gp.color
ORDER BY games DESC, opening, gp.color
LIMIT :limit
"""),
            {
                "player_ids": _ids(player_id),
                "family_pattern": OPENING_FAMILY_PATTERN,
                "named_family_pattern": NAMED_FAMILY_PATTERN,
                "limit": limit,
                **params,
            },  # fmt: skip
        ).all()
        return [
            {"opening": row.opening, "color": row.color, "eco": row.eco, **_record(row)}
            for row in rows
        ]

    # ------------------------------------------------------- accuracy, errors ---

    def game_quality(self, player_id: Players, filters: Filters = ALL_GAMES) -> dict[str, Any]:
        """Per analysed game: the player's accuracy and error counts. Plus coverage: how
        many of the filtered games have an analysis (ADR-004: stats must state it)."""
        cte, params = self._player_games(player_id, filters)
        rows = self._session.execute(
            text(f"""
WITH {cte},
{_CHOSEN_ANALYSES},
{_PER_GAME_QUALITY}
SELECT m.game_id, m.end_time, m.time_class, m.color, m.outcome, m.source_accuracy,
       pg.accuracy, coalesce(pg.moves, 0) AS moves,
       coalesce(pg.inaccuracies, 0) AS inaccuracies, coalesce(pg.mistakes, 0) AS mistakes,
       coalesce(pg.blunders, 0) AS blunders
FROM player_games AS m
JOIN labelled AS l ON l.game_id = m.game_id
LEFT JOIN per_game AS pg ON pg.game_id = m.game_id
ORDER BY m.end_time DESC, m.game_id DESC
"""),
            params | _ACCURACY_PARAMS,
        ).mappings()
        games = [dict(row) for row in rows]
        total = self._session.execute(
            text(f"WITH {cte} SELECT count(*) FROM player_games"), params
        ).scalar_one()
        return {"coverage": _coverage(len(games), total), "summary": _summary(games),
                "games": games}  # fmt: skip

    def games(
        self,
        player_id: Players,
        filters: Filters = ALL_GAMES,
        *,
        outcome: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """One page of the games, newest first, from the player's side: the opponent, our
        accuracy and the player's label counts when analysed. The page is cut first, so
        only its games' moves are read."""
        cte, params = self._player_games(player_id, filters)
        cte = cte.replace("player_games AS (", "filtered AS (", 1)
        chosen = "WHERE outcome = :outcome" if outcome is not None else ""
        params |= {"outcome": outcome, "limit": limit, "offset": offset}
        rows = self._session.execute(
            text(f"""
WITH {cte},
player_games AS (  -- the page: what _CHOSEN_ANALYSES and _PER_GAME_QUALITY read
    SELECT * FROM filtered {chosen}
    ORDER BY end_time DESC, game_id DESC
    LIMIT :limit OFFSET :offset
),
{_CHOSEN_ANALYSES},
{_PER_GAME_QUALITY}
SELECT m.game_id, m.platform, g.platform_game_id, g.url, m.end_time, m.time_class,
       g.time_control, m.rated, m.ply_count, g.source_eco AS eco,
       g.source_opening_name AS opening_name, m.color, m.outcome, m.result_code,
       m.rating_after, m.source_accuracy, op.username AS opponent_username,
       opp.rating_after AS opponent_rating_after,
       l.game_id IS NOT NULL AS analysed, pg.accuracy,
       pg.great, pg.inaccuracies, pg.mistakes, pg.blunders
FROM player_games AS m
JOIN core.games AS g ON g.id = m.game_id
JOIN core.game_players AS opp ON opp.game_id = m.game_id AND opp.color <> m.color
JOIN core.players AS op ON op.id = opp.player_id
LEFT JOIN labelled AS l ON l.game_id = m.game_id
LEFT JOIN per_game AS pg ON pg.game_id = m.game_id
ORDER BY m.end_time DESC, m.game_id DESC
"""),
            params | _ACCURACY_PARAMS,
        ).mappings()
        total = self._session.execute(
            text(f"WITH {cte} SELECT count(*) FROM filtered {chosen}"), params
        ).scalar_one()
        return {"games": [dict(row) for row in rows], "total": total, "limit": limit,
                "offset": offset}  # fmt: skip

    def accuracy_by_month(
        self, player_id: Players, filters: Filters = ALL_GAMES
    ) -> list[dict[str, Any]]:
        """One row per calendar month (UTC) with games: its accuracy and error rates over
        the analysed games, with the same definitions as the summary, and its coverage.
        Months with games but none analysed have no accuracy (None)."""
        cte, params = self._player_games(player_id, filters)
        totals = self._session.execute(
            text(f"""
WITH {cte}
SELECT date_trunc('month', end_time AT TIME ZONE 'UTC')::date AS month, count(*) AS games
FROM player_games GROUP BY 1 ORDER BY 1
"""),
            params,
        ).all()
        analysed: dict[date, list[dict[str, Any]]] = {}
        for game in self.game_quality(player_id, filters)["games"]:
            analysed.setdefault(_utc_month(game["end_time"]), []).append(game)
        return [
            {
                "month": row.month,
                **_coverage(len(analysed.get(row.month, [])), row.games),
                **_summary(analysed.get(row.month, [])),
            }
            for row in totals
        ]

    # ------------------------------------------------------------- move facts ---

    def _move_facts(self, player_id: Players, filters: Filters) -> tuple[str, dict[str, Any]]:
        """`WITH ... move_facts`: one row per analysed, non-forced move of the player with
        every per-move dimension: phase and position (ADR-030), clock and think_time
        (ADR-031; NULL in untimed games). The one definition behind the move statistics
        and the move list, checked against the Python reference functions in tests."""
        cte, params = self._player_games(player_id, filters)
        think = []
        for i, (name, upper) in enumerate(tm.THINK_TIME_BUCKETS):
            if upper is None:
                think.append(f"ELSE '{name}'")
            else:
                think.append(f"WHEN time_spent_ms < :think_{i} THEN '{name}'")
                params[f"think_{i}"] = upper * 1000
        sql = f"""
WITH {cte},
{_CHOSEN_ANALYSES},
player_moves AS (
    -- The player's own moves: odd plies are made by the side to move in the start position.
    SELECT m.game_id, m.end_time, m.time_class, m.color, m.initial_fen, m.base_seconds,
           mc.ply, mc.label, mc.eval_loss, gm.san, gm.uci, gm.time_spent_ms,
           greatest(0, least(100, :acc_scale * exp(-:acc_decay * mc.eval_loss) + :acc_offset))
               AS accuracy,
           -- The position before the move: its board, and the engine's view of it.
           split_part(coalesce(prev.fen_after, m.initial_fen), ' ', 1) AS board_before,
           pe.score_cp, pe.mate_in, pe.best_move_uci,
           -- The clock when the player started thinking (increment earned taken back off);
           -- only for a single countdown clock, so not in daily games.
           CASE WHEN m.time_class <> 'daily' AND m.base_seconds IS NOT NULL
                     AND gm.clock_ms IS NOT NULL AND gm.time_spent_ms IS NOT NULL
                THEN gm.clock_ms + gm.time_spent_ms - coalesce(m.increment_seconds, 0) * 1000
           END AS clock_before
    FROM labelled AS l
    JOIN player_games AS m ON m.game_id = l.game_id
    JOIN analysis.move_classifications AS mc
      ON mc.game_analysis_id = l.analysis_id AND mc.classifier_version = l.classifier_version
    JOIN core.game_moves AS gm ON gm.game_id = l.game_id AND gm.ply = mc.ply
    LEFT JOIN core.game_moves AS prev ON prev.game_id = l.game_id AND prev.ply = mc.ply - 1
    JOIN analysis.position_evaluations AS pe
      ON pe.game_analysis_id = l.analysis_id AND pe.ply = mc.ply - 1 AND pe.pv_rank = 1
    WHERE ((mc.ply % 2 = 1) = (split_part(m.initial_fen, ' ', 2) = 'w')) = (m.color = 'white')
      AND mc.label <> 'forced'
),
move_facts AS (
    SELECT *,
           CASE
               WHEN length(board_before)
                    - length(regexp_replace(board_before, '[QRBNqrbn]', '', 'g'))
                    <= :endgame_pieces THEN 'endgame'
               WHEN (ply + CASE WHEN split_part(initial_fen, ' ', 2) = 'w' THEN 1 ELSE 2 END) / 2
                    <= :opening_moves THEN 'opening'
               ELSE 'middlegame'
           END AS phase,
           CASE
               WHEN mover_win >= :winning_from THEN 'winning'
               WHEN mover_win <= :losing_up_to THEN 'losing'
               ELSE 'equal'
           END AS position,
           -- bigint: milliseconds × 100 overflows an integer for long time controls
           CASE
               WHEN clock_before IS NULL THEN NULL
               WHEN clock_before::bigint * 100 < :trouble_percent * base_seconds::bigint * 1000
                   THEN 'time_trouble'
               ELSE 'enough_time'
           END AS clock,
           CASE WHEN clock_before IS NULL THEN NULL {" ".join(think)} END AS think_time
    FROM (
        SELECT *,
               CASE WHEN color = 'white' THEN white_win ELSE 100 - white_win END AS mover_win
        FROM (
            SELECT *,
                   CASE
                       WHEN mate_in > 0 THEN 100.0
                       WHEN mate_in < 0 THEN 0.0
                       -- mate_in 0 can't precede a move (the game would be over)
                       ELSE 50 + 50 * (2 / (1 + exp(-:slope
                                 * greatest(-:cp_clamp, least(:cp_clamp, score_cp)))) - 1)
                   END AS white_win
            FROM player_moves
        ) AS w
    ) AS m
)"""
        return sql, params | _ACCURACY_PARAMS | {
            "endgame_pieces": weak.ENDGAME_MAX_PIECES,
            "opening_moves": weak.OPENING_MOVES,
            "winning_from": weak.WINNING_FROM,
            "losing_up_to": weak.LOSING_UP_TO,
            "slope": WIN_CURVE_SLOPE,
            "cp_clamp": CP_CLAMP,
            "trouble_percent": tm.TIME_TROUBLE_PERCENT,
        }

    # -------------------------------------------------------------- move list ---

    def moves(
        self,
        player_id: Players,
        filters: Filters = ALL_GAMES,
        *,
        dimension: str,
        bucket: str,
        label: str,
        limit: int = 50,
    ) -> dict[str, Any]:
        """The player's moves in one chart segment, e.g. think_time 30s_plus × blunder
        (Phase 15: from a statistic to the positions behind it), newest first. Uses the
        same move_facts as the statistics, so the list always matches the chart's count."""
        if bucket not in MOVE_DIMENSIONS.get(dimension, ()):
            raise ValueError(f"unknown {dimension!r} bucket: {bucket!r}")
        if label not in MOVE_LABELS:
            raise ValueError(f"unknown move label: {label!r}")
        facts, params = self._move_facts(player_id, filters)
        rows = self._session.execute(
            text(f"""
{facts}
SELECT f.game_id, f.end_time, f.time_class, f.color, f.ply, f.initial_fen, f.san, f.uci,
       f.label, f.eval_loss AS win_loss, f.time_spent_ms, f.clock_before AS clock_before_ms,
       f.best_move_uci, opp.username AS opponent, ogp.rating_after AS opponent_rating,
       count(*) OVER () AS total
FROM move_facts AS f
JOIN core.game_players AS ogp ON ogp.game_id = f.game_id AND ogp.color <> f.color
JOIN core.players AS opp ON opp.id = ogp.player_id
WHERE f.{dimension} = :bucket AND f.label = :label
ORDER BY f.end_time DESC, f.game_id DESC, f.ply
LIMIT :limit
"""),
            params | {"bucket": bucket, "label": label, "limit": limit},
        ).mappings()
        moves = []
        total = 0
        for row in rows:
            total = row["total"]
            move = {k: v for k, v in row.items() if k not in ("total", "initial_fen")}
            white_first = row["initial_fen"].split()[1] == "w"
            move["move_number"] = weak.move_number(row["ply"], white_first)
            moves.append(move)
        return {"total": total, "moves": moves}

    # ------------------------------------------------------------- weaknesses ---

    def weaknesses(self, player_id: Players, filters: Filters = ALL_GAMES) -> dict[str, Any]:
        """Where errors happen (ADR-030, definitions in analytics/weaknesses.py): the
        player's analysed moves by game phase and by position, and games by opponent
        strength. Moves exclude forced ones, as for accuracy."""
        facts, params = self._move_facts(player_id, filters)
        rows = self._session.execute(
            text(f"""
{facts}
SELECT GROUPING(phase) = 1 AS by_position, coalesce(phase, position) AS bucket,
       count(*) AS moves, {_LABEL_COUNTS}, {_MOVES_ACCURACY}
FROM move_facts
GROUP BY GROUPING SETS ((phase), (position))
"""),
            params,
        ).all()
        by_phase = {r.bucket: r for r in rows if not r.by_position}
        by_position = {r.bucket: r for r in rows if r.by_position}
        return {
            "by_phase": [_move_bucket("phase", p, by_phase.get(p)) for p in weak.PHASES],
            "by_position": [
                _move_bucket("position", p, by_position.get(p)) for p in weak.POSITIONS
            ],
            "by_opponent": self._by_opponent(player_id, filters),
        }

    def _by_opponent(self, player_id: Players, filters: Filters) -> list[dict[str, Any]]:
        """Results (all games) and accuracy (analysed games) per opponent-strength band,
        on estimated pre-game ratings (analytics/weaknesses.py)."""
        cte, params = self._player_games(player_id, filters)
        rows = self._session.execute(
            text(f"""
WITH previous AS (
    -- Over ALL the player's games, before any filter: the game before a filtered-in
    -- game may itself be filtered out (e.g. by date), and still gives the rating before.
    SELECT gp.game_id,
           lag(gp.rating_after) OVER (PARTITION BY g.platform, g.time_class
                                     ORDER BY g.end_time, g.id)
               AS rating_before
    FROM core.game_players AS gp
    JOIN core.games AS g ON g.id = gp.game_id
    WHERE gp.player_id = ANY(:player_ids)
),
{cte}
SELECT m.game_id, m.outcome,
       (opp.rating_after + (m.rating_after - p.rating_before)) - p.rating_before AS difference
FROM player_games AS m
JOIN previous AS p ON p.game_id = m.game_id
JOIN core.game_players AS opp ON opp.game_id = m.game_id AND opp.color <> m.color
WHERE p.rating_before IS NOT NULL AND m.rating_after IS NOT NULL
  AND opp.rating_after IS NOT NULL
"""),
            params,
        ).all()
        band_of = {row.game_id: weak.rating_band(row.difference) for row in rows}
        quality = self.game_quality(player_id, filters)["games"]
        result = []
        for band, _ in weak.RATING_BANDS:
            outcomes = [row.outcome for row in rows if band_of[row.game_id] == band]
            record = _Record(
                games=len(outcomes),
                wins=outcomes.count("win"),
                draws=outcomes.count("draw"),
                losses=outcomes.count("loss"),
            )
            analysed = [g for g in quality if band_of.get(g["game_id"]) == band]
            result.append({
                "band": band,
                **_record(record),
                "analysed_games": len(analysed),
                **_summary(analysed),
            })  # fmt: skip
        return result

    # -------------------------------------------------------- time management ---

    def time_management(self, player_id: Players, filters: Filters = ALL_GAMES) -> dict[str, Any]:
        """How the clock relates to errors (ADR-031, definitions in
        analytics/time_management.py): the player's analysed moves by clock left and by
        think time, and timed games by whether they reached time trouble. Daily games are
        left out: they have no single clock."""
        facts, params = self._move_facts(player_id, filters)
        rows = self._session.execute(
            text(f"""
{facts}
SELECT GROUPING(clock) = 0 AS by_clock, GROUPING(think_time) = 0 AS by_think_time,
       coalesce(clock, think_time) AS bucket,
       count(*) AS moves, count(DISTINCT game_id) AS games,
       {_LABEL_COUNTS}, {_MOVES_ACCURACY}
FROM move_facts
WHERE clock IS NOT NULL  -- timed games only: daily games have no single clock
GROUP BY GROUPING SETS ((clock), (think_time), ())
"""),
            params,
        ).all()
        by_clock = {r.bucket: r for r in rows if r.by_clock}
        by_think = {r.bucket: r for r in rows if r.by_think_time}
        everything = next((r for r in rows if not (r.by_clock or r.by_think_time)), None)
        games = self._time_trouble_games(player_id, filters)
        timed = sum(row["games"] for row in games)
        return {
            "coverage": _coverage(everything.games if everything else 0, timed),
            "by_clock": [_move_bucket("clock", b, by_clock.get(b)) for b in tm.CLOCK_BUCKETS],
            "by_think_time": [
                _move_bucket("think_time", name, by_think.get(name))
                for name, _ in tm.THINK_TIME_BUCKETS
            ],
            "games": games,
        }

    def _time_trouble_games(self, player_id: Players, filters: Filters) -> list[dict[str, Any]]:
        """Results of the timed games that reached time trouble, and of the others."""
        cte, params = self._player_games(player_id, filters)
        rows = self._session.execute(
            text(f"""
WITH {cte},
per_game AS (
    SELECT m.outcome,
           coalesce(bool_or(gm.clock_ms::bigint * 100
                            < :trouble_percent * m.base_seconds::bigint * 1000), false)
               OR m.result_code = ANY(:out_of_time) AS reached
    FROM player_games AS m
    -- The player's own moves; a game they never moved in still counts (e.g. lost on time).
    LEFT JOIN core.game_moves AS gm
      ON gm.game_id = m.game_id
     AND ((gm.ply % 2 = 1) = (split_part(m.initial_fen, ' ', 2) = 'w')) = (m.color = 'white')
    WHERE m.time_class <> 'daily' AND m.base_seconds IS NOT NULL
    GROUP BY m.game_id, m.outcome, m.result_code
)
SELECT reached, count(*) AS games,
       count(*) FILTER (WHERE outcome = 'win') AS wins,
       count(*) FILTER (WHERE outcome = 'draw') AS draws,
       count(*) FILTER (WHERE outcome = 'loss') AS losses
FROM per_game GROUP BY reached
"""),
            params
            | {
                "out_of_time": list(tm.OUT_OF_TIME),
                "trouble_percent": tm.TIME_TROUBLE_PERCENT,
            },  # fmt: skip
        ).all()
        by_reached = {row.reached: row for row in rows}
        empty = _Record(games=0, wins=0, draws=0, losses=0)
        return [
            {"clock": bucket, **_record(by_reached.get(bucket == "time_trouble", empty))}
            for bucket in tm.CLOCK_BUCKETS
        ]

    # -------------------------------------------------------- opening explorer ---

    def explorer(
        self,
        player_id: Players,
        filters: Filters = ALL_GAMES,
        *,
        color: str,
        moves: list[str],
    ) -> dict[str, Any]:
        """The player's games as `color` that began with `moves` (UCI, from the standard
        start), and for each move played next: how often and the player's results (ADR-037).
        By move order, not position: transpositions are separate lines. At most
        EXPLORER_DEPTH half-moves deep."""
        if color not in ("white", "black"):
            raise ValueError(f"unknown colour: {color!r}")
        if len(moves) >= EXPLORER_DEPTH:
            raise ValueError(f"the explorer goes {EXPLORER_DEPTH} half-moves deep at most")
        board = chess.Board()
        line_san = []
        for uci in moves:
            try:
                move = chess.Move.from_uci(uci)
            except ValueError as exc:
                raise ValueError(f"not a move: {uci!r}") from exc
            if move not in board.legal_moves:
                raise ValueError(
                    f"illegal move after {' '.join(moves[: len(line_san)]) or 'the start'}: {uci}"
                )
            line_san.append(board.san(move))
            board.push(move)
        cte, params = self._player_games(player_id, filters)
        prefix = " ".join(moves)
        rows = self._session.execute(
            text(f"""
WITH {cte},
lines AS (
    SELECT m.game_id, m.outcome, string_agg(gm.uci, ' ' ORDER BY gm.ply) AS line
    FROM player_games AS m
    JOIN core.game_moves AS gm ON gm.game_id = m.game_id AND gm.ply <= :depth
    WHERE m.color = :color AND m.initial_fen = :start
    GROUP BY m.game_id, m.outcome
)
SELECT outcome, split_part(line, ' ', :next) AS next_move
FROM lines
WHERE :prefix = '' OR line = :prefix OR line LIKE :prefix || ' %'
"""),
            params
            | {
                "depth": len(moves) + 1,
                "next": len(moves) + 1,
                "color": color,
                "start": chess.STARTING_FEN,
                "prefix": prefix,
            },  # fmt: skip
        ).all()
        by_move: dict[str, list[str]] = {}
        for row in rows:
            if row.next_move:  # empty: the game ended right here
                by_move.setdefault(row.next_move, []).append(row.outcome)
        total = [row.outcome for row in rows]
        next_moves = []
        for uci, outcomes in by_move.items():
            move = chess.Move.from_uci(uci)
            next_moves.append({
                "uci": uci,
                "san": board.san(move) if move in board.legal_moves else uci,
                **_record(_outcomes(outcomes)),
                "share_percent": round(Decimal(len(outcomes)) * 100 / len(rows), 1),
            })  # fmt: skip
        next_moves.sort(key=lambda m: (-m["games"], m["san"]))
        return {
            "color": color,
            "moves": [{"uci": u, "san": s} for u, s in zip(moves, line_san, strict=True)],
            "fen": board.fen(),
            "your_turn": (board.turn == chess.WHITE) == (color == "white"),
            "depth_limit": EXPLORER_DEPTH,
            **_record(_outcomes(total)),
            "next": next_moves,
        }

    # -------------------------------------------------------- opponent countries ---

    def countries(self, player_id: Players, filters: Filters = ALL_GAMES) -> dict[str, Any]:
        """Results (all games) and accuracy (analysed games) by the opponent's country
        (ADR-033), most played first. Countries come from opponents' profiles, fetched in
        the background, so `coverage` says how many games have one yet."""
        cte, params = self._player_games(player_id, filters)
        rows = self._session.execute(
            text(f"""
WITH {cte}
SELECT m.game_id, m.outcome, p.country_code, p.profile_checked_at IS NOT NULL AS checked
FROM player_games AS m
JOIN core.game_players AS opp ON opp.game_id = m.game_id AND opp.color <> m.color
JOIN core.players AS p ON p.id = opp.player_id
"""),
            params,
        ).all()
        country_of = {row.game_id: row.country_code for row in rows if row.country_code}
        quality = self.game_quality(player_id, filters)["games"]
        by_country: dict[str, list[str]] = {}
        for row in rows:
            if row.country_code:
                by_country.setdefault(row.country_code, []).append(row.outcome)
        result = []
        for code, outcomes in by_country.items():
            analysed = [g for g in quality if country_of.get(g["game_id"]) == code]
            record = _Record(
                games=len(outcomes),
                wins=outcomes.count("win"),
                draws=outcomes.count("draw"),
                losses=outcomes.count("loss"),
            )
            result.append({
                "country_code": code,
                "country": country_name(code),
                **_record(record),
                "analysed_games": len(analysed),
                **_summary(analysed),
            })  # fmt: skip
        result.sort(key=lambda r: (-r["games"], r["country"]))
        return {
            "coverage": {
                "games": len(rows),
                "with_country": len(country_of),
                "not_checked_yet": sum(1 for row in rows if not row.checked),
            },
            "countries": result,
        }


EXPLORER_DEPTH = 30  # half-moves: the opening, and a little more


def _outcomes(outcomes: list[str]) -> "_Record":
    return _Record(games=len(outcomes), wins=outcomes.count("win"),
                   draws=outcomes.count("draw"), losses=outcomes.count("loss"))  # fmt: skip


@dataclass(frozen=True, slots=True)
class _Record:
    games: int
    wins: int
    draws: int
    losses: int


# Every non-forced label, best to worst: a bucket's rates add up to 100 (before rounding).
# (API name, stored label)
MOVE_KINDS = (
    ("great", "great"),  # classifier v2 with MultiPV 2 only (ADR-034)
    ("best", "best"),
    ("excellent", "excellent"),
    ("good", "good"),
    ("inaccuracies", "inaccuracy"),
    ("mistakes", "mistake"),
    ("blunders", "blunder"),
)

# The move list's segments: per dimension of move_facts, its buckets (in chart order).
MOVE_DIMENSIONS: dict[str, tuple[str, ...]] = {
    "phase": weak.PHASES,
    "position": weak.POSITIONS,
    "clock": tm.CLOCK_BUCKETS,
    "think_time": tuple(name for name, _ in tm.THINK_TIME_BUCKETS),
}
MOVE_LABELS = tuple(label for _, label in MOVE_KINDS)


def _move_bucket(key: str, name: str, row: Any) -> dict[str, Any]:
    """Each label's share per 100 of the player's moves in this bucket (buckets differ in
    size), the errors and the good moves alike."""
    moves = row.moves if row is not None else 0

    def per_100(count: int) -> Decimal | None:
        return round(Decimal(count) * 100 / moves, 1) if moves else None

    return {
        key: name,
        "moves": moves,
        "accuracy": row.accuracy if row is not None else None,
        **{f"{kind}_per_100": per_100(getattr(row, kind)) if moves else None
           for kind, _ in MOVE_KINDS},
    }  # fmt: skip


def _utc_month(moment: datetime) -> date:
    utc = moment.astimezone(UTC)
    return date(utc.year, utc.month, 1)


def _coverage(analysed: int, total: int) -> dict[str, Any]:
    return {
        "analysed_games": analysed,
        "total_games": total,
        "percent": round(Decimal(analysed) * 100 / total, 1) if total else None,
    }


def _summary(games: list[dict[str, Any]]) -> dict[str, Any]:
    """Averages over analysed games: each game counts once, however long it was."""
    accuracies = [g["accuracy"] for g in games if g["accuracy"] is not None]
    n = len(games)

    def per_game(key: str) -> Decimal | None:
        return round(Decimal(sum(g[key] for g in games)) / n, 2) if n else None

    return {
        "accuracy": round(sum(accuracies) / len(accuracies), 1) if accuracies else None,
        "inaccuracies_per_game": per_game("inaccuracies"),
        "mistakes_per_game": per_game("mistakes"),
        "blunders_per_game": per_game("blunders"),
    }
