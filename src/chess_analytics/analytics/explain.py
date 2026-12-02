"""Why a move is a blunder, a mistake or a Great move (Phase 16, ADR-036).

Explanations are built only from what the engine found, never guessed: the position
before the move, the move played, and the stored engine lines:

- `best` / `second`: the engine's best and second-best line *before* the move (MultiPV 2);
- `reply`: the engine's best line *after* the move, i.e. the opponent's best answer.

Playing a line out on a board gives the facts (material won or lost, mate). Pattern
checks on the line's first move name the tactic: hanging piece, fork, pin, skewer,
discovered attack, back-rank mate. These are checks, not understanding: when no pattern
fits, the explanation says what the line wins or loses and stops there.
"""

from dataclasses import dataclass, field

import chess

from chess_analytics.engine.base import Score

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9,
          chess.KING: 0}  # fmt: skip
NAMES = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop",
         chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}  # fmt: skip
ERRORS = ("inaccuracy", "mistake", "blunder")
SIGNIFICANT = 2  # material (pawns) a line must win or lose to be worth naming


@dataclass(frozen=True)
class Line:
    """An engine line: its score (White's view) and moves (UCI), from some position."""

    score: Score
    moves: tuple[str, ...]


@dataclass(frozen=True)
class MoveContext:
    board: chess.Board  # before the move
    played: chess.Move
    label: str
    win_loss: float  # win % the move cost the mover
    best: Line | None  # before the move: the engine's best line
    second: Line | None  # before the move: its second-best line (MultiPV 2)
    reply: Line | None  # after the move: the opponent's best line


@dataclass(frozen=True)
class Explanation:
    headline: str
    details: tuple[str, ...] = ()
    motifs: tuple[str, ...] = ()  # e.g. ("fork",): for statistics later


@dataclass
class Outcome:
    """What a line does, for `side`: material won and lost (and where), and mate."""

    won: list[chess.PieceType] = field(default_factory=list)
    lost: list[chess.PieceType] = field(default_factory=list)
    won_on: set[chess.Square] = field(default_factory=set)
    lost_on: set[chess.Square] = field(default_factory=set)
    mates: bool = False  # `side` delivers mate in the line
    mated: bool = False  # `side` is mated in the line
    final: chess.Board | None = None

    @property
    def balance(self) -> int:
        return sum(VALUES[p] for p in self.won) - sum(VALUES[p] for p in self.lost)


# ----------------------------------------------------------------- lines ---


def play_out(board: chess.Board, moves: tuple[str, ...], side: chess.Color) -> Outcome:
    """Play a line from `board`; count captures for and against `side`."""
    board = board.copy(stack=False)
    outcome = Outcome()
    for uci in moves:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            break  # a stored line always starts legal; stop if it ever doesn't
        captured = _captured(board, move)
        if captured is not None:
            if board.turn == side:
                outcome.won.append(captured)
                outcome.won_on.add(move.to_square)
            else:
                outcome.lost.append(captured)
                outcome.lost_on.add(move.to_square)
        board.push(move)
    if board.is_checkmate():
        outcome.mated = board.turn == side
        outcome.mates = not outcome.mated
    outcome.final = board
    return outcome


def _captured(board: chess.Board, move: chess.Move) -> chess.PieceType | None:
    if board.is_en_passant(move):
        return chess.PAWN
    piece = board.piece_at(move.to_square)
    return piece.piece_type if piece else None


def pieces_text(pieces: list[chess.PieceType]) -> str:
    """[KNIGHT, PAWN] → "a knight and a pawn"; [PAWN, PAWN] → "two pawns"."""
    counts: dict[int, int] = {}
    for piece in sorted(pieces, key=lambda p: -VALUES[p]):
        counts[piece] = counts.get(piece, 0) + 1
    words = {1: "a", 2: "two", 3: "three", 4: "four"}
    parts = []
    for piece, n in counts.items():
        name = NAMES[piece] + ("s" if n > 1 else "")
        article = "the" if piece == chess.QUEEN and n == 1 else words.get(n, str(n))
        parts.append(f"{article} {name}")
    return " and ".join(parts) if len(parts) <= 2 else ", ".join(parts[:-1]) + f" and {parts[-1]}"


def loss_text(outcome: Outcome) -> str | None:
    """'loses a knight' when the line costs `side` at least SIGNIFICANT, else None."""
    if outcome.balance > -SIGNIFICANT:
        return None
    given = _net(outcome.lost, outcome.won)
    return f"loses {pieces_text(given)}" if given else None


