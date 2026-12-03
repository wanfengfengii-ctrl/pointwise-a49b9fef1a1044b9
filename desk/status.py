from desk.changeovers import get_changeover


def change_status(db, change_id):
    change = get_changeover(db, change_id)
    return {
        'change_id': change.change_id,
        'session_id': change.session_id,
        'edition_id': change.edition_id,
        'beat': change.target_beat,
        'status': change.outcome,
        'decision_sequence': change.decision_sequence,
        'effective_edition_id': change.effective_edition_id,
        'reason': change.reason,
    }
