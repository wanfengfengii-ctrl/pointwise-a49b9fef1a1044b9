from dataclasses import dataclass


@dataclass(frozen=True)
class BeatInput:
    sequence: int
    session_id: int
    beat: int
    kind: str


def record_input(db, session_id, beat, kind) -> BeatInput:
    row = db.execute(
        'INSERT INTO beat_inputs (session_id, beat, kind) VALUES (?, ?, ?)', (session_id, beat, kind),
    )
    return BeatInput(row.lastrowid, session_id, beat, kind)


def ordered_inputs(db, session_id):
    rows = db.execute('SELECT * FROM beat_inputs WHERE session_id = ? ORDER BY sequence', (session_id,))
    return [BeatInput(**dict(row)) for row in rows]