def gain_text(outcome: Outcome) -> str | None:
    """'wins a rook' when the line gains `side` at least SIGNIFICANT, else None."""
    if outcome.balance < SIGNIFICANT:
        return None
    gained = _net(outcome.won, outcome.lost)
    return f"wins {pieces_text(gained)}" if gained else None


def _net(more: list[chess.PieceType], fewer: list[chess.PieceType]) -> list[chess.PieceType]:
    """`more` minus the pieces traded for `fewer` of the same type."""
    remaining = list(more)
    for piece in fewer:
        if piece in remaining:
            remaining.remove(piece)
    return remaining


# --------------------------------------------------------------- motifs ---


@dataclass(frozen=True)
class Motif:
    name: str  # hanging_piece, recapture, fork, discovered_attack, skewer, pin, mate, ...
    text: str
    targets: frozenset[chess.Square] = frozenset()  # what it wins, if the line follows

    def realized(self, captured_on: set[chess.Square]) -> bool:
        """Mates always count; the others only if the line captures one of the targets."""
        return not self.targets or bool(self.targets & captured_on)


def motifs_of(board: chess.Board, move: chess.Move, *, victim: str) -> list[Motif]:
    """Tactics `move` (by the side to move on `board`) creates against the other side.
    `victim` words the other side: "your" or "their". Candidates only: `Motif.realized`
    says whether the engine's line actually cashes one in."""
    other = not board.turn
    san = board.san(move)
    after = board.copy(stack=False)
    after.push(move)
    found: list[Motif] = []

    if after.is_checkmate():
        king = after.king(other)
        if king is not None and chess.square_rank(king) in (0, 7) and _boxed_in(after, other):
            found.append(Motif("back_rank_mate", f"{san} is mate on the back rank: {victim} "
                               "king is boxed in by its own pieces"))  # fmt: skip
        else:
            found.append(Motif("mate", f"{san} is checkmate"))
        return found

    captured = _captured(board, move)
    where = chess.square_name(move.to_square)
    if captured not in (None, chess.KING):
        if _recaptures(board, move):
            found.append(Motif("recapture", f"{san} recaptures the {NAMES[captured]} on {where}",
                               frozenset({move.to_square})))  # fmt: skip
        elif _was_hanging(board, move.to_square, other):
            found.append(Motif("hanging_piece", f"{victim} {NAMES[captured]} on "
                               f"{where} was left hanging: {san} takes it",
                               frozenset({move.to_square})))  # fmt: skip

    piece = after.piece_at(move.to_square)
    targets = _forked(after, move.to_square, other)
    if piece is not None and len(targets) >= 2:
        names = " and ".join(f"{NAMES[t]} on {chess.square_name(sq)}" for sq, t in targets[:2])
        found.append(Motif("fork", f"{san}: the {NAMES[piece.piece_type]} attacks {victim} "
                           f"{names} at once", frozenset(sq for sq, _ in targets)))  # fmt: skip

    discovered = _discovered(board, after, move, other)
    if discovered is not None:
        slider_sq, target_sq = discovered
        slider, target = after.piece_at(slider_sq), after.piece_at(target_sq)
        check = " with check" if target.piece_type == chess.KING else ""
        text = (f"{san} uncovers the {NAMES[slider.piece_type]} on "
                f"{chess.square_name(slider_sq)}: it now attacks {victim} "
                f"{NAMES[target.piece_type]}{check}")  # fmt: skip
        direct = [(sq, t) for sq, t in _attacked_valuables(after, move.to_square, other)
                  if sq != target_sq]  # fmt: skip
        if direct:  # a double attack: both can't be saved
            text += f", while the {NAMES[piece.piece_type]} attacks {victim} {NAMES[direct[0][1]]}"
        squares = {target_sq} | {sq for sq, _ in direct}
        found.append(Motif("discovered_attack", text, frozenset(squares)))

    skewer = _skewer(after, move.to_square, other)
    if skewer is not None:
        front, back = skewer
        front_name = NAMES[after.piece_at(front).piece_type]
        back_name = NAMES[after.piece_at(back).piece_type]
        found.append(Motif("skewer", f"{san} skewers {victim} {front_name}: when it moves, the "
                           f"{back_name} on {chess.square_name(back)} behind it falls",
                           frozenset({front, back})))  # fmt: skip

    pinned = _pinned_by(after, move.to_square, other)
    if pinned is not None:
        pinned_sq, behind = pinned
        pinned_name = NAMES[after.piece_at(pinned_sq).piece_type]
        found.append(Motif("pin", f"{san} pins {victim} {pinned_name} on "
                           f"{chess.square_name(pinned_sq)} to {victim} {behind}",
                           frozenset({pinned_sq})))  # fmt: skip
    return found


