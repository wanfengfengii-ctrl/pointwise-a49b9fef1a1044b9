from dataclasses import dataclass


@dataclass(frozen=True)
class ScoreNote:
    note_id: str
    start: int
    end: int
    bends: tuple[int, ...]

    def sounds_at(self, beat):
        return self.start <= beat < self.end

    def to_record(self):
        return {
            'note_id': self.note_id,
            'start': self.start,
            'end': self.end,
            'bends': list(self.bends),
        }

    @classmethod
    def from_record(cls, record):
        return cls(record['note_id'], record['start'], record['end'], tuple(record['bends']))

    def to_proof(self):
        return {
            'note_id': self.note_id,
            'start': self.start,
            'end': self.end,
            'bends': {str(beat): bend for beat, bend in enumerate(self.bends, self.start)},
        }
