from dataclasses import asdict

from clock.beats import start_clock
from clock.releases import record_release
from desk.changeovers import due_changeover, request_change
from desk.handoff import accept_decision, issue_offer, load_offer
from desk.sessions import open_session, require_open_session
from desk.status import change_status
from desk.storage import BusinessError, RehearsalStore, require_positive_integer
from duet import runtime as duet_runtime
from play.cutover import advance_beat, start_playback
from review.closing import close_session
from review.reports import get_report
from score.drafts import read_draft
from score.editions import freeze_edition, get_edition
from score.proof import proof_draft


class RehearsalService:
    def __init__(self, store: RehearsalStore):
        self.store = store
        store.initialize()

    def freeze(self, title, notes):
        try:
            proof = proof_draft(read_draft(title, notes))
        except ValueError as error:
            raise BusinessError(400, 'invalid_score', str(error)) from error
        with self.store.transaction() as db:
            edition = freeze_edition(db, proof)
        return {'edition_id': edition.edition_id, 'proof': proof.to_dict()}

    def open(self, edition_id):
        require_positive_integer(edition_id, 'edition_id')
        with self.store.transaction() as db:
            edition = get_edition(db, edition_id)
            session = open_session(db, edition)
            position = start_clock(db, session.session_id)
            start_playback(db, session.session_id, edition)
        return {'session_id': session.session_id, 'edition_id': edition.edition_id, 'first_beat': position.next_beat}

    def duet_open(self, request_id, left, right):
        with self.store.transaction() as db:
            return duet_runtime.open_duet(db, request_id, left, right)

    def duet_get(self, duet_id):
        require_positive_integer(duet_id, 'duet_id')
        with self.store.transaction(write=False) as db:
            return duet_runtime.duet_view(db, duet_id)

    def change(self, session_id, edition_id, beat):
        require_positive_integer(session_id, 'session_id')
        require_positive_integer(edition_id, 'edition_id')
        require_positive_integer(beat, 'beat')
        with self.store.transaction() as db:
            require_open_session(db, session_id)
            if duet_runtime.duet_row_for_session(db, session_id) is not None:
                raise BusinessError(
                    409, 'duet_seat_locked',
                    'duet seats keep their frozen score and cannot request a changeover',
                )
            edition = get_edition(db, edition_id)
            change = request_change(db, session_id, edition, beat)
            issue_offer(db, change, edition)
            return change_status(db, change.change_id)

    def release(self, session_id, touch_id):
        require_positive_integer(session_id, 'session_id')
        require_positive_integer(touch_id, 'touch_id')
        with self.store.transaction() as db:
            require_open_session(db, session_id)
            if duet_runtime.duet_row_for_session(db, session_id) is not None:
                raise BusinessError(
                    409, 'duet_seat_locked',
                    'duet seats release keys only at their natural stops',
                )
            return asdict(record_release(db, session_id, touch_id))

    def beat(self, session_id, beat):
        require_positive_integer(session_id, 'session_id')
        require_positive_integer(beat, 'beat')
        with self.store.transaction() as db:
            require_open_session(db, session_id)
            duet = duet_runtime.duet_row_for_session(db, session_id)
            if duet is not None:
                return duet_runtime.advance_duet(db, duet, session_id, beat)
            change = due_changeover(db, session_id, beat)
            offer = load_offer(db, change) if change is not None else None
            result = advance_beat(db, session_id, beat, offer)
            if result.change is not None:
                accept_decision(db, result.change)
            return asdict(result)

    def status(self, change_id):
        require_positive_integer(change_id, 'change_id')
        with self.store.transaction(write=False) as db:
            return change_status(db, change_id)

    def close(self, session_id):
        require_positive_integer(session_id, 'session_id')
        with self.store.transaction() as db:
            duet = duet_runtime.duet_row_for_session(db, session_id)
            if duet is not None and not duet_runtime.duet_finished(db, duet):
                raise BusinessError(
                    409, 'duet_not_finished',
                    'both duet seats must play to their natural endings before close',
                )
            report = close_session(db, session_id)
            return {'session_id': session_id, 'report_id': report.report_id}

    def report(self, report_id):
        require_positive_integer(report_id, 'report_id')
        with self.store.transaction(write=False) as db:
            return asdict(get_report(db, report_id))
