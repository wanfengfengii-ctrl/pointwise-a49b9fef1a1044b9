from desk.changeovers import has_pending_change
from desk.sessions import get_session, mark_closed
from desk.storage import BusinessError
from play.cutover import playback_finished, playback_state
from play.voices import active_voices
from review.attribution import attribute_trace
from review.reports import report_for_session, seal_report
from review.trace import build_trace


def close_session(db, session_id):
    session = get_session(db, session_id)
    if session.closed:
        return report_for_session(db, session_id)
    if active_voices(db, session_id):
        raise BusinessError(409, 'voices_still_sounding', 'active touches must stop before closing')
    if not playback_finished(db, session_id) or has_pending_change(db, session_id):
        raise BusinessError(409, 'playback_unfinished', 'pending playback must finish before closing')

    state = playback_state(db, session_id)
    trace = attribute_trace(db, session_id, build_trace(db, session_id))
    report = seal_report(db, session_id, session.initial_edition_id, state.edition_id, trace)
    mark_closed(db, session_id)
    return report