def _recaptures(board: chess.Board, move: chess.Move) -> bool:
    """The move takes back on the square where the opponent just captured: an exchange,
    not a free piece."""
    if not board.move_stack:
        return False
    last = board.peek()
    if last.to_square != move.to_square:
        return False
    before = board.copy()
    before.pop()
    return _captured(before, last) is not None


def _attacked_valuables(board: chess.Board, square: chess.Square, victim: chess.Color):
    """`victim` pieces worth more than the attacker on `square` (or the king) it attacks."""
    attacker = board.piece_at(square)
    if attacker is None:
        return []
    found = []
    for sq in board.attacks(square):
        target = board.piece_at(sq)
        if (
            target is not None
            and target.color == victim
            and (
                target.piece_type == chess.KING
                or VALUES[target.piece_type] > VALUES[attacker.piece_type]
            )
        ):
            found.append((sq, target.piece_type))
    return sorted(found, key=lambda t: (t[1] != chess.KING, -VALUES[t[1]]))


def _boxed_in(board: chess.Board, color: chess.Color) -> bool:
    """The mated king's escape squares toward the board's middle are its own pieces."""
    king = board.king(color)
    forward = 1 if color == chess.WHITE else -1
    rank = chess.square_rank(king) + forward
    if not 0 <= rank <= 7:
        return False
    file = chess.square_file(king)
    blockers = [board.piece_at(chess.square(f, rank)) for f in (file - 1, file, file + 1)
                if 0 <= f <= 7]  # fmt: skip
    return any(p is not None and p.color == color for p in blockers)


def _was_hanging(board: chess.Board, square: chess.Square, owner: chess.Color) -> bool:
    """Before the capture: the piece on `square` was undefended, or attacked by something
    worth less than it."""
    piece = board.piece_at(square)
    if piece is None:
        return False
    defenders = board.attackers(owner, square)
    attackers = board.attackers(not owner, square)
    if not attackers:
        return False
    cheapest = min(VALUES[board.piece_at(s).piece_type] for s in attackers)
    return not defenders or cheapest < VALUES[piece.piece_type]


def _forked(board: chess.Board, square: chess.Square, victim: chess.Color):
    """Pieces of `victim` the piece on `square` attacks that it can win: the king, or
    pieces worth more than it, or undefended ones (at least a knight)."""
    attacker = board.piece_at(square)
    if (
        attacker is None
        or board.is_attacked_by(victim, square)
        and not _defended(board, square, attacker.color)
    ):
        return []  # it can simply be taken
    targets = []
    for sq in board.attacks(square):
        target = board.piece_at(sq)
        if target is None or target.color != victim:
            continue
        valuable = (
            target.piece_type == chess.KING
            or VALUES[target.piece_type] > VALUES[attacker.piece_type]
            or (VALUES[target.piece_type] >= 3 and not _defended(board, sq, victim))
        )
        if valuable:
            targets.append((sq, target.piece_type))
    targets.sort(key=lambda t: (t[1] != chess.KING, -VALUES[t[1]]))
    return targets


def _defended(board: chess.Board, square: chess.Square, owner: chess.Color) -> bool:
    return bool(board.attackers(owner, square))


def _discovered(board, after, move, victim):
    """A slider of the mover, not the moved piece, that now attacks the king or queen (or
    an undefended rook) of `victim`, which it didn't before the move."""
    mover = board.turn
    for target_type in (chess.KING, chess.QUEEN, chess.ROOK):
        for target_sq in after.pieces(target_type, victim):
            for slider_sq in after.attackers(mover, target_sq):
                if slider_sq == move.to_square:
                    continue
                if after.piece_at(slider_sq).piece_type not in (chess.BISHOP, chess.ROOK,
                                                                chess.QUEEN):  # fmt: skip
                    continue
                if slider_sq in board.attackers(mover, target_sq):
                    continue  # it attacked it already
                if target_type == chess.ROOK and _defended(after, target_sq, victim):
                    continue
                return slider_sq, target_sq
    return None


def _ray_behind(board: chess.Board, origin: chess.Square, through: chess.Square):
    """The first piece behind `through` on the line from `origin`, or None."""
    df = (chess.square_file(through) > chess.square_file(origin)) - (
        chess.square_file(through) < chess.square_file(origin)
    )
    dr = (chess.square_rank(through) > chess.square_rank(origin)) - (
        chess.square_rank(through) < chess.square_rank(origin)
    )
    f, r = chess.square_file(through) + df, chess.square_rank(through) + dr
    while 0 <= f <= 7 and 0 <= r <= 7:
        sq = chess.square(f, r)
        if board.piece_at(sq) is not None:
            return sq
        f, r = f + df, r + dr
    return None


