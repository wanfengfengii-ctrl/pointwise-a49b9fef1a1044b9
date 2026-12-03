import json
from dataclasses import dataclass

from desk.storage import BusinessError
from score.notes import ScoreNote
from score.proof import ScoreProof


@dataclass(frozen=True)
class Edition:
    edition_id: int
    title: str
    notes: tuple[ScoreNote, ...]


def freeze_edition(db, proof: ScoreProof) -> Edition:
    notes = json.dumps([note.to_record() for note in proof.notes])
    row = db.execute('INSERT INTO editions (title, notes) VALUES (?, ?)', (proof.title, notes))
    return Edition(row.lastrowid, proof.title, proof.notes)


def get_edition(db, edition_id) -> Edition:
    row = db.execute('SELECT * FROM editions WHERE edition_id = ?', (edition_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'edition_not_found', 'frozen edition was not found')
    notes = tuple(ScoreNote.from_record(item) for item in json.loads(row['notes']))
    return Edition(row['edition_id'], row['title'], notes)
