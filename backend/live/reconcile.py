"""live/reconcile.py - turn one poll of UFC.com (and ESPN) into the card's live state.

Pure functions: no I/O, no clock. poller.py feeds them the parsed sources, the
previous state from live_bouts and the time, and writes what comes back.

The rules, in the order they protect the viewer:

  1. A result is shown only when UFC.com's result field has an outcome for
     both fighters and a method (sources.parse_ufc enforces this). With the
     reveal gate set to "final" it must also read Final.
  2. ESPN is a cross-check. When it has posted a result that differs from
     UFC.com's (another winner, or a winner where UFC.com has a draw or
     no-contest, or the reverse), the result is held as pending. Past
     DISAGREE_LIMIT the poll reports an error each time, until they agree.
     ESPN not having posted yet, or being unreachable, is not a disagreement:
     the result is held as pending for espn_wait from when it was first seen,
     then shown as not cross-checked. A bout already held for disagreement
     stays held while ESPN is unreachable, since that is the last evidence.
  3. A result that changes after it was shown is updated and marked as
     corrected (corrected_at, previous_result), never swapped silently. A
     result that drops out of UFC.com's feed after it was shown is kept.
  4. A bout of ours missing from UFC.com's card for MISSING_POLLS polls in a
     row is off the card (cancelled or replaced); one missing poll is noise.
     A bout on UFC.com's card but not ours (a late replacement) is listed with
     its feed names and no prediction.

ESPN's own status and winner are recorded for every bout it lists, whatever
UFC.com says, so a shadow run can be compared with the recording afterwards.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from live.sources import EspnBout, UfcBout, orientation

DISAGREE_LIMIT = timedelta(minutes=5)
ESPN_DOWN_LIMIT = timedelta(minutes=10)
MISSING_POLLS = 2
DONE = {"final", "cancelled", "off_card"}
CHANGE_FIELDS = ("status", "raw_status", "live_round", "between_rounds", "outcome", "winner_side", "method", "end_round", "end_time",
                 "hold_reason", "espn_agrees", "espn_status", "espn_winner_side", "corrected_at")


@dataclass(frozen=True)
class OurBout:
    fight_id: str
    name_a: str
    name_b: str
    position: int | None = None


@dataclass
class BoutState:
    """One live_bouts row."""
    upcoming_fight_id: str | None
    ufc_fight_id: int | None
    fighter_a_name: str
    fighter_b_name: str
    status: str
    bout_order: int | None = None
    segment: str | None = None
    segment_start_at: datetime | None = None
    raw_status: str | None = None
    live_round: int | None = None       # the round under way, or the last one while between_rounds
    between_rounds: bool = False
    outcome: str | None = None          # win | draw | no_contest
    winner_side: str | None = None      # a | b
    method: str | None = None
    end_round: int | None = None
    end_time: str | None = None
    result_first_seen_at: datetime | None = None
    espn_agrees: bool | None = None
    disagreement_since: datetime | None = None
    hold_reason: str | None = None      # awaiting_espn | sources_disagree
    missing_polls: int = 0
    corrected_at: datetime | None = None
    previous_result: dict | None = None
    espn_status: str | None = None      # ESPN's status.type.name for this bout, as received
    espn_winner_side: str | None = None  # a | b | none, once ESPN has posted
    espn_posted_at: datetime | None = None

    @property
    def shown(self) -> bool:
        """Whether the card shows this bout's result (to a viewer who reveals it)."""
        return self.status == "final" and self.outcome is not None and not self.hold_reason

    @property
    def key(self) -> tuple:
        return (self.upcoming_fight_id, self.ufc_fight_id)

    @property
    def label(self) -> str:
        return f"{self.fighter_a_name} vs {self.fighter_b_name}"

    def result(self) -> tuple:
        return (self.outcome, self.winner_side, self.method, self.end_round, self.end_time)

    def result_dict(self) -> dict:
        return dict(zip(("outcome", "winner_side", "method", "end_round", "end_time"), self.result()))


@dataclass
class PollOutcome:
    states: list[BoutState]
    changes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _ufc_result(b: UfcBout, flip: bool) -> tuple[str, str | None]:
    """(outcome, winner side in our orientation) for a final UFC.com bout."""
    a, bb = (b.outcome_b, b.outcome_a) if flip else (b.outcome_a, b.outcome_b)
    if a == "Draw" and bb == "Draw":
        return "draw", None
    if a == "No Contest" and bb == "No Contest":
        return "no_contest", None
    if a == "Win" and bb == "Loss":
        return "win", "a"
    if a == "Loss" and bb == "Win":
        return "win", "b"
    raise ValueError(f"inconsistent outcomes {a!r}/{bb!r}")


def _espn_for(state: BoutState, espn: list[EspnBout]) -> tuple[EspnBout, bool] | None:
    hits = []
    for e in espn:
        o = orientation(state.fighter_a_name, state.fighter_b_name, e.name_a, e.name_b)
        if o:
            hits.append((e, o == "swapped"))
    return hits[0] if len(hits) == 1 else None


