"""Transactional duet operations backed by the original sessions/frames."""

import json
from dataclasses import asdict

from clock.beats import beat_position, start_clock
from desk.sessions import open_session
from desk.storage import BusinessError, require_positive_integer
from duet.planner import plan_duet, validate_duet_score
from play.channels import PlaybackFrame
from play.cutover import advance_beat, start_playback
from score.editions import get_edition


def _parse_seat(raw, label):
    if not isinstance(raw, dict) or set(raw) != {'edition_id', 'anchor_beat'}:
        raise BusinessError(
            400, 'invalid_request',
            f'{label} must be an object containing exactly edition_id and anchor_beat',
        )
    edition_id = raw['edition_id']
    anchor_beat = raw['anchor_beat']
    require_positive_integer(edition_id, f'{label}.edition_id')
    require_positive_integer(anchor_beat, f'{label}.anchor_beat')
    return {'edition_id': edition_id, 'anchor_beat': anchor_beat}


def canonical_params(request_id, left, right) -> str:
    return json.dumps(
        {'request_id': request_id, 'left': left, 'right': right},
        sort_keys=True, separators=(',', ':'),
    )


def get_duet_row(db, duet_id):
    return db.execute('SELECT * FROM duets WHERE duet_id = ?', (duet_id,)).fetchone()


def duet_row_for_session(db, session_id):
    return db.execute(
        'SELECT * FROM duets WHERE left_session_id = ? OR right_session_id = ?',
        (session_id, session_id),
    ).fetchone()


def _next_entry(schedule, positions):
    """First still-unplayed schedule entry in published order."""
    for entry in schedule:
        if positions[entry['session_id']] < entry['beat']:
            return entry
    return None


def duet_finished(db, row) -> bool:
    schedule = json.loads(row['schedule'])
    positions = {
        row['left_session_id']: beat_position(db, row['left_session_id']).last_beat,
        row['right_session_id']: beat_position(db, row['right_session_id']).last_beat,
    }
    return _next_entry(schedule, positions) is None


def open_duet(db, request_id, left_raw, right_raw):
    require_positive_integer(request_id, 'request_id')
    left = _parse_seat(left_raw, 'left')
    right = _parse_seat(right_raw, 'right')
    params_text = canonical_params(request_id, left, right)

    existing = db.execute('SELECT * FROM duets WHERE request_id = ?', (request_id,)).fetchone()
    if existing is not None:
        if existing['request_params'] != params_text:
            raise BusinessError(
                409, 'duet_request_conflict',
                'request_id was already used with different duet parameters',
            )
        return json.loads(existing['opening_response'])

    left_edition = get_edition(db, left['edition_id'])
    right_edition = get_edition(db, right['edition_id'])
    try:
        validate_duet_score(left_edition, left['anchor_beat'])
        validate_duet_score(right_edition, right['anchor_beat'])
    except ValueError as error:
        raise BusinessError(400, 'invalid_duet_score', str(error)) from error

    plan = plan_duet(
        left_edition, left['anchor_beat'],
        right_edition, right['anchor_beat'],
    )
    if plan is None:
        raise BusinessError(
            409, 'duet_no_completion',
            'no channel assignment and interleaving reaches both anchors and completes',
        )

    left_session = open_session(db, left_edition)
    start_clock(db, left_session.session_id)
    start_playback(db, left_session.session_id, left_edition, plan.left_channels)

    right_session = open_session(db, right_edition)
    start_clock(db, right_session.session_id)
    start_playback(db, right_session.session_id, right_edition, plan.right_channels)

    schedule = [
        {
            'session_id': left_session.session_id if step.side == 'left' else right_session.session_id,
            'beat': step.beat,
        }
        for step in plan.schedule
    ]
    response = {
        'duet_id': 0,
        'left_session_id': left_session.session_id,
        'right_session_id': right_session.session_id,
    }
    cursor = db.execute(
        '''INSERT INTO duets (request_id, left_session_id, right_session_id,
                              left_edition_id, right_edition_id, left_anchor, right_anchor,
                              policy, schedule, request_params, opening_response)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'fixed', ?, ?, ?)''',
        (
            request_id, left_session.session_id, right_session.session_id,
            left_edition.edition_id, right_edition.edition_id,
            left['anchor_beat'], right['anchor_beat'],
            json.dumps(schedule), params_text, json.dumps(response),
        ),
    )
    response['duet_id'] = cursor.lastrowid
    db.execute(
        'UPDATE duets SET opening_response = ? WHERE duet_id = ?',
        (json.dumps(response), response['duet_id']),
    )
    return response


