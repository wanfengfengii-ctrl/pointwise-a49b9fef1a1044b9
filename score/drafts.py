from dataclasses import dataclass


@dataclass(frozen=True)
class DraftNote:
    note_id: str
    start: int
    end: int
    bends: object


@dataclass(frozen=True)
class Draft:
    title: str
    notes: tuple[DraftNote, ...]


def read_draft(title, notes):
    if not isinstance(title, str) or not title.strip():
        raise ValueError('title must be a nonempty string')
    if not isinstance(notes, list):
        raise ValueError('notes must be an array')

    entries = []
    seen = set()
    for raw in notes:
        if not isinstance(raw, dict) or set(raw) != {'note_id', 'start', 'end', 'bends'}:
            raise ValueError('each note needs note_id, start, end and bends')
        note_id = raw['note_id']
        if not isinstance(note_id, str) or not note_id.strip():
            raise ValueError('note_id must be a nonempty string')
        if note_id in seen:
            raise ValueError(f'duplicate note_id {note_id}')
        start, end = raw['start'], raw['end']
        if type(start) is not int or type(end) is not int:
            raise ValueError(f'{note_id} needs integer start and end beats')
        seen.add(note_id)
        entries.append(DraftNote(note_id, start, end, raw['bends']))
    return Draft(title, tuple(entries))