def _skewer(after: chess.Board, square: chess.Square, victim: chess.Color):
    """The slider on `square` attacks a valuable `victim` piece with a lesser `victim`
    piece behind it on the same line, which falls once the front piece moves away."""
    slider = after.piece_at(square)
    if slider is None or slider.piece_type not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
        return None
    for front in after.attacks(square):
        piece = after.piece_at(front)
        if piece is None or piece.color != victim:
            continue
        if piece.piece_type not in (chess.KING, chess.QUEEN):
            continue
        back = _ray_behind(after, square, front)
        if back is None:
            continue
        behind = after.piece_at(back)
        if (
            behind.color == victim
            and VALUES[behind.piece_type] >= 3
            and (
                piece.piece_type == chess.KING
                or VALUES[behind.piece_type] < VALUES[piece.piece_type]
            )
        ):
            return front, back
    return None


def _pinned_by(after: chess.Board, square: chess.Square, victim: chess.Color):
    """A `victim` piece the slider on `square` pins: to the king (it can't move), or to the
    queen (moving it loses her)."""
    slider = after.piece_at(square)
    if slider is None or slider.piece_type not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
        return None
    for front in after.attacks(square):
        piece = after.piece_at(front)
        if piece is None or piece.color != victim or piece.piece_type in (chess.KING, chess.PAWN):
            continue
        back = _ray_behind(after, square, front)
        if back is None:
            continue
        behind = after.piece_at(back)
        if behind.color != victim:
            continue
        if behind.piece_type == chess.KING:
            return front, "king"
        if behind.piece_type == chess.QUEEN and piece.piece_type != chess.QUEEN:
            return front, "queen"
    return None


# ----------------------------------------------------------- explanation ---


def explain(context: MoveContext) -> Explanation:
    if context.label == "great":
        return _explain_great(context)
    if context.label in ERRORS:
        return _explain_error(context)
    return Explanation(headline=f"A {context.label} move: no error to explain.")


def _explain_error(c: MoveContext) -> Explanation:
    """What the opponent's best answer does to you, and what you missed."""
    board, mover = c.board, c.board.turn
    san = board.san(c.played)
    after = board.copy()
    after.push(c.played)
    headline: str | None = None
    details: list[str] = []
    motifs: list[str] = []

    swing = _win_swing(c, mover)
    if swing is not None:
        details.append(f"Your win chance: {swing[0]:.0f} % before, {swing[1]:.0f} % after.")

    # 1. The punishment: the opponent's best answer and its line.
    reply_move = _first_move(after, c.reply)
    if reply_move is not None:
        reply_san = after.san(reply_move)
        # From before your move, so a capture you made counts against what you lose.
        outcome = play_out(board, (c.played.uci(), *c.reply.moves), mover)
        real = [m for m in motifs_of(after, reply_move, victim="your")
                if m.name != "recapture" and m.realized(outcome.lost_on)]  # fmt: skip
        mate_in = _mate_for(c.reply.score, not mover)
        loss = loss_text(outcome)
        if mate_in is not None:
            back_rank = outcome.final is not None and _is_back_rank_mate(outcome.final)
            motifs.append("back_rank_mate" if back_rank else "allows_mate")
            where = " on the back rank" if back_rank else ""
            headline = f"{san} allows a forced mate{where}: {reply_san} mates in {mate_in}."
        elif real:
            motifs += [m.name for m in real]
            headline = _capital(real[0].text) + "."
            details += [_capital(m.text) + "." for m in real[1:]]
            if loss:
                lose = loss.replace("loses", "lose")
                details.append(f"With best play from {reply_san}, you {lose}.")
        elif loss:
            motifs.append("material_loss")
            headline = f"{san} {loss}: the answer is {reply_san}."

    # 2. What you missed: the engine's move, if it did something yours didn't.
    best_move = _first_move(board, c.best)
    if best_move is not None and best_move != c.played:
        best_san = board.san(best_move)
        outcome = play_out(board, c.best.moves, mover)
        played_on = {c.played.to_square} if board.is_capture(c.played) else set()
        real = [m for m in motifs_of(board, best_move, victim="their")
                if m.name != "recapture" and m.realized(outcome.won_on)
                and not (m.targets and m.targets <= played_on)]  # fmt: skip
        mate_in = _mate_for(c.best.score, mover)
        gain = gain_text(outcome)
        if mate_in is not None:
            missed = f"{best_san} mates in {mate_in}"
        elif real:
            missed = real[0].text
        elif gain and not (best_move.to_square in played_on and board.is_capture(best_move)):
            missed = f"{best_san} {gain}"
        else:
            missed = None
        if missed is not None:
            motifs.append("missed_win")
            if headline is None:
                headline = f"You missed a win: {missed}."
            else:
                details.append(f"Instead: {missed}.")
        else:
            details.append(f"The engine's move was {best_san}.")

    if c.reply is not None and c.reply.moves:
        line = _line_san(after, c.reply.moves[:6])
        if line:
            details.append(f"Their best answer: {line}")
    if headline is None:
        headline = f"{san} costs {c.win_loss:.0f} % win chance."
        details.append("No simple tactic: the cost is positional, or deeper than the "
                       "engine's line shows.")  # fmt: skip
    return Explanation(headline=headline, details=tuple(details), motifs=tuple(motifs))


