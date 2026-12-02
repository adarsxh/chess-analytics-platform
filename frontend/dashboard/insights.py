"""The Overview's "What stands out": findings in plain words, from the statistics views.

Pure functions, no Streamlit. Each finding speaks only when the data is strong enough:
enough games or moves behind it, and a difference big enough not to be noise. Otherwise it
stays silent rather than state something weak as a fact.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

MIN_GAMES = 20  # games behind a score comparison
MIN_MOVES = 300  # moves behind an error rate
MIN_OPENING_GAMES = 30
SCORE_GAP = 8  # percentage points between two scores
RATE_RATIO = 1.3  # how many times higher an error rate must be
MAX_FINDINGS = 4


@dataclass(frozen=True)
class Finding:
    title: str
    text: str
    page: str  # where to look closer: "time", "accuracy", "openings"
    link: str  # the link's label
    # (dimension, bucket, label) of the moves behind it: opened as a move list on the page
    segment: tuple[str, str, str] | None = None


def findings(views: dict[str, Any]) -> list[Finding]:
    """Up to MAX_FINDINGS, most useful first. `views` maps view name → API response."""
    candidates = [
        _time_trouble(views.get("time")),
        _long_thinks(views.get("time")),
        _weakest_phase(views.get("weaknesses")),
        _winning_positions(views.get("weaknesses")),
        _openings(views.get("openings")),
        _colours(views.get("overview")),
    ]
    return [f for f in candidates if f is not None][:MAX_FINDINGS]


def _num(value: Any) -> float | None:
    return None if value is None else float(Decimal(str(value)))


def _time_trouble(time: dict | None) -> Finding | None:
    if not time:
        return None
    games = {row["clock"]: row for row in time["games"]}
    trouble, enough = games.get("time_trouble"), games.get("enough_time")
    if not trouble or not enough or min(trouble["games"], enough["games"]) < MIN_GAMES:
        return None
    low, high = _num(trouble["score_percent"]), _num(enough["score_percent"])
    if low is None or high is None or high - low < SCORE_GAP:
        return None
    return Finding(
        title="Time trouble costs you",
        text=f"You score **{low:.0f} %** in games where your clock runs low, against "
        f"**{high:.0f} %** otherwise ({trouble['games']:,} games reached time trouble).",
        page="time",
        link="Study your time-trouble blunders",
        segment=("clock", "time_trouble", "blunder"),
    )


def _long_thinks(time: dict | None) -> Finding | None:
    if not time:
        return None
    rows = {row["think_time"]: row for row in time["by_think_time"]}
    slow, quick = rows.get("30s_plus"), rows.get("under_2s")
    if not slow or not quick or min(slow["moves"], quick["moves"]) < MIN_MOVES:
        return None
    slow_rate, quick_rate = _num(slow["blunders_per_100"]), _num(quick["blunders_per_100"])
    if not slow_rate or not quick_rate or slow_rate < RATE_RATIO * quick_rate:
        return None
    return Finding(
        title="Long thinks go wrong",
        text=f"After thinking 30 s or more, **{slow_rate:.0f} in 100** of your moves are "
        f"blunders, {slow_rate / quick_rate:.0f}× as often as quick moves. These are the "
        "positions you saw were critical: worth studying.",
        page="time",
        link="Study your 30 s+ blunders",
        segment=("think_time", "30s_plus", "blunder"),
    )


def _weakest_phase(weaknesses: dict | None) -> Finding | None:
    if not weaknesses:
        return None
    rows = [r for r in weaknesses["by_phase"]
            if r["moves"] >= MIN_MOVES and r["blunders_per_100"] is not None]  # fmt: skip
    if len(rows) < 2:
        return None
    rows.sort(key=lambda r: _num(r["blunders_per_100"]), reverse=True)
    worst, best = rows[0], rows[-1]
    worst_rate, best_rate = _num(worst["blunders_per_100"]), _num(best["blunders_per_100"])
    if best_rate == 0 or worst_rate < RATE_RATIO * best_rate:
        return None
    return Finding(
        title=f"The {worst['phase']} is where you slip",
        text=f"You blunder **{worst_rate:.1f} times per 100 moves** in the {worst['phase']}, "
        f"against {best_rate:.1f} in the {best['phase']}.",
        page="accuracy",
        link=f"Study your {worst['phase']} blunders",
        segment=("phase", worst["phase"], "blunder"),
    )


def _winning_positions(weaknesses: dict | None) -> Finding | None:
    if not weaknesses:
        return None
    rows = {row["position"]: row for row in weaknesses["by_position"]}
    winning, equal = rows.get("winning"), rows.get("equal")
    if not winning or not equal or min(winning["moves"], equal["moves"]) < MIN_MOVES:
        return None
    win_rate, equal_rate = _num(winning["blunders_per_100"]), _num(equal["blunders_per_100"])
    if not win_rate or not equal_rate or win_rate < RATE_RATIO * equal_rate:
        return None
    return Finding(
        title="You let winning positions go",
        text=f"When you're ahead you blunder **{win_rate:.1f} times per 100 moves**, more "
        f"than in equal positions ({equal_rate:.1f}). Converting a lead is worth practice.",
        page="accuracy",
        link="Study the blunders you made while winning",
        segment=("position", "winning", "blunder"),
    )


def _openings(openings: list[dict] | None) -> Finding | None:
    played = [o for o in openings or [] if o["games"] >= MIN_OPENING_GAMES
              and o["score_percent"] is not None]  # fmt: skip
    if len(played) < 2:
        return None
    played.sort(key=lambda o: _num(o["score_percent"]))
    worst, best = played[0], played[-1]
    best_score, worst_score = _num(best["score_percent"]), _num(worst["score_percent"])
    if best_score - worst_score < 2 * SCORE_GAP:
        return None
    return Finding(
        title="Your best and worst openings",
        text=f"**{best['opening']}** as {best['color'].title()}: {best_score:.0f} % in "
        f"{best['games']} games. **{worst['opening']}** as {worst['color'].title()}: "
        f"{worst_score:.0f} % in {worst['games']}.",
        page="openings",
        link="Compare your openings",
    )


def _colours(overview: dict | None) -> Finding | None:
    if not overview:
        return None
    white, black = overview["by_color"].get("white"), overview["by_color"].get("black")
    if not white or not black or min(white["games"], black["games"]) < MIN_GAMES:
        return None
    w, b = _num(white["score_percent"]), _num(black["score_percent"])
    if w is None or b is None or abs(w - b) < SCORE_GAP / 2:
        return None
    stronger, weaker = ("White", "Black") if w > b else ("Black", "White")
    return Finding(
        title=f"Stronger as {stronger}",
        text=f"You score **{max(w, b):.0f} %** as {stronger} and {min(w, b):.0f} % as {weaker}.",
        page="openings",
        link=f"See your openings as {weaker}",
    )
