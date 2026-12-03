from dataclasses import dataclass

from clock.inputs import record_input


@dataclass(frozen=True)
class Attack:
    touch_id: int
    session_id: int
    beat: int
    edition_id: int
    note_id: str
    channel: int


_ATTACK_QUERY = '''
    SELECT a.touch_id, i.session_id, i.beat, a.edition_id, a.note_id, a.channel
    FROM attacks AS a JOIN beat_inputs AS i ON i.sequence = a.touch_id
'''


def record_attack(db, session_id, beat, edition_id, note_id, channel) -> Attack:
    entry = record_input(db, session_id, beat, 'attack')
    db.execute(
        'INSERT INTO attacks (touch_id, edition_id, note_id, channel) VALUES (?, ?, ?, ?)',
        (entry.sequence, edition_id, note_id, channel),
    )
    return Attack(entry.sequence, session_id, beat, edition_id, note_id, channel)


def get_attack(db, session_id, touch_id) -> Attack | None:
    row = db.execute(
        _ATTACK_QUERY + ' WHERE i.session_id = ? AND a.touch_id = ?', (session_id, touch_id),
    ).fetchone()
    return Attack(**dict(row)) if row else None


def read_attacks(db, session_id):
    rows = db.execute(_ATTACK_QUERY + ' WHERE i.session_id = ? ORDER BY a.touch_id', (session_id,))
    return [Attack(**dict(row)) for row in rows]
