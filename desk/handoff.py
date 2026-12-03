import json
from dataclasses import dataclass

from clock.beats import beat_position
from desk.changeovers import Changeover, get_changeover, record_decision
from score.editions import Edition
from score.notes import ScoreNote


@dataclass(frozen=True)
class ChangeoverOffer:
    change_id: int
    session_id: int
    edition_id: int
    target_beat: int
    notes: tuple[ScoreNote, ...]


def issue_offer(db, change: Changeover, edition: Edition) -> ChangeoverOffer:
    if change.edition_id != edition.edition_id or change.outcome != 'pending':
        raise RuntimeError('offer does not match a pending change to this edition')
    notes = tuple(note for note in edition.notes if note.start >= change.target_beat)
    db.execute(
        'INSERT INTO change_offers (change_id, notes) VALUES (?, ?)',
        (change.change_id, json.dumps([note.to_record() for note in notes])),
    )
    return ChangeoverOffer(change.change_id, change.session_id, change.edition_id, change.target_beat, notes)


def load_offer(db, change: Changeover) -> ChangeoverOffer:
    row = db.execute('SELECT notes FROM change_offers WHERE change_id = ?', (change.change_id,)).fetchone()
    if row is None:
        raise RuntimeError('pending change has no issued offer')
    notes = tuple(ScoreNote.from_record(record) for record in json.loads(row['notes']))
    return ChangeoverOffer(change.change_id, change.session_id, change.edition_id, change.target_beat, notes)


def accept_decision(db, decision):
    change = get_changeover(db, decision.change_id)
    if (decision.session_id, decision.edition_id, decision.beat) != (
        change.session_id, change.edition_id, change.target_beat,
    ):
        raise RuntimeError('decision does not match the issued change')
    position = beat_position(db, change.session_id)
    if position.last_beat != change.target_beat or decision.status not in ('applied', 'rejected'):
        raise RuntimeError('decision requires the corresponding executed beat')
    event = db.execute(
        "SELECT 1 FROM beat_inputs WHERE sequence = ? AND session_id = ? AND beat = ? AND kind = 'changeover'",
        (decision.sequence, decision.session_id, decision.beat),
    ).fetchone()
    if event is None:
        raise RuntimeError('decision has no matching execution event')
    record_decision(db, change, decision)
