"""MultiPV 2 (ADR-034): the second-best line is stored and reloaded, Great moves come from
it, and "Analyse all" progress counts against the current engine settings."""

import chess
import pytest
from sqlalchemy import select

from chess_analytics.classification import moves as classifier
from chess_analytics.engine.base import EngineError, EngineSettings
from chess_analytics.services.analyse import Outcome, analyse_game, analysis_progress
from chess_analytics.storage.models.analysis import AnalysisConfig, MoveClassification
from chess_analytics.storage.models.analysis import PositionEvaluation as Evaluation
from chess_analytics.storage.repositories.analysis import AnalysisRepository
from chess_analytics.storage.repositories.queries import GameQueries
from chess_analytics.worker.handlers import EngineHolder, register_engine_config
from tests.fakes import FakeEngine

from .factories import parsed_moves, store_game

pytestmark = pytest.mark.integration

TWO_LINES = EngineSettings(nodes_per_position=2000, multipv=2)


def engines_choices(plies: int):
    """A game of the fake engine's own first choices: every move is its "best"."""
    board, moves = chess.Board(), []
    for _ in range(plies):
        move = next(iter(board.legal_moves))
        moves.append((board.san(move), move.uci()))
        board.push(move)
    return parsed_moves(*moves)


def test_second_lines_are_stored_reloaded_and_relabelled(session_factory, monkeypatch) -> None:
    fools_mate = store_game(session_factory)  # 4 plies, 5 positions, the last one terminal
    played_best = store_game(session_factory, moves=engines_choices(4))
    engine = FakeEngine(settings=TWO_LINES)

    first = analyse_game(fools_mate, engine=engine, session_factory=session_factory)

    with session_factory() as session:
        ranks = session.execute(
            select(Evaluation.ply, Evaluation.pv_rank)
            .where(Evaluation.game_analysis_id == first.analysis_id)
            .order_by(Evaluation.ply, Evaluation.pv_rank)
        ).all()
        loaded = AnalysisRepository(session).load_evaluations(first.analysis_id)
    # Plies 0–3 have two lines; ply 4 (checkmate) has no search at all, so one row.
    assert ranks == [(p, r) for p in range(4) for r in (1, 2)] + [(4, 1)]
    assert [e.second is not None for e in loaded] == [True, True, True, True, False]
    assert loaded[0].second.best_move_uci != loaded[0].best_move_uci

    # Equal material everywhere: no move is Great. A new classifier version that calls
    # every best move Great re-labels from the stored lines, without the engine.
    best = analyse_game(played_best, engine=FakeEngine(settings=TWO_LINES),
                        session_factory=session_factory)  # fmt: skip
    assert labels(session_factory, best.analysis_id) == ["best"] * 4
    monkeypatch.setattr(classifier, "CLASSIFIER_VERSION", classifier.CLASSIFIER_VERSION + 1)
    monkeypatch.setattr(classifier, "GREAT_GAP", classifier.Decimal(0))
    engine = FakeEngine(settings=TWO_LINES)
    again = analyse_game(played_best, engine=engine, session_factory=session_factory)
    assert (again.outcome, engine.analysed) == (Outcome.RECLASSIFIED, [])
    assert labels(session_factory, best.analysis_id) == ["great"] * 4


def labels(session_factory, analysis_id: int) -> list[str]:
    with session_factory() as session:
        return list(session.scalars(
            select(MoveClassification.label)
            .where(MoveClassification.game_analysis_id == analysis_id,
                   MoveClassification.classifier_version == classifier.CLASSIFIER_VERSION)
            .order_by(MoveClassification.ply)
        ))  # fmt: skip


def test_progress_counts_games_analysed_with_the_current_settings(session_factory) -> None:
    games = [store_game(session_factory) for _ in range(2)]
    old = FakeEngine()  # one line: the settings before ADR-034
    for game_id in games:
        analyse_game(game_id, engine=old, session_factory=session_factory)

    def progress():
        with session_factory() as session:
            me = GameQueries(session).find_player(platform="chesscom", username="WhitePlayer")
            return analysis_progress(session, player_id=me.id, platform="chesscom",
                                     username="WhitePlayer")  # fmt: skip

    assert (progress().total_games, progress().analysed_games) == (2, 2)
    # A worker with the new settings starts: its config is newest, nothing analysed with it.
    new = FakeEngine(settings=TWO_LINES)
    register_engine_config(EngineHolder(lambda: new), session_factory)
    assert progress().analysed_games == 0
    analyse_game(games[0], engine=new, session_factory=session_factory)
    assert progress().analysed_games == 1


def test_registering_survives_an_engine_that_cannot_start(session_factory) -> None:
    def broken():
        raise EngineError("cannot start engine 'stockfish': not found")

    register_engine_config(EngineHolder(broken), session_factory)
    with session_factory() as session:
        assert session.scalars(select(AnalysisConfig)).all() == []
    register_engine_config(EngineHolder(lambda: FakeEngine(settings=TWO_LINES)), session_factory)
    with session_factory() as session:
        (config,) = session.scalars(select(AnalysisConfig)).all()
    assert (config.multipv, config.nodes_per_position) == (2, 2000)
