import json
from dataclasses import asdict, dataclass

from desk.storage import BusinessError


@dataclass(frozen=True)
class Report:
    report_id: int
    session_id: int
    initial_edition_id: int
    final_edition_id: int
    events: list[dict]


def _read_report(row):
    payload = json.loads(row['payload'])
    return Report(row['report_id'], row['session_id'], **payload)


def seal_report(db, session_id, initial_edition_id, final_edition_id, trace) -> Report:
    payload = {
        'initial_edition_id': initial_edition_id,
        'final_edition_id': final_edition_id,
        'events': [asdict(event) for event in trace],
    }
    row = db.execute('INSERT INTO reports (session_id, payload) VALUES (?, ?)', (session_id, json.dumps(payload)))
    return Report(row.lastrowid, session_id, **payload)


def get_report(db, report_id) -> Report:
    row = db.execute('SELECT * FROM reports WHERE report_id = ?', (report_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'report_not_found', 'fixed report was not found')
    return _read_report(row)


def report_for_session(db, session_id) -> Report:
    row = db.execute('SELECT * FROM reports WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise RuntimeError('closed session has no fixed report')
    return _read_report(row)
