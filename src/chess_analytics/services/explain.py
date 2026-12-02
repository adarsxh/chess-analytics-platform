"""Explain one move of a game (Phase 16, ADR-036): load what `analytics.explain` needs."""

from dataclasses import asdict
from typing import Any

import chess
from sqlalchemy.orm import Session

from chess_analytics.analytics.explain import Line, MoveContext, explain
from chess_analytics.engine.base import EngineResult
from chess_analytics.storage.repositories.analysis import AnalysisRepository
from chess_analytics.storage.repositories.queries import GameQueries


class NothingToExplainError(Exception):
    """No such game or move, or the game has no usable analysis."""


def explain_move(session: Session, game_id: int, ply: int) -> dict[str, Any]:
    """The explanation of move `ply` (1 = the first move) from the game's analysis."""
    queries = GameQueries(session)
    game = queries.game_detail(game_id, include_moves=True)
    if game is None or not 1 <= ply <= len(game["moves"]):
        raise NothingToExplainError(f"game {game_id} has no move {ply}")
    analysis = queries.game_analysis(game_id)
    if analysis is None or analysis["status"] != "succeeded" or not analysis["fresh"]:
        raise NothingToExplainError(f"game {game_id} has no usable analysis")
    labelled = {m["ply"]: m for m in analysis["moves"]}.get(ply)
    if labelled is None:
        raise NothingToExplainError(f"move {ply} of game {game_id} has no label")
    evaluations = AnalysisRepository(session).load_evaluations(analysis["analysis_id"])
    board = chess.Board(game["initial_fen"])
    for move in game["moves"][: ply - 1]:
        board.push_uci(move["uci"])
    before = evaluations[ply - 1]
    context = MoveContext(
        board=board,
        played=chess.Move.from_uci(game["moves"][ply - 1]["uci"]),
        label=labelled["label"],
        win_loss=float(labelled["win_loss"]),
        best=_line(before),
        second=_line(before.second),
        reply=_line(evaluations[ply]) if ply < len(evaluations) else None,
    )
    return {"game_id": game_id, "ply": ply, "label": labelled["label"],
            **asdict(explain(context))}  # fmt: skip


def _line(result: EngineResult | None) -> Line | None:
    if result is None or not result.pv_uci:
        return None
    return Line(score=result.score, moves=result.pv_uci)