def duet_view(db, duet_id):
    row = get_duet_row(db, duet_id)
    if row is None:
        raise BusinessError(404, 'duet_not_found', 'duet was not found')
    schedule = json.loads(row['schedule'])
    left_beat = beat_position(db, row['left_session_id']).last_beat
    right_beat = beat_position(db, row['right_session_id']).last_beat
    positions = {row['left_session_id']: left_beat, row['right_session_id']: right_beat}
    next_entry = _next_entry(schedule, positions)
    advanceable = [] if next_entry is None else [
        {'session_id': next_entry['session_id'], 'beat': next_entry['beat']}
    ]
    anchor = json.loads(row['anchor_frame']) if row['anchor_frame'] else None
    return {
        'duet_id': row['duet_id'],
        'left_beat': left_beat,
        'right_beat': right_beat,
        'finished': next_entry is None,
        'advanceable': advanceable,
        'policy': row['policy'],
        'schedule': schedule,
        'anchor': anchor,
    }


def latest_frame(db, session_id):
    row = db.execute(
        '''SELECT payload FROM beat_inputs JOIN frames USING (sequence)
           WHERE session_id = ? ORDER BY sequence DESC LIMIT 1''',
        (session_id,),
    ).fetchone()
    return PlaybackFrame(**json.loads(row['payload'])) if row is not None else None


def _combined_frame(db, row):
    left_sid = row['left_session_id']
    right_sid = row['right_session_id']
    left_beat = beat_position(db, left_sid).last_beat
    right_beat = beat_position(db, right_sid).last_beat

    channels: dict[str, int] = {}
    voices = []
    for session_id in (left_sid, right_sid):
        frame = latest_frame(db, session_id)
        if frame is None:
            continue
        for key, cents in frame.channels.items():
            if key in channels and channels[key] != cents:
                raise BusinessError(
                    409, 'duet_channel_conflict',
                    f'channel {key} carries conflicting cents in the joint frame',
                )
            channels[key] = cents
        for voice in frame.voices:
            voices.append({
                'session_id': session_id,
                'touch_id': voice['touch_id'],
                'edition_id': voice['edition_id'],
                'note_id': voice['note_id'],
                'channel': voice['channel'],
                'bend_cents': voice['bend_cents'],
            })
    return {
        'left_beat': left_beat,
        'right_beat': right_beat,
        'channels': channels,
        'voices': voices,
    }


def advance_duet(db, row, session_id, beat):
    position = beat_position(db, session_id)
    if beat != position.next_beat:
        raise BusinessError(
            409, 'next_beat_required', f'next beat is {position.next_beat}',
        )

    schedule = json.loads(row['schedule'])
    positions = {
        row['left_session_id']: beat_position(db, row['left_session_id']).last_beat,
        row['right_session_id']: beat_position(db, row['right_session_id']).last_beat,
    }
    next_entry = _next_entry(schedule, positions)
    if (
        next_entry is None
        or next_entry['session_id'] != session_id
        or next_entry['beat'] != beat
    ):
        raise BusinessError(
            409, 'duet_step_not_authorized',
            'this beat is not the current advanceable step of the published duet schedule',
        )

    result = advance_beat(db, session_id, beat, None)
    combined = _combined_frame(db, row)

    if (
        row['anchor_frame'] is None
        and combined['left_beat'] == row['left_anchor']
        and combined['right_beat'] == row['right_anchor']
    ):
        db.execute(
            'UPDATE duets SET anchor_frame = ? WHERE duet_id = ?',
            (json.dumps(combined), row['duet_id']),
        )

    payload = asdict(result)
    payload['duet_id'] = row['duet_id']
    payload['combined_frame'] = combined
    return payload
