from dataclasses import dataclass

from desk.storage import MAX_INTEGER
from score.bends import require_complete_curve
from score.drafts import Draft
from score.notes import ScoreNote


@dataclass(frozen=True)
class ScoreProof:
    title: str
    notes: tuple[ScoreNote, ...]

    def to_dict(self):
        return {
            'title': self.title,
            'first_sounding_beat': min((note.start for note in self.notes), default=None),
            'last_sounding_beat': max((note.end - 1 for note in self.notes), default=None),
            'notes': [note.to_proof() for note in self.notes],
        }


def proof_draft(draft: Draft) -> ScoreProof:
    notes = []
    for entry in draft.notes:
        if not 1 <= entry.start < entry.end <= MAX_INTEGER:
            raise ValueError(f'{entry.note_id} has an invalid beat interval')
        curve = require_complete_curve(entry.note_id, entry.start, entry.end, entry.bends)
        notes.append(ScoreNote(entry.note_id, entry.start, entry.end, curve))
    return ScoreProof(draft.title, tuple(notes))
