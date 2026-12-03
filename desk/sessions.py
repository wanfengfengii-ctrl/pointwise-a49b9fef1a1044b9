from dataclasses import dataclass

from desk.storage import BusinessError
from score.editions import Edition


@dataclass(frozen=True)
class Session:
    session_id: int
    initial_edition_id: int
    closed: bool


def open_session(db, edition: Edition) -> Session:
    row = db.execute('INSERT INTO sessions (initial_edition_id) VALUES (?)', (edition.edition_id,))
    return Session(row.lastrowid, edition.edition_id, False)


def get_session(db, session_id) -> Session:
    row = db.execute('SELECT * FROM sessions WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'session_not_found', 'session was not found')
    return Session(row['session_id'], row['initial_edition_id'], bool(row['closed']))


def require_open_session(db, session_id):
    session = get_session(db, session_id)
    if session.closed:
        raise BusinessError(409, 'session_closed', 'session is already closed')
    return session


def mark_closed(db, session_id):
    row = db.execute('UPDATE sessions SET closed = 1 WHERE session_id = ? AND closed = 0', (session_id,))
    if row.rowcount != 1:
        raise RuntimeError('closing requires an open session')
