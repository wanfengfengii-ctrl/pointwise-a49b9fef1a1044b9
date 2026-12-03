"""Joint planning for a two-seat comparison duet.

Each seat keeps its own frozen score and walks its local beats 1..terminal.
Every original touch keeps one fixed channel (1 or 2) from attack to natural
stop.  At any joint frame produced by an advance, all sounding touches that
share a channel must emit the same cents at that moment.

The planner searches over (a) the fixed channel vector of each seat's notes
and (b) a gate-respecting interleaving of the two seats' beats, requiring a
consistent joint frame after every step and a walk that reaches both anchor
beats and both natural endings.
"""

from dataclasses import dataclass
from functools import lru_cache
from itertools import product

from score.bends import bend_at
from score.notes import ScoreNote


DUET_MAX_NOTES = 4
DUET_MAX_SOUNDING_BEAT = 4
DUET_MAX_STOP_BEAT = 5


@dataclass(frozen=True)
class Step:
    side: str  # 'left' or 'right'
    beat: int


@dataclass(frozen=True)
class DuetPlan:
    left_channels: tuple[int, ...]
    right_channels: tuple[int, ...]
    schedule: tuple[Step, ...]


def validate_duet_score(edition, anchor_beat) -> None:
    """Raise ValueError when a frozen edition/anchor is outside duet bounds."""
    notes = edition.notes
    if len(notes) > DUET_MAX_NOTES:
        raise ValueError(f'{edition.title}: a duet seat has at most {DUET_MAX_NOTES} notes')
    for note in notes:
        if note.start < 1 or note.end > DUET_MAX_STOP_BEAT:
            raise ValueError(
                f'{note.note_id}: duet notes sound within beats 1..{DUET_MAX_SOUNDING_BEAT} '
                f'and may stop at beat {DUET_MAX_STOP_BEAT}'
            )
    if not 1 <= anchor_beat <= DUET_MAX_SOUNDING_BEAT:
        raise ValueError('anchor_beat must be a sounding beat in 1..4')
    if not any(note.start <= anchor_beat < note.end for note in notes):
        raise ValueError(f'anchor beat {anchor_beat} has no sounding note in {edition.title}')


def _internally_valid(notes: tuple[ScoreNote, ...], channels: tuple[int, ...]) -> bool:
    """Same-channel notes that overlap must agree on every shared sounding beat."""
    for i, left in enumerate(notes):
        for j in range(i):
            if channels[i] != channels[j]:
                continue
            lo = max(left.start, notes[j].start, 1)
            hi = min(left.end, notes[j].end)
            for beat in range(lo, hi):
                if bend_at(left, beat) != bend_at(notes[j], beat):
                    return False
    return True


def _channel_vectors(notes: tuple[ScoreNote, ...]):
    n = len(notes)
    for raw in product((1, 2), repeat=n):
        vector = tuple(raw)
        if _internally_valid(notes, vector):
            yield vector


def _state_consistent(notes_l, channels_l, notes_r, channels_r, pl: int, pr: int) -> bool:
    """All voices on one channel at joint positions (pl, pr) must agree."""
    values: dict[int, int] = {}
    for index, note in enumerate(notes_l):
        if note.sounds_at(pl):
            cents = bend_at(note, pl)
            channel = channels_l[index]
            if values.setdefault(channel, cents) != cents:
                return False
    for index, note in enumerate(notes_r):
        if note.sounds_at(pr):
            cents = bend_at(note, pr)
            channel = channels_r[index]
            if values.setdefault(channel, cents) != cents:
                return False
    return True


def _find_walk(notes_l, anchor_l, terminal_l, channels_l,
               notes_r, anchor_r, terminal_r, channels_r):
    """Return a canonical interleaving from (0,0) to (TL,TR), or None."""

    def successors(pl, pr):
        # Deterministic order: advance the left seat first when both are ready.
        if pl < terminal_l:
            beat = pl + 1
            gate_ok = beat <= anchor_l or (pl >= anchor_l and pr >= anchor_r)
            if gate_ok:
                yield 'left', beat, beat, pr
        if pr < terminal_r:
            beat = pr + 1
            gate_ok = beat <= anchor_r or (pl >= anchor_l and pr >= anchor_r)
            if gate_ok:
                yield 'right', beat, pl, beat

    @lru_cache(maxsize=None)
    def feasible(pl, pr):
        if not _state_consistent(notes_l, channels_l, notes_r, channels_r, pl, pr):
            return False
        if pl == terminal_l and pr == terminal_r:
            return True
        for _side, _beat, npl, npr in successors(pl, pr):
            if feasible(npl, npr):
                return True
        return False

    if not feasible(0, 0):
        return None

    steps = []
    pl = pr = 0
    while (pl, pr) != (terminal_l, terminal_r):
        for side, beat, npl, npr in successors(pl, pr):
            if feasible(npl, npr):
                steps.append(Step(side, beat))
                pl, pr = npl, npr
                break
        else:  # pragma: no cover - feasibility guarantees a move
            raise RuntimeError('duet walk reconstruction failed')
    return tuple(steps)


def plan_duet(left_edition, left_anchor: int, right_edition, right_anchor: int) -> DuetPlan | None:
    """Find a publishable full arrangement; None means no completable walk."""
    notes_l = tuple(left_edition.notes)
    notes_r = tuple(right_edition.notes)
    terminal_l = max(note.end for note in notes_l)
    terminal_r = max(note.end for note in notes_r)

    for channels_l in _channel_vectors(notes_l):
        for channels_r in _channel_vectors(notes_r):
            walk = _find_walk(
                notes_l, left_anchor, terminal_l, channels_l,
                notes_r, right_anchor, terminal_r, channels_r,
            )
            if walk is not None:
                return DuetPlan(channels_l, channels_r, walk)
    return None
