from score.bends import bend_at
from score.notes import ScoreNote


def overlap_beats(left: ScoreNote, right: ScoreNote, from_beat: int = 1) -> range:
    return range(max(left.start, right.start, from_beat), min(left.end, right.end))


def curves_conflict(left: ScoreNote, right: ScoreNote, from_beat: int = 1) -> bool:
    return any(bend_at(left, beat) != bend_at(right, beat) for beat in overlap_beats(left, right, from_beat))
