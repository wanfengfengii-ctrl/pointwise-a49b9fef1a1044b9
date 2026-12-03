from dataclasses import replace

from clock.attacks import get_attack


def resolve_origin(db, session_id, touch_id):
    attack = get_attack(db, session_id, touch_id)
    if attack is None:
        raise RuntimeError('trace touch has no attack in its session')
    return {'edition_id': attack.edition_id, 'note_id': attack.note_id, 'attack_beat': attack.beat}


def attribute_trace(db, session_id, trace):
    origins = {}

    def attribute(detail):
        touch_id = detail['touch_id']
        if touch_id not in origins:
            origins[touch_id] = resolve_origin(db, session_id, touch_id)
        origin = origins[touch_id]
        if (detail['edition_id'], detail['note_id']) != (origin['edition_id'], origin['note_id']):
            raise RuntimeError('trace does not agree with its recorded attack')
        return {**detail, 'origin': origin}

    attributed = []
    for event in trace:
        if event.kind == 'frame':
            data = {**event.data, 'voices': [attribute(voice) for voice in event.data['voices']]}
        else:
            data = attribute(event.data)
        attributed.append(replace(event, data=data))
    return attributed
