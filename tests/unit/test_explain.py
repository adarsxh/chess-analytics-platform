"""Why a move is good or bad (ADR-036): each tactic on a position where the answer is
known, and whole explanations built from engine lines."""

import chess
import pytest

from chess_analytics.analytics.explain import (
    Line,
    MoveContext,
    explain,
    gain_text,
    loss_text,
    motifs_of,
    pieces_text,
    play_out,
)
from chess_analytics.engine.base import Score


def motif(fen_or_board, uci: str, victim: str = "your"):
    board = chess.Board(fen_or_board) if isinstance(fen_or_board, str) else fen_or_board
    return motifs_of(board, chess.Move.from_uci(uci), victim=victim)


def names(found) -> list[str]:
    return [m.name for m in found]


# ----------------------------------------------------------------- motifs ---


def test_a_hanging_piece() -> None:
    # The white knight on c3 is undefended: Qxc3+ takes it.
    (found,) = motif("4k3/8/8/8/3q4/2N5/8/4K3 b - - 0 1", "d4c3")
    assert found.name == "hanging_piece"
    assert found.text == "your knight on c3 was left hanging: Qxc3+ takes it"
    assert found.targets == {chess.C3}


def test_a_defended_piece_taken_by_a_cheaper_one_still_hangs() -> None:
    # Pawn takes knight: the knight was defended, but a pawn costs less than a knight.
    found = motif("4k3/8/8/2n5/1P6/8/8/4K2R w - - 0 1", "b4c5", victim="their")
    assert "hanging_piece" in names(found)


def test_taking_back_is_a_recapture_not_a_hanging_piece() -> None:
    board = chess.Board()
    for uci in ("e2e4", "d7d5", "e4d5"):
        board.push_uci(uci)
    found = motif(board, "d8d5", victim="their")  # 2...Qxd5
    assert names(found) == ["recapture"]
    assert found[0].text == "Qxd5 recaptures the pawn on d5"