def _espn_says(e: EspnBout, flip: bool) -> tuple[str, str | None]:
    """ESPN's posted result in our orientation: ('win', side) or ('no_winner', None)."""
    a, b = (e.winner_b, e.winner_a) if flip else (e.winner_a, e.winner_b)
    if a and not b:
        return "win", "a"
    if b and not a:
        return "win", "b"
    return "no_winner", None


def _agrees(state: BoutState, espn: tuple[str, str | None]) -> bool:
    kind, side = espn
    if state.outcome == "win":
        return kind == "win" and side == state.winner_side
    return kind == "no_winner"    # draw or no-contest: ESPN shows no winner for both


def reconcile(
    ours: list[OurBout],
    ufc: list[UfcBout],
    espn: list[EspnBout] | None,
    previous: list[BoutState],
    now: datetime,
    live_fight_id: int | None = None,
    live_round: int | None = None,
    *,
    espn_wait: timedelta,
) -> PollOutcome:
    """espn_wait: how long a final result waits for ESPN before it shows unchecked
    (settings.live_espn_wait_seconds; the poller passes it)."""
    out = PollOutcome(states=[])
    prev_by_ours = {p.upcoming_fight_id: p for p in previous if p.upcoming_fight_id}
    prev_by_ufc = {p.ufc_fight_id: p for p in previous if p.ufc_fight_id is not None}

    # Pair our bouts with UFC.com's, one to one; ambiguity pairs nothing.
    pairs: dict[str, tuple[UfcBout, bool]] = {}
    used: set[int] = set()
    for o in ours:
        hits = [(b, orientation(o.name_a, o.name_b, b.name_a, b.name_b)) for b in ufc]
        hits = [(b, d) for b, d in hits if d]
        if len(hits) == 1 and hits[0][0].fight_id not in used:
            pairs[o.fight_id] = (hits[0][0], hits[0][1] == "swapped")
            used.add(hits[0][0].fight_id)
        elif len(hits) > 1:
            out.warnings.append(f"{o.name_a} vs {o.name_b}: matches {len(hits)} UFC.com bouts, left unmatched")

    def from_feed(state: BoutState, b: UfcBout, flip: bool, prev: BoutState | None) -> BoutState:
        state.ufc_fight_id = b.fight_id
        state.bout_order = b.order
        state.segment = b.segment
        state.segment_start_at = b.segment_start
        state.raw_status = b.raw_status
        state.missing_polls = 0
        if prev is not None and prev.status == "final" and b.status in ("scheduled", "in_progress"):
            out.warnings.append(f"{state.label}: result missing from UFC.com this poll "
                                f"(status {b.raw_status!r}); last result kept")
            state.live_round, state.between_rounds = None, False
            return state
        state.status = b.status
        state.live_round, state.between_rounds = None, False
        if b.fight_id == live_fight_id and b.status == "in_progress":
            if live_round:
                state.live_round = live_round
            elif prev is not None and prev.live_round:
                # UFC.com clears the round number during the rest between rounds
                # (and after the last one, until the result posts).
                state.live_round, state.between_rounds = prev.live_round, True
        if b.status == "final":
            state.outcome, state.winner_side = _ufc_result(b, flip)
            state.method, state.end_round, state.end_time = b.method, b.end_round, b.end_time
            state.result_first_seen_at = (prev.result_first_seen_at if prev and prev.result_first_seen_at else now)
        return state

    for o in ours:
        prev = prev_by_ours.get(o.fight_id)
        state = BoutState(upcoming_fight_id=o.fight_id, ufc_fight_id=None,
                          fighter_a_name=o.name_a, fighter_b_name=o.name_b, status="scheduled")
        if prev:
            state = replace(prev, live_round=None, between_rounds=False)
        if o.fight_id in pairs:
            b, flip = pairs[o.fight_id]
            try:
                state = from_feed(state, b, flip, prev)
            except ValueError as e:
                out.errors.append(f"{o.name_a} vs {o.name_b}: {e}; result withheld")
                state.status, state.outcome, state.winner_side = "in_progress", None, None
        elif prev is None or prev.status != "final":
            state.missing_polls = (prev.missing_polls if prev else 0) + 1
            if state.missing_polls >= MISSING_POLLS and state.status != "cancelled":
                state.status = "off_card"
                state.live_round, state.between_rounds = None, False
        else:
            out.warnings.append(f"{state.label}: final, but missing from UFC.com this poll; kept")
        out.states.append(state)

    for b in ufc:
        if b.fight_id in used:
            continue
        prev = prev_by_ufc.get(b.fight_id)
        state = BoutState(upcoming_fight_id=None, ufc_fight_id=b.fight_id,
                          fighter_a_name=b.name_a, fighter_b_name=b.name_b, status="scheduled")
        if prev and prev.upcoming_fight_id is None:
            state = replace(prev)
        try:
            state = from_feed(state, b, False, prev)
        except ValueError as e:
            out.errors.append(f"{b.name_a} vs {b.name_b}: {e}; result withheld")
            state.status, state.outcome, state.winner_side = "in_progress", None, None
        out.states.append(state)

    # Cross-checks and holds, bout by bout.
    prev_by_key = {p.key: p for p in previous}
    for s in out.states:
        prev = prev_by_key.get(s.key) or (prev_by_ours.get(s.upcoming_fight_id) if s.upcoming_fight_id else None)
        match = _espn_for(s, espn) if espn is not None else None
        if match:
            e, flip = match
            s.espn_status = e.status_name
            if e.posted:
                kind, side = _espn_says(e, flip)
                s.espn_winner_side = side if kind == "win" else "none"
                s.espn_posted_at = s.espn_posted_at or now
        if s.status == "final":
            if prev and prev.shown and prev.result() != s.result():
                s.corrected_at = now
                s.previous_result = prev.result_dict()
                out.warnings.append(f"{s.label}: result corrected on UFC.com "
                                    f"({_describe(prev)} -> {_describe(s)})")
            if espn is None:
                pass    # ESPN unreachable: keep whatever the last cross-check said
            elif match and match[0].cancelled:
                s.espn_agrees, s.disagreement_since = False, s.disagreement_since or now
            elif match and match[0].posted:
                if _agrees(s, _espn_says(*match)):
                    s.espn_agrees, s.disagreement_since = True, None
                else:
                    s.espn_agrees, s.disagreement_since = False, s.disagreement_since or now
            else:
                s.espn_agrees, s.disagreement_since = None, None
            if s.espn_agrees is False:
                s.hold_reason = "sources_disagree"
                if now - s.disagreement_since > DISAGREE_LIMIT:
                    out.errors.append(f"{s.label}: UFC.com and ESPN have disagreed since "
                                      f"{s.disagreement_since:%H:%M}Z; result held as pending")
            elif s.espn_agrees is None and now - s.result_first_seen_at < espn_wait:
                s.hold_reason = "awaiting_espn"
            else:
                s.hold_reason = None
        else:
            s.hold_reason, s.espn_agrees, s.disagreement_since = None, None, None
            if espn is not None and s.status in ("scheduled", "in_progress", "off_card"):
                match = _espn_for(s, espn)
                if match and match[0].cancelled:
                    s.status, s.live_round, s.between_rounds = "cancelled", None, False

    # What changed, for the poll log.
    for s in out.states:
        prev = prev_by_key.get(s.key) or (prev_by_ours.get(s.upcoming_fight_id) if s.upcoming_fight_id else None)
        before = prev.status if prev else "new"
        if prev is None or (prev.status, prev.result(), prev.hold_reason, prev.live_round, prev.between_rounds,
                                prev.espn_agrees) != \
                (s.status, s.result(), s.hold_reason, s.live_round, s.between_rounds, s.espn_agrees):
            detail = ""
            if s.status == "final":
                detail = f" ({_describe(s)})"
            if s.corrected_at == now:
                detail += " corrected"
            if s.hold_reason:
                detail += f" held: {s.hold_reason}"
            elif s.status == "final":
                detail += " cross-checked" if s.espn_agrees else " not cross-checked"
            if s.live_round:
                detail += f" after round {s.live_round}" if s.between_rounds else f" round {s.live_round}"
            out.changes.append(f"{s.label}: {before} -> {s.status}{detail}")
    return out


