import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import local_server, sample


def note(note_id, start, *bends):
    return {
        'note_id': note_id,
        'start': start,
        'end': start + len(bends),
        'bends': {str(beat): value for beat, value in enumerate(bends, start)},
    }


class HTTPFixture(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='rehearsal-test-'))
        self.path = Path(directory) / 'test.sqlite3'
        self.client = self.enterContext(local_server(self.path))

    def freeze(self, *notes, title='校样'):
        return self.client.post('/freeze', title=title, notes=list(notes))['edition_id']

    def fixtures(self, replacement):
        original = self.client.post('/freeze', **sample('initial.json'))['edition_id']
        candidate = self.client.post('/freeze', **sample('replacements.json')[replacement])['edition_id']
        return original, candidate

    def open(self, edition):
        return self.client.post('/open', edition_id=edition)['session_id']

    def beat(self, session, index):
        return self.client.post('/beat', session_id=session, beat=index)

    def change(self, session, edition, beat=2):
        return self.client.post('/change', session_id=session, edition_id=edition, beat=beat)

    def status(self, change):
        return self.client.get('/status', change_id=change['change_id'])

    def release(self, session, touch):
        return self.client.post('/release', session_id=session, touch_id=touch)

    def finish(self, session):
        receipt = self.client.post('/close', session_id=session)
        return self.client.get('/report', report_id=receipt['report_id'])

    def assert_api_error(self, status, code, path, **params):
        location = 'query' if path in ('/status', '/report') else 'body'
        actual, payload = self.client.call(path, **{location: params})
        self.assertEqual(actual, status, payload)
        self.assertEqual(payload['error']['code'], code)
        return payload
