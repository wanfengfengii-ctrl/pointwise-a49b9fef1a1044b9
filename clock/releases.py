from dataclasses import dataclass

from clock.attacks import Attack, get_attack
from clock.beats import beat_position
from clock.inputs import record_input
from desk.storage import BusinessError
from play.voices import Voice, stop_voice


@dataclass(frozen=True)
class Release:
    sequence: int
    beat: int
    touch_id: int
    note_id: str
    edition_id: int
    channel: int
    reason: str


def _stop(db, attack: Attack, beat, reason):
    entry = record_input(db, attack.session_id, beat, 'release')
    stop_voice(db, attack, entry.sequence)
    db.execute(
        'INSERT INTO releases (sequence, touch_id, reason) VALUES (?, ?, ?)',
        (entry.sequence, attack.touch_id, reason),
    )
    return Release(entry.sequence, beat, attack.touch_id, attack.note_id, attack.edition_id, attack.channel, reason)


def record_release(db, session_id, touch_id) -> Release:
    attack = get_attack(db, session_id, touch_id)
    if attack is None:
        raise BusinessError(409, 'voice_not_active', 'touch is not sounding in this session')
    beat = beat_position(db, session_id).last_beat
    return _stop(db, attack, beat, 'manual')


def record_natural_stop(db, voice: Voice, beat) -> Release:
    if voice.note.end != beat:
        raise RuntimeError('natural stop must occur at the original end beat')
    return _stop(db, voice.attack, beat, 'natural')


def read_releases(db, session_id):
    rows = db.execute(
        '''SELECT r.sequence, i.beat, r.touch_id, a.note_id, a.edition_id, a.channel, r.reason
           FROM beat_inputs AS i JOIN releases AS r USING (sequence)
           JOIN attacks AS a ON a.touch_id = r.touch_id
           WHERE i.session_id = ? ORDER BY r.sequence''',
        (session_id,),
    )
    return [Release(**dict(row)) for row in rows]