def _describe(s: BoutState) -> str:
    who = f" {s.winner_side}" if s.winner_side else ""
    rnd = f" R{s.end_round} {s.end_time}" if s.end_round else ""
    return f"{s.outcome}{who}, {s.method}{rnd}"


def tracked(s: BoutState) -> dict:
    """The fields live_bout_changes records a change in, as JSON-ready values."""
    out = {}
    for k in CHANGE_FIELDS:
        v = getattr(s, k)
        out[k] = v.isoformat() if isinstance(v, datetime) else v
    return out


def diff(prev: BoutState | None, s: BoutState) -> dict:
    """{field: [old, new]} for every tracked field that changed (all of them for a new bout)."""
    before = tracked(prev) if prev else {}
    after = tracked(s)
    return {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}


def espn_health(answered: bool, problem: str | None, last_ok: datetime | None,
                now: datetime) -> tuple[list[str], list[str]]:
    """(errors, warnings) about ESPN for one poll; both empty when ESPN was read.

    answered: ESPN replied with HTTP 200 JSON. An answer we cannot read is an
    error from the first poll, since a format change will not fix itself the
    way an outage does. Being unreachable is a warning until ESPN_DOWN_LIMIT
    has passed since ESPN was last read, then an error each poll.
    """
    if problem is None:
        return [], []
    if answered:
        return [f"ESPN reply unreadable ({problem}); results are not cross-checked"], []
    if last_ok and now - last_ok > ESPN_DOWN_LIMIT:
        return [f"ESPN unavailable since {last_ok:%H:%M}Z ({problem}); results are not cross-checked"], []
    return [], [f"ESPN unavailable ({problem}); results not cross-checked this poll"]


def card_done(states: list[BoutState]) -> bool:
    """Every bout settled and none held: the event can stop polling after the grace period."""
    return bool(states) and all(s.status in DONE and not s.hold_reason for s in states)