def test_a_knight_fork() -> None:
    # Nc7+ attacks the king on e8 and the rook on a8.
    found = motif("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "b5c7", victim="their")
    fork = next(m for m in found if m.name == "fork")
    assert fork.text == "Nc7+: the knight attacks their king on e8 and rook on a8 at once"
    assert chess.A8 in fork.targets


def test_a_fork_by_a_piece_that_is_simply_taken_is_no_fork() -> None:
    # Same fork, but the rook on c8 covers c7: Rxc7.
    found = motif("r1r1k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "b5c7", victim="their")
    assert "fork" not in names(found)


def test_a_skewer() -> None:
    # Ra5+ checks the king on e5; when it steps aside, the rook on h5 behind it falls.
    found = motif("8/8/8/4k2r/8/8/8/R3K3 w - - 0 1", "a1a5", victim="their")
    skewer = next(m for m in found if m.name == "skewer")
    assert skewer.text == ("Ra5+ skewers their king: when it moves, the rook on h5 behind it "
                           "falls")  # fmt: skip


def test_a_pin() -> None:
    # Bb5 pins the knight on c6 to the king on e8.
    found = motif("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "f1b5", victim="their")
    pin = next(m for m in found if m.name == "pin")
    assert pin.text == "Bb5 pins their knight on c6 to their king"


def test_a_discovered_attack_with_a_double_attack() -> None:
    # The bishop leaves the e-file with check: the rook on e1 now attacks the queen on e8.
    found = motif("4q1k1/8/8/8/4B3/8/8/4RK2 w - - 0 1", "e4d5", victim="their")
    discovered = next(m for m in found if m.name == "discovered_attack")
    assert discovered.text == ("Bd5+ uncovers the rook on e1: it now attacks their queen, while "
                               "the bishop attacks their king")  # fmt: skip
    assert chess.E8 in discovered.targets


def test_back_rank_mate_and_plain_mate() -> None:
    (back_rank,) = motif("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "a1a8", victim="their")
    assert back_rank.name == "back_rank_mate"
    assert back_rank.targets == frozenset()  # mate needs no capture to count
    (mate,) = motif("7k/8/6QK/8/8/8/8/8 w - - 0 1", "g6g7", victim="their")
    assert mate.name == "mate"


def test_a_motif_counts_only_if_the_line_captures_its_target() -> None:
    (found,) = motif("4k3/8/8/8/3q4/2N5/8/4K3 b - - 0 1", "d4c3")
    assert found.realized({chess.C3}) and not found.realized({chess.D4})


# ---------------------------------------------------------------- material ---


def test_playing_out_a_line_counts_material_for_one_side() -> None:
    board = chess.Board("4k3/8/8/8/3q4/2N5/8/4K3 b - - 0 1")
    outcome = play_out(board, ("d4c3", "e1f1", "c3c1"), chess.WHITE)
    assert (outcome.lost, outcome.won, outcome.balance) == ([chess.KNIGHT], [], -3)
    assert outcome.mated is False and outcome.lost_on == {chess.C3}
    assert loss_text(outcome) == "loses a knight" and gain_text(outcome) is None


def test_an_even_trade_is_neither_a_gain_nor_a_loss() -> None:
    board = chess.Board()
    outcome = play_out(board, ("e2e4", "d7d5", "e4d5", "d8d5"), chess.WHITE)
    assert outcome.balance == 0 and loss_text(outcome) is None and gain_text(outcome) is None


@pytest.mark.parametrize(
    ("pieces", "text"),
    [([chess.KNIGHT], "a knight"), ([chess.PAWN, chess.PAWN], "two pawns"),
     ([chess.QUEEN], "the queen"), ([chess.PAWN, chess.ROOK], "a rook and a pawn")],
)  # fmt: skip
def test_pieces_text(pieces, text) -> None:
    assert pieces_text(pieces) == text


# ----------------------------------------------------------- explanations ---


def context(fen: str, played: str, label: str, *, best=None, second=None, reply=None,
            win_loss=40.0) -> MoveContext:  # fmt: skip
    return MoveContext(board=chess.Board(fen), played=chess.Move.from_uci(played), label=label,
                       win_loss=win_loss, best=best, second=second, reply=reply)  # fmt: skip


def test_a_blunder_that_hangs_a_piece() -> None:
    # White plays Ke2, leaving the knight on c3 to the queen on d4; Nb5 would have saved it.
    c = context("4k3/8/8/8/3q4/2N5/8/4K3 w - - 0 1", "e1e2", "blunder",
                best=Line(Score(cp=-600), ("c3b5",)),
                reply=Line(Score(cp=-900), ("d4c3",)))  # fmt: skip
    e = explain(c)
    assert e.headline == "Your knight on c3 was left hanging: Qxc3 takes it."
    assert e.details[-1] == "Their best answer: 1...Qxc3"
    assert "hanging_piece" in e.motifs
    assert any(d.startswith("Your win chance:") for d in e.details)


def test_a_blunder_that_misses_a_fork() -> None:
    # White moves the king instead of Nc7+, which forks king and rook (and wins the rook).
    c = context("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "e1d2", "blunder",
                best=Line(Score(cp=700), ("b5c7", "e8d7", "c7a8")),
                reply=Line(Score(cp=0), ("a8a5",)))  # fmt: skip
    e = explain(c)
    assert e.headline == ("You missed a win: Nc7+: the knight attacks their king on e8 and rook "
                          "on a8 at once.")  # fmt: skip
    assert e.motifs == ("missed_win",)


def test_a_blunder_that_allows_back_rank_mate() -> None:
    # Black moves the king's rook off the back rank; Ra8# follows.
    c = context("r5k1/5ppp/8/8/8/8/8/R5K1 b - - 0 1", "a8b8", "blunder",
                best=Line(Score(cp=0), ("a8a1",)),
                reply=Line(Score(mate=1), ("a1a8", "b8a8")))  # fmt: skip
    e = explain(c)
    assert e.headline.startswith("Rb8 allows a forced mate")
    assert e.motifs[0] in ("back_rank_mate", "allows_mate")


def test_no_tactic_says_so_and_shows_the_answer() -> None:
    c = context(chess.STARTING_FEN, "f2f3", "mistake", win_loss=22.0,
                best=Line(Score(cp=30), ("e2e4",)),
                reply=Line(Score(cp=-150), ("e7e5", "g1h3")))  # fmt: skip
    e = explain(c)
    assert e.headline == "f3 costs 22 % win chance."
    assert "No simple tactic" in e.details[-1]
    assert "Their best answer: 1...e5 2. Nh3" in e.details
    assert "The engine's move was e4." in e.details


def test_a_great_move_and_what_the_next_best_costs() -> None:
    # Nc7+ is the only move: it wins the rook. The next best, Kd2, wins nothing.
    c = context("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "b5c7", "great", win_loss=0.0,
                best=Line(Score(cp=700), ("b5c7", "e8d7", "c7a8")),
                second=Line(Score(cp=-50), ("e1d2",)))  # fmt: skip
    e = explain(c)
    assert e.headline == ("Only move: Nc7+: the knight attacks their king on e8 and rook on a8 "
                          "at once.")  # fmt: skip
    assert e.motifs[:2] == ("only_move", "fork")
    assert e.details[-1].startswith("The next best move, Kd2, is much worse, costing")


def test_moves_that_are_neither_errors_nor_great_get_a_plain_answer() -> None:
    c = context(chess.STARTING_FEN, "e2e4", "best", win_loss=0.0)
    assert explain(c).headline == "A best move: no error to explain."
