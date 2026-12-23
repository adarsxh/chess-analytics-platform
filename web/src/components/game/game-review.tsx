"use client";

import { Chess } from "chess.js";
import { ChevronFirst, ChevronLast, ChevronLeft, ChevronRight, Cpu, FlipVertical2, SkipBack, SkipForward, Undo2, Volume2, VolumeX } from "lucide-react";
import { type CSSProperties, type ReactNode, useEffect, useEffectEvent, useRef, useState } from "react";

import { type Badge, badgeRenderer, ChessBoard, LAST_MOVE, SELECTED, targetStyle } from "@/components/chess-board";
import { EvalBar } from "@/components/game/eval-bar";
import { EvalGraph } from "@/components/game/eval-graph";
import { ExplainMove } from "@/components/moves/explain-move";
import { Button } from "@/components/ui/button";
import { percent } from "@/lib/format";
import { clock, LABEL_BY_ID, type MoveLabel, seconds } from "@/lib/moves";
import { squares } from "@/lib/openings";
import { clocksAt, GLYPH, jump, lineSan, notablePlies, numbered, type Step } from "@/lib/review";
import { playSound, setMuted, useMuted } from "@/lib/sound";
import type { Color } from "@/lib/study";
import { type Label, labelFor, moverLoss, soundOf, SYMBOL } from "@/lib/uci";
import { ENGINE_DEPTH, useEngine } from "@/lib/use-engine";
import { cn } from "@/lib/utils";

const ENGINE_ARROW = "rgba(91, 157, 255, 0.9)";
const TRIED = { backgroundColor: "rgba(240, 138, 60, 0.35)" };

export type Player = { name: string; rating: number | null };

type Tried = { san: string; uci: string; fen: string };

/**
 * One game, move by move: the board, your win chance through the game, every move (your
 * Great moves and errors marked), the engine's line, and "Show why" on your notable moves.
 * Stepping happens in the browser (← → Home End); the URL keeps ?ply=N so a link opens
 * the same move. Moving a piece tries your own idea from there, until you go back: the
 * in-browser engine evaluates it live (ADR-050), as it does a game that isn't analysed.
 * Beside the board, a bar shows your win chance and what the last move changed.
 */
