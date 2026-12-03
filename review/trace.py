from dataclasses import asdict, dataclass

from clock.attacks import read_attacks
from clock.inputs import ordered_inputs
from clock.releases import read_releases
from play.channels import read_frames


@dataclass(frozen=True)
class TraceFrame:
    sequence: int
    beat: int
    kind: str
    data: dict


def build_trace(db, session_id):
    attacks = {attack.touch_id: attack for attack in read_attacks(db, session_id)}
    releases = {stop.sequence: stop for stop in read_releases(db, session_id)}
    frames = {frame.sequence: frame for frame in read_frames(db, session_id)}
    by_kind = {'attack': attacks, 'release': releases, 'frame': frames}
    trace = []
    for event in ordered_inputs(db, session_id):
        if event.kind in by_kind:
            actual = by_kind[event.kind][event.sequence]
            trace.append(TraceFrame(event.sequence, event.beat, event.kind, asdict(actual)))
    return trace
