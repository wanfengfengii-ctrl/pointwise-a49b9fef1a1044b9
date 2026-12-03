from dataclasses import dataclass

from desk.storage import BusinessError


@dataclass(frozen=True)
class Beat:
    session_id: int
    last_beat: int

    @property
    def next_beat(self):
        return self.last_beat + 1


def start_clock(db, session_id) -> Beat:
    db.execute('INSERT INTO clocks (session_id, last_beat) VALUES (?, 0)', (session_id,))
    return Beat(session_id, 0)


def beat_position(db, session_id) -> Beat:
    row = db.execute('SELECT last_beat FROM clocks WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise RuntimeError('session is missing its clock')
    return Beat(session_id, row['last_beat'])


def require_next(db, session_id, requested) -> Beat:
    position = beat_position(db, session_id)
    if requested != position.next_beat:
        raise BusinessError(409, 'next_beat_required', f'next beat is {position.next_beat}')
    return position


def commit_beat(db, position: Beat):
    row = db.execute(
        'UPDATE clocks SET last_beat = ? WHERE session_id = ? AND last_beat = ?',
        (position.next_beat, position.session_id, position.last_beat),
    )
    if row.rowcount != 1:
        raise RuntimeError('clock moved during beat execution')