export function GameReview({
  gameId,
  steps,
  me,
  players,
  initialPly,
  startClockMs,
  analysed,
}: {
  gameId: number;
  steps: Step[];
  me: Color;
  players: Record<Color, Player>;
  initialPly: number;
  startClockMs: number | null;
  analysed: boolean;
}) {
  const last = steps.length - 1;
  const [ply, setPlyState] = useState(initialPly);
  const [tried, setTried] = useState<Tried[]>([]); // your own moves from `ply`
  const [selected, setSelected] = useState<string | null>(null);
  const [orientation, setOrientation] = useState<Color>(me);
  const [showEngine, setShowEngine] = useState(true);
  const notable = notablePlies(steps);

  const muted = useMuted();

  const step = steps[ply];
  const fen = tried.at(-1)?.fen ?? step.fen;
  const trying = tried.length > 0;
  const turn = fen.split(" ")[1] === "b" ? "b" : "w";
  // The stored analysis where there is one; the browser's engine for your own moves and
  // for games that aren't analysed.
  const live = trying || step.win === null;
  const engine = useEngine(live ? fen : null, me);
  const winAt = (index: number, at: string) => (index >= 0 && steps[index].win !== null ? steps[index].win : (engine.known(at)?.win ?? null));

  const setPly = (next: number) => {
    const clamped = Math.max(0, Math.min(last, next));
    if (clamped !== ply || trying) playSound(soundOf(steps[clamped].san ?? ""));
    setTried([]);
    setSelected(null);
    setPlyState(clamped);
    const params = new URLSearchParams(window.location.search);
    if (clamped === 0) params.delete("ply");
    else params.set("ply", String(clamped));
    const query = params.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${query ? `?${query}` : ""}`);
  };

  const back = () => {
    if (!trying) return setPly(ply - 1);
    playSound("move");
    setTried(tried.slice(0, -1));
    setSelected(null);
  };

  // Keyboard: ← → step (← also takes back a tried move), Home / End, Esc back to the game.
  const onKey = useEffectEvent((event: KeyboardEvent) => {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) return;
    const actions: Record<string, () => void> = {
      ArrowLeft: back,
      ArrowRight: () => !trying && setPly(ply + 1),
      Home: () => setPly(0),
      End: () => setPly(last),
      Escape: () => trying && setPly(ply),
    };
    const action = actions[event.key];
    if (!action) return;
    event.preventDefault();
    action();
  });
  useEffect(() => {
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  /** Play from → to in the shown position: the game's next move steps on, anything else is tried. */
  const play = (from: string, to: string, promotion = "q") => {
    let move;
    try {
      move = new Chess(fen).move({ from, to, promotion });
    } catch {
      return false; // illegal
    }
    setSelected(null);
    if (!trying && steps[ply + 1]?.uci === move.lan) {
      setPly(ply + 1);
    } else {
      playSound(soundOf(move.san));
      setTried([...tried, { san: move.san, uci: move.lan, fen: move.after }]);
    }
    return true;
  };

  // What the bar and the engine card show: the stored analysis, or the live engine.
  const current = live
    ? { win: engine.view?.result?.win ?? null, eval: engine.view?.result?.eval ?? null, best: engine.view?.result?.pv[0] ?? null,
        line: engine.view?.result ? lineSan(fen, engine.view.result.pv) : [], depth: engine.view?.result?.depth ?? null, thinking: !engine.view?.done }
    : { win: step.win, eval: step.eval, best: step.bestUci, line: step.line, depth: null, thinking: false };
  const previousWin = trying ? winAt(tried.length === 1 ? ply : -1, tried.at(-2)?.fen ?? step.fen) : ply > 0 ? winAt(ply - 1, steps[ply - 1].fen) : null;
  const delta = current.win !== null && previousWin !== null && (trying || ply > 0) ? current.win - previousWin : null;
  const moverIsMe = (turn === "w" ? "black" : "white") === me; // the side that just moved
  const deltaLabel = !trying && step.mine && step.label && step.label !== "forced" ? LABEL_BY_ID[step.label as MoveLabel] : null;
  const deltaColor = deltaLabel?.color ?? (moverIsMe && delta !== null ? (delta <= -30 ? LABEL_BY_ID.blunder.color : delta <= -20 ? LABEL_BY_ID.mistake.color : delta <= -10 ? LABEL_BY_ID.inaccuracy.color : undefined) : undefined);
  // The last move's label as a badge on its square: the stored one for your moves in the
  // game, the live engine's for tried moves (and your moves in games not analysed yet).
  const lastMove = tried.at(-1) ?? (step.uci ? { uci: step.uci } : null);
  const beforeFen = trying ? (tried.at(-2)?.fen ?? step.fen) : steps[ply - 1]?.fen;
  let label: Label | null = !trying && step.mine ? step.label : null;
  if (!label && lastMove && beforeFen && (trying || (step.mine && live)) && current.win !== null && previousWin !== null && engine.view?.done) {
    const bestBefore = (trying && tried.length === 1) || !trying ? (steps[trying ? ply : ply - 1].bestUci ?? engine.known(beforeFen)?.pv[0]) : engine.known(beforeFen)?.pv[0];
    label = labelFor({
      forced: new Chess(beforeFen).moves().length === 1,
      best: bestBefore === lastMove.uci,
      winLoss: moverLoss(previousWin, current.win, moverIsMe),
    });
  }
  const badge: Badge | null =
    label && lastMove
      ? {
          square: squares(lastMove.uci)[1],
          symbol: SYMBOL[label],
          color: label === "forced" ? "#8a94a3" : LABEL_BY_ID[label].color,
          name: label === "forced" ? "Only move" : LABEL_BY_ID[label].name,
        }
      : null;

  const playBest = () => {
    if (!current.best) return;
    const [from, to] = squares(current.best);
    play(from, to, current.best[4]);
  };

  const legal = selected ? new Chess(fen).moves({ square: selected as never, verbose: true }) : [];
  const onSquareClick = ({ piece, square }: { piece: { pieceType: string } | null; square: string }) => {
    if (selected && legal.some((m) => m.to === square)) {
      play(selected, square);
      return;
    }
    setSelected(piece?.pieceType.startsWith(turn) && square !== selected ? square : null);
  };

  const lastUci = tried.at(-1)?.uci ?? step.uci;
  const squareStyles: Record<string, CSSProperties> = lastUci
    ? Object.fromEntries(squares(lastUci).map((s) => [s, trying ? TRIED : LAST_MOVE]))
    : {};
  if (selected) {
    squareStyles[selected] = SELECTED;
    for (const m of legal) squareStyles[m.to] = { ...squareStyles[m.to], ...targetStyle(Boolean(m.captured), true) };
  }
  const arrows =
    showEngine && current.best
      ? [{ startSquare: squares(current.best)[0], endSquare: squares(current.best)[1], color: ENGINE_ARROW }]
      : [];
  const clocks = clocksAt(steps, ply, startClockMs);
  const top: Color = orientation === "white" ? "black" : "white";
  const bottom: Color = orientation;
  const previousNotable = jump(notable, ply, -1);
  const nextNotable = jump(notable, ply, 1);

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,540px)_1fr]">
      <div className="flex flex-col gap-2">
        <PlayerBar player={players[top]} you={top === me} clockMs={clocks[top]} toMove={turn === top[0]} />
        <div className="flex gap-2">
          <EvalBar win={current.win} me={me} orientation={orientation} delta={delta} deltaColor={deltaColor} thinking={live && current.thinking} />
          <div className="min-w-0 flex-1">
            <ChessBoard
              id="game-review"
              position={fen}
              boardOrientation={orientation}
              arrows={arrows}
              squareStyles={squareStyles}
              squareRenderer={badgeRenderer(badge, squareStyles)}
              canDragPiece={({ piece }) => piece.pieceType.startsWith(turn)}
              onPieceDrop={({ sourceSquare, targetSquare }) => (targetSquare ? play(sourceSquare, targetSquare) : false)}
              onPieceDrag={() => setSelected(null)}
              onSquareClick={onSquareClick}
            />
          </div>
        </div>
        <PlayerBar player={players[bottom]} you={bottom === me} clockMs={clocks[bottom]} toMove={turn === bottom[0]} />
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex gap-1">
            <IconButton label="Start" onClick={() => setPly(0)} disabled={ply === 0 && !trying}>
              <ChevronFirst />
            </IconButton>
            <IconButton label="Previous move" onClick={back} disabled={ply === 0 && !trying}>
              <ChevronLeft />
            </IconButton>
            <IconButton label="Next move" onClick={() => setPly(ply + 1)} disabled={ply === last || trying}>
              <ChevronRight />
            </IconButton>
            <IconButton label="End" onClick={() => setPly(last)} disabled={ply === last && !trying}>
              <ChevronLast />
            </IconButton>
          </div>
          <div className="flex gap-1">
            <Button variant="outline" size="sm" onClick={() => previousNotable !== null && setPly(previousNotable)} disabled={previousNotable === null}>
              <SkipBack aria-hidden="true" /> Previous key move
            </Button>
            <Button variant="outline" size="sm" onClick={() => nextNotable !== null && setPly(nextNotable)} disabled={nextNotable === null}>
              Next key move <SkipForward aria-hidden="true" />
            </Button>
            <IconButton label="Flip board" onClick={() => setOrientation(orientation === "white" ? "black" : "white")}>
              <FlipVertical2 />
            </IconButton>
            <IconButton label={muted ? "Sound on" : "Sound off"} onClick={() => setMuted(!muted)}>
              {muted ? <VolumeX /> : <Volume2 />}
            </IconButton>
          </div>
        </div>
        <p className="text-xs text-muted-foreground">
          ← → step through the game, Home / End jump. Move a piece to try your own idea (the engine
          evaluates it live); ← takes it back, Esc returns to the game.
        </p>
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        {analysed && <EvalGraph steps={steps} ply={ply} onPick={setPly} />}
        {trying ? (
          <TriedLine base={step} tried={tried} evaluation={current.eval} win={current.win} delta={delta} onBack={() => setPly(ply)} />
        ) : (
          <CurrentMove gameId={gameId} step={step} before={steps[ply - 1]} analysed={analysed} />
        )}
        {(current.line.length > 0 || (live && current.thinking)) && (
          <div className="flex items-start justify-between gap-3 rounded-lg border px-3 py-2 text-sm">
            <div className={cn("flex min-w-0 flex-col gap-1", !showEngine && "text-muted-foreground")}>
              <p>
                <span className="mr-2 font-medium">Engine{current.eval && showEngine ? ` ${current.eval}` : ""}</span>
                {!showEngine ? "hidden: think first" : current.line.length ? numbered(fen, current.line) : "thinking…"}
              </p>
              {live && (
                <p className="text-xs text-muted-foreground">
                  In your browser · depth {current.depth ?? 0}
                  {current.thinking ? ` of ${ENGINE_DEPTH}, thinking…` : ""} ·{" "}
                  <a href="https://github.com/nmrugg/stockfish.js" target="_blank" rel="noreferrer" className="underline-offset-2 hover:underline">
                    Stockfish
                  </a>{" "}
                  (
                  <a href="/engine/Copying.txt" target="_blank" className="underline-offset-2 hover:underline">
                    GPL-3.0
                  </a>
                  )
                </p>
              )}
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {showEngine && current.best && (
                <Button variant="outline" size="xs" onClick={playBest}>
                  <Cpu aria-hidden="true" /> Play best
                </Button>
              )}
              <button type="button" className="text-xs text-muted-foreground hover:text-foreground" onClick={() => setShowEngine(!showEngine)}>
                {showEngine ? "Hide" : "Show"}
              </button>
            </div>
          </div>
        )}
        <MoveList steps={steps} ply={trying ? -1 : ply} onPick={setPly} />
      </div>
    </div>
  );
}

function CurrentMove({ gameId, step, before, analysed }: { gameId: number; step: Step; before?: Step; analysed: boolean }) {
  if (!step.san || !before) {
    return <Card title="Start position" detail={step.eval ? `Evaluation ${step.eval} for you` : undefined} />;
  }
  const label = step.mine && step.label && step.label !== "forced" ? LABEL_BY_ID[step.label as MoveLabel] : null;
  const notable = label && GLYPH[label.id];
  const facts = [
    step.eval && `Evaluation ${step.eval}`,
    step.win !== null && `${percent(step.win, 0)} win chance`,
    step.thoughtMs !== null && `thought ${seconds(step.thoughtMs)}`,
    step.clockMs !== null && `clock ${clock(step.clockMs)}`,
  ].filter(Boolean);
  return (
    <Card
      title={
        <>
          {numbered(before.fen, [step.san])}
          {label && (
            <span className="ml-2 text-sm font-medium" style={{ color: label.color }}>
              {label.name}
            </span>
          )}
          <span className="ml-2 text-sm font-normal text-muted-foreground">{step.mine ? "your move" : "their move"}</span>
        </>
      }
      detail={facts.join(" · ")}
    >
      {step.mine && step.winLoss !== null && step.winLoss >= 2 && (
        <p className="text-sm">
          You lost {percent(step.winLoss, 1)} of your win chance.
          {step.bestBefore && <> Best was <span className="font-semibold">{step.bestBefore}</span>.</>}
        </p>
      )}
      {step.mine && !analysed && <p className="text-sm text-muted-foreground">Analyse the game to see how good this move was.</p>}
      {notable && <ExplainMove gameId={gameId} ply={step.ply} />}
    </Card>
  );
}

function TriedLine({
  base,
  tried,
  evaluation,
  win,
  delta,
  onBack,
}: {
  base: Step;
  tried: Tried[];
  evaluation: string | null;
  win: number | null;
  delta: number | null;
  onBack: () => void;
}) {
  const facts = [
    evaluation && `Evaluation ${evaluation}`,
    win !== null && `${percent(win, 0)} win chance`,
    delta !== null && `last move ${delta >= 0 ? "+" : "−"}${Math.abs(delta).toFixed(1)}% for you`,
  ].filter(Boolean);
  return (
    <Card title="Your idea" detail={facts.length ? facts.join(" · ") : "The engine is looking at it…"}>
      <p className="text-sm font-medium">{numbered(base.fen, tried.map((t) => t.san))}</p>
      <Button variant="outline" size="sm" className="self-start" onClick={onBack}>
        <Undo2 aria-hidden="true" /> Back to the game (Esc)
      </Button>
    </Card>
  );
}

function Card({ title, detail, children }: { title: ReactNode; detail?: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-muted px-4 py-3" aria-live="polite">
      <h2 className="text-base font-semibold tabular-nums">{title}</h2>
      {detail && <p className="text-xs tabular-nums text-muted-foreground">{detail}</p>}
      {children}
    </div>
  );
}

/** The moves in pairs; yours carry their label's colour and glyph. Clicking one goes there. */
function MoveList({ steps, ply, onPick }: { steps: Step[]; ply: number; onPick: (ply: number) => void }) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    list.current?.querySelector<HTMLElement>("[aria-current]")?.scrollIntoView({ block: "nearest" });
  }, [ply]);
  const rows: [Step, Step | undefined][] = [];
  const moves = steps.slice(1);
  const offset = moves[0]?.mover === "black" ? 1 : 0; // a game from a position with Black to move
  if (offset) rows.push([moves[0], undefined]);
  for (let i = offset; i < moves.length; i += 2) rows.push([moves[i], moves[i + 1]]);
  const first = Number(steps[0].fen.split(" ")[5]) || 1;

  return (
    <ol ref={list} aria-label="Moves" className="grid max-h-[22rem] grid-cols-[3rem_1fr_1fr] overflow-y-auto rounded-lg border text-sm">
      {rows.map(([a, b], i) => (
        <li key={a.ply} className="contents">
          <span className="bg-muted/50 px-2 py-1 text-right tabular-nums text-muted-foreground">{first + i}.</span>
          {offset && i === 0 ? (
            <>
              <span className="px-2 py-1 text-muted-foreground">…</span>
              <MoveCell step={a} current={a.ply === ply} onPick={onPick} />
            </>
          ) : (
            <>
              <MoveCell step={a} current={a.ply === ply} onPick={onPick} />
              {b ? <MoveCell step={b} current={b.ply === ply} onPick={onPick} /> : <span />}
            </>
          )}
        </li>
      ))}
    </ol>
  );
}

function MoveCell({ step, current, onPick }: { step: Step; current: boolean; onPick: (ply: number) => void }) {
  const glyph = step.mine && step.label ? GLYPH[step.label] : undefined;
  const color = glyph ? LABEL_BY_ID[step.label as MoveLabel].color : undefined;
  return (
    <button
      type="button"
      onClick={() => onPick(step.ply)}
      aria-current={current ? "step" : undefined}
      className={cn(
        "px-2 py-1 text-left tabular-nums hover:bg-muted",
        current && "bg-primary/15 font-semibold",
        step.mine ? "text-foreground" : "text-muted-foreground",
      )}
    >
      {step.san}
      {glyph && (
        <span className="ml-0.5 font-semibold" style={{ color }}>
          {glyph}
        </span>
      )}
    </button>
  );
}

function PlayerBar({ player, you, clockMs, toMove }: { player: Player; you: boolean; clockMs: number | null; toMove: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 text-sm">
      <span className="truncate">
        <span className="font-semibold">{player.name}</span>
        {player.rating && <span className="ml-1.5 text-muted-foreground">({player.rating})</span>}
        {you && <span className="ml-2 rounded bg-primary/15 px-1.5 py-0.5 text-xs font-medium">You</span>}
      </span>
      <span className={cn("rounded px-2 py-0.5 font-mono tabular-nums", toMove ? "bg-foreground text-background" : "bg-muted")}>
        {clock(clockMs)}
      </span>
    </div>
  );
}

function IconButton({ label, onClick, disabled, children }: { label: string; onClick: () => void; disabled?: boolean; children: ReactNode }) {
  return (
    <Button variant="outline" size="icon-sm" aria-label={label} title={label} onClick={onClick} disabled={disabled}>
      {children}
    </Button>
  );
}