def _explain_great(c: MoveContext) -> Explanation:
    """What the only move achieves, and what the next best move would have cost."""
    board, mover = c.board, c.board.turn
    san = board.san(c.played)
    outcome = play_out(board, c.best.moves, mover) if c.best else Outcome()
    candidates = motifs_of(board, c.played, victim="their")
    real = [m for m in candidates if m.realized(outcome.won_on)]
    mate_in = _mate_for(c.best.score, mover) if c.best else None
    gain = gain_text(outcome)
    if mate_in is not None:
        headline = f"Only move: {san} forces mate in {mate_in}."
    elif real and real[0].name != "recapture":
        headline = f"Only move: {real[0].text}."
    elif real:
        headline = f"Only move: {real[0].text}; anything else stays material down."
    elif gain:
        headline = f"Only move: {san} {gain}."
    else:
        headline = f"Only move: {san} holds the position."
    details = [_capital(m.text) + "." for m in real[1:] if m.name != "recapture"]
    second_move = _first_move(board, c.second)
    if second_move is not None:
        second_san = board.san(second_move)
        lost = loss_text(play_out(board, c.second.moves, mover))
        gap = _win_gap(c.best.score if c.best else None, c.second.score, mover)
        cost = f", costing {gap:.0f} % win chance" if gap is not None else ""
        what = f": it {lost}" if lost else ""
        details.append(f"The next best move, {second_san}, is much worse{cost}{what}.")
    motifs = ("only_move", *(m.name for m in real))
    return Explanation(headline=headline, details=tuple(details), motifs=motifs)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _line_san(board: chess.Board, moves: tuple[str, ...]) -> str | None:
    """A line in SAN with move numbers ("23. Qxe4+ Kg8 24. Qd5+"), legal moves only."""
    board = board.copy()
    legal = []
    for uci in moves:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            break
        legal.append(move)
        board.push(move)
    for _ in legal:
        board.pop()
    return board.variation_san(legal) if legal else None


def _first_move(board: chess.Board, line: Line | None) -> chess.Move | None:
    if line is None or not line.moves:
        return None
    move = chess.Move.from_uci(line.moves[0])
    return move if move in board.legal_moves else None


def _is_back_rank_mate(board: chess.Board) -> bool:
    if not board.is_checkmate():
        return False
    king = board.king(board.turn)
    return chess.square_rank(king) in (0, 7) and _boxed_in(board, board.turn)


def _win_swing(c: MoveContext, mover: chess.Color) -> tuple[float, float] | None:
    """The mover's win chance before the move (best play) and after it."""
    from chess_analytics.classification.moves import white_win_percent

    if c.best is None or c.reply is None:
        return None
    white = mover == chess.WHITE
    before = white_win_percent(c.best.score, white_to_move=white)
    after = white_win_percent(c.reply.score, white_to_move=not white)
    return (before, after) if white else (100 - before, 100 - after)


def _mate_for(score: Score, side: chess.Color) -> int | None:
    """Moves to mate if `side` mates in this White's-view score, else None."""
    if score.mate is None or score.mate == 0:
        return None
    white_mates = score.mate > 0
    return abs(score.mate) if white_mates == (side == chess.WHITE) else None


def _win_gap(best: Score | None, second: Score, mover: chess.Color) -> float | None:
    from chess_analytics.classification.moves import white_win_percent

    if best is None:
        return None
    white_to_move = mover == chess.WHITE
    b = white_win_percent(best, white_to_move=white_to_move)
    s = white_win_percent(second, white_to_move=white_to_move)
    return (b - s) if white_to_move else (s - b)
