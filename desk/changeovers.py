from dataclasses import dataclass

from clock.beats import beat_position
from desk.sessions import require_open_session
from desk.storage import BusinessError
from score.editions import Edition


@dataclass(frozen=True)
class Changeover:
    change_id: int
    session_id: int
    edition_id: int
    target_beat: int
    outcome: str
    decision_sequence: int | None
    effective_edition_id: int | None
    reason: str | None


def get_changeover(db, change_id) -> Changeover:
    row = db.execute('SELECT * FROM changeovers WHERE change_id = ?', (change_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'change_not_found', 'change request was not found')
    return Changeover(**dict(row))


def request_change(db, session_id, edition: Edition, target_beat) -> Changeover:
    require_open_session(db, session_id)
    if target_beat <= beat_position(db, session_id).last_beat:
        raise BusinessError(409, 'elapsed_beat', 'change requires an unplayed beat')
    exists = db.execute(
        'SELECT change_id FROM changeovers WHERE session_id = ? AND target_beat = ?',
        (session_id, target_beat),
    ).fetchone()
    if exists:
        raise BusinessError(409, 'change_already_scheduled', 'this beat already has a change request')
    row = db.execute(
        'INSERT INTO changeovers (session_id, edition_id, target_beat) VALUES (?, ?, ?)',
        (session_id, edition.edition_id, target_beat),
    )
    return get_changeover(db, row.lastrowid)


def due_changeover(db, session_id, beat) -> Changeover | None:
    row = db.execute(
        "SELECT * FROM changeovers WHERE session_id = ? AND target_beat = ? AND outcome = 'pending'",
        (session_id, beat),
    ).fetchone()
    return Changeover(**dict(row)) if row else None


def has_pending_change(db, session_id):
    row = db.execute(
        "SELECT 1 FROM changeovers WHERE session_id = ? AND outcome = 'pending' LIMIT 1",
        (session_id,),
    ).fetchone()
    return row is not None


def record_decision(db, change: Changeover, decision):
    row = db.execute(
        """UPDATE changeovers SET outcome = ?, decision_sequence = ?, effective_edition_id = ?, reason = ?
           WHERE change_id = ? AND outcome = 'pending'""",
        (decision.status, decision.sequence, decision.effective_edition_id, decision.reason, change.change_id),
    )
    if row.rowcount != 1:
        raise RuntimeError('change request already has a decision')
