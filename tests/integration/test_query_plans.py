"""Query plans of the analytics queries: no step may be repeated once per game.

Found on real data (2026-12-01): Postgres estimated 1 analysed game instead of 2,447 and
re-read every move of every game once per game: 194 million row checks, 6 s, growing with
the square of the number of analysed games. Results stay correct either way, so only the
plan shows it: an intermediate result (CTE) must be read once, not in a loop.
"""

import json
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from chess_analytics.analytics.queries import PlayerAnalytics
from chess_analytics.engine.base import Score
from chess_analytics.storage.repositories.queries import GameQueries

from .factories import store_analysis, store_game

pytestmark = pytest.mark.integration

GAMES = 40
LABELS = [("best", "0"), ("good", "2"), ("blunder", "40"), ("inaccuracy", "12")]


def statements(session: Session, run) -> list[tuple[str, dict[str, Any]]]:
    """The SQL statements (with parameters) that `run(analytics)` executes."""
    captured = []
    execute = session.execute

    def spy(statement, params=None, *args, **kwargs):
        captured.append((str(statement), params or {}))
        return execute(statement, params, *args, **kwargs)

    session.execute = spy  # type: ignore[method-assign]
    try:
        run(PlayerAnalytics(session))
    finally:
        session.execute = execute  # type: ignore[method-assign]
    return captured


def repeated_cte_scans(plan: dict) -> list[str]:
    found = []
    if plan["Node Type"] == "CTE Scan" and plan["Actual Loops"] > 1:
        found.append(f"{plan['CTE Name']} read {plan['Actual Loops']} times")
    for child in plan.get("Plans", []):
        found += repeated_cte_scans(child)
    return found


@pytest.mark.parametrize(
    "view",
    [
        lambda a, p: a.game_quality(p),
        lambda a, p: a.weaknesses(p),
        lambda a, p: a.time_management(p),
        lambda a, p: a.moves(p, dimension="think_time", bucket="under_2s", label="blunder"),
    ],
    ids=["accuracy", "weaknesses", "time", "move list"],
)
def test_no_intermediate_result_is_read_once_per_game(session_factory, view) -> None:
    for _ in range(GAMES):
        game_id = store_game(session_factory)
        store_analysis(session_factory, game_id, [Score(cp=0)] * 5, LABELS)
    with session_factory() as session:
        session.execute(text("ANALYZE"))  # real statistics, as on a database in use
        player_id = GameQueries(session).find_player(platform="chesscom", username="WhitePlayer").id
        problems = []
        for sql, params in statements(session, lambda a: view(a, player_id)):
            plan = session.execute(text(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}"), params)
            problems += repeated_cte_scans(json.loads(json.dumps(plan.scalar_one()))[0]["Plan"])
    assert problems == []
