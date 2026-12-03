from score.notes import ScoreNote


def require_complete_curve(note_id, start, end, values):
    if not isinstance(values, dict) or len(values) != end - start:
        raise ValueError(f'{note_id} needs one bend for every sounding beat')
    curve = []
    for beat in range(start, end):
        value = values.get(str(beat))
        if type(value) is not int:
            raise ValueError(f'{note_id} needs an integer bend at beat {beat}')
        curve.append(value)
    return tuple(curve)


def bend_at(note: ScoreNote, beat: int) -> int:
    if not note.sounds_at(beat):
        raise ValueError(f'{note.note_id} does not sound at beat {beat}')
    return note.bends[beat - note.start]
