import json
from dataclasses import dataclass

from clock.attacks import Attack
from desk.storage import BusinessError
from score.notes import ScoreNote


@dataclass(frozen=True)
class Voice:
    attack: Attack
    note: ScoreNote

    @property
    def channel(self):
        return self.attack.channel


def start_voice(db, attack: Attack, note: ScoreNote) -> Voice:
    if attack.note_id != note.note_id or attack.beat != note.start:
        raise RuntimeError('voice must start from its original attack and score note')
    db.execute(
        'INSERT INTO voices (touch_id, note) VALUES (?, ?)',
        (attack.touch_id, json.dumps(note.to_record())),
    )
    return Voice(attack, note)


def stop_voice(db, attack: Attack, sequence):
    row = db.execute(
        'UPDATE voices SET stopped_sequence = ? WHERE touch_id = ? AND stopped_sequence IS NULL',
        (sequence, attack.touch_id),
    )
    if row.rowcount != 1:
        raise BusinessError(409, 'voice_not_active', 'touch is not sounding in this session')


def active_voices(db, session_id):
    rows = db.execute(
        '''SELECT a.touch_id, i.session_id, i.beat, a.edition_id, a.note_id, a.channel, v.note
           FROM beat_inputs AS i JOIN attacks AS a ON a.touch_id = i.sequence
           JOIN voices AS v ON v.touch_id = a.touch_id
           WHERE i.session_id = ? AND v.stopped_sequence IS NULL ORDER BY a.touch_id''',
        (session_id,),
    )
    voices = []
    for row in rows:
        fields = dict(row)
        note = ScoreNote.from_record(json.loads(fields.pop('note')))
        voices.append(Voice(Attack(**fields), note))
    return voices
