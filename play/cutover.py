import json
from dataclasses import dataclass

from clock.attacks import Attack, record_attack
from clock.beats import commit_beat, require_next
from clock.inputs import record_input
from clock.releases import Release, record_natural_stop
from desk.handoff import ChangeoverOffer
from desk.storage import BusinessError
from play.allocation import allocate_notes
from play.channels import PlaybackFrame, emit_beat
from play.voices import active_voices, start_voice
from score.editions import Edition
from score.notes import ScoreNote


@dataclass(frozen=True)
class ScheduledNote:
    note: ScoreNote
    channel: int


@dataclass(frozen=True)
class PlaybackState:
    edition_id: int
    pending: tuple[ScheduledNote, ...]


@dataclass(frozen=True)
class ChangeoverDecision:
    change_id: int
    session_id: int
    edition_id: int
    beat: int
    sequence: int
    status: str
    effective_edition_id: int
    reason: str | None


@dataclass(frozen=True)
class BeatResult:
    frame: PlaybackFrame
    attacks: list[Attack]
    stops: list[Release]
    change: ChangeoverDecision | None


def _save_state(db, session_id, state):
    pending = [{'note': entry.note.to_record(), 'channel': entry.channel} for entry in state.pending]
    db.execute(
        '''INSERT INTO playback (session_id, edition_id, pending) VALUES (?, ?, ?)
           ON CONFLICT (session_id) DO UPDATE SET edition_id = excluded.edition_id, pending = excluded.pending''',
        (session_id, state.edition_id, json.dumps(pending)),
    )


def playback_state(db, session_id) -> PlaybackState:
    row = db.execute('SELECT edition_id, pending FROM playback WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise RuntimeError('session is missing its playback plan')
    pending = tuple(
        ScheduledNote(ScoreNote.from_record(item['note']), item['channel'])
        for item in json.loads(row['pending'])
    )
    return PlaybackState(row['edition_id'], pending)


def _schedule(notes, channels):
    return tuple(ScheduledNote(note, channel) for note, channel in zip(notes, channels, strict=True))


def start_playback(db, session_id, edition: Edition, channels=None) -> PlaybackState:
    if channels is None:
        assignment = allocate_notes(edition.notes)
        if assignment is None:
            raise BusinessError(409, 'unplayable_score', 'initial edition cannot play on two channels')
        channel_tuple = assignment.channels
    else:
        channel_tuple = tuple(channels)
        if len(channel_tuple) != len(edition.notes) or any(ch not in (1, 2) for ch in channel_tuple):
            raise RuntimeError('planned channels must be one of 1, 2 per note')
    state = PlaybackState(edition.edition_id, _schedule(edition.notes, channel_tuple))
    _save_state(db, session_id, state)
    return state


def _decide_change(db, session_id, beat, state, offer, sounding):
    if (offer.session_id, offer.target_beat) != (session_id, beat):
        raise RuntimeError('offer belongs to another execution boundary')
    if any(note.start < beat for note in offer.notes):
        raise RuntimeError('offer includes a previously scheduled start')

    carried = tuple(voice.note for voice in sounding)
    fixed = {index: voice.channel for index, voice in enumerate(sounding)}
    assignment = allocate_notes(carried + offer.notes, fixed=fixed, from_beat=beat)
    outcome, reason = 'rejected', 'no_channel_assignment'
    if assignment is not None:
        state = PlaybackState(offer.edition_id, _schedule(offer.notes, assignment.channels[len(carried):]))
        outcome, reason = 'applied', None
    entry = record_input(db, session_id, beat, 'changeover')
    decision = ChangeoverDecision(
        offer.change_id, session_id, offer.edition_id, beat, entry.sequence, outcome, state.edition_id, reason,
    )
    return state, decision


def advance_beat(db, session_id, beat, offer: ChangeoverOffer | None = None) -> BeatResult:
    position = require_next(db, session_id, beat)
    state = playback_state(db, session_id)
    sounding, stops = [], []
    for voice in active_voices(db, session_id):
        if voice.note.end == beat:
            stops.append(record_natural_stop(db, voice, beat))
        else:
            sounding.append(voice)

    decision = None
    if offer is not None:
        state, decision = _decide_change(db, session_id, beat, state, offer, sounding)

    attacks, remaining = [], []
    for entry in state.pending:
        if entry.note.start == beat:
            attack = record_attack(db, session_id, beat, state.edition_id, entry.note.note_id, entry.channel)
            sounding.append(start_voice(db, attack, entry.note))
            attacks.append(attack)
        else:
            remaining.append(entry)

    frame = emit_beat(db, session_id, beat, state.edition_id, sounding)
    _save_state(db, session_id, PlaybackState(state.edition_id, tuple(remaining)))
    commit_beat(db, position)
    return BeatResult(frame, attacks, stops, decision)


def playback_finished(db, session_id) -> bool:
    return not playback_state(db, session_id).pending
